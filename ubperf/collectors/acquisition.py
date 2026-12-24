"""Resolve sources and run the requested workload or continuous sampling."""

import math
import os
import subprocess
import sys
from contextlib import nullcontext
from pathlib import Path

from ubperf import topology
from ubperf.analysis.metrics import analyze
from ubperf.analysis.paths import attach
from ubperf.collectors import pmu
from ubperf.collectors.backends import discover
from ubperf.collectors.commands import CaptureError
from ubperf.collectors.dcmi import DcmiReader
from ubperf.collectors.phases import run_phases
from ubperf.collectors.scheduling import endpoint_pairs
from ubperf.model import Port
from ubperf.output.storage import raw, stream_trace
from ubperf.output.terminal import terminal
from ubperf.session import Session
from ubperf.topology.inventory import inventory as local_inventory
from ubperf.topology import store


def ids(text):
    if text in (None, "all"):
        return None
    values = {int(x) for x in text.split(",")}
    if min(values) < 0:
        raise ValueError("negative id")
    return values


def select(args, mapping=None, observed=None):
    if getattr(args, "target", None):
        if any((args.host, args.npu, args.unit, args.port, getattr(args, "all", False))):
            raise ValueError("--target cannot be combined with other selectors")
        return {Port.parse(name): "explicit" for name in args.target}
    filters = {"host": ids(args.host), "npu": ids(args.npu)}
    units, ports = ids(args.unit), ids(args.port)
    host = args.host is not None or args.npu is None
    npu = args.npu is not None or args.host is None
    if mapping is None:
        inventory = discover(host, npu, filters["npu"], cache=True, refresh=args.refresh)
    else:
        inventory = {Port.parse(k): v for k, v in mapping["ports"].items()}
    if observed is not None:
        observed.update(inventory)
    selected = {
        p: status
        for p, status in inventory.items()
        if (host if p.side == "host" else npu)
        and (filters[p.side] is None or p.device in filters[p.side])
        and (units is None or p.unit in units)
        and (ports is None or p.port in ports)
    }
    for side, devices in filters.items():
        if devices and devices - {p.device for p in selected if p.side == side}:
            raise ValueError(f"unknown {side} device for selected ports")
    if (
        not selected
        or (ports and ports - {p.port for p in selected})
        or (units and units - {p.unit for p in selected})
    ):
        raise ValueError("unmatched port or unit selector")
    return selected


def sources(args, mapping=None, observed=None):
    requested = set(args.source.split(",")) if args.source is not None else set()
    kinds = {"host", "npu", "pcie", "sllc"}
    if requested - (kinds | {"hha", "ddrc"}):
        raise ValueError("expected --source host,npu,pcie,sllc,hha,ddrc")
    if args.all:
        if (
            requested
            or args.host
            or args.npu
            or args.pcie
            or args.sllc
            or args.ddrc
            or args.hha
            or getattr(args, "target", None)
        ):
            raise ValueError("--all cannot be combined with source selectors")
        requested = kinds
    for kind in requested:
        if not getattr(args, kind):
            setattr(args, kind, "all")
    extra = {k: getattr(args, k) for k in ("hha", "ddrc") if getattr(args, k)}
    monitors = pmu.discover_pmus(args.pcie, args.sllc, **extra)
    if monitors and not (
        args.host or args.npu or getattr(args, "target", None) or getattr(args, "linked", False)
    ):
        if args.unit or args.port:
            raise ValueError("--unit/--port require a UB source")
        return {}, monitors
    return select(args, mapping, observed), monitors


def record(session, args):
    # Full visualizations need all windows. Raw recording and top only keep the latest.
    retain = bool(args.html or args.csv)
    sink = stream_trace(args.output, session.trace) if args.output else nullcontext()
    with sink as append:
        for window in session.intervals(
            args.interval or 1, count=args.count, duration=args.duration, retain=retain
        ):
            if append:
                append(window)
            latest = analyze(dict(session.trace, windows=[window]))
            if args.mode == "top":
                if sys.stdout.isatty():
                    print("\033[2J\033[H", end="")
                attach(latest, session.trace.get("topology"))
                terminal(latest[0], args.limit)
                sys.stdout.flush()


