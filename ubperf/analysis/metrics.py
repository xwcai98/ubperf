"""Compute directional metrics without treating absent counters as zero."""

import re

from ubperf.analysis.quality import timing
from ubperf.analysis.workload import workload
from ubperf.events import EVENTS, NAMES
from ubperf.model import Port, phase_name


def _delta(start, end, key):
    if key not in start or key not in end:
        if key in start or key in end:
            raise ValueError(f"counter disappeared or appeared: {key}")
        return None
    change = end[key] - start[key]
    if change < 0:
        raise ValueError(f"{key} decreased (reset or wrap), discard this window")
    return change


def _fields(sample):
    values = sample["values"]
    if not isinstance(values, dict) or any(type(v) is not int or v < 0 for v in values.values()):
        raise ValueError("invalid raw counters")
    return values


def _direction(before, after, direction, flit, host):
    dl = "dl" if host else "stat"
    nl = "nl" if host else "stat"

    def diff(layer, key):
        return _delta(before[layer]["values"], after[layer]["values"], key)

    def link(name):
        return diff(dl, direction + "_" + name)

    # Use the midpoint of each command as the best available read timestamp.
    a, b = before[dl], after[dl]
    seconds = ((b["begin"] - a["begin"]) + (b["end"] - a["end"])) / 2e9
    if seconds <= 0:
        raise ValueError("zero sampling interval")
    flits = link("busi_flit_num")
    packets = link("busi_pkt_num")
    control = link("ctrl_pkt_flit_num")
    ctrl_packets = link("ctrl_pkt_num")
    if flits is None or (host and None in (packets, control, ctrl_packets)):
        raise ValueError("missing required DL counter")
    traffic = flits * flit
    ctrl = control * flit if control is not None else None
    total = traffic + ctrl if ctrl is not None else None
    result = dict(
        seconds=seconds,
        business_bytes=traffic,
        Bps=traffic / seconds,
        packets=packets,
        mean_packet_B=traffic / packets if packets else None,
        control_bytes=ctrl,
        control_packets=ctrl_packets,
        control_flits=control,
        control_packets_per_s=ctrl_packets / seconds if ctrl_packets is not None else None,
        mean_control_flits=control / ctrl_packets if ctrl_packets and control is not None else None,
        control_per_packet=ctrl_packets / packets if packets and ctrl_packets is not None else None,
        control_flits_per_KiB=control * 1024 / traffic if traffic and control is not None else None,
        control_pct=100 * ctrl / total if total else None,
    )
    for name, key in (
        ("mem", "ub_mem_pkt_cnt"),
        ("ctph", "ub_umoc_ctph_cnt"),
        ("ntph", "ub_umoc_ntph_cnt"),
    ):
        field = key + "_" + direction
        # On A5-08, ubctl NL appears interval-based. Its first read opens the
        # interval and the second reports it. NPU stat fields are cumulative.
        if host:
            result[name] = after.get("nl", {}).get("values", {}).get(field)
        else:
            result[name] = diff(nl, field)
    return result


def _port(window, name, flit):
    port = Port.parse(name)
    before, after = window["before"][name], window["after"][name]
    host = port.side == "host"
    layers = {"dl"} if host else {"stat"}
    if host and "nl" in before:
        layers.add("nl")
    for sample, start in ((before, True), (after, False)):
        if set(sample) != layers:
            raise ValueError("missing or unexpected counter layer")
        for entry in sample.values():
            begin, end = entry["begin"], entry["end"]
            if type(begin) is not int or type(end) is not int:
                raise ValueError("invalid read timestamps")
            if not (
                0 <= begin <= end and (end <= window["start"] if start else begin >= window["stop"])
            ):
                raise ValueError("counter read overlaps workload or invalid timestamp")
            if _fields(entry).get("port_id") != port.port:
                raise ValueError("port identity mismatch")
    row = dict(port=name, side=port.side)
    dl = "dl" if host else "stat"
    for key in ("retry_req_sum", "retry_ack_sum", "crc_error_sum"):
        row[key] = _delta(before[dl]["values"], after[dl]["values"], key)
    for direction in ("tx", "rx"):
        values = _direction(before, after, direction, flit, host)
        row.update({direction + "_" + k: v for k, v in values.items()})
    return row


