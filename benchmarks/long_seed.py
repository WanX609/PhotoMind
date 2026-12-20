"""Matching editable native underpaintings for the six-round painting study."""

import argparse
from pathlib import Path

from impasto import Canvas, geometry
from sail_compare import run_cli


def shapes():
    yield (
        "sky",
        [
            ("#7688a8", [(0, 0), (800, 0), (800, 520), (0, 520)]),
            ("#ffe2a6", geometry.ellipse(557, 184, 47, 47, steps=64)),
        ],
    )
    yield (
        "ridge",
        [
            (
                "#505779",
                [
                    (0, 170),
                    (98, 203),
                    (175, 172),
                    (345, 247),
                    (431, 214),
                    (491, 241),
                    (675, 161),
                    (800, 214),
                    (800, 290),
                    (0, 290),
                ],
            )
        ],
    )
    yield "sea", [("#346080", [(0, 277), (800, 277), (800, 520), (0, 520)])]
    yield (
        "cape",
        [
            (
                "#293448",
                [
                    (0, 252),
                    (101, 229),
                    (183, 230),
                    (239, 254),
                    (276, 255),
                    (302, 302),
                    (342, 358),
                    (429, 420),
                    (439, 520),
                    (0, 520),
                ],
            )
        ],
    )
    yield (
        "tower",
        [
            ("#e8d4b2", [(147, 105), (184, 105), (196, 234), (136, 234)]),
            ("#ae4840", [(144, 146), (188, 146), (190, 170), (142, 170)]),
            ("#242f43", [(141, 105), (190, 105), (190, 114), (141, 114)]),
            ("#ffce6b", [(150, 79), (181, 79), (181, 105), (150, 105)]),
            ("#293448", [(142, 79), (165, 62), (189, 79)]),
        ],
    )
    yield (
        "boat",
        [
            ("#241f33", [(548, 377), (658, 377), (639, 395), (569, 395)]),
            ("#ffdfb7", [(609, 292), (609, 372), (554, 372)]),
            ("#ce5043", [(614, 306), (614, 372), (653, 372)]),
        ],
    )


def seed(root, klad, *, layers=shapes, size=(800, 520), title="Last light"):
    a = root / "impasto"
    b = root / "klad"
    for folder in (a, b):
        folder.mkdir(parents=True, exist_ok=True)
    c = Canvas(*size)
    bundle = b / "art.klad"
    run_cli(klad, "new", bundle, "--width", size[0], "--height", size[1], "--layers", "1")
    ops = []
    with c.edit(title):
        for i, (name, items) in enumerate(layers()):
            if i:
                c.layer(name)
            else:
                c.configure(name=name)
            ops.append({"op": "add", "layer": {"kind": "vector", "id": name, "name": name}})
            for j, (color, pts) in enumerate(items):
                c.polygon(pts, color)
                path = "M" + " L".join(f"{x} {y}" for x, y in pts) + " Z"
                ops.append(
                    {
                        "op": "add",
                        "in": name,
                        "node": {"id": name + str(j), "type": "path", "d": path, "fill": color},
                    }
                )
    c.save(a / "art.impasto")
    c.export(a / "00.png")
    run_cli(klad, "apply", bundle, ops=ops)
    run_cli(klad, "export", bundle, "-o", b / "00.png")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("--klad", default="klad")
    args = p.parse_args()
    seed(args.root, args.klad)
