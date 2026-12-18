"""Native desktop worker latency, including RGBA and thumbnail serialization.

Run with python -m benchmarks.desktop_edits --output <report.json> from the repo.
No UI time, startup, saves or display latency are included.
"""

import argparse
import gc
import hashlib
import io
import json
import os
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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=20)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    rows = []
    with tempfile.TemporaryDirectory() as temp:
        for name, size in [("HD", (1920, 1080)), ("UHD", (3840, 2160)), ("headland", None)]:
            gc.collect()
            row = measure(temp, name, size, args.count)
            rows.append(row)
            print(name, row["median_ms"], row["p95_ms"], row["last_header_bytes"], flush=True)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    result = {
        "warmup": 2,
        "rounds": args.count,
        "rayon": os.environ.get("RAYON_NUM_THREADS", "auto"),
        "rows": rows,
    }
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    main()
