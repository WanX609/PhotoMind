"""Compare two SDK builds on identical, isolated cold and repeated requests.

Example: python benchmarks/first_edit.py old/python new/python art.photomind
         --modes local middle full --rounds 4 --out samples.jsonl

Both Python package roots must include their compiled native extension.
The editor and cancel modes also require desktop/ beside each python/ tree.
They open a Studio session without a browser, building tracks from scratch.
Cancel requires a project large enough for native replay recording.
Preview measures one resident wire client's full view and optional repeats
after reading the brief. It does not start the MCP transport or modify a draft.
Reuse checks a crop before viewing an edit in full. Direct skips that crop.
Retarget changes layer selection, label and locks without changing any pixels.
All three need a visible, unlocked top-level paint layer and never save changes.
Check comparable frames across modes as well as builds. Report whether the
two roles refer to different layers and whether activating the middle one
changes the selection. An opaque upper layer can hide a legitimate edit.
Timings exclude interpreter startup, copying and checksums.
"""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from time import monotonic, perf_counter_ns, process_time_ns, sleep

RENDER_MODES = ("reuse", "direct", "retarget")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def trial(path, mode, repeat):
    from io import BytesIO

    import psutil
    from impasto.bridge import Workspace
    from PIL import Image

    proc = psutil.Process()
    preview = mode == "preview"
    options = {"_compact_feedback": True} if preview else {}
    ws = Workspace(path.parent, resident=True, **options)
    start = perf_counter_ns()
    info = ws.info(path.name, brief=True)
    info_ms = (perf_counter_ns() - start) / 1e6
    w, h = info["size"]
    layers = info["layers"]
    x, y = w // 2, h // 2
    radius = min(128, x, y)
    rect = (x - radius, y - radius, x + radius, y + radius)

    def candidate(i):
        middle = mode == "middle" or (mode == "switch" and i % 2)
        target = len(layers) // 2 if middle else -1
        mark = {
            "op": "stroke",
            "layer": layers[target]["id"],
            "path": [[x, y], [x + radius // 2, y + radius // 3]],
            "brush": "wet_oil" if middle else "round",
            "color": [251, 41, (23 + i) % 256],
            "size": 27,
            "seed": 55,
        }
        if mode == "cross":
            mark["path"][1][0] = x + radius + 25
        return {"try": [mark]}

    samples = []
    for i in range(repeat):
        actions = None if preview else candidate(i)
        t, cpu = perf_counter_ns(), process_time_ns()
        if preview:
            meta, png = ws.preview(path.name, size=384)
        else:
            meta, png = ws.preview_edit(
                path.name,
                info["revision"],
                actions,
                box=None if mode == "overview" else rect,
                size=384,
            )
        ws.release_covered()
        elapsed, cycles = perf_counter_ns() - t, process_time_ns() - cpu
        usage = proc.memory_full_info()
        with Image.open(BytesIO(png)) as image:
            digest = sha(image.convert("RGBA").tobytes())
        if preview:
            renderer = ws._cache._renderer
            # An oversized or empty graph can opt out of resident reuse.
            stats = (
                None
                if renderer is None
                else dict(renderer.stats, cached_bytes=renderer.cached_bytes)
            )
        else:
            stats = ws._proposal.doc.render_stats()
        samples.append(
            {
                "ms": elapsed / 1e6,
                "cpu_ms": cycles / 1e6,
                "rss": usage.rss,
                "private": getattr(usage, "private", None),
                "uss": getattr(usage, "uss", None),
                "peak": getattr(usage, "peak_wset", None),
                "pixels": digest,
                "changes": None if preview else meta["changes"],
                "size": meta["frame"]["size"],
                "stats": stats,
            }
        )
    return {"info_ms": info_ms, "samples": samples}


def reuse(path, budget, threads, *, mode="reuse"):
    """Separate the cost of keeping a layer from its value on the next request."""
    import psutil
    from impasto import Canvas
    from layer_repair import digest

    doc = Canvas.open(path, cache_mb=budget, parallel=bool(threads))
    layers = [doc._state.nodes[k] for k in doc._state.roots]
    targets = [
        layer.id
        for layer in layers
        if layer.visible and not layer.locked and layer.children is None and not layer.adjustment
    ]
    if not targets:
        raise ValueError("no visible, editable top-level paint layer")
    renderer = doc._renderer
    proc = psutil.Process()
    w, h = doc.size
    x, y = w // 2, h // 2
    box = max(0, x - 128), max(0, y - 128), min(w, x + 128), min(h, y + 128)
    frames = {}

    def observe(name, region=None):
        renderer.reset_stats()
        cpu, start = process_time_ns(), perf_counter_ns()
        image = renderer.draw(doc._state, committed=True, window=region)
        ms = (perf_counter_ns() - start) / 1e6
        cost = (process_time_ns() - cpu) / 1e6
        mem = proc.memory_info()
        if renderer.cached_bytes > renderer.budget:
            raise ValueError("retained surfaces exceed the requested budget")
        pixels = sha(image.read(box, True, False))
        frames[name] = {
            "ms": ms,
            "cpu_ms": cost,
            "rss": mem.rss,
            "peak": getattr(mem, "peak_wset", None),
            "cached": renderer.cached_bytes,
            "layers": len(renderer.cache),
            "stats": renderer.stats.copy(),
            "pixels": pixels if region else digest(image, w, h),
        }
        return pixels

    observe("cold")
    observe("repeat")
    target = targets[len(targets) // 2]
    roles = {
        "editable_layers": len(targets),
        "separate_layers": targets[-1] != target,
        "activation_changes_layer": doc._state.active != target,
    }
    if mode == "retarget":
        doc.activate(target)
        observe("active")
        doc.configure(target, name="New layer name")
        observe("label")
        doc.configure(target, locked=True)
        observe("lock")
        doc.configure(target, locked=False)
        observe("unlock")
        doc.configure(target, alpha_lock=not doc._state.nodes[target].alpha_lock)
        observe("alpha")
        doc.undo()
        observe("undo")
        if any(f["pixels"] != frames["cold"]["pixels"] for f in frames.values()):
            raise ValueError("a layer setting changed previously painted pixels")
        return {"frames": frames, "budget_mib": budget, **roles}

    crop_first = mode == "reuse"
    for name, layer, brush in [
        ("top", targets[-1], "round"),
        ("middle", target, "wet_oil"),
    ]:
        doc.stroke([(x, y), (x + 64, y + 42)], "#fb2917", 27, seed=55, brush=brush, layer=layer)
        local = observe(name + "_crop", box) if crop_first else None
        whole = observe(name)
        if crop_first and whole != local:
            raise ValueError(f"{name} edit differs between region and full drawing")
        doc.undo()
        observe(name + "_undo")
    if any(
        frames[k]["pixels"] != frames["cold"]["pixels"]
        for k in ("repeat", "top_undo", "middle_undo")
    ):
        raise ValueError("repeat or undo differs from original")
    return {"frames": frames, "budget_mib": budget, **roles}


def cancel_open(app, path):
    """Signal the main thread on first recording, close and reuse the key."""
    from concurrent.futures import CancelledError
    from threading import Event, Lock
    from unittest.mock import patch

    from impasto.render import Renderer

    ready, settled = Event(), Event()
    guard = Lock()
    triggered = released = None
    paint = Renderer._paint_run

    def observe(renderer, *args, **kwargs):
        nonlocal triggered
        if kwargs.get("trace") is not None and not ready.is_set():
            with guard:
                if triggered is None:
                    triggered = perf_counter_ns()
                    ready.set()
        return paint(renderer, *args, **kwargs)

    def completed(_):
        # Stamp on completion, independently of reopening and caller scheduling.
        nonlocal released
        released = perf_counter_ns()
        settled.set()
        ready.set()  # Opens without replay data must also wake the benchmark.

    with patch.object(Renderer, "_paint_run", observe):
        app.request("openStart", 1, path=path)
        old = app.opening[1].future
        old.add_done_callback(completed)
        if not ready.wait(300) or triggered is None or old.done():
            old.result(timeout=0)
            raise ValueError("no active recording to interrupt in this document")
        start = perf_counter_ns()
        app.request("close", 1)
        closed = perf_counter_ns()
        app.request("openStart", 1, path=path)
        new = app.opening[1].future
        try:
            old.result(timeout=300)
        except CancelledError:
            # A result waiter can wake before the done callbacks run.
            if not settled.wait(30) or released < start:
                raise RuntimeError("missing completion after cancellation") from None
        else:
            raise ValueError("background open completed despite cancellation")
        if app.opening[1].future is not new or 1 in app.sessions:
            raise ValueError("stale session published")
        session, _ = new.result(timeout=300)
        result = app.request("openPoll", 1)
        done = perf_counter_ns()
        if app.sessions[1] is not session:
            raise ValueError("wrong owner after reopening")
    return {
        "trigger_to_close_ms": (start - triggered) / 1e6,
        "ms": (released - start) / 1e6,
        "close_ms": (closed - start) / 1e6,
        "through_reopen_ms": (done - start) / 1e6,
        "size": result["image"].size,
        "pixels": sha(result["image"].tobytes()),
    }


def editor(path, tree, *, cancel=False):
    """Measure the editor's cold open and seek costs independently."""
    sys.path.insert(1, str(tree))
    import psutil

    from desktop import engine

    if not Path(engine.__file__).resolve().is_relative_to(tree):
        raise ValueError("wrong desktop engine")
    app = engine.Studio(path.parent)
    proc = psutil.Process()
    try:
        if cancel:
            return cancel_open(app, path)
        start, cpu = perf_counter_ns(), process_time_ns()
        app.request("openStart", 1, path=path)
        app.opening[1].future.result(timeout=300)
        result = app.request("openPoll", 1)
        elapsed, used = perf_counter_ns() - start, process_time_ns() - cpu
        mem = proc.memory_full_info()
        session = app.sessions[1]
        views = session.views
        # Keep handles only. Serializing tracks can touch hundreds of MiB,
        # changing the working set just before the first seek.
        tracks = dict(views.tracks) if views else {}
        images = []
        row = {
            "ms": elapsed / 1e6,
            "cpu_ms": used / 1e6,
            "rss": mem.rss,
            "peak": getattr(mem, "peak_wset", None),
            "private": getattr(mem, "private", None),
            "size": result["image"].size,
            "bytes": views.used if views else 0,
            "frames": [],
        }
        base = {"base": session.doc.version}
        start = perf_counter_ns()
        info = app.request("timeline", 1, base)
        n = info["count"]
        row.update(count=n, index_ms=(perf_counter_ns() - start) / 1e6)
        for index in (n // 2, min(n, n // 2 + 16), n // 4):
            start = perf_counter_ns()
            frame = app.request("frame", 1, dict(base, index=index, viewport=True))
            row["frames"].append(
                {
                    "ms": (perf_counter_ns() - start) / 1e6,
                    "index": index,
                    "focus": frame["focus"],
                    "size": frame["image"].size,
                    "label": frame["label"],
                }
            )
            images.append(frame["image"])
        row["pixels"] = sha(result["image"].tobytes())
        row["icons"] = [sha(layer.get("thumb", "").encode()) for layer in result["layers"]]
        row["tracks"] = {k: sha(v.store()) for k, v in tracks.items()}
        row["timeline"] = sha(json.dumps(info, sort_keys=True).encode())
        for record, image in zip(row["frames"], images, strict=True):
            record["pixels"] = sha(image.tobytes())
        return row
    finally:
        app.loader.shutdown()


def worker(library, source, mode, repeat, budget, threads, min_free):
    sys.path.insert(0, library)
    import psutil
    from impasto import _native

    if not Path(_native.__file__).resolve().is_relative_to(Path(library).resolve()):
        raise ValueError("wrong native extension")
    data = {"native": sha(Path(_native.__file__).read_bytes())}
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "source.photomind"
        shutil.copyfile(source, path)
        data["input"] = sha(path.read_bytes())
        begin = monotonic()
        while (available := psutil.virtual_memory().available) < min_free * 1024**2:
            if monotonic() - begin > 300:
                raise RuntimeError("insufficient available memory for comparison")
            sleep(2)
        data.update(available=available, waited_s=monotonic() - begin)
        if mode == "full":
            sys.path.insert(0, str(Path(__file__).parent))
            from layer_repair import cold

            data["cold"] = cold(path, budget, threads)
        elif mode in RENDER_MODES:
            sys.path.insert(0, str(Path(__file__).parent))
            data["reuse"] = reuse(path, budget, threads, mode=mode)
        elif mode in ("editor", "cancel"):
            data[mode] = editor(path, Path(library).resolve().parent, cancel=mode == "cancel")
        else:
            data.update(trial(path, mode, repeat))
        if sha(path.read_bytes()) != data["input"]:
            raise ValueError("a preview changed its input")
    print(json.dumps(data))


def signature(row):
    """Name comparable outputs across workloads, keeping unlike pixel formats apart."""
    result = {"input": row["input"]}
    if "cold" in row:
        result["linear.cold"] = row["cold"]["pixels"]
    elif "reuse" in row:
        block = row["reuse"]
        result["target"] = tuple(
            block.get(k) for k in ("editable_layers", "separate_layers", "activation_changes_layer")
        )
        for name, frame in block["frames"].items():
            result[f"linear.{name}"] = frame["pixels"]
    elif "editor" in row or "cancel" in row:
        edit = row.get("editor") or row["cancel"]
        result["display"] = edit["size"], edit["pixels"]
        if "editor" in row:
            result["recording"] = [edit[k] for k in ("icons", "tracks", "count", "timeline")]
            fields = ("index", "size", "focus", "label", "pixels")
            result["seeks"] = [tuple(f[k] for k in fields) for f in edit["frames"]]
    else:
        proofs = [(r["pixels"], r["changes"], r["size"]) for r in row["samples"]]
        if row.get("mode") == "preview" and not all(p == proofs[0] for p in proofs):
            raise ValueError("repeated preview changed without an edit")
        result[row.get("mode", "trial")] = proofs
    return result


def verify(checks, row):
    case = row["case"]
    for key, value in signature(row).items():
        if checks.setdefault((case, key), value) != value:
            raise ValueError(
                f"output mismatch at {key} in case {case} {row['mode']} run {row['run']}"
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path)
    parser.add_argument("projects", type=Path, nargs="+")
    parser.add_argument("--rounds", type=int, default=4)
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument(
        "--timeout", type=int, default=1200, help="wall time limit in seconds per worker"
    )
    parser.add_argument(
        "--threads",
        default="8",
        help="Rayon pool size, auto for runtime defaults, or 0 for serial full and layer tests",
    )
    parser.add_argument("--budget", type=int, default=512, help="full render cache in MiB")
    parser.add_argument(
        "--min-free-mib", type=int, default=0, help="wait up to 5 min before timing"
    )
    parser.add_argument(
        "--modes",
        nargs="+",
        default=["local", "middle", "full"],
        choices=[
            "local",
            "middle",
            "switch",
            "overview",
            "preview",
            "cross",
            "full",
            *RENDER_MODES,
            "editor",
            "cancel",
        ],
    )
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if min(args.rounds, args.repeat, args.timeout) < 1 or min(args.budget, args.min_free_mib) < 0:
        parser.error("require positive counts and nonnegative memory settings")
    env = dict(
        os.environ,
        IMPASTO_LIVE="0",
        OPENBLAS_NUM_THREADS="1",
        OMP_NUM_THREADS="1",
    )
    if args.threads == "auto":
        env.pop("RAYON_NUM_THREADS", None)
    else:
        if not args.threads.isdecimal():
            parser.error("expected a thread count or auto")
        args.threads = int(args.threads)
        if not args.threads and set(args.modes) - {"full", *RENDER_MODES}:
            parser.error("serial comparison requires full, reuse, direct or retarget mode")
        env["RAYON_NUM_THREADS"] = str(max(1, args.threads))
    checks = {}
    with args.out.open("x", encoding="utf8") as output:
        for n in range(args.rounds):
            for j, path in enumerate(args.projects):
                for mode in args.modes:
                    order = [("old", args.old), ("new", args.new)]
                    if (n + j * 2) % 4 in (1, 2):
                        order.reverse()
                    for stage, library in order:
                        command = [
                            sys.executable,
                            "-I",
                            "-B",
                            "-X",
                            "utf8",
                            __file__,
                            "--worker",
                            str(library.resolve()),
                            str(path.resolve()),
                            mode,
                            str(args.repeat),
                            str(args.budget),
                            str(int(bool(args.threads))),
                            str(args.min_free_mib),
                        ]
                        sample = {
                            "stage": stage,
                            "case": j,
                            "mode": mode,
                            "run": n,
                            "threads": args.threads,
                        }
                        try:
                            row = json.loads(
                                subprocess.check_output(command, env=env, timeout=args.timeout)
                            )
                            if not isinstance(row, dict):
                                raise TypeError("worker did not return an object")
                        except (
                            subprocess.CalledProcessError,
                            subprocess.TimeoutExpired,
                            OSError,
                            ValueError,
                            TypeError,
                        ) as exc:
                            # Keep the failed position in the dataset, without
                            # copying local paths or worker diagnostics into it.
                            failure = dict(sample, error=type(exc).__name__)
                            if isinstance(exc, subprocess.CalledProcessError):
                                failure["exit_code"] = exc.returncode
                            print(json.dumps(failure), file=output, flush=True)
                            raise
                        row.update(sample)
                        print(json.dumps(row), file=output, flush=True)
                        verify(checks, row)
                        if mode == "full":
                            elapsed = row["cold"]["open_ms"] + row["cold"]["render_ms"]
                        elif "reuse" in row:
                            elapsed = sum(f["ms"] for f in row["reuse"]["frames"].values())
                        elif mode in ("editor", "cancel"):
                            elapsed = row[mode]["ms"]
                        else:
                            elapsed = row["samples"][0]["ms"]
                        print(n, j, mode, stage, round(elapsed), flush=True)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        worker(*sys.argv[2:5], *map(int, sys.argv[5:]))
    else:
        main()
