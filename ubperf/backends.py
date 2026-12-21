"""Read-only A5 adapters. All commands run on the host."""

import glob
import os
import re
import subprocess
import time
from dataclasses import dataclass


class CaptureError(RuntimeError):
    """A requested observation could not be made reliably."""


@dataclass(frozen=True, order=True)
class Port:
    side: str
    device: int
    unit: int
    port: int

    def __str__(self):
        return f"{self.side}:{self.device}:{self.unit}:{self.port}"

    @classmethod
    def parse(cls, name):
        if not re.fullmatch(r"(host|npu):[0-9]+:[0-9]+:[0-9]+", name):
            raise ValueError(f"invalid port {name!r}, expected host:1:1:7 or npu:0:0:0")
        side, *fields = name.split(":")
        return cls(side, *map(int, fields))


def run(args, timeout=12):
    # Never prompt from a worker or elevate the measured program.
    if args[0] == "ubctl" and os.geteuid() != 0:
        args = ["sudo", "-n", *args]
    try:
        proc = subprocess.run(
            args,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout,
            errors="replace",
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise CaptureError(f"{args[0]}: {error}") from error
    if proc.returncode or re.search(r"(?im)^\s*(error|failed)\b", proc.stdout):
        detail = (proc.stderr or proc.stdout).strip()[:250]
        hint = " Run sudo -v first or select --npu only." if args[0] == "sudo" else ""
        raise CaptureError(f"{' '.join(args)}: {detail} (exit {proc.returncode}).{hint}")
    return proc.stdout


def number(text):
    return int(text, 16 if text.lower().startswith("0x") else 10)


def host_ports(output):
    """ubctl ls labels the -d selector die_id, not the enumerated ubctl_id."""
    chip = die = port = None
    found = {}
    for line in output.splitlines():
        key, _, value = line.strip().partition(":")
        value = value.strip()
        if key == "ubctl_id":
            chip = die = port = None
        elif key == "chip_id":
            chip = number(value)
        elif key == "die_id":
            die = number(value)
        elif key == "port_id":
            port = number(value)
        elif key == "link_status" and None not in (chip, die, port):
            found[Port("host", chip, die, port)] = value.lower()
    if not found:
        raise CaptureError("ubctl ls: no port topology found")
    return found


def discover(host=True, npu=True):
    result = host_ports(run(["ubctl", "ls"])) if host else {}
    if npu:
        # A5-08 profile. sysfs device presence alone cannot prove a live link.
        prefix = "/dev/davinci"
        suffixes = (path[len(prefix) :] for path in glob.glob(prefix + "*"))
        ids = [int(suffix) for suffix in suffixes if suffix.isdigit()]
        if not ids:
            raise CaptureError("no /dev/davinci<N> devices found")
        for device in ids:
            for unit in range(2):
                for port in range(9):
                    result[Port("npu", device, unit, port)] = "profile"
    return result


FIELD = re.compile(r"^\s*(\w+)(?:\((TX|RX)\))?\s*:\s*(0[xX][\da-fA-F]+|\d+)\s*$")


def counters(output, port, layer):
    values = {}
    for line in output.splitlines():
        match = FIELD.match(line)
        if not match:
            continue
        key, direction, value = match.groups()
        if direction:
            key += "_" + direction.lower()
        if key in values and values[key] != number(value):
            raise CaptureError(f"{port}: conflicting {key}")
        values[key] = number(value)
    if values.get("port_id") != port.port:
        raise CaptureError(f"{port}: wrong/missing port_id: {output[:100]}")
    required = (
        ["ub_mem_pkt_cnt_tx", "ub_mem_pkt_cnt_rx"]
        if layer == "nl"
        else ["tx_busi_flit_num", "rx_busi_flit_num"]
    )
    if layer == "dl":
        required += [
            f"{d}_{key}"
            for d in ("tx", "rx")
            for key in ("busi_pkt_num", "ctrl_pkt_num", "ctrl_pkt_flit_num")
        ]
    for key in required:
        if key not in values:
            raise CaptureError(f"{port}: missing {layer} counter {key}")
    return values


def _host_commands(port, include_nl):
    base = ["ubctl", "-c", str(port.device), "-d", str(port.unit)]
    base += ["-p", str(port.port), "-f", "pkt_stats", "-m"]
    yield "dl", base + ["dl"]
    if include_nl:
        yield "nl", base + ["nl"]


def _npu_commands(port):
    args = ["hccn_tool", "-g", "-stat", "-i", str(port.device)]
    yield "stat", args + ["-u", str(port.unit), "-p", str(port.port)]


def read_port(port, host_nl=False):
    commands = _host_commands(port, host_nl) if port.side == "host" else _npu_commands(port)
    result = {}
    for layer, args in commands:
        begin = time.monotonic_ns()
        output = run(args)
        end = time.monotonic_ns()
        result[layer] = dict(begin=begin, end=end, values=counters(output, port, layer))
    return result
