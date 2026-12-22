"""Read-only A5 adapters. All commands run on the host."""

import glob
import os
import re
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from .cache import card_ports
from .model import Port

_HOST_LOCK = threading.Lock()


class CaptureError(RuntimeError):
    """A requested observation could not be made reliably."""


class ReadFailure(CaptureError):
    """A driver read failed with a status observed during concurrent collection."""


class CommandError(CaptureError):
    """Expose tool status separately from the user-facing diagnostic."""

    def __init__(self, message, code, detail):
        super().__init__(message)
        self.code = code
        self.detail = detail


def run(args, timeout=12):
    # Never prompt from a worker or elevate the measured program.
    command = args[0]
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
        transient = (command, proc.returncode) in {("ubctl", 5), ("hccn_tool", 242)}
        message = f"{' '.join(args)}: {detail} (exit {proc.returncode}).{hint}"
        if transient:
            raise ReadFailure(message)
        raise CommandError(message, proc.returncode, detail)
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


def npu_ports(device):
    """Scan the CLI address range. Invalid slots can precede valid ports."""
    found = {}
    for unit in range(64):
        for port in range(256):
            args = ["hccn_tool", "-g", "-link", "-i", str(device), "-u", str(unit), "-p", str(port)]
            try:
                output = run(args)
            except CommandError as error:
                detail = error.detail
                if "target port is invalid" in detail and error.code == 13:
                    continue
                if "Command option is out of range" not in detail or error.code != 8:
                    raise
                if port:
                    break
                if not found:
                    raise CaptureError(f"NPU {device}: no addressable UB ports") from error
                return found
            match = re.search(r"(?im)^\s*link status:\s*(UP|DOWN)\s*$", output)
            if not match:
                raise CaptureError(f"NPU {device} U{unit} P{port}: missing link status")
            found[Port("npu", device, unit, port)] = match[1].lower()
        else:
            raise CaptureError(f"NPU {device}: port scan exceeded safety limit")
    raise CaptureError(f"NPU {device}: unit scan exceeded safety limit")


def npu_devices():
    prefix = "/dev/davinci"
    suffixes = (path[len(prefix) :] for path in glob.glob(prefix + "*"))
    ids = {int(s) for s in suffixes if s.isdigit()}
    if not ids:
        raise CaptureError("no /dev/davinci<N> devices found")
    return ids


def discover(host=True, npu=True, devices=None, *, cache=False, refresh=False):
    result = host_ports(run(["ubctl", "ls"])) if host else {}
    if npu:
        ids = npu_devices()
        if devices is not None:
            ids &= devices

        def scan(device):
            return card_ports(device, npu_ports, refresh) if cache else npu_ports(device)

        with ThreadPoolExecutor(max_workers=4) as pool:
            for ports in pool.map(scan, sorted(ids)):
                result.update(ports)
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


def read_cumulative(port, query):
    # Only retry non-consuming counters. Keep the successful read timestamp.
    for attempt in range(3):
        try:
            begin = time.monotonic_ns()
            values = query()
            end = time.monotonic_ns()
            return dict(begin=begin, end=end, values=values, retries=attempt)
        except ReadFailure as error:
            if attempt == 2:
                raise
            print(f"{port}: retrying cumulative read after {error}", file=sys.stderr)
            time.sleep(0.025 * (attempt + 1))


def read_port(port, host_nl=False):
    commands = _host_commands(port, host_nl) if port.side == "host" else _npu_commands(port)
    result = {}
    for layer, args in commands:

        def query():
            return counters(run(args), port, layer)

        if layer == "stat":
            result[layer] = read_cumulative(port, query)
        else:
            with _HOST_LOCK:
                if layer == "dl":
                    result[layer] = read_cumulative(port, query)
                else:
                    begin = time.monotonic_ns()
                    values = query()
                    result[layer] = dict(begin=begin, end=time.monotonic_ns(), values=values)
    return result
