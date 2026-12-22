"""Learn unique UB endpoint pairs from isolated, externally verified transfers."""

import re

from ubperf.analysis.metrics import analyze
from ubperf.topology.coverage import link_pair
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
    source, target = next(iter(rounds[0]))
    pair = link_pair(dict(a=source, b=target))
    links = list(data["links"])
    previous = {
        (link["a"], link["b"]) for link in links if link.get("split") and link_pair(link) == pair
    }
    if previous and (len(rounds[0]) != 2 or not previous.issubset(rounds[0])):
        raise ValueError("conflicting Host split; check the existing topology")
    # Both legs must carry evidence from the same probe, including a repaired leg.
    if len(rounds[0]) == 2:
        links = [link for link in links if (link["a"], link["b"]) not in rounds[0]]
    for a, b in sorted(rounds[0]):
        ratios = [r[a, b] for r in rounds]
        if max(ratios) > min(ratios) * MAX_SCALE_RATIO:
            raise ValueError("unstable probe mapping or payload scaling")
        if not any({a, b} == {item["a"], item["b"]} for item in links):
            link = dict(a=a, b=b, rounds=len(windows), payloads=sizes)
            if len(rounds[0]) == 2:
                link["split"] = True
            links.append(link)
    result = dict(data, links=links)
    if data.get("failures"):
        result["failures"] = [f for f in data["failures"] if (f["a"], f["b"]) != pair]
    return validate(result)
