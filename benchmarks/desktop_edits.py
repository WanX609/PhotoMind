"""Native desktop worker latency, including RGBA and thumbnail serialization.

Run with python -m benchmarks.desktop_edits --output <report.json> from the repo.
By default time individual edits and their response serialization. With --agent,
measure preparation and adoption of a saved working copy. UI, model time, startup
and display latency are excluded in both modes.
"""

import argparse
import gc
import hashlib
import io
import json
import os
import shutil
import statistics
import struct
import tempfile
from pathlib import Path
from time import perf_counter

import numpy as np

from desktop.engine import Studio, write_reply


def measure(workspace, name, size, count):
    desk = Studio(workspace)
    if size:
        w, h = size
        result = desk.request("new", "p", {"width": w, "height": h, "background": "#efe4da"})
    else:
        result = desk.request("open", "p", path=Path("gallery/headland.impasto"))
    doc = desk.sessions["p"].doc
    display = np.array(result["image"])
    layer = result["layers"][-1]["id"]
    timings, headers = [], []
    for i in range(count + 2):
        x = 100 + (i * 149) % (doc.width - 300)
        y = 50 + (i * 61) % (doc.height - 150)
        args = {
            "path": [
                [x, y, 0.25],
                [x + 47, y - 9, 0.94],
                [x + 94, y + 32, 0.82],
                [x + 146, y + 13, 0.16],
            ],
            "color": "#bdd1a0",
            "size": 26,
            "brush": "loaded_oil",
            "seed": i,
        }
        start = perf_counter()
        change = desk.request(
            "edit",
            "p",
            {
                "base": doc.version,
                "label": "Stroke",
                "layer": layer,
                "kind": "stroke",
                "args": args,
            },
        )
        buf = io.BytesIO()
        write_reply(buf, {"ok": True, "data": change})
        elapsed = (perf_counter() - start) * 1000
        if i >= 2:
            timings.append(round(elapsed, 2))
            headers.append(struct.unpack_from("<I", buf.getbuffer())[0])
        left, top, right, bottom = change["box"] or (0, 0, *doc.size)
        display[top:bottom, left:right] = change["image"]
    digest = hashlib.sha256(display).hexdigest()
    doc.clear_cache()
    np.testing.assert_array_equal(display, doc.read())
    row = {
        "scene": name,
        "size": list(doc.size),
        "layers": len(result["layers"]),
        "median_ms": round(statistics.median(timings), 2),
        "p95_ms": round(float(np.percentile(timings, 95)), 2),
        "ms": timings,
        "last_header_bytes": headers[-1],
        "sha256": digest,
    }
    desk.request("close", "p")
    return row


def measure_agent(workspace, name, count):
    """One new layer and stroke per revision, preserving all earlier work."""
    from impasto import Canvas

    master = Path(workspace).resolve() / f"{name}.impasto"
    shutil.copyfile(Path("gallery") / master.name, master)
    desk = Studio(workspace)
    desk.request("open", "p", path=master)
    samples = []
    for i in range(count):
        args = {"base": desk.sessions["p"].doc.version}
        path = master.with_name(f"{name}-{i}.impasto")
        start = perf_counter()
        desk.request("agentDraft", "p", args, path)
        draft_ms = (perf_counter() - start) * 1000
        draft = Canvas.open(path)
        draft.layer(f"stroke{i}")
        draft.stroke([(110 + i, 120), (170, 160)], "gold", 4)
        draft.save(path)
        start = perf_counter()
        data = desk.request("agentFinish", "p", args, path)
        finish_ms = (perf_counter() - start) * 1000
        image = data["image"].tobytes()
        if image != draft.image().tobytes() or image != Canvas.open(master).image().tobytes():
            raise AssertionError(f"Canvas mismatch in {name}, revision {i}")
        samples.append(
            {
                "draft_ms": round(draft_ms, 2),
                "finish_ms": round(finish_ms, 2),
                "thumbnails": sum("thumb" in layer for layer in data["layers"]),
                "sha256_prefix": hashlib.sha256(image).hexdigest()[:12],
            }
        )
    desk.request("close", "p")
    return {
        "scene": name,
        "median_ms": round(statistics.median(x["finish_ms"] for x in samples), 2),
        "samples": samples,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int)
    parser.add_argument("--agent", action="store_true", help="time working-copy adoption")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.count is None:
        args.count = 4 if args.agent else 20
    if args.count < 1:
        parser.error("--count must be positive")
    rows = []
    with tempfile.TemporaryDirectory() as temp:
        scenes = (
            [("headland", None), ("koi", None)]
            if args.agent
            else [("HD", (1920, 1080)), ("UHD", (3840, 2160)), ("headland", None)]
        )
        for name, size in scenes:
            gc.collect()
            if args.agent:
                row = measure_agent(temp, name, args.count)
                print(name, row["median_ms"], "ms", flush=True)
            else:
                row = measure(temp, name, size, args.count)
                print(name, row["median_ms"], row["p95_ms"], row["last_header_bytes"], flush=True)
            rows.append(row)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    result = {
        "warmup": 0 if args.agent else 2,
        "rounds": args.count,
        "rayon": os.environ.get("RAYON_NUM_THREADS", "auto"),
        "rows": rows,
    }
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    main()
