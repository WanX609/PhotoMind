"""Measure shade adoption, visible effect and an independent soft-falloff trial."""

import argparse
import ast
import json
from collections import Counter
from pathlib import Path

import numpy as np
from atelier import impact
from impasto import Canvas
from PIL import Image

TOOLS = {
    "shade",
    "recolor",
    "broken_stroke",
    "review_versions",
    "review_changes",
    "review_layer",
    "restore_layer_content",
    "constrain",
    "silhouette",
    "layer_id",
    "activate",
    "blend_edge",
    "flow_fill",
}


def calls(path):
    tree = ast.parse(path.read_text("utf-8-sig"))
    return sorted(
        {
            n.func.attr
            for n in ast.walk(tree)
            if isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute)
            and n.func.attr in TOOLS
        }
    )


def marks(doc):
    return {
        op["id"]: op
        for layer in doc.layers()
        if not layer["group"] and not layer.get("adjustment")
        for op in doc.operations(layer["id"], details=True)
        if op["kind"] == "shade"
    }


def analyze(folder, out, scripts):
    out.mkdir(parents=True, exist_ok=True)
    result = []
    previous = {}
    for i in range(1, 7):
        native = folder / f"{i:02}.impasto"
        if not native.exists():
            break
        doc = Canvas.open(native)
        shades = marks(doc)
        counts = Counter("radial" if o["radial"] else "linear" for o in shades.values())
        frame = doc.read()
        np.testing.assert_array_equal(
            frame, np.asarray(Image.open(native.with_suffix(".png")).convert("RGBA"))
        )
        info = dict(
            round=i,
            shades=len(shades),
            **counts,
            selected=sum(o["has_selection"] for o in shades.values()),
            grain=sum(o["grain"] > 0 for o in shades.values()),
            added=len(shades.keys() - previous.keys()),
            removed=len(previous.keys() - shades.keys()),
            changed_palette=sum(
                shades[k]["stops"] != previous[k]["stops"] for k in shades.keys() & previous.keys()
            ),
            without_shading=impact(frame, doc.snapshot(without=list(shades)).read()),
        )
        if scripts:
            info["script_methods"] = calls(scripts / f"r{i}.py")
        if i == 4:
            trial = doc.draft()
            radial = [k for k, o in shades.items() if o["radial"]]
            trial.recolor(radial, smooth=True)
            info["softened"] = len(radial)
            info["smooth_delta"] = impact(frame, trial.read())
            trial.review_versions([doc.version, None], box=(0, 0, 800, 245), max_side=560).save(
                out / "soft.png"
            )
            trial.undo()
            np.testing.assert_array_equal(frame, trial.read())
        if i == 6:
            doc.image(without=list(shades)).save(out / "without.png")
        result.append(info)
        print(i, len(shades), info["without_shading"]["percent_16"], info.get("script_methods"))
        previous = shades
    (out / "adoption.json").write_text(json.dumps(result, indent=2) + "\n", "utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--scripts", type=Path)
    args = parser.parse_args()
    analyze(args.folder, args.out, args.scripts)
