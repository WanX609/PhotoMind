"""Render only the public catalogue, source images and site template. No raw run folders."""

import argparse
import base64
import hashlib
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PUBLIC = ROOT / "experiments/evidence/three-studios"
ART = ROOT / "experiments/finals/three-studios"
SITE = HERE / "site"


def verified(path, expected):
    content = path.read_bytes()
    if hashlib.sha256(content).hexdigest() != expected:
        raise ValueError(f"Source image checksum mismatch: {path.name}")
    return content


def catalogue(complete):
    data = json.loads((PUBLIC / "results.json").read_bytes())
    images = {"reference": (HERE / "teton.jpg", data["sha"])}
    for trial in data["trials"]:
        name = trial["id"]
        if not re.fullmatch(r"0[1-9]-(pm|ar|kl)", name):
            raise ValueError(f"Invalid name {name}")
        if not trial["judgment"] or len(trial["judgment"]["ratings"]) != 3:
            raise ValueError(f"Missing panel {name}")
        images[f"{name}-mask"] = PUBLIC / f"{name}-change.png", trial["maskSha"]
        for stage in trial["stages"]:
            num = stage["stage"]
            key = f"{name}-{num}"
            source = ART / f"{name}.png" if num == 4 else PUBLIC / f"{key}.png"
            images[key] = source, stage["sha"]
    groups = {t["round"] for t in data["trials"]}
    for group in groups:
        trials = [t for t in data["trials"] if t["round"] == group]
        if sorted(t["engine"] for t in trials) != ["ar", "kl", "pm"]:
            raise ValueError(f"Missing painting in round {group}")
    if complete and (groups != {1, 2, 3} or len(images) != 46 or len(data["controls"]) != 18):
        raise ValueError("Incomplete archive")
    data["prompts"] = {
        k: (HERE / f"{k}.txt").read_text(encoding="utf-8") for k in ("prompt", "pm", "ar", "kl")
    }
    return data, images


def build(dest, offline=None, complete=True, videos=None):
    data, images = catalogue(complete)
    media = dest / "media"
    media.mkdir(parents=True, exist_ok=True)
    html = (SITE / "template.html").read_text(encoding="utf-8")
    for slot, name in [("/*STYLE*/", "style.css"), ("/*INTERACTIONS*/", "report.js")]:
        assert html.count(slot) == 1
        html = html.replace(slot, (SITE / name).read_text(encoding="utf-8"))
    assert html.count("__EVIDENCE__") == 1
    data["media"] = {}
    embedded = {}
    for key, (src, sha) in images.items():
        blob = verified(src, sha)
        path = media / src.name
        path.write_bytes(blob)
        data["media"][key] = path.relative_to(dest).as_posix()
        if offline:
            mime = "image/jpeg" if src.suffix == ".jpg" else "image/png"
            embedded[key] = "data:" + mime + ";base64," + base64.b64encode(blob).decode("ascii")

    movies = {}
    data["movies"] = {}
    if videos:
        for no in sorted({row["round"] for row in data["trials"]}):
            name = f"teton-r{no}-compare.mp4"
            raw = verified(videos / name, data["comparisons"][str(no)])
            (media / name).write_bytes(raw)
            data["movies"][str(no)] = f"media/{name}"
            if offline:
                movies[str(no)] = "data:video/mp4;base64," + base64.b64encode(raw).decode("ascii")

    def render(path):
        content = json.dumps(
            data, ensure_ascii=False, allow_nan=False, separators=(",", ":")
        ).replace("<", r"\u003c")
        path.write_text(html.replace("__EVIDENCE__", content), encoding="utf-8", newline="\n")
        print(path.name, path.stat().st_size, len(images), "images verified")

    render(dest / "index.html")
    if offline:
        data["media"] = embedded
        data["movies"] = movies
        html = html.replace(
            'href="guide/zh.html"', 'href="https://wanx609.github.io/PhotoMind/guide/zh.html"'
        )
        offline.parent.mkdir(parents=True, exist_ok=True)
        render(offline)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("dest", type=Path)
    p.add_argument("--standalone", type=Path)
    p.add_argument("--videos", type=Path, help="Folder of verified teton-rN-compare.mp4 files")
    p.add_argument(
        "--preview", action="store_true", help="Allow only fully finished rounds during development"
    )
    opts = p.parse_args()
    build(opts.dest, opts.standalone, not opts.preview, opts.videos)
