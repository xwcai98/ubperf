"""Calibrate cross-socket CPU reads, without inferring physical HCCS ports."""

import ctypes
import mmap
import os
import re
import time
import zlib
from pathlib import Path
from statistics import median

from ubperf.collectors import pmu
from ubperf.output.storage import raw
from ubperf.topology.locality import locality

SIZE = 512 << 20
REPEATS = 3
EVENTS = {"hha": ("rx_outer",), "ddrc": ("flux_rd",), "sllc": ("rx_data", "tx_data")}


def devices(root=Path("/sys")):
    monitors, nodes = [], {}
    for kind, events in EVENTS.items():
        for path in sorted((root / "bus/event_source/devices").glob(f"hisi_sccl*_{kind}*")):
            item = pmu.monitor(path, kind, events=events)
            matches = list((root / f"devices/system/cpu/cpu{item.cpu}").glob("node[0-9]*"))
            if len(matches) != 1:
                raise ValueError(f"cannot locate NUMA node for {item.name}")
            nodes[item.name] = int(matches[0].name[4:])
            monitors.append(item)
    return monitors, nodes


def plan(numa):
    sockets = {}
    for node in sorted(map(int, numa)):
        sockets.setdefault(numa[str(node)]["socket"], []).append(node)
    if len(sockets) != 2:
        raise ValueError("HCCS probe requires exactly two CPU sockets")
    # One reader per socket. Include a local control for every destination.
    return [(group[0], node) for group in sockets.values() for node in sorted(map(int, numa))]


def bucket(nodes, node):
    return [name for name, n in nodes.items() if n == node and "_hha" in name]


def check(data):
    """Require a remote response on each memory node, distinct from local noise."""
    info = data["hccs"]
    if (
        not isinstance(info, dict)
        or not isinstance(info.get("pmus"), dict)
        or not isinstance(info.get("reads"), list)
    ):
        raise ValueError("invalid cross-socket calibration")
    numa = data.get("numa", {})
    nodes = info["pmus"]
    for name, n in nodes.items():
        if (
            not isinstance(name, str)
            or not re.fullmatch(r"hisi_sccl[0-9]+_(hha|ddrc|sllc)[0-9_]+", name)
            or type(n) is not int
            or str(n) not in numa
        ):
            raise ValueError("invalid CPU PMU mapping")
    pairs = plan(numa)
    if len(info["reads"]) != len(pairs):
        raise ValueError("incomplete cross-socket calibration")
    local, remote = {}, {}
    for (r, n), row in zip(pairs, info["reads"]):
        if (
            not isinstance(row, dict)
            or any(type(row.get(k)) is not int for k in ("reader", "memory"))
            or [row.get("reader"), row.get("memory")] != [r, n]
            or not bucket(nodes, n)
        ):
            raise ValueError("invalid HHA endpoints")
        v = row.get("rx_outer")
        if (
            not isinstance(v, list)
            or len(v) != 2
            or any(type(x) is not int or abs(x) > 2**53 for x in v)
        ):
            raise ValueError("invalid HHA counts")
        group = local if numa[str(r)]["socket"] == numa[str(n)]["socket"] else remote
        group[n] = v
    for n, (small, large) in remote.items():
        if (
            small < 10000
            or not 1.5 * small <= large <= 2.5 * small
            or any(abs(x) > y * 0.2 for x, y in zip(local[n], remote[n]))
        ):
            raise ValueError(f"NUMA {n}: weak or noisy HHA response, retry on an idle host")


