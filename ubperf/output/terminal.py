"""Text summaries for both live and offline observations."""

from ubperf.events import EVENTS


def size(n):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1000 or unit == "TB":
            return f"{n:.2f}{unit}"
        n /= 1000


def terminal(win, limit=12):
    if "phase" in win:
        print(f"Phase: {win['phase']}")
    print(
        f"Window {win['duration']:.4f}s | max snapshot span {win['span_ms']:.1f}ms"
        " | UB bytes (decimal) / PMU raw counts"
    )
    if win["wide_span"]:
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
        has_ctrl = any(r["tx_control_packets"] is not None for r in rows)
        print(
            "Port            TX/s       relative      RX/s       relative    TX/RX B/pkt"
            + ("   TX/RX ctrl pkt/s" if has_ctrl else "")
        )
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
            if has_ctrl:
                avg += "   " + "/".join(
                    "-" if row[k] is None else f"{row[k]:.1f}"
                    for k in ("tx_control_packets_per_s", "rx_control_packets_per_s")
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

    flows = win.get("paths", [])
    if flows:
        print("\nUB endpoint matches | observed TX / RX | relative gap | boundary skew")
        for flow in flows[:limit]:
            print(
                f"{flow['source']} -> {flow['target']}   {size(flow['tx'])} / {size(flow['rx'])}   {flow['error']:.2%}   {flow['status']}   {flow['skew_ms']:.3f}ms"
            )
        if len(flows) > limit:
            print(f"  + {len(flows) - limit} directional matches")
