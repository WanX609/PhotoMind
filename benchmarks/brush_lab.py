"""Matched PNG inputs for the two automatic brushes. Plain CLI output is counted, never echoed."""

import argparse
import hashlib
import json
import subprocess
from pathlib import Path
from time import perf_counter

import numpy as np
from impasto import Canvas
from PIL import Image
from sail_compare import read, run_cli
from studio_studies import sheet

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ("beacon-old", "still-klad")


def elapsed(start):
    return round(perf_counter() - start, 4)


def trials(source, root, exe, finals):
    path = ROOT / "experiments" / "finals" / "six-scenes" / f"{source}.png"
    raw = read(path)
    assert raw[:, :, 3].min() == 255
    row = {"input_sha256": hashlib.sha256(raw.tobytes()).hexdigest()}
    images = [Image.fromarray(raw)]
    d = root / source
    d.mkdir(parents=True, exist_ok=False)
    bundle = d / "repaint.klad"
    run_cli(exe, "import", path, "--painting", "-o", bundle)
    run_cli(exe, "render", bundle, "-o", d / "base.png")
    delta = np.abs(read(d / "base.png").astype(int) - raw)
    row["klad_import_peak_channel_delta"] = int(delta.max())
    assert delta.max() <= 1
    for protect in (0, 0.65):
        tag = "free" if protect == 0 else "guarded"
        c = Canvas(*images[0].size)
        c.paste(raw)
        np.testing.assert_array_equal(c.read(), raw)
        start = perf_counter()
        ids = c.overpaint(sizes=[32, 14, 6], budget=6000, protect=protect, seed=29)
        plan = elapsed(start)
        file = d / (tag + ".impasto")
        c.save(file)
        saved = elapsed(start)
        img = c.image()
        img.save(finals / (source + "-" + tag + ".png"))
        total = elapsed(start)
        d2 = Canvas.open(file)
        assert len(d2.operations(d2.active)) == len(ids)
        np.testing.assert_array_equal(d2.read(), np.asarray(img))
        d2.undo()
        np.testing.assert_array_equal(d2.read(), raw)
        row[tag] = {
            "strokes": len(ids),
            "plan_s": plan,
            "plan_save_s": saved,
            "plan_save_png_s": total,
        }
        images.append(img)
    start = perf_counter()
    p = subprocess.run(
        [
            exe,
            "paintover",
            bundle,
            "l1",
            "--brush",
            "oil-load",
            "--sizes",
            "32,14,6",
            "--threshold",
            "6",
            "--seed",
            "29",
        ],
        check=True,
        capture_output=True,
    )
    saved = elapsed(start)
    png = finals / (source + "-klad.png")
    run_cli(exe, "export", bundle, "-o", png)
    total = elapsed(start)
    strokes = json.loads(run_cli(exe, "strokes", bundle, "l1", "--json"))["strokes"]
    row["klad"] = {
        "strokes": len(strokes),
        "plan_save_s": saved,
        "plan_save_png_s": total,
        "stdout_bytes": len(p.stdout),
        "stderr_bytes": len(p.stderr),
    }
    images.append(Image.fromarray(read(png)))
    return row, images


def sheet_brushes(folder):
    c = Canvas(780, 600)
    c.fill("#f9f5e8")
    with c.edit("Swatches"):
        for i, (brush, settings) in enumerate(
            [
                ("wash", {"pooling": 0}),
                ("wash", {}),
                ("wash", {"pooling": 1}),
                ("charcoal", {}),
                ("pencil", {}),
            ]
        ):
            y = i * 116 + 76
            for x, color in [(46, "#114479"), (326, "#dc5524")]:
                c.stroke(
                    [
                        (x, y, 0.4),
                        (x + 128, y - 27, 0.95),
                        (x + 195, y - 10, 1),
                        (x + 322, y + 7, 0.73),
                        (x + 394, y - 24, 0.28),
                    ],
                    color,
                    72 if i < 3 else 27 if i == 3 else 6,
                    brush=brush,
                    seed=82,
                    **settings,
                )
    c.image().save(folder / "paper.png")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--klad", type=Path, required=True)
    parser.add_argument("--work", type=Path, default=ROOT / ".artifacts/studies/brush-lab/matched")
    parser.add_argument("--dest", type=Path, default=ROOT / "experiments")
    args = parser.parse_args()
    evidence = args.dest / "evidence/brush-lab"
    finals = args.dest / "finals/brush-lab"
    for folder in (evidence, finals):
        folder.mkdir(exist_ok=True, parents=True)
    results = {}
    frames = []
    for source in SOURCES:
        results[source], images = trials(source, args.work, args.klad.resolve(strict=True), finals)
        frames.extend(images)
        print(source, results[source], flush=True)
    sheet(frames, 4, evidence / "matched.png", 420)
    sheet_brushes(evidence)
    (evidence / "matched.json").write_text(json.dumps(results, indent=2) + "\n", "utf8")


if __name__ == "__main__":
    main()
