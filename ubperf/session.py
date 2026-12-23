"""Parallel snapshots and measured windows, independent of the renderer."""

import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
from functools import partial

from ubperf.analysis.metrics import analyze
from ubperf.collectors import pmu
from ubperf.collectors.backends import read_port
from ubperf.collectors.scheduling import dispatch, endpoint_pairs, read_plan
from ubperf.model import Port


class Session:
    """A context captures one window. Reuse the object for a series."""

    def __init__(self, ports, workers=6, reader=None, host_nl=False, monitors=(), *, links=()):
        if isinstance(ports, (str, Port)):
            ports = [ports]
        self.ports = sorted({Port.parse(str(p)) for p in ports})
        self.monitors = tuple(monitors)
        if not (self.ports or self.monitors) or not 1 <= workers <= 32:
            raise ValueError("select at least one port or PMU and 1..32 workers")
        self.workers = workers
        self.reader = reader or partial(read_port, host_nl=host_nl)
        pairs = endpoint_pairs(self.ports, links)
        self._plan = read_plan(self.ports, pairs, workers, self.reader)
        self.trace = dict(
            scheduled_pairs=len(pairs) if workers > 1 else 0,
            schema="ubperf/1",
            created=datetime.now(timezone.utc).isoformat(),
            flit_bytes=20,
            windows=[],
        )
        self._active = None

    def snapshot(self, handles=None, *, pool=None):
        if pool is not None:
            return self._snapshot(pool, handles)
        with ThreadPoolExecutor(max_workers=self.workers) as executor:
            return self._snapshot(executor, handles)

    def _snapshot(self, pool, handles):
        result = dispatch(pool, self.reader, self._plan, self.workers)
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
        # Keep the workers ready for the final snapshot of short commands.
        with ThreadPoolExecutor(max_workers=self.workers) as pool, pmu.counters(
            self.monitors
        ) as handles:
            before = self.snapshot(handles, pool=pool)
            window = dict(before=before, start=time.monotonic_ns())
            yield self
            window["stop"] = time.monotonic_ns()
            # Read PMUs before launching UB tools to exclude their traffic.
            after = pmu.snapshot(handles)
            after.update(self.snapshot(pool=pool))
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
            with ThreadPoolExecutor(max_workers=self.workers) as pool:
                yield from self._intervals(pool, handles, interval, count, duration, retain)

    def _intervals(self, pool, handles, interval, count, duration, retain):
        first = self._snapshot(pool, handles)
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
            window["after"] = first = self._snapshot(pool, handles)
            if not retain:
                windows.clear()
            windows.append(window)
            completed += 1
            yield window
