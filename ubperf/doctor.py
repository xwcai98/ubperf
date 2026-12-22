"""Read-only readiness checks for individually selectable counter sources."""

import os

from . import pmu
from .backends import CaptureError, discover, npu_devices, read_port
from .dcmi import DcmiReader
from .model import Port


def check_source(side, adapter):
    if side in pmu.EVENTS:
        monitors = pmu.discover_pmus(**{side: "all"})
        with pmu.counters(monitors) as handles:
            pmu.snapshot(handles)
        return f"{len(monitors)} PMUs readable"
    if side == "host":
        ports = discover(npu=False)
        port = next((p for p, state in ports.items() if state == "up"), min(ports))
        read_port(port)
        return f"ubctl, {len(ports)} ports, read {port}"
    ids = npu_devices()
    reader = DcmiReader(adapter) if adapter else read_port
    port = Port("npu", min(ids), 0, 0)
    reader(port)
    return f"{'DCMI' if adapter else 'hccn_tool'}, {len(ids)} cards, read {port}"


def doctor(sources, adapter=None):
    failures = 0
    for side in sources:
        try:
            result = check_source(side, adapter or os.getenv("UBPERF_DCMI"))
            print(f"OK   {side:<5} {result}")
        except (OSError, CaptureError, ValueError) as error:
            print(f"FAIL {side:<5} {error}")
            failures += 1
    return 2 if failures else 0
