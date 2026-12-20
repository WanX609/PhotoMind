"""Reopen the deliverable version in a clean process and compare native pixels."""

from __future__ import annotations

import argparse
import contextlib
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path


def read(path):
    return json.loads(path.read_bytes())


def worker(work, target):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from studio import Studio

    src = work / read(max(work.glob("stage[1-4].json")))["file"]
    # Do not carry a Klad preview/cache into the test bundle.
    copy = target / "input" / src.name
    copy.parent.mkdir()
    if src.is_dir():
        shutil.copytree(src, copy, ignore=shutil.ignore_patterns(".cache"))
    else:
        shutil.copy2(src, copy)
    with contextlib.closing(Studio(read(work / "runtime.json"), target, copy, 0)) as s:
        s.start()
        s.render(target / "reopened.png")


def verify(lab, name):
    import numpy as np
    from PIL import Image

    work = lab / "trials" / name
    target = lab / "reopened" / name
    target.mkdir(parents=True, exist_ok=True)
    run = target / f"check-{len(list(target.glob('check-*'))) + 1:02d}"
    run.mkdir()
    kind = read(work / "runtime.json")["engine"]
    python = lab / ("pm-env" if kind == "pm" else "driver-env") / "Scripts/python.exe"
    start = time.perf_counter()
    with (run / "log.txt").open("wb") as log:
        result = subprocess.run(
            [python, "-I", "-X", "utf8", __file__, lab, name, "--worker", str(run)],
            cwd=run,
            stdout=log,
            stderr=subprocess.STDOUT,
            check=False,
        )
    detail = {"status": result.returncode, "seconds": round(time.perf_counter() - start, 4)}
    if not result.returncode:
        a, b = [
            np.asarray(Image.open(p).convert("RGBA"), dtype=np.int16)
            for p in (max(work.glob("stage[1-4].png")), run / "reopened.png")
        ]
        diff = np.abs(a - b)
        detail.update(
            changed=int(np.count_nonzero(diff.max(axis=2))),
            maximum=int(diff.max()),
            mean=float(diff.mean()),
        )
    (run / "outcome.json").write_text(json.dumps(detail), encoding="utf-8")
    print(name, detail, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("lab", type=Path)
    parser.add_argument("label", nargs="+")
    parser.add_argument("--worker", type=Path)
    args = parser.parse_args()
    for label in args.label:
        if args.worker:
            worker(args.lab.resolve() / "trials" / label, args.worker)
        else:
            verify(args.lab.resolve(), label)
