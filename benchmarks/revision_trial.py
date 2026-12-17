"""Verify the two local retouching briefs on native project copies, without running agent code."""

import argparse
import json
import shutil
import tempfile
from pathlib import Path

import numpy as np
from impasto import Canvas
from PIL import Image
from sail_compare import read, run_cli


def difference(a, b):
    return int(np.any(a != b, axis=2).sum())


def impasto(base, folder):
    pears = folder.name.endswith("1")
    name, delta = ("黄梨", (0, 14)) if pears else ("风铃", (-30, 0))
    old = Canvas.open(base / "art.impasto")
    new = Canvas.open(folder / "art.impasto")
    layer = next(l for l in old.layers() if l["name"] == name)["id"]
    ids = [m["id"] for m in old.operations(layer)]
    all_ids = [m["id"] for l in old.layers() if not l["group"] for m in old.operations(l["id"])]
    edited = [m["id"] for l in new.layers() if not l["group"] for m in new.operations(l["id"])]
    ref = old.draft()
    ref.transform(ids, translate=delta)
    after = new.read()
    np.testing.assert_array_equal(old.read(), read(base / "art.png"))
    np.testing.assert_array_equal(after, read(folder / "result.png"))
    data = {
        "marks": len(ids),
        "same_ids": edited == all_ids,
        "reference_diff": difference(ref.read(), after),
        "changed_pixels": difference(old.read(), after),
        "moved_layer_diff": difference(ref.read(layer=layer), new.read(layer=layer)),
        "other_layers_changed": difference(
            old.snapshot(without=ids).read(), new.snapshot(without=ids).read()
        ),
        "label": new.history(limit=1)[0]["label"],
    }
    if pears:
        # One small glint on the left pear was painted on a separate lighting layer.
        light = next(l for l in old.layers() if l["name"] == "光与提亮")
        glint = next(
            m["id"]
            for m in old.operations(light["id"])
            if tuple(m["bounds"]) == (381, 295, 425, 363)
        )
        ref.transform(glint, translate=delta)
        data["with_glint_diff"] = difference(ref.read(), after)
    new.undo()
    data["undo_diff"] = difference(old.read(), new.read())
    return data


def klad(base, folder, exe):
    docs = [
        json.loads((d / "art.klad/doc.json").read_text("utf8"))["layers"] for d in (base, folder)
    ]
    before, after = docs
    target = next(l for l in before if l["name"] == "chime")
    nodes = target["cels"][0]["nodes"]
    for n in nodes:
        transform = n.setdefault("transform", {})
        transform["x"] = transform.get("x", 0) - 30
    with tempfile.TemporaryDirectory() as td:
        project = Path(td) / "art.klad"
        shutil.copytree(folder / "art.klad", project)
        png = Path(td) / "check.png"
        run_cli(exe, "export", project, "-o", png)
        np.testing.assert_array_equal(read(png), read(folder / "result.png"))
        changed = difference(read(base / "art.png"), read(png))
        run_cli(exe, "undo", project)
        run_cli(exe, "export", project, "-o", png)
        return {
            "nodes": len(nodes),
            "exact_layers": before == after,
            "changed_pixels": changed,
            "undo_diff": difference(read(base / "art.png"), read(png)),
        }


def run(root, original, out, exe):
    out.mkdir(exist_ok=True, parents=True)
    report = {}
    for n in (
        "guided1",
        "plain1",
        "guided2",
        "plain2",
        "klad2",
        "repeatguided1",
        "repeatplain1",
        "short1",
        "lastplain1",
    ):
        folder = root / n
        base = original / (n if n == "klad2" else "new" + n[-1])
        if not (folder / "result.png").exists():
            report[n] = None
            continue
        report[n] = klad(base, folder, exe) if n == "klad2" else impasto(base, folder)
        print(n, report[n])
        box = (
            (320, 245, 600, 525)
            if n.endswith("1")
            else ((75, 0, 325, 420) if n == "klad2" else (545, 0, 795, 420))
        )
        images = [
            Image.open(p).convert("RGBA").crop(box)
            for p in [base / "art.png", folder / "result.png"]
        ]
        w, h = images[0].size
        pair = Image.new("RGBA", (w * 2 + 6, h), "#222327")
        for i, im in enumerate(images):
            pair.paste(im, ((w + 6) * i, 0))
        pair.save(out / (n + ".png"))
    (out / "checks.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for param in ("root", "original", "out"):
        ap.add_argument(param, type=Path)
    ap.add_argument("--klad", default="klad")
    args = ap.parse_args()
    run(args.root, args.original, args.out, args.klad)
