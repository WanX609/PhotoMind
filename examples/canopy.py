"""One generated canopy, two independent highlights and one controlled rerun."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import numpy as np
from impasto import Canvas


def make_tree():
    c = Canvas(960, 720)
    background = c.active
    with c.edit("Lake"):
        c.configure(name="背景")
        c.gradient((415, 55), (481, 560), "#609bb9", "#ffedb6")
        c.ellipse(645, 272, 79, 79, "#fff6c5")
        c.polygon(
            [
                (0, 382),
                (102, 420),
                (286, 386),
                (527, 490),
                (910, 338),
                (960, 359),
                (960, 550),
                (0, 550),
            ],
            "#769b98",
        )
        with c.selection((0, 495, 960, 720)):
            c.gradient((0, 495), (0, 720), "#97c3b5", "#264a56")
        rng = np.random.default_rng(9)
        p = rng.uniform((-80, 500), (980, 720), (1450, 2))
        c.strokes(np.stack((p, p + [34, -1]), axis=1), "#fff6be", 3, brush="dry", opacity=0.68)
        c.polygon([(0, 616), (248, 590), (504, 600), (884, 662), (960, 723), (0, 723)], "#374740")
        c.strokes(
            np.stack((p + [0, 120], p + [18, 111]), axis=1),
            "#b5a453",
            7,
            brush="filbert",
            opacity=0.76,
        )
    trunk = c.layer("树干")
    with c.edit("Branches"):
        c.stroke(
            [(404, 632, 1), (441, 471, 0.7), (402, 380, 0.47), (429, 170, 0.16)], "#452c29", 42
        )
        c.stroke(
            [(404, 632, 1), (441, 471, 0.73), (402, 380, 0.45), (429, 170, 0.14)],
            "#492e29",
            76,
            brush="filbert",
            secondary="#be7441",
        )
        for x, y in [
            (182, 241),
            (262, 153),
            (362, 205),
            (512, 142),
            (641, 321),
            (612, 275),
            (313, 367),
        ]:
            c.stroke(
                [(424, 454, 0.95), ((x + 426) / 2, 376, 0.65), (x, y, 0.06)],
                "#4a2c2b",
                29,
                brush="filbert",
                secondary="#9f663d",
            )
    crown = c.layer("树冠")
    return c, background, trunk, crown


def leaves(c, count, replace=None):
    rng = np.random.default_rng(612)
    with c.batch("秋叶", replace=replace, base=c.version) as batch:
        # Read after entering the replacement. Old generated leaves are already absent.
        clusters = np.array(
            [(285, 275), (395, 168), (522, 217), (393, 315), (581, 324), (200, 319)]
        )
        mid = clusters[rng.integers(0, len(clusters), count)]
        offsets = rng.normal(0, [59, 43], (count, 2)).clip([-124, -102], [124, 102])
        points = mid + offsets
        light = c.sample_many(points)[:, :3].astype(float)
        palette = np.array(
            [
                [95, 39, 40],
                [161, 53, 30],
                [211, 77, 17],
                [247, 137, 18],
                [255, 196, 46],
                [255, 234, 112],
            ]
        )
        level = np.clip(
            np.rint(2.8 + offsets[:, 0] / 75 - offsets[:, 1] / 40 + rng.normal(0, 0.85, count)),
            0,
            5,
        )
        colors = (palette[level.astype(int)] * 0.91 + light * 0.09).astype("u1")
        tips = points + rng.uniform((-9, -17), (23, 5), points.shape)
        c.strokes(
            np.stack([points, tips], axis=1),
            colors,
            rng.uniform(7, 26, count),
            brush="filbert",
            spacing=0.18,
            seed=48,
        )
    return batch.id


def run(folder: Path):
    folder.mkdir(parents=True, exist_ok=True)
    c, sky, wood, crown = make_tree()
    lower = {key: c.read(layer=key) for key in (sky, wood)}
    original = leaves(c, 3000)
    with c.edit("两片亮叶"):
        a = c.stroke([(522, 143), (543, 139)], "#fff6b8", 12, brush="ink")
        b = c.stroke([(530, 151), (546, 147)], "#ffe289", 8, brush="ink")
        c.tag("高光", [a, b])
    dense = c.version
    assert leaves(c, 2000, replace=original) == original
    assert [op["id"] for op in c.operations(crown)[-2:]] == [a, b]
    assert all(np.array_equal(c.read(layer=k), pixels) for k, pixels in lower.items())
    thin = c.version
    after = c.snapshot()
    c.undo()
    project = folder / "canopy.impasto"
    c.save(project)
    del c

    reopened = Canvas.open(project)
    assert reopened.version == dense and len(reopened.operations(crown)) == 3002
    assert reopened.redo() == thin and len(reopened.operations(crown)) == 2002
    assert reopened.tags()["高光"] == (a, b)
    assert reopened.snapshot().changes(after)["count"] == 0
    reopened.save(project)
    reopened.export(folder / "dense.png", revision=dense)
    reopened.export(folder / "thin.png")
    return reopened


if __name__ == "__main__":
    base = Path(".artifacts/canopy")
    base.mkdir(exist_ok=True, parents=True)
    # Give each execution its own destination so a prior edited study survives.
    out = base / uuid4().hex[:12]
    artwork = run(out)
    print(f"{out.resolve()}    3002 -> {len(artwork.operations())}    {artwork.render_stats()}")