def measure(handles, buf, crc, passes):
    def snap():
        start = time.monotonic_ns()
        values = pmu.snapshot(handles)
        return (start + time.monotonic_ns()) / 2, values

    a = snap()
    time.sleep(0.08)
    b = snap()
    for _ in range(passes):
        if zlib.crc32(buf) != crc:
            raise ValueError("CPU read checksum mismatch")
    c = snap()
    time.sleep(0.08)
    d = snap()
    net = {}
    for name, events in handles.items():
        net[name] = {}
        for event in events:

            def rate(x, y):
                first, last = x[1][name][event], y[1][name][event]
                run = last["running"] - first["running"]
                if run <= 0 or run != last["enabled"] - first["enabled"]:
                    raise ValueError(f"{name} is not continuously scheduled")
                return (last["value"] - first["value"]) / (y[0] - x[0])

            net[name][event] = round((rate(b, c) - (rate(a, b) + rate(c, d)) / 2) * (c[0] - b[0]))
    return dict(bytes=passes * SIZE, elapsed_ns=int(c[0] - b[0]), net=net)


def core(node, allowed):
    cpus = sorted(
        int(p.name[3:])
        for p in Path(f"/sys/devices/system/node/node{node}").glob("cpu[0-9]*")
        if int(p.name[3:]) in allowed
    )
    if not cpus:
        raise ValueError(f"no available CPU on NUMA {node}")
    return cpus[len(cpus) // 4]


def verify(buf, node, lib):
    addr = ctypes.addressof(ctypes.c_char.from_buffer(buf))
    actual = ctypes.c_int()
    for offset in range(0, len(buf), mmap.PAGESIZE):
        if (
            lib.get_mempolicy(ctypes.byref(actual), None, 0, ctypes.c_void_p(addr + offset), 3)
            or actual.value != node
        ):
            raise ValueError(f"cannot verify page placement on NUMA {node}")


def run(data, directory, missing=False):
    numa = locality({})
    if numa != data.get("numa"):
        raise ValueError("NUMA topology changed or missing, run topo discover")
    pairs = plan(numa)
    monitors, nodes = devices()
    if any(not bucket(nodes, n) for _, n in pairs):
        raise ValueError("need HHA rx_outer counters on each NUMA node")
    if missing and data.get("hccs", {}).get("pmus") == nodes:
        print("Cross-socket CPU reads already calibrated")
        return
    folder = Path(directory)
    if folder.exists():
        raise ValueError(f"use a new probe directory: {folder}")
    allowed = os.sched_getaffinity(0)
    lib = ctypes.CDLL("libnuma.so.1")
    reads = []
    with pmu.counters(monitors) as handles:
        folder.mkdir(parents=True, exist_ok=False)
        try:
            for r, n in pairs:
                print(f"NUMA {r} reads NUMA {n}", flush=True)
                os.sched_setaffinity(0, {core(n, allowed)})
                with mmap.mmap(-1, SIZE, flags=mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS) as buf:
                    addr = ctypes.addressof(ctypes.c_char.from_buffer(buf))
                    mask = (ctypes.c_ulong * (n // 64 + 1))()
                    mask[n // 64] = 1 << (n % 64)
                    # Linux subtracts one from maxnode before copying the nodemask.
                    if lib.mbind(
                        ctypes.c_void_p(addr),
                        ctypes.c_ulong(SIZE),
                        2,
                        mask,
                        ctypes.c_ulong(n + 2),
                        0,
                    ):
                        raise ValueError(f"cannot bind memory to NUMA {n}")
                    ctypes.memset(addr, 1, SIZE)
                    verify(buf, n, lib)
                    os.sched_setaffinity(0, {core(r, allowed)})
                    crc = zlib.crc32(buf)
                    windows = [
                        measure(handles, buf, crc, k) for _ in range(REPEATS) for k in (2, 4)
                    ]
                    verify(buf, n, lib)
                raw(folder / f"read-{r}-{n}.json", dict(reader=r, memory=n, windows=windows))
                counts = [
                    median(
                        sum(w["net"][p]["rx_outer"] for p in bucket(nodes, n))
                        for w in windows[i::2]
                    )
                    for i in (0, 1)
                ]
                reads.append(dict(reader=r, memory=n, rx_outer=counts))
        finally:
            os.sched_setaffinity(0, allowed)
    result = dict(data, hccs=dict(pmus=nodes, reads=reads))
    check(result)
    raw(folder / "topology.json", result)
    return result
