"""Verify the six-scene and finishing studies from unpacked native art, without running artist code."""

import argparse
import hashlib
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from impasto import Canvas
from PIL import Image
from sail_compare import read, run_cli

SCENES = ("beacon", "valley", "street", "lake", "still", "arch")
FINISH = ("beacon", "still")
DETAIL_BOXES = {"beacon": (124, 73, 406, 261), "still": (328, 80, 610, 268)}
EDITIONS = ("old", "new", "klad")
FINISH_SOURCES = {
    "prompt-test": (("i", "old"), ("k", "klad")),
    "last-pass": (("", "klad"),),
    "quiet-finish": (("", "old"),),
}
ARCHIVE = Path(__file__).resolve().parents[1] / "experiments"


def sheet(images, columns, path, width):
    if not images or columns < 1 or len(images) % columns:
        raise ValueError("provide complete, nonempty rows")
    height = round(width * images[0].height / images[0].width)
    rows = len(images) // columns
    out = Image.new("RGB", ((width + 4) * columns - 4, (height + 4) * rows - 4), "#e4dfd1")
    for i, img in enumerate(images):
        out.paste(
            img.convert("RGB").resize((width, height), Image.Resampling.LANCZOS),
            ((i % columns) * (width + 4), (i // columns) * (height + 4)),
        )
    out.save(path)


def changes(folder, frames):
    """Compare the three observed PNG snapshots and check the three latest native edits."""
    rows = []
    doc = folder / "art.impasto"
    if doc.exists():
        canvas = Canvas.open(doc)
        revisions = canvas.history()[-len(frames) :]
        assert len(revisions) == len(frames)
    previous = None
    for index, frame in enumerate(frames):
        raw = np.asarray(frame)
        row = {"round": index + 1, "rgba_sha256": hashlib.sha256(raw.tobytes()).hexdigest()}
        if previous is not None:
            diff = np.abs(previous.astype("i2") - raw).max(axis=2)
            row["changed"] = int(np.count_nonzero(diff))
            row["changed_gt_8"] = int(np.count_nonzero(diff > 8))
            assert row["changed"] > 0
        if doc.exists():
            revision = revisions[index]
            saved = canvas.read(revision=revision["id"])
            row["revision_label"] = revision["label"]
            row["history_pixel_mismatch"] = int(np.any(saved != raw, axis=2).sum())
        previous = raw
        rows.append(row)
    return rows


def verify(folder, exe, png):
    """Klad renders in a cache-free copy. Impasto uses saved operations directly."""
    expected = read(folder / png)
    if (folder / "art.klad").is_dir():
        with TemporaryDirectory() as td:
            bundle = Path(td) / "test.klad"
            shutil.copytree(folder / "art.klad", bundle, ignore=shutil.ignore_patterns(".cache"))
            out = Path(td) / "fresh.png"
            # Reproduce exactly the command in the artist's script, including
            # canvas background and 8-bit export dithering.
            mode = "render" if folder.name in {"beacon-ka", "beacon-kb", "still-kb"} else "export"
            with_bg = {"arch-klad", "lake-klad", "still-ka", "still-a", "still-b"}
            flags = ["--background"] if folder.name in with_bg else []
            run_cli(exe, mode, bundle, *flags, "-o", out)
            image = read(out)
            metadata = json.loads((bundle / "doc.json").read_text("utf8"))
            layers = metadata["layers"]
            stats = {"layers": len(layers), "strokes": 0, "fills": 0, "vector_nodes": 0}
            stats["artist_output"] = " ".join([mode, *flags])
            display = image
            if "background" in metadata["canvas"] and not flags:
                run_cli(exe, "export", bundle, "--background", "-o", out)
                display = read(out)
            for layer in layers:
                if layer["kind"] == "paint" and layer.get("cels"):
                    data = json.loads(run_cli(exe, "strokes", bundle, layer["id"], "--json"))
                    for key in ("strokes", "fills"):
                        stats[key] += len(data[key])
                elif layer["kind"] == "vector":
                    stats["vector_nodes"] += sum(len(c.get("nodes", [])) for c in layer["cels"])
    else:
        c = Canvas.open(folder / "art.impasto")
        image = c.read()
        display = image
        stats = {"layers": len(c.layers()), "revisions": len(c.history()), "strokes": 0, "other": 0}
        for layer in c.layers():
            if not layer["group"] and not layer.get("adjustment"):
                for op in c.operations(layer["id"]):
                    stats["strokes" if op["kind"] == "stroke" else "other"] += 1
    assert image.shape == (576, 864, 4), folder
    np.testing.assert_array_equal(image, expected, err_msg=str(folder))
    stats["rgba_sha256"] = hashlib.sha256(image.tobytes()).hexdigest()
    stats["display_sha256"] = hashlib.sha256(display.tobytes()).hexdigest()
    return stats, display


def audit(root, dest, study, exe):
    evidence = dest / "evidence" / study
    finals = dest / "finals" / study
    for d in (evidence, finals):
        d.mkdir(exist_ok=True, parents=True)
    result = {}
    overview = []
    if study == "six-scenes":
        progress = {}
        for scene in SCENES:
            rounds = []
            for edition in EDITIONS:
                tag = f"{scene}-{edition}"
                folder = root / tag
                result[tag], display = verify(folder, exe, "03.png")
                for i in (1, 2, 3):
                    image = Image.fromarray(read(folder / f"0{i}.png"))
                    assert image.size == (864, 576)
                    rounds.append(image)
                progress[tag] = changes(folder, rounds[-3:])
                image = Image.fromarray(display)
                image.save(finals / f"{tag}.png")
                overview.append(image)
            sheet(rounds, 3, evidence / f"{scene}-rounds.png", 384)
        sheet(overview, 3, evidence / "overview.png", 450)
        (evidence / "rounds.json").write_text(
            json.dumps(progress, indent=2, ensure_ascii=False) + "\n", "utf8"
        )
    else:
        # A fresh --dest need not contain its own copy of the three-round originals.
        source = dest if (dest / "evidence/six-scenes/audit.json").is_file() else ARCHIVE
        records = json.loads((source / "evidence/six-scenes/audit.json").read_text("utf8"))
        for scene in FINISH:
            for prefix, edition in FINISH_SOURCES[study]:
                paths = [root / f"{scene}-{prefix}{x}" for x in "ab"]
                src = read(paths[0] / "input.png")
                np.testing.assert_array_equal(src, read(paths[1] / "input.png"))
                base = f"{scene}-{edition}"
                recorded = records[base]
                key = "rgba_sha256" if study == "prompt-test" else "display_sha256"
                assert hashlib.sha256(src.tobytes()).hexdigest() == recorded[key]
                shown = read(source / "finals/six-scenes" / f"{base}.png")
                assert hashlib.sha256(shown.tobytes()).hexdigest() == recorded["display_sha256"]
                overview.append(Image.fromarray(shown))
                for folder in paths:
                    row, image = verify(folder, exe, "final.png")
                    row["input_sha256"] = hashlib.sha256(src.tobytes()).hexdigest()
                    row["changed_pixels"] = int(np.any(shown != image, axis=2).sum())
                    assert row["changed_pixels"] > 0
                    if study == "quiet-finish":
                        c = Canvas.open(folder / "art.impasto")
                        c.undo()
                        np.testing.assert_array_equal(c.read(), src)
                        c.redo()
                        np.testing.assert_array_equal(c.read(), image)
                        row["undo_redo_verified"] = True
                        row["added_strokes"] = row["strokes"] - recorded["strokes"]
                        row["added_layers"] = row["layers"] - recorded["layers"]
                        delta = np.abs(image.astype("i2") - shown).max(axis=2)
                        row["changed_gt_8"] = int(np.count_nonzero(delta > 8))
                    result[folder.name] = row
                    pic = Image.fromarray(image)
                    pic.save(finals / f"{folder.name}.png")
                    overview.append(pic)
        sheet(overview, 3, evidence / "overview.png", 486)
        if study == "quiet-finish":
            details = [frame.crop(DETAIL_BOXES[FINISH[i // 3]]) for i, frame in enumerate(overview)]
            sheet(details, 3, evidence / "details.png", 470)
    (evidence / "audit.json").write_text(json.dumps(result, indent=2) + "\n", "utf8")
    print(study, len(result), "reopened and matched")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", choices=["six-scenes", *FINISH_SOURCES])
    parser.add_argument("root", type=Path, help="directory containing the unpacked study")
    parser.add_argument("--klad", type=Path)
    parser.add_argument("--dest", type=Path, default=ARCHIVE)
    args = parser.parse_args()
    if args.study != "quiet-finish" and args.klad is None:
        parser.error("--klad is required for studies with Klad projects")
    audit(args.root, args.dest, args.study, args.klad.resolve(strict=True) if args.klad else None)
