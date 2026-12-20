"""Compare solid paint and editable brush rows over the three original Autumn outlines."""

import argparse
import json
import statistics
import time
from pathlib import Path

from impasto import Canvas


def measure(flat):
    src = Canvas.open(flat)
    profiles = [src.inspect(x["id"])["points"] for x in src.operations()]
    times = {k: [] for k in ("flat", "brush")}
    data = {}
    result = {}
    for i in range(7):
        for k in ["flat", "brush"] if i % 2 == 0 else ["brush", "flat"]:
            t = time.perf_counter()
            c = Canvas(800, 640)
            with c.edit("base"):
                for path, angle, bend in zip(profiles, [79, 63, 65], [30, 18, 19], strict=True):
                    if k == "flat":
                        c.polygon(path, "#144b87")
                    else:
                        c.brush_fill(
                            path,
                            "#144b87",
                            26,
                            brush="oil",
                            direction=angle,
                            bend=bend,
                            pitch=5,
                            seed=47,
                            wet=0.12,
                        )
            image = c.read()
            if i:
                times[k].append(round(1000 * (time.perf_counter() - t), 2))
            data[k] = image[:, :, 3]
            if i == 6:
                result[k] = {
                    "marks": len(c.operations()),
                    "ms": times[k],
                    "median_ms": round(statistics.median(times[k]), 3),
                }
    result["outside"] = int(((data["brush"] > 0) & (data["flat"] == 0)).sum())
    result["opaque_reference"] = int((data["flat"] == 255).sum())
    result["empty_inside"] = int(((data["flat"] == 255) & (data["brush"] == 0)).sum())
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("flat", type=Path)
    print(json.dumps(measure(parser.parse_args().flat), indent=2))
