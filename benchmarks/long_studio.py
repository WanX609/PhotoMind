"""Audit the original or extracted six-round projects without reading generation scripts."""

import argparse
import hashlib
import json
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from impasto import Canvas
from PIL import Image
from studio_studies import sheet

ROOT = Path(__file__).resolve().parents[1]
HOME = ROOT / ".artifacts/studies/long-studio"
SCENES = ("train", "glass", "canal")
ARMS = ("old", "new", "klad", "same")
CROPS = {
    "train": (0, 118, 450, 568),
    "glass": (350, 120, 800, 570),
    "canal": (210, 112, 660, 562),
}


def rgba(path):
    with Image.open(path) as im:
        assert im.size == (864, 576)
        return im.convert("RGBA")


def delta(a, b):
    changed = np.any(np.asarray(a) != np.asarray(b), axis=2)
    return {"pixels": int(changed.sum()), "bounds": Image.fromarray(changed).getbbox()}


def describe(old, new):
    adds = new.keys() - old.keys()
    removed = old.keys() - new.keys()
    edits = {k for k in new.keys() & old.keys() if new[k] != old[k]}
    return {"added": len(adds), "removed": len(removed), "edited": len(edits)}


def read_native(path):
    c = Canvas.open(path)
    versions = c.recent_versions(6)
    assert len(versions) == 6
    for rev in versions:
        nodes = c._history[rev].state.nodes
        marks = {m.id: m for layer in nodes.values() for block in layer.blocks for m in block}
        yield c.image(revision=rev), marks, len(nodes)


def read_klad(exe, base, scene):
    # Klad may populate caches on read. Work on isolated copies.
    versions = ["01", "02", "art", "next/04", "next/05", "next/art"]
    with TemporaryDirectory(dir=HOME) as work:
        for i, name in enumerate(versions):
            item = Path(work) / f"{i}.klad"
            shutil.copytree(base / (name + ".klad"), item)

            def command(op, *args, project=item):
                return subprocess.run(
                    [exe, op, project, *args],
                    check=True,
                    capture_output=True,
                    encoding="utf8",
                    timeout=100,
                ).stdout

            png = item.with_suffix(".png")
            command("export", "--background", "-o", png)
            im = rgba(png)
            if scene == "canal":
                objects = json.loads(command("show", "c4"))["nodes"]
            else:
                objects = json.loads(command("strokes", "l1", "--json"))["strokes"]
            marks = {m["id"]: m for m in objects}
            assert len(marks) == len(objects)
            layers = json.loads((item / "doc.json").read_text("utf8"))["layers"]
            yield im, marks, len(layers)


def audit(root, exe, scene, arm):
    base = root / f"{scene}-{arm}"
    prefix = root / f"{scene}-old" if arm == "same" else base
    frames = [rgba((prefix if r <= 3 else base / "next") / f"{r:02}.png") for r in range(1, 7)]
    assert frames[2].tobytes() == rgba(base / "next/03.png").tobytes()
    if arm == "klad":
        results = read_klad(exe, base, scene)
    else:
        results = read_native(base / "next/art.impasto")
        doc = Canvas.open(prefix / "art.impasto")
        assert doc.image().tobytes() == frames[2].tobytes()
    marks = []
    details = []
    for i, (frame, (im, ops, layers)) in enumerate(zip(frames, results, strict=True)):
        if frame.tobytes() != im.tobytes():
            raise ValueError((scene, arm, i + 1, delta(frame, im)))
        part = {
            "step": i + 1,
            "rgba_sha256": hashlib.sha256(frame.tobytes()).hexdigest(),
            "layers": layers,
            "objects": len(ops),
        }
        if i:
            part.update(delta(frames[i - 1], frame), **describe(marks[-1], ops))
        marks.append(ops)
        details.append(part)
    last = {"steps": details}
    if scene == "train":
        upper, lower = (0, 0, 864, 400), (0, 400, 864, 576)
        last["headlamp_vs_04"] = delta(frames[3].crop(upper), frames[5].crop(upper))
        last["ground_vs_05"] = delta(frames[4].crop(lower), frames[5].crop(lower))
        clock = (600, 0, 864, 260)
        last["clock_box_vs_04"] = delta(frames[3].crop(clock), frames[5].crop(clock))
    if scene == "glass":
        restored = [k for k in marks[4] if k in marks[5] and marks[4][k] != marks[5][k]]
        last.update(
            updated=len(restored),
            exactly_from_third=sum(marks[2].get(k) == marks[5][k] for k in restored),
        )
    if scene == "canal":
        last["original_unchanged"] = sum(marks[5].get(k) == m for k, m in marks[2].items())
        last["original_total"] = len(marks[2])
        # Compare the order of the old IDs only. An insertion must not count as a reorder.
        old = list(marks[2])
        kept = [k for k in marks[5] if k in marks[2]]
        last["original_order_kept"] = old == kept
        if len(old) == len(kept):
            last["indices_changed"] = sum(a != b for a, b in zip(old, kept, strict=True))
    return last, frames


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--klad", required=True, type=Path)
    p.add_argument("--source", default=HOME, type=Path)
    p.add_argument("--dest", type=Path, default=HOME / "checks")
    args = p.parse_args()
    exe = args.klad.resolve(strict=True)
    dest = args.dest
    dest.mkdir(exist_ok=True, parents=True)
    data = {}
    for scene in SCENES:
        rows = []
        for arm in ARMS:
            info, frames = audit(args.source, exe, scene, arm)
            name = f"{scene}-{arm}"
            data[name] = info
            print(name, "6 OK", {k: v for k, v in info.items() if k != "steps"}, flush=True)
            rows.append(frames)
        assert all(
            data[f"{scene}-old"]["steps"][i] == data[f"{scene}-same"]["steps"][i] for i in range(3)
        )
        shutil.copyfile(args.source / f"{scene}-old" / "03.png", dest / f"{scene}-base.png")
        sheet([im for row in rows[:3] for im in row], 6, dest / f"{scene}-rounds.png", 350)
        sheet(
            [im.crop(CROPS[scene]) for row in rows for im in row[2:]],
            4,
            dest / f"{scene}-detail.png",
            300,
        )
        sheet(
            [rows[0][2], *[rows[i][j] for j in range(3, 6) for i in (0, 3)]],
            7,
            dest / f"{scene}-handoff.png",
            270,
        )
        if scene == "train":
            sheet(
                [im.crop((585, 0, 864, 250)) for row in rows for im in row[2:4]],
                2,
                dest / "clocks.png",
                275,
            )
    (dest / "replay.json").write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf8"
    )


if __name__ == "__main__":
    main()
