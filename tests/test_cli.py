import csv
import io
import json
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from tests.samples import NPU, example, sample
from ubperf.cli import main
from ubperf.output import save


class Interface(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)
        self.trace = self.path / "data.json"

    def cli(self, *args):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return main([str(a) for a in args])

    def test_child_status_and_raw_output(self):
        with patch(
            "ubperf.session.read_port", side_effect=lambda p, **kw: sample(time.monotonic_ns())
        ):
            result = self.cli(
                "stat", "--target", NPU, "-o", self.trace, "--", sys.executable, "-c", "exit(7)"
            )
        self.assertEqual(result, 7)
        self.assertEqual(json.loads(self.trace.read_text())["windows"][0]["exit_code"], 7)

    def test_record_adjacent_and_top_bound(self):
        for mode in ("record", "top"):
            options = ["-o", self.trace] if mode == "record" else []
            with patch(
                "ubperf.session.read_port", side_effect=lambda p, **kw: sample(time.monotonic_ns())
            ) as mock:
                self.assertEqual(
                    self.cli(mode, "--target", NPU, "--count", 3, "--interval", 0.001, *options), 0
                )
                self.assertEqual(mock.call_count, 4)
        w = json.loads(self.trace.read_text())["windows"]
        self.assertEqual(len(w), 3)
        self.assertEqual(w[0]["after"], w[1]["before"])

    def test_offline_report_and_path_protection(self):
        html = self.path / "report.html"
        table = self.path / "report.csv"
        self.trace.write_text(json.dumps(example()))
        self.assertEqual(self.cli("report", self.trace, "--html", html, "--csv", table), 0)
        self.assertNotIn("__WINDOWS__", html.read_text())
        with table.open() as stream:
            self.assertEqual(len(list(csv.DictReader(stream))), 16)
        self.assertEqual(self.cli("report", self.trace, "--html", self.trace), 2)
        self.assertEqual(json.loads(self.trace.read_text()), example())

    def test_comparison_report(self):
        html = self.path / "compare.html"
        ref = self.path / "AIV.json"
        self.trace.write_text(json.dumps(example()))
        ref.write_text(json.dumps(example()))
        self.assertEqual(self.cli("report", self.trace, "--compare", ref, "--html", html), 0)
        page = html.read_text()
        self.assertIn("AIV.json", page)
        self.assertNotIn("__VIEWS__", page)
        self.assertIn("function renderViews()", page)
        self.assertEqual(self.cli("report", self.trace, "--compare", ref), 2)
        self.assertEqual(self.cli("report", self.trace, "--compare", ref, "--html", ref), 2)
        self.assertEqual(json.loads(ref.read_text()), example())

    def test_refuse_bad_cli_and_trace(self):
        self.trace.write_text("{}")
        self.assertEqual(self.cli("report", self.trace), 2)
        self.assertEqual(self.cli("record", "--count", 1), 2)
        self.assertEqual(self.cli("stat", "--duration", "nan"), 2)
        self.assertEqual(self.cli("top", "--interval", "-1"), 2)
        self.assertEqual(self.cli("stat", "--payload", "bad"), 2)

    def test_atomic_export(self):
        def fail(f):
            f.write("incomplete")
            raise OSError("no space")

        self.trace.write_text("good")
        with self.assertRaises(OSError):
            save(self.trace, fail)
        self.assertEqual(self.trace.read_text(), "good")
        self.assertEqual(len(list(self.path.iterdir())), 1)
