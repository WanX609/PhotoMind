"""Check saved atelier paintings and measure displayed changes after removing paint or shapes."""

import argparse
import json
import shutil
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from impasto import Canvas
from PIL import Image
from sail_compare import read, run_cli


def premult(image):
    pixels = image.astype(np.int32)
    pixels[:, :, :3] = (pixels[:, :, :3] * pixels[:, :, 3:] + 127) // 255
    return pixels


def impact(original, variant):
    delta = np.abs(premult(original) - premult(variant)).max(axis=2)
    return {
        "pixels_16": int((delta >= 16).sum()),
        "percent_16": round(100 * float((delta >= 16).mean()), 2),
        "mean_peak": round(float(delta.mean()), 2),
    }


def impasto(project):
    c = Canvas.open(project)
    marks = [c.operations(l["id"]) for l in c.layers() if not l["group"]]
    groups = {"paint": [], "shape": []}
    counts = Counter()
    for layer in marks:
        for mark in layer:
            k = mark["kind"]
            counts[k] += 1
            if k == "stroke":
                groups["paint"].append(mark["id"])
            elif k in ("polygon", "gradient"):
                groups["shape"].append(mark["id"])
    return (
        {"layers": sum(bool(l) for l in marks), "counts": dict(counts), "output": "SDK"},
        c.read(),
        {k: c.snapshot(without=ids).read() for k, ids in groups.items()},
    )


def klad(project, exe, target):
    with TemporaryDirectory() as tmp:
        copy = Path(tmp) / "test.klad"
        shutil.copytree(project, copy)
        path = copy / "doc.json"
        doc = json.loads(path.read_text("utf8"))
        names = {"paint": [], "shape": []}
        addresses = {"paint": [], "shape": []}
        counts = Counter()
        for layer in doc["layers"]:
            k = layer["kind"]
            if k == "vector":
                nodes = sum(len(c.get("nodes", [])) for c in layer["cels"])
                counts["vector_nodes"] += nodes
                if nodes:
                    names["shape"].append(layer["id"])
            elif k == "paint" and layer["cels"]:
                data = json.loads(run_cli(exe, "strokes", copy, layer["id"], "--json"))
                counts["stroke"] += len(data["strokes"])
                counts["fills"] += len(data["fills"])
                addresses["paint"].extend(m["address"] for m in data["strokes"])
                addresses["shape"].extend(m["address"] for m in data["fills"])
                if data["strokes"] or data["fills"]:
                    names["paint"].append(layer["id"])
            else:
                raise ValueError(f"check unsupported layer {k}")
        out = copy.parent / "test.png"

        def render(command):
            run_cli(exe, *command.split(), copy, "-o", out)
            return read(out)

        for command in ("render --no-cache", "export", "export --background"):
            full = render(command)
            if np.array_equal(full, target):
                break
        else:
            raise ValueError(f"{project}: PNG differs from saved document")
        removed = {}
        for k, ids in addresses.items():
            # Lasso fills live on paint layers. Keep them when removing brush strokes.
            if k == "shape":
                ids = ids + names["shape"]
            if ids:
                run_cli(exe, "apply", copy, ops=[{"op": "rm", "ids": ids}])
            removed[k] = render(command)
            if ids:
                run_cli(exe, "undo", copy)
                np.testing.assert_array_equal(render(command), full)
        return (
            {"layers": sum(map(len, names.values())), "counts": dict(counts), "output": command},
            full,
            removed,
        )


def audit(folder, output, exe):
    target = read(folder / "art.png")
    assert target.shape == (640, 800, 4)
    if (folder / "art.impasto").exists():
        info, full, removed = impasto(folder / "art.impasto")
    else:
        info, full, removed = klad(folder / "art.klad", exe, target)
    np.testing.assert_array_equal(full, target)
    output.mkdir(parents=True, exist_ok=True)
    Image.fromarray(full).save(output / (folder.name + ".png"))
    for name, rendered in removed.items():
        info["without_" + name] = impact(full, rendered)
        Image.fromarray(rendered).save(output / (folder.name + "-no-" + name + ".png"))
    return info


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("cases", nargs="+")
    ap.add_argument("--klad", default="klad")
    args = ap.parse_args()
    report = {}
    for case in args.cases:
        report[case] = audit(args.root / case, args.out, args.klad)
        print(case, report[case], flush=True)
    (args.out / "audit.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")
