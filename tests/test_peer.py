"""Acceptance checks on AIV peer traffic from the A5-08 experiment."""

import json
import unittest
from pathlib import Path

from ubperf.analysis.metrics import analyze


class PeerTraffic(unittest.TestCase):
    def test_one_and_two_destinations(self):
        path = Path(__file__).resolve().parent.parent / "examples/data" / "peer.json"
        windows = analyze(json.loads(path.read_text()))
        self.assertEqual(len(windows), 2)
        for w, expected in zip(windows, [(4697620480, 0), (2348810240, 2348810240)]):
            rows = {r["port"]: r for r in w["rows"]}
            for device, port, size in [(2, 5, expected[0]), (3, 6, expected[1])]:
                src = rows[f"npu:1:1:{port}"]
                dst = rows[f"npu:{device}:1:{port}"]
                self.assertEqual(src["tx_business_bytes"], size)
                self.assertEqual(dst["rx_business_bytes"], size)
                self.assertEqual(src["rx_business_bytes"], dst["tx_business_bytes"])
