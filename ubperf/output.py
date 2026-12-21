"""Portable trace persistence, terminal bars, flat CSV and offline dashboard."""

import csv
import json
import os
import tempfile
from importlib import resources
from pathlib import Path

from .pmu import EVENTS


def save(path, content):
    path = Path(path)
    with tempfile.NamedTemporaryFile(
        "w", dir=path.parent, delete=False, encoding="utf-8", newline=""
    ) as out:
        try:
            content(out)
            out.close()
            os.replace(out.name, path)
        finally:
            if os.path.exists(out.name):
                os.unlink(out.name)


def raw(path, trace):
    save(path, lambda out: json.dump(trace, out, allow_nan=False, separators=(",", ":")))


def export_csv(path, windows):
    def write(out):
        fields = dict.fromkeys(["window", "duration", "span_ms", "exit_code"])
        for win in windows:
            for row in win["rows"]:
                fields.update(row)
        writer = csv.DictWriter(out, fieldnames=list(fields))
        writer.writeheader()
        for i, win in enumerate(windows, 1):
            for row in win["rows"]:
                record = dict(
                    window=i,
                    duration=win["duration"],
                    span_ms=win["span_ms"],
                    exit_code=win["exit_code"],
                    **row,
                )
                writer.writerow(record)

    save(path, write)


def _asset(name):
    if hasattr(resources, "files"):
        return resources.files("ubperf").joinpath(name).read_text(encoding="utf-8")
    return resources.read_text("ubperf", name, encoding="utf-8")


def html(path, windows, comparisons=()):
    template = _asset("dashboard.html").replace("__VIEWS__", _asset("views.js"))
    payload = {"windows": windows, "references": comparisons}
    data = json.dumps(payload, allow_nan=False).replace("<", "\\u003c")
    save(path, lambda out: out.write(template.replace("__WINDOWS__", data)))


def size(n):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1000 or unit == "TB":
            return f"{n:.2f}{unit}"
        n /= 1000


def terminal(win, limit=12):
    print(
        f"Window {win['duration']:.4f}s | max snapshot span {win['span_ms']:.1f}ms"
        " | UB bytes (decimal) / PMU raw counts"
    )
    if win["span_ms"] > win["duration"] * 250:
        print("! Wide snapshot span: rate uses port read intervals, not workload time.")
    if win["exit_code"]:
        print(f"! Workload exit {win['exit_code']}")
    for side in ("host", "npu"):
        rows = [r for r in win["rows"] if r["side"] == side]
        if not rows:
            continue
        rows.sort(key=lambda r: -max(r["tx_Bps"], r["rx_Bps"]))
        peak = max(rows[0]["tx_Bps"], rows[0]["rx_Bps"], 1)
        print(
            f"\n{side.upper()}   {len(rows)} ports   "
            + "   ".join(
                f"{d.upper()} {size(sum(r[d + '_business_bytes'] for r in rows))}"
                for d in ("tx", "rx")
            )
        )
        print("Port            TX/s       relative      RX/s       relative    TX/RX B/pkt")
        for row in rows[:limit]:
            rates = []
            for d in ("tx", "rx"):
                value = row[d + "_Bps"]
                bar = "#" * round(10 * value / peak)
                rates.append(f"{size(value):>10} {bar:<10}")
            avg = "/".join(
                "-" if row[k] is None else f"{row[k]:.1f}"
                for k in ("tx_mean_packet_B", "rx_mean_packet_B")
            )
            print(f"{row['port']:<13} {'  '.join(rates)}   {avg}")
        if len(rows) > limit:
            print(f"  + {len(rows) - limit} ports (use --limit {len(rows)} for all)")
        for key in ("retry_req_sum", "crc_error_sum"):
            if any(r[key] for r in rows):
                print(f"! {key}: {sum(r[key] or 0 for r in rows)}")
        for row in rows:
            if row.get("payload_bytes"):
                print(
                    f"  Known payload {row['port']}/{row['payload_direction']}: {size(row['payload_bytes'])}"
                )
                if row["payload_B_per_packet"] is not None:
                    print(f"  {row['payload_B_per_packet']:.2f} B/pkt (effective)")
                if row["payload_efficiency_pct"] is not None:
                    print(f"  {row['payload_efficiency_pct']:.2f}% of business + control")
        if "tx_net_Bps" in rows[0]:
            print(
                "  Idle-adjusted rate: "
                + "  ".join(
                    f"{d.upper()} {size(sum(r[d + '_net_Bps'] for r in rows))}/s"
                    for d in ("tx", "rx")
                )
            )

    for side, events in EVENTS.items():
        rows = [r for r in win["rows"] if r["side"] == side]
        if not rows:
            continue
        keys = [k for k in events if any(k in r for r in rows)]
        print(f"\n{side.upper()}  raw delta / rate per second (not bytes)")
        print(f"{'PMU':<32}" + "".join(f"{k:>23}" for k in keys))
        rows.sort(key=lambda r: -max(r.get(k + "_per_s", 0) for k in keys))
        for row in rows[:limit]:
            cells = [f"{row[k]:,} / {row[k + '_per_s']:.4g}" if k in row else "-" for k in keys]
            print(f"{row['port']:<32}" + "".join(f"{v:>23}" for v in cells))
        if len(rows) > limit:
            print(f"  + {len(rows) - limit} PMUs (use --limit {len(rows)} for all)")
