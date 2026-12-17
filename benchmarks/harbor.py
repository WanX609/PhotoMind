"""Reopen the six Moon Harbor submissions and check their undo chain and PNG deltas."""

import argparse
import json
import shutil
import tempfile
from pathlib import Path

import numpy as np
from impasto import Canvas
from sail_compare import read, run_cli


def history(project, exe):
    if project.suffix == ".impasto":
        doc = Canvas.open(project)
        yield doc.read()
        for action in (doc.undo, doc.undo, doc.redo, doc.redo):
            action()
            yield doc.read()
    else:
        with tempfile.TemporaryDirectory() as work:
            clone = Path(work) / "test.klad"
            shutil.copytree(project, clone)
            output = clone.parent / "check.png"
            for action in (None, "undo", "undo", "redo", "redo"):
                if action:
                    run_cli(exe, action, clone)
                # Their deliverables used dithered PNG export, unlike CLI render previews.
                run_cli(exe, "export", clone, "-o", output)
                yield read(output)


def difference(before, after, left):
    changed = np.any(before != after, axis=2)
    y, x = np.nonzero(changed)
    outside = changed.copy()
    outside[65:360, left:680] = False
    return {
        "changed": len(x),
        "box_inclusive": [int(x.min()), int(y.min()), int(x.max()), int(y.max())]
        if len(x)
        else None,
        "outside_brief_box": int(outside.sum()),
    }


def shift_error(actual, expected):
    # Straight RGB can change dramatically on a nearly transparent pixel.
    def premult(p):
        v = p.astype(np.int32)
        v[:, :, :3] = (v[:, :, :3] * v[:, :, 3:] + 127) // 255
        return v

    raw = np.abs(actual.astype(int) - expected).max(axis=2)
    delta = np.abs(premult(actual) - premult(expected)).max(axis=2)
    return {
        "different": int((raw > 0).sum()),
        "delta_at_least_16": int((raw >= 16).sum()),
        "max": int(raw.max()),
        "premult_at_least_16": int((delta >= 16).sum()),
        "premult_max": int(delta.max()),
    }


def shift_test(project, output=None):
    """Use the original painting script's order as ground truth, never pass IDs to the artist."""
    c = Canvas.open(project)
    layer = next(l["id"] for l in c.layers() if l["name"] == "帆船")
    ops = [m["id"] for m in c.operations(layer)]
    assert len(ops) == 124
    # paint_boat_shadow emits 57 marks, then the rigging, sails, mast, flag, hull and fittings.
    boat = ops[57:]

    if output:
        before = c.snapshot(only=boat)
        original = c.snapshot()
        with c.edit("Move hull and attached details with sail masks"):
            c.transform(boat, translate=(-48, 0))
        detail = before.changes(c.snapshot(only=boat), translate=(-48, 0), tolerance=15)
        full = original.changes(c.snapshot(), within=(322, 65, 680, 360))
        assert detail["count"] == full["outside"] == 0 and full["count"] > 0
        c.save(output.with_suffix(".impasto"))
        c.export(output)
        reopened = Canvas.open(output.with_suffix(".impasto"))
        np.testing.assert_array_equal(reopened.read(), read(output))
        reopened.undo()
        np.testing.assert_array_equal(reopened.read(), original.read())
        reopened.redo()
        np.testing.assert_array_equal(reopened.read(), read(output))
        return {"isolated_move": detail, "full": full}
    c.delete(ops[:57])
    original = c.read(layer=layer)
    assert not original[:, :48].any()
    expected = np.roll(original, -48, axis=1)
    fixed = c.draft()
    fixed.transform(boat, translate=(-48, 0), move_selection=False)
    c.transform(boat, translate=(-48, 0))
    return {
        "transform": shift_error(fixed.read(layer=layer), expected),
        "also_move_mask": shift_error(c.read(layer=layer), expected),
    }


