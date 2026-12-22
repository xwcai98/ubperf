"""Rebuild the standalone gallery from independent, measured traces."""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

SCENES = (
    ("aiv/fanout.json", "AIV 双目标直发 · 每卡 512 MiB", "physical"),
    ("d2d-async.json", "D2D 多卡分流 · aclrtMemcpyAsync · 128 MiB × 32", "flow"),
    ("d2d-sync.json", "D2D 同步拷贝 · aclrtMemcpy · 128 MiB × 16", "flow"),
)


def generate():
    from ubperf.analysis.metrics import analyze
    from ubperf.analysis.paths import attach
    from ubperf.output import html
    from ubperf.topology.inventory import load

    data = HERE / "data"
    topology = load(data / "topology.json")
    windows = []
    for filename, caption, view in SCENES:
        trace = json.loads((data / filename).read_text(encoding="utf-8"))
        (window,) = analyze(trace)
        window.update(caption=caption, scene=view)
        windows.append(window)
    attach(windows, topology)
    html(HERE / "report.html", windows, topology=topology)


if __name__ == "__main__":
    generate()
