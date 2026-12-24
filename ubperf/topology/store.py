"""Per-user, per-machine topology snapshots. Never run an active probe here."""

import os
import sys
import time
from pathlib import Path

from ubperf.model import Port
from ubperf.output.storage import raw
from ubperf.topology import inventory
from ubperf.topology.cache import MAX_AGE

INVENTORY = "topology.json"
CALIBRATION = "calibrated.json"
SELECTED = "selected.json"


def directory():
    root = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return root / "ubperf" / inventory.machine_key()


def _read(path):
    if path.is_file():
        try:
            return inventory.load(path, live=True)
        except (OSError, TypeError, ValueError, AttributeError, KeyError) as error:
            print(f"Ignoring {path}: {error}", file=sys.stderr)
    return None


def lookup(name=CALIBRATION):
    try:
        path = directory() / name
        data = _read(path)
        if name == CALIBRATION and data:
            known = _read(path.parent / INVENTORY)
            if known and not compatible(known, data):
                print(
                    "UB topology changed. Recalibrate before using cached links.", file=sys.stderr
                )
                return None
            if known and data.get("hccs") and known.get("numa") != data.get("numa"):
                data.pop("hccs")
        return data
    except (OSError, ValueError, RuntimeError) as error:
        print(f"Topology cache unavailable: {error}", file=sys.stderr)
        return None


def compatible(a, b):
    return (
        a["machine"] == b["machine"]
        and a["ports"].keys() == b["ports"].keys()
        and a.get("ub_pairs", []) == b.get("ub_pairs", [])
    )


def _merge(old, new):
    if old.get("hccs") and "hccs" not in new and old.get("numa") == new.get("numa"):
        new = dict(new, hccs=old["hccs"])
    links = {frozenset((link["a"], link["b"])): link for link in old["links"]}
    for link in new["links"]:
        links[frozenset((link["a"], link["b"]))] = link
    return inventory.validate(dict(new, links=list(links.values())))


def _write(folder, data, kind):
    if kind == SELECTED:
        raw(folder / SELECTED, data)
        return
    previous = _read(folder / CALIBRATION)
    if kind == INVENTORY:
        (folder / SELECTED).unlink(missing_ok=True)
        if previous and not compatible(previous, data):
            print("UB topology changed. Run topo probe to recalibrate.", file=sys.stderr)
            (folder / CALIBRATION).unlink()
        clean = dict(data, links=[])
        clean.pop("failures", None)
        clean.pop("hccs", None)
        raw(folder / INVENTORY, clean)
        if previous and compatible(previous, data):
            previous = _merge(previous, dict(data, links=[], failures=previous.get("failures", [])))
            raw(folder / CALIBRATION, previous)
        if not data["links"] and not data.get("hccs"):
            return
    else:
        known = _read(folder / INVENTORY)
        if known and data.get("hccs") and known.get("numa") != data.get("numa"):
            raise ValueError("NUMA inventory changed; run topo discover")
        if known and not compatible(known, data):
            raise ValueError("inventory changed; rediscover and recalibrate")
    if previous and compatible(previous, data):
        data = _merge(previous, data)
    elif previous and kind != INVENTORY:
        raise ValueError("cached port set differs; run topo discover first")
    raw(folder / CALIBRATION, data)


def remember(data, kind=CALIBRATION):
    """Serialize concurrent updates and keep explicit user exports independent."""
    try:
        import fcntl

        if data["machine"] != inventory.machine_key():
            return
        folder = directory()
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (folder / ".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            _write(folder, inventory.validate(data), kind)
    except (ImportError, OSError, ValueError, RuntimeError) as error:
        print(f"Topology cache not updated: {error}", file=sys.stderr)


def selected(ports):
    """Reuse a recent scoped snapshot only for the same port states and boot."""
    try:
        path = directory() / SELECTED
        if not path.is_file() or not 0 <= time.time() - path.stat().st_mtime < MAX_AGE:
            return None
        data = _read(path)
        if data and data["ports"] == {str(p): state for p, state in ports.items()}:
            if data.get("boot") == Path("/proc/sys/kernel/random/boot_id").read_text().strip():
                return {k: v for k, v in data.items() if k != "boot"}
    except (OSError, ValueError, RuntimeError):
        pass
    return None


def remember_selected(data):
    try:
        boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    except OSError:
        return
    remember(dict(data, boot=boot), SELECTED)


def matches_ports(data, observed, selected):
    """Compare before unit/port filtering. Do not require Host access for NPU-only jobs."""
    if not {str(port) for port in selected} <= data["ports"].keys():
        return False
    devices = {(port.side, port.device) for port in observed}
    expected = {p for p in map(Port.parse, data["ports"]) if (p.side, p.device) in devices}
    return expected == observed.keys()
