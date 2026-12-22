"""Optional NPU counters via a locally built DCMI adapter."""

import ctypes
import threading
from contextlib import ExitStack
from pathlib import Path

from ubperf.collectors.backends import read_cumulative, read_port
from ubperf.collectors.commands import CaptureError, ReadFailure

FIELDS = (
    "tx_busi_flit_num",
    "rx_busi_flit_num",
    "ub_mem_pkt_cnt_tx",
    "ub_mem_pkt_cnt_rx",
    "ub_umoc_ctph_cnt_tx",
    "ub_umoc_ctph_cnt_rx",
    "ub_umoc_ntph_cnt_tx",
    "ub_umoc_ntph_cnt_rx",
    "retry_req_sum",
    "retry_ack_sum",
    "crc_error_sum",
)


# A5 has two UB units. A serial reader acquires both locks in fixed order,
# including when another session uses per-unit concurrency in this process.
_CARD_LOCKS = {}
_REGISTRY_LOCK = threading.Lock()


class DcmiReader:
    def __init__(self, path, host_nl=False, *, by_unit=False):
        self.by_unit = by_unit
        self.host_nl = host_nl
        lib = ctypes.CDLL(str(Path(path).resolve(strict=True)))
        try:
            self.read = lib.ubperf_read_v1
            self.read.argtypes = [ctypes.c_int] * 3 + [
                ctypes.POINTER(ctypes.c_uint64),
                ctypes.c_int,
            ]
            lib.dcmiv2_init.argtypes = []
            status = lib.dcmiv2_init()
        except AttributeError as error:
            raise CaptureError(f"incompatible DCMI adapter: {error}") from error
        if status:
            raise CaptureError(f"dcmiv2_init failed: {status}")

    def resources(self, port):
        with _REGISTRY_LOCK:
            if port.device not in _CARD_LOCKS:
                _CARD_LOCKS[port.device] = (threading.Lock(), threading.Lock())
            locks = _CARD_LOCKS[port.device]
        if self.by_unit and port.unit in (0, 1):
            return (locks[port.unit],)
        return locks

    def __call__(self, port):
        if port.side == "host":
            return read_port(port, self.host_nl)
        if max(port.device, port.unit, port.port) > 2**31 - 1:
            raise ValueError("invalid DCMI port")

        def query():
            data = (ctypes.c_uint64 * len(FIELDS))()
            status = self.read(port.device, port.unit, port.port, data, len(data))
            if status:
                failure = ReadFailure if status == -8005 else CaptureError
                raise failure(f"dcmiv2_get_port_pkt_stats_info({port}) failed: {status}")
            return dict(zip(FIELDS, data), port_id=port.port)

        with ExitStack() as held:
            for lock in self.resources(port):
                held.enter_context(lock)
            return dict(stat=read_cumulative(port, query))
