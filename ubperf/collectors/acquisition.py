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
from ubperf.collectors.dcmi import DcmiReader
from ubperf.collectors.scheduling import endpoint_pairs
from ubperf.model import Port
from ubperf.output.storage import raw, stream_trace
from ubperf.output.terminal import terminal
from ubperf.session import Session


def ids(text):
    if text in (None, "all"):
        return None
    values = {int(x) for x in text.split(",")}
    if min(values) < 0:
        raise ValueError("negative id")
    return values


def select(args, mapping=None):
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


def sources(args, mapping=None):
    requested = set(args.source.split(",")) if args.source is not None else set()
    kinds = {"host", "npu", "pcie", "sllc"}
    if requested - kinds:
        raise ValueError("expected --source host,npu,pcie,sllc")
    if args.all:
        if (
            requested
            or args.host
            or args.npu
            or args.pcie
            or args.sllc
            or getattr(args, "target", None)
        ):
            raise ValueError("--all cannot be combined with source selectors")
        requested = kinds
    for kind in requested:
        if not getattr(args, kind):
            setattr(args, kind, "all")
    monitors = pmu.discover_pmus(args.pcie, args.sllc)
    if monitors and not (
        args.host or args.npu or getattr(args, "target", None) or getattr(args, "linked", False)
    ):
        if args.unit or args.port:
            raise ValueError("--unit/--port require a UB source")
        return {}, monitors
    return select(args, mapping), monitors


def record(session, args):
    # Full visualizations need all windows. Raw recording and top only keep the latest.
    retain = bool(args.html or args.csv)
    sink = stream_trace(args.output, session.trace) if args.output else nullcontext()
    with sink as append:
        for window in session.intervals(
            args.interval, count=args.count, duration=args.duration, retain=retain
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


def capture(args, annotation, mapping=None):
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
    if args.linked and (not mapping or args.target or args.pair or args.all):
        raise ValueError("--linked requires --topology and excludes --target, --pair and --all")
    if args.pair:
        if not mapping or any(
            (args.source, args.target, args.host, args.npu, args.port, args.unit, args.all)
        ):
            raise ValueError("--pair needs --topology and cannot be combined with UB selectors")
        args.target = topology.select_pair(mapping, args.pair)
    ports, monitors = sources(args, mapping)
    links = mapping["links"] if mapping else []
    if args.linked:
        subset = {p: ports[p] for pair in endpoint_pairs(ports, links) for p in pair}
        if not subset:
            raise ValueError("no complete calibrated pairs in selection")
        print(f"Calibrated only: {len(subset)}/{len(ports)} UB ports", file=sys.stderr)
        ports = subset
    if any(p.side == "npu" for p in ports):
        args.dcmi = args.dcmi or os.environ.get("UBPERF_DCMI")
    if args.dcmi_by_unit and not args.dcmi:
        raise ValueError("--dcmi-by-unit needs --dcmi or UBPERF_DCMI")
    default_workers = 16 if args.dcmi_by_unit else 8 if args.dcmi else 6
    workers = args.workers if args.workers is not None else default_workers
    if args.dcmi and not any(p.side == "npu" for p in ports):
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
    status = 0
    try:
        if args.baseline:
            session.baseline(args.baseline)
        if args.mode == "stat":
            if cmd:
                with session:
                    status = subprocess.run(cmd).returncode
                session.trace["windows"][-1]["exit_code"] = status
            else:
                session.sample(args.duration or 1)
        else:
            record(session, args)
    except KeyboardInterrupt:
        if not session.trace["windows"]:
            raise
        status = 130
    finally:
        if args.mode == "stat" and args.output and session.trace["windows"]:
            raw(args.output, session.trace)
    return session.trace, status if status >= 0 else 128 - status
