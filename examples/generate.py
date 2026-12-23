"""Rebuild the standalone gallery from independent, measured traces."""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

SCENES = (
    ("aiv/fanout.json", "AIV 双目标直发 · 每卡 512 MiB", "physical", 1024),
    ("d2d-async.json", "D2D 多卡分流 · aclrtMemcpyAsync · 128 MiB × 32", "flow", 4096),
    ("d2d-sync.json", "D2D 同步拷贝 · aclrtMemcpy · 128 MiB × 16", "flow", 2048),
)


def generate():
    from ubperf.analysis.metrics import analyze
    from ubperf.analysis.paths import attach
    from ubperf.analysis.workload import workload
    from ubperf.output import html
    from ubperf.topology.inventory import load

    data = HERE / "data"
    topology = load(data / "topology.json")
    windows = []
    for filename, caption, view, mib in SCENES:
        trace = json.loads((data / filename).read_text(encoding="utf-8"))
        (window,) = analyze(trace)
        window.update(caption=caption, scene=view)
        window["workload"] = workload(dict(device="npu:0", direction="tx", bytes=mib << 20), window)
        windows.append(window)
    trace = json.loads((data / "nds.json").read_text(encoding="utf-8"))
    for raw, window in zip(trace["windows"], analyze(trace)):
        op = raw["nds"]
        action = {"read": "读", "write": "写"}[op["operation"]]
        if op["validation"] != "PASS" or op["total_bytes"] != op["requests"] * op["request_bytes"]:
            raise ValueError("invalid NDS benchmark result")
        caption = f"NDS 异步{action} · {op['nvme']} · NPU {op['npu']} · {op['total_bytes'] / 2**30:g} GiB"
        window.update(caption=caption, scene="flow", nds=op)
        window["workload"] = workload(
            dict(
                device=f"npu:{op['npu']}",
                direction="rx" if op["operation"] == "read" else "tx",
                bytes=op["total_bytes"],
                elapsed_ms=op["total_ms"],
                label=caption,
            ),
            window,
        )
        windows.append(window)
    trace = json.loads((data / "aiv/host-write.json").read_text(encoding="utf-8"))
    (window,) = analyze(trace)
    window.update(
        caption="AIV 写入 Host · NPU 0 · 128 MiB × 8",
        scene="flow",
        workload=workload(
            dict(device="npu:0", direction="tx", bytes=1 << 30, label="AIV 写入 Host"), window
        ),
    )
    windows.append(window)
    for op, action in (("read", "读"), ("write", "写")):
        for mode, label in (("single", "单口"), ("dual", "双口")):
            trace = json.loads((data / "urma" / f"{mode}-{op}.json").read_text(encoding="utf-8"))
            (window,) = analyze(trace)
            run = trace["urma"]
            if run["direction"] != op.upper() or not run["result"].endswith(" PASS"):
                raise ValueError("unexpected URMA direction")
            window.update(caption=f"AIV URMA {action} Host · {label} · {run['aiv']} AIV", scene="flow")
            windows.append(window)
    attach(windows, topology)
    html(HERE / "report.html", windows, topology=topology)


if __name__ == "__main__":
    generate()
