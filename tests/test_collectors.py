import subprocess
import unittest
from unittest.mock import patch

from tests.samples import HOST, NPU
from ubperf import CaptureError, Port
from ubperf.cli import parser
from ubperf.collectors.acquisition import select
from ubperf.collectors.backends import counters, host_ports, npu_ports, read_port
from ubperf.collectors.commands import CommandError, run


class Backends(unittest.TestCase):
    def test_sparse_npu_and_query_failure(self):
        end = CommandError("boundary", 8, "Command option is out of range.")
        hole = CommandError("hole", 13, "target port is invalid")
        responses = ["link status: UP", hole, "link status: DOWN", end, end]
        with patch("ubperf.collectors.npu.run", side_effect=responses):
            self.assertEqual(
                npu_ports(4), {Port("npu", 4, 0, 0): "up", Port("npu", 4, 0, 2): "down"}
            )
        for failure in (CaptureError("timeout"), "unexpected"):
            with patch("ubperf.collectors.npu.run", side_effect=["link status: UP", failure]):
                with self.assertRaises(CaptureError):
                    npu_ports(4)

    def test_inventory_uses_die_not_ordinal(self):
        topology = "ubctl_id: 0\n chip_id: 1\n die_id: 1\n port_id: 0x7\n link_status: up"
        self.assertEqual(host_ports(topology), {Port.parse(HOST): "up"})

    def test_decimal_hex_and_layer_normalization(self):
        data = "port_id: 0x7\nub_mem_pkt_cnt(TX): 0x10\nub_mem_pkt_cnt(RX): 009"
        values = counters(data, Port.parse(HOST), "nl")
        self.assertEqual((values["ub_mem_pkt_cnt_tx"], values["ub_mem_pkt_cnt_rx"]), (16, 9))

    def test_missing_wrong_conflicting_counters(self):
        lines = "port_id: 0\ntx_busi_flit_num: 3\nrx_busi_flit_num: 4"
        for bad in (
            "",
            lines.replace("id: 0", "id: 1"),
            lines + "\nrx_busi_flit_num: 6",
            lines.replace("num: 3", "num: invalid"),
        ):
            with self.assertRaises(CaptureError):
                counters(bad, Port.parse(NPU), "stat")

    def test_timeout_and_false_success(self):
        for error in (subprocess.TimeoutExpired("ubctl", 12), OSError("missing")):
            with patch(
                "ubperf.collectors.commands.subprocess.run", side_effect=error
            ), self.assertRaises(CaptureError):
                run(["ubctl", "ls"])
        with patch(
            "ubperf.collectors.commands.subprocess.run",
            return_value=subprocess.CompletedProcess([], 0, "ERROR : device not found", ""),
        ), self.assertRaises(CaptureError):
            run(["ubctl", "ls"])

    def test_host_no_nl_without_explicit_request(self):
        with patch("ubperf.collectors.backends.run", return_value="") as call, patch(
            "ubperf.collectors.backends.counters", return_value={}
        ):
            self.assertEqual(set(read_port(Port.parse(HOST))), {"dl"})
            self.assertEqual(call.call_args.args[0][-1], "dl")

    def test_selection(self):
        inv = {Port.parse(name): "up" for name in (HOST, NPU)}
        with patch("ubperf.collectors.acquisition.discover", return_value=inv):
            args = parser().parse_args("list --unit 1 --port 7".split())
            self.assertEqual(set(select(args)), {Port.parse(HOST)})
            with self.assertRaises(ValueError):
                select(parser().parse_args("list --port 9".split()))
        for bad in ("Host:1:1:7", "npu:0:0:1;ls", "host:0:1", "-1"):
            with self.assertRaises(ValueError):
                Port.parse(bad)
