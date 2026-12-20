"""Reopen four independent Windward runs. Never execute participant scripts."""

import argparse
import ast
import hashlib
import json
import shutil
from collections import Counter
from pathlib import Path

import numpy as np
from atelier import impact
from impasto import Canvas
from long_study import validate
from PIL import Image
from portrait_seed import SIZE
from sail_compare import read

REGIONS = {
    "face": (166, 260, 378, 453),
    "eyes": (169, 273, 367, 347),
    "hair": (178, 69, 457, 218),
    "clothing": (120, 518, 499, 722),
}
STYLES = ("paint", "anime")
TOOLS = ("impasto", "klad")
ACTIONS = {
    "ribbon",
    "shade",
    "broken_stroke",
    "blend_edge",
    "flow_fill",
    "brush_fill",
    "recolor",
    "silhouette",
    "review_changes",
    "review_versions",
    "review_layer",
    "restore_layer_content",
    "probe",
    "view",
    "draft",
    "constrain",
}


def methods(script, snapshot):
    data = script.read_bytes()
    tree = ast.parse(data.decode("utf-8-sig"))
    names = sorted(
        {
            n.func.attr
            for n in ast.walk(tree)
            if isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute)
            and n.func.attr in ACTIONS
        }
    )
    presets = sorted(
        {
            n.value
            for n in ast.walk(tree)
            if isinstance(n, ast.Constant)
            and isinstance(n.value, str)
            and n.value in ("silk", "gouache")
        }
    )
    return {
        "methods": names,
        "brush_names": presets,
        "sha256": hashlib.sha256(data).hexdigest(),
        "modified_after_snapshot": script.stat().st_mtime_ns > snapshot.stat().st_mtime_ns,
    }


def inspect_project(file, compare=None):
    doc = Canvas.open(file)
    brushes = Counter()
    kind = Counter()
    wet = []
    silk = []
    for layer in doc.layers():
        if layer["group"] or layer.get("adjustment"):
            continue
        for m in doc.operations(layer["id"]):
            kind[m["kind"]] += 1
            if m["kind"] != "stroke":
                continue
            brush = doc.inspect(m["id"])["brush"]
            if brush.pigment and 0 < brush.wet < 1:
                brushes["pigment"] += 1
                wet.append(m["id"])
            # Ribbon expands to ordinary strokes. Cross-check script calls separately.
            if brush.shape == "fiber":
                brushes["fiber"] += 1
                if brush.bristles == 21:
                    brushes["fiber_21"] += 1
                    silk.append(m["id"])
    result = {"marks_by_kind": dict(kind), "brush_properties": dict(brushes)}
    if compare and silk:
        frame = doc.read()
        omitted = doc.snapshot(without=silk).read()
        result["without_fiber_21"] = impact(frame, omitted)
        sheet = Image.new("RGB", (804, 360), "#e8e4db")
        for i, im in enumerate([omitted, frame]):
            sheet.paste(Image.fromarray(im).crop((112, 40, 512, 400)), (404 * i, 0))
        sheet.save(compare.with_name(compare.name.replace("-mix", "-fiber")))
        trial = doc.draft()
        trial.update(silk, shape="round")
        for key in silk:
            old, new = doc.inspect(key), trial.inspect(key)
            np.testing.assert_array_equal(old["points"], new["points"])
            assert all(old[k] == new[k] for k in ("seed", "color", "size"))
            assert old["brush"].with_settings(shape="round") == new["brush"]
        rounded = trial.read()
        result["round_instead_of_fiber_21"] = impact(frame, rounded)
        sheet.paste(Image.fromarray(rounded).crop((112, 40, 512, 400)), (0, 0))
        sheet.save(compare.with_name(compare.name.replace("-mix", "-round")))
    if compare and wet:
        other = doc.draft()
        other.update(wet, pigment=0)
        reference = doc.read()
        alternate = other.read()
        delta = np.abs(alternate.astype("i2") - reference).max(axis=2)
        result["pigment_effect"] = {
            **impact(reference, alternate),
            "count": int((delta > 0).sum()),
            "peak": int(delta.max()),
        }
        other.review_versions([None, doc.version], box=(140, 200, 420, 480)).save(compare)
        other.undo()
        np.testing.assert_array_equal(other.read(), reference)
    return result


def audit(root, out, exe, scripts):
    out.mkdir(exist_ok=True, parents=True)
    report = {}
    finals = Image.new("RGB", (968, 1208), "#e8e4db")
    faces = Image.new("RGB", (820, 3 * 264 - 4), "#e8e4db")
    for i, style in enumerate(STYLES):
        strip = Image.new("RGB", (972, 804), "#e8e4db")
        for j, tool in enumerate(TOOLS):
            tag = style + "-" + tool
            folder = root / tag
            rows = []
            previous = None
            for k in range(7):
                stem = f"{k:02}"
                source = folder / f"{stem}.{tool}"
                info, previous = validate(tool, source, exe, previous, size=SIZE, regions=REGIONS)
                if tool == "impasto":
                    info.update(
                        inspect_project(source, out / (tag + "-mix.png") if k == 6 else None)
                    )
                    if scripts and k:
                        info["script"] = methods(
                            scripts / tag / f"r{k}.py", scripts / tag / f"{stem}.png"
                        )
                if k:
                    thumb = Image.fromarray(previous["image"]).convert("RGB")
                    strip.paste(
                        thumb.resize((320, 400), Image.Resampling.LANCZOS),
                        ((k - 1) % 3 * 326, (k - 1) // 3 * 404),
                    )
                    if k in (2, 5, 6):
                        faces.paste(
                            thumb.crop((154, 238, 356, 498)),
                            ((2 * i + j) * 206, {2: 0, 5: 264, 6: 528}[k]),
                        )
                    if k == 6:
                        finals.paste(
                            thumb.resize((480, 600), Image.Resampling.LANCZOS), (488 * j, 608 * i)
                        )
                        shutil.copyfile(folder / "06.png", out / (tag + ".png"))
                rows.append(info)
                print(tag, k, info["marks"], info.get("change", {}).get("percent_16"), flush=True)
            strip.save(out / (tag + "-rounds.png"))
            report[tag] = rows
    report["baseline"] = impact(
        read(root / "paint-impasto/00.png"), read(root / "paint-klad/00.png")
    )
    for e in TOOLS:
        assert (root / f"paint-{e}/00.png").read_bytes() == (
            root / f"anime-{e}/00.png"
        ).read_bytes()
    shutil.copyfile(root / "paint-impasto/00.png", out / "base.png")
    finals.save(out / "finals.png")
    faces.save(out / "faces.png")
    (out / "audit.json").write_text(json.dumps(report, indent=2) + "\n", "utf8")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--klad", default="klad")
    p.add_argument("--scripts", type=Path)
    a = p.parse_args()
    audit(a.root, a.out, a.klad, a.scripts)
