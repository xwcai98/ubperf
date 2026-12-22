"""Parallel snapshots and measured windows, independent of the renderer."""

import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
from functools import partial
from itertools import zip_longest

from . import pmu
from .backends import CaptureError, Port, read_port
from .metrics import analyze


class Session:
    """A context captures one window. Reuse the object for a series."""

    def __init__(self, ports, workers=6, reader=None, host_nl=False, monitors=()):
        if isinstance(ports, (str, Port)):
            ports = [ports]
        self.ports = sorted({Port.parse(str(p)) for p in ports})
        self.monitors = tuple(monitors)
        if not (self.ports or self.monitors) or not 1 <= workers <= 32:
            raise ValueError("select at least one port or PMU and 1..32 workers")
        self.workers = workers
        self.reader = reader or partial(read_port, host_nl=host_nl)
        self.trace = dict(
            schema="ubperf/1",
            created=datetime.now(timezone.utc).isoformat(),
            flit_bytes=20,
            windows=[],
        )
        self._active = None

    def snapshot(self, handles=None):
        # Interleave sides even when there are more host ports than workers.
        host = [p for p in self.ports if p.side == "host"]
        # Spread requests across cards instead of queuing a whole card first.
        npu = sorted(
            (p for p in self.ports if p.side == "npu"), key=lambda p: (p.unit, p.port, p.device)
        )
        order = [p for pair in zip_longest(host, npu) for p in pair if p is not None]
        with ThreadPoolExecutor(max_workers=self.workers) as pool:
            futures = [(p, pool.submit(self.reader, p)) for p in order]
            result = {}
            for port, future in futures:
                try:
                    result[str(port)] = future.result()
                except Exception as exc:
                    for _, pending in futures:
                        pending.cancel()
                    raise CaptureError(f"snapshot failed at {port}: {exc}") from exc
            result.update(pmu.snapshot(handles or {}))
            return result

    def __enter__(self):
        if self._active is not None:
            raise RuntimeError("session already active")
        self._active = self._measure()
        try:
            return self._active.__enter__()
        except BaseException:
            self._active = None
            raise

    def __exit__(self, *args):
        active, self._active = self._active, None
        return active.__exit__(*args)

    @contextmanager
    def _measure(self):
        with pmu.counters(self.monitors) as handles:
            before = self.snapshot(handles)
            window = dict(before=before, start=time.monotonic_ns())
            yield self
            window["stop"] = time.monotonic_ns()
            # Read PMUs before launching UB tools to exclude their traffic.
            after = pmu.snapshot(handles)
            after.update(self.snapshot())
            window["after"] = after
            self.trace["windows"].append(window)

    def sample(self, seconds):
        with self:
            time.sleep(seconds)

    def baseline(self, seconds):
        self.sample(seconds)
        self.trace["baseline"] = self.trace["windows"].pop()

    def report(self):
        return analyze(self.trace)

    def intervals(self, interval, *, count=None, duration=None, retain=True):
        """Adjacent intervals share a boundary snapshot; no hidden sleep gaps."""
        if self._active is not None:
            raise RuntimeError("session already active")
        if (
            interval <= 0
            or (duration is not None and duration <= 0)
            or (count is not None and count <= 0)
        ):
            raise ValueError("interval, duration and count must be positive")
        with pmu.counters(self.monitors) as handles:
            yield from self._intervals(handles, interval, count, duration, retain)

    def _intervals(self, handles, interval, count, duration, retain):
        first = self.snapshot(handles)
        start = time.monotonic()
        deadline = start + duration if duration else None
        windows = self.trace["windows"]
        completed = 0
        while count is None or completed < count:
            delay = interval if not deadline else min(interval, deadline - time.monotonic())
            if delay <= 0:
                break
            window = dict(before=first, start=time.monotonic_ns())
            time.sleep(delay)
            window["stop"] = time.monotonic_ns()
            window["after"] = first = self.snapshot(handles)
            if not retain:
                windows.clear()
            windows.append(window)
            completed += 1
            yield window
