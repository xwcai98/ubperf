"""CLI boundary: selection, workload barrier, recording and offline replay."""

import json
import subprocess
import sys
from pathlib import Path

from ubperf import output
from ubperf.analysis.metrics import analyze
from ubperf.analysis.paths import annotate_probe, attach
from ubperf.arguments import parser
from ubperf.collectors.acquisition import capture, ids, sources
from ubperf.collectors.commands import CaptureError
from ubperf.collectors.dcmi import DcmiReader
from ubperf.doctor import doctor
from ubperf.model import Port
from ubperf.topology import inventory as topology
from ubperf.topology.calibration import calibrate


def payload_spec(text):
    target, _, size = text.partition("=")
    port, _, direction = target.partition("/")
    if direction not in ("tx", "rx") or not size.isdecimal() or int(size) <= 0:
        raise ValueError("expected --payload host:1:1:7/tx=67108864")
    return dict(port=str(Port.parse(port)), direction=direction, bytes=int(size))


def topo_command(args):
    if args.action == "probe":
        from ubperf.topology.probe import sweep

        data = topology.load(args.inventory, live=True)
        available = {Port.parse(p).device for p in data["ports"] if p.startswith("npu:")}
        devices = available if args.npu == "all" else ids(args.npu)
        if not devices or not devices <= available:
            raise ValueError("unknown NPU in topology")
        reader = DcmiReader(args.dcmi) if args.dcmi else None
        return sweep(data, args.program, devices, args.dir, reader, args.kind, missing=args.missing)
    if args.action == "discover" and args.refresh_from:
        data = topology.refresh(topology.load(args.refresh_from, live=True))
    elif args.action == "discover" or (args.action == "show" and not args.inventory):
        data = topology.inventory()
    else:
        data = topology.load(args.inventory)
    if args.action == "calibrate":
        if Path(args.output).resolve() in [Path(path).resolve() for path in args.probes]:
            raise ValueError("cannot overwrite probe trace")
        for path in args.probes:
            try:
                data = calibrate(data, json.loads(Path(path).read_text(encoding="utf-8")))
            except ValueError as error:
                raise ValueError(f"{path}: {error}") from error
    if args.action != "show":
        output.raw(args.output, data)
    if args.action == "show" and args.html:
        if args.inventory and Path(args.html).resolve() == Path(args.inventory).resolve():
            raise ValueError("use distinct inventory and HTML paths")
        if not data["ports"]:
            raise ValueError("no UB ports in inventory")
        output.html(args.html, [], topology=data)
    topology.show(data)


def check_outputs(args):
    if args.limit < 1:
        raise ValueError("--limit must be positive")
    if args.mode == "report":
        if args.terminal_only and (args.html or args.csv or args.compare):
            raise ValueError("--terminal-only cannot be combined with report exports")
        if not (args.html or args.csv or args.terminal_only or args.compare):
            target = Path(args.trace).with_suffix(".html")
            if target.exists():
                raise ValueError(
                    f"{target} exists. Specify --html to replace it or --terminal-only"
                )
            args.html = str(target)
    if getattr(args, "refresh", False) and (args.topology or getattr(args, "target", None)):
        raise ValueError("--refresh requires live discovery")
    paths = [
        Path(getattr(args, key)).resolve()
        for key in ("trace", "output", "html", "csv", "topology")
        if getattr(args, key, None)
    ]
    references = getattr(args, "compare", [])
    if references and not args.html:
        raise ValueError("--compare requires --html")
    paths.extend(Path(path).resolve() for path in references)
    if len(set(paths)) != len(paths):
        raise ValueError("use distinct trace and output paths")


def render(args, trace, mapping):
    windows = analyze(trace)
    embedded = trace.get("topology")
    if embedded is not None:
        topology.validate(embedded)
        if embedded["machine"] != trace.get("machine", embedded["machine"]):
            raise ValueError("embedded topology host mismatch")
    if mapping and embedded and mapping["machine"] != embedded["machine"]:
        raise ValueError("trace and topology host mismatch")
    if mapping and trace.get("machine", mapping["machine"]) != mapping["machine"]:
        raise ValueError("trace and topology host mismatch")
    if mapping and not (trace.get("machine") or embedded):
        print(
            "Warning: old trace has no machine identity. Verify topology manually.",
            file=sys.stderr,
        )
    attach(windows, mapping or embedded)
    annotate_probe(windows, trace.get("probe"))
    if args.mode != "top":
        if len(windows) > 1:
            print(f"Showing last of {len(windows)} windows. Use --html or --csv for all.")
        output.terminal(windows[-1], args.limit)
    comparisons = [
        {
            "name": Path(path).name,
            "windows": analyze(json.loads(Path(path).read_text(encoding="utf-8"))),
        }
        for path in getattr(args, "compare", [])
    ]
    if args.csv:
        output.export_csv(args.csv, windows)
    if args.html:
        output.html(args.html, windows, comparisons, mapping or embedded)
        print(f"HTML: {args.html}", file=sys.stderr)


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.mode == "doctor":
            return doctor(args.source, args.dcmi)
        if args.mode == "topology":
            args.action = "show"
        if args.mode in ("topo", "topology"):
            topo_command(args)
            return 0
        if args.mode == "trace":
            args.mode = "stat"
        if args.mode == "list":
            ports, monitors = sources(args)
            for m in monitors:
                print(m.name, *m.events)
            for port, state in sorted(ports.items()):
                print(f"{str(port):<20} {state}")
            return 0
        check_outputs(args)
        mapping = (
            topology.load(args.topology, live=args.mode != "report") if args.topology else None
        )
        annotation = payload_spec(args.payload) if getattr(args, "payload", None) else None
        if args.mode == "report":
            trace = json.loads(Path(args.trace).read_text(encoding="utf-8"))
            if annotation and isinstance(trace, dict):
                trace["payload"] = annotation
            status = 0
        else:
            trace, status = capture(args, annotation, mapping)
        render(args, trace, mapping)
        return status
    except (CaptureError, OSError, ValueError, subprocess.TimeoutExpired) as error:
        print(f"ubperf: {error}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
