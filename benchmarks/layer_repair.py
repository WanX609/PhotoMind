"""Measure warm layer repairs separately from cold stack replay.

Run once per built package, using the same projects and thread count.
The default checks each repair against an independent cold serial replay.
Use --cold-mb N for a single cold stack in a fresh process. Compare its
linear pixel digest to a separate --threads 0 run. Install the dev extra.
"""

import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from time import perf_counter_ns, process_time_ns


def edits(blocks, w, h):
    from impasto.model import HEADER
    from impasto.render import items

    def candidates():
        for op in items(blocks):
            if op.kind != "stroke" or op.frame or op.paint.opacity < 0.1:
                continue
            l, t, r, b = op.bbox
            if l < 0.05 * w or t < 0.05 * h or r > 0.95 * w or b > 0.95 * h:
                continue
            if r <= l or b <= t or (r - l) * (b - t) * 40 > w * h:
                continue
            if HEADER.unpack_from(op.data)[5] >= 32:
                yield op.id, ((l + r) / w, (t + b) / h)

    start = min(candidates(), key=lambda v: sum(v[1]), default=None)
    if start is None:
        return {}

    def distance(other):
        return sum((x - y) ** 2 for x, y in zip(other[1], start[1], strict=True))

    near = min((v for v in candidates() if v != start), key=distance, default=None)
    if not near:
        return {}
    far = max((v for v in candidates() if v != start), key=distance)
    return {"far": [start[0], far[0]], "near": [start[0], near[0]], "one": [start[0]]}


def digest(surface, w, h):
    result = hashlib.sha256()
    for top in range(0, h, 64):
        result.update(surface.read((0, top, w, min(h, top + 64)), True, False))
    return result.hexdigest()


def measure(doc, node, plans, rounds):
    from impasto.render import Renderer

    size = doc._renderer.size
    blocks = tuple(node.blocks)
    renderer = Renderer(*size, cache_mb=0)
    raw = renderer._redraw(None, blocks)
    base = digest(raw, *doc.size)
    result = {"layer": node.id, "marks": node.count, "original": base}
    for name, keys in plans.items():
        with doc.edit("Recolor"):
            for key in keys:
                r, g, b, a = doc.inspect(key)["color"]
                doc.update(key, color=(255 - r, 255 - g, 255 - b, a))
        changed = tuple(doc._state.nodes[node.id].blocks)
        doc.undo()
        serial = Renderer(*size, parallel=False, cache_mb=0)._redraw(None, changed)
        expected = digest(serial, *doc.size)
        del serial
        samples = []
        for _ in range(rounds):
            renderer.reset_stats()
            start = perf_counter_ns()
            repaired = renderer._redraw((blocks, raw), changed)
            elapsed = perf_counter_ns() - start
            if digest(repaired, *doc.size) != expected:
                raise ValueError(f"repair disagrees with serial replay for {node.id} {name}")
            del repaired
            samples.append({"ms": elapsed / 1e6, **renderer.stats})
        result[name] = {
            "ids": keys,
            "pixels": expected,
            "visible_change": base != expected,
            "runs": samples,
        }
    if digest(raw, *doc.size) != base:
        raise ValueError("the original layer changed")
    return result


def cold(path, budget, threads):
    import psutil
    from impasto import Canvas
    from impasto.render import Renderer

    proc = psutil.Process()
    start = perf_counter_ns()
    doc = Canvas.open(path)
    opened = perf_counter_ns() - start
    renderer = Renderer(*doc._renderer.size, cache_mb=budget, parallel=bool(threads))
    before = proc.memory_full_info()
    cpu = process_time_ns()
    start = perf_counter_ns()
    image = renderer.draw(doc._state, committed=True)
    elapsed = perf_counter_ns() - start
    used = process_time_ns() - cpu
    after = proc.memory_full_info()
    if renderer.cached_bytes > renderer.budget:
        raise ValueError("retained surfaces exceed the requested budget")
    return {
        "budget_mib": budget,
        "open_ms": opened / 1e6,
        "render_ms": elapsed / 1e6,
        "cpu_ms": used / 1e6,
        "open_rss": before.rss,
        "rss": after.rss,
        "uss": getattr(after, "uss", None),
        "process_peak_wset": getattr(after, "peak_wset", None),
        "cached": renderer.cached_bytes,
        "stats": renderer.stats,
        "pixels": digest(image, *doc.size),
    }


def project(source, args):
    from impasto import Canvas
    from impasto.render import pages

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "source.photomind"
        shutil.copyfile(source, path)
        sha = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                sha.update(chunk)
        result = {"sha256": sha.hexdigest()}
        if args.cold_mb is not None:
            result["cold"] = cold(path, args.cold_mb, args.threads)
            return result
        doc = Canvas.open(path, cache_mb=0)
        for node in sorted(doc._state.nodes.values(), key=lambda n: -n.count):
            if not node.visible or node.children is not None or node.adjustment or not node.blocks:
                continue
            kind = "wet" if any(p.reads_neighbors for p in pages(node.blocks)) else "dry"
            if kind in result:
                continue
            plans = edits(node.blocks, *doc.size)
            if plans:
                result[kind] = measure(doc, node, plans, args.rounds)
        if len(result) == 1:
            raise ValueError(f"no eligible layer in {source.name}")
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("projects", nargs="+", type=Path)
    parser.add_argument(
        "--package", type=Path, default=Path(__file__).resolve().parents[1] / "python"
    )
    parser.add_argument("--output", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--rounds", type=int, default=5, help="repair samples per edit")
    mode.add_argument("--cold-mb", type=int, help="single cold stack, given cache budget in MiB")
    parser.add_argument("--threads", type=int, default=8, help="Rayon threads, 0 for serial cold")
    args = parser.parse_args()
    if args.rounds < 1 or args.threads < 0 or args.output.exists():
        parser.error("choose positive rounds, nonnegative threads and an unused output file")
    if args.cold_mb is not None:
        if args.cold_mb < 0 or len(args.projects) != 1:
            parser.error("a cold run requires one project and a nonnegative cache budget")
    elif not args.threads:
        parser.error("use --threads 0 with --cold-mb")
    os.environ.update(IMPASTO_LIVE="0", RAYON_NUM_THREADS=str(max(1, args.threads)))
    sys.path.insert(0, str(args.package.resolve()))
    from impasto import _native, render

    identity = {}
    for module in (_native, render):
        path = Path(module.__file__).resolve()
        if not path.is_relative_to(args.package.resolve()):
            parser.error(f"unexpected import from {path}")
        identity[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    data = [project(p, args) for p in args.projects]
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(
            {"package": identity, "threads": args.threads, "projects": data}, stream, indent=2
        )
        stream.write("\n")


if __name__ == "__main__":
    main()
