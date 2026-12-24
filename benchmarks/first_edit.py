"""Compare two SDK builds on identical, isolated cold and repeated requests.

Example: python benchmarks/first_edit.py old/python new/python art.photomind
         --modes local middle full --rounds 4 --out samples.jsonl

Both Python package roots must include their compiled native extension.
No desktop, live session, or model is required. Timings exclude interpreter
startup, file copying, digest checks and image comparison.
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
from time import perf_counter_ns, process_time_ns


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


def worker(library, source, mode, repeat, budget, threads):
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
        data["available"] = psutil.virtual_memory().available
        if mode == "full":
            sys.path.insert(0, str(Path(__file__).parent))
            from layer_repair import cold

            data["cold"] = cold(path, budget, threads)
        else:
            data.update(trial(path, mode, repeat))
        if sha(path.read_bytes()) != data["input"]:
            raise ValueError("a preview changed its input")
    print(json.dumps(data))


def signature(row):
    if "cold" in row:
        return row["input"], row["cold"]["pixels"]
    return row["input"], [(r["pixels"], r["changes"], r["size"]) for r in row["samples"]]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path)
    parser.add_argument("projects", type=Path, nargs="+")
    parser.add_argument("--rounds", type=int, default=4)
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument(
        "--threads",
        default="8",
        help="Rayon pool size, auto for runtime defaults, or 0 for a serial full render",
    )
    parser.add_argument("--budget", type=int, default=512, help="full render cache in MiB")
    parser.add_argument(
        "--modes",
        nargs="+",
        default=["local", "middle", "full"],
        choices=["local", "middle", "switch", "overview", "cross", "full"],
    )
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if min(args.rounds, args.repeat) < 1 or args.budget < 0:
        parser.error("require positive counts and a nonnegative budget")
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
                        ]
                        row = json.loads(subprocess.check_output(command, env=env))
                        row.update(stage=stage, case=j, mode=mode, run=n, threads=args.threads)
                        print(json.dumps(row), file=output, flush=True)
                        key = signature(row)
                        if checks.setdefault((j, mode), key) != key:
                            raise ValueError(f"output mismatch in case {j} {mode} run {n}")
                        elapsed = (
                            row["cold"]["open_ms"] + row["cold"]["render_ms"]
                            if mode == "full"
                            else row["samples"][0]["ms"]
                        )
                        print(n, j, mode, stage, round(elapsed), flush=True)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        worker(*sys.argv[2:5], *map(int, sys.argv[5:]))
    else:
        main()
