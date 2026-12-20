"""Find the two marks on an illustrated eye using only a coordinate, then retouch them."""

import argparse
import json
from pathlib import Path

from impasto import Canvas


def probe(canvas, x, y):
    """Check each overlapping candidate in isolation. No changes are committed."""
    source = canvas.sample(x, y)
    total = 0
    changed = []
    for layer in reversed(canvas.layers()):
        if layer["group"]:
            continue
        candidates = canvas.operations(layer["id"], box=(x, y, x + 1, y + 1))
        for mark in reversed(candidates):
            total += 1
            test = canvas.sample(x, y, without=mark["id"])
            if test != source:
                changed.append(
                    {
                        "layer": layer["name"],
                        "kind": mark["kind"],
                        "id": mark["id"],
                        "without_rgba": test,
                    }
                )
    return {"point": (x, y), "rgba": source, "candidates": total, "changed": changed}


def run(project, folder):
    c = Canvas.open(project)
    before = c.snapshot()
    report = probe(c, 756, 701)
    # This painting has one round dab and one four-pointed glint at the chosen pixel.
    # Different artwork will need a different decision about what to edit.
    (dot,) = [row["id"] for row in report["changed"] if row["kind"] == "stroke"]
    (flare,) = [row["id"] for row in report["changed"] if row["kind"] == "polygon"]
    hidden = c.snapshot(without=[dot, flare])
    report["without_both"] = before.changes(hidden)
    assert c.version == before.version
    with c.edit("Move and soften the visible light"):
        c.update(dot, size=18, color="#fff0ad")
        c.transform([dot, flare], translate=(-21, 9))
    after = c.snapshot()
    box = (610, 600, 905, 829)
    report["after_edit"] = before.changes(after)
    report["changed_outside_eye"] = (
        report["after_edit"]["count"] - before.changes(after, box)["count"]
    )
    assert report["changed_outside_eye"] == 0
    assert c.sample(*report["point"], revision=before.version) == report["rgba"]
    assert c.undo() == before.version
    assert c.snapshot().changes(before)["count"] == 0
    width, height = box[2] - box[0], box[3] - box[1]
    sheet = Canvas(width * 3 + 12, height)
    sheet.fill("#10182c")
    for index, snapshot in enumerate((before, hidden, after)):
        sheet.paste(snapshot.image(box), ((width + 6) * index, 0))
    folder.mkdir(parents=True, exist_ok=True)
    sheet.export(folder / "trace-eye.png")
    (folder / "trace-eye.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path(".artifacts/trace"))
    args = parser.parse_args()
    print(json.dumps(run(Path("gallery/summer.impasto"), args.output), indent=2))
