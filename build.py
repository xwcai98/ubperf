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
        pkg.mkdir()
        for src in (root / "ubperf").iterdir():
            if src.suffix in (".py", ".html", ".js"):
                shutil.copyfile(src, pkg / src.name)
        (Path(tmp) / "__main__.py").write_text(
            "from ubperf.cli import main\nraise SystemExit(main())\n"
        )
        zipapp.create_archive(
            tmp, target=target, interpreter="/usr/bin/env python3", compressed=True
        )
    print(target)


if __name__ == "__main__":
    build()
