"""Reopen archived hand-ins and build comparison sheets without running participant scripts."""

import argparse
import json
from pathlib import Path

from atelier import audit, impact
from impasto import Canvas
from PIL import Image, ImageDraw

ARMS = ("old", "new", "klad")


def row_impact(source, folder):
    """Match this trial's known row parameters, not a general stroke classifier."""
    canvas = Canvas.open(source / "art.impasto")
    widths = (
        {"熔岩河": 20}
        if source.name == "new0"
        else {"木桌": 26, "绿亚麻布": 18, "蓝釉罐": 20, "黄梨": 19}
    )
    ids = []
    for layer in canvas.layers():
        width = widths.get(layer["name"])
        if width is None or layer["group"]:
            continue
        for mark in canvas.operations(layer["id"], details=True):
            if mark["kind"] != "stroke" or not mark["has_selection"]:
                continue
            d = canvas.inspect(mark["id"])
            if d["size"] == width and (source.name == "new0" or len(d["points"]) == 2):
                ids.append(mark["id"])
    removed = canvas.snapshot(without=ids)
    removed.image().save(folder / (source.name + "-no-rows.png"))
    return {"count": len(ids), **impact(canvas.read(), removed.read())}


def sheets(root, out, klad):
    out.mkdir(exist_ok=True, parents=True)
    report = {}
    for stage in ("first", "final"):
        board = Image.new("RGB", (1216, 976), "#ede9e0")
        draw = ImageDraw.Draw(board)
        folder = out / stage
        for i in range(3):
            for j, arm in enumerate(ARMS):
                name = arm + str(i)
                source = root / stage / name
                x, y = j * 408, i * 328
                if not source.exists():
                    draw.text((x + 140, y + 150), "No matched hand-in", fill="#6d6661")
                    continue
                info = audit(source, folder, klad)
                if name in ("new0", "new1"):
                    info["without_rows"] = row_impact(source, folder)
                report[stage + "/" + name] = info
                print(stage, name, info["layers"], info["counts"], flush=True)
                with Image.open(folder / (name + ".png")) as image:
                    thumb = image.convert("RGBA").resize((400, 320), Image.Resampling.LANCZOS)
                    board.paste(thumb, (x, y), thumb)
        board.save(out / (stage + ".png"))
    (out / "audit.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--klad", default="klad")
    args = p.parse_args()
    sheets(args.root, args.out, args.klad)
