"""Normalize optional application measurements without inferring time from snapshots."""

import math
import re


def workload(spec, window):
    if not isinstance(spec, dict) or window.get("exit_code"):
        raise ValueError("invalid workload or failed run")
    device, direction = spec["device"], spec["direction"]
    size, ms = spec["bytes"], spec.get("elapsed_ms")
    label = spec.get("label", "")
    if (
        not isinstance(device, str)
        or not re.fullmatch(r"(host|npu):[0-9]+", device)
        or not any(row["port"].startswith(device + ":") for row in window["rows"])
        or direction not in ("tx", "rx")
        or type(size) is not int
        or size <= 0
        or not isinstance(label, str)
        or (ms is not None and (type(ms) not in (int, float) or not math.isfinite(ms) or ms <= 0))
    ):
        raise ValueError("invalid workload device, direction, bytes, label or elapsed_ms")
    return dict(device=device, direction=direction, bytes=size, elapsed_ms=ms, label=label)
