"""Compare PCIe negotiation with both ends of each external NVMe link."""

import re
from collections import defaultdict
from pathlib import Path

from ubperf.topology.locality import read

# Signalling rates in GT/s. Gen6 and later use a different framing scheme.
RATES = (2.5, 5, 8, 16, 32, 64, 128)
WIDTHS = (1, 2, 4, 8, 12, 16, 32)


def snapshot(routes, root=Path("/sys")):
    ports = {}
    for bdf in sorted({addr for route in routes.values() for addr in route}):
        device = root / "bus/pci/devices" / bdf
        fields = {}
        for prefix in ("max", "current"):
            speed = read(device / (prefix + "_link_speed"))
            width = read(device / (prefix + "_link_width"))
            match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?) GT/s(?: PCIe)?", speed)
            if match and float(match[1]) in RATES:
                fields[prefix + "_rate"] = float(match[1])
            if width.isdecimal() and int(width) in WIDTHS:
                fields[prefix + "_width"] = int(width)
        if fields:
            ports[bdf] = fields
    return ports


def validate_ports(data):
    ports = data.get("pcie_ports", {})
    devices = {addr for route in data.get("nvme", {}).values() for addr in route}
    if not isinstance(ports, dict):
        raise ValueError("invalid PCIe ports")
    for bdf, fields in ports.items():
        if bdf not in devices or not isinstance(fields, dict):
            raise ValueError("unknown PCIe port")
        for key, value in fields.items():
            if key in ("current_width", "max_width") and type(value) is int and value in WIDTHS:
                continue
            if (
                key in ("current_rate", "max_rate")
                and type(value) in (int, float)
                and value in RATES
            ):
                continue
            raise ValueError("invalid PCIe link field")


def spec(rate, width):
    if not rate or not width:
        return "未知"
    return f"Gen{RATES.index(rate) + 1} ×{width}"


def diagnose(port, device, endpoint):
    reasons = []
    actual = {}
    for key, drop, dimension in (("rate", "链路降速", "速率"), ("width", "链路降宽", "宽度")):
        up, down = port.get("max_" + key), device.get("max_" + key)
        a, b = port.get("current_" + key), device.get("current_" + key)
        if a and b and a != b:
            reasons.append(dimension + "读数不一致")
            continue
        current = a or b
        if current and any(current > cap for cap in (up, down) if cap):
            reasons.append(dimension + "读数异常")
            continue
        actual[key] = current
        if not all((up, down, a, b)):
            reasons.append(dimension + "未知")
        elif current < min(up, down):
            reasons.append(drop)
        elif up < down:
            reasons.append("上游端口限制")
        elif down < up:
            reasons.append("SSD 限制" if endpoint else "交换机端口限制")
    if reasons == ["速率未知", "宽度未知"]:
        reasons = ["未知"]
    rate, width = actual.get("rate"), actual.get("width")
    capacity = None
    if rate and width and rate <= 32:
        capacity = rate * width / 8 * (8 / 10 if rate <= 5 else 128 / 130)
    return dict(
        device=spec(device.get("max_rate"), device.get("max_width")),
        port=spec(port.get("max_rate"), port.get("max_width")),
        actual=spec(rate, width),
        capacity=capacity,
        status="、".join(dict.fromkeys(reasons)) or "正常",
    )


def paths(data):
    """Walk from the endpoint upwards, skipping internal switch bus edges."""
    ports = data.get("pcie_ports", {})
    paths = {}
    users = defaultdict(list)
    children = defaultdict(dict)
    for name, route in data.get("nvme", {}).items():
        hops = paths[name] = []
        for i in range(len(route) - 1, 0, -2):
            up, down = route[i - 1 : i + 1]
            hop = diagnose(ports.get(up, {}), ports.get(down, {}), not hops)
            hop.update(up=up, down=down)
            if hops:
                child = hops[-1]
                children[up, down][child["up"], child["down"]] = child["capacity"]
            hops.append(hop)
            users[up, down].append(name)
    for hops in paths.values():
        for hop in hops:
            pair = hop["up"], hop["down"]
            hop["shared"] = users[pair]
            capacities = children[pair].values()
            if len(capacities) > 1 and all(capacities) and hop["capacity"]:
                hop["downstream"] = sum(capacities)
    return paths
