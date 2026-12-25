"""Create one portable executable zipapp. Requires only Python 3.8+."""

import shutil
import tempfile
import zipapp
from pathlib import Path


def build():
    root = Path(__file__).resolve().parent
    target = root / "dist" / "ubperf"
    target.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        pkg = Path(tmp) / "ubperf"
        shutil.copyfile(root / "LICENSE", Path(tmp) / "LICENSE")
        source = root / "ubperf"
        for src in source.rglob("*"):
            if src.is_file() and src.suffix in {".py", ".html", ".css", ".js"}:
                dest = pkg / src.relative_to(source)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dest)
        (Path(tmp) / "__main__.py").write_text(
            "from ubperf.cli import main\nraise SystemExit(main())\n"
        )
        zipapp.create_archive(
            tmp, target=target, interpreter="/usr/bin/env python3", compressed=True
        )
    headers = target.parent / "include"
    headers.mkdir(exist_ok=True)
    shutil.copyfile(root / "include/ubperf.h", headers / "ubperf.h")
    print(target)


if __name__ == "__main__":
    build()
