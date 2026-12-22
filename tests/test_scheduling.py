"""Pair dispatch, partial selections and DCMI serialization contracts."""

import io
import json
import threading
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

from ubperf import CaptureError, Port, Session
from ubperf.arguments import parser
from ubperf.collectors.acquisition import capture
from ubperf.collectors.dcmi import DcmiReader

A = "npu:0:1:3"
B = "npu:5:1:4"
C = "npu:0:0:0"
D = "host:1:1:7"
LINKS = [dict(a=A, b=B), dict(a=D, b=C)]


class Scheduling(unittest.TestCase):
    def test_pairs_share_a_wave_and_singles_survive(self):
        peer = threading.Barrier(2, timeout=2)
        host = threading.Barrier(2, timeout=2)
        calls = []

        def reader(p):
            calls.append(str(p))
            if str(p) in (A, B):
                peer.wait()
            if str(p) in (C, D):
                host.wait()
            return {}

        extra = "npu:2:0:1"
        session = Session([A, B, C, D, extra], 2, reader, links=LINKS)
        result = session.snapshot()
        self.assertCountEqual(result, [A, B, C, D, extra])
        self.assertCountEqual(calls, [A, B, C, D, extra])

    def test_one_worker_and_missing_peer(self):
        calls = []
        session = Session([A, B, C], 1, lambda p: calls.append(str(p)), links=LINKS)
        session.snapshot()
        self.assertEqual(calls, [A, B, C])
        self.assertEqual(session.trace["scheduled_pairs"], 0)
        with self.assertRaises(ValueError):
            Session([A, B], links=LINKS * 2)

    def test_reader_failure_does_not_publish_partial_window(self):
        def fail(port):
            if str(port) == B:
                raise CaptureError("bad counter")
            return {}

        session = Session([A, B], reader=fail, links=LINKS)
        with self.assertRaisesRegex(CaptureError, B):
            session.sample(0)
        self.assertFalse(session.trace["windows"])

    def test_dcmi_locks_shared_across_reader_modes(self):
        with patch("ubperf.collectors.dcmi.ctypes.CDLL") as lib:
            lib.return_value.dcmiv2_init.return_value = 0
            serial = DcmiReader(__file__)
            units = DcmiReader(__file__, by_unit=True)
            p, q = map(Port.parse, [A, C])
            self.assertTrue(set(units.resources(p)).isdisjoint(units.resources(q)))
            self.assertEqual(set(serial.resources(p)), set(units.resources(p) + units.resources(q)))
            self.assertEqual(units.resources(p), units.resources(Port.parse("npu:0:1:9")))
            self.assertTrue(set(serial.resources(p)).isdisjoint(serial.resources(Port.parse(B))))

    def test_linked_selection_and_shortcut_errors(self):
        data = json.loads(
            (Path(__file__).parent.parent / "examples/data/topology.json").read_text()
        )

        def run(*options):
            args = parser().parse_args(["stat", "--duration", "0.001", *options])
            with patch("ubperf.session.read_port", return_value={}), redirect_stderr(io.StringIO()):
                return capture(args, None, data)[0]

        trace = run("--linked", "--npu", "0,5")
        self.assertEqual(set(trace["windows"][0]["before"]), {A, B})
        self.assertEqual(trace["scheduled_pairs"], 1)
        self.assertEqual(len(run("--linked")["windows"][0]["before"]), 72)
        self.assertEqual(len(run("--npu", "all")["windows"][0]["before"]), 152)
        for options in (["--npu", "0"], ["--all"], ["--target", A], ["--pair", "npu:0,npu:5"]):
            with self.assertRaises(ValueError):
                run("--linked", *options)
