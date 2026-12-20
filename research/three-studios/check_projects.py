"""Open the published checkpoints with local native software, never with code from a ZIP."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import tempfile
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from PIL import Image

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parents[1] / "experiments/evidence/three-studios/results.json"
SUFFIX = {"pm": "photomind", "kl": "klad", "ar": "arcd"}


def verify_stage(lab, z, row, stage):
    name = row["id"]
    engine = row["engine"]
    number = stage["stage"]
    root = f"trials/{name}/"
    meta = json.loads(z.read(root + f"stage{number}.json"))
    relative = meta["file"].replace("\\", "/")
    if not re.fullmatch(r"attempt-\d+/art\." + SUFFIX[engine], relative):
        raise ValueError(relative)
    key = root + relative
    preview = z.read(root + f"stage{number}.png")
    if hashlib.sha256(preview).hexdigest() != stage["sha"]:
        raise ValueError(key)
    # Use a new empty working directory even between stages of the same drawing.
    with tempfile.TemporaryDirectory(dir=lab, prefix="open-check-") as folder:
        base = Path(folder).resolve()
        if base.parent != lab:
            raise ValueError(base)
        work = base / "trials" / name
        work.mkdir(parents=True)
        source = work / relative
        amount = 0
        for item in z.namelist():
            if item == key or item.startswith(key + "/"):
                rel = item.removeprefix(root)
                if "\\" in rel or ":" in rel or ".." in rel.split("/"):
                    raise ValueError(item)
                path = (work / rel).resolve()
                if path != source and not path.is_relative_to(source):
                    raise ValueError(item)
                path.parent.mkdir(exist_ok=True, parents=True)
                with path.open("xb") as file:
                    amount += file.write(z.read(item))
        if amount != stage["bytes"]:
            raise ValueError(f"Unexpected document size in {key}")
        (work / f"stage{number}.json").write_text(json.dumps({"file": relative}), encoding="utf-8")
        # Only local, trusted installation paths are used to choose executables.
        config = {"engine": engine}
        if engine == "kl":
            config["exe"] = str(lab / "klad/target/release/klad.exe")
        if engine == "ar":
            console = next((lab / "arc-verified").glob("*/resources/workspace/workbench/console"))
            config.update(exe=str(console / "arachne.exe"), console=str(console))
        (work / "runtime.json").write_text(json.dumps(config), encoding="utf-8")
        python = lab / ("pm-env" if engine == "pm" else "driver-env") / "Scripts/python.exe"
        target = base / "render"
        target.mkdir()
        subprocess.run(
            [python, "-I", "-X", "utf8", HERE / "reopen.py", base, name, "--worker", target],
            cwd=target,
            check=True,
            timeout=240,
        )
        with (
            Image.open(BytesIO(preview)) as expected,
            Image.open(target / "reopened.png") as actual,
        ):
            if (
                expected.size != actual.size
                or expected.convert("RGBA").tobytes() != actual.convert("RGBA").tobytes()
            ):
                raise ValueError(f"Round trip differs: {key}")
    print("OK", key, amount, stage["sha"], flush=True)


def verify(lab, downloads, rounds):
    rows = json.loads(RESULTS.read_bytes())["trials"]
    for n in rounds:
        path = downloads / f"teton-r{n}-projects.zip"
        with path.open("rb") as f:
            print(path.name, hashlib.file_digest(f, "sha256").hexdigest(), flush=True)
        with ZipFile(path) as z:
            trials = [t for t in rows if t["round"] == n]
            if len(trials) != 3 or any(len(t["stages"]) != 4 for t in trials):
                raise ValueError(n)
            for t in trials:
                for s in t["stages"]:
                    verify_stage(lab, z, t, s)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("lab", type=Path, help="Local isolated installations")
    parser.add_argument("downloads", type=Path, help="Verified study ZIPs")
    parser.add_argument("--round", action="append", type=int, choices=(1, 2, 3))
    args = parser.parse_args()
    verify(args.lab.resolve(), args.downloads.resolve(), args.round or [1, 2, 3])
