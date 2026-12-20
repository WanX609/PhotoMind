"""Benchmark directory browsing without opening or changing any of the projects."""

import argparse
import json
from pathlib import Path

from check_runtime import isolated_run, window


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="root containing projects and PNG exports")
    parser.add_argument("--idle", type=int, default=30, metavar="SECONDS")
    args = parser.parse_args()
    if not args.directory.is_dir() or not 0 <= args.idle <= 60:
        parser.error("Provide a directory and an idle sample length between 0 and 60 seconds")
    with isolated_run() as root:
        (root / "locations.json").write_text(
            json.dumps({"projects": str(args.directory.resolve())}), encoding="utf-8"
        )
        result = window(DIRECTORY=args.idle)
        if not result.get("count") or "down" not in result:
            raise RuntimeError("Test build does not support the gallery benchmark")
        print(json.dumps(result))


if __name__ == "__main__":
    main()
