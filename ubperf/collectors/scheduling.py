"""Dispatch calibrated UB endpoints together without blocking unrelated devices."""

from concurrent.futures import FIRST_COMPLETED, wait
from itertools import zip_longest

from ubperf.collectors.commands import CaptureError
from ubperf.model import Port


def endpoint_pairs(ports, links):
    """A partial selection never implicitly enables the missing peer."""
    selected = set(ports)
    used = set()
    pairs = []
    for link in links:
        a, b = (Port.parse(link[k]) for k in ("a", "b"))
        if a not in selected or b not in selected:
            continue
        if a in used or b in used or b.side != "npu" or (a.side == "npu" and a.device == b.device):
            raise ValueError(f"invalid or conflicting endpoint pair {a}, {b}")
        used.update((a, b))
        pairs.append((a, b))
    return sorted(pairs, key=lambda pair: (pair[0].side, pair[0].device, pair[1].device))


def read_plan(ports, pairs, workers, reader):
    paired = {p for pair in pairs for p in pair}
    host = [p for p in ports if p.side == "host" and p not in paired]
    npu = sorted(
        (p for p in ports if p.side == "npu" and p not in paired),
        key=lambda p: (p.unit, p.port, p.device),
    )
    singles = [(p,) for slot in zip_longest(host, npu) for p in slot if p is not None]
    if workers == 1:
        pairs = [(p,) for pair in pairs for p in pair]

    # Precompute resource sets once. Host reads share the same ubctl lock.
    resources = getattr(type(reader), "resources", None)

    def keys(port):
        if port.side == "host":
            return ("host",)
        return reader.resources(port) if resources else ()

    return {job: tuple(frozenset(keys(p)) for p in job) for job in pairs + singles}


def dispatch(pool, reader, plan, workers):
    """Reserve both slots before dispatch. Workers never wait for their peers."""
    pending = plan.copy()
    running = {}
    busy = set()
    result = {}
    while pending or running:
        submitted = []
        for job, locks in pending.items():
            slots = workers - len(running)
            if not slots:
                break
            if len(job) > slots or any(not busy.isdisjoint(keys) for keys in locks):
                continue
            for port, keys in zip(job, locks):
                busy.update(keys)
                running[pool.submit(reader, port)] = port, keys
            submitted.append(job)
        for job in submitted:
            del pending[job]
        done, _ = wait(running, return_when=FIRST_COMPLETED)
        for future in done:
            port, keys = running.pop(future)
            busy.difference_update(keys)
            try:
                result[port] = future.result()
            except Exception as error:
                for other in running:
                    other.cancel()
                raise CaptureError(f"snapshot failed at {port}: {error}") from error
    return {str(port): result[port] for port in sorted(result)}
