"""Inventory and independently measured UB endpoint pairs. No route guessing."""

import hashlib
import json
import re
from pathlib import Path

from ubperf.model import Port
from ubperf.topology import pcie
from ubperf.topology.coverage import coverage
from ubperf.topology.locality import locality, nvme_details, validate_locality

SCHEMA = "ubperf/topology/1"


def machine_key():
    identity = Path("/etc/machine-id").read_text().strip()
    if not identity:
        raise ValueError("empty machine-id")
    return hashlib.sha256(("ubperf:" + identity).encode()).hexdigest()[:24]


def device_topology(output):
    """Read npu-smi device relationships independently of measured port pairs."""
    columns = []
    peers = set()
    interfaces = {}
    neighbors = {}
    nic_peers = {}
    for line in output.splitlines():
        fields = line.split()
        if not fields:
            continue
        name, *cells = fields
        if re.fullmatch(r"NIC[0-9]+:", name):
            interfaces[name[:-1]] = cells
            continue
        if not re.fullmatch(r"(?:NPU|NIC)[0-9]+", name):
            continue
        if cells and re.fullmatch(r"(?:NPU|NIC)[0-9]+|CPU", cells[0]):
            columns = fields
            for column in columns:
                if re.fullmatch(r"NIC[0-9]+", column):
                    neighbors.setdefault(column, set())
            continue
        for other, kind in zip(columns, cells):
            if name in neighbors and other in neighbors and name != other:
                nic_peers.setdefault(name, {})[other] = kind
            if kind != "UB":
                continue
            if name.startswith("NPU") and other.startswith("NPU"):
                a, b = int(name[3:]), int(other[3:])
                if a < b:
                    peers.add((a, b))
            elif name.startswith("NPU") and other in neighbors:
                neighbors[other].add(int(name[3:]))
            elif name in neighbors and other.startswith("NPU"):
                neighbors[name].add(int(other[3:]))
    nics = {
        nic: dict(interfaces=interfaces.get(nic, []), ub_npus=sorted(ids))
        for nic, ids in neighbors.items()
    }
    for nic, relations in nic_peers.items():
        nics[nic]["peers"] = relations
    return [list(pair) for pair in sorted(peers)], nics


