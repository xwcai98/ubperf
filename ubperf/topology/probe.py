"""Run an explicitly selected external gated probe only on idle devices."""

import itertools
import re
import select
import subprocess
from pathlib import Path

from ubperf.collectors.commands import CaptureError, run
from ubperf.output import raw
from ubperf.session import Session
from ubperf.topology.calibration import calibrate
from ubperf.topology.inventory import machine_key


def wait_for(process, expected):
    if not select.select([process.stdout], [], [], 90)[0]:
        raise CaptureError(f"probe timeout waiting for {expected}")
    if process.stdout.readline().strip() != expected:
        raise CaptureError(f"probe failed before {expected}")


def trial(program, a, b, ports, reader):
    session = Session(ports, workers=6, reader=reader)
    with subprocess.Popen(
        [str(Path(program).resolve(strict=True)), str(a), str(b)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as proc:
        try:
            for _ in range(2):
                wait_for(proc, "ready")
                with session:
                    print(file=proc.stdin, flush=True)
                    wait_for(proc, "done")
                print(file=proc.stdin, flush=True)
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
            payloads=[512 << 20, 1024 << 20],
        ),
    )
    return session.trace


def uncalibrated(pairs, links):
    """A Host probe (i, i) covers both paths of a split transfer."""
    known = set()
    for link in links:
        side, src, *_ = link["a"].split(":")
        dst = int(link["b"].split(":")[1])
        known.add((dst, dst) if side == "host" else tuple(sorted((int(src), dst))))
    return [pair for pair in pairs if pair not in known]


def sweep(data, program, devices, folder, reader, kind, *, missing=False):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    pairs = list(itertools.combinations(sorted(devices), 2)) if kind != "host" else []
    if kind != "peer":
        pairs.extend((i, i) for i in sorted(devices))
    if not pairs:
        raise ValueError("select at least two NPUs for a peer probe")
    if missing:
        pairs = uncalibrated(pairs, data["links"])
        print(f"{len(pairs)} probe(s) remaining")
    skipped = []
    for a, b in pairs:
        target = folder / f"probe-{a}-{b}.json"
        if target.exists():
            raise ValueError(f"{target} already exists, use a new directory")
        info = run(["npu-smi", "info"], timeout=30)
        idle = {int(i) for i in re.findall(r"No running processes found in NPU (\d+)\b", info)}
        if not {a, b} <= idle:
            skipped.append((a, b))
            continue
        prefixes = (f"npu:{a}:", "host:" if a == b else f"npu:{b}:")
        ports = [p for p in data["ports"] if p.startswith(prefixes)]
        print(f"Probing {a} / {b} -> {target}", flush=True)
        trace = trial(program, a, b, ports, reader)
        raw(target, trace)
        data = calibrate(data, trace)
    if skipped:
        raise CaptureError(
            f"busy or unavailable pairs skipped: {skipped}. Completed traces retained in {folder}"
        )
