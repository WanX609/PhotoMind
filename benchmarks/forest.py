"""Reopen six forest rounds and compare planned and constructed landmarks."""

import argparse
import json
import math
from pathlib import Path

import numpy as np
from impasto import Canvas
from PIL import Image, ImageDraw
from quarry import audit


def handoff(root, experiments):
    evidence = experiments / "evidence/forestpath"
    grid = Image.new("RGB", (724, 564), "#263744")
    edits = {}
    for i, tag in enumerate(("baseline", "impasto")):
        folder = root / (tag + "-edit")
        if not folder.exists():
            continue
        assert (folder / "00.impasto").read_bytes() == (root / tag / "06.impasto").read_bytes()
        before = Canvas.open(folder / "00.impasto")
        after = Canvas.open(folder / "01.impasto")
        np.testing.assert_array_equal(after.read(revision=before.version), before.read())
        for j, c in enumerate((before, after)):
            with Image.open(folder / f"0{j}.png") as png:
                np.testing.assert_array_equal(c.read(), np.asarray(png.convert("RGBA")))
            grid.paste(
                c.image((505, 180, 685, 320))
                .convert("RGB")
                .resize((360, 280), Image.Resampling.LANCZOS),
                (364 * j, 284 * i),
            )
        delta = before.snapshot().changes(after.snapshot())
        edits[tag] = delta
        if not i:
            q = before.find((591, 258, 597, 262), kind="shade")
            assert len(q.ids) == 2
            before.look((520, 190, 670, 320), (520, 290, 665, 407), size=280, grid=25).save(
                evidence / "look.png"
            )
            before.try_edit(
                lambda d, ids=q.ids: d.transform(ids, translate=(0, -8)), box=(514, 190, 674, 320)
            ).save(evidence / "trial.png")
    if edits:
        grid.save(evidence / "handoff.png")
        (evidence / "edits.json").write_text(json.dumps(edits, indent=2) + "\n", "utf8")


def landmarks(root, experiments):
    # Manually traced from the artists' construction paths, not an image detector.
    points = {
        "baseline": [(594, 259), (587.5, 372), (362 + 95 * 9 / 68, 640), (191 - 0.08 * 5, 485)],
        "impasto": [
            (596, 263),
            (594, 399),
            (342 + 19 * 34 / 54, 640),
            (139 + 505 * 0.142 + math.sin(505 / 54) * 9 + (505 - 407) * 0.12, 505),
        ],
        "klad": [(629, 273), (611, 402), (383, 640), (183, 508)],
    }
    evidence = experiments / "evidence/forestpath"
    results = {}
    plans = Image.new("RGB", (652, 656), "#202832")
    for row, (name, actual) in enumerate(points.items()):
        plan = json.loads((root / name / "plan.json").read_text("utf-8-sig"))
        plan["trail"] = [plan["trail"], 640]
        results[name] = {"plan": plan, "marks": {}}
        with Image.open(root / name / "06.png") as im:
            second = im.convert("RGB")
        first = Image.new("RGB", second.size, "#263744")
        for j, (key, (x, y)) in enumerate(
            zip(("window", "door", "trail", "birch"), actual, strict=True)
        ):
            a, b = plan[key]
            results[name]["marks"][key] = {
                "actual": [round(x, 1), round(y, 1)],
                "distance": round(math.hypot(x - a, y - b), 1),
            }
            for frame, u, v in ((first, a, b), (second, x, y)):
                pen = ImageDraw.Draw(frame)
                v = min(v, 620)
                pen.ellipse(
                    (u - 14, v - 14, u + 14, v + 14), fill="#111e29", outline="white", width=2
                )
                pen.text((u, v), str(j + 1), anchor="mm", fill="#ffcf67", font_size=20)
        for col, frame in enumerate((first, second)):
            plans.paste(frame.resize((324, 216), Image.Resampling.LANCZOS), (col * 328, row * 220))
    plans.save(evidence / "layout.png")
    (evidence / "landmarks.json").write_text(
        json.dumps(results, indent=2, ensure_ascii=False) + "\n", "utf8"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--experiments", type=Path, default=Path("experiments"))
    parser.add_argument("--klad", default="klad")
    args = parser.parse_args()
    audit(args.root, args.experiments, args.klad, study="forestpath")
    landmarks(args.root, args.experiments)
    handoff(args.root, args.experiments)
