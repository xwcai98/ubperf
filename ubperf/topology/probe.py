"""Run an external gated transfer only while its devices appear idle."""

import itertools
import re
import select
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event

from ubperf.collectors.commands import CaptureError, run
from ubperf.output import raw
from ubperf.session import Session
from ubperf.topology.calibration import calibrate
from ubperf.topology.coverage import uncalibrated
from ubperf.topology.inventory import machine_key


def check_devices(devices, pid=None):
    info = run(["npu-smi", "info"], timeout=30)
    idle = {int(i) for i in re.findall(r"No running processes found in NPU (\d+)\b", info)}
    if pid is None:
        if devices - idle:
            raise CaptureError(f"busy or unknown NPU: {sorted(devices - idle)}")
        return
    # Only inspect the process table, never the power and memory rows.
    table = re.split(r"Process\s+id\s*\|", info, maxsplit=1, flags=re.I)
    if len(table) != 2:
        raise CaptureError("missing NPU process table")
    seen = set()
    device = None
    for line in table[1].splitlines():
        row = re.match(r"^\s*\|\s*(\d*)\s*\|\s*(\d+)\s*\|", line)
        if not row:
            continue
        if row[1]:
            device = int(row[1])
        if device in devices:
            if int(row[2]) != pid:
                raise CaptureError(f"other process on NPU {device}")
            seen.add(device)
    if devices - seen:
        raise CaptureError(f"cannot verify probe PID on NPU: {sorted(devices - seen)}")


def monitor(devices, pid, stop):
    while True:
        check_devices(devices, pid)
        if stop.wait(0.25):
            return


def wait_for(process, expected):
    if not select.select([process.stdout], [], [], 90)[0]:
        raise CaptureError(f"probe timeout waiting for {expected}")
    line = process.stdout.readline(128).decode("ascii", errors="replace").strip()
    if expected == "ready":
        if not re.fullmatch(r"ready [1-9][0-9]*", line):
            raise CaptureError("expected ready <bytes>; rebuild ubperf-probe")
        return int(line.split()[1])
    if line != expected:
        raise CaptureError(f"probe failed before {expected}")


def trial(program, a, b, ports, reader):
    session = Session(ports, workers=6, reader=reader)
    devices = {a, b}
    sizes = []
    with subprocess.Popen(
        [str(Path(program).resolve(strict=True)), str(a), str(b)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        bufsize=0,
    ) as proc, ThreadPoolExecutor(max_workers=1) as pool:
        try:
            for _ in range(2):
                sizes.append(wait_for(proc, "ready"))
                check_devices(devices, proc.pid)
                stop = Event()
                watch = pool.submit(monitor, devices, proc.pid, stop)
                try:
                    with session:
                        proc.stdin.write(b"\n")
                        wait_for(proc, "done")
                finally:
                    stop.set()
                watch.result()
                check_devices(devices, proc.pid)
                proc.stdin.write(b"\n")
                wait_for(proc, "pass")
            if proc.wait(timeout=90):
                raise CaptureError("probe exited unsuccessfully")
        finally:
            if proc.poll() is None:
                proc.kill()
    session.trace.update(
        machine=machine_key(),
        probe=dict(
            source="host" if a == b else f"npu:{a}",
            destination=f"npu:{b}",
            verified=True,
            payloads=sizes,
        ),
    )
    return session.trace


def sweep(data, program, devices, folder, reader, kind, *, missing=False, on_update=None):
    folder = Path(folder)
    pairs = list(itertools.combinations(sorted(devices), 2)) if kind != "host" else []
    if kind != "peer":
        pairs.extend((i, i) for i in sorted(devices))
    if not pairs:
        raise ValueError("select at least two NPUs for a peer probe")
    if missing:
        pairs = uncalibrated(pairs, data["links"], data.get("failures", []))
        print(f"{len(pairs)} probe(s) remaining")
    if not pairs:
        return
    status = folder / "status" / "topology.json"
    if status.exists() or any(folder.glob("probe-*.json")):
        raise ValueError(f"{folder} contains probe results, use a new directory")
    program = Path(program).resolve(strict=True)
    status.parent.mkdir(parents=True, exist_ok=False)
    failed = 0
    for a, b in pairs:
        print(f"Probing {a} / {b}", flush=True)
        prefixes = (f"npu:{a}:", "host:" if a == b else f"npu:{b}:")
        ports = [p for p in data["ports"] if p.startswith(prefixes)]
        try:
            check_devices({a, b})
            time.sleep(1)
            check_devices({a, b})
            trace = trial(program, a, b, ports, reader)
            updated = calibrate(data, trace)
        except (CaptureError, ValueError, OSError, subprocess.TimeoutExpired) as error:
            failed += 1
            failures = [f for f in data.get("failures", []) if (f["a"], f["b"]) != (a, b)]
            failures.append(dict(a=a, b=b, reason=str(error)))
            data = dict(data, failures=failures)
            print(f"Skipped {a} / {b}: {error}", flush=True)
        else:
            raw(folder / f"probe-{a}-{b}.json", trace)
            data = updated
        raw(status, data)
        if on_update:
            on_update(data)
    print(f"Updated inventory: {status}")
    if failed:
        raise CaptureError(f"{failed} of {len(pairs)} probes failed or skipped; see {status}")
