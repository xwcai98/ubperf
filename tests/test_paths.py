"""Calibration, path evidence, targeted capture and retry contracts."""

import json
import unittest
from unittest.mock import Mock, patch

from tests.samples import FIXTURES
from ubperf import topology
from ubperf.analysis.metrics import analyze
from ubperf.analysis.paths import attach, match
from ubperf.collectors.backends import read_cumulative, read_port
from ubperf.collectors.commands import CaptureError, ReadFailure
from ubperf.collectors.dcmi import DcmiReader
from ubperf.model import Port
from ubperf.topology.calibration import calibrate


def point(name, tx, rx):
    return dict(port=name, side=name.split(":")[0], tx_business_bytes=tx, rx_business_bytes=rx)


class Paths(unittest.TestCase):
    def setUp(self):
        self.trace = json.loads((FIXTURES / "probe.json").read_text())
        self.base = dict(topology.load(FIXTURES / "topology.json"), links=[])

    def test_unequal_port_numbers(self):
        data = calibrate(self.base, self.trace)
        self.assertEqual(topology.select_pair(data, "npu:5,npu:0"), ["npu:0:1:3", "npu:5:1:4"])
        self.assertEqual(calibrate(data, self.trace), data)
        windows = analyze(self.trace)
        attach(windows, data)
        self.assertEqual(windows[-1]["paths"][0]["tx"], 1174405120)
        self.assertEqual(windows[-1]["paths"][0]["status"], "calibrated")
        with self.assertRaises(ValueError):
            topology.select_pair(data, "host,npu:3")

    def test_untrusted_or_ambiguous_probe(self):
        for patch_data in (dict(verified=False), dict(payloads=[1, 1]), dict(payloads=[4, 8])):
            with self.assertRaises(ValueError):
                calibrate(
                    self.base, dict(self.trace, probe=dict(self.trace["probe"], **patch_data))
                )
        with self.assertRaisesRegex(ValueError, "machine"):
            calibrate(self.base, dict(self.trace, machine="wrong"))
        w = self.trace["windows"][0]
        for step in ("before", "after"):
            w[step]["npu:0:0:3"] = w[step]["npu:0:1:3"]
        with self.assertRaisesRegex(ValueError, "expected one"):
            calibrate(self.base, self.trace)

    def test_inventory_conflict_and_untrusted_route(self):
        data = calibrate(self.base, self.trace)
        with self.assertRaisesRegex(ValueError, "conflicting"):
            topology.validate(dict(data, links=data["links"] * 2))
        with self.assertRaises(ValueError):
            topology.validate(dict(data, nvme={"nvme0": ["<b>"]}))

    def test_candidates_require_unique_bidirectional_evidence(self):
        a = point("npu:0:0:0", 2**24, 2**20)
        b = point("npu:1:0:0", 2**20, 2**24)
        self.assertEqual(match([a, b], [])[0]["status"], "candidate")
        self.assertFalse(match([a, b, dict(b, port="npu:2:1:0")], []))
        self.assertFalse(match([a, dict(b, tx_business_bytes=0)], []))
        link = dict(a=a["port"], b=b["port"])
        self.assertEqual(match([a, dict(b, rx_business_bytes=0)], [link])[0]["status"], "mismatch")
        self.assertFalse(match([a], [link]))

    def test_retry_is_bounded_and_never_repeats_nl(self):
        err = ReadFailure("ubctl (exit 5)")
        with patch("ubperf.collectors.backends.time.sleep"), patch(
            "ubperf.collectors.backends.sys.stderr"
        ):
            query = Mock(side_effect=[err, dict(ok=1)])
            self.assertEqual(read_cumulative("port", query)["retries"], 1)
            query = Mock(side_effect=err)
            with self.assertRaises(CaptureError):
                read_cumulative("port", query)
            self.assertEqual(query.call_count, 3)
            with patch("ubperf.collectors.backends.run", side_effect=["ok", err]) as cmd, patch(
                "ubperf.collectors.backends.counters", return_value={}
            ):
                with self.assertRaises(CaptureError):
                    read_port(Port.parse("host:1:1:7"), True)
                self.assertEqual(cmd.call_count, 2)

    def test_dcmi_error_handling(self):
        with patch("ubperf.collectors.dcmi.ctypes.CDLL") as cdll, patch(
            "ubperf.collectors.backends.time.sleep"
        ), patch("ubperf.collectors.backends.sys.stderr"):
            lib = cdll.return_value
            lib.dcmiv2_init.return_value = 0
            lib.ubperf_read_v1.side_effect = [-8005, 0, -1]
            reader = DcmiReader(__file__)
            port = Port.parse("npu:0:1:3")
            self.assertEqual(reader(port)["stat"]["retries"], 1)
            with self.assertRaisesRegex(CaptureError, "failed: -1"):
                reader(port)
            self.assertEqual(lib.ubperf_read_v1.call_count, 3)
