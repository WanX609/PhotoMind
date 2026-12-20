"""Replay an external agent's project and independently audit the batch replacement."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from time import perf_counter

import numpy as np
import psutil
from impasto import Canvas
from PIL import Image


def audit(project: Path, name="树冠", before=10000, after=6000, *, png=None):
    doc = Canvas.open(project)
    with Image.open(png if png is not None else project.with_suffix(".png")) as out:
        np.testing.assert_array_equal(doc.read(), np.asarray(out.convert("RGBA")))
    layer = next(n["id"] for n in doc.layers() if n["name"] == name)
    layers = [n["id"] for n in doc.layers() if not n["group"]]
    lower = layers[: layers.index(layer)]
    assert len(lower) >= 2
    other = {k: doc.read(layer=k, linear=True) for k in lower}
    current = doc.operations(layer)
    assert len(current) == after + 2
    (batch,) = doc.batches(layer)
    assert batch["count"] == after
    extras = [o["id"] for o in current if o["batch"] is None]
    assert len(extras) == 2 and [o["id"] for o in current[-2:]] == extras
    detail = [doc.inspect(i) for i in extras]
    new_ids = {op["id"] for op in current if op["batch"] == batch["id"]}
    # A perfectly preserved batch can be nearly invisible when the agent paints
    # with the exact color underneath. Measure that separately from edit safety.
    delta = doc.snapshot().diff(doc.snapshot(without=new_ids))
    rgb_difference = delta[..., :3].max(axis=2)
    undo_steps = 0
    while len(doc.operations(layer)) != before + 2:
        doc.undo()
        undo_steps += 1
    (old_batch,) = doc.batches(layer)
    assert old_batch["id"] == batch["id"] and old_batch["count"] == before
    old_ids = {o["id"] for o in doc.operations(layer, batch=old_batch["id"])}
    assert old_ids.isdisjoint(new_ids)
    assert [o["id"] for o in doc.operations(layer)[-2:]] == extras
    assert all(np.array_equal(doc.read(layer=k, linear=True), data) for k, data in other.items())
    for key, extra in zip(extras, detail, strict=True):
        old = doc.inspect(key)
        np.testing.assert_array_equal(old.pop("points"), extra.pop("points"))
        assert old == extra
    return {
        "previous": before + 2,
        "final": after + 2,
        "independent_marks_unchanged": 2,
        "lower_layers_checked": len(lower),
        "altered_lower_layers": 0,
        "batch_preserved": True,
        "reused_member_ids": 0,
        "batch_changes_rgb": int(np.count_nonzero(rgb_difference)),
        "batch_changes_rgb_by_16": int(np.count_nonzero(rgb_difference >= 16)),
        "undo_steps": undo_steps,
        "png_matches_project": True,
        "file_bytes": project.stat().st_size,
    }


def fixture(folder):
    """Deterministic SDK control. No model or external generator is involved."""
    wall = perf_counter()
    row = {}
    c = Canvas(640, 400)
    c.configure(name="背景")
    c.gradient((0, 15), (0, 370), "#285879", "#ffda90")
    c.layer("树干")
    with c.batch("木"):
        c.stroke([(317, 370, 1), (327, 245, 0.6), (295, 65, 0.04)], "#3a2832", 39)
        for x in range(130, 525, 40):
            c.stroke([(321, 245, 0.9), ((x + 320) / 2, 191, 0.67), (x, 112, 0.12)], "#4b3133", 13)
    tree = c.layer("树冠")
    rng = np.random.default_rng(7001)
    positions = rng.normal((321, 123), (97, 42), size=(10000, 2)).clip((20, 16), (618, 260))
    tracks = np.stack((positions, positions + rng.uniform((-3, -5), (6, 3), (10000, 2))), axis=1)
    start = perf_counter()
    colors = c.sample_many(positions).copy()
    row["read_ms"] = round((perf_counter() - start) * 1000, 3)
    row["read_bytes"] = colors.nbytes
    colors[:, :3] = np.clip(colors[:, :3].astype(float) * [1.8, 0.77, 0.15] + [18, 0, 6], 0, 255)
    start = perf_counter()
    with c.batch("初绘", request_id="dense") as dense:
        c.strokes(tracks, colors, 8, brush="filbert", seed=772)
    with c.edit("留两笔"):
        c.stroke([(340, 150), (355, 150)], "gold", 8)
        c.stroke([(357, 151), (365, 153)], "ivory", 4)
    c.snapshot()
    row["draw_10002_ms"] = round((perf_counter() - start) * 1000, 3)
    start = perf_counter()
    with c.batch("重画", layer=tree, replace=dense.id, request_id="thin"):
        c.strokes(tracks[:6000], colors[:6000], 11, brush="filbert", seed=772)
    c.snapshot()
    row["replace_6000_ms"] = round((perf_counter() - start) * 1000, 3)
    c.layer("局部细节")
    view = c.view((225, 151, 355, 290), size=(260, 278))
    view.stroke([(100, 170), (87, 177), (82, 185)], "ivory", 3, brush="ink")
    row["native_paint_calls_until_save"] = c.render_stats()["paint_calls"]
    dest = folder / "forest.impasto"
    start = perf_counter()
    c.save(dest)
    opened = Canvas.open(dest)
    opened.export(dest.with_suffix(".png"))
    row["reopen_paint_calls"] = opened.render_stats()["paint_calls"]
    row["deliver_ms"] = round((perf_counter() - start) * 1000, 3)
    row["total_ms"] = round((perf_counter() - wall) * 1000, 3)
    m = psutil.Process().memory_info()
    row["peak_mib"] = round(getattr(m, "peak_wset", m.rss) / 1024**2, 1)
    row["rgba_sha256"] = hashlib.sha256(opened.read()).hexdigest()
    row.update(audit(dest))
    return row


def main():
    p = argparse.ArgumentParser()
    p.add_argument("file", type=Path, nargs="?")
    p.add_argument("--png", type=Path, help="reference PNG when stored separately from the project")
    p.add_argument("--name", default="树冠")
    p.add_argument("--before", type=int, default=10000)
    p.add_argument("--after", type=int, default=6000)
    p.add_argument("--worker", action="store_true")
    p.add_argument("--output", type=Path)
    args = p.parse_args()
    if args.file:
        result = audit(args.file, args.name, args.before, args.after, png=args.png)
    elif args.worker:
        with tempfile.TemporaryDirectory() as d:
            result = fixture(Path(d))
    else:
        result = [
            json.loads(subprocess.check_output([sys.executable, __file__, "--worker"]))
            for _ in range(3)
        ]
        assert len({r["rgba_sha256"] for r in result}) == 1
    text = json.dumps(result, indent=2)
    print(text)
    if args.output:
        args.output.write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
