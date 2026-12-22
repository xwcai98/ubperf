"""Inventory and independently measured UB endpoint pairs. No route guessing."""

import hashlib
import json
import re
from pathlib import Path

from ubperf.model import Port

SCHEMA = "ubperf/topology/1"


def machine_key():
    identity = Path("/etc/machine-id").read_text().strip()
    if not identity:
        raise ValueError("empty machine-id")
    return hashlib.sha256(("ubperf:" + identity).encode()).hexdigest()[:24]


def inventory():
    from ubperf.collectors.backends import discover
    from ubperf.collectors.commands import run

    ports = {str(p): state for p, state in discover().items()}
    routes = {}
    for device in sorted(Path("/sys/class/nvme").glob("nvme[0-9]*")):
        route = [
            part
            for part in device.resolve(strict=True).parts
            if re.fullmatch(r"[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]", part)
        ]
        if route:
            routes[device.name] = route
    # npu-smi confirms device-level reachability only.
    peers = []
    for line in run(["npu-smi", "info", "-t", "topo"]).splitlines():
        tokens = line.split()
        if tokens and re.fullmatch("NPU[0-9]+", tokens[0]):
            src = int(tokens[0][3:])
            peers.extend(
                [src, dst] for dst, kind in enumerate(tokens[1:]) if src < dst and kind == "UB"
            )
    return dict(
        schema=SCHEMA, machine=machine_key(), ports=ports, nvme=routes, ub_pairs=peers, links=[]
    )


def validate(data):
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        raise ValueError("invalid topology schema")
    if not re.fullmatch("[0-9a-f]{24}", str(data.get("machine", ""))):
        raise ValueError("invalid topology machine identity")
    if not isinstance(data.get("ports"), dict) or not isinstance(data.get("links"), list):
        raise ValueError("invalid topology inventory")
    routes = data.get("nvme", {})
    if not isinstance(routes, dict) or any(
        not re.fullmatch(r"nvme[0-9]+", dev)
        or not isinstance(route, list)
        or not route
        or any(
            not isinstance(part, str)
            or not re.fullmatch(r"[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]", part)
            for part in route
        )
        for dev, route in routes.items()
    ):
        raise ValueError("invalid PCIe route")
    if not isinstance(data.get("ub_pairs", []), list):
        raise ValueError("invalid UB pair list")
    ports = {name: Port.parse(name) for name in data["ports"]}
    seen = set()
    for link in data["links"]:
        if not isinstance(link, dict) or any(
            not isinstance(link.get(k), str) or link[k] not in ports for k in ("a", "b")
        ):
            raise ValueError("unknown topology endpoint")
        a, b = ports[link["a"]], ports[link["b"]]
        if b.side != "npu" or (a.side == "npu" and a.device == b.device):
            raise ValueError("invalid endpoint pair")
        if any(p in seen for p in (a, b)):
            raise ValueError(f"conflicting port mapping {a} / {b}")
        seen.update((a, b))
        if type(link.get("rounds")) is not int or link["rounds"] < 2:
            raise ValueError("insufficient calibration evidence")
    return data


def load(path, live=False):
    data = validate(json.loads(Path(path).read_text(encoding="utf-8")))
    if live and data["machine"] != machine_key():
        raise ValueError("topology belongs to a different host")
    return data


def show(data):
    print(
        f"{len(data['ports'])} UB ports | {len(data.get('ub_pairs', []))} UB device pairs | {len(data['links'])} calibrated port pairs"
    )
    for device, route in data.get("nvme", {}).items():
        print(device, " <- ".join(reversed(route)))
    for link in data["links"]:
        print(f"{link['a']} <-> {link['b']}   {link['rounds']} verified windows")


def select_pair(data, pair):
    names = pair.split(",")
    if (
        len(names) != 2
        or len(set(names)) != 2
        or not all(re.fullmatch(r"host|npu:[0-9]+", n) for n in names)
    ):
        raise ValueError("expected --pair host,npu:0 or npu:0,npu:1")
    targets = []
    for link in data["links"]:
        ports = (link["a"], link["b"])
        if all(any(p.startswith(n + ":") for p in ports) for n in names):
            targets.extend(ports)
    if not targets:
        raise ValueError(f"no calibrated port pair for {pair}")
    return targets
