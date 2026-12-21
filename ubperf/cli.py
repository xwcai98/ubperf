"""CLI boundary: selection, workload barrier, recording and offline replay."""

import argparse
import json
import math
import subprocess
import sys
from pathlib import Path

from . import output, pmu
from .backends import CaptureError, Port, discover
from .metrics import analyze
from .session import Session


def parser():
    root = argparse.ArgumentParser(
        prog="ubperf",
        description="A5 UB, PCIe and SLLC traffic profiler",
        epilog="Example: ubperf stat --host 1 --npu 0 --html traffic.html -- ./benchmark",
    )
    sub = root.add_subparsers(dest="mode", required=True)
    modes = {
        "list": "show the host inventory and A5 NPU profile",
        "stat": "measure one command or a timed window",
        "top": "watch live port activity",
        "record": "record adjacent windows to JSON",
        "report": "replay JSON offline",
    }
    for mode, description in modes.items():
        p = sub.add_parser(mode, help=description)
        if mode != "report":
            p.add_argument("--source", help="comma-separated host,npu,pcie,sllc")
            p.add_argument(
                "--pcie",
                nargs="?",
                const="all",
                help="NVMe controllers or full BDFs (default all NVMe)",
            )
            p.add_argument("--sllc", nargs="?", const="all", help="PMU names (default all)")
            p.add_argument("-a", "--all", action="store_true", help="UB, NVMe PCIe and SLLC")
            p.add_argument("--host", help="chip ids: 0,1 or all")
            p.add_argument("--npu", help="NPU ids: 0,1 or all")
            p.add_argument("--unit", help="comma-separated die/UB ids")
            p.add_argument("--port", help="comma-separated port numbers")
            if mode != "list":
                p.add_argument(
                    "--target", action="append", help="exact port e.g. host:1:1:7 (repeatable)"
                )
        if mode == "list":
            continue
        p.add_argument("--html", help="offline HTML dashboard")
        p.add_argument("--csv", help="one row per window and port")
        p.add_argument("--limit", default=12, type=int, help="terminal rows per side")
        if mode in ("stat", "report"):
            p.add_argument(
                "--payload", help="known bytes on one port per window, e.g. host:1:1:7/tx=67108864"
            )
        if mode == "report":
            p.add_argument(
                "--compare",
                action="append",
                default=[],
                metavar="TRACE",
                help="add a reference trace to HTML (repeatable)",
            )
            p.add_argument("trace")
            continue
        p.add_argument("--workers", type=int, default=6)
        p.add_argument(
            "--host-nl", action="store_true", help="interval NL reads, may consume counters"
        )
        p.add_argument("--baseline", type=float, metavar="SECONDS", help="measure idle rates first")
        p.add_argument("-o", "--output", help="save raw JSON (required for record)")
        p.add_argument("--duration", type=float, help="seconds, excluding initial snapshot")
        if mode == "stat":
            p.add_argument("command", nargs=argparse.REMAINDER, help="-- program [args...]")
        else:
            p.add_argument("--interval", type=float, default=1, help="minimum wait in seconds")
            p.add_argument("--count", type=int, help="maximum completed windows")
    return root


def ids(text):
    if text in (None, "all"):
        return None
    values = {int(x) for x in text.split(",")}
    if min(values) < 0:
        raise ValueError("negative id")
    return values


def select(args):
    if getattr(args, "target", None):
        if any((args.host, args.npu, args.unit, args.port, getattr(args, "all", False))):
            raise ValueError("--target cannot be combined with other selectors")
        return {Port.parse(name): "explicit" for name in args.target}
    filters = {"host": ids(args.host), "npu": ids(args.npu)}
    units, ports = ids(args.unit), ids(args.port)
    inventory = discover(
        args.host is not None or args.npu is None, args.npu is not None or args.host is None
    )
    selected = {
        p: status
        for p, status in inventory.items()
        if (filters[p.side] is None or p.device in filters[p.side])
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


def sources(args):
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
    if monitors and not (args.host or args.npu or getattr(args, "target", None)):
        if args.unit or args.port:
            raise ValueError("--unit/--port require a UB source")
        return {}, monitors
    return select(args), monitors


def record(session, args):
    retain = bool(args.output or args.html or args.csv)
    for window in session.intervals(
        args.interval, count=args.count, duration=args.duration, retain=retain
    ):
        if args.mode == "top":
            if sys.stdout.isatty():
                print("\033[2J\033[H", end="")
            output.terminal(analyze(dict(session.trace, windows=[window]))[0], args.limit)
            sys.stdout.flush()


def capture(args, annotation):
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
    ports, monitors = sources(args)
    session = Session(ports, args.workers, host_nl=args.host_nl, monitors=monitors)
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
        if args.output and session.trace["windows"]:
            output.raw(args.output, session.trace)
    return session.trace, status if status >= 0 else 128 - status


def payload_spec(text):
    target, _, size = text.partition("=")
    port, _, direction = target.partition("/")
    if direction not in ("tx", "rx") or not size.isdecimal() or int(size) <= 0:
        raise ValueError("expected --payload host:1:1:7/tx=67108864")
    return dict(port=str(Port.parse(port)), direction=direction, bytes=int(size))


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.mode == "list":
            ports, monitors = sources(args)
            for m in monitors:
                print(m.name, *m.events)
            for port, state in sorted(ports.items()):
                print(f"{str(port):<20} {state}")
            return 0
        if args.limit < 1:
            raise ValueError("--limit must be positive")
        paths = [
            Path(getattr(args, key)).resolve()
            for key in ("trace", "output", "html", "csv")
            if getattr(args, key, None)
        ]
        references = getattr(args, "compare", [])
        if references and not args.html:
            raise ValueError("--compare requires --html")
        paths.extend(Path(path).resolve() for path in references)
        if len(set(paths)) != len(paths):
            raise ValueError("use distinct trace and output paths")
        annotation = payload_spec(args.payload) if getattr(args, "payload", None) else None
        if args.mode == "report":
            trace = json.loads(Path(args.trace).read_text(encoding="utf-8"))
            if annotation and isinstance(trace, dict):
                trace["payload"] = annotation
            status = 0
        else:
            trace, status = capture(args, annotation)
        windows = analyze(trace)
        if args.mode != "top":
            if len(windows) > 1:
                print(f"Showing last of {len(windows)} windows. Use --html or --csv for all.")
            output.terminal(windows[-1], args.limit)
        comparisons = [
            {
                "name": Path(path).name,
                "windows": analyze(json.loads(Path(path).read_text(encoding="utf-8"))),
            }
            for path in references
        ]
        if args.csv:
            output.export_csv(args.csv, windows)
        if args.html:
            output.html(args.html, windows, comparisons)
        return status
    except (CaptureError, OSError, ValueError) as error:
        print(f"ubperf: {error}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
