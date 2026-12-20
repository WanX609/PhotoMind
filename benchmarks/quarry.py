"""Audit native quarry checkpoints without running the artists' scripts."""

import argparse
import json
import shutil
from collections import Counter
from pathlib import Path

from atelier import impact
from impasto import Brush, Canvas, geometry
from long_study import validate
from PIL import Image


def swatches(evidence):
    c = Canvas(720, 648)
    c.fill("#e4d4bf")
    c.polygon([(250, 0), (455, 0), (455, 648), (250, 648)], "#243750")
    for i, name in enumerate(["oil", "loaded_oil", "wet_oil", "dry_knife", None, None]):
        y = 70 + i * 106
        path = geometry.path(f"M60 {y} C200 {y - 92} 480 {y + 80} 645 {y - 12}")
        if name:
            c.stroke(path, "#ce5426", 70, brush=name, seed=4)
        else:
            c.impasto(path, "#ce5426", 70, secondary="#ffd353" if i == 5 else None, seed=4)
    c.image().save(evidence / "swatches.png")


def inspect_marks(path, ids):
    doc = Canvas.open(path)
    kinds = Counter()
    shapes = Counter()
    wet = 0
    for key in ids:
        mark = doc.inspect(key)
        kinds[mark["kind"]] += 1
        if mark["kind"] == "stroke":
            tip = mark["brush"]
            shapes[tip.shape] += 1
            wet += int(tip.wet > 0)
    return {"marks_by_kind": dict(kinds), "tips": dict(shapes), "wet_strokes": wet}


def swap_oils(source, evidence):
    """Swap preset bodies only. Keep the separate highlight and shadow strokes."""
    doc = Canvas.open(source)
    original = doc.read()
    groups = {}
    counts = Counter()
    names = ("loaded_oil", "wet_oil", "dry_knife")
    for layer in doc.layers():
        if layer["group"] or layer.get("adjustment"):
            continue
        for mark in doc.operations(layer["id"]):
            if mark["kind"] != "stroke":
                continue
            tip = doc.inspect(mark["id"])["brush"]
            for name in names:
                if tip == Brush.preset(name, opacity=tip.opacity, secondary=tip.secondary):
                    counts[name] += 1
                    groups.setdefault((tip.opacity, tip.secondary), []).append(mark["id"])
                    break
    with doc.edit("Compare legacy oil"):
        for (opacity, secondary), ids in groups.items():
            doc.update(ids, brush="oil", opacity=opacity, secondary=secondary)
    after = doc.read()
    Image.fromarray(after).save(evidence / "legacy-oil.png")
    return {"swapped": dict(counts), "change": impact(original, after)}


def audit(root, experiments, exe, *, study="quarry"):
    evidence = experiments / "evidence" / study
    finals = experiments / "finals" / study
    for d in (evidence, finals):
        d.mkdir(parents=True, exist_ok=True)
    report = {}
    sheet = Image.new("RGB", (768, 1544), "#dedbd9")
    for row, tag in enumerate(("baseline", "impasto", "klad")):
        engine = "klad" if tag == "klad" else "impasto"
        previous = None
        old = {}
        results = report[tag] = []
        steps = Image.new("RGB", (1088, 484), "#dedbd9")
        for i in range(7):
            source = root / tag / f"{i:02}.{engine}"
            geo = {}
            info, previous = validate(
                engine, source, exe, previous, size=(960, 640), regions={}, geometry=geo
            )
            if engine == "impasto":
                info.update(inspect_marks(source, previous["ids"]))
            results.append(info)
            if i == 0:
                assert not previous["image"].any() and not info["marks"]
            else:
                info["geometry_changed"] = sum(old[k] != geo[k] for k in old.keys() & geo.keys())
                frame = Image.fromarray(previous["image"]).convert("RGB")
                steps.paste(
                    frame.resize((360, 240), Image.Resampling.LANCZOS),
                    ((i - 1) % 3 * 364, (i - 1) // 3 * 244),
                )
            old = geo
        sheet.paste(frame.resize((768, 512), Image.Resampling.LANCZOS), (0, row * 516))
        steps.save(evidence / (tag + "-rounds.png"))
        shutil.copyfile(source.with_suffix(".png"), finals / (tag + ".png"))
        print(tag, info["marks_by_kind"], info.get("wet_strokes"), flush=True)
    sheet.save(evidence / "comparison.png")
    third = Image.new("RGB", (1088, 240), "#dedbd9")
    for i, name in enumerate(report):
        with Image.open(root / name / "03.png") as img:
            third.paste(
                img.convert("RGB").resize((360, 240), Image.Resampling.LANCZOS), (364 * i, 0)
            )
    third.save(evidence / "landscape.png")
    (evidence / "audit.json").write_text(json.dumps(report, indent=2) + "\n", "utf8")
    if study != "quarry":
        return
    swatches(evidence)
    swap = swap_oils(root / "impasto/06.impasto", evidence)
    crops = Image.new("RGB", (964, 608), "#dedbd9")
    for col, source in enumerate([evidence / "legacy-oil.png", finals / "impasto.png"]):
        with Image.open(source) as frame:
            for row, box in enumerate([(480, 0, 960, 300), (140, 340, 620, 640)]):
                crops.paste(frame.convert("RGB").crop(box), (484 * col, 304 * row))
    crops.save(evidence / "oil-detail.png")
    (evidence / "swap.json").write_text(json.dumps(swap, indent=2) + "\n", "utf8")
    print(swap)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--experiments", type=Path, default=Path("experiments"))
    parser.add_argument("--klad", default="klad")
    args = parser.parse_args()
    audit(args.root, args.experiments, args.klad)
