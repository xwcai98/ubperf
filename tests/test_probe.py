"""Offline checks for device ownership, transfer sizes and resumable probes."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.samples import example
from ubperf.collectors.commands import CaptureError
from ubperf.topology import probe
from ubperf.topology.coverage import coverage
from ubperf.topology.inventory import load, refresh


class Probe(unittest.TestCase):
    def test_process_table(self):
        idle = "| No running processes found in NPU 2 |"
        own = "| NPU ID | Process id | Process name |\n| 2 | 123 | ubperf-probe |"
        with patch.object(probe, "run", return_value=idle):
            probe.check_devices({2})
            with self.assertRaises(CaptureError):
                probe.check_devices({2}, 123)
        with patch.object(probe, "run", return_value=own):
            probe.check_devices({2}, 123)
            with self.assertRaises(CaptureError):
                probe.check_devices({2})
        for row in ("| 2 | 456 | other |", "|   | 456 | other |"):
            with patch.object(probe, "run", return_value=own + "\n" + row):
                with self.assertRaisesRegex(CaptureError, "other process"):
                    probe.check_devices({2}, 123)

    def test_payload_handshake_and_interference(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(probe, "check_devices"):
            program = Path(tmp) / "probe"
            program.write_text("""#!/bin/sh
for n in 12345 67890; do
  echo ready "$n"
  read -r start
  echo done
  read -r check
  echo pass
done
""")
            program.chmod(0o700)
            args = (program, 1, 1, ["npu:1:0:0"], lambda p: {})
            trace = probe.trial(*args)
            self.assertEqual(trace["probe"]["payloads"], [12345, 67890])
            with patch.object(probe, "monitor", side_effect=CaptureError("busy")):
                with self.assertRaisesRegex(CaptureError, "busy"):
                    probe.trial(*args)
            program.write_text("#!/bin/sh\necho ready\n")
            with self.assertRaisesRegex(CaptureError, "rebuild"):
                probe.trial(*args)

    def test_continue_and_retry(self):
        data = dict(example("topology"), links=[])
        trace = example("probe")
        with tempfile.TemporaryDirectory() as tmp, patch.object(probe.time, "sleep"):
            folder = Path(tmp)
            with patch.object(
                probe,
                "check_devices",
                side_effect=[None, CaptureError("busy"), None, None, None, None],
            ), patch.object(probe, "trial", side_effect=[trace, {"probe": {}}]) as trial:
                with self.assertRaisesRegex(CaptureError, "2 of 3"):
                    probe.sweep(data, __file__, {0, 1, 5}, folder, None, "peer")
                self.assertEqual(trial.call_count, 2)
            saved = load(folder / "status/topology.json")
            self.assertEqual(len(saved["failures"]), 2)
            self.assertEqual(saved["failures"][0]["reason"], "busy")
            self.assertEqual(coverage(saved)["peer"]["complete"], 1)
            self.assertEqual(list(folder.glob("*.json")), [folder / "probe-0-5.json"])
            with patch.object(probe, "trial") as trial:
                probe.sweep(saved, __file__, {0, 5}, folder, None, "peer", missing=True)
                trial.assert_not_called()

    def test_refresh_preserves_links_only_on_matching_hardware(self):
        data = example("topology")
        fresh = dict(data, links=[], numa={})
        fresh.pop("hccs", None)
        with patch("ubperf.topology.inventory.inventory", return_value=fresh):
            self.assertEqual(refresh(data)["links"], data["links"])
            self.assertNotIn("hccs", refresh(data))
            fresh["ports"] = {}
            with self.assertRaises(ValueError):
                refresh(data)
