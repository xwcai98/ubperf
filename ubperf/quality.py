"""Timing diagnostics for a window and its UB endpoint pairs."""

# A warning threshold for read overhead, not a hardware accuracy guarantee.
SPAN_FRACTION = 0.25


def timing(window):
    spans = []
    boundaries = {}
    for key in ("before", "after"):
        snapshot = window[key]
        reads = [r for layers in snapshot.values() for r in layers.values()]
        spans.append(max(r["end"] for r in reads) - min(r["begin"] for r in reads))
        for port, layers in snapshot.items():
            # Use the same counter and midpoint as the UB rate calculation.
            sample = layers.get("dl") or layers.get("stat")
            if sample:
                boundaries.setdefault(port, []).append(sample["begin"] + sample["end"])
    elapsed = window["stop"] - window["start"]
    span = max(spans)
    return dict(
        duration=elapsed / 1e9, span_ms=span / 1e6, wide_span=span > elapsed * SPAN_FRACTION
    ), boundaries


def pair_skew_ms(left, right):
    """Maximum start/end offset, using twice the midpoint to avoid float truncation."""
    return (
        max(abs(left[k] - right[k]) for k in ("before_midpoint_x2_ns", "after_midpoint_x2_ns"))
        / 2e6
    )
