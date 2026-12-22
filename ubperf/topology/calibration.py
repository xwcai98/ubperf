"""Learn unique UB endpoint pairs from isolated, externally verified transfers."""

import re

from ubperf.analysis.metrics import analyze
from ubperf.topology.inventory import validate


def paired(rows, src, dst, size):
    # Other jobs can dominate unrelated ports. Require a unique end-to-end match
    # at the requested scale instead of selecting the two largest counters.
    sources = [r for r in rows if r["port"].startswith(src + ":")]
    targets = [r for r in rows if r["port"].startswith(dst + ":")]
    matches = []
    for a in sources:
        tx = a["tx_business_bytes"]
        if not size <= tx <= size * 1.5:
            continue
        for b in targets:
            rx = b["rx_business_bytes"]
            if size <= rx <= size * 1.5 and abs(tx - rx) <= 0.02 * max(tx, rx):
                matches.append((a, b))
    if len(matches) != 1:
        raise ValueError(f"{src} -> {dst}: expected one payload match, got {len(matches)}")
    return matches[0]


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
    pairs = set()
    ratios = []
    for window, size in zip(windows, sizes):
        if window["exit_code"]:
            raise ValueError("failed probe workload")
        a, b = paired(window["rows"], src, dst, size)
        tx, rx = a["tx_business_bytes"], b["rx_business_bytes"]
        ratios.append((tx + rx) / (2 * size))
        pairs.add((a["port"], b["port"]))
    if len(pairs) != 1 or max(ratios) > min(ratios) * 1.03:
        raise ValueError("unstable probe mapping or payload scaling")
    a, b = pairs.pop()
    links = list(data["links"])
    if not any({a, b} == {item["a"], item["b"]} for item in links):
        links.append(dict(a=a, b=b, rounds=len(windows), payloads=sizes))
    return validate(dict(data, links=links))
