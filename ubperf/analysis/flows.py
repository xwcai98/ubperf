"""Group measured port pairs by direction. Infer at most one intermediate device."""

from collections import defaultdict


def device(port):
    return port.rsplit(":", 2)[0]


def flow_groups(paths):
    """Refer to existing path indices so both views use the same measurements."""
    groups = defaultdict(list)
    incoming = defaultdict(list)
    outgoing = defaultdict(list)
    reverse = {}
    for i, flow in enumerate(paths):
        if flow["status"] != "calibrated":
            continue
        a, b = flow["source"], flow["target"]
        src, dst = device(a), device(b)
        groups[src, dst].append([i])
        reverse[a, b] = flow["tx"]
        if src.startswith("npu:"):
            incoming[dst].append(i)
        if dst.startswith("npu:"):
            outgoing[src].append(i)

    # A unique volume match must hold in both directions of the lookup.
    # Do not join a return flow to an unrelated forward transfer.
    matches = defaultdict(list)
    for mid in incoming.keys() & outgoing.keys():
        for i in incoming[mid]:
            left = paths[i]
            for j in outgoing[mid]:
                right = paths[j]
                if device(left["source"]) == device(right["target"]):
                    continue
                rx, tx = left["rx"], right["tx"]
                if abs(rx - tx) > 0.02 * max(rx, tx):
                    continue
                back_in = reverse.get((left["target"], left["source"]), 0)
                back_out = reverse.get((right["target"], right["source"]), 0)
                if (rx - back_in) * (tx - back_out) <= 0:
                    continue
                if min(max(rx, back_in), max(tx, back_out)) < 1 << 20:
                    continue
                matches[i].append(j)
                matches[j].append(i)

    for i, left in enumerate(paths):
        peers = matches.get(i, [])
        if len(peers) != 1 or len(matches[peers[0]]) != 1:
            continue
        j = peers[0]
        right = paths[j]
        if device(left["target"]) == device(right["source"]):
            groups[device(left["source"]), device(right["target"])].append([i, j])

    def rank(item):
        _, routes = item
        return sum(paths[r[0]]["tx"] for r in routes), len(routes), max(map(len, routes))

    return [
        dict(source=src, target=dst, routes=routes)
        for (src, dst), routes in sorted(groups.items(), key=rank, reverse=True)
    ]
