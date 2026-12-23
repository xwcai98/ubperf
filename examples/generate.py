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
    trace = json.loads((data / "nds.json").read_text(encoding="utf-8"))
    for raw, window in zip(trace["windows"], analyze(trace)):
        op = raw["nds"]
        action = {"read": "读", "write": "写"}[op["operation"]]
        if op["validation"] != "PASS" or op["total_bytes"] != op["requests"] * op["request_bytes"]:
            raise ValueError("invalid NDS benchmark result")
        caption = f"NDS 异步{action} · {op['nvme']} · NPU {op['npu']} · {op['total_bytes'] / 2**30:g} GiB"
        window.update(caption=caption, scene="flow", nds=op)
        windows.append(window)
    trace = json.loads((data / "aiv/host-write.json").read_text(encoding="utf-8"))
    (window,) = analyze(trace)
    window.update(
        caption="AIV 写入 Host · NPU 0 · 128 MiB × 8",
        scene="flow",
        aiv_write=dict(npu=0, date=trace["created"][:10]),
    )
    windows.append(window)
    for op, action in (("read", "读"), ("write", "写")):
        for mode, label in (("single", "单口"), ("dual", "双口")):
            trace = json.loads((data / "urma" / f"{mode}-{op}.json").read_text(encoding="utf-8"))
            (window,) = analyze(trace)
            run = trace["urma"]
            prefix = f"{op.upper()} {run['bytes']} bytes {run['aiv']} AIV "
            result = run["result"]
            if run["direction"] != op.upper() or not result.startswith(prefix) or not result.endswith(" GiB/s PASS"):
                raise ValueError(f"invalid URMA result for {mode}-{op}")
            ms, speed = result[len(prefix) : -len(" GiB/s PASS")].split(" ms ")
            window.update(
                caption=f"AIV URMA {action} Host · {label} · {run['aiv']} AIV",
                scene="flow",
                urma=dict(read=op == "read", size=run["bytes"], ms=float(ms), speed=float(speed)),
            )
            windows.append(window)
    attach(windows, topology)
    html(HERE / "report.html", windows, topology=topology)


if __name__ == "__main__":
    generate()
