"""Host HiSilicon PMU discovery and Linux perf event lifetime."""

import ctypes
import os
import platform
import re
import struct
import time
from collections import Counter
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, replace
from pathlib import Path

from .backends import CaptureError

EVENTS = {
    "pcie": (
        "rx_mwr_flux",
        "tx_mwr_flux",
        "rx_mrd_flux",
        "tx_mrd_flux",
        "rx_cpl_flux",
        "tx_cpl_flux",
    ),
    "sllc": ("tx_data", "rx_data", "tx_req", "rx_req"),
}
BDF = r"0000:([0-9a-f]{2}):([01][0-9a-f])\.([0-7])"
NAMES = {
    "pcie": rf"hisi_pcie\d+_core\d+@{BDF}",
    "sllc": r"hisi_sccl\d+_sllc\d+",
}


def address(name):
    match = re.fullmatch(BDF, name)
    if not match:
        raise ValueError(f"expected PCI domain 0000 BDF, got {name}")
    bus, slot, fn = (int(v, 16) for v in match.groups())
    return bus << 8 | slot << 3 | fn


@dataclass(frozen=True)
class Monitor:
    name: str
    kind: str
    cpu: int
    type_id: int
    config2: int
    events: dict


def monitor(path, kind, device=""):
    events = {}
    for key in EVENTS[kind]:
        alias = (path / "events" / key).read_text().strip()
        if not alias.startswith("config="):
            raise CaptureError(f"unsupported event alias {alias}")
        events[key] = int(alias[7:], 0)
    cpu = int(re.split("[-,]", (path / "cpumask").read_text())[0])
    if device and (path / "format/bdf").read_text().strip() != "config2:16-31":
        raise CaptureError("unsupported BDF encoding")
    return Monitor(
        path.name + ("@" + device if device else ""),
        kind,
        cpu,
        int((path / "type").read_text()),
        address(device) << 16 if device else 0,
        events,
    )


def discover_pmus(pcie=None, sllc=None, sys=Path("/sys")):
    base = sys / "bus/event_source/devices"
    result = {}
    if sllc:
        paths = {p.name: p for p in base.glob("hisi_sccl*_sllc*")}
        wanted = set(paths) if sllc == "all" else set(sllc.split(","))
        if not wanted or wanted - paths.keys():
            raise CaptureError(f"missing SLLC PMU: {sllc}")
        for name in sorted(wanted):
            result[name] = monitor(paths[name], "sllc")
    if pcie:
        nvme = sys / "class/nvme"
        devices = (
            sorted(p.name for p in nvme.glob("nvme[0-9]*")) if pcie == "all" else pcie.split(",")
        )
        if not devices:
            raise CaptureError("no NVMe controllers. Specify --pcie 0000:bb:ss.f")
        for dev in devices:
            if re.fullmatch("nvme[0-9]+", dev):
                dev = (nvme / dev / "device").resolve(strict=True).name
            address(dev)
            route = (sys / "bus/pci/devices" / dev).resolve(strict=True)
            root = next(address(p) for p in route.parts if re.fullmatch(BDF, p))
            matches = [
                p
                for p in base.glob("hisi_pcie*_core*")
                if int((p / "bdf_min").read_text(), 0)
                <= root
                <= int((p / "bdf_max").read_text(), 0)
            ]
            if len(matches) != 1:
                raise CaptureError(f"{dev}: expected one PCIe PMU, found {len(matches)}")
            item = monitor(matches[0], "pcie", dev)
            result[item.name] = item
    # Four SSDs on one 8-counter core can cover two data events each.
    counts = Counter(m.type_id for m in result.values())
    for name, m in result.items():
        if m.kind == "pcie" and counts[m.type_id] > 1:
            result[name] = replace(
                m, events={k: m.events[k] for k in ("rx_mwr_flux", "tx_cpl_flux")}
            )
    return list(result.values())


def open_event(item, config):
    if platform.system() != "Linux" or platform.machine() != "aarch64":
        raise CaptureError("live HiSilicon PMUs require Linux AArch64")
    # perf_event_attr VER1, read_format = TOTAL_TIME_ENABLED | TOTAL_TIME_RUNNING.
    attr = struct.pack("=II8Q", item.type_id, 72, config, 0, 0, 3, 0, 0, 0, item.config2)
    libc = ctypes.CDLL(None, use_errno=True)
    # arm64 __NR_perf_event_open, system-wide, PERF_FLAG_FD_CLOEXEC.
    fd = libc.syscall(241, attr, -1, item.cpu, -1, 8)
    if fd < 0:
        raise OSError(ctypes.get_errno(), os.strerror(ctypes.get_errno()))
    return fd


@contextmanager
def counters(monitors):
    with ExitStack() as stack:
        handles = {}
        for item in monitors:
            handles[item.name] = {}
            for key, config in item.events.items():
                try:
                    fd = open_event(item, config)
                except OSError as error:
                    raise CaptureError(
                        f"{item.name}/{key}: {error}. Check perf permissions and PMU availability."
                    ) from error
                stack.callback(os.close, fd)
                handles[item.name][key] = fd
        yield handles


def snapshot(handles):
    result = {}
    for name, events in handles.items():
        result[name] = {}
        for key, fd in events.items():
            begin = time.monotonic_ns()
            raw = os.read(fd, 24)
            end = time.monotonic_ns()
            if len(raw) != 24:
                raise CaptureError(f"{name}/{key}: short perf read")
            value, enabled, running = struct.unpack("=QQQ", raw)
            result[name][key] = dict(
                begin=begin, end=end, value=value, enabled=enabled, running=running
            )
    return result
