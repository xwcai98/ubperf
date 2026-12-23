import threading
import unittest
from unittest.mock import patch

from tests.samples import HOST, NPU, example, sample
from ubperf import CaptureError, Session
from ubperf.analysis.metrics import analyze


class Windows(unittest.TestCase):
    def test_workload_is_per_window_and_timing_is_optional(self):
        trace = example("urma/dual-read")
        raw = trace["windows"][0]
        self.assertEqual(analyze(trace)[0]["workload"]["elapsed_ms"], 25.841)
        del raw["workload"]["elapsed_ms"]
        trace["windows"].append({k: v for k, v in raw.items() if k != "workload"})
        first, second = analyze(trace)
        self.assertIsNone(first["workload"]["elapsed_ms"])
        self.assertNotIn("workload", second)

    def test_reject_invalid_application_measurements(self):
        trace = example("urma/single-write")
        raw = trace["windows"][0]
        for field, value in (
            ("bytes", True), ("bytes", 0), ("device", "npu:4"), ("direction", "both"),
            ("elapsed_ms", -1), ("elapsed_ms", float("inf")), ("elapsed_ms", float("nan")),
        ):
            with self.subTest(field=field, value=value), patch.dict(raw["workload"], {field: value}):
                with self.assertRaises(ValueError):
                    analyze(trace)
        raw["exit_code"] = 1
        with self.assertRaises(ValueError):
            analyze(trace)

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

    def test_one_and_two_destinations(self):
        windows = analyze(example("peer"))
        self.assertEqual(len(windows), 2)
        for w, expected in zip(windows, [(4697620480, 0), (2348810240, 2348810240)]):
            rows = {r["port"]: r for r in w["rows"]}
            for device, port, size in [(2, 5, expected[0]), (3, 6, expected[1])]:
                src = rows[f"npu:1:1:{port}"]
                dst = rows[f"npu:{device}:1:{port}"]
                self.assertEqual(src["tx_business_bytes"], size)
                self.assertEqual(dst["rx_business_bytes"], size)
                self.assertEqual(src["rx_business_bytes"], dst["tx_business_bytes"])
