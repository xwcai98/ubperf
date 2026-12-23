"""Compile actual clients and collect their markers with simulated port counters."""

import csv
import io
import json
import os
import socket
import shutil
import subprocess
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from tests.samples import NPU, sample
from ubperf.cli import main


@unittest.skipUnless(shutil.which("cc") and shutil.which("c++"), "requires C and C++ compilers")
class Phases(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        cache = patch.dict(os.environ, XDG_CACHE_HOME=str(self.root / "cache"))
        cache.start()
        self.addCleanup(cache.stop)
        self.program = self.root / "client"
        self.trace = self.root / "data.json"
        self.csv = self.root / "data.csv"

    def compile(self, code, cpp=False, flags=()):
        source = self.root / ("client.cpp" if cpp else "client.c")
        source.write_text('#include "ubperf.h"\n' + code, encoding="utf-8")
        inc = Path(__file__).resolve().parents[1] / "include"
        compiler = ["c++", "-std=c++11"] if cpp else ["cc", "-std=c11"]
        subprocess.run(
            compiler + list(flags) + ["-Wall", "-Werror", "-I", inc, source, "-o", self.program],
            check=True,
        )

    def record(self, *options):
        args = [
            "record",
            "--target",
            NPU,
            "--phases",
            "-o",
            str(self.trace),
            "--csv",
            str(self.csv),
            *options,
            "--",
            str(self.program),
        ]
        with patch("ubperf.collectors.acquisition.local_inventory", side_effect=OSError()), patch(
            "ubperf.session.read_port", side_effect=lambda p, **kw: sample(time.monotonic_ns())
        ) as read, redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
            status = main(args)
        return status, read.call_count

    def test_raii_normal_return_and_exception(self):
        self.compile(
            """
            void read_data() { ubperf::Scope scope("读取"); return; }
            int main() {
                read_data();
                try { ubperf::Scope scope("write"); throw 1; } catch (int) {}
                { ubperf::Scope scope("write"); }
                return 0;
            }
        """,
            cpp=True,
        )
        subprocess.run([self.program], check=True, timeout=5)
        self.assertEqual(self.record(), (0, 6))
        windows = json.loads(self.trace.read_text())["windows"]
        self.assertEqual([w["phase"] for w in windows], ["读取", "write", "write"])
        self.assertLess(windows[0]["stop"], windows[1]["start"])
        with self.csv.open() as f:
            self.assertEqual([r["phase"] for r in csv.DictReader(f)], ["读取", "write", "write"])
        page = self.trace.with_suffix(".html").read_text()
        payload = page.split('<script id="trace" type="application/json">')[1].split("</script>")[0]
        self.assertEqual(json.loads(payload)["windows"][2]["caption"], "3 · write")

    def test_c_and_exit_status(self):
        self.compile('int main(void) { return ubperf_begin("copy") || ubperf_end() ? 1 : 7; }')
        self.assertEqual(self.record("--repeat", "2"), (2, 0))
        self.assertEqual(self.record(), (7, 2))
        self.assertEqual(json.loads(self.trace.read_text())["windows"][0]["exit_code"], 7)

    def test_incomplete_scope_preserves_only_completed_windows(self):
        self.compile('int main(void) { ubperf_begin("ok"); ubperf_end(); ubperf_begin("lost"); }')
        self.assertEqual(self.record(), (2, 3))
        self.assertEqual(
            [w["phase"] for w in json.loads(self.trace.read_text())["windows"]], ["ok"]
        )

    def test_no_markers(self):
        self.compile("int main(void) { return 0; }")
        self.assertEqual(self.record(), (2, 0))
        self.assertFalse(self.trace.exists())

    def test_finish_is_idempotent_and_preserves_errno(self):
        self.compile(
            """
            int main() {
                errno = EDOM;
                ubperf::Scope phase("copy");
                if (!phase.active() || phase.error() || errno != EDOM) return 1;
                if (phase.finish() || phase.active() || phase.finish()) return 2;
                return errno == EDOM ? 0 : 3;
            }
        """,
            cpp=True,
        )
        self.assertEqual(self.record(), (0, 2))

    def test_nested_scopes_rejected(self):
        self.compile('int main() { ubperf::Scope a("A"); ubperf::Scope b("B"); }', cpp=True)
        self.assertEqual(self.record(), (2, 1))
        self.assertFalse(self.trace.exists())

    def test_collector_timeout_and_disconnect(self):
        self.compile(
            """
            int main() {
                ubperf::Scope phase("copy");
                if (phase.active() || !phase.error()) return 1;
                return phase.error() == ETIMEDOUT ? 3 : 4;
            }
        """,
            cpp=True,
            flags=["-DUBPERF_TIMEOUT_MS=40"],
        )
        for disconnect in (False, True):
            server, client = socket.socketpair(type=socket.SOCK_SEQPACKET)
            with server, client:
                if disconnect:
                    server.close()
                fd = client.fileno()
                result = subprocess.run(
                    [self.program],
                    env=dict(os.environ, UBPERF_PHASE_FD=str(fd)),
                    pass_fds=(fd,),
                    capture_output=True,
                    timeout=3,
                )
                self.assertEqual(result.returncode, 4 if disconnect else 3)
                self.assertIn(b"ubperf_begin", result.stderr)

    def test_collector_exits_after_begin(self):
        self.compile(
            """
            int main() {
                ubperf::Scope phase("copy");
                if (!phase.active()) return 1;
                return phase.finish() && phase.error() ? 0 : 2;
            }
        """,
            cpp=True,
        )
        server, client = socket.socketpair(type=socket.SOCK_SEQPACKET)
        with server, client:
            fd = client.fileno()
            server.settimeout(3)
            with subprocess.Popen(
                [self.program],
                env=dict(os.environ, UBPERF_PHASE_FD=str(fd)),
                pass_fds=(fd,),
                stderr=subprocess.PIPE,
            ) as child:
                self.assertEqual(server.recv(256), b"Bcopy")
                server.send(b"K")
                self.assertEqual(server.recv(256), b"E")
                server.close()
                _, errors = child.communicate(timeout=3)
                self.assertEqual(child.returncode, 0)
                self.assertIn(b"ubperf_end", errors)

    def test_example(self):
        root = Path(__file__).resolve().parents[1]
        self.compile((root / "examples/cpp/phases.cpp").read_text(), cpp=True)
        self.assertEqual(self.record(), (0, 4))
