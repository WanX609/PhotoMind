"""Collect the locked Rust dependency notices for desktop and wheel releases."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def collect(destination: Path):
    metadata = json.loads(
        subprocess.check_output(
            ["cargo", "metadata", "--format-version", "1", "--locked", "--offline"], cwd=ROOT
        )
    )
    for crate in metadata["packages"]:
        if crate["id"] in metadata["workspace_members"]:
            continue
        folder = Path(crate["manifest_path"]).parent
        notices = [
            path
            for path in folder.iterdir()
            if path.is_file()
            and path.name.upper().startswith(("LICENSE", "LICENCE", "NOTICE", "COPYING"))
        ]
        if not notices:
            raise RuntimeError(f"Missing native dependency license for {crate['name']}")
        output = destination / f"{crate['name']}-{crate['version']}"
        output.mkdir(parents=True, exist_ok=True)
        for path in notices:
            shutil.copy2(path, output / path.name)


if __name__ == "__main__":
    collect(Path(sys.argv[1]))