def _monitor(window, name):
    side = next((k for k, pattern in NAMES.items() if re.fullmatch(pattern, name)), None)
    before, after = window["before"][name], window["after"][name]
    if not side or not before or set(before) != set(after) or set(before) - set(EVENTS[side]):
        raise ValueError("invalid PMU or event set")
    row = dict(port=name, side=side)
    for event in before:
        a, b = before[event], after[event]
        for sample in (a, b):
            if any(
                type(sample[k]) is not int or sample[k] < 0
                for k in ("value", "begin", "end", "enabled", "running")
            ):
                raise ValueError("invalid perf read")
        if (
            not a["begin"]
            <= a["end"]
            <= window["start"]
            <= window["stop"]
            <= b["begin"]
            <= b["end"]
        ):
            raise ValueError("invalid PMU timestamps")
        enabled = _delta(a, b, "enabled")
        running = _delta(a, b, "running")
        if not running or running != enabled:
            raise ValueError(
                f"{event} scheduled {running}/{enabled} ns. Reduce devices or stop competing perf sessions"
            )
        row[event] = _delta(a, b, "value")
        row[event + "_per_s"] = row[event] * 1e9 / running
    return row


def _window(window, flit):
    if any(type(window[k]) is not int for k in ("start", "stop")):
        raise ValueError("invalid timestamps")
    if window.get("exit_code") is not None and type(window["exit_code"]) is not int:
        raise ValueError("invalid exit status")
    if window["start"] > window["stop"] or not window["before"]:
        raise ValueError("invalid window boundaries")
    if not all(isinstance(window[k], dict) for k in ("before", "after")):
        raise ValueError("invalid snapshot")
    if set(window["before"]) != set(window["after"]):
        raise ValueError("port set changed between snapshots")
    rows = []
    for name in window["before"]:
        try:
            rows.append(
                _monitor(window, name) if name.startswith("hisi_") else _port(window, name, flit)
            )
        except ValueError as exc:
            raise ValueError(f"{name}: {exc}") from exc
    quality, boundaries = timing(window)
    for row in rows:
        if row["port"] in boundaries:
            row["before_midpoint_x2_ns"], row["after_midpoint_x2_ns"] = boundaries[row["port"]]
    return dict(
        **quality,
        rows=rows,
        exit_code=window.get("exit_code"),
    )


def _payload(windows, spec):
    port, d, size = spec["port"], spec["direction"], spec["bytes"]
    if d not in ("tx", "rx") or type(size) is not int or size <= 0:
        raise ValueError("invalid payload")
    for win in windows:
        if win["exit_code"]:
            raise ValueError("cannot attribute payload to a failed workload")
        for row in win["rows"]:
            # Same columns on all rows for CSV. Never attribute a payload twice.
            row.update(
                payload_direction=None,
                payload_bytes=None,
                payload_B_per_packet=None,
                payload_efficiency_pct=None,
            )
            if row["port"] == port and row["side"] not in EVENTS:
                traffic = row[d + "_business_bytes"]
                packets = row[d + "_packets"]
                control = row[d + "_control_bytes"]
                if size > traffic:
                    raise ValueError("payload exceeds observed business bytes")
                row.update(
                    payload_direction=d,
                    payload_bytes=size,
                    payload_B_per_packet=size / packets if packets else None,
                    payload_efficiency_pct=100 * size / (traffic + control)
                    if control is not None
                    else None,
                )
        if port not in {r["port"] for r in win["rows"] if r["side"] not in EVENTS}:
            raise ValueError("payload port not found")


def analyze(trace):
    """Baseline correction applies to rates only. Preserve unadjusted data."""
    try:
        if trace["schema"] != "ubperf/1" or not trace["windows"] or trace["flit_bytes"] != 20:
            raise ValueError("unsupported schema, flit size or empty trace")
        windows = [_window(w, 20) for w in trace["windows"]]
        for i, (raw, win) in enumerate(zip(trace["windows"], windows), 1):
            if "phase" in raw:
                name = phase_name(raw["phase"])
                win.update(phase=name, caption=f"{i} · {name}")
            if "workload" in raw:
                win["workload"] = workload(raw["workload"], win)
        ports = {row["port"] for row in windows[0]["rows"]}
        if any({r["port"] for r in w["rows"]} != ports for w in windows):
            raise ValueError("port set changed across windows")
        if "baseline" in trace:
            idle = {r["port"]: r for r in _window(trace["baseline"], 20)["rows"]}
            if set(idle) != ports:
                raise ValueError("wrong baseline ports")
            for w in windows:
                for row in w["rows"]:
                    if row["side"] in EVENTS:
                        for key in list(row):
                            if key.endswith("_per_s"):
                                row["net_" + key] = max(0, row[key] - idle[row["port"]][key])
                        continue
                    for d in ("tx", "rx"):
                        key = d + "_Bps"
                        row[d + "_net_Bps"] = max(0, row[key] - idle[row["port"]][key])
        if "payload" in trace:
            _payload(windows, trace["payload"])
        return windows
    except (KeyError, TypeError, AttributeError, OverflowError) as exc:
        raise ValueError(f"invalid ubperf trace: {exc}") from exc
