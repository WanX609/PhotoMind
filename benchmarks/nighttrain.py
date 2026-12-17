"""Reopen the Night Train checkpoints and publish unmodified renders and contact sheets."""

import argparse
import json
import shutil
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from time import perf_counter

import numpy as np
from impasto import Canvas
from long_study import validate
from PIL import Image


def search_cost(source):
    """Same 12 marks, same compact JSON separators, including IDs on both sides."""
    doc = Canvas.open(source)
    box = (183, 304, 284, 390)
    start = perf_counter()
    q = doc.find(box, layers="face")
    metadata_ms = (perf_counter() - start) * 1000
    details = [r for r in doc.operations("face", box=box, details=True) if r["id"] in q.ids]
    assert {r["id"] for r in details} == set(q.ids)
    start = perf_counter()
    visible = doc.find(box, layers="face", visible=True)
    visible_ms = (perf_counter() - start) * 1000

    def length(value):
        return len(json.dumps(value, separators=(",", ":"), ensure_ascii=False))

    return {
        "checked": q.checked,
        "visible": len(visible.ids),
        "details_chars": length(details),
        "find_chars": length(asdict(q)),
        "repr_chars": len(repr(q)),
        "metadata_ms": round(metadata_ms, 3),
        "visible_ms": round(visible_ms, 1),
    }


def audit(root, experiments, exe):
    out = experiments / "evidence/nighttrain"
    finals = experiments / "finals/nighttrain"
    for path in (out, finals):
        path.mkdir(exist_ok=True, parents=True)
    sheet = Image.new("RGB", (1004, 1254), "#dddddd")
    edits = Image.new("RGB", (1004, 1254), "#dddddd")
    report = {}
    details = Image.new("RGB", (1004, 808), "#dddddd")
    crops = Image.new("RGB", (1004, 608), "#dddddd")
    for y, style in enumerate(("paint", "anime")):
        for x, app in enumerate(("impasto", "klad", "edit")):
            tag = style + "-" + app
            engine = "klad" if app == "klad" else "impasto"
            folder = root / tag
            if app == "edit" and not folder.exists():
                continue
            last = 1 if app == "edit" else 6
            steps = Image.new("RGB", (968, 804), "#dddddd")
            previous = None
            old = {}
            rows = report[tag] = []
            for i in range(last + 1):
                source = folder / f"{i:02}.{engine}"
                geo = {}
                info, previous = validate(
                    engine, source, exe, previous, size=(800, 1000), regions={}, geometry=geo
                )
                if engine == "impasto":
                    c = Canvas.open(source)
                    info["marks_by_kind"] = dict(
                        Counter(c.inspect(k)["kind"] for k in previous["ids"])
                    )
                if i:
                    info["geometry_changed"] = sum(
                        old[k] != geo[k] for k in old.keys() & geo.keys()
                    )
                elif app == "edit":
                    assert (
                        source.read_bytes()
                        == (root / (style + "-impasto") / "06.impasto").read_bytes()
                    )
                else:
                    assert not previous["image"].any() and not info["marks"]
                old = geo
                rows.append(info)
                frame = Image.fromarray(previous["image"]).convert("RGB")
                if app == "edit":
                    if not i:
                        before = previous["image"]
                    else:
                        yy, xx = np.where((previous["image"] != before).any(axis=2))
                        if len(xx):
                            info["changed_bounds"] = [
                                int(xx.min()),
                                int(yy.min()),
                                int(xx.max() + 1),
                                int(yy.max() + 1),
                            ]
                            info["changed_pixels"] = len(xx)
                            left = min(550, max(0, int(xx.min() + xx.max()) // 2 - 125))
                            top = min(850, max(0, int(yy.min() + yy.max()) // 2 - 75))
                            for j, im in enumerate((before, previous["image"])):
                                crops.paste(
                                    Image.fromarray(im[top : top + 150, left : left + 250])
                                    .convert("RGB")
                                    .resize((500, 300), Image.Resampling.LANCZOS),
                                    (j * 504, y * 304),
                                )
                    edits.paste(
                        frame.resize((500, 625), Image.Resampling.LANCZOS), (i * 504, y * 629)
                    )
                elif i:
                    steps.paste(
                        frame.resize((320, 400), Image.Resampling.LANCZOS),
                        ((i - 1) % 3 * 324, (i - 1) // 3 * 404),
                    )
            if app != "edit":
                for j, top in enumerate((254, 535)):
                    details.paste(
                        frame.crop((100, top, 600, top + 200)), (x * 504, y * 406 + j * 202)
                    )
                shutil.copyfile(source.with_suffix(".png"), finals / (tag + ".png"))
                steps.save(out / (tag + "-rounds.png"))
                sheet.paste(frame.resize((500, 625), Image.Resampling.LANCZOS), (x * 504, y * 629))
            print(
                tag,
                info["layers"],
                info["marks_by_kind"],
                [(r["geometry_changed"], r["added"], r["previous_missing"]) for r in rows[1:]],
                flush=True,
            )
    sheet.save(out / "comparison.png")
    details.save(out / "details.png")
    if "paint-edit" in report and "anime-edit" in report:
        edits.save(out / "handoff.png")
        crops.save(out / "handoff-detail.png")
    (out / "audit.json").write_text(json.dumps(report, indent=2) + "\n", "utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--experiments", type=Path, default=Path("experiments"))
    parser.add_argument("--klad", default="klad")
    parser.add_argument(
        "--portrait", type=Path, help="Optional vision/paint-impasto/00.impasto fixture"
    )
    args = parser.parse_args()
    audit(args.root, args.experiments, args.klad)
    if args.portrait:
        (args.experiments / "evidence/nighttrain/search.json").write_text(
            json.dumps(search_cost(args.portrait), indent=2) + "\n", "utf8"
        )
