"""Measure warmed snapshot comparison and canvas sheets. Run with one SDK per process."""

import argparse
import hashlib
import json
import statistics
import time
from pathlib import Path

from impasto import Canvas


def median(operation, repeat):
    operation()
    samples = []
    for _ in range(repeat):
        start = time.perf_counter()
        result = operation()
        samples.append((time.perf_counter() - start) * 1000)
    return round(statistics.median(samples), 3), result


def run(size, repeat, scene):
    w, h = size
    c = Canvas(w, h, parallel=True)
    if scene == "opaque":
        c.gradient((0, 0), size, "#d97d41", "#25305a")
    if scene == "sheets":
        c.fill("#284d68")
        c.layer("sun")
        c.ellipse(w // 2, h // 2, 200, 200, "orange")
    base = c.version
    before = c.snapshot()
    with c.edit("two small changes"):
        c.ellipse(48, 48, 13, 18, "#ef4e21")
        c.ellipse(w - 43, h - 42, 20, 26, "#3397cb")
    after = c.snapshot()
    compare, delta = median(lambda: before.changes(after), repeat)
    assert delta["count"] > 0
    details = ((8, 8, 88, 88), (w - 80, h - 80, w - 4, h - 4))
    look, sheet = median(lambda: c.look(*details, size=320), repeat)
    # Compare the two source details, not the thumbnail interpolation.
    checksum = hashlib.sha256(b"".join(after.read(b).tobytes() for b in details)).hexdigest()
    result = {
        "scene": scene,
        "size": size,
        "compare_ms": compare,
        "look_ms": look,
        "change": delta,
        "detail_sha256": checksum,
        "sheet_size": sheet.size,
    }
    if hasattr(c, "restore_marks"):
        auto, pair = median(lambda: c.look(since=base, size=320), repeat)
        info = pair.info["impasto"]
        assert len(info["boxes"]) == 2 and info["changes"] == delta
        result.update(auto_ms=auto, auto_size=pair.size)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repeat", type=int, default=5)
    args = parser.parse_args()
    data = []
    for scene, size in [
        ("sparse", (8192, 4608)),
        ("opaque", (3840, 2160)),
        ("sheets", (2048, 1536)),
    ]:
        row = run(size, args.repeat, scene)
        data.append(row)
        print(scene, row["compare_ms"], row["look_ms"], row.get("auto_ms"), flush=True)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps({"repeats": args.repeat, "cases": data}, indent=2) + "\n", encoding="utf8"
    )


if __name__ == "__main__":
    main()
