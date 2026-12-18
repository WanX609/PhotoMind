"""Measure uncached full redraws and verify local reads against the same float pixels."""

import argparse
import gc
import hashlib
import json
import os
import statistics
import time
from pathlib import Path

import numpy as np
from impasto import Canvas


def measure(path, rounds, parallel):
    start = time.perf_counter()
    canvas = Canvas.open(path, parallel=parallel)
    load = round((time.perf_counter() - start) * 1000, 2)
    w, h = canvas.size
    width, height = min(w, 115), min(h, 33)
    crops = []
    for fraction in (0, 0.5, 1):
        x, y = round((w - width) * fraction), round((h - height) * fraction)
        box = (x, y, x + width, y + height)
        canvas.clear_cache()
        crops.append((box, canvas.read(box, linear=True)))
    samples = []
    expected = None
    for _ in range(rounds):
        canvas.clear_cache()
        start = time.perf_counter()
        pixels = canvas.read(linear=True)
        samples.append(round((time.perf_counter() - start) * 1000, 2))
        digest = hashlib.sha256(pixels).hexdigest()
        if expected is not None:
            assert digest == expected, path
        else:
            for (x, y, r, b), crop in crops:
                np.testing.assert_array_equal(crop, pixels[y:b, x:r])
            expected = digest
        del pixels
    return {
        "load_ms": load,
        "ms": samples,
        "median_ms": statistics.median(samples),
        "hash": expected,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--against", type=Path, help="require matching hashes in a prior report")
    parser.add_argument("--serial", action="store_true")
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("need at least one measured round")
    reference = json.loads(args.against.read_bytes()) if args.against else None
    os.environ["IMPASTO_LIVE"] = "0"
    result = {}
    paths = sorted((Path(__file__).resolve().parents[1] / "gallery").glob("*.impasto"))
    if not paths:
        parser.error("no gallery files")
    for path in paths:
        row = measure(path, args.rounds, not args.serial)
        if reference:
            assert row["hash"] == reference[path.stem]["hash"], path
        result[path.stem] = row
        print(path.stem, row["median_ms"], row["hash"][:12], flush=True)
        gc.collect()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    main()
