"""Compare the same recorded marks under current and previous brush presets."""

import argparse
import json
from collections import Counter, defaultdict
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

from atelier import impact
from impasto import Brush, Canvas
from impasto.drawing import _rail
from impasto.model import color
from impasto.relief import render_relief
from PIL import Image
from quarry import audit

LEGACY = {"palette_knife": "flat", "fan": "scumble", "wet_push": "smudge"}


def flatten_lighting(source, recipes, out):
    """Match artist deposits by exact RGBA and origin, replacing only their local lighting."""
    doc = Canvas.open(source)
    before = doc.read()
    flat = {}
    for path, base, size, opts in json.loads(recipes.read_text("utf8")):
        spine, _ = _rail(path)
        colors = color(base), color(opts["secondary"])
        args = opts["light"], 7, opts["opacity"], opts["seed"]
        data, xy = render_relief(spine, float(size), colors, opts["height"], *args)
        pixels, _ = render_relief(spine, float(size), colors, 0, *args)
        flat[tuple(xy), sha256(data.tobytes()).digest()] = pixels.tobytes()
    ids = [
        m["id"]
        for layer in doc.layers()
        if not layer["group"] and not layer.get("adjustment")
        for m in doc.operations(layer["id"])
        if m["kind"] == "raster"
    ]

    def change(mark):
        return replace(mark, data=flat[tuple(mark.args[0]), sha256(mark.data).digest()])

    doc._modify(ids, change, "Zero local height")
    after = doc.read()
    Image.fromarray(after).save(out / "flat.png")
    pair = Image.new("RGB", (964, 360), "#dedbd9")
    for i, img in enumerate((after, before)):
        pair.paste(Image.fromarray(img).convert("RGB").crop((120, 60, 600, 420)), (484 * i, 0))
    pair.save(out / "height.png")
    stats = {"matched": len(ids), "change": impact(before, after)}
    (out / "height.json").write_text(json.dumps(stats, indent=2) + "\n", "utf8")
    print(stats, flush=True)


def compare(root, experiments):
    out = experiments / "evidence/breakers"
    if (root / "recipes.json").exists():
        flatten_lighting(root / "impasto/06.impasto", root / "recipes.json", out)
    c = Canvas.open(root / "impasto/06.impasto")
    before = c.read()
    groups = defaultdict(list)
    counts = Counter()
    for layer in c.layers():
        if layer["group"] or layer.get("adjustment"):
            continue
        for m in c.operations(layer["id"]):
            if m["kind"] != "stroke":
                continue
            tip = c.inspect(m["id"])["brush"]
            for new, old in LEGACY.items():
                if Brush.preset(new, opacity=tip.opacity, secondary=tip.secondary) == tip:
                    groups[(old, tip.opacity, tip.secondary)].append(m["id"])
                    counts[new] += 1
                    break
    with c.edit("Old brush presets"):
        for (name, opacity, secondary), ids in groups.items():
            c.update(ids, brush=name, opacity=opacity, secondary=secondary)
    after = c.read()
    Image.fromarray(after).save(out / "legacy.png")
    sheet = Image.new("RGB", (964, 624), "#dedbd9")
    for i, array in enumerate((after, before)):
        frame = Image.fromarray(array).convert("RGB")
        for j, box in enumerate([(100, 75, 580, 385), (420, 310, 900, 620)]):
            sheet.paste(frame.crop(box), (i * 484, j * 314))
    sheet.save(out / "matched.png")
    result = {"presets": LEGACY, "counts": dict(counts), "change": impact(before, after)}
    print(result, flush=True)
    (out / "swap.json").write_text(json.dumps(result, indent=2) + "\n", "utf8")
    test = Canvas(288, 128)
    test.gradient((0, 0), (240, 70), "#173247", "#188f91")
    test.try_brushes(
        "M24 91 Q98 2 173 56 L252 74",
        "#fff3c5",
        36,
        [
            "impasto",
            {"brush": "relief_stroke", "height": 0},
            {"brush": "relief_stroke", "height": 4, "light": [0, -1, 1]},
            {"brush": "relief_stroke", "height": 4, "light": [0, 1, 1]},
            "palette_knife",
        ],
        max_side=288,
    ).save(out / "light.png")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--experiments", type=Path, default=Path("experiments"))
    parser.add_argument("--klad", default="klad")
    args = parser.parse_args()
    audit(args.root, args.experiments, args.klad, study="breakers")
    compare(args.root, args.experiments)
