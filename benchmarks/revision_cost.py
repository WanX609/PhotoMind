"""Repeat a saved lighting switch after independent painting.

Run each comparison in a fresh process. Use --cycles 5 to also measure
what remains between documents in one long-lived headless client.
"""

from __future__ import annotations

import argparse
import gc
import hashlib
import json
import os
import platform
import sqlite3
import statistics
import tempfile
from pathlib import Path
from time import perf_counter

import numpy as np
import psutil
from impasto import Canvas

HOME = Path(__file__).resolve().parents[1] / ".artifacts/studies/native-loop"
MIB = 1024**2


def memory():
    info = psutil.Process().memory_info()
    result = {"working_mib": round(info.rss / MIB, 1)}
    if hasattr(info, "peak_wset"):
        result["peak_working_mib"] = round(info.peak_wset / MIB, 1)
    if hasattr(info, "private"):
        result["private_mib"] = round(info.private / MIB, 1)
    return result


def checksum(c):
    return hashlib.sha256(c.read()).hexdigest()


def run(folder, marks, steps, switch_every, *, tile_size=128):
    work = folder / "work.impasto"
    trials = folder / "choices.impasto"
    result = {
        "system": platform.system(),
        "python": platform.python_version(),
        "rayon_threads": os.getenv("RAYON_NUM_THREADS"),
        "marks": marks,
        "steps": steps,
        "switch_every": switch_every,
        "canvas": [2048, 1536],
        "tile_size": tile_size,
    }
    samples = {}

    def measure(name, fn, *args, **kwargs):
        start = perf_counter()
        value = fn(*args, **kwargs)
        samples.setdefault(name, []).append(round(1000 * (perf_counter() - start), 3))
        return value

    def setup():
        c = Canvas(*result["canvas"], tile_size=tile_size)
        rng = np.random.default_rng(731)
        starts = rng.uniform((20, 20), (2028, 1516), (marks, 2))
        ends = starts + rng.uniform(-15, 15, (marks, 2))
        with c.edit("Base"):
            c.gradient((0, 0), (0, 1536), "#142842", "#829fb9")
            c.layer("Field")
            c.strokes(np.stack([starts, ends], axis=1), "#afc4ce", 3, seed=531)
            c.layer("Lamps")
            lights = [c.ellipse(x, 820, 34, 36, "#98bec4") for x in (456, 1680)]
            c.layer("Reflection")
            for x in (456, 1680):
                lights.append(c.stroke([(x, 875), (x - 12, 972)], "#98bec4", 8))
        return c, lights

    c, lights = measure("record", setup)
    measure("render_base", c.snapshot)
    measure("save_initial", c.save, work)
    result["initial_bytes"] = work.stat().st_size
    result["memory_base"] = memory()
    before = c.version
    palette = {"a": "#ffbd63", "b": "#83dffc", "c": "#f896ad"}
    choices = {k: (lambda d, col=v: d.update(lights, color=col)) for k, v in palette.items()}
    measure("make_choices_and_save", c.try_edit, choices, keep=trials, size=320)
    assert before == c.version
    result["trial_bytes"] = trials.stat().st_size
    measure("adopt_file", c.accept, trials, choice="a")
    assert c.sample(456, 820)[:3] == (255, 189, 99)
    c.layer("New paint")
    measure("save_after_adoption", c.save, work)
    previous = "a"
    witnesses = []
    marks_on_top = []
    for i in range(1, steps + 1):
        v = c.version
        if i % switch_every == 0:
            old = checksum(c)
            choice = {"a": "b", "b": "c", "c": "a"}[previous]
            measure("switch_file", c.accept, trials, choice=choice, replace=previous)
            for key in lights:
                assert bytes(c.inspect(key)["color"][:3]).hex() == palette[choice][1:]
            assert all(c.inspect(k) == data for k, data in marks_on_top)
            previous = choice
            witnesses.append((v, old, c.version, checksum(c)))
            assert old != witnesses[-1][3]
        else:
            x, y = 150 + (i * 29 % 1730), 1230 + i % 10 * 18
            ref = measure("new_stroke", c.stroke, [(x, y), (x + 9, y - 7)], "#fff5dd", 6, seed=i)
            marks_on_top.append((ref, c.inspect(ref)))
        measure("review_changes", c.look, since=v, size=288)
        measure("save_incremental", c.save, work)
    result["final_bytes"] = work.stat().st_size
    result["history"] = len(c.history())
    assert len(marks_on_top) == steps - len(witnesses)
    result["memory_painted"] = memory()
    final_hash = checksum(c)
    del c
    gc.collect()
    result["memory_released"] = memory()
    doc = measure("reopen", Canvas.open, work)
    measure("first_reopened_frame", doc.snapshot)
    result["memory_reopened"] = memory()
    assert checksum(doc) == final_hash and result["history"] == len(doc.history())
    assert all(doc.inspect(k) == data for k, data in marks_on_top)
    for prior, old, change, new in reversed(witnesses):
        while doc.version != change:
            doc.undo()
        assert checksum(doc) == new
        assert doc.undo() == prior and checksum(doc) == old
        assert doc.redo() == change and checksum(doc) == new
        doc.undo()
    for _ in range(steps):
        if doc.version == witnesses[-1][2]:
            break
        doc.redo()
    assert checksum(doc) == final_hash
    with sqlite3.connect(work.as_uri() + "?mode=ro", uri=True) as db:
        result["objects"] = dict(db.execute("SELECT kind, count(*) FROM objects GROUP BY kind"))
    db.close()
    result.update(
        rgba_sha256=final_hash,
        preserved_edits=len(marks_on_top),
        undo_redo_checked=len(witnesses),
        median_ms={k: round(statistics.median(v), 3) for k, v in samples.items()},
        samples_ms=samples,
        memory_end=memory(),
    )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--marks", type=int, default=100_000)
    parser.add_argument("--steps", type=int, default=48)
    parser.add_argument("--switch-every", type=int, default=8)
    parser.add_argument("--cycles", type=int, default=1)
    parser.add_argument("--tile-size", type=int, choices=[2**i for i in range(4, 11)], default=128)
    parser.add_argument("--output", type=Path, default=HOME / "cost.json")
    args = parser.parse_args()
    if (
        args.marks < 1
        or args.steps < args.switch_every
        or args.switch_every < 2
        or args.steps % args.switch_every
    ):
        parser.error("use positive marks, switch-every >=2 and a positive multiple of it as steps")
    if args.cycles < 1:
        parser.error("cycles must be positive")
    args.output.parent.mkdir(exist_ok=True, parents=True)
    runs = []
    for _ in range(args.cycles):
        with tempfile.TemporaryDirectory(dir=args.output.parent.resolve()) as tmp:
            result = run(
                Path(tmp), args.marks, args.steps, args.switch_every, tile_size=args.tile_size
            )
        gc.collect()
        result["post_cycle"] = memory()
        if runs:
            for key in ("rgba_sha256", "history", "preserved_edits", "undo_redo_checked"):
                assert result[key] == runs[0][key], key
        print({k: v for k, v in result.items() if k != "samples_ms"}, flush=True)
        if args.cycles > 1:
            # Avoid retaining the full timing trace in the process under test.
            result.pop("samples_ms")
        runs.append(result)
    payload = runs[0] if args.cycles == 1 else {"cycles": runs}
    args.output.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
