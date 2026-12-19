"""Exercise the desktop with isolated copies of long, multi-revision projects."""

import argparse
import json
import shutil
from pathlib import Path

from check_runtime import isolated_run, window


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("projects", type=Path, nargs="+")
    parser.add_argument(
        "--edit", action="store_true", help="test a tab switch and six brush edits on the copies"
    )
    args = parser.parse_args()
    with isolated_run() as root:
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
        print(json.dumps(window(SEEK=1, PERF=int(args.edit)), ensure_ascii=False))


if __name__ == "__main__":
    main()
