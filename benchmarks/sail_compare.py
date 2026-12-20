"""Controlled local recolor trials, with an independently installed Klad CLI.

Both receive the same five known contours over one RGBA background.
Only compare each tool's changes against its own baseline, never against the other rasterizer.
"""

import argparse
import json
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile

from PIL import Image, ImageDraw

CROP = (1120, 566, 1360, 746)

PALETTES = [
    ["#317969", "#1c4849", "#78b498", "#28565a", "#17343c"],
    ["#df9039", "#bc5b25", "#ffe084", "#ce6523", "#a84c26"],
    ["#5367aa", "#313677", "#9ea1dd", "#424e92", "#292459"],
]
PICK = 1


def run_cli(exe, *args, ops=None):
    payload = None if ops is None else "".join(json.dumps(op) + "\n" for op in ops).encode()
    cmd = [str(exe), *map(str, args)]
    result = subprocess.run(cmd, input=payload, capture_output=True, timeout=60, check=False)
    if result.returncode:
        raise RuntimeError((cmd, result.stderr.decode("utf8", "replace")))
    return result.stdout.decode("utf8").strip()


def setup(root, exe):
    from impasto import Canvas
    from sail import COLORS, FOLDS, SAIL, SOURCE

    source = Canvas.open(SOURCE)
    image = source.snapshot(without=SAIL).image()
    paths = [source.inspect(SAIL)["args"][0], *FOLDS]
    bg = root / "sea.png"
    image.save(bg)
    with ZipFile(root / "original.zip", "x", compression=ZIP_STORED) as z:
        z.write(bg, "sea.png")
        z.writestr("sail.json", json.dumps({"paths": paths, "history": [COLORS]}))
    canvas = Canvas(*image.size)
    canvas.write(image)
    lid = canvas.layer("sail")
    with canvas.edit("original sail"):
        ids = [
            canvas.polygon(path, color, layer=lid)
            for path, color in zip(paths, COLORS, strict=True)
        ]
    canvas.save(root / "original.impasto")
    if exe:
        project = root / "original.klad"
        run_cli(exe, "import", bg, "--painting", "-o", project)
        layer = json.loads(run_cli(exe, "add", project, "layer", "vector", "name=sail", "--json"))[
            "added"
        ][0]
        nodes = []
        for i, (path, color) in enumerate(zip(paths, COLORS, strict=True)):
            data = "M" + " L".join(f"{x} {y}" for x, y in path) + " Z"
            nodes.append(
                {
                    "op": "add",
                    "in": layer,
                    "node": {"id": f"facet{i}", "type": "path", "d": data, "fill": color},
                }
            )
        run_cli(exe, "apply", project, ops=nodes)
        run_cli(exe, "render", project, "-o", root / "baseline.png")
    return ids


def flat_paint(bg, paths, colors):
    img = bg.copy()
    brush = ImageDraw.Draw(img)
    for path, color in zip(paths, colors, strict=True):
        brush.polygon([tuple(p) for p in path], fill=color)
    return img


def plain(folder):
    """One-purpose Python recipe. Persist base, paths and the two palette states."""
    with ZipFile(folder.parent / "original.zip") as z:
        data = json.loads(z.read("sail.json"))
        with z.open("sea.png") as f, Image.open(f) as im:
            bg = im.convert("RGBA")
        results = [flat_paint(bg, data["paths"], colors).crop(CROP) for colors in PALETTES]
        preview_end = time.perf_counter()
        data["history"].append(PALETTES[PICK])
        with ZipFile(folder / "choice.zip", "x", compression=ZIP_STORED) as out:
            out.writestr("sea.png", z.read("sea.png"))
            out.writestr("sail.json", json.dumps(data))
        flat_paint(bg, data["paths"], PALETTES[PICK]).save(folder / "final.png")
        return results, preview_end


def sdk(folder, ids):
    from impasto import Canvas

    doc = Canvas.open(folder.parent / "original.impasto")

    def change(d, colors):
        with d.edit("change sail"):
            for key, color in zip(ids, colors, strict=True):
                d.update(key, color=color)

    results = []
    for colors in PALETTES:
        variant = doc.draft()
        change(variant, colors)
        results.append(variant.image(CROP))
    preview_end = time.perf_counter()
    change(doc, PALETTES[PICK])
    doc.save(folder / "choice.impasto")
    doc.export(folder / "final.png")
    return results, preview_end


def klad(folder, exe, full):
    original = folder.parent / "original.klad"
    sandbox = folder / "trial.klad"
    shutil.copytree(original, sandbox)

    def change(project, colors, export=False):
        ops = [{"op": "set", "id": f"facet{i}", "fill": color} for i, color in enumerate(colors)]
        if export:
            result = json.loads(
                run_cli(exe, "apply", project, "--render", "--scale", "1", "--json", ops=ops)
            )
            return result["render"]
        run_cli(exe, "apply", project, ops=ops)

    results = []
    x, y, r, b = CROP
    for i, colors in enumerate(PALETTES):
        if full:
            with Image.open(change(sandbox, colors, export=True)) as im:
                results.append(im.crop(CROP).convert("RGBA"))
            continue
        change(sandbox, colors)
        out = folder / f"sample-{i}.png"
        run_cli(exe, "render", sandbox, "--region", f"{x},{y},{r - x},{b - y}", "-o", out)
        with Image.open(out) as im:
            results.append(im.convert("RGBA"))
    preview_end = time.perf_counter()
    project = folder / "choice.klad"
    shutil.copytree(original, project)
    shutil.copyfile(change(project, PALETTES[PICK], export=True), folder / "final.png")
    return results, preview_end