def _legacy_calibration(args, ports=(), observed=None):
    """Use only same-host calibration covering the requested endpoints."""
    if not args.refresh:
        for path in (Path("samples/calibrated.json"), Path("calibrated.json")):
            if not path.is_file():
                continue
            outputs = (args.output, args.html, args.csv)
            if any(Path(p).resolve() == path.resolve() for p in outputs if p):
                raise ValueError(f"cannot overwrite calibration: {path}")
            try:
                data = topology.load(path, live=True)
                if not data["links"]:
                    raise ValueError("no calibrated pairs")
                known = store.lookup(store.INVENTORY)
                if known and not store.compatible(known, data):
                    raise ValueError("hardware differs from the current inventory")
                if not store.matches_ports(data, observed or {}, ports):
                    raise ValueError("selected ports have changed")
            except (OSError, ValueError, TypeError) as error:
                print(f"Skipping {path}: {error}", file=sys.stderr)
                continue
            store.remember(data)
            print(f"Topology: {path}", file=sys.stderr)
            return data
    return None


def _snapshot(ports, refresh):
    if not refresh:
        cached = store.selected(ports)
        if cached:
            return cached
    try:
        data = topology.validate(local_inventory(ports))
    except (CaptureError, OSError, ValueError, subprocess.TimeoutExpired) as error:
        print(f"Device topology unavailable: {error}", file=sys.stderr)
        return None
    store.remember_selected(data)
    return data


def _auto_topology(args, ports, observed, quick, required):
    if not args.refresh and not ports and (args.hha or args.sllc):
        cached = store.lookup()
        return cached if cached and cached.get("hccs") else None
    if args.refresh or not ports:
        return _snapshot(ports, True) if quick and ports else None
    cached = store.lookup()
    if not cached or not (cached["links"] or cached.get("hccs")):
        if quick or required:
            cached = _legacy_calibration(args, ports, observed)
        if not cached and quick:
            known = store.lookup(store.INVENTORY)
            if known and store.matches_ports(known, observed, ports):
                return known
            return _snapshot(ports, False)
        if not cached:
            return None
    elif not store.matches_ports(cached, observed, ports):
        print("UB ports changed. Run topo discover and recalibrate.", file=sys.stderr)
        return _snapshot(ports, True) if quick else None
    else:
        print(f"Topology: {store.directory() / store.CALIBRATION}", file=sys.stderr)
    return cached


def _validate_capture(args):
    for field in ("duration", "interval", "baseline", "count"):
        value = getattr(args, field, None)
        if value is not None and not (math.isfinite(value) and value > 0):
            raise ValueError(f"--{field} must be positive")
    if args.mode == "record" and not args.output:
        raise ValueError("record requires -o trace.json")
    cmd = getattr(args, "command", [])
    if cmd[:1] == ["--"]:
        cmd = cmd[1:]
    if cmd and args.duration:
        raise ValueError("--duration and a command are mutually exclusive")
    if args.host_nl:
        print("Warning: Host NL reads may consume interval counters.", file=sys.stderr)
    return cmd


