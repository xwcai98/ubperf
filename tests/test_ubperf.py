"""Contract tests for the adapters, acquisition barriers, metrics and CLI."""

import csv
import io
import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from ubperf import CaptureError, Port, Session
from ubperf.backends import CommandError, counters, host_ports, npu_ports, read_port, run
from ubperf.acquisition import select
from ubperf.cli import main, parser
from ubperf.metrics import analyze
from ubperf.output import save

FIXTURES = Path(__file__).resolve().parent / "fixtures"
HOST = "host:1:1:7"
NPU = "npu:0:0:0"


def example():
    return json.loads((FIXTURES / "duplex.json").read_text())


def sample(n):
    return {
        "stat": {
            "begin": n,
            "end": n,
            "values": {"port_id": 0, "tx_busi_flit_num": n, "rx_busi_flit_num": n},
        }
    }


class Backends(unittest.TestCase):
    def test_sparse_npu_and_query_failure(self):
        end = CommandError("boundary", 8, "Command option is out of range.")
        hole = CommandError("hole", 13, "target port is invalid")
        responses = ["link status: UP", hole, "link status: DOWN", end, end]
        with patch("ubperf.backends.run", side_effect=responses):
            self.assertEqual(
                npu_ports(4), {Port("npu", 4, 0, 0): "up", Port("npu", 4, 0, 2): "down"}
            )
        for failure in (CaptureError("timeout"), "unexpected"):
            with patch("ubperf.backends.run", side_effect=["link status: UP", failure]):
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
            with patch("ubperf.backends.subprocess.run", side_effect=error), self.assertRaises(
                CaptureError
            ):
                run(["ubctl", "ls"])
        with patch(
            "ubperf.backends.subprocess.run",
            return_value=subprocess.CompletedProcess([], 0, "ERROR : device not found", ""),
        ), self.assertRaises(CaptureError):
            run(["ubctl", "ls"])

    def test_host_no_nl_without_explicit_request(self):
        with patch("ubperf.backends.run", return_value="") as call, patch(
            "ubperf.backends.counters", return_value={}
        ):
            self.assertEqual(set(read_port(Port.parse(HOST))), {"dl"})
            self.assertEqual(call.call_args.args[0][-1], "dl")

    def test_selection(self):
        inv = {Port.parse(name): "up" for name in (HOST, NPU)}
        with patch("ubperf.acquisition.discover", return_value=inv):
            args = parser().parse_args("list --unit 1 --port 7".split())
            self.assertEqual(set(select(args)), {Port.parse(HOST)})
            with self.assertRaises(ValueError):
                select(parser().parse_args("list --port 9".split()))
        for bad in ("Host:1:1:7", "npu:0:0:1;ls", "host:0:1", "-1"):
            with self.assertRaises(ValueError):
                Port.parse(bad)


class Windows(unittest.TestCase):
    def test_concurrent_sides_and_barriers(self):
        barrier = threading.Barrier(2, timeout=3)
        events = []

        def read(p):
            events.append(p.side)
            barrier.wait()
            return {}

        s = Session([NPU, HOST], reader=read)
        with s:
            self.assertCountEqual(events, ["host", "npu"])
            events.clear()
            with self.assertRaises(RuntimeError):
                with s:
                    pass
        self.assertCountEqual(events, ["host", "npu"])

    def test_no_partial_success(self):
        def broken(_):
            raise CaptureError("unavailable")

        s = Session([NPU], reader=broken)
        with self.assertRaises(CaptureError):
            with s:
                self.fail("started workload without counters")
        self.assertFalse(s.trace["windows"])
        with patch.object(s, "snapshot", side_effect=[{}, CaptureError("end")]), self.assertRaises(
            CaptureError
        ):
            s.sample(0)
        self.assertFalse(s.trace["windows"])

    def test_context_preserves_workload_exception(self):
        s = Session([NPU], reader=lambda p: {})
        with self.assertRaisesRegex(ValueError, "workload"):
            with s:
                raise ValueError("workload")
        self.assertEqual(s.trace["windows"], [])

    def test_actual_time_and_nulls(self):
        w = dict(before={NPU: sample(10)}, after={NPU: sample(20)}, start=12, stop=14)
        row = analyze(dict(schema="ubperf/1", flit_bytes=20, windows=[w]))[0]["rows"][0]
        self.assertEqual(row["rx_business_bytes"], 200)
        self.assertAlmostEqual(row["rx_seconds"], 1e-8)
        self.assertEqual(row["rx_Bps"], 2e10)
        self.assertIsNone(row["rx_mean_packet_B"])
        self.assertIsNone(row["tx_control_pct"])

    def test_metrics_known_fixture(self):
        trace = example()
        trace["windows"] = trace["windows"][:1]
        trace["payload"] = dict(port=HOST, direction="tx", bytes=2**30)
        win = analyze(trace)[0]
        r = next(r for r in win["rows"] if r["port"] == HOST)
        self.assertEqual(r["tx_business_bytes"], 1106304020)
        self.assertEqual(r["tx_ctph"], 262495)
        self.assertEqual(r["tx_packets"], 262483)
        self.assertAlmostEqual(r["payload_B_per_packet"], 4090.72, delta=0.1)
        self.assertGreater(r["tx_control_pct"], 0)
        self.assertLess(r["tx_net_Bps"], r["tx_Bps"])
        trace["payload"]["bytes"] = 2**31
        with self.assertRaises(ValueError):
            analyze(trace)

    def test_actual_h2d_d2h(self):
        for i, win in enumerate(analyze(example())):
            rows = {r["port"]: r for r in win["rows"]}
            tx, rx = ("tx", "rx") if i % 2 == 0 else ("rx", "tx")
            host = rows[HOST][tx + "_business_bytes"]
            npu = rows[NPU][rx + "_business_bytes"]
            self.assertGreater(host, 2**30)
            self.assertLess(abs(host - npu) / host, 0.001)
            self.assertGreater(host, 30 * rows[HOST][rx + "_business_bytes"])

    def test_reject_invalid_windows(self):
        for mutate in (
            lambda w: w["after"].pop(NPU),
            lambda w: w.update(stop=-1),
            lambda w: w["before"][HOST]["dl"].update(end=w["stop"] + 1),
            lambda w: w["after"][HOST]["dl"]["values"].update(tx_busi_flit_num=0),
            lambda w: w["after"][NPU]["stat"]["values"].pop("port_id"),
        ):
            trace = example()
            mutate(trace["windows"][0])
            with self.assertRaises(ValueError):
                analyze(trace)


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
