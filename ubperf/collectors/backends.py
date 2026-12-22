"""Read-only A5 adapters. All commands run on the host."""

import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from ubperf.collectors.commands import CaptureError, ReadFailure, number, run
from ubperf.collectors.host import commands as host_commands
from ubperf.collectors.host import host_ports
from ubperf.collectors.npu import commands as npu_commands
from ubperf.collectors.npu import npu_devices, npu_ports
from ubperf.topology.cache import card_ports

_HOST_LOCK = threading.Lock()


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
    commands = host_commands(port, host_nl) if port.side == "host" else npu_commands(port)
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
