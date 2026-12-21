"""Colour-only follow-up on archived native paintings. No image pixels enter the document."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import tempfile
from pathlib import Path
from time import perf_counter

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "research" / "three-studios"
FINALS = ROOT / "experiments" / "finals" / "three-studios"


def metrics():
    spec = importlib.util.spec_from_file_location("study_metrics", STUDY / "metrics.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.Reference(STUDY / "teton.jpg")


def structure(c):
    return [
        (
            n.id,
            n.name,
            n.mode,
            n.visible,
            n.mask,
            tuple((o.kind, o.id, o.bbox) for b in n.blocks for o in b),
        )
        for n in c._state.nodes.values()
    ]


def evaluate(path, name, metric, folder):
    from impasto import Canvas

    project = Canvas.open(path)
    original = project.version
    pixels = project.read()
    source = FINALS / (name + ".png")
    with Image.open(source) as image:
        np.testing.assert_array_equal(pixels, np.asarray(image.convert("RGBA")))
    layout = structure(project)
    begin = perf_counter()
    report = project.match_colors(STUDY / "teton.jpg", base=original)
    duration = perf_counter() - begin
    assert report["changed"] and layout == structure(project)
    assert all(
        kind in ("stroke", "polygon", "gradient", "shade")
        for *_, marks in layout
        for kind, _, _ in marks
    )
    rendered = project.read()
    np.testing.assert_array_equal(pixels[..., 3], rendered[..., 3])
    file = folder / (name + ".photomind")
    output = folder / (name + ".png")
    project.export(output, overwrite=False)
    project.save(file)
    check = Canvas.open(file)
    np.testing.assert_array_equal(rendered, check.read())
    assert check.undo() == original
    np.testing.assert_array_equal(pixels, check.read())
    return {
        "file": name,
        "layers": len(layout),
        "marks": report["marks"],
        "match_s": round(duration, 3),
        "original_bytes": path.stat().st_size,
        "saved_bytes": file.stat().st_size,
        "estimate": [report[key]["mean_de76"] for key in ("before", "candidate")],
        "before": metric.measure(source),
        "after": metric.measure(output),
        "unchanged_alpha": True,
        "same_mark_ids_and_bounds": True,
        "reopen_and_undo": True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trials", type=Path, help="Directory containing 03-pm, 04-pm and 08-pm")
    args = parser.parse_args()
    os.environ["IMPASTO_LIVE"] = "0"
    reference = metrics()
    with tempfile.TemporaryDirectory() as tmp:
        for name in ("03-pm", "04-pm", "08-pm"):
            path = args.trials / name / "attempt-04" / "art.photomind"
            print(json.dumps(evaluate(path, name, reference, Path(tmp))), flush=True)
    for name in ("01-kl", "05-kl", "09-kl"):
        print(json.dumps({"file": name, "archive": reference.measure(FINALS / (name + ".png"))}))


if __name__ == "__main__":
    main()
