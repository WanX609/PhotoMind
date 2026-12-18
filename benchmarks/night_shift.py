"""Audit unpacked night-shift files. No artist script is executed."""

import argparse
import hashlib
import json
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from impasto import Canvas
from PIL import Image
from studio_studies import sheet

HOME = Path(__file__).resolve().parents[1] / ".artifacts/studies/night-shift"
AREA = (640, 436, 840, 565)


def raw(path):
    with Image.open(path) as image:
        assert image.size == (864, 576)
        return np.asarray(image.convert("RGBA"))


def identical(x, y):
    np.testing.assert_array_equal(x, y)


def difference(x, y):
    left, top, right, bottom = AREA
    change = np.any(x != y, axis=2)
    inside = int(change[top:bottom, left:right].sum())
    return {"inside": inside, "outside": int(change.sum()) - inside}


def inspect_images(cool, warm, first, last):
    initial = difference(cool, first)
    final = difference(warm, last)
    assert initial["inside"] > 0 and initial["outside"] == 0
    assert difference(first, last)["inside"] == 0
    return {
        "first_vs_cool": initial,
        "last_vs_warm": final,
        "final_rgba": hashlib.sha256(last.tobytes()).hexdigest(),
    }


def native(source, dest, arm):
    root = source / arm
    first, last = raw(root / "01.png"), raw(root / "02.png")
    before = Canvas.open(root / "first.impasto")
    c = Canvas.open(root / "work.impasto")
    identical(before.read(), first)
    identical(c.read(), last)
    if arm != "impasto":
        for name in ("01.png", "first.impasto", "base.impasto", "options.impasto"):
            assert (root / name).read_bytes() == (source / "impasto" / name).read_bytes()
    # Compare the recorded source marks too, since identical pixels could hide a flatten.
    bag = before._state.nodes[before.layer_id("Suitcase")]
    assert bag.matches(c._state.nodes[bag.id])
    assert bag.count == 35
    old = Canvas.open(root / "base.impasto")
    warm = Canvas.open(root / "base.impasto")
    old.accept(root / "options.impasto", choice="b")
    warm.accept(root / "options.impasto", choice="a")
    result = inspect_images(old.read(), warm.read(), first, last)
    report = c.edit_report(warm, within=AREA)
    assert result["last_vs_warm"]["outside"] == report["pixels"]["outside"]
    result["suitcase_marks_unchanged"] = bag.count
    result["different_layers_vs_warm"] = sorted([n["name"], n["removed"]] for n in report["layers"])
    result["outside_without_case"] = int(
        np.any(c.read(without=[op.id for b in bag.blocks for op in b]) != warm.read(), axis=2).sum()
    )
    if arm != "prior":
        c.look(since=warm, size=330).save(dest / (arm + "-diff.png"))
    head = c.version
    assert c.undo() == before.version
    identical(first, c.read())
    assert c.redo() == head
    identical(last, c.read())
    result["undo_redo_identical"] = True
    return result, [old.image(), before.image(), warm.image(), c.image()]


def klad(source, dest, exe):
    folder = source / "klad"
    with TemporaryDirectory(dir=dest) as tmp:
        temp = Path(tmp)
        for name in ("a", "b", "first", "work"):
            shutil.copytree(folder / (name + ".klad"), temp / (name + ".klad"))

        def call(command, name, *args):
            return subprocess.run(
                [exe, command, temp / (name + ".klad"), *args],
                capture_output=True,
                check=True,
                timeout=100,
            ).stdout

        def read(name, key):
            output = temp / (key + ".png")
            call("export", name, "--background", "-o", output)
            return raw(output)

        def marks(name, layer):
            return json.loads(call("strokes", name, layer, "--json"))["strokes"]

        cool, warm = read("b", "cool"), read("a", "warm")
        first, last = read("first", "before"), read("work", "after")
        identical(first, raw(folder / "01.png"))
        identical(last, raw(folder / "02.png"))
        result = inspect_images(cool, warm, first, last)
        bag = marks("first", "l3pd")
        assert bag == marks("work", "l3pd") and len(bag) == 37
        assert marks("work", "l1") == marks("a", "l1")
        result["suitcase_marks_unchanged"] = len(bag)
        call("undo", "work")
        identical(read("work", "undo"), first)
        call("redo", "work")
        identical(read("work", "redo"), last)
        result["undo_redo_identical"] = True
        return result, [Image.fromarray(x) for x in (cool, first, warm, last)]


def audit(source, dest, exe):
    dest.mkdir(exist_ok=True, parents=True)
    result = {}
    rows = []
    for arm in ("impasto", "klad", "prior", "retest"):
        if arm == "klad":
            info, frames = klad(source, dest, exe)
        else:
            info, frames = native(source, dest, arm)
        print(arm, info, flush=True)
        result[arm] = info
        rows.extend(frames)
    assert result["prior"]["final_rgba"] == result["retest"]["final_rgba"]
    sheet(rows[:8], 4, dest / "encore.png", 370)
    sheet([rows[1], rows[3], rows[11], rows[15]], 2, dest / "matched.png", 464)
    (dest / "replay.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=HOME)
    parser.add_argument("--dest", type=Path, default=HOME / "audit")
    parser.add_argument("--klad", type=Path, required=True)
    args = parser.parse_args()
    audit(args.source, args.dest, args.klad.resolve(strict=True))