def inventory(ports=None):
    from ubperf.collectors.backends import discover
    from ubperf.collectors.commands import run

    if ports is None:
        ports = discover()
    ports = {str(p): state for p, state in ports.items()}
    routes = {}
    for device in sorted(Path("/sys/class/nvme").glob("nvme[0-9]*")):
        route = [
            part
            for part in device.resolve(strict=True).parts
            if re.fullmatch(r"[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]", part)
        ]
        if route:
            routes[device.name] = route
    peers, nics = device_topology(run(["npu-smi", "info", "-t", "topo"]))
    return dict(
        schema=SCHEMA,
        machine=machine_key(),
        ports=ports,
        nvme=routes,
        nvme_details=nvme_details(routes),
        pcie_ports=pcie.snapshot(routes),
        ub_pairs=peers,
        nics=nics,
        numa=locality(nics),
        links=[],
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
    if not isinstance(data.get("ub_pairs", []), list) or any(
        not isinstance(pair, list)
        or len(pair) != 2
        or any(type(i) is not int or i < 0 for i in pair)
        or pair[0] == pair[1]
        for pair in data.get("ub_pairs", [])
    ):
        raise ValueError("invalid UB pair list")
    ports = {name: Port.parse(name) for name in data["ports"]}
    nics = data.get("nics", {})
    if not isinstance(nics, dict):
        raise ValueError("invalid NIC inventory")
    for name, nic in nics.items():
        if (
            not isinstance(name, str)
            or not re.fullmatch(r"NIC[0-9]+", name)
            or not isinstance(nic, dict)
            or not isinstance(nic.get("interfaces"), list)
            or any(
                not isinstance(i, str) or not re.fullmatch(r"[a-zA-Z0-9_.:-]+", i)
                for i in nic["interfaces"]
            )
            or not isinstance(nic.get("ub_npus"), list)
            or any(type(i) is not int or i < 0 for i in nic["ub_npus"])
            or len(set(nic["ub_npus"])) != len(nic["ub_npus"])
        ):
            raise ValueError("invalid NIC topology")
        relations = nic.get("peers", {})
        if not isinstance(relations, dict) or any(
            other not in nics
            or other == name
            or not isinstance(kind, str)
            or not re.fullmatch("[A-Za-z0-9_-]+", kind)
            for other, kind in relations.items()
        ):
            raise ValueError("invalid NIC relationship")
    pcie.validate_ports(data)
    validate_locality(data)
    if "hccs" in data:
        from ubperf.topology import hccs

        hccs.check(data)
    failures = data.get("failures", [])
    if not isinstance(failures, list) or any(
        not isinstance(f, dict)
        or any(type(f.get(k)) is not int or f[k] < 0 for k in ("a", "b"))
        or not isinstance(f.get("reason"), str)
        for f in failures
    ):
        raise ValueError("invalid probe failures")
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
        if type(link.get("split", False)) is not bool or (link.get("split") and a.side != "host"):
            raise ValueError("invalid split link")
        if type(link.get("rounds")) is not int or link["rounds"] < 2:
            raise ValueError("insufficient calibration evidence")
    return data


def load(path, live=False):
    data = validate(json.loads(Path(path).read_text(encoding="utf-8")))
    if live and data["machine"] != machine_key():
        raise ValueError("topology belongs to a different host")
    return data


def refresh(data):
    fresh = inventory()
    if fresh["machine"] != data["machine"] or fresh["ports"].keys() != data["ports"].keys():
        raise ValueError("host or UB ports changed; discover and calibrate again")
    if fresh.get("ub_pairs", []) != data.get("ub_pairs", []):
        raise ValueError("UB connections changed; discover and calibrate again")
    if data.get("numa") != fresh.get("numa"):
        data = {k: v for k, v in data.items() if k != "hccs"}
    return validate({**data, **fresh, "links": data["links"]})


def show(data):
    print(
        f"{len(data['ports'])} UB ports | {len(data.get('ub_pairs', []))} NPU pairs via UB | {len(data['links'])} calibrated port pairs"
    )
    if "hccs" in data:
        print("HCCS: cross-socket CPU reads verified (HHA rx_outer), physical ports unknown")
    summary = coverage(data)
    for kind in ("peer", "host"):
        group = summary[kind]
        print(
            f"{kind}: {group['complete']}/{group['total']} device pairs covered, "
            f"{group['port_pairs']} calibrated port pairs"
        )
        for entry in group["pending"]:
            a, b = entry["a"], entry["b"]
            state = "partial" if entry["partial"] else "pending"
            print(f"  {kind} {a}/{b} {state} {entry['reason']}".rstrip())
    nic = summary["nic"]
    if nic["total"]:
        print(f"NIC/NPU: {nic['reachable']}/{nic['total']} UB reachable (device level)")
    for name, nic in data.get("nics", {}).items():
        peers = ", ".join(f"NPU{i}" for i in nic["ub_npus"])
        print(f"{name} {' '.join(nic['interfaces'])} | UB: {peers or '-'}")
        for interface, info in nic.get("details", {}).items():
            node = info.get("numa", "-")
            socket = data.get("numa", {}).get(str(node), {}).get("socket", "-")
            print(
                f"  {interface} {' '.join(info['net'])} {' '.join(info['states'])} | controller {info.get('controller', '-')} NUMA {node} CPU {socket}"
            )
        if nic.get("peers"):
            print("  " + " ".join(f"{peer}={kind}" for peer, kind in nic["peers"].items()))
    for node, info in data.get("numa", {}).items():
        print(f"CPU {info['socket']} NUMA {node} | distances {info['distances']}")
    paths = pcie.paths(data)
    for device, route in data.get("nvme", {}).items():
        print(device, " <- ".join(reversed(route)))
        for hop in paths[device]:
            shared = ", ".join(hop["shared"]) if len(hop["shared"]) > 1 else ""
            print(
                f"  {hop['down']} max {hop['device']} — {hop['actual']} — "
                f"{hop['up']} max {hop['port']} | {hop['status']}",
                shared,
            )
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
