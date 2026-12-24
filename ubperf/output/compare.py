"""Offline comparison of independent runs. Never add the two ends of a link."""

import csv
import json
import re
from collections import defaultdict
from pathlib import Path
from statistics import median

from ubperf.analysis.metrics import analyze
from ubperf.events import EVENTS

from .html import _asset
from .storage import save


def _measurements(window):
    yield "window", "duration_s", window["duration"]
    work = window.get("workload")
    if work and work["elapsed_ms"]:
        yield (
            work["device"] + "/" + work["direction"],
            "payload_GBps",
            (work["bytes"] / work["elapsed_ms"] / 1e6),
        )
    totals = defaultdict(dict)
    for row in window["rows"]:
        port = row["port"]
        if row["side"] in EVENTS:
            for event in EVENTS[row["side"]]:
                for key in (event, event + "_per_s", "net_" + event + "_per_s"):
                    if key in row:
                        yield port, key, row[key]
                        if row["side"] == "ddrc" and key == event:
                            chip = port.split("_")[1]
                            totals[chip, event][port] = row[key]
            continue
        for key in ("retry_req_sum", "retry_ack_sum", "crc_error_sum"):
            yield port, key, row[key]
        if row.get("payload_direction"):
            for key in ("payload_bytes", "payload_B_per_packet", "payload_efficiency_pct"):
                yield port + "/" + row["payload_direction"], key, row[key]
        for d in ("tx", "rx"):
            for key, value in row.items():
                if key.startswith(d + "_"):
                    yield port + "/" + d, key[3:], value

    for (chip, event), channels in totals.items():
        # Different channel selections must not share a comparison row.
        ids = ",".join(sorted(port.split("_ddrc")[1] for port in channels))
        yield f"{chip}/ddrc[{ids}]", event, sum(channels.values())


def summaries(paths, merge_rounds=False):
    groups = []
    for path in paths:
        trace = json.loads(path.read_text(encoding="utf-8"))
        phases = defaultdict(list)
        for w in analyze(trace):
            if w["exit_code"]:
                raise ValueError(f"{path}: workload exited with {w['exit_code']}")
            name = w.get("phase", "")
            if merge_rounds:
                name = " ".join(
                    t for t in name.split() if not re.fullmatch(r"r(?:ound)?[0-9]+", t, re.I)
                )
            phases[name].append(w)
        for phase, windows in phases.items():
            values = defaultdict(list)
            for window in windows:
                for point, metric, value in _measurements(window):
                    if value is not None:
                        values[point, metric].append(value)
            groups.append(
                dict(
                    file=str(path),
                    phase=phase,
                    count=len(windows),
                    wide=sum(w["wide_span"] for w in windows),
                    stats={
                        key: (median(xs), min(xs), max(xs), len(xs)) for key, xs in values.items()
                    },
                )
            )
    return groups


def _csv(out, groups):
    writer = csv.writer(out)
    writer.writerow(
        ["file", "phase", "point", "metric", "n", "median", "min", "max", "delta", "change_pct"]
    )
    for group in groups:
        for key, (mid, low, high, n) in group["stats"].items():
            base = groups[0]["stats"].get(key)
            delta = mid - base[0] if base else None
            pct = 100 * delta / base[0] if base and base[0] else None
            writer.writerow([group["file"], group["phase"], *key, n, mid, low, high, delta, pct])


def compare(traces, output, csv_path=None, merge_rounds=False):
    paths = [Path(p) for p in traces]
    files = paths + [Path(output)] + ([Path(csv_path)] if csv_path else [])
    if len(set(p.resolve() for p in files)) != len(files):
        raise ValueError("use distinct trace and output paths")
    groups = summaries(paths, merge_rounds)
    if len(groups) < 2:
        raise ValueError("compare needs at least two traces or phases")
    points = sorted(set().union(*(g["stats"].keys() for g in groups)))
    payload = {
        "groups": [{k: v for k, v in g.items() if k != "stats"} for g in groups],
        "rows": [[*key, [g["stats"].get(key) for g in groups]] for key in points],
    }
    data = json.dumps(payload, allow_nan=False).replace("<", "\\u003c")
    page = _asset("compare.html").replace("__DATA__", data)
    save(output, lambda out: out.write(page))
    if csv_path:
        save(csv_path, lambda out: _csv(out, groups))
    print(f"{len(groups)} scenarios · {output}")
