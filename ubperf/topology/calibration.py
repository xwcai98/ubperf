"""Learn unique UB endpoint pairs from isolated, externally verified transfers."""

import re

from ubperf.analysis.metrics import analyze
from ubperf.topology.inventory import validate
from ubperf.topology.matching import paired

# Each leg must scale with payload across independently measured windows.
MAX_SCALE_RATIO = 1.03


def calibrate(data, trace):
    probe = trace.get("probe") if isinstance(trace, dict) else None
    if not isinstance(probe, dict) or probe.get("verified") is not True:
        raise ValueError("need a verified probe trace")
    if trace.get("machine") != data["machine"]:
        raise ValueError("probe machine mismatch")
    windows = analyze(trace)
    sizes = probe.get("payloads")
    if (
        not isinstance(sizes, list)
        or len(sizes) != len(windows)
        or any(type(x) is not int or x <= 0 for x in sizes)
        or len(set(sizes)) < 2
    ):
        raise ValueError("need at least two distinct verified payload sizes")
    src, dst = probe.get("source"), probe.get("destination")
    if (
        not re.fullmatch(r"host|npu:[0-9]+", str(src))
        or not re.fullmatch(r"npu:[0-9]+", str(dst))
        or src == dst
    ):
        raise ValueError("invalid probe endpoints")
    rounds = []
    for window, size in zip(windows, sizes):
        if window["exit_code"]:
            raise ValueError("failed probe workload")
        rounds.append(paired(window["rows"], src, dst, size))
    if any(r.keys() != rounds[0].keys() for r in rounds):
        raise ValueError("unstable probe mapping or payload scaling")
    links = list(data["links"])
    for a, b in sorted(rounds[0]):
        ratios = [r[a, b] for r in rounds]
        if max(ratios) > min(ratios) * MAX_SCALE_RATIO:
            raise ValueError("unstable probe mapping or payload scaling")
        if not any({a, b} == {item["a"], item["b"]} for item in links):
            link = dict(a=a, b=b, rounds=len(windows), payloads=sizes)
            if len(rounds[0]) == 2:
                link["split"] = True
            links.append(link)
    return validate(dict(data, links=links))
