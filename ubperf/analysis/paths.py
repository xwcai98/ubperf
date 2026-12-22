"""Match simultaneous endpoint deltas. Traffic alone cannot prove a physical hop."""

from ubperf.analysis.flows import flow_groups
from ubperf.analysis.quality import pair_skew_ms
from ubperf.topology.inventory import validate


def association(a, b, calibrated):
    tx, rx = a["tx_business_bytes"], b["rx_business_bytes"]
    if not max(tx, rx):
        return None
    error = abs(tx - rx) / max(tx, rx)
    timing = {}
    if "before_midpoint_x2_ns" in a and "before_midpoint_x2_ns" in b:
        timing["skew_ms"] = pair_skew_ms(a, b)
    return dict(
        **timing,
        source=a["port"],
        target=b["port"],
        tx=tx,
        rx=rx,
        error=error,
        status=("mismatch" if error > 0.02 else "calibrated" if calibrated else "candidate"),
    )


def endpoints(row):
    return tuple(row["port"].split(":")[:2])


def match(rows, links):
    ports = {r["port"]: r for r in rows if r["side"] in ("host", "npu")}
    result = []
    bound = set()
    for link in links:
        a, b = link["a"], link["b"]
        bound.update((a, b))
        if a in ports and b in ports:
            for x, y in ((a, b), (b, a)):
                flow = association(ports[x], ports[y], True)
                if flow:
                    result.append(flow)
    # Candidate matches must be reciprocal and unique, including the reverse traffic.
    free = [p for p in ports.values() if p["port"] not in bound]
    possible = {}
    for a in free:
        for b in free:
            if endpoints(a) == endpoints(b) or a["side"] == b["side"] == "host":
                continue
            at, ar = a["tx_business_bytes"], a["rx_business_bytes"]
            bt, br = b["tx_business_bytes"], b["rx_business_bytes"]
            if max(at, ar) < 1048576:
                continue
            if all(abs(x - y) <= max(4096, 0.02 * max(x, y)) for x, y in ((at, br), (ar, bt))):
                possible.setdefault(a["port"], []).append(b["port"])
    for a, targets in possible.items():
        if len(targets) == 1 and possible.get(targets[0]) == [a]:
            flow = association(ports[a], ports[targets[0]], False)
            if flow and flow["status"] != "mismatch" and flow["tx"] >= 1048576:
                result.append(flow)
    return sorted(result, key=lambda f: -max(f["tx"], f["rx"]))


def attach(windows, topology=None):
    links = validate(topology)["links"] if topology is not None else []
    for w in windows:
        w["paths"] = match(w["rows"], links)
        w["flows"] = flow_groups(w["paths"])
        w["calibrated_pairs"] = len(links)
        if topology and topology.get("nvme"):
            w["pci_routes"] = topology["nvme"]


def annotate_probe(windows, probe):
    """Display known workload bytes only on a matching calibrated primary flow."""
    if not isinstance(probe, dict) or probe.get("verified") is not True:
        return
    sizes = probe.get("payloads")
    if not isinstance(sizes, list) or len(sizes) != len(windows):
        return
    for window, size in zip(windows, sizes):
        if not window["paths"] or window["exit_code"] or type(size) is not int or size <= 0:
            continue
        flow = window["paths"][0]
        if flow["status"] != "calibrated" or not size <= flow["tx"] <= size * 1.5:
            continue
        if all(
            flow[key].startswith(str(probe.get(field)) + ":")
            for key, field in (("source", "source"), ("target", "destination"))
        ):
            window["probe_bytes"] = size
