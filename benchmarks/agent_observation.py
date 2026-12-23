"""Measure Agent operations on private copies of real, closed PhotoMind projects.

python benchmarks/agent_observation.py --baseline OLD/python --rounds 3 --output out.json FILE...
Both libraries need their matching native extension. Install the dev extra.
Each SDK/server run starts in a new process. The OS file cache is not flushed.
Add --trials 300 --interleave to alternate requests between two resident MCP
servers. Compare the unsaved edits in pairs, not their sequential setup costs.
"""

import argparse
import asyncio
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path
from time import perf_counter

HERE = Path(__file__).resolve()


def elapsed(start):
    return round((perf_counter() - start) * 1000, 2)


def encode(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode()


def checksum(path):
    with path.open("rb") as stream:
        digest = hashlib.sha256()
        for data in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(data)
        return digest.hexdigest()


def pixels(image):
    digest = hashlib.sha256(encode([image.mode, image.size]))
    digest.update(image.tobytes())
    return digest.hexdigest()


def observe(path):
    import psutil
    from impasto import Canvas

    process = psutil.Process()

    def resident():
        memory = process.memory_full_info()
        return {k: getattr(memory, k, None) for k in ("rss", "uss", "private")}

    t = perf_counter()
    doc = Canvas.open(path, cache_mb=512)
    result = {"open_ms": elapsed(t), "open_bytes": resident()}
    hashes = {}
    x, y = (side // 2 for side in doc.size)
    box = max(x - 128, 0), max(y - 128, 0), min(x + 128, doc.width), min(y + 128, doc.height)

    def render(label, *args, **kwargs):
        doc.render_stats(reset=True)
        start = perf_counter()
        image = doc.image(*args, **kwargs)
        ms = elapsed(start)
        stats = doc.render_stats()
        assert stats["cached_bytes"] <= 512 * 1024**2
        result[label] = {
            "ms": ms,
            **{k: stats[k] for k in ("operations", "full", "cached_bytes")},
        }
        hashes[label] = pixels(image)

    render("first", max_side=384)
    result["first_bytes"] = resident()
    t = perf_counter()
    ids = doc.find(box, kind="stroke", limit=4).ids
    if not ids:
        raise ValueError("this fixture needs editable strokes in the central 256px square")
    result["selected"] = len(ids)
    hashes["selection"] = hashlib.sha256(encode(ids)).hexdigest()
    with doc.edit("benchmark"):
        doc.update(list(ids), color="#e2439a")
    result["edit_ms"] = elapsed(t)
    render("crop", box)
    render("overview", max_side=384)
    result["edited_bytes"] = resident()
    doc.undo()
    render("undo", max_side=384)
    doc.redo()
    render("redo_full")
    assert hashes["first"] == hashes["undo"]
    assert hashes["overview"] == pixels(doc.image(max_side=384))
    # Outside timed operations, check all float channels at native resolution.
    hashes["edited_linear"] = hashlib.sha256(doc.read(linear=True)).hexdigest()
    doc.undo()
    hashes["original_linear"] = hashlib.sha256(doc.read(linear=True)).hexdigest()
    assert hashes["original_linear"] != hashes["edited_linear"]
    assert not any(k in sys.modules for k in ("desktop.engine", "impasto.viewer", "mcp"))
    result["hashes"] = hashes
    return result


@asynccontextmanager
async def server(library, path, env, *, edit=False, trials=0):
    import base64
    import io

    import psutil
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from PIL import Image

    script = (
        "import sys,runpy;sys.path.insert(0,sys.argv.pop(1));"
        "runpy.run_module('impasto',run_name='__main__')"
    )
    params = StdioServerParameters(
        command=sys.executable,
        args=[
            "-I",
            "-B",
            "-X",
            "utf8",
            "-c",
            script,
            str(library),
            "mcp",
            "--root",
            str(path.parent),
        ],
        cwd=path.parent,
        env=env,
    )
    result = {}
    parent = psutil.Process()
    skip = set(parent.children())

    def processes():
        # Bind to this launch. A later peer is a sibling, never our worker.
        return roots.union(*(root.children(recursive=True) for root in roots))

    def cpu():
        return sum(t.user + t.system for t in (p.cpu_times() for p in processes()))

    def resident():
        # Count the stdio subtree, not the SDK benchmark driver. A Windows
        # virtualenv launcher alone can be only a few hundred KiB.
        children = processes()
        assert children
        nodes = sorted(p.name() for p in children)
        memory = [p.memory_full_info() for p in children]
        usage = {"tree": nodes}
        for field in ("uss", "private", "peak_wset"):
            amounts = [getattr(m, field, None) for m in memory]
            usage[field] = None if None in amounts else sum(amounts)
        return usage

    t = perf_counter()
    async with stdio_client(params) as pipe, ClientSession(*pipe) as client:
        await client.initialize()
        tools = (await client.list_tools()).tools
        result["init_ms"] = elapsed(t)
        roots = set(parent.children()).difference(skip)
        if len(roots) != 1:
            raise RuntimeError("could not identify a unique MCP subprocess")
        result["tools"] = len(tools)
        schema = [t.model_dump(by_alias=True, exclude_none=True, mode="json") for t in tools]
        result["schema_bytes"] = len(encode(schema))

        async def read(label, tool, *, image=False, **args):
            initial_cpu = cpu() if label == "candidate" else None
            start = perf_counter()
            reply = await client.call_tool(tool, {"project": path.name, **args})
            ms = elapsed(start)
            cpu_ms = round((cpu() - initial_cpu) * 1000, 3) if initial_cpu is not None else None
            if reply.isError or len(reply.content) != 1 + image or reply.content[0].type != "text":
                raise ValueError(f"unexpected {label} response")
            payload = reply.content[0].text
            data = json.loads(payload)
            result[label] = {
                "ms": ms,
                "bytes": len(payload.encode()),
                **resident(),
            }
            if cpu_ms is not None:
                result[label]["cpu_ms"] = cpu_ms
            if image:
                block = reply.content[1]
                assert block.type == "image" and block.mimeType == "image/png"
                png = base64.b64decode(block.data, validate=True)
                with Image.open(io.BytesIO(png)) as view:
                    result[label].update(png_bytes=len(png), rgba=pixels(view.convert("RGBA")))
            else:
                result[label]["sha256"] = hashlib.sha256(encode(data)).hexdigest()
            return data

        brief = await read("brief", "info", brief=True)
        if edit:
            # A fresh server, so a previous baseline poll cannot warm its pixels.
            await read("preview", "preview", image=True, size=384)
            await read("repeat", "preview", image=True, size=384)
            assert result["preview"]["rgba"] == result["repeat"]["rgba"]
            w, h = brief["size"]
            x, y = w // 2, h // 2
            # The last active layer can be behind an opaque foreground.
            # Use the same visible top paint layer in both clients, and
            # still require a real pixel change after accepting the trial.
            layer = brief["layers"][-1]
            if (
                layer.get("group")
                or layer.get("adjustment")
                or layer.get("locked")
                or not layer.get("visible", True)
            ):
                raise ValueError("this fixture needs an editable top paint layer")
            action = {
                "op": "stroke",
                "layer": layer["id"],
                "path": [[x, y], [min(x + 102, w - 1), min(y + 42, h - 1)]],
                "color": "#ff0",
                "size": 31,
                "seed": 55,
            }
            trial = await read(
                "try",
                "preview",
                image=True,
                size=384,
                revision=brief["revision"],
                actions={"try": [action]},
            )
            accepted = await read(
                "accept",
                "apply",
                image=True,
                base=brief["revision"],
                actions={"accept": trial["trial"]},
                feedback="preview",
            )
            assert accepted["revision"] != brief["revision"]
            await read("saved", "preview", image=True, size=384)
            assert result["accept"]["rgba"] == result["try"]["rgba"] == result["saved"]["rgba"]
            assert result["accept"]["rgba"] != result["preview"]["rgba"]
            if trials:
                # Keep the first request sequence comparable. On the new head,
                # replace one provisional stroke repeatedly without saving.
                saved = checksum(path)
                result["trials"] = []

                async def candidate(index):
                    mark = {**action, "color": f"#{(0x374BFA + 7919 * index) % 2**24:06x}"}
                    await read(
                        "candidate",
                        "preview",
                        image=True,
                        size=384,
                        revision=accepted["revision"],
                        actions={"try": [mark]},
                    )
                    result["trials"].append(result.pop("candidate"))

                yield result, candidate
                assert (
                    len({t["rgba"] for t in result["trials"]} | {result["saved"]["rgba"]})
                    == trials + 1
                )
                assert checksum(path) == saved
                await read("untouched", "preview", image=True, size=384)
                assert result["untouched"]["rgba"] == result["saved"]["rgba"]
            else:
                yield result, None
            return
        full = await read("info", "info")
        assert full["revision"] == brief["revision"]
        assert full == await read("info_again", "info")
        result["marks"] = sum(layer["count"] for layer in full["layers"])
        result["revisions"] = full["history"]
        for name in ("same", "same_again"):
            reply = await read(name, "preview", since=brief["revision"])
            assert reply["unchanged"] and reply["revision"] == brief["revision"]
        yield result, None


async def protocol(library, path, env, *, edit=False, trials=0):
    async with server(library, path, env, edit=edit, trials=trials) as (result, candidate):
        for index in range(trials):
            await candidate(index)
    return result


async def paired_trials(libraries, order, source, env, trials):
    """Alternate AB, BA for adjacent edits. Only one request runs at a time."""
    sessions = {}
    with tempfile.TemporaryDirectory(dir=source.parent) as scratch:
        async with AsyncExitStack() as stack:
            for label in order:
                folder = Path(scratch) / label
                folder.mkdir()
                path = folder / "trial.photomind"
                shutil.copyfile(source, path)
                isolated = {
                    **env,
                    "IMPASTO_CONFIG_DIR": str(folder / "preferences"),
                    "LOCALAPPDATA": str(folder / "profile"),
                    "TMP": str(folder),
                    "TEMP": str(folder),
                }
                sessions[label] = await stack.enter_async_context(
                    server(libraries[label], path, isolated, edit=True, trials=trials)
                )
            for index in range(trials):
                for label in order if index % 2 == 0 else reversed(order):
                    await sessions[label][1](index)
    return {key: result for key, (result, _) in sessions.items()}


def verify_history(source, loaded):
    assert source.history() == loaded.history()
    assert source.summary() == loaded.summary() and source._redo == loaded._redo
    assert source._requests == loaded._requests and source._choices == loaded._choices
    for key, before in source._history.items():
        after = loaded._history[key]
        assert (before.timing, before.runs, before.digest) == (
            after.timing,
            after.runs,
            after.digest,
        )
        a, b = before.state, after.state
        assert (a.size, a.ppi, a.composite_space, a.channel_depth) == (
            b.size,
            b.ppi,
            b.composite_space,
            b.channel_depth,
        )
        assert (a.roots, a.tags, a.active) == (b.roots, b.tags, b.active)
        assert a.nodes.keys() == b.nodes.keys()
        assert all(n.matches(b.nodes[k]) for k, n in a.nodes.items())


def transfer(folder, action):
    from impasto import Canvas

    source = folder / "source.photomind"
    old, compact, back = (folder / f"{k}.photomind" for k in ("strict", "compact", "back"))
    if action == "convert":
        doc = Canvas.open(source)
        result = {}
        for policy, path in (("strict", old), ("compact", compact)):
            t = perf_counter()
            doc.export(path, policy=policy)
            write_ms = elapsed(t)
            t = perf_counter()
            other = Canvas.open(path)
            result[policy] = {
                "write_ms": write_ms,
                "read_ms": elapsed(t),
                "bytes": path.stat().st_size,
            }
            verify_history(doc, other)
            del other
        loaded = Canvas.open(compact)
        result["rgba"] = pixels(loaded.image())
        loaded.export(back)
        return result
    if action == "legacy":
        # A pre-v2 baseline must reject v2. A newer baseline must prove
        # that it can reopen the whole compact graph, not just its preview.
        from impasto import storage

        reference = Canvas.open(source)
        supports_compact = getattr(storage, "COMPACT_FORMAT", None) == 2
        if supports_compact:
            verify_history(reference, Canvas.open(compact))
        else:
            try:
                Canvas.open(compact)
            except ValueError as exc:
                assert "unsupported project format" in str(exc)
            else:
                raise ValueError("a pre-v2 package accepted the compact file")
        doc = Canvas.open(back)
        verify_history(reference, doc)
        del reference
        result = {"rgba": pixels(doc.image()), "baseline_compact": supports_compact}
        with doc.edit("old-client"):
            doc.layer("handoff")
            doc.stroke([(5, 7), (36, 12)], "violet", 9, seed=25)
        result["extended"] = pixels(doc.image())
        doc.save(back)
        return result
    assert action == "continue"
    doc = Canvas.open(back)
    result = {"extended": pixels(doc.image())}
    doc.undo()
    result["rgba"] = pixels(doc.image())
    doc.redo()
    assert pixels(doc.image()) == result["extended"]
    return result


def compare(path, args, project_index=0):
    libraries = {"before": args.baseline.resolve(), "after": HERE.parents[1] / "python"}
    for lib in libraries.values():
        if not (lib / "impasto" / "__init__.py").is_file():
            raise FileNotFoundError(f"no impasto package in {lib}")
    if libraries["before"] == libraries["after"]:
        raise ValueError("provide a different baseline package")
    original = checksum(path)
    report = {
        "name": path.stem if path.stem != "art" else path.parent.parent.name,
        "sha256": original,
        "bytes": path.stat().st_size,
        "rounds": [],
    }
    with tempfile.TemporaryDirectory(prefix="photomind-review-") as tmp:
        folder = Path(tmp).resolve()
        copy = folder / "source.photomind"
        shutil.copyfile(path, copy)
        assert checksum(copy) == original
        env = {
            "IMPASTO_LIVE": "0",
            "IMPASTO_CONFIG_DIR": str(folder / "preferences"),
            "LOCALAPPDATA": str(folder / "profile"),
            "PYTHONUTF8": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
            "OPENBLAS_NUM_THREADS": "1",
            "OMP_NUM_THREADS": "1",
            "RAYON_NUM_THREADS": str(args.threads),
        }

        def worker(library, action, project="source"):
            cmd = [
                sys.executable,
                "-I",
                "-B",
                "-X",
                "utf8",
                HERE,
                "--worker",
                library,
                action,
                project,
            ]
            return json.loads(
                subprocess.check_output(cmd, cwd=folder, env={**os.environ, **env}, timeout=240)
            )

        for i in range(args.rounds):
            samples = {}
            order = list(libraries)
            if (i + (project_index if args.interleave else 0)) % 2:
                order.reverse()
            for label in order:
                lib = libraries[label]
                sdk = worker(lib, "sdk")
                mcp = asyncio.run(protocol(lib, copy, env))
                samples[label] = {"sdk": sdk, "mcp": mcp}
                if not args.interleave:
                    trial = folder / "trial.photomind"
                    shutil.copyfile(copy, trial)
                    samples[label]["session"] = asyncio.run(
                        protocol(lib, trial, env, edit=True, trials=args.trials)
                    )
                    trial.unlink()
            if args.interleave:
                sessions = asyncio.run(paired_trials(libraries, order, copy, env, args.trials))
                for label in order:
                    samples[label]["session"] = sessions[label]
            before, after = samples["before"], samples["after"]
            assert before["sdk"]["hashes"] == after["sdk"]["hashes"]
            for key in ("brief", "info", "info_again", "same", "same_again"):
                assert before["mcp"][key]["sha256"] == after["mcp"][key]["sha256"]
            for key in ("preview", "repeat", "try", "accept", "saved"):
                assert before["session"][key]["rgba"] == after["session"][key]["rgba"]
            if args.trials:
                assert [t["rgba"] for t in before["session"]["trials"]] == [
                    t["rgba"] for t in after["session"]["trials"]
                ]
            report["rounds"].append(samples)
            print(report["name"], "round", i + 1, "matched", flush=True)
        result = worker(libraries["after"], "convert")
        legacy = worker(libraries["before"], "legacy")
        result["baseline_compact"] = legacy.pop("baseline_compact")
        assert result["rgba"] == legacy["rgba"]
        assert legacy == worker(libraries["after"], "continue")
        assert legacy["extended"] != legacy["rgba"]
        report["copy"] = {**result, "extended": legacy["extended"]}
        if args.reopen_copies:
            # New processes isolate the two formats from the writer and from
            # one another. Reuse the exact same edit sequence as the original.
            report["reopened"] = []
            for i, sample in enumerate(report["rounds"]):
                formats = ("strict", "compact")
                paired = {}
                for fmt in formats if i % 2 == 0 else reversed(formats):
                    row = worker(libraries["after"], "sdk", fmt)
                    assert row["hashes"] == sample["after"]["sdk"]["hashes"]
                    paired[fmt] = row
                report["reopened"].append(paired)
        assert checksum(copy) == original
    assert checksum(path) == original
    print(report["name"], "handoff matched", flush=True)
    return report


def main():
    if not __debug__:
        raise RuntimeError("run without -O to enable pixel and history checks")
    if sys.argv[1:2] == ["--worker"]:
        library, action = Path(sys.argv[2]), sys.argv[3]
        sys.path.insert(0, str(library))
        import impasto
        from impasto import _native

        for module in (impasto, _native):
            assert Path(module.__file__).resolve().is_relative_to(library)
        project = sys.argv[4] if len(sys.argv) > 4 else "source"
        path = Path.cwd() / f"{project}.photomind"
        print(json.dumps(observe(path) if action == "sdk" else transfer(path.parent, action)))
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("projects", nargs="+", type=Path)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--threads", type=int, default=8)
    parser.add_argument("--trials", type=int, default=0, help="extra unsaved trials after adoption")
    parser.add_argument(
        "--interleave",
        action="store_true",
        help="alternate unsaved trials between resident servers",
    )
    parser.add_argument(
        "--reopen-copies",
        action="store_true",
        help="also compare SDK read, render and edit on the new v1 and v2 copies",
    )
    args = parser.parse_args()
    if args.trials < 0:
        parser.error("trials must be nonnegative")
    if args.interleave and not args.trials:
        parser.error("--interleave needs --trials")
    if args.rounds <= 0 or args.threads <= 0:
        parser.error("rounds and threads must be positive")
    if args.output.exists():
        parser.error("choose a new result path")
    report = {
        "python": platform.python_version(),
        "os": platform.system(),
        "threads": args.threads,
        "interleave": args.interleave,
        "projects": [compare(p, args, i) for i, p in enumerate(args.projects)],
    }
    with args.output.open("x", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
        f.write("\n")


if __name__ == "__main__":
    main()
