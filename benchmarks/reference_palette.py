"""Replay the archived append-only Teton paintings via the public drawing API.

Usage: python -m benchmarks.reference_palette PATH_TO_TRIALS
"""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from contextlib import nullcontext
from itertools import islice
from pathlib import Path
from time import perf_counter

import numpy as np
from PIL import Image

from .color_match import FINALS, STUDY, metrics


def recipe(doc):
    from impasto.playback import Timeline
    from impasto.render import items

    timeline = Timeline(doc)
    assert timeline.marks == sum(n.count for n in doc._state.nodes.values())
    for part in timeline.parts:
        assert part.tracks, "the study has append-only history"
        runs = []
        for key, track in part.tracks.items():
            node = part.state.nodes[key]
            for run in track:
                ink = islice(items(node.blocks), run.first, run.first + run.end - run.begin)
                runs.append((run.begin, node.name, list(ink)))
        yield part.label, sorted(runs)


def repaint(canvas, op):
    from impasto.model import HEADER

    assert not (op.selection or op.frame or op.lock)
    if op.kind == "stroke":
        _, size, r, g, b, a, seed = HEADER.unpack_from(op.data)
        canvas.stroke(op.coordinates(), (r, g, b, a), size, brush=op.brush, seed=seed)
    elif op.kind == "polygon":
        canvas.polygon(*op.args)
    else:
        assert op.kind == "gradient"
        canvas.gradient(*op.args[:4], radial=op.args[4])


def replay(size, operations, guided):
    from impasto import Canvas

    doc = Canvas(*size)
    layers = {doc._state.nodes[doc.active].name: doc.active}
    start = perf_counter()
    with doc.reference_palette(STUDY / "teton.jpg") if guided else nullcontext():
        paint = perf_counter()
        for label, runs in operations:
            with doc.edit(label):
                for _, name, marks in runs:
                    if name in layers:
                        doc.activate(layers[name])
                    else:
                        layers[name] = doc.layer(name)
                    for op in marks:
                        repaint(doc, op)
    return doc, round(paint - start, 4), round(perf_counter() - paint, 4)


def check_structure(original, trial):
    from impasto.model import HEADER
    from impasto.playback import Timeline
    from impasto.render import items

    layout = [original._state, trial._state]
    for a, b in zip(*[[s.nodes[k] for k in s.roots] for s in layout], strict=True):
        assert (a.name, a.mode, a.count) == (b.name, b.mode, b.count)
        for left, right in zip(items(a.blocks), items(b.blocks), strict=True):
            assert left.kind == right.kind
            if left.kind == "stroke":
                assert left.data[HEADER.size :] == right.data[HEADER.size :]
                x, y = (HEADER.unpack_from(op.data) for op in (left, right))
                assert (x[:2], x[-2:], left.brush) == (y[:2], y[-2:], right.brush)
            else:
                assert left.coordinates() == right.coordinates()
    assert len(original._history) == len(trial._history)
    assert Timeline(original).ends == Timeline(trial).ends


def evaluate(folder, name, metric, temp, order):
    from impasto import Canvas

    doc = Canvas.open(folder / name / "attempt-04" / "art.photomind")
    operations = list(recipe(doc))
    result = {
        "file": name,
        "layers": len(doc._state.roots),
        "marks": sum(n.count for n in doc._state.nodes.values()),
        "edits": len(operations),
    }
    with Image.open(FINALS / (name + ".png")) as image:
        original = np.asarray(image.convert("RGBA"))
    np.testing.assert_array_equal(doc.read(), original)
    for guided in order:
        mode = "guided" if guided else "plain"
        trial, setup, elapsed = replay(doc.size, operations, guided)
        check_structure(doc, trial)
        actual = trial.read()
        if not guided:
            np.testing.assert_array_equal(original, actual)
        np.testing.assert_array_equal(original[..., 3], actual[..., 3])
        path = temp / (name + "-" + mode + ".photomind")
        trial.save(path)
        saved = Canvas.open(path)
        np.testing.assert_array_equal(saved.read(), actual)
        saved.undo()
        assert saved.redo() == trial.version
        np.testing.assert_array_equal(saved.read(), actual)
        output = path.with_suffix(".png")
        saved.export(output, overwrite=False)
        result[mode] = {
            "setup_s": setup,
            "paint_s": elapsed,
            "bytes": path.stat().st_size,
            **metric.measure(output),
        }
        del trial, saved
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trials", type=Path)
    parser.add_argument("--guided-first", action="store_true")
    args = parser.parse_args()
    os.environ["IMPASTO_LIVE"] = "0"
    reference = metrics()
    with tempfile.TemporaryDirectory() as tmp:
        order = (args.guided_first, not args.guided_first)
        for name in ("03-pm", "04-pm", "08-pm"):
            print(json.dumps(evaluate(args.trials, name, reference, Path(tmp), order)), flush=True)


if __name__ == "__main__":
    main()
