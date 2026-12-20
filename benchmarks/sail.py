"""Replay a completed agent edit and audit its original editable marks independently."""

import argparse
import json
from dataclasses import replace
from itertools import chain
from pathlib import Path

import numpy as np
from impasto import Canvas
from PIL import Image

SOURCE = Path(__file__).resolve().parents[1] / "gallery/headland.impasto"
SAIL = "d947f05df53246d8911a37eef4eb11af"
CROP = (1120, 566, 1360, 746)
COLORS = ("#e74a2c", "#ac3030", "#ff8350", "#ca382a", "#932d34")
FOLDS = (
    [(1234, 632), (1216, 708.5), (1206.5, 709.6)],
    [(1232.5, 641), (1227.5, 709.5), (1222, 708.5)],
    [(1234, 661), (1232.6, 710.4), (1229.5, 709)],
    [(1208, 709), (1217, 705), (1232, 710.3)],
)


def replay(folder):
    doc = Canvas.open(SOURCE)
    layer = doc.inspect(SAIL)["layer"]
    with doc.edit("归航 · 左帆朱红与折光"):
        doc.update(SAIL, color=COLORS[0])
        for path, color in zip(FOLDS, COLORS[1:], strict=True):
            doc.polygon(path, color, layer=layer)
    doc.save(folder / "after.impasto")
    doc.export(folder / "after.png")


def audit(folder):
    before = Canvas.open(SOURCE)
    after = Canvas.open(folder / "after.impasto")
    assert after.history()[-1]["parent"] == before.version
    assert [h["id"] for h in after.history()[:-1]] == [h["id"] for h in before.history()]
    assert before.tags() == after.tags()
    target = before.inspect(SAIL)["layer"]
    added = []
    count = 0
    assert before._state.roots == after._state.roots
    assert before._state.nodes.keys() == after._state.nodes.keys()
    for key, n in before._state.nodes.items():
        m = after._state.nodes[key]
        assert replace(n, blocks=[]) == replace(m, blocks=[])
        old = list(chain.from_iterable(n.blocks))
        new = list(chain.from_iterable(m.blocks))
        count += len(old)
        assert len(new) == len(old) + (4 if key == target else 0)
        for a, b in zip(old, new[: len(old)], strict=True):
            if a.id == SAIL:
                a = replace(a, args=(a.args[0], (231, 74, 44, 255)))
            assert a == b, a.id
        added.extend(new[len(old) :])
    for op, path, color in zip(added, FOLDS, COLORS[1:], strict=True):
        assert op.kind == "polygon" and op.args[0] == tuple(path)
        assert bytes(op.args[1][:3]).hex() == color[1:]
    original = before.read()
    footprint = np.any(original != before.snapshot(without=SAIL).read(), axis=2)
    result = after.read()
    changed = np.any(original != result, axis=2)
    assert np.array_equal(changed, footprint)
    with Image.open(folder / "after.png") as png:
        np.testing.assert_array_equal(png, result)
    final = after.version
    assert after.undo() == before.version and np.array_equal(after.read(), original)
    assert after.redo() == final and np.array_equal(after.read(), result)
    pair = Image.new("RGB", (960, 360))
    for i, im in enumerate((original, result)):
        pair.paste(Image.fromarray(im).crop(CROP).resize((480, 360)), (480 * i, 0))
    pair.save(folder / "comparison.png")
    return {
        "original_marks": count,
        "original_modified": 1,
        "added": len(added),
        "changed_pixels": int(changed.sum()),
        "outside": int((changed & ~footprint).sum()),
        "revisions_added": 1,
        "undo_redo": True,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument(
        "--replay", action="store_true", help="create a new folder and repeat the known edit"
    )
    args = parser.parse_args()
    if args.replay:
        args.folder.mkdir(parents=True)
        replay(args.folder)
    print(json.dumps(audit(args.folder), indent=2))
