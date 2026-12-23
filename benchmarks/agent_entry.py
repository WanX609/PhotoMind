"""Compare cold CLI discovery, project queries and the first mark in fresh interpreters.

python benchmarks/agent_entry.py --baseline OLD/python --output entry.json SCENE
Use two release builds with matching native extensions and the dev dependencies.
Reads a closed project through a private copy. No desktop, model or network.
"""

import argparse
import asyncio
import hashlib
import json
import os
import shutil
import sys
import tempfile
from contextlib import suppress
from pathlib import Path
from time import perf_counter

import psutil

if __package__:
    from .agent_observation import checksum
else:
    from agent_observation import checksum

CASES = (
    "import",
    "--version",
    "guide --list",
    "reference index",
    "reference",
    "reference canvas",
    "reference stroke",
    "reference capabilities:mist",
    "reference techniques",
    "info --brief",
    "info",
    "tags",
    "history",
    "info --brushes --brief",
    "canvas",
)

# Import the package from exactly one build. The launcher may be a separate
# process on Windows. Keep the response producer alive until the parent has
# measured the entire tree, without adding the measurement library to it.
PROBE = r"""
import sys
sys.path.insert(0, sys.argv[1])
case, scene = sys.argv[2:]
if case == "import":
    import impasto
elif case == "canvas":
    from impasto import Canvas
    c = Canvas(48, 32)
    c.stroke([(1, 1), (19, 19)], "blue", 4, seed=47)
    sys.stdout.write(c.image().tobytes().hex())
else:
    import runpy
    sys.argv = ["impasto", *case.split()]
    if sys.argv[1] in ("info", "tags", "history"):
        sys.argv.insert(2, scene)
    try:
        runpy.run_module("impasto", run_name="__main__")
    except SystemExit as error:
        if error.code:
            raise
print("\n@@ready", len(sys.modules), flush=True)
sys.stdin.readline()
"""
PREPARE = """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import impasto
from impasto import _native
for module in (impasto, _native):
    if not Path(module.__file__).resolve().is_relative_to(sys.argv[1]):
        raise ValueError("wrong package in startup comparison")
if sys.argv[2] == "before":
    sys.exit()
from impasto import TechniqueBook
book = TechniqueBook(".")
for i in range(60):
    book.save(f"mist-{i:03d}", [{"op":"stroke","path":"@path","color":"red","size":2}],description=f"Brush {i}")
if len(book.catalog("mist", limit=100)) != 60:
    raise ValueError("missing test tools")
"""


async def finish(proc, case, timeout):
    if proc.stdin is not None:
        proc.stdin.close()
    try:
        return await asyncio.wait_for(proc.wait(), timeout)
    except asyncio.TimeoutError as error:
        # A Windows venv launcher can be waiting on an interpreter that holds
        # the output pipe. Reap that subtree before the launcher, never peers.
        children = []
        if proc.returncode is None:
            with suppress(psutil.NoSuchProcess):
                root = psutil.Process(proc.pid)
                children = root.children(recursive=True)
                for child in reversed(children):
                    with suppress(psutil.NoSuchProcess):
                        child.kill()
                root.kill()
        with suppress(asyncio.TimeoutError):
            await asyncio.wait_for(proc.wait(), 5)
        if children:
            _, live = await asyncio.to_thread(psutil.wait_procs, children, timeout=3)
            if live:
                raise RuntimeError(
                    f"{case} timed out with {len(live)} remaining processes"
                ) from error
        raise RuntimeError(f"{case} did not exit in {timeout}s") from error


async def probe(lib, case, scene, env):
    start = perf_counter()
    proc = await asyncio.create_subprocess_exec(
        sys.executable,
        "-I",
        "-B",
        "-u",
        "-X",
        "utf8",
        "-c",
        PROBE,
        lib,
        case,
        scene,
        cwd=scene.parent,
        env=env,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        limit=64 * 1024**2,
    )
    incomplete = False
    try:
        output = await asyncio.wait_for(proc.stdout.readuntil(b"\n@@ready "), 120)
        modules = int(await asyncio.wait_for(proc.stdout.readuntil(b"\n"), 10))
        ms = round((perf_counter() - start) * 1000, 3)
        root = psutil.Process(proc.pid)
        mem = [p.memory_full_info() for p in (root, *root.children(recursive=True))]
    except asyncio.IncompleteReadError:
        incomplete = True
    except asyncio.TimeoutError as error:
        raise RuntimeError(f"{case} did not produce a response") from error
    finally:
        code = await finish(proc, case, 10)
    if code or incomplete:
        raise RuntimeError(f"{case} exited with {code} without a complete result")
    raw = output.removesuffix(b"\n@@ready ").rstrip(b"\r\n")

    def total(key):
        values = [getattr(m, key, None) for m in mem]
        return None if None in values else sum(values)

    return {
        "ms": ms,
        "modules": modules,
        "private": total("private"),
        "uss": total("uss"),
        "processes": len(mem),
        "length": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
    }


async def compare(args, folder):
    source = args.project.resolve(strict=True)
    signature = checksum(source)
    scene = folder / ("scene" + source.suffix)
    shutil.copyfile(source, scene)
    if checksum(scene) != signature:
        raise ValueError("input changed while copying")
    env = dict(
        os.environ,
        IMPASTO_LIVE="0",
        PHOTOMIND_AGENT_LIBRARY="",
        IMPASTO_CONFIG_DIR=str(folder / "profile"),
        LOCALAPPDATA=str(folder / "profile"),
        OPENBLAS_NUM_THREADS="1",
        OMP_NUM_THREADS="1",
        RAYON_NUM_THREADS="8",
    )
    libs = {}
    for label, path in (("before", args.baseline), ("after", args.package)):
        libs[label] = folder / label
        shutil.copytree(
            path / "impasto",
            libs[label] / "impasto",
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pdb"),
        )
        init = await asyncio.create_subprocess_exec(
            sys.executable, "-I", "-B", "-c", PREPARE, libs[label], label, cwd=folder, env=env
        )
        code = await finish(init, f"prepare {label}", 120)
        if code:
            raise RuntimeError(f"prepare {label} exited with {code}")
    results = {case: {"before": [], "after": []} for case in CASES}
    for i in range(args.rounds):
        for j, (case, runs) in enumerate(results.items()):
            for label in reversed(libs) if (i + j) % 2 else libs:
                row = await probe(libs[label], case, scene, env)
                earlier = runs[label] if case == "--version" else runs["before"] or runs["after"]
                if earlier and row["sha256"] != earlier[0]["sha256"]:
                    raise ValueError(f"different output for {case}")
                runs[label].append(row)
        print("round", i + 1, "matched", flush=True)
    if checksum(scene) != signature or checksum(source) != signature:
        raise ValueError("input changed during measurement")
    return {
        "python": sys.version.split()[0],
        "platform": sys.platform,
        "project_sha256": signature,
        "cases": results,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--baseline", required=True, type=Path)
    parser.add_argument(
        "--package", type=Path, default=Path(__file__).resolve().parents[1] / "python"
    )
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--rounds", type=int, default=6)
    args = parser.parse_args()
    if args.rounds < 1 or args.output.exists():
        parser.error("choose a positive number of rounds and an unused output path")
    with tempfile.TemporaryDirectory(prefix="photomind-entry-") as tmp:
        report = asyncio.run(compare(args, Path(tmp).resolve()))
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)
        stream.write("\n")
