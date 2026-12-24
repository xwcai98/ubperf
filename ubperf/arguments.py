"""CLI argument definitions, independent of hardware access."""

import argparse


def parser():
    root = argparse.ArgumentParser(
        prog="ubperf",
        description="A5 UB, PCIe, SLLC, HHA and DDRC traffic profiler",
        epilog="Example: ubperf stat --host 1 --npu 0 --html traffic.html -- ./benchmark",
    )
    root.add_argument("--version", action="version", version="ubperf 1.0.0")
    sub = root.add_subparsers(dest="mode", required=True)
    compare = sub.add_parser("compare", help="compare offline traces by file and phase")
    compare.add_argument("traces", nargs="+", metavar="TRACE")
    compare.add_argument("-o", "--output", default="compare.html", help="offline HTML report")
    compare.add_argument("--csv", help="export metric summaries")
    compare.add_argument(
        "--merge-rounds",
        action="store_true",
        help="ignore standalone R1 or round1 tokens in phase names",
    )
    doctor = sub.add_parser("doctor", help="test read access to counter sources")
    doctor.add_argument(
        "--source",
        nargs="+",
        choices=["host", "npu", "pcie", "sllc", "hha", "ddrc"],
        default=["host", "npu", "pcie", "sllc"],
    )
    doctor.add_argument("--dcmi", help="DCMI adapter for the NPU check")
    quick = sub.add_parser("topology", help="show a saved topology or discover local hardware")
    quick.add_argument("inventory", nargs="?")
    quick.add_argument("--html")
    topo = sub.add_parser("topo", help="discover inventory and calibrate UB port pairs")
    commands = topo.add_subparsers(dest="action", required=True)
    discover = commands.add_parser("discover")
    discover.add_argument("--refresh-from", help="refresh metadata while keeping calibrated links")
    discover.add_argument("-o", "--output", default="topology.json")
    show = commands.add_parser("show")
    show.add_argument("inventory", nargs="?", help="default: cached local topology")
    show.add_argument("--html", help="offline physical topology")
    calibration = commands.add_parser("calibrate")
    calibration.add_argument("probes", nargs="+")
    calibration.add_argument("--inventory", help="default: cached local topology")
    calibration.add_argument("-o", "--output", default="calibrated.json")
    probe = commands.add_parser("probe", help="calibrate UB ports or cross-socket CPU reads")
    probe.add_argument("--inventory", help="default: cached local topology")
    probe.add_argument("--program", help="external UB workload (host/peer/both)")
    probe.add_argument("--npu", help="explicit IDs or all")
    probe.add_argument("--kind", choices=("host", "peer", "both", "hccs"), default="both")
    probe.add_argument("--dcmi")
    probe.add_argument("--dir", required=True)
    probe.add_argument(
        "--missing", action="store_true", help="retry missing, partial or failed device pairs"
    )
    modes = {
        "list": "show the host inventory and NPU link states",
        "stat": "measure one command or a timed window",
        "top": "watch live port activity",
        "record": "record adjacent windows or run -- COMMAND and save JSON + HTML",
        "report": "replay JSON offline",
    }
    for mode, description in modes.items():
        p = sub.add_parser(mode, help=description, aliases=["trace"] if mode == "stat" else [])
        if mode != "report":
            p.add_argument(
                "--refresh",
                action="store_true",
                help="rescan NPU ports instead of using the five-minute cache",
            )
            p.add_argument("--source", help="comma-separated host,npu,pcie,sllc,hha,ddrc")
            p.add_argument(
                "--pcie",
                nargs="?",
                const="all",
                help="NVMe controllers or full BDFs (default all NVMe)",
            )
            p.add_argument("--ddrc", nargs="?", const="all", help="DDRC flux_rd/flux_wr PMUs")
            p.add_argument("--hha", nargs="?", const="all", help="HHA rx_outer PMUs (default all)")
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
        if mode != "report":
            p.add_argument(
                "--linked",
                action="store_true",
                help="only complete calibrated pairs in the selected ports",
            )
            p.add_argument("--pair", help="select calibrated ports, e.g. host,npu:0 or npu:0,npu:1")
        p.add_argument("--topology", help="calibrated topology JSON for UB path analysis")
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
            p.add_argument(
                "--terminal-only", action="store_true", help="skip automatic HTML generation"
            )
            p.add_argument("trace")
            continue
        p.add_argument("--workers", type=int, help="parallel reads (default 6, DCMI 8)")
        p.add_argument(
            "--dcmi-by-unit",
            action="store_true",
            help="allow concurrent UB0/UB1 reads on A5 (DCMI only, default 16 workers)",
        )
        p.add_argument("--dcmi", metavar="ADAPTER.so", help="use optional native NPU adapter")
        p.add_argument(
            "--host-nl", action="store_true", help="interval NL reads, may consume counters"
        )
        p.add_argument("--baseline", type=float, metavar="SECONDS", help="measure idle rates first")
        p.add_argument("-o", "--output", help="save raw JSON (required for continuous record)")
        p.add_argument("--duration", type=float, help="seconds, excluding initial snapshot")
        if mode in ("stat", "record"):
            p.add_argument("command", nargs=argparse.REMAINDER, help="-- program [args...]")
        if mode == "record":
            p.add_argument("--phases", action="store_true", help="sample named C/C++ scopes")
            p.add_argument("--repeat", type=int, help="run COMMAND N times within one window")
        if mode != "stat":
            p.add_argument("--interval", type=float, help="minimum wait in seconds (default 1)")
            p.add_argument("--count", type=int, help="maximum completed windows")
    return root
