"""Time the installed CLI and stdio server on the same edit loop as a local Klad.

Run from the repo: python -m benchmarks.agent_latency --output report.json
Add --python dist/PhotoMind/runtime/python.exe and/or --klad PATH. No model or network.
Pass --baseline OLD_PYTHON to rotate the clients through each ordering position.
Calls time round trips (including PNG transport), not client-side pixel verification.
"""

import argparse
import asyncio
import base64
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path
from time import perf_counter

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from .agent_loop import BLUE, BOX, RED, REGION, digest, load_image

SIZE = (1024, 768)


def strokes(klad, count):
    for i in range(count):
        # A single isolated target plus background strokes outside the target crop.
        x, y = (24, 38) if i == 0 else (8 + 53 * i % 890, 80 + 37 * i % 670)
        path = (
            {"layer": "l1", "path": f"M{x} {y} L{x + 91} {y}", "brush": "ink"}
            if klad
            else {"path": [[x, y], [x + 91, y]]}
        )
        yield dict(op="stroke", size=8 if i == 0 else 4, color=RED, **path)


def ms(start):
    return round(1000 * (perf_counter() - start), 2)


def measure_cli(command, env, art, klad, rounds):
    results = defaultdict(list)
    for i in range(rounds):
        output = art.parent / f"render-{i}.png"
        jobs = {
            "version": ["--version"],
            "layers": ["ls", art, "--json"] if klad else ["info", art],
            "render": ["render", art, "-o", output]
            if klad
            else ["preview", art, output, "--size", str(max(SIZE))],
        }
        for name, args in jobs.items():
            start = perf_counter()
            proc = subprocess.run(
                [*command, *args], check=False, env=env, capture_output=True, timeout=120
            )
            results[name].append(ms(start))
            if proc.returncode:
                raise RuntimeError(name, proc.stderr[:500])
        assert load_image(output.read_bytes()).size == SIZE
    return summarize(results)


def summarize(rows):
    return {
        "median_ms": {k: round(statistics.median(v), 2) for k, v in rows.items()},
        "samples_ms": rows,
    }


