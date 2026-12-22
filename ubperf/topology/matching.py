"""Match UB counters within one probe window. See docs/topology.md."""

# Allow counter overhead, but exclude traffic far above the probe payload.
MAX_PAYLOAD_RATIO = 1.5
SINGLE_ERROR = 0.02
# A background trickle must not count as a second leg. Nearly equal legs
# need tighter agreement and a gap larger than the observed mismatch.
MIN_LEG_SHARE = 0.25
SPLIT_ERROR = 0.001
GAP_FACTOR = 4
NOISE_FLOOR_BYTES = 4096


def paired(rows, src, dst, size):
    """Return a unique full-size pair or a verified two-way Host split."""
    sources = [r for r in rows if r["port"].startswith(src + ":")]
    targets = [r for r in rows if r["port"].startswith(dst + ":")]
    matches = {}
    for a in sources:
        tx = a["tx_business_bytes"]
        for b in targets:
            rx = b["rx_business_bytes"]
            if (
                size <= min(tx, rx)
                and max(tx, rx) <= size * MAX_PAYLOAD_RATIO
                and abs(tx - rx) <= SINGLE_ERROR * max(tx, rx)
            ):
                matches[a["port"], b["port"]] = (tx + rx) / (2 * size)
    if len(matches) == 1:
        return matches
    if not matches and src == "host":
        return host_split(sources, targets, size)
    raise ValueError(f"{src} -> {dst}: expected one payload match, got {len(matches)}")


def host_split(sources, targets, size):
    # Only accept two substantial legs on one CPU. Similar byte counts must
    # distinguish the two permutations; the ordinary 2% tolerance is too wide.
    tx = {
        r["port"]: r["tx_business_bytes"]
        for r in sources
        if r["tx_business_bytes"] >= size * MIN_LEG_SHARE
    }
    rx = {
        r["port"]: r["rx_business_bytes"]
        for r in targets
        if r["rx_business_bytes"] >= size * MIN_LEG_SHARE
    }
    if (
        len(tx) != 2
        or len(rx) != 2
        or len({p.split(":")[1] for p in tx}) != 1
        or not all(size <= sum(side.values()) <= 1.5 * size for side in (tx, rx))
    ):
        raise ValueError("expected one payload match or two Host paths with matching totals")
    # Two nearly equal flows may both satisfy a relative tolerance. Require a
    # fourfold separation margin on both devices as well as the absolute floor.
    left = sorted(tx, key=tx.get)
    right = sorted(rx, key=rx.get)
    gap = min(tx[left[1]] - tx[left[0]], rx[right[1]] - rx[right[0]])
    pairs = {}
    for a, b in zip(left, right):
        error = abs(tx[a] - rx[b])
        if error > SPLIT_ERROR * max(tx[a], rx[b]) or gap <= GAP_FACTOR * max(
            NOISE_FLOOR_BYTES, error
        ):
            raise ValueError("ambiguous Host split: port counts do not identify two unique pairs")
        pairs[a, b] = (tx[a] + rx[b]) / (2 * size)
    return pairs
