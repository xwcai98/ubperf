"""Portable trace persistence, flat CSV and offline dashboard."""

import csv
import json
from importlib import resources

from .storage import raw as raw, save as save
from .terminal import terminal as terminal


def export_csv(path, windows):
    def write(out):
        fields = dict.fromkeys(["window", "duration", "span_ms", "wide_span", "exit_code"])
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
                    wide_span=win["wide_span"],
                    exit_code=win["exit_code"],
                    **row,
                )
                writer.writerow(record)

    save(path, write)


def _asset(name):
    if hasattr(resources, "files"):
        return resources.files("ubperf").joinpath(name).read_text(encoding="utf-8")
    return resources.read_text("ubperf", name, encoding="utf-8")


def html(path, windows, comparisons=(), topology=None):
    scripts = ("heatmap.js", "transfer.js", "flow.js", "views.js")
    template = _asset("dashboard.html").replace("__VIEWS__", "\n".join(map(_asset, scripts)))
    template = template.replace("__PHYSICAL__", _asset("physical.js"))
    inventory = None
    if topology is not None:
        from .topology import validate

        validate(topology)
        inventory = {
            "ports": topology["ports"],
            "links": [{"a": link["a"], "b": link["b"]} for link in topology["links"]],
        }
    payload = {"windows": windows, "references": comparisons, "inventory": inventory}
    data = json.dumps(payload, allow_nan=False).replace("<", "\\u003c")
    save(path, lambda out: out.write(template.replace("__WINDOWS__", data)))