def read(path):
    import numpy as np

    with Image.open(path) as im:
        return np.asarray(im.convert("RGBA"))


def verify(folder, previews, exe):
    import numpy as np
    from impasto import Canvas
    from sail import COLORS

    final = read(folder / "final.png")
    x, y, r, b = CROP
    np.testing.assert_array_equal(final[y:b, x:r], previews[PICK])
    assert len({im.tobytes() for im in previews}) == len(PALETTES)
    if (folder / "choice.zip").exists():
        with ZipFile(folder / "choice.zip") as z, ZipFile(folder.parent / "original.zip") as prior:
            data = json.loads(z.read("sail.json"))
            assert data["history"] == [list(COLORS), PALETTES[PICK]]
            assert data["paths"] == json.loads(prior.read("sail.json"))["paths"]
            assert z.read("sea.png") == prior.read("sea.png")
            with z.open("sea.png") as f, Image.open(f) as im:
                bg = im.convert("RGBA")
            initial = np.asarray(flat_paint(bg, data["paths"], data["history"][0]))
            np.testing.assert_array_equal(flat_paint(bg, data["paths"], data["history"][1]), final)
    elif exe:
        project = folder / "choice.klad"
        nodes = json.loads((project / "doc.json").read_text("utf8"))["layers"][-1]["cels"][0][
            "nodes"
        ]
        assert [(n["id"], n["fill"]) for n in nodes] == [
            (f"facet{i}", v) for i, v in enumerate(PALETTES[PICK])
        ]
        initial = read(folder.parent / "baseline.png")
        for verb, target in (("undo", initial), ("redo", final)):
            run_cli(exe, verb, project)
            out = folder / f"{verb}.png"
            run_cli(exe, "render", project, "-o", out)
            np.testing.assert_array_equal(read(out), target)
    else:
        doc = Canvas.open(folder / "choice.impasto")
        assert [bytes(doc.inspect(m["id"])["args"][1][:3]).hex() for m in doc.operations()] == [
            v[1:] for v in PALETTES[PICK]
        ]
        initial = Canvas.open(folder.parent / "original.impasto").read()
        doc.undo()
        np.testing.assert_array_equal(doc.read(), initial)
        doc.redo()
        np.testing.assert_array_equal(doc.read(), final)
    delta = np.any(initial != final, axis=2)
    count = int(delta.sum())
    assert count > 1000 and not delta[:623].any() and not delta[713:].any()
    assert not delta[:, :1203].any() and not delta[:, 1237:].any()
    return count


def execute(engine, folder, ids, exe):
    if engine == "plain":
        return plain(folder)
    if engine == "sdk":
        return sdk(folder, ids)
    return klad(folder, exe, engine == "klad-full")


def worker():
    # Windows Python 3.12 shares perf_counter's clock between processes.
    _, _, engine, path, ids, exe = sys.argv
    folder = Path(path)
    images, split = execute(engine, folder, json.loads(ids), exe)
    print(json.dumps([split, time.perf_counter()]))
    for i, im in enumerate(images):
        im.save(folder / f"check-{i}.png")


def main():
    import numpy as np

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--klad", type=Path, help="path to a local Klad v1.0.4 executable")
    p.add_argument("--rounds", type=int, default=3)
    p.add_argument(
        "--fresh", action="store_true", help="include launching a Python process per job"
    )
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    a.out.mkdir(parents=True)
    exe = a.klad.resolve(strict=True) if a.klad else None
    ids = setup(a.out, exe)
    rows = []
    cases = ["sdk", "plain"] + (["klad", "klad-full"] if exe else [])
    for i in range(a.rounds):
        shift = i % len(cases)
        for engine in cases[shift:] + cases[:shift]:
            folder = a.out / f"{engine}-{i}"
            folder.mkdir()
            start = time.perf_counter()
            if a.fresh:
                args = [
                    sys.executable,
                    __file__,
                    "--worker",
                    engine,
                    str(folder),
                    json.dumps(ids),
                    str(exe),
                ]
                split, end = json.loads(subprocess.check_output(args, timeout=120))
                images = [
                    Image.fromarray(read(folder / f"check-{j}.png")) for j in range(len(PALETTES))
                ]
            else:
                images, split = execute(engine, folder, ids, exe)
                end = time.perf_counter()
            assert start <= split <= end
            elapsed = round((end - start) * 1000, 2)
            count = verify(folder, images, exe if engine.startswith("klad") else None)
            row = {
                "engine": engine,
                "round": i,
                "ms": elapsed,
                "previews_ms": round((split - start) * 1000, 2),
                "changed": count,
            }
            rows.append(row)
            print(row, flush=True)
            if i == 0:
                for j, im in enumerate(images):
                    im.save(a.out / f"{engine}-crop-{j}.png")
    if exe:
        for j in range(len(PALETTES)):
            np.testing.assert_array_equal(
                read(a.out / f"klad-crop-{j}.png"), read(a.out / f"klad-full-crop-{j}.png")
            )
    report = {
        "fresh": a.fresh,
        "klad": run_cli(exe, "--version") if exe else None,
        "runs": rows,
        "median_previews_ms": {
            e: statistics.median(r["previews_ms"] for r in rows if r["engine"] == e) for e in cases
        },
        "median_ms": {
            e: statistics.median(r["ms"] for r in rows if r["engine"] == e) for e in cases
        },
    }
    (a.out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        worker()
    else:
        main()
