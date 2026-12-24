import io
import json
import os
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from tests.samples import FIXTURES, NPU, example, sample
from ubperf import Port
from ubperf.cli import main
from ubperf.topology import store


class MachineCache(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(self.root)
        self.data = example("topology")
        self.empty = dict(self.data, links=[])
        self.empty.pop("hccs", None)
        self.key = self.data["machine"]
        for context in (
            patch.dict(os.environ, XDG_CACHE_HOME=str(self.root / "cache")),
            patch("ubperf.topology.inventory.machine_key", side_effect=lambda: self.key),
            patch("ubperf.topology.machine_key", side_effect=lambda: self.key),
        ):
            context.start()
            self.addCleanup(context.stop)

    def cli(self, *args):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return main(list(map(str, args)))

    def test_cross_directory_discovery_calibrate_and_capture(self):
        with patch("ubperf.cli.topology.inventory", return_value=self.empty):
            self.assertEqual(self.cli("topo", "discover"), 0)
        self.assertEqual(store.lookup(store.INVENTORY), self.empty)
        Path("second").mkdir()
        os.chdir("second")
        self.assertEqual(self.cli("topo", "calibrate", FIXTURES / "probe.json"), 0)
        self.assertEqual(len(store.lookup()["links"]), 1)
        os.chdir(self.root)
        self.assertEqual(self.cli("topo", "show"), 0)
        with patch(
            "ubperf.session.read_port", side_effect=lambda p, **kw: sample(time.monotonic_ns())
        ):
            self.assertEqual(
                self.cli("stat", "--target", NPU, "--duration", ".001", "-o", "run.json"), 0
            )
            trace = json.loads(Path("run.json").read_text())
            self.assertEqual(trace["topology"]["links"], store.lookup()["links"])
            self.assertEqual(
                self.cli(
                    "stat",
                    "--target",
                    NPU,
                    "--duration",
                    ".001",
                    "--topology",
                    "topology.json",
                    "-o",
                    "manual.json",
                ),
                0,
            )
            self.assertFalse(json.loads(Path("manual.json").read_text())["topology"]["links"])
        with patch("ubperf.topology.probe.trial") as trial:
            self.assertEqual(
                self.cli(
                    "topo",
                    "probe",
                    "--npu",
                    "0,5",
                    "--kind",
                    "peer",
                    "--missing",
                    "--dir",
                    "unused",
                    "--program",
                    "unused",
                ),
                0,
            )
            trial.assert_not_called()

    def test_machine_isolation_and_bad_json(self):
        store.remember(self.data)
        original = store.directory()
        self.key = "a" * 24
        self.assertIsNone(store.lookup())
        store.remember(self.data)
        self.assertFalse(store.directory().exists())
        self.key = self.data["machine"]
        (original / store.CALIBRATION).write_text("broken")
        with redirect_stderr(io.StringIO()):
            self.assertIsNone(store.lookup())
        store.remember(self.data, store.INVENTORY)
        self.assertEqual(store.lookup()["links"], self.data["links"])

    def test_partial_updates_and_changed_hardware(self):
        links = self.data["links"]
        store.remember(self.empty, store.INVENTORY)
        for link in links[:2]:
            store.remember(dict(self.data, links=[link]))
        store.remember(self.empty, store.INVENTORY)
        self.assertEqual(store.lookup()["links"], links[:2])
        changed = dict(self.empty, ub_pairs=[])
        with redirect_stderr(io.StringIO()):
            store.remember(changed, store.INVENTORY)
            store.remember(self.data)
        self.assertIsNone(store.lookup())
        self.assertEqual(store.lookup(store.INVENTORY), changed)

    def test_scope_cache_and_port_validation(self):
        p = Port.parse(NPU)
        partial = dict(self.empty, ports={NPU: "up"})
        store.remember(self.data)
        store.remember_selected(partial)
        self.assertEqual(store.selected({p: "up"}), partial)
        self.assertIsNone(store.selected({p: "down"}))
        self.assertEqual(store.lookup(), self.data)
        self.assertFalse(store.matches_ports(self.data, {p: "up"}, [p]))
        self.assertTrue(store.matches_ports(partial, {p: "up"}, [p]))
        os.utime(store.directory() / store.SELECTED, (0, 0))
        self.assertIsNone(store.selected({p: "up"}))

    def test_unwritable_cache_does_not_prevent_export(self):
        (self.root / "cache").write_text("file")
        with patch("ubperf.cli.topology.inventory", return_value=self.data):
            self.assertEqual(self.cli("topo", "discover"), 0)
        self.assertEqual(json.loads(Path("topology.json").read_text()), self.data)

    def test_socket_calibration_survives_ub_updates(self):
        store.remember(self.empty, store.INVENTORY)
        store.remember(dict(self.data, links=[]))
        store.remember(dict(self.empty, links=self.data["links"]))
        store.remember(self.empty, store.INVENTORY)
        self.assertEqual(store.lookup()["hccs"], self.data["hccs"])
        self.assertEqual(store.lookup()["links"], self.data["links"])
        self.assertNotIn("hccs", store.lookup(store.INVENTORY))
        store.remember(dict(self.empty, numa={}), store.INVENTORY)
        self.assertNotIn("hccs", store.lookup())
        self.assertEqual(store.lookup()["links"], self.data["links"])

    def test_hccs_missing_skips_cpu_and_npu_load(self):
        store.remember(self.data)
        with patch("ubperf.topology.hccs.locality", return_value=self.data["numa"]), patch(
            "ubperf.topology.hccs.devices", return_value=([], self.data["hccs"]["pmus"])
        ), patch("ubperf.topology.hccs.measure") as measure, patch(
            "ubperf.topology.probe.sweep"
        ) as sweep:
            self.assertEqual(
                self.cli("topo", "probe", "--kind", "hccs", "--missing", "--dir", "cpu"), 0
            )
            measure.assert_not_called()
            sweep.assert_not_called()
            self.assertFalse(Path("cpu").exists())

    def test_reject_noisy_or_incomplete_socket_calibration(self):
        from ubperf.topology.inventory import validate

        for index, counts in [(0, [10000000, 20000000]), (2, [1, 2]), (2, [30000000, 31000000])]:
            data = example("topology")
            data["hccs"]["reads"][index]["rx_outer"] = counts
            with self.assertRaisesRegex(ValueError, "HHA"):
                validate(data)
        self.data["hccs"]["reads"].pop()
        with self.assertRaisesRegex(ValueError, "incomplete"):
            validate(self.data)
