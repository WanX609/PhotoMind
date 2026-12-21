"""Measure an edited layer stack in an isolated desktop engine, without saving either file."""

import argparse
import hashlib
import json
import os
import tempfile
from pathlib import Path
from time import perf_counter

import numpy as np
from PIL import Image


def measure(root, project, layers, proof):
    from desktop.engine import Studio

    studio = Studio(root)
    try:
        start = perf_counter()
        initial = studio.request("open", 1, path=project)
        opened = perf_counter()
        base = initial["revision"]
        studio.request("receiveStart", 1, {"base": base}, layers)
        studio.receiving.future.result()
        trial = studio.request("receivePoll", 1)
        proposed = perf_counter()
        if "ticket" not in trial:
            raise ValueError("Use a layered copy with actual changes")
        studio.request("adopt", 1, {"base": base, "ticket": trial["ticket"]})
        accepted = perf_counter()
        doc = studio.sessions[1].doc
        doc.render_stats(reset=True)
        refreshed = studio.request("sync", 1)
        synced = perf_counter()
        pixels = np.asarray(trial["image"])
        np.testing.assert_array_equal(pixels, np.asarray(refreshed["image"]))
        result = {
            "size": list(trial["image"].size),
            "counts": trial["report"]["counts"],
            "open_s": round(opened - start, 3),
            "review_s": round(proposed - opened, 3),
            "accept_ms": round((accepted - proposed) * 1000, 2),
            "next_frame_ms": round((synced - accepted) * 1000, 2),
            "replayed_operations": doc.render_stats()["operations"],
            "rgba_sha256": hashlib.sha256(pixels.tobytes()).hexdigest(),
        }
        if proof:
            with Image.open(proof) as reference:
                delta = np.abs(pixels.astype("i2") - np.asarray(reference.convert("RGBA")))
            result.update(
                rgb_mae=round(float(delta[..., :3].mean()), 6),
                rgb_max=int(delta[..., :3].max()),
                alpha_max=int(delta[..., 3].max()),
            )
        return result
    finally:
        studio.loader.shutdown(wait=True, cancel_futures=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("layers", type=Path)
    parser.add_argument("--proof", type=Path, help="Optional sRGB PNG from the other editor")
    args = parser.parse_args()
    os.environ["IMPASTO_LIVE"] = "0"
    with tempfile.TemporaryDirectory() as folder:
        print(json.dumps(measure(Path(folder), args.project, args.layers, args.proof)))


if __name__ == "__main__":
    main()
