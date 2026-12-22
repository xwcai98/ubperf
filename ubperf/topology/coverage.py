"""Count calibrated device pairs separately from physical port pairs."""

from collections import Counter
from itertools import combinations

from ubperf.model import Port


def link_pair(link):
    a, b = Port.parse(link["a"]), Port.parse(link["b"])
    if a.side == "host":
        return b.device, b.device
    return tuple(sorted((a.device, b.device)))


def states(links):
    result = {}
    split = Counter()
    for link in links:
        pair = link_pair(link)
        if link.get("split"):
            split[pair] += 1
        else:
            result[pair] = "complete"
    for pair, count in split.items():
        result[pair] = "complete" if count == 2 else "partial"
    return result


def uncalibrated(pairs, links, failures=()):
    status = states(links)
    retry = {(f["a"], f["b"]) for f in failures}
    return [pair for pair in pairs if status.get(pair) != "complete" or pair in retry]


def coverage(data):
    cards = sorted({Port.parse(p).device for p in data["ports"] if p.startswith("npu:")})
    status = states(data["links"])
    failures = {(f["a"], f["b"]): f["reason"] for f in data.get("failures", [])}
    result = {}
    for kind, pairs in (
        ("peer", list(combinations(cards, 2))),
        (
            "host",
            [(i, i) for i in cards] if any(p.startswith("host:") for p in data["ports"]) else [],
        ),
    ):
        pending = [
            dict(a=a, b=b, partial=status.get((a, b)) == "partial", reason=failures.get((a, b), ""))
            for a, b in pairs
            if status.get((a, b)) != "complete" or (a, b) in failures
        ]
        side = "host" if kind == "host" else "npu"
        port_pairs = sum(link["a"].startswith(side + ":") for link in data["links"])
        result[kind] = dict(
            total=len(pairs),
            complete=len(pairs) - len(pending),
            port_pairs=port_pairs,
            pending=pending,
        )
    nics = data.get("nics", {})
    result["nic"] = dict(
        total=len(nics) * len(cards),
        reachable=sum(len(set(nic["ub_npus"]).intersection(cards)) for nic in nics.values()),
    )
    return result
