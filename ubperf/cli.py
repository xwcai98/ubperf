"""CLI boundary: selection, workload barrier, recording and offline replay."""

import json
import shutil
import subprocess
import sys
import tempfile
from contextlib import suppress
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
from ubperf.topology import store


def payload_spec(text):
    target, _, size = text.partition("=")
    port, _, direction = target.partition("/")
    if direction not in ("tx", "rx") or not size.isdecimal() or int(size) <= 0:
        raise ValueError("expected --payload host:1:1:7/tx=67108864")
    return dict(port=str(Port.parse(port)), direction=direction, bytes=int(size))


def _inventory(args):
    if args.inventory:
        return topology.load(args.inventory, live=args.action == "probe")
    for name in (store.CALIBRATION, store.INVENTORY):
        cached = store.lookup(name)
        if cached:
            args.inventory = str(store.directory() / name)
            print(f"Topology cache: {args.inventory}", file=sys.stderr)
            return cached
    if Path("topology.json").is_file():
        args.inventory = "topology.json"
        return topology.load(args.inventory, live=args.action == "probe")
    raise ValueError("no local inventory; run ubperf topo discover first")


def topo_command(args):
    if args.action == "probe":
        from ubperf.topology.probe import sweep

        if args.kind == "hccs":
            from ubperf.topology import hccs

            if args.npu or args.program or args.dcmi:
                raise ValueError("HCCS probe does not use --npu, --program or --dcmi")
            data = hccs.run(_inventory(args), args.dir, args.missing)
            if data:
                store.remember(data)
                topology.show(data)
            return
        if not args.npu or not args.program:
            raise ValueError("UB probe requires --npu and --program")
        data = _inventory(args)
        available = {Port.parse(p).device for p in data["ports"] if p.startswith("npu:")}
        devices = available if args.npu == "all" else ids(args.npu)
        if not devices or not devices <= available:
            raise ValueError("unknown NPU in topology")
        reader = DcmiReader(args.dcmi) if args.dcmi else None
        return sweep(
            data,
            args.program,
            devices,
            args.dir,
            reader,
            args.kind,
            missing=args.missing,
            on_update=store.remember,
        )
    if args.action == "discover" and args.refresh_from:
        data = topology.refresh(topology.load(args.refresh_from, live=True))
    elif args.action == "discover" or (args.mode == "topology" and not args.inventory):
        data = topology.inventory()
    else:
        data = _inventory(args)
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
        store.remember(data, store.INVENTORY if args.action == "discover" else store.CALIBRATION)
    if args.action == "show" and args.html:
        if args.inventory and Path(args.html).resolve() == Path(args.inventory).resolve():
            raise ValueError("use distinct inventory and HTML paths")
        if not data["ports"]:
            raise ValueError("no UB ports in inventory")
        output.html(args.html, [], topology=data)
    topology.show(data)


def command_record(args):
    """Resolve command recording before opening counters or starting the child."""
    if args.phases and (not args.command or args.repeat is not None):
        raise ValueError("--phases requires -- COMMAND and excludes --repeat")
    if not args.command:
        if args.repeat is not None:
            raise ValueError("--repeat requires -- COMMAND")
        return
    if args.command[0] != "--" or len(args.command) == 1:
        raise ValueError("use record [options] -- COMMAND [args...]")
    if any(x is not None for x in (args.interval, args.duration, args.count)):
        raise ValueError("--interval, --count and --duration are for continuous recording")
    if args.repeat is not None and args.repeat < 1:
        raise ValueError("--repeat must be positive")
    if not shutil.which(args.command[1]):
        raise ValueError(f"cannot execute {args.command[1]}")
    if not args.output:
        root = Path("samples")
        root.mkdir(exist_ok=True)
        args.run_dir = Path(tempfile.mkdtemp(dir=root, prefix="run-"))
        args.output = str(args.run_dir / "trace.json")
    if not args.html:
        target = Path(args.output).with_suffix(".html")
        if target.exists():
            raise ValueError(f"{target} exists. Specify --html to replace it")
        args.html = str(target)
    for path in (args.output, args.html, args.csv):
        if path and (not Path(path).parent.is_dir() or Path(path).is_dir()):
            raise ValueError(f"invalid output path: {path}")
    print(f"JSON: {args.output}", file=sys.stderr)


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
    if getattr(args, "phases", False):
        print(f"Recorded {len(windows)} phases", file=sys.stderr)
    elif args.mode == "record" and args.command:
        window = windows[0]
        print(f"Command runs: {trace['windows'][0]['runs']}", file=sys.stderr)
        if window["wide_span"]:
            print(
                "Short window: compare byte counts. Narrow the port selection or "
                "use --repeat N for a repeatable command.",
                file=sys.stderr,
            )
    if args.csv:
        output.export_csv(args.csv, windows)
    if args.html:
        output.html(args.html, windows, comparisons, mapping or embedded)
        print(f"HTML: {args.html}", file=sys.stderr)


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.mode == "compare":
            from ubperf.output.compare import compare

            compare(args.traces, args.output, args.csv, args.merge_rounds)
            return 0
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
        if args.mode == "record":
            command_record(args)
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
    finally:
        # Remove only empty directories created for an unsuccessful recording.
        if getattr(args, "run_dir", None) and not Path(args.output).exists():
            with suppress(OSError):
                args.run_dir.rmdir()
