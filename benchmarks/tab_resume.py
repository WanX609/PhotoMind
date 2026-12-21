"""Desktop worker only. Open one closed project, edit in memory and verify by repainting."""

import argparse
import hashlib
import json
import os
import tempfile
from pathlib import Path
from time import perf_counter

import numpy as np


def measure(folder, source):
    from desktop.engine import Studio

    studio = Studio(folder)
    try:
        studio.request("openStart", 1, path=source)
        studio.opening[1].future.result()
        initial = studio.request("openPoll", 1)
        screen = np.array(initial["image"])
        doc = studio.sessions[1].doc
        w, h = doc.size
        layer = next(
            row["id"]
            for row in doc.layers()
            if row["visible"]
            and row["opacity"]
            and row["count"]
            and not any(row.get(k) for k in ("locked", "group", "adjustment", "clip"))
        )
        samples = []

        def command(sample, action, **body):
            studio.request("new", 2, {"width": 400, "height": 240})
            doc.render_stats(reset=True)
            start = perf_counter()
            result = studio.request(action, 1, {"base": doc.version, **body})
            ms = round((perf_counter() - start) * 1000, 2)
            stats = doc.render_stats()
            studio.request("close", 2)
            left, top, right, bottom = result.get("box") or (0, 0, w, h)
            screen[top:bottom, left:right] = result["image"]
            samples.append(
                {
                    "action": sample,
                    "ms": ms,
                    "operations": stats["operations"],
                    "sha256": hashlib.sha256(screen).hexdigest(),
                }
            )

        def paint(i, x, y):
            args = {
                "path": [[x, y], [x + 35, y + round(h * 3 / 40)]],
                "color": "#f0ab83",
                "size": 10,
                "brush": "wet_oil",
                "seed": i + 55,
            }
            command(f"pen{i}", "edit", kind="stroke", label="Stroke", layer=layer, args=args)

        for i in range(4):
            paint(i, round(w * 0.075) + 7 * i, round(h * 7 / 120))
        head = doc.version
        command("undo", "navigate", revision=doc._history[head].parent, partial=True)
        command("redo", "navigate", revision=head, partial=True)
        assert samples[2]["sha256"] == samples[4]["sha256"]
        assert samples[3]["sha256"] == samples[5]["sha256"]
        paint(4, int(w * 0.75), int(h * 0.22))
        paint(5, int(w * 0.75) + 5, int(h * 0.22))
        doc.clear_cache()
        np.testing.assert_array_equal(screen, doc.read())
        return samples
    finally:
        studio.loader.shutdown()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    args = parser.parse_args()
    os.environ["IMPASTO_LIVE"] = "0"
    with tempfile.TemporaryDirectory() as temp:
        print(json.dumps(measure(temp, args.project)))
