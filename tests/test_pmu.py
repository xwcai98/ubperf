"""Raw perf contracts, descriptor lifetime and mixed trace replay."""

import csv
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ubperf import Session
from ubperf.analysis.metrics import analyze
from ubperf.cli import parser
from ubperf.collectors import pmu
from ubperf.collectors.acquisition import sources
from ubperf.output import export_csv


class PMUTest(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parent.parent / "examples/data/interconnect.json"
        self.trace = json.loads(path.read_text())
        self.name = "hisi_pcie6_core2@0000:a4:00.0"

    def test_mixed_csv(self):
        windows = analyze(self.trace)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "mixed.csv"
            export_csv(path, windows)
            with path.open() as stream:
                rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 57)
        pcie = [r for r in rows if r["side"] == "pcie"]
        self.assertEqual([int(r["rx_mwr_flux"]) for r in pcie], [0, 4326400, 17305600])
        self.assertEqual(pcie[0]["rx_Bps"], "")

    def test_reject_multiplexing_and_counter_reset(self):
        w = self.trace["windows"][0]
        end = w["after"][self.name]["rx_mwr_flux"]
        end["running"] -= 1
        with self.assertRaisesRegex(ValueError, "scheduled"):
            analyze(self.trace)
        end["running"] += 1
        w["before"][self.name]["rx_mwr_flux"]["value"] = end["value"] + 1
        with self.assertRaisesRegex(ValueError, "decreased"):
            analyze(self.trace)

    def test_pmu_only_selection(self):
        with patch("ubperf.collectors.pmu.discover_pmus", return_value=["monitor"]) as discover:
            self.assertEqual(
                sources(parser().parse_args("top --source pcie,sllc".split())), ({}, ["monitor"])
            )
            discover.assert_called_once_with("all", "all")
        self.assertEqual(pmu.address("0000:a0:0a.0"), 0xA050)
        with self.assertRaises(ValueError):
            pmu.address("0000:00:20.0")

    def test_partial_open_closes_handles(self):
        item = pmu.Monitor(self.name, "pcie", 0, 1, 0, {"rx_mwr_flux": 1, "tx_cpl_flux": 2})
        s = Session([], monitors=[item])
        with patch("ubperf.collectors.pmu.open_event", side_effect=[123, OSError("denied")]), patch(
            "ubperf.collectors.pmu.os.close"
        ) as close:
            with self.assertRaisesRegex(pmu.CaptureError, "denied"):
                s.sample(0)
            close.assert_called_once_with(123)
        self.assertEqual(s.trace["windows"], [])

    def test_short_read(self):
        with patch("ubperf.collectors.pmu.os.read", return_value=b""):
            with self.assertRaisesRegex(pmu.CaptureError, "short perf read"):
                pmu.snapshot({self.name: {"rx_mwr_flux": 4}})
