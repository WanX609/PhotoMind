"""Reproducible microbenchmarks, isolated workers and checked images. See docs/VALIDATION.md."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import sqlite3
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path
from time import perf_counter

import impasto
import numpy as np
import psutil
from impasto import Canvas
from PIL import Image

MIB = 1024**2


def cpu():
    if os.name == "nt":
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
        ) as k:
            return winreg.QueryValueEx(k, "ProcessorNameString")[0]
    return platform.processor()


def memory():
    m = psutil.Process().memory_info()
    return round(getattr(m, "peak_wset", m.rss) / MIB, 1)


def digest(a):
    return hashlib.sha256(a.tobytes()).hexdigest()


def timed(row, label, func, *args, **kwargs):
    start = perf_counter()
    val = func(*args, **kwargs)
    row[label] = round(1000 * (perf_counter() - start), 3)
    return val


def paths(n, d=1024):
    rng = np.random.default_rng(271828)
    a = rng.uniform(16, d - 16, size=(n, 2)).astype("f4")
    b = a + rng.uniform(-9, 9, size=(n, 2)).astype("f4")
    return np.stack([a, b], axis=1)


def scale(n):
    row = {}
    c = Canvas(1024, 1024)
    p = paths(n)
    start = perf_counter()
    with c.batch("Brush field") as batch:
        ids = c.strokes(p, "#51baa0", 5, seed=10)
    row["record_ms"] = round((perf_counter() - start) * 1000, 3)
    snapshot = timed(row, "render_ms", c.snapshot)
    samples = timed(row, "batch_read_ms", snapshot.sample_many, p[:, 0])
    scalar = timed(row, "point_read_ms", lambda: [snapshot.sample(x, y) for x, y in p[:, 0]])
    assert np.array_equal(samples, scalar)
    row.update(batch_read_calls=1, scalar_read_calls=n, read_bytes=samples.nbytes)
    with tempfile.TemporaryDirectory() as folder:
        dest = Path(folder) / "scale.impasto"
        timed(row, "save_ms", c.save, dest)
        row["file_bytes"] = dest.stat().st_size
        timed(row, "change_ms", c.update, ids[n // 2], color="#f25e42")
        edited = timed(row, "local_ms", c.snapshot)
        assert c.render_stats()["incremental"] == 1
        c.clear_cache()
        full = timed(row, "full_ms", c.snapshot)
        assert digest(edited.read(linear=True)) == digest(full.read(linear=True))
        row["changed_pixels"] = edited.changes(snapshot)["count"]
        assert row["changed_pixels"] > 0
        row["hash"] = digest(full.read())
        timed(row, "resave_ms", c.save, dest)
        row["growth_bytes"] = dest.stat().st_size - row["file_bytes"]
        other = timed(row, "open_ms", Canvas.open, dest)
        assert other.inspect(ids[n // 2])["color"] == (242, 94, 66, 255)
        assert row["hash"] == digest(other.read())
        other.undo()
        assert digest(other.read()) == digest(snapshot.read())
        start = perf_counter()
        with other.batch("Glaze", replace=batch.id) as replacement:
            other.strokes(p, "#bd563a", 5, seed=10)
        row["replace_ms"] = round((perf_counter() - start) * 1000, 3)
        assert replacement.replaced_ids == tuple(ids)
        new = timed(row, "replace_render_ms", other.snapshot)
        row["replaced_hash"] = digest(new.read())
        assert row["replaced_hash"] != row["hash"]
        timed(row, "replace_save_ms", other.save, dest)
        row["replace_growth_bytes"] = dest.stat().st_size - row["file_bytes"] - row["growth_bytes"]
    row["marks"] = n
    return row


def selected():
    """Many wet, short strokes through one feathered selection."""
    c = Canvas(1024, 1024)
    c.gradient((0, 0), c.size, "#7ecebd", "#524278")
    y, x = np.ogrid[-512:512, -512:512]
    mask = np.clip(480 - np.hypot(x, y), 0, 255).astype("u1")
    with c.selection(mask):
        ids = c.strokes(paths(10000), "#ffd23f", 5, brush="oil", seed=21)
    row = {"marks": len(ids)}
    state = timed(row, "render_ms", c.snapshot)
    row["paint_calls"] = c.render_stats()["paint_calls"]
    row["hash"] = digest(state.read(linear=True))
    return row


def detail():
    """Compare local overpainting with and without repeating a selection's bounds."""
    row = {}
    box = (199, 122, 249, 172)
    for name, bounds in (("selection", None), ("repeat", box)):
        c = Canvas(1024, 1024)
        c.fill("#cc5b32")
        c.snapshot()
        with c.selection(box):
            ids = timed(
                row,
                f"{name}_ms",
                c.overpaint,
                sizes=[15, 7, 3],
                budget=480,
                seed=9,
                brush="oil",
                box=bounds,
            )
        pixels = c.read(layer=c.active)
        inside = np.count_nonzero(pixels[122:172, 199:249, 3])
        row[f"{name}_marks"] = len(ids)
        row[f"{name}_pixels"] = int(inside)
        row[f"{name}_outside"] = int(np.count_nonzero(pixels[:, :, 3]) - inside)
        row[f"{name}_hash"] = digest(pixels)
        assert row[f"{name}_outside"] == 0
    assert row["selection_hash"] == row["repeat_hash"]
    return row