async def session(root, name, command, options):
    root.mkdir()
    klad = name == "klad"
    art = root / ("scene.klad" if klad else "scene.impasto")
    project = {"drawing": str(art)} if klad else {"project": art.name}
    env = {
        "IMPASTO_CONFIG_DIR": str(root / "preferences"),
        "IMPASTO_LIVE": "0",
        "RAYON_NUM_THREADS": os.environ.get("RAYON_NUM_THREADS", "8"),
        "PYTHONUTF8": "1",
        "PYTHONPATH": os.environ.get("PYTHONPATH", ""),
    }
    params = StdioServerParameters(
        command=command[0], args=[*command[1:], "mcp", "--root", str(root)], env=env
    )
    report = {}
    rows = defaultdict(list)
    start = perf_counter()
    async with stdio_client(params) as pipes, ClientSession(*pipes) as client:
        await client.initialize()
        await client.list_tools()
        report["startup_ms"] = ms(start)

        async def call(tool, **args):
            result = await client.call_tool(tool, args)
            text = "".join(item.text for item in result.content if item.type == "text")
            if result.isError:
                raise ValueError(tool, text[:300])
            if result.structuredContent is not None:
                return result.structuredContent
            if any(c.type == "image" for c in result.content):
                return next(c.data for c in result.content if c.type == "image")
            return text

        async def view():
            if klad:
                return await call("look", **project, region=REGION, scale=1)
            return await call("preview", **project, box=BOX)

        def check(data):
            image = load_image(base64.b64decode(data))
            assert image.size == tuple(REGION[2:])
            return digest(image)

        actions = list(strokes(klad, options.marks))
        start = perf_counter()
        if klad:
            await call("new", **project, width=SIZE[0], height=SIZE[1])
            await call("edit", **project, ops=actions)
        else:
            await call("create", **project, width=SIZE[0], height=SIZE[1], actions=actions)
        report["create_ms"] = ms(start)
        start = perf_counter()
        data = await view()
        report["first_crop_ms"] = ms(start)
        hashes = {RED: check(data)}
        if klad:
            hit = await call(
                "run", **project, command="lasso", args=["l1", "--box", "12,25,115,33", "--json"]
            )
            if isinstance(hit, str):
                hit = json.loads(hit[hit.index("{") : hit.rindex("}") + 1])
            (address,) = hit["inside"]
        else:
            hit = await call("find", **project, box=BOX)
            (address,) = hit["ids"]
            base = hit["revision"]
        for i in range(options.rounds + 1):
            color = RED if i % 2 else BLUE
            start = perf_counter()
            if klad:
                await call("run", **project, command="set", args=[address, "color=" + color])
            else:
                update = [{"op": "update", "ids": [address], "color": color}]
                base = (await call("apply", **project, base=base, actions=update))["revision"]
            edit_ms = ms(start)
            mid = perf_counter()
            data = await view()
            total = ms(start)
            look_ms = ms(mid)
            actual = check(data)
            assert hashes.setdefault(color, actual) == actual
            assert hashes[RED] != hashes[BLUE]
            start = perf_counter()
            again = await view()
            repeat = ms(start)
            assert check(again) == actual
            if i:
                for key, value in (
                    ("edit", edit_ms),
                    ("crop", look_ms),
                    ("edit_and_crop", total),
                    ("repeat_crop", repeat),
                ):
                    rows[key].append(value)

        report["pixels"] = hashes
        report["warm"] = summarize(rows)
        if not klad and options.gallery:
            copy = root / "large.impasto"
            shutil.copyfile(options.gallery, copy)
            previous = None
            for _ in range(options.rounds + 1):
                start = perf_counter()
                frame = await call("preview", project=copy.name, box=BOX)
                elapsed = ms(start)
                if previous is None:
                    previous = check(frame)
                    report["pixels"]["gallery"] = previous
                    report["first_gallery_ms"] = elapsed
                else:
                    assert check(frame) == previous
                    rows["repeat_gallery"].append(elapsed)
            report["warm"] = summarize(rows)
    if options.cli_rounds:
        report["cli"] = measure_cli(command, os.environ | env, art, klad, options.cli_rounds)
    return report


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--python", type=Path)
    parser.add_argument("--klad", type=Path)
    parser.add_argument("--baseline", type=Path, help="prior packaged PhotoMind Python")
    parser.add_argument("--gallery", type=Path)
    parser.add_argument("--rounds", type=int, default=7)
    parser.add_argument("--marks", type=int, default=1024)
    parser.add_argument("--cli-rounds", type=int, default=3)
    options = parser.parse_args()
    if min(options.marks, options.rounds) < 1 or options.cli_rounds < 0:
        parser.error("need positive marks, rounds and nonnegative cli-rounds")

    def cli(exe):
        interpreter = (
            [str(exe.resolve(strict=True)), "-I", "-B", "-X", "utf8"] if exe else [sys.executable]
        )
        return [*interpreter, "-m", "impasto"]

    commands = {"photomind": cli(options.python)}
    if options.baseline:
        commands["baseline"] = cli(options.baseline)
    if options.klad:
        commands["klad"] = [str(options.klad.resolve(strict=True))]
    result = {
        "marks": options.marks,
        "size": SIZE,
        "rounds": options.rounds,
        "packaged": bool(options.python),
    }
    options.output.parent.mkdir(exist_ok=True, parents=True)
    order = list(commands)
    # In comparative mode, each client starts first and last once. Use new roots
    # each time and retain every sample, including process startup and handshakes.
    runs = []
    for _ in range(len(order) if options.baseline else 1):
        cycle = {}
        with tempfile.TemporaryDirectory(dir=options.output.parent) as tmp:
            for name in order:
                row = await session(Path(tmp).resolve() / name, name, commands[name], options)
                cycle[name] = row
                print(
                    name, row["warm"]["median_ms"], row.get("cli", {}).get("median_ms"), flush=True
                )
        if options.baseline:
            assert cycle["baseline"]["pixels"] == cycle["photomind"]["pixels"]
            order = order[1:] + order[:1]
        runs.append(cycle)
    if options.baseline:
        result["runs"] = runs
    else:
        result.update(runs[0])
    options.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    asyncio.run(main())
