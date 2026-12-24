import csv
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.samples import HOST, NPU, example
from ubperf.analysis.metrics import analyze
from ubperf.cli import parser
from ubperf.collectors import pmu
from ubperf.collectors.acquisition import sources
from ubperf.output.compare import compare, summaries


class Comparison(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_ddrc(self):
        name = "hisi_sccl8_ddrc3_1"
        dev = self.root / "bus/event_source/devices" / name
        (dev / "events").mkdir(parents=True)
        (dev / "type").write_text("37")
        (dev / "cpumask").write_text("192")
        for i, event in enumerate(("flux_wr", "flux_rd")):
            (dev / "events" / event).write_text(f"config={131 + i:#x}")
        monitors = pmu.discover_pmus(ddrc="all", sys=self.root)
        self.assertEqual(monitors[0].events, dict(flux_wr=131, flux_rd=132))
        with patch.object(pmu, "discover_pmus", return_value=monitors) as discover:
            self.assertEqual(
                sources(parser().parse_args(["list", "--source", "ddrc"])), ({}, monitors)
            )
            discover.assert_called_once_with(None, None, ddrc="all")

        def snap(n):
            return {
                name: {
                    k: dict(begin=n, end=n, enabled=n, running=n, value=2 * n)
                    for k in monitors[0].events
                }
            }

        trace = dict(
            schema="ubperf/1",
            flit_bytes=20,
            windows=[dict(before=snap(1), after=snap(11), start=2, stop=10)],
        )
        row = analyze(trace)[0]["rows"][0]
        self.assertEqual((row["side"], row["flux_wr"], row["flux_rd_per_s"]), ("ddrc", 20, 2e9))

    def test_controls(self):
        trace = example()
        win = trace["windows"][0]
        start, end = [win[k][HOST]["dl"]["values"] for k in ("before", "after")]
        for key, n in dict(
            tx_busi_pkt_num=8, tx_busi_flit_num=256, tx_ctrl_pkt_num=4, tx_ctrl_pkt_flit_num=8
        ).items():
            end[key] = start[key] + n
        rows = {r["port"]: r for r in analyze(trace)[0]["rows"]}
        a = rows[HOST]
        self.assertEqual(a["tx_control_packets_per_s"], 4 / a["tx_seconds"])
        self.assertEqual(a["tx_mean_control_flits"], 2)
        self.assertEqual(a["tx_control_per_packet"], 0.5)
        self.assertEqual(a["tx_control_flits_per_KiB"], 1.6)
        self.assertIsNone(rows[NPU]["tx_control_per_packet"])
        end["tx_ctrl_pkt_num"] = start["tx_ctrl_pkt_num"]
        end["tx_ctrl_pkt_flit_num"] = start["tx_ctrl_pkt_flit_num"]
        end["tx_busi_pkt_num"] = start["tx_busi_pkt_num"]
        end["tx_busi_flit_num"] = start["tx_busi_flit_num"]
        row = next(r for r in analyze(trace)[0]["rows"] if r["port"] == HOST)
        self.assertEqual(row["tx_control_packets_per_s"], 0)
        for k in ("tx_mean_control_flits", "tx_control_per_packet", "tx_control_flits_per_KiB"):
            self.assertIsNone(row[k])

    def test_phase_summary_and_output(self):
        trace = example("interconnect")
        file = self.root / "test.json"
        html = self.root / "test.html"
        csv_path = self.root / "test.csv"
        for i, w in enumerate(trace["windows"]):
            w["phase"] = f"R{i} read" if i < 2 else "</script>"
        file.write_text(json.dumps(trace))
        self.assertEqual(len(summaries([file])), 3)
        compare([file], html, csv_path, True)
        self.assertIn(r"\u003c/script>", html.read_text())
        with csv_path.open() as f:
            rows = [
                r
                for r in csv.DictReader(f)
                if r["metric"] == "rx_mwr_flux" and r["point"].endswith("a4:00.0")
            ]
        self.assertEqual([r["n"] for r in rows], ["2", "1"])
        self.assertEqual(float(rows[0]["median"]), 2163200)
        self.assertEqual(float(rows[1]["change_pct"]), 700)
        with self.assertRaisesRegex(ValueError, "distinct"):
            compare([file], file)
        trace["windows"][0]["exit_code"] = 1
        file.write_text(json.dumps(trace))
        with self.assertRaisesRegex(ValueError, "exited"):
            summaries([file])