def overpaint_limit():
    """Drive the real planner to its cap on a fully opaque study, then replay the artwork."""
    row = {}
    path = Path(__file__).resolve().parents[1] / "experiments/finals/six-scenes/beacon-old.png"
    with Image.open(path) as image:
        c = Canvas(*image.size)
        source = np.asarray(image.convert("RGBA"))
    c.paste(source)
    assert digest(c.read()) == digest(source)
    ids = timed(row, "plan_and_record_ms", c.overpaint, sizes=[3], budget=100_000, seed=29)
    row["marks"] = len(ids)
    assert len(ids) == 100_000
    result = timed(row, "render_ms", c.snapshot)
    row["hash"] = digest(result.read(linear=True))
    row["paint_calls"] = c.render_stats()["paint_calls"]
    with tempfile.TemporaryDirectory() as folder:
        dest = Path(folder) / "overpaint.impasto"
        timed(row, "save_ms", c.save, dest)
        row["file_bytes"] = dest.stat().st_size
        reopened = timed(row, "open_ms", Canvas.open, dest)
        assert reopened.inspect(ids[50_000])["kind"] == "stroke"
        reopened.undo()
        assert digest(reopened.read()) == digest(source)
        reopened.redo()
        replay = timed(row, "redo_render_ms", reopened.snapshot)
        assert digest(replay.read(linear=True)) == row["hash"]
    return row


def trial():
    """Save one trial for handoff or adopt the same edit in process. Exclude final save."""
    row = {}
    original = Canvas(1024, 1024)
    ids = original.strokes(paths(100000), "#51baa0", 5, seed=10)
    v = original.version
    base = original.snapshot()
    trial = timed(row, "fork_ms", original.draft)
    timed(row, "change_ms", trial.update, ids[50000], color="#f25e42")
    proposed = timed(row, "preview_ms", trial.snapshot)
    assert base.changes(proposed)["count"] > 0
    memory, saved = original.draft(), original.draft()
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "trial.impasto"
        timed(row, "stage_ms", trial.save, path)
        row["file_bytes"] = path.stat().st_size
        timed(row, "saved_accept_ms", saved.accept, path)
        timed(row, "memory_accept_ms", memory.accept, trial)
        for method, canvas in (("memory", memory), ("saved", saved)):
            image = timed(row, f"{method}_render_ms", canvas.snapshot)
            assert digest(image.read(linear=True)) == digest(proposed.read(linear=True))
            assert canvas.undo() == v
            assert base.changes(canvas.snapshot())["count"] == 0
    row["hash"] = digest(proposed.read())
    return row


