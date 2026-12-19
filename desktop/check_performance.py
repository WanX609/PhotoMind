"""Exercise the desktop with isolated copies of long, multi-revision projects."""

import argparse
import json
import os
import shutil
import stat
import subprocess
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / ".artifacts" / "desktop-check"
APP = (
    ROOT
    / "dist"
    / ("PhotoMind-0.11" if os.getenv("PHOTOMIND_SIDE_BY_SIDE") == "1" else "PhotoMind")
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("projects", type=Path, nargs="+")
    args = parser.parse_args()
    run = uuid.uuid4().hex
    base = PROFILE / "runs"
    base.mkdir(exist_ok=True, parents=True)
    root = base / ("test-" + run)
    if not base.resolve().is_relative_to(ROOT):
        raise ValueError("Test location must be inside this checkout")
    root.mkdir()
    app = None
    try:
        for number, source in enumerate(args.projects):
            if source.suffix.lower() not in (".impasto", ".photomind"):
                raise ValueError("Use a PhotoMind project with stroke and version history")
            dest = root / f"test-{number}{source.suffix}"
            shutil.copyfile(source, dest)
            for parent in (source.parent / "导出", source.parent):
                png = parent / (source.stem + ".png")
                if png.is_file():
                    shutil.copyfile(png, dest.with_suffix(".png"))
                    break
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = subprocess.SW_HIDE
        start = time.time_ns()
        env = {k: v for k, v in os.environ.items() if not k.startswith("PHOTOMIND_TEST_")}
        app = subprocess.Popen(
            [str(APP / "PhotoMind.exe"), "--self-test"],
            cwd=APP,
            startupinfo=startup,
            env={**env, "PHOTOMIND_TEST_SESSION": run, "PHOTOMIND_TEST_SEEK": "1"},
        )
        rc = app.wait(timeout=205)
        result = PROFILE / "report.json"
        if not result.exists() or result.stat().st_mtime_ns < start:
            raise RuntimeError("No fresh desktop result")
        report = json.loads(result.read_bytes())
        print(json.dumps(report, ensure_ascii=False))
        return int(bool(rc or not report["ok"]))
    finally:
        if app is not None and app.poll() is None:
            app.terminate()
            app.wait(timeout=8)
        if (
            root.resolve().parent == base.resolve()
            and root.name == "test-" + run
            and not root.is_symlink()
            and not (root.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
        ):
            shutil.rmtree(root)


if __name__ == "__main__":
    sys.exit(main())
