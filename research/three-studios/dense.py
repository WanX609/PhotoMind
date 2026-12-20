"""Make a denser, separate reconstruction after the timed runs. No reference photo is read.

Only use with audited benchmark source. Each CLI reconstruction must reproduce the four original
stage PNGs pixel for pixel. If a changed batch boundary affects rendering, we keep the original
in-run capture as ground truth and reject the alternate movie.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import runpy
import shutil
import subprocess
from pathlib import Path

from recordings import encode_cuts, read, verify_movie
from studio import Studio


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def project(work, stage):
    return work / read(work / f"stage{stage}.json")["file"].replace("\\", "/")


class Replay(Studio):
    def __init__(self, config, target, previous, stage, batch):
        super().__init__(config, target, previous, stage)
        self.batch = batch
        self.since = 0

    def capture(self):
        if self.since:
            self.render(self.folder / f"native-{self.frames:04d}.png")
            self.frames += 1
            self.since = 0

    def group(self, rows, send):
        # Do not change command order, layer names, brush parameters or random seeds.
        result = None
        pos = 0
        while pos < len(rows):
            n = min(len(rows) - pos, self.batch - self.since)
            result = send(rows[pos : pos + n])
            pos += n
            self.since += n
            if self.since == self.batch:
                self.capture()
        return result

    def apply(self, ops):
        return self.group(ops, super().apply)

    def paint(self, layer, rows):
        # Each original call begins a fresh sequence of native 64-stroke requests.
        # Keep those boundaries so a new group never straddles two calls.
        self.capture()
        send = super().paint
        return self.group(rows, lambda items: send(layer, items))

    def snap(self):
        self.capture()


def worker(work, target, batch):
    config = read(work / "runtime.json")
    for n in range(1, 5):
        dest = target / f"stage-{n}"
        dest.mkdir()
        previous = project(work, n - 1) if n > 1 else None
        script = project(work, n).parent / "source.py"
        with contextlib.closing(Replay(config, dest, previous, n, batch)) as s:
            runpy.run_path(str(script), init_globals=s.start())
            s.finish()


def native_movie(lab, work, path, target):
    # Export a disposable copy. Never update the original study or its saved history.
    src = project(work, 4)
    copy = target / src.name
    shutil.copy2(src, copy)
    with (target / "export.log").open("wb") as stdout:
        subprocess.run(
            [
                lab / "pm-env/Scripts/photomind.exe",
                "export",
                copy,
                path,
                "--resolution",
                "0",
                "--duration",
                "24",
            ],
            cwd=target,
            check=True,
            stdout=stdout,
            stderr=subprocess.STDOUT,
        )
    assert sha(src) == sha(copy)
    stream = verify_movie(path)
    if abs(float(stream["duration"]) - 24) > 0.06:
        raise ValueError("Unexpected video duration")
    return {"method": "native-photomind-history", "projectSha": sha(src), "stream": stream}


def render(lab, label, batch):
    from PIL import Image

    work = lab / "trials" / label
    root = lab / "replay-tmp" / label
    target = root / f"run-{1 + len(list(root.glob('run-*'))):02d}"
    target.mkdir(parents=True)
    out = lab / "replays"
    out.mkdir(exist_ok=True)
    movie = out / f"{label}.mp4"
    meta = out / f"{label}.json"
    if movie.exists() or meta.exists():
        raise FileExistsError("Existing replay. Preserve it or archive it explicitly.")
    path = target / movie.name
    if label.endswith("pm"):
        info = native_movie(lab, work, path, target)
    else:
        exe = lab / "driver-env/Scripts/python.exe"
        with (target / "worker.log").open("wb") as stdout:
            subprocess.run(
                [
                    exe,
                    "-E",
                    "-s",
                    "-X",
                    "utf8",
                    __file__,
                    lab,
                    label,
                    "--batch",
                    str(batch),
                    "--worker",
                    target,
                ],
                cwd=target,
                check=True,
                stdout=stdout,
                stderr=subprocess.STDOUT,
            )
        cuts = []
        checks = []
        for n in range(1, 5):
            dest = target / f"stage-{n}"
            final = dest / "final.png"
            original = work / f"stage{n}.png"
            with Image.open(final) as im, Image.open(original) as expected:
                if im.convert("RGBA").tobytes() != expected.convert("RGBA").tobytes():
                    raise ValueError(f"{label} stage {n}: reconstruction diverged")
            checks.append(
                {"stage": n, "renderSha": sha(final), "originalSha": sha(original), "changed": 0}
            )
            for image in [*sorted(dest.glob("native-*.png")), final]:
                digest = sha(image)
                if cuts and cuts[-1]["sha256"] == digest:
                    continue
                cuts.append(
                    {"file": image.relative_to(target).as_posix(), "stage": n, "sha256": digest}
                )
        assert len(cuts) > 4
        for i, frame in enumerate(cuts):
            frame.update(
                cutStartFrame=round(i * 648 / len(cuts)),
                cutDurationFrames=round((i + 1) * 648 / len(cuts))
                - round(i * 648 / len(cuts))
                + (72 if i + 1 == len(cuts) else 0),
            )
            if not frame["cutDurationFrames"]:
                raise ValueError("Too many source frames")
        stream = encode_cuts(target, path, cuts)
        info = {
            "method": "native-cli-reconstruction",
            "batch": batch,
            "frames": cuts,
            "verification": checks,
            "stream": stream,
        }
    info.update(sha256=sha(path), trial=label)
    shutil.copyfile(path, movie)
    meta.write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    print(label, info["method"], len(info.get("frames", [])), info["stream"], flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("lab", type=Path)
    p.add_argument("labels", nargs="+")
    p.add_argument("--batch", type=int, default=512)
    p.add_argument("--worker", type=Path)
    p.add_argument(
        "--reviewed", action="store_true", help="The individual painting scripts have been reviewed"
    )
    args = p.parse_args()
    lab = args.lab.resolve()
    if args.batch < 64 or args.batch % 64:
        p.error("Use a positive multiple of 64 to retain native Arachne batches")
    if args.worker:
        worker(lab / "trials" / args.labels[0], args.worker, args.batch)
    elif args.reviewed:
        for name in args.labels:
            render(lab, name, args.batch)
    else:
        p.error("Pass --reviewed only after reading the scripts first")
