"""Audit five unscripted revisions of each Windward final, without running artist code."""

import argparse
import ast
import json
import shutil
from pathlib import Path

from atelier import impact
from impasto import Canvas
from long_study import validate
from PIL import Image
from portrait_study import REGIONS, SIZE, STYLES, TOOLS


def calls(source):
    tree = ast.parse(source.read_text("utf-8-sig"))
    actions = {
        "inside",
        "reference",
        "focus",
        "trial",
        "transform",
        "push",
        "mesh",
        "update",
        "draft",
        "delete",
        "recolor",
        "transform_layer",
        "review_changes",
        "review_versions",
        "inspect",
        "operations",
        "view",
    }
    return sorted(
        {
            n.func.attr
            for n in ast.walk(tree)
            if isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute)
            and n.func.attr in actions
        }
    )


def controlled_trial(source, output):
    """Manually chosen Windward correction. Excluded from the autonomous runs."""
    c = Canvas.open(source)
    tip = (145, 355, 191, 384)
    f = c.focus(tip, layers="r2_ink")
    shadow = c.focus((191, 360, 224, 385), layers="face", shading=True)
    light = c.focus(tip, layers="r2_tint", shading=True)
    bridge = c.focus((190, 332, 238, 361), layers="r2_ink")
    assert [len(a.ids) for a in (f, shadow, light, bridge)] == [3, 1, 1, 1]
    moved = f.trial((54, -3), scale=(0.76, 0.76))
    corrected = moved.draft()
    with corrected.edit("Align local shading and bridge"):
        corrected.transform(shadow.ids, translate=(31, 1))
        corrected.transform(light.ids, translate=(54, -3))
        corrected.update(
            bridge.ids, path=[(245, 337), (239, 342), (233, 350), (226, 355)], color="#ad716e50"
        )
    strip = Image.new("RGB", (900, 320))
    for i, d in enumerate((c, moved, corrected)):
        strip.paste(d.image((123, 180, 423, 500)), (300 * i, 0))
    strip.save(output)
    return corrected


def audit(root, out, exe, scripts=None):
    out.mkdir(exist_ok=True, parents=True)
    report = {}
    pairs = Image.new("RGB", (4 * 250 + 3 * 6, 2 * 310 + 6), "#d7d4cd")
    faces = Image.new("RGB", (4 * 242 + 3 * 6, 2 * 234 + 6), "#d7d4cd")
    for i, style in enumerate(STYLES):
        for j, tool in enumerate(TOOLS):
            tag = style + "-" + tool
            folder = root / tag
            rows = report[tag] = []
            previous = None
            old = {}
            steps = Image.new("RGB", (3 * 288 + 8, 2 * 360 + 4), "#d7d4cd")
            for k in range(6):
                stem = f"{k:02}"
                source = folder / f"{stem}.{tool}"
                geo = {}
                info, previous = validate(
                    tool, source, exe, previous, size=SIZE, regions=REGIONS, geometry=geo
                )
                img = previous["image"]
                frame = Image.fromarray(img).convert("RGB")
                steps.paste(
                    frame.resize((288, 360), Image.Resampling.LANCZOS),
                    ((k % 3) * 292, (k // 3) * 364),
                )
                if k == 0:
                    start = img
                else:
                    info["geometry_changed"] = sorted(
                        key for key in old.keys() & geo.keys() if old[key] != geo[key]
                    )
                    if scripts and tool == "impasto":
                        info["script_methods"] = calls(scripts / tag / f"r{k}.py")
                if k in (0, 5):
                    index = int(k == 5)
                    faces.paste(frame.crop((149, 243, 391, 477)), ((i * 2 + j) * 248, index * 240))
                    pairs.paste(
                        frame.resize((248, 310), Image.Resampling.LANCZOS),
                        ((2 * j + index) * 256, i * 316),
                    )
                if k == 5:
                    info["from_start"] = impact(start, img)
                    shutil.copyfile(folder / "05.png", out / (tag + ".png"))
                old = geo
                rows.append(info)
                print(
                    tag,
                    k,
                    len(info.get("geometry_changed", [])),
                    info.get("added"),
                    info.get("previous_missing"),
                    flush=True,
                )
            steps.save(out / (tag + "-rounds.png"))
    pairs.save(out / "pairs.png")
    faces.save(out / "faces.png")
    controlled_trial(root / "anime-impasto/00.impasto", out / "controlled.png")
    (out / "audit.json").write_text(json.dumps(report, indent=2) + "\n", "utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--klad", default="klad")
    parser.add_argument("--scripts", type=Path)
    args = parser.parse_args()
    audit(args.root, args.out, args.klad, args.scripts)
