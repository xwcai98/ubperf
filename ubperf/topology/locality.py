"""Optional sysfs locality data. NUMA affinity does not establish UB port pairs."""

import re
from pathlib import Path


def read(path):
    try:
        return path.read_text().strip()
    except OSError:
        return ""


def locality(nics, root=Path("/sys")):
    nodes = {}
    for node in (root / "devices/system/node").glob("node[0-9]*"):
        cpus = read(node / "cpulist")
        if not cpus or not re.fullmatch(r"[0-9,-]+", cpus):
            continue
        cpu = re.split("[-,]", cpus)[0]
        package = read(root / f"devices/system/cpu/cpu{cpu}/topology/physical_package_id")
        distances = read(node / "distance").split()
        if package.isdecimal() and all(s.isdecimal() for s in distances):
            nodes[node.name[4:]] = dict(socket=int(package), distances=list(map(int, distances)))

    for nic in nics.values():
        details = {}
        for interface in nic["interfaces"]:
            if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.:-]*", interface):
                continue
            rdma = root / "class/infiniband" / interface
            device = rdma / "device"
            if not device.exists():
                continue
            info = {}
            controller = re.search(r"/ub_bus_controller([0-9]+)/", str(device.resolve()))
            if controller:
                info["controller"] = int(controller[1])
            numa = read(device / "numa") or read(device / "numa_node")
            if re.fullmatch(r"0x[0-9a-fA-F]+|[0-9]+", numa):
                info["numa"] = int(numa, 16 if numa.startswith("0x") else 10)
            info["net"] = sorted(p.name for p in (device / "net").glob("*"))
            info["states"] = [
                read(port / "state").partition(":")[2].strip() or "UNKNOWN"
                for port in sorted((rdma / "ports").glob("[0-9]*"))
            ]
            details[interface] = info
        if details:
            nic["details"] = details
    return nodes


def nvme_details(routes, root=Path("/sys")):
    """One PCIe endpoint per controller, regardless of namespace count."""
    result = {}
    for name in routes:
        controller = root / "class/nvme" / name
        device = controller / "device"
        info = {}
        node = read(device / "numa_node")
        if node.isdecimal():
            info["numa"] = int(node)
        for key, path in (
            ("model", controller / "model"),
            ("speed", device / "current_link_speed"),
            ("width", device / "current_link_width"),
        ):
            value = read(path)
            if value and value != "Unknown":
                info[key] = value
        if info:
            result[name] = info
    return result


def validate_locality(data):
    details = data.get("nvme_details", {})
    if not isinstance(details, dict):
        raise ValueError("invalid NVMe metadata")
    for name, info in details.items():
        if (
            name not in data.get("nvme", {})
            or not isinstance(info, dict)
            or ("numa" in info and (type(info["numa"]) is not int or info["numa"] < 0))
            or any(not isinstance(info.get(k, ""), str) for k in ("model", "speed", "width"))
        ):
            raise ValueError("invalid NVMe controller")
    nodes = data.get("numa", {})
    if not isinstance(nodes, dict):
        raise ValueError("invalid NUMA inventory")
    for name, node in nodes.items():
        if (
            not isinstance(name, str)
            or not name.isdecimal()
            or not isinstance(node, dict)
            or type(node.get("socket")) is not int
            or node["socket"] < 0
            or not isinstance(node.get("distances"), list)
            or any(type(d) is not int or d < 0 for d in node["distances"])
        ):
            raise ValueError("invalid NUMA node")
    for nic in data.get("nics", {}).values():
        details = nic.get("details", {})
        if not isinstance(details, dict):
            raise ValueError("invalid NIC details")
        for name, info in details.items():
            if name not in nic["interfaces"] or not isinstance(info, dict):
                raise ValueError("invalid NIC interface")
            for key in ("numa", "controller"):
                if key in info and (type(info[key]) is not int or info[key] < 0):
                    raise ValueError("invalid NIC locality")
            for key in ("net", "states"):
                if not isinstance(info.get(key), list) or any(
                    not isinstance(s, str) or not re.fullmatch(r"[a-zA-Z0-9_.:-]+", s)
                    for s in info[key]
                ):
                    raise ValueError("invalid NIC metadata")
