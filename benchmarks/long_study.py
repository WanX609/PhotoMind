"""Verify native checkpoints and compare successive renders. Never run participant code."""

import argparse
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from atelier import impact
from impasto import Canvas
from PIL import Image
from sail_compare import read, run_cli

REGIONS = {
    "sky": (240, 0, 800, 155),
    "sun": (510, 136, 605, 213),
    "lantern": (138, 60, 194, 119),
    "boat": (540, 286, 670, 405),
    "water": (449, 414, 795, 520),
}


def validate(name, source, exe, previous, *, size=(800, 520), regions=REGIONS, geometry=None):
    if name == "impasto":
        doc = Canvas.open(source)
        image = doc.read()
        layers = doc.layers()
        ids = {
            m["id"]
            for l in layers
            if not l["group"] and not l.get("adjustment")
            for m in doc.operations(l["id"])
        }
        if geometry is not None:
            for key in ids:
                mark = doc.inspect(key)
                if mark["kind"] in ("stroke", "polygon"):
                    geometry[key] = mark["points"][:, :2].tolist()
        if previous:
            np.testing.assert_array_equal(
                doc.read(revision=previous["revision"]), previous["image"]
            )
        info = {"revision": doc.version, "revisions": len(doc.history()), "layers": len(layers)}
    else:
        with TemporaryDirectory() as d:
            project = Path(d) / "src.klad"
            shutil.copytree(source, project)
            render = Path(d) / "fresh.png"
            run_cli(exe, "export", project, "-o", render)
            image = read(render)
            layers = json.loads((project / "doc.json").read_text("utf8"))["layers"]
            ids = set()
            counts = {"vector_nodes": 0, "strokes": 0, "fills": 0}
            for layer in layers:
                if layer["kind"] == "vector":
                    for cel in layer["cels"]:
                        if "nodes" not in cel and set(cel) == {"id", "frame"}:
                            continue  # Klad 1.0.4 omits nodes on an empty sketch cel.
                        counts["vector_nodes"] += len(cel["nodes"])
                        ids.update(n["id"] for n in cel["nodes"])
                        if geometry is not None:
                            for n in cel["nodes"]:
                                geometry[n["id"]] = {
                                    k: n[k]
                                    for k in (
                                        "d",
                                        "transform",
                                        "cx",
                                        "cy",
                                        "rx",
                                        "ry",
                                        "x",
                                        "y",
                                        "width",
                                        "height",
                                    )
                                    if k in n
                                }
                elif layer["kind"] == "paint" and layer["cels"]:
                    data = json.loads(run_cli(exe, "strokes", project, layer["id"], "--json"))
                    for k in ("strokes", "fills"):
                        counts[k] += len(data[k])
                        ids.update(m["address"] for m in data[k])
                        if geometry is not None and k == "strokes":
                            for m in data[k]:
                                geometry[m["address"]] = [p[:2] for p in m["points"]]
                elif layer["kind"] == "adjust":
                    assert layer["adjust"] and not layer.get("cels")
                else:
                    assert layer["kind"] == "paint" and not layer["cels"], layer["kind"]
        info = {"layers": len(layers), "marks_by_kind": counts}
    info["adjustment_layers"] = sum(
        bool(layer.get("adjustment")) if name == "impasto" else layer["kind"] == "adjust"
        for layer in layers
    )
    assert image.shape == (size[1], size[0], 4)
    np.testing.assert_array_equal(image, read(source.with_suffix(".png")))
    if previous:
        info["change"] = impact(previous["image"], image)
        info["regions_percent"] = {
            k: impact(previous["image"][y:b, x:r], image[y:b, x:r])["percent_16"]
            for k, (x, y, r, b) in regions.items()
        }
        info["previous_missing"] = len(previous["ids"] - ids)
        info["added"] = len(ids - previous["ids"])
    info["marks"] = len(ids)
    info["bytes"] = (
        source.stat().st_size
        if source.is_file()
        else sum(f.stat().st_size for f in source.rglob("*") if f.is_file())
    )
    return info, {"image": image, "ids": ids, "revision": info.get("revision")}


def run(root, out, exe):
    out.mkdir(exist_ok=True, parents=True)
    sheet = Image.new("RGB", (1008, 7 * 333 - 8), "#eae7e0")
    result = {}
    for j, name in enumerate(("impasto", "klad")):
        folder = root / name
        previous = None
        frames = []
        for i in range(7):
            stem = f"{i:02}"
            f = folder / (stem + "." + name)
            info, previous = validate(name, f, exe, previous)
            im = Image.fromarray(previous["image"])
            if i == 0:
                base = previous["image"]
            if i:
                info["from_base"] = impact(base, previous["image"])
            thumb = im.convert("RGB").resize((500, 325), Image.Resampling.LANCZOS)
            sheet.paste(thumb, (j * 508, i * 333))
            frames.append(info)
            print(name, i, info["marks"], info.get("change", {}).get("percent_16"), flush=True)
        result[name] = frames
    result["baseline"] = impact(read(root / "impasto/00.png"), read(root / "klad/00.png"))
    sheet.save(out / "rounds.png")
    sheet.crop((0, 333 * 6, sheet.width, sheet.height)).save(out / "last.png")
    (out / "audit.json").write_text(json.dumps(result, indent=2) + "\n", "utf8")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--klad", default="klad")
    a = p.parse_args()
    run(a.root, a.out, a.klad)
