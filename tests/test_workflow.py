"""Offline checks for v1 discovery, timing, streaming and replay."""

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from tests.samples import FIXTURES
from ubperf import CaptureError, Port
from ubperf.analysis.metrics import analyze
from ubperf.analysis.paths import attach
from ubperf.cli import main
from ubperf.output.storage import stream_trace
from ubperf.topology import load
from ubperf.topology.cache import card_ports


class Workflow(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def cli(self, *args):
        with redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
            return main(list(map(str, args)))

    def test_discovery_expiry_refresh_and_failure(self):
        result = {Port("npu", 2, 1, 9): "down"}
        query = Mock(return_value=result)
        with patch.dict(os.environ, XDG_CACHE_HOME=str(self.root)), patch(
            "ubperf.topology.cache.time.monotonic", return_value=10
        ) as clock:
            for _ in range(2):
                self.assertEqual(card_ports(2, query), result)
            query.assert_called_once_with(2)
            clock.return_value = 310
            card_ports(2, query)
            self.assertEqual(query.call_count, 2)
            query.side_effect = CaptureError("driver unavailable")
            with self.assertRaises(CaptureError):
                card_ports(2, query, refresh=True)

    def test_doctor_reports_all_requested_checks(self):
        with patch(
            "ubperf.doctor.check_source", side_effect=[CaptureError("denied"), "ok"]
        ) as check:
            self.assertEqual(self.cli("doctor", "--source", "host", "npu"), 2)
            self.assertEqual(check.call_count, 2)

    def test_boundary_skew_and_gap_are_independent(self):
        trace = json.loads((FIXTURES / "interconnect.json").read_text())
        raw = trace["windows"][0]
        before = raw["before"]
        after = raw["after"]
        a, b = "host:1:1:7", "npu:0:0:0"
        times = []
        for sample in (before, after):
            host = sample[a]["dl"]
            npu = sample[b]["stat"]
            times.append(abs((host["begin"] + host["end"]) / 2 - (npu["begin"] + npu["end"]) / 2))
        windows = analyze(trace)
        attach(windows, load(FIXTURES / "topology.json"))
        self.assertTrue(windows[0]["wide_span"])
        flow = windows[0]["paths"][0]
        self.assertAlmostEqual(flow["skew_ms"], max(times) / 1e6)
        self.assertGreater(flow["error"], 0.02)
        self.assertNotEqual(flow["skew_ms"], windows[0]["span_ms"])

    def test_partial_record_and_empty_interrupt(self):
        target = self.root / "test.json"
        target.write_text("previous")
        with self.assertRaises(KeyboardInterrupt), stream_trace(target, {"schema": "x"}) as append:
            raise KeyboardInterrupt
        self.assertEqual(target.read_text(), "previous")
        with self.assertRaises(CaptureError), stream_trace(target, {"schema": "x"}) as append:
            append({"a": 1})
            self.assertEqual(target.read_text(), "previous")
            raise CaptureError("device stopped responding")
        self.assertEqual(json.loads(target.read_text()), {"schema": "x", "windows": [{"a": 1}]})

    def test_report_and_offline_topology(self):
        trace = self.root / "test.json"
        trace.write_bytes((FIXTURES / "interconnect.json").read_bytes())
        self.assertEqual(self.cli("report", trace, "--terminal-only"), 0)
        html = trace.with_suffix(".html")
        self.assertFalse(html.exists())
        self.assertEqual(self.cli("report", trace), 0)
        self.assertIn("function renderViews", html.read_text())
        self.assertEqual(self.cli("report", trace), 2)
        self.assertEqual(self.cli("topology", FIXTURES / "topology.json", "--html", html), 0)
        self.assertIn("function physicalView", html.read_text())
