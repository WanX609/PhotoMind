"""Compare two SDK builds on identical, isolated cold and repeated requests.

Example: python benchmarks/first_edit.py old/python new/python art.photomind
         --modes local middle full --rounds 4 --out samples.jsonl

Both Python package roots must include their compiled native extension.
The editor and cancel modes also require desktop/ beside each python/ tree.
They open a Studio session without a browser, building tracks from scratch.
Cancel requires a project large enough for native replay recording.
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


def sha(data):
    return hashlib.sha256(data).hexdigest()


def trial(path, mode, repeat):
    from io import BytesIO

    import psutil
    from impasto.bridge import Workspace
    from PIL import Image

    proc = psutil.Process()
    ws = Workspace(path.parent, resident=True)
    start = perf_counter_ns()
    info = ws.info(path.name, brief=True)
    info_ms = (perf_counter_ns() - start) / 1e6
    w, h = info["size"]
    layers = info["layers"]
    x, y = w // 2, h // 2
    radius = min(128, x, y)
    rect = (x - radius, y - radius, x + radius, y + radius)
    samples = []
    for i in range(repeat):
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
        t, cpu = perf_counter_ns(), process_time_ns()
        meta, png = ws.preview_edit(
            path.name,
            info["revision"],
            {"try": [mark]},
            box=None if mode == "overview" else rect,
            size=384,
        )
        ws.release_covered()
        elapsed, cycles = perf_counter_ns() - t, process_time_ns() - cpu
        usage = proc.memory_full_info()
        with Image.open(BytesIO(png)) as image:
            digest = sha(image.convert("RGBA").tobytes())
        samples.append(
            {
                "ms": elapsed / 1e6,
                "cpu_ms": cycles / 1e6,
                "rss": usage.rss,
                "private": getattr(usage, "private", None),
                "uss": getattr(usage, "uss", None),
                "peak": getattr(usage, "peak_wset", None),
                "pixels": digest,
                "changes": meta["changes"],
                "size": meta["frame"]["size"],
                "stats": ws._proposal.doc.render_stats(),
            }
        )
    return {"info_ms": info_ms, "samples": samples}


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
        elif mode in ("editor", "cancel"):
            data[mode] = editor(path, Path(library).resolve().parent, cancel=mode == "cancel")
        else:
            data.update(trial(path, mode, repeat))
        if sha(path.read_bytes()) != data["input"]:
            raise ValueError("a preview changed its input")
    print(json.dumps(data))


def signature(row):
    if "cold" in row:
        return row["input"], row["cold"]["pixels"]
    if "cancel" in row:
        return row["input"], row["cancel"]["size"], row["cancel"]["pixels"]
    if "editor" in row:
        edit = row["editor"]
        fields = ("index", "size", "focus", "label", "pixels")
        frames = [tuple(f[k] for k in fields) for f in edit["frames"]]
        return (
            row["input"],
            [edit[k] for k in ("size", "pixels", "icons", "tracks", "count", "timeline")],
            frames,
        )
    return row["input"], [(r["pixels"], r["changes"], r["size"]) for r in row["samples"]]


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
        help="Rayon pool size, auto for runtime defaults, or 0 for a serial full render",
    )
    parser.add_argument("--budget", type=int, default=512, help="full render cache in MiB")
    parser.add_argument(
        "--min-free-mib", type=int, default=0, help="wait up to 5 min before timing"
    )
    parser.add_argument(
        "--modes",
        nargs="+",
        default=["local", "middle", "full"],
        choices=["local", "middle", "switch", "overview", "cross", "full", "editor", "cancel"],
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
        if not args.threads and args.modes != ["full"]:
            parser.error("serial comparison requires --modes full")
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
                        key = signature(row)
                        if checks.setdefault((j, mode), key) != key:
                            raise ValueError(f"output mismatch in case {j} {mode} run {n}")
                        if mode == "full":
                            elapsed = row["cold"]["open_ms"] + row["cold"]["render_ms"]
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
