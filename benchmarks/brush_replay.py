"""Repaint identical recorded paths with the filtered tip. Do not alter the source."""

import argparse
import json
from pathlib import Path

import numpy as np
from atelier import impact
from impasto import Canvas
from PIL import Image


def replay(source, out):
    out.mkdir(parents=True, exist_ok=True)
    path = source.with_name("filtered.impasto")
    if path.exists():
        raise FileExistsError(f"Use a fresh copy of the input folder. Already exists: {path}")
    doc = Canvas.open(source)
    trial = doc.draft()
    strokes = []
    lights = []
    for layer in doc.layers():
        if layer["group"] or layer.get("adjustment"):
            continue
        for mark in doc.operations(layer["id"], details=True):
            k = mark["id"]
            if mark["kind"] == "stroke" and doc.inspect(k)["brush"].shape == "bristle":
                strokes.append(k)
            if mark["kind"] == "shade" and mark["radial"]:
                lights.append(k)
    before = doc.read()
    with trial.edit("Filter bristle sampling"):
        trial.update(strokes, shape="fiber")
    brushed = trial.read()
    for k in strokes:
        original = doc.inspect(k)
        new = trial.inspect(k)
        np.testing.assert_array_equal(original["points"], new["points"])
        assert new["seed"] == original["seed"] and new["color"] == original["color"]
        assert original["brush"].with_settings(shape="fiber") == new["brush"]
    sheet = Image.new("RGB", (1004, 342), "#eae7e0")
    for i, box in enumerate([(300, 155, 800, 277), (300, 300, 800, 516)]):
        pair = trial.review_versions([doc.version, None], box=box, max_side=500)
        sheet.paste(pair, (0, 126 * i))
    sheet.save(out / "brushes.png")
    with trial.edit("Feather radial light"):
        trial.recolor(lights, smooth=True)
    trial.export(out / "replay.png")
    report = {
        "fiber_count": len(strokes),
        "radial_count": len(lights),
        "stroke_delta": impact(before, brushed),
        "light_delta": impact(brushed, trial.read()),
    }
    trial.save(path)
    d = Canvas.open(path)
    np.testing.assert_array_equal(trial.read(), d.read())
    d.undo()
    np.testing.assert_array_equal(brushed, d.read())
    d.undo()
    np.testing.assert_array_equal(before, d.read())
    print(report)
    (out / "replay.json").write_text(json.dumps(report, indent=2) + "\n", "utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    replay(args.source, args.out)