def large(d, tile, parallel, full=False):
    row = {}
    c = Canvas(d, d, tile_size=tile, parallel=parallel, cache_mb=1600)
    if full:
        c.gradient((0, 0), (d, d), "#6fb0c2", "#ffd278")
    p = paths(10000, 900)
    p[:5000] += d - 930
    c.strokes(p, "#52734c", 9)
    c.layer("glaze", opacity=0.65)
    c.strokes(p[::4] + 3, "#f8e630", 6)
    snap = timed(row, "compose_ms", c.snapshot)
    row["cached_mib"] = round(c.render_stats()["cached_bytes"] / MIB, 2)
    row["hash"] = digest(timed(row, "crop_ms", snap.read, (0, 0, 1024, 1024)))
    row["far_hash"] = digest(snap.read((d - 1024, d - 1024, d, d)))
    if full:
        # 8k is intentionally streamed in strips. Include every pixel in the digest.
        if d <= 4096:
            result = timed(row, "export_pixels_ms", snap.read)
            row["hash"] = digest(result)
        else:
            h = hashlib.sha256()
            start = perf_counter()
            for y in range(0, d, 256):
                h.update(snap.read((0, y, d, y + 256)))
            row["strip_read_and_hash_ms"] = round(1000 * (perf_counter() - start), 3)
            row["hash"] = h.hexdigest()
        row["full_rgba_bytes"] = d * d * 4
    assert snap.sample(0, 0)[3] == (255 if full else 0)
    return row


def feedback(n=1000):
    row = {}
    p = paths(n, 512)

    def draw(live):
        c = Canvas(512, 512)
        c.gradient((0, 0), (512, 512), "#1d4787", "#f5db5a")
        c.layer("stroke")
        s = c.snapshot()
        with c.batch():
            for a, b in p:
                r, g, blue, _ = (c if live else s).sample(*a)
                c.stroke([a, b], (min(255, r + 30), g, blue), 5)
        data = c.read()
        row[("live" if live else "fixed") + "_paint_calls"] = c.render_stats()["paint_calls"]
        return data

    for name, live in [("fixed", False), ("live", True)]:
        result = timed(row, name + "_ms", draw, live)
        row[name + "_hash"] = digest(result)
    return row


def wide_brush():
    """One translucent diagonal with a large bounding box and little actual ink."""
    row = {}
    c = Canvas(4096, 4096)
    c.stroke([(128, 184), (3860, 3768)], "#b25e7b", 232, opacity=0.61, spacing=0.21)
    snap = timed(row, "render_ms", c.snapshot)
    row["dabs"] = c.render_stats()["dabs"]
    row["render_peak_mib"] = memory()
    checksum = hashlib.sha256()
    painted = 0
    for y in range(0, 4096, 256):
        block = snap.read((0, y, 4096, y + 256))
        assert block[:, :, 3].max() <= 156
        painted += int(np.count_nonzero(block[:, :, 3]))
        checksum.update(block)
    assert painted > 1_000_000
    row.update(painted_pixels=painted, hash=checksum.hexdigest())
    return row


