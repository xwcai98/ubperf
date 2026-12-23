import csv

from .storage import save


def export_csv(path, windows):
    def write(out):
        fields = dict.fromkeys(["window", "duration", "span_ms", "wide_span", "exit_code"])
        if any("phase" in w for w in windows):
            fields["phase"] = None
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
                if "phase" in win:
                    record["phase"] = win["phase"]
                writer.writerow(record)

    save(path, write)
