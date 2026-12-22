"""Atomic file replacement for inventories, traces and report exports."""

import json
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path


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


@contextmanager
def stream_trace(path, trace):
    """Keep complete windows on interruption, without retaining the full series."""
    path = Path(path)
    header = {k: v for k, v in trace.items() if k != "windows"}
    with tempfile.NamedTemporaryFile("wb", dir=path.parent, delete=False) as out:
        committed = None

        def append(window):
            nonlocal committed
            data = json.dumps(window, allow_nan=False, separators=(",", ":")).encode()
            out.write((b"," if committed is not None else b"") + data)
            out.flush()
            committed = out.tell()

        try:
            out.write(json.dumps(header, allow_nan=False).encode()[:-1] + b',"windows":[')
            yield append
        finally:
            try:
                if committed is not None:
                    # SIGINT may arrive while writing the next window.
                    out.seek(committed)
                    out.write(b"]}")
                    out.truncate()
                    out.close()
                    os.replace(out.name, path)
            finally:
                Path(out.name).unlink(missing_ok=True)
