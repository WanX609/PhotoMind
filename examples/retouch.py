"""Reopen three paintings. Change the lamp, glaze mask and catchlight without generators."""

import argparse
import json
from pathlib import Path

import numpy as np
from impasto import Canvas
from PIL import Image


def check(projects, name, box, change):
    source = projects / (name + ".impasto")
    c = Canvas.open(source)
    before = c.snapshot()
    version = c.version
    with Image.open(Path("gallery") / (name + ".png")) as png:
        assert np.array_equal(before.read(), np.asarray(png))
    change(c, before)
    after = c.snapshot()
    report = before.changes(after)
    assert report["count"] > 0
    xa, ya, xb, yb = report["bounds"]
    assert box[0] <= xa < xb <= box[2] and box[1] <= ya < yb <= box[3], report
    assert c.undo() == version and c.snapshot().changes(before)["count"] == 0
    assert c.redo() == after.version and c.snapshot().changes(after)["count"] == 0
    c.clear_cache()
    assert c.snapshot().changes(after)["count"] == 0
    return report, before.image(box), after.image(box)


def catchlight(c, before):
    dot, flare = c.tags()["高光·近眼"]
    omitted = c.snapshot(without=[dot, flare])
    lost = before.changes(omitted)
    assert 100 < lost["count"] < 1400 and before.version == c.version
    with c.edit("Smaller, warmer light from the pier"):
        c.update(dot, size=18, color="#fff0ad")
        c.transform([dot, flare], translate=(-21, 9))


def glaze(c, before):
    pot = next(n["id"] for n in c.layers() if n["name"].endswith("ultramarine"))
    c.configure(pot, mask=None)


def beacon(c, before):
    tower = next(n["id"] for n in c.layers() if n["name"] == "Beacon")
    candidates = c.operations(tower, box=(502, 170, 503, 171))
    lit = [
        op["id"]
        for op in candidates
        if op["kind"] == "polygon"
        and c.inspect(op["id"])["args"][1][:3] in [(253, 175, 79), (255, 246, 174)]
    ]
    assert len(lit) == 2
    c.update(lit, color="#3e5568")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--projects", type=Path, default=Path("gallery"))
    args = parser.parse_args()
    out = Path(".artifacts/retouch")
    out.mkdir(parents=True, exist_ok=True)
    results = {}
    for name, box, edit in [
        ("summer", (610, 600, 905, 829), catchlight),
        ("headland", (375, 52, 601, 290), beacon),
        ("citrus", (200, 180, 934, 1080), glaze),
    ]:
        results[name], before, after = check(args.projects, name, box, edit)
        # A side-by-side observation assembled with the same SDK.
        sheet = Canvas(2 * before.width + 6, before.height)
        sheet.fill("#10182c")
        sheet.paste(before)
        sheet.paste(after, (before.width + 6, 0))
        sheet.export(out / (name + ".png"))
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
