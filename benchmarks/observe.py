"""Measure warmed snapshot comparison and canvas sheets. Run with one SDK per process."""

import argparse
import hashlib
import json
import statistics
import time
from functools import partial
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


def proof_cases(repeat):
    """Compare static previews with a direct sRGB resize at the same dimensions."""
    import numpy as np
    from impasto.match import _lab
    from PIL import Image

    photo = Path(__file__).resolve().parents[1] / "research" / "three-studios" / "teton.jpg"
    for w, h in [(1920, 1080), (3072, 1728), (4096, 2304)]:
        for scene in ("texture", "photo", "sparse"):
            doc = Canvas(w, h, parallel=True)
            if scene == "texture":
                cells = np.empty((h, w, 4), dtype="u1")
                cells[::2, ::2] = cells[1::2, 1::2] = [245, 228, 35, 255]
                cells[::2, 1::2] = cells[1::2, ::2] = [34, 80, 151, 255]
                doc.write(cells)
                del cells
            elif scene == "photo":
                with Image.open(photo) as source:
                    doc.write(source.convert("RGBA").resize((w, h)))
            else:
                doc.ellipse(10, 15, 7, 8, "#234589")
            shot = doc.snapshot()
            for side in (384, 1024):
                elapsed, image = median(partial(shot.image, max_side=side), repeat)
                proof = Image.fromarray(shot.read()).resize(image.size, Image.Resampling.LANCZOS)
                actual = np.asarray(image).reshape(-1, 4)
                expected = np.asarray(proof).reshape(-1, 4)
                row = {
                    "scene": scene,
                    "size": (w, h),
                    "side": side,
                    "ms": elapsed,
                    "different_bytes": int(np.count_nonzero(actual != expected)),
                }
                if scene != "sparse":
                    delta = _lab(actual[:, :3] / 255) - _lab(expected[:, :3] / 255)
                    row["mean_de76"] = round(float(np.linalg.norm(delta, axis=-1).mean()), 4)
                yield row
            del shot, doc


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
    parser.add_argument("--proof", action="store_true", help="also check static preview colors")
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
    report = {"repeats": args.repeat, "cases": data}
    if args.proof:
        report["previews"] = list(proof_cases(args.repeat))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    main()
