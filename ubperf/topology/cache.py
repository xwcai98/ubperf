"""Short-lived per-card discovery results. Counters and pairings are never cached."""

import json
import os
import sys
import time
from pathlib import Path

from ubperf.model import Port
from ubperf.output.storage import raw

MAX_AGE = 300


def card_ports(device, query, refresh=False):
    try:
        root = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
        boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        path = root / "ubperf" / f"ports-v1-{device}.json"
        if not refresh and path.is_file():
            data = json.loads(path.read_text(encoding="utf-8"))
            if data["boot"] == boot and 0 <= time.monotonic() - data["time"] < MAX_AGE:
                ports = {Port.parse(k): v for k, v in data["ports"].items()}
                if ports and all(
                    p.device == device and p.side == "npu" and v in ("up", "down")
                    for p, v in ports.items()
                ):
                    return ports
                raise ValueError("invalid cached NPU port list")
    except (ValueError, TypeError, KeyError, AttributeError) as error:
        print(f"Rebuilding NPU {device} cache: {error}", file=sys.stderr)
    except (OSError, RuntimeError) as error:
        print(f"Discovery cache unavailable: {error}", file=sys.stderr)
        return query(device)
    ports = query(device)
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        raw(
            path,
            dict(boot=boot, time=time.monotonic(), ports={str(k): v for k, v in ports.items()}),
        )
    except OSError as error:
        print(f"Cannot cache NPU {device}: {error}", file=sys.stderr)
    return ports
