import glob
import re

from ubperf.model import Port

from .commands import CaptureError, CommandError, run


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


def commands(port):
    args = ["hccn_tool", "-g", "-stat", "-i", str(port.device)]
    yield "stat", args + ["-u", str(port.unit), "-p", str(port.port)]
