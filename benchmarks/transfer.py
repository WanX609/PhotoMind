"""Reproducible read/preview/export costs in isolated processes. No network or external art."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np
from impasto import Canvas
from impasto.viewer import _Frame, _Studio
from PIL import Image
from run import cpu, memory, timed


def fixture(dense):
    w, h = (2048, 1536) if dense else (4096, 3072)
    c = Canvas(w, h)
    rng = np.random.default_rng(572)
    with c.edit("Fixture"):
        for i in range(2 if dense else 16):
            if i:
                c.layer(f"marks-{i}")
            if dense and i == 0:
                c.gradient((0, 0), (w, h), "#171c43", "#f7a95f")
            if dense:
                paths = rng.uniform((0, 0), (w, h), (4096, 1, 2))
            else:
                center = np.array([120 + (i % 4) * 1260, 112 + (i // 4) * 970])
                paths = center + rng.uniform(-155, 155, (96, 1, 2))
            n = len(paths)
            tracks = np.concatenate([paths, paths + [14, -5]], axis=1)
            c.strokes(
                tracks,
                rng.integers(0, 256, (n, 3), dtype="u1"),
                rng.uniform(4, 36, n),
                brush="filbert",
                opacity=0.77,
                seed=i,
            )
    return c


def decoded(psd, ora, total):
    from psd_tools import PSDImage

    result = hashlib.sha256()
    doc = PSDImage.open(psd)
    assert len(doc) == total
    with zipfile.ZipFile(ora) as archive:
        data = ET.fromstring(archive.read("stack.xml"))
        layers = list(reversed(data.findall(".//layer")))
        for item, node in zip(layers, doc, strict=True):
            assert item.get("name") == node.name
            offset = int(item.get("x")), int(item.get("y"))
            assert offset == (node.left, node.top)
            with Image.open(io.BytesIO(archive.read(item.get("src")))) as raster:
                image = node.topil(apply_icc=False)
                assert raster.size == image.size and raster.tobytes() == image.tobytes()
                result.update(str((offset, raster.size)).encode())
                result.update(raster.tobytes())
    return result.hexdigest()


def case(dense):
    c = fixture(dense)
    snap = c.snapshot()
    snap.read((0, 0, 320, 320))
    row = {}
    readings = []
    for _ in range(5):
        rgba = timed(row, "read_ms", snap.read)
        readings.append(row["read_ms"])
        digest = hashlib.sha256(rgba).hexdigest()
        assert row.setdefault("rgba_hash", digest) == digest
        del rgba
    row["read_ms"] = statistics.median(readings)
    row["linear_hash"] = hashlib.sha256(snap.read((47, 11, 817, 489), linear=True)).hexdigest()
    frame = _Frame(1, "committed", c.version, "fixture", c._state, (), c._renderer.size)
    studio = _Studio(1024)
    thumbs = timed(row, "thumbs_ms", studio.request, frame, "thumbs.png", {})
    row["thumbs_hash"] = hashlib.sha256(thumbs).hexdigest()
    row["preview_peak_mib"] = memory()
    full = timed(row, "preview_ms", studio.request, frame, "frame.png", {})
    row["preview_hash"] = hashlib.sha256(full).hexdigest()
    del studio
    with tempfile.TemporaryDirectory() as td:
        psd, ora = (Path(td) / name for name in ("art.psd", "art.ora"))
        timed(row, "psd_ms", c.export, psd, psd_depth=8)
        timed(row, "ora_ms", c.export, ora)
        row["peak_mib"] = memory()
        row["layers_hash"] = decoded(psd, ora, len(c.layers()))
        with (
            zipfile.ZipFile(ora) as archive,
            archive.open("mergedimage.png") as stream,
            Image.open(stream) as im,
        ):
            assert hashlib.sha256(im.tobytes()).hexdigest() == row["rgba_hash"]
    return row


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--worker", choices=["dense", "sparse"])
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--output", type=Path, default=Path(".artifacts/benchmarks/transfer.json"))
    parser.add_argument("--baseline", type=Path)
    args = parser.parse_args()
    if args.worker:
        print(json.dumps(case(args.worker == "dense")))
        return
    if args.rounds < 1:
        parser.error("--rounds must be positive")
    baseline = json.loads(args.baseline.read_text("utf-8")) if args.baseline else None
    report = {
        "cpu": cpu(),
        "python": platform.python_version(),
        "threads": os.getenv("RAYON_NUM_THREADS"),
        "runs": {},
        "medians": {},
    }
    for key in ("dense", "sparse"):
        rows = report["runs"][key] = []
        for _ in range(args.rounds):
            output = subprocess.check_output([sys.executable, __file__, "--worker", key])
            rows.append(json.loads(output))
        medians = report["medians"][key] = {}
        for name in rows[0]:
            if name.endswith("_hash"):
                assert len({row[name] for row in rows}) == 1
                if baseline:
                    assert baseline["runs"][key][0][name] == rows[0][name], (key, name)
            else:
                medians[name] = statistics.median(r[name] for r in rows)
        print(key, medians, flush=True)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