def _resolve_sources(args, mapping, quick):
    if args.linked and (args.target or args.pair or args.all):
        raise ValueError("--linked excludes --target, --pair and --all")
    automatic = mapping is None
    if args.pair:
        if any((args.source, args.target, args.host, args.npu, args.port, args.unit, args.all)):
            raise ValueError("--pair cannot be combined with UB selectors")
        if automatic and not args.refresh:
            mapping = store.lookup() or _legacy_calibration(args)
        if not mapping:
            raise ValueError("--pair needs cached calibration or --topology")
        args.target = topology.select_pair(mapping, args.pair)
    observed = {}
    ports, monitors = sources(args, mapping, observed)
    if automatic and args.pair:
        cards = {p.device for p in ports if p.side == "npu"}
        live = discover(any(p.side == "host" for p in ports), True, cards, cache=True)
        if not store.matches_ports(mapping, live, ports):
            raise ValueError("UB ports changed. Run topo discover and recalibrate")
    elif automatic:
        mapping = _auto_topology(args, ports, observed, quick, args.linked)
    links = mapping["links"] if mapping else []
    if args.linked:
        subset = {p: ports[p] for pair in endpoint_pairs(ports, links) for p in pair}
        if not subset:
            raise ValueError("no complete calibrated pairs in selection")
        print(f"Calibrated only: {len(subset)}/{len(ports)} UB ports", file=sys.stderr)
        ports = subset
    return ports, monitors, mapping


def _build_session(args, annotation, mapping, quick):
    ports, monitors, mapping = _resolve_sources(args, mapping, quick)
    links = mapping["links"] if mapping else []
    has_npu = any(p.side == "npu" for p in ports)
    if has_npu:
        args.dcmi = args.dcmi or os.environ.get("UBPERF_DCMI")
    if quick and args.dcmi and args.workers != 1:
        args.dcmi_by_unit = True
    if args.dcmi_by_unit and not args.dcmi:
        raise ValueError("--dcmi-by-unit needs --dcmi or UBPERF_DCMI")
    default_workers = 16 if args.dcmi_by_unit else 8 if args.dcmi else 6
    workers = args.workers if args.workers is not None else default_workers
    if args.dcmi and not has_npu:
        raise ValueError("--dcmi needs NPU ports")
    reader = DcmiReader(args.dcmi, args.host_nl, by_unit=args.dcmi_by_unit) if args.dcmi else None
    session = Session(
        ports, workers, reader=reader, host_nl=args.host_nl, monitors=monitors, links=links
    )
    session.trace.update(workers=workers, linked_only=args.linked, dcmi_by_unit=args.dcmi_by_unit)
    session.trace["npu_backend"] = "dcmi" if reader else "hccn_tool"
    if Path("/etc/machine-id").is_file():
        session.trace["machine"] = topology.machine_key()
    if mapping is not None:
        session.trace["topology"] = mapping
    if annotation:
        if Port.parse(annotation["port"]) not in session.ports:
            raise ValueError("payload port not selected")
        session.trace["payload"] = annotation
    print(
        f"Sampling {len(session.ports)} port(s), {len(monitors)} PMU target(s)...", file=sys.stderr
    )
    if quick and has_npu:
        backend = "DCMI per UB unit" if args.dcmi_by_unit else "DCMI" if reader else "CLI"
        print(f"NPU reader: {backend}, {workers} workers", file=sys.stderr)
    return session


def _run_command(session, args, cmd):
    if getattr(args, "phases", False):
        return run_phases(session, cmd)
    with session:
        for attempt in range(getattr(args, "repeat", None) or 1):
            status = subprocess.run(cmd).returncode
            if status:
                break
    window = session.trace["windows"][-1]
    if args.mode == "record":
        window["runs"] = attempt + 1
    window["exit_code"] = status
    return status


def capture(args, annotation, mapping=None):
    cmd = _validate_capture(args)
    quick = args.mode == "record" and bool(cmd)
    session = _build_session(args, annotation, mapping, quick)
    status = 0
    try:
        if args.baseline:
            session.baseline(args.baseline)
        if cmd:
            status = _run_command(session, args, cmd)
        elif args.mode == "stat":
            session.sample(args.duration or 1)
        else:
            record(session, args)
    except KeyboardInterrupt:
        if not session.trace["windows"]:
            raise
        status = 130
    finally:
        if (args.mode == "stat" or quick) and args.output and session.trace["windows"]:
            raw(args.output, session.trace)
    return session.trace, status if status >= 0 else 128 - status
