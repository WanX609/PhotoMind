"""Try two optional brushes and rebrush just the folds in the corrected Moon Harbor project."""

import argparse
from pathlib import Path

import numpy as np
from impasto import Canvas
from PIL import Image


def swatches(folder):
    b = Canvas(800, 312)
    b.gradient((0, 0), (780, 300), "#162744", "#293865")
    for j, name in enumerate(["filbert", "satin", "glaze"]):
        x = np.linspace(34, 366, 86)
        y = 55 + j * 101 + 20 * np.cos((x - 34) / 60)
        pressure = 0.52 + 0.46 * np.sin(np.linspace(0, np.pi, 86))
        path = np.stack([x, y, pressure], axis=1)
        b.stroke(path, "#ffd786", 62, brush=name, seed=9)
        path[:, 0] += 400
        b.stroke(path, "#ffc3ab", 62, brush=name, secondary="#de4236", seed=9)
    b.export(folder / "swatches.png")


def folds(project, folder):
    c = Canvas.open(project).draft()
    boat = next(l["id"] for l in c.layers() if l["name"] == "帆船")
    marks = [
        m
        for m in c.operations(boat, box=(390, 95, 590, 280), details=True)
        if m["has_selection"] and m["kind"] == "stroke"
    ]
    if len(marks) != 23:
        raise ValueError("expected 23 masked sail strokes in the corrected Moon Harbor project")
    before = c.snapshot()
    with c.edit("帆面折光"):
        for m in marks:
            c.update(m["id"], brush="satin", size=m["size"] * 2.35)
    after = c.snapshot()
    impact = before.changes(after, within=(400, 105, 585, 292))
    assert impact["outside"] == 0 and impact["count"] > 0
    c.save(folder / "folds.impasto")
    c.export(folder / "folds.png")
    pair = Image.new("RGB", (984, 440), "#f4edde")
    for i, s in enumerate((before, after)):
        pair.paste(s.image((365, 88, 610, 308)).resize((490, 440)), (i * 494, 0))
    pair.save(folder / "folds-pair.png")
    return impact


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--project", type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    swatches(args.out)
    if args.project:
        print(folds(args.project, args.out))