def check_impasto(projects):
    original, red, moved = map(Canvas.open, projects)
    layer = next(l["id"] for l in original.layers() if l["name"] == "帆船")

    def marks(c, k):
        return [m for block in c._state.nodes[k].blocks for m in block]

    first, second, last = (marks(c, layer) for c in (original, red, moved))
    assert len(first) == 124
    # Left fill, twelve shaded strokes and the bright seam. Exclude the dark boom.
    sail = {59, *range(61, 73), 84}

    def changes(a, b):
        return [i for i, (x, y) in enumerate(zip(a, b, strict=True)) if x != y]

    recolored = changes(first, second)
    changes2 = changes(second, last)
    replay = red.draft()
    replay.transform([m.id for m in second[57:]], translate=(-48, 0), move_selection=False)
    ref = original.draft()
    with ref.edit("Replay the submitted colors only"):
        for i in recolored:
            m = second[i]
            color = m.args[1] if m.kind == "polygon" else m.info()["color"]
            ref.update(first[i].id, color=color)
    return {
        "other_layers_intact": all(
            marks(original, k) == marks(red, k) == marks(moved, k)
            for k in original._state.nodes
            if k != layer
        ),
        "ids_intact": all(
            a.id == b.id == c.id for a, b, c in zip(first, second, last, strict=True)
        ),
        "recolored": recolored,
        "color_only": marks(ref, layer) == second,
        "outside_left_sail": sorted(set(recolored) - sail),
        "moved_count": len(changes2),
        "matches_48px_transform": marks(replay, layer) == last,
        "initial_probe": shift_test(projects[0]),
        "changed_reflection": sorted(set(changes2) & set(range(57))),
        "missed_boat": sorted(set(range(57, 124)) - set(changes2)),
        "move_probe": shift_test(projects[1]),
    }


def klad_boat(project, exe):
    with tempfile.TemporaryDirectory() as work:
        clone = Path(work) / "boat.klad"
        shutil.copytree(project, clone)
        path = clone / "doc.json"
        doc = json.loads(path.read_text("utf8"))
        for layer in doc["layers"]:
            layer["visible"] = layer["id"] in {"l27", "l29", "l31", "l33"}
        doc["canvas"]["background"] = "#00000000"
        path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf8")
        out = clone.parent / "boat.png"
        run_cli(exe, "render", clone, "--no-cache", "-o", out)
        result = read(out)
        assert not result[:, :48].any() and result.any()
        return result


def check_klad(projects, exe):
    layers = [
        {l["id"]: l for l in json.loads((p / "doc.json").read_text("utf8"))["layers"]}
        for p in projects
    ]

    def paint(p, k):
        return json.loads(run_cli(exe, "strokes", p, k, "--json"))["strokes"]

    def nodes(d):
        return d["l27"]["cels"][0]["nodes"]

    def diff(a, b):
        return [x["id"] for x, y in zip(a, b, strict=True) if x != y]

    a, b, c = layers
    p, q, r = projects
    before = klad_boat(q, exe)
    after = klad_boat(r, exe)
    return {
        "changed_vector_ids": diff(nodes(a), nodes(b)),
        "changed_stroke_ids": diff(paint(p, "l29"), paint(q, "l29")),
        "changed_layers": [
            [
                k
                for k in x
                if x[k] != y[k]
                or (x[k]["kind"] == "paint" and x[k]["cels"] and paint(t, k) != paint(u, k))
            ]
            for x, y, t, u in [(a, b, p, q), (b, c, q, r)]
        ],
        "isolated_boat_shift": shift_error(after, np.roll(before, -48, axis=1)),
    }


def inspect(root, engine, exe):
    folders = [root / f"{engine}{i}" for i in ("", "1", "2")]
    # The Impasto session saved a complete preview but left art.* untouched at timeout.
    names = ["art", "art", "dry" if engine == "impasto" else "art"]
    bases = [f / n for f, n in zip(folders, names, strict=True)]
    pngs = [read(f.with_suffix(".png")) for f in bases]
    assert all(p.shape == (480, 720, 4) for p in pngs)
    projects = [f.with_suffix(f".{engine}") for f in bases]
    reopened = [
        np.array_equal(next(history(p, exe)), img) for p, img in zip(projects, pngs, strict=True)
    ]
    states = [
        np.array_equal(p, pngs[i])
        for p, i in zip(history(projects[-1], exe), (2, 1, 0, 1, 2), strict=True)
    ]
    return {
        "reopened": reopened,
        "final_undo_twice_redo_twice": states,
        "recolor": difference(pngs[0], pngs[1], 370),
        "move": difference(pngs[1], pngs[2], 322),
        **(check_impasto(projects) if engine == "impasto" else check_klad(projects, exe)),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--klad", default="klad")
    parser.add_argument(
        "--retouch", type=Path, help="write corrected PNG and editable sibling using the SDK"
    )
    args = parser.parse_args()
    if args.retouch:
        if args.retouch.suffix != ".png":
            parser.error("--retouch expects a .png path")
        result = shift_test(args.root / "impasto1/art.impasto", args.retouch)
    else:
        result = {e: inspect(args.root, e, args.klad) for e in ("impasto", "klad")}
    print(json.dumps(result, indent=2))