def crown():
    row = {}
    c = Canvas(900, 680)
    c.gradient((0, 0), (500, 620), "#69aed9", "#fff0b5")
    background = c.active
    c.layer("Trunk")
    c.stroke([(468, 640), (430, 462), (465, 225)], "#622f25", 48, pressure=[1, 0.8, 0.4])
    trunk = c.active
    rng = np.random.default_rng(22)
    x = rng.normal((448, 220), (92, 48), (3000, 2)).clip((60, 60), (845, 435))
    pts = np.stack([x, x + np.array((12, -8))], axis=1)
    lower = [digest(c.read(layer=k)) for k in (background, trunk)]
    colors = timed(row, "sample_ms", c.sample_many, x).copy()
    colors[:, 0] //= 2
    colors[:, 2] //= 4
    c.layer("Crown")
    with c.batch("dense") as b:
        c.strokes(pts, colors, 23, brush="filbert")
    a = c.stroke([(405, 201)], "yellow", 15)
    z = c.stroke([(423, 203)], "white", 7)
    timed(row, "dense_ms", c.snapshot)
    c.render_stats(reset=True)
    start = perf_counter()
    with c.batch("thin", replace=b.id):
        c.strokes(pts[:2000], colors[:2000], 19, brush="filbert")
    row["replace_record_ms"] = round(1000 * (perf_counter() - start), 3)
    final = timed(row, "replace_render_ms", c.snapshot)
    row["native_paint_calls"] = c.render_stats()["paint_calls"]
    row["marks"] = len(c.operations())
    assert row["marks"] == 2002 and [o["id"] for o in c.operations()[-2:]] == [a, z]
    row["altered_lower_layers"] = sum(
        digest(c.read(layer=k)) != old for k, old in zip((background, trunk), lower)
    )
    assert row["altered_lower_layers"] == 0
    row["hash"] = digest(final.read())
    with tempfile.TemporaryDirectory() as folder:
        dest = Path(folder) / "tree.impasto"
        c.undo()
        timed(row, "save_ms", c.save, dest)
        other = timed(row, "reopen_ms", Canvas.open, dest)
        assert len(other.operations()) == 3002
        other.redo()
        assert digest(other.read()) == row["hash"]
        timed(row, "png_ms", other.export, Path(folder) / "tree.png")
    return row


CASES = {
    "1k": lambda: scale(1000),
    "10k": lambda: scale(10000),
    "100k": lambda: scale(100000),
    "selected": selected,
    "detail": detail,
    "overpaint-100k": overpaint_limit,
    "trial": trial,
    "feedback": feedback,
    "feedback-10k": lambda: feedback(10000),
    "crown": crown,
    "wide-brush": wide_brush,
    "4k-serial": lambda: large(4096, 128, False, True),
    "4k-parallel": lambda: large(4096, 128, True, True),
    "8k-sparse": lambda: large(8192, 128, True),
    "8k-full": lambda: large(8192, 128, True, True),
}
for t in (64, 128, 256):
    CASES[f"tile-{t}"] = lambda t=t: large(4096, t, True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--worker", choices=CASES)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--output", type=Path, default=Path(".artifacts/benchmarks/bench.json"))
    parser.add_argument("--cases", nargs="+", choices=CASES, default=list(CASES))
    args = parser.parse_args()
    if args.worker:
        demo = Canvas(320, 320)
        demo.fill("white")
        demo.strokes(paths(36, 300), "navy", 5)
        demo.read()
        del demo
        result = CASES[args.worker]()
        result["peak_mib"] = memory()
        print(json.dumps(result))
        return
    out = {
        "cpu": cpu(),
        "logical_cpus": os.cpu_count(),
        "system": platform.platform(),
        "python": platform.python_version(),
        "rayon_threads": os.environ.get("RAYON_NUM_THREADS", "default"),
        "sqlite": sqlite3.sqlite_version,
        "numpy": np.__version__,
        "impasto": impasto.__version__,
        "rounds": args.rounds,
        "runs": {},
        "medians": {},
    }
    args.output.parent.mkdir(exist_ok=True, parents=True)
    for name in args.cases:
        rows = []
        for _ in range(args.rounds):
            result = subprocess.check_output(
                [sys.executable, __file__, "--worker", name], text=True
            )
            rows.append(json.loads(result))
        out["runs"][name] = rows
        for key in rows[0]:
            if key.endswith("hash"):
                assert len({r[key] for r in rows}) == 1
        med = {k: statistics.median(r[k] for r in rows) for k in rows[0] if not k.endswith("hash")}
        out["medians"][name] = med
        print(name, med, flush=True)
        args.output.write_text(json.dumps(out, indent=2), encoding="utf-8")
    for names in (("4k-serial", "4k-parallel"), ("tile-64", "tile-128", "tile-256")):
        for key in ("hash", "far_hash"):
            assert len({out["runs"][n][0][key] for n in names if n in out["runs"]}) <= 1


if __name__ == "__main__":
    main()
