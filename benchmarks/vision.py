"""Verify six native portrait runs against Windward; compare with the Flash follow-up."""

import argparse
import json
import shutil
from pathlib import Path

import numpy as np
from atelier import impact
from impasto import Canvas
from long_study import validate
from PIL import Image
from portrait_study import REGIONS, SIZE, STYLES
from second_look import calls


def replay_push(folder):
    """Restore just the geometry and selection changes of push on a disposable draft."""
    base = Canvas.open(folder / "00.impasto").version
    doc = Canvas.open(folder / "05.impasto")

    def ops(revision):
        nodes = doc._history[revision].state.nodes.values()
        return {m.id: m for n in nodes for block in n.blocks for m in block}

    trial = doc.draft()
    rev = doc.version
    count = 0
    affected = set()
    while rev != base:
        entry = doc._history[rev]
        if entry.label == "Push paths":
            old, new = ops(entry.parent), ops(rev)
            assert old.keys() == new.keys()
            keys = [k for k in new if new[k] != old[k]]

            def restore(mark, expected=new, original=old):
                # Refuse to silently discard a later independent edit.
                assert mark == expected[mark.id]
                return original[mark.id]

            trial._modify(keys, restore, "Control without push")
            count += 1
            affected.update(keys)
        rev = entry.parent
    assert count and affected
    actual, control = doc.read(), trial.read()
    return control, actual, {"pushes": count, "marks": len(affected), **impact(actual, control)}


def push_sheet(root, out):
    sheet = Image.new("RGB", (3 * 274 + 8, 236), "#ddd8d0")
    results = {}
    for name in ("paint", "anime"):
        control, actual, info = replay_push(root / (name + "-impasto"))
        results[name] = info
        for index, variant in enumerate([control, actual]):
            frame = Image.fromarray(variant).convert("RGB")
            if name == "paint":
                sheet.paste(frame.crop((136, 253, 410, 489)), (index * 278, 0))
            else:
                sheet.paste(
                    frame.crop((173, 384, 310, 442)).resize((274, 116), Image.Resampling.NEAREST),
                    (556, index * 120),
                )
    sheet.save(out / "push.png")
    (out / "push.json").write_text(json.dumps(results, indent=2) + "\n", "utf8")


def audit(root, experiments, exe, scripts=None):
    out = experiments / "evidence/vision"
    finals = experiments / "finals/vision"
    for p in (out, finals):
        p.mkdir(exist_ok=True, parents=True)
    report = {}
    faces = Image.new("RGB", (4 * 264 + 3 * 4, 3 * 246 + 2 * 4), "#ddd8d0")
    sheet = Image.new("RGB", (3 * 336 + 2 * 6, 2 * 420 + 6), "#ddd8d0")
    for i, style in enumerate(STYLES):
        for j, variant in enumerate(("basic", "impasto", "klad")):
            tool = "klad" if variant == "klad" else "impasto"
            tag = style + "-" + variant
            original = style + "-" + tool + ".png"
            folder = root / tag
            rows = report[tag] = []
            prev = None
            old = {}
            steps = Image.new("RGB", (3 * 288 + 8, 2 * 360 + 4), "#d7d4cd")
            for k in range(6):
                source = folder / f"{k:02}.{tool}"
                geo = {}
                info, prev = validate(
                    tool, source, exe, prev, size=SIZE, regions=REGIONS, geometry=geo
                )
                img = prev["image"]
                frame = Image.fromarray(img).convert("RGB")
                steps.paste(
                    frame.resize((288, 360), Image.Resampling.LANCZOS),
                    ((k % 3) * 292, (k // 3) * 364),
                )
                if not k:
                    start = img
                    np.testing.assert_array_equal(
                        start,
                        np.asarray(
                            Image.open(experiments / "finals/windward" / original).convert("RGBA")
                        ),
                    )
                else:
                    info["geometry_changed"] = sorted(
                        key for key in old.keys() & geo.keys() if old[key] != geo[key]
                    )
                    if scripts and tool == "impasto":
                        info["script_methods"] = calls(scripts / tag / f"r{k}.py")
                if k == 5:
                    info["from_start"] = impact(start, img)
                    shutil.copyfile(folder / "05.png", finals / (tag + ".png"))
                    sheet.paste(
                        frame.resize((336, 420), Image.Resampling.LANCZOS), (342 * j, 426 * i)
                    )
                    if variant != "basic":
                        flash = Image.open(experiments / "finals/secondlook" / original).convert(
                            "RGB"
                        )
                        for index, version in enumerate(
                            [Image.fromarray(start).convert("RGB"), flash, frame]
                        ):
                            faces.paste(
                                version.crop((141, 235, 405, 481)),
                                ((i * 2 + j - 1) * 268, index * 250),
                            )
                old = geo
                rows.append(info)
            steps.save(out / (tag + "-rounds.png"))
            print(
                tag,
                [(len(r["geometry_changed"]), r["added"], r["previous_missing"]) for r in rows[1:]],
                rows[-1]["from_start"],
                flush=True,
            )
    sheet.save(out / "comparison.png")
    faces.save(out / "faces.png")
    push_sheet(root, out)
    (out / "audit.json").write_text(json.dumps(report, indent=2) + "\n", "utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--experiments", type=Path, default=Path("experiments"))
    parser.add_argument("--klad", default="klad")
    parser.add_argument("--scripts", type=Path)
    args = parser.parse_args()
    audit(args.root, args.experiments, args.klad, args.scripts)
