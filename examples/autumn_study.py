"""A separate, hand-authored retouch of the atelier oil study using editable brush rows."""

import argparse
from pathlib import Path

import numpy as np
from impasto import Canvas, geometry


def study(source, out):
    out.mkdir(parents=True, exist_ok=False)
    c = Canvas.open(source).draft()
    layers = {l["name"]: l["id"] for l in c.layers()}

    def contours(layer):
        return [
            c.inspect(m["id"])["points"]
            for m in c.operations(layers[layer])
            if m["kind"] == "polygon"
        ]

    jar = contours("蓝釉罐")[0]
    small, _, large, _ = contours("黄梨")
    palette = [
        (jar, "#85d6eb", "#100e30", 79, 30),
        (small, "#ffcc5d", "#803817", 63, 18),
        (large, "#ffef8e", "#8e421a", 65, 19),
    ]
    # Compare the same outlines on transparent ground. No vector underpainting in the second pass.
    for style in ("flat", "brush"):
        sheet = Canvas(800, 640)
        with sheet.edit(style):
            for pts, light, dark, angle, bend in palette:
                if style == "flat":
                    sheet.polygon(pts, dark)
                else:
                    sheet.brush_fill(
                        pts,
                        dark,
                        26,
                        brush="oil",
                        direction=angle,
                        bend=bend,
                        end_color=light,
                        pitch=5,
                        seed=47,
                        wet=0.12,
                    )
        sheet.save(out / (style + ".impasto"))
        sheet.image((170, 280, 665, 555)).save(out / (style + ".png"))
    old = c.snapshot()
    with c.edit("窗边的反光"):
        # Loosen the hard edge left by the first pass's triangular patch of light.
        bg = layers["深绿帷幔"]
        wedge = next(m for m in c.operations(bg) if m["kind"] == "polygon")
        c.update(wedge["id"], color=(190, 150, 70, 10))
        c.brush_fill(
            [(0, 0), (260, 0), (372, 240), (188, 410), (0, 422)],
            "#eab15f",
            85,
            pitch=31,
            direction=53,
            bend=20,
            brush="glaze",
            opacity=0.14,
            feather=42,
            layer=bg,
        )
        shade = layers["投影"]
        for x, y, rx, ry in [
            (271, 512, 86, 14),
            (516, 523, 68, 10),
            (594, 535, 59, 10),
            (415, 605, 80, 14),
        ]:
            c.stroke(
                [(x - rx, y), (x, y + 1), (x + rx, y)],
                "#1b0916",
                ry * 2,
                brush="soft",
                opacity=0.82,
                layer=shade,
            )
            c.stroke(
                [(x - rx * 0.8, y), (x, y + 4), (x + rx * 1.8, y + 9)],
                "#1c0b1a",
                ry * 2.8,
                brush="soft",
                opacity=0.51,
                layer=shade,
            )
        c.layer("釉面与果肉 · 排笔")
        for i, (pts, light, dark, angle, bend) in enumerate(palette):
            c.brush_fill(
                pts,
                dark,
                22,
                brush="oil",
                direction=angle,
                bend=bend,
                pitch=6,
                end_color=light,
                opacity=0.21,
                wet=0.06,
                seed=11 + i,
            )
            with c.selection(c.lasso(pts)):
                x, y = pts.min(axis=0)
                w, h = pts.max(axis=0) - (x, y)

                def stroke(points, color, size, brush="satin", opacity=0.6, frame=(x, y, w, h)):
                    x, y, w, h = frame
                    c.stroke(
                        geometry.smooth([(x + w * a, y + h * b) for a, b in points], 3),
                        color,
                        size * w,
                        brush=brush,
                        opacity=opacity,
                    )

                stroke(
                    [(0.12, 0.84), (0.46, 0.92), (0.85, 0.81), (1, 0.64)],
                    "#240e24",
                    0.37,
                    "soft",
                    0.68,
                )
                stroke([(0.67, 0.06), (0.88, 0.44), (0.95, 0.78)], dark, 0.46, "soft", 0.6)
                stroke([(0.42, 0.13), (0.28, 0.38), (0.21, 0.68)], light, 0.47, "soft", 0.65)
                stroke([(0.52, 0.05), (0.30, 0.29), (0.22, 0.5)], "#fff6bf", 0.11, opacity=0.63)
                stroke([(0.96, 0.49), (0.92, 0.76), (0.72, 0.93)], "#e9a25c", 0.11, opacity=0.39)
                stroke(
                    [(0.18, 0.88), (0.38, 0.95), (0.67, 0.96), (0.81, 0.87)],
                    "#ed8550",
                    0.075,
                    opacity=0.28,
                )
                if i == 0:
                    stroke(
                        [(0.32, 0.25), (0.23, 0.34), (0.18, 0.52)], "#d0faff", 0.11, "flat", 0.52
                    )
                    stroke([(0.18, 0.41), (0.17, 0.47)], "#fffddb", 0.045, "round", 0.95)
                    stroke(
                        [(0.33, 0.29), (0.23, 0.39), (0.21, 0.57)], "#ffffff", 0.032, opacity=0.94
                    )
                    stroke(
                        [(0.67, 0.12), (0.87, 0.35), (0.94, 0.68)], "#66bcbc", 0.045, opacity=0.67
                    )
                else:
                    rng = np.random.default_rng(16 + i)
                    pts2 = rng.uniform([x, y], [x + w, y + h], (94, 1, 2))
                    c.strokes(
                        pts2, (94, 45, 20, 135), rng.uniform(0.6, 2.1, len(pts2)), brush="round"
                    )
        c.stroke(geometry.ellipse(268, 300, 42, 10), "#e7d09f", 2.0, brush="satin", opacity=0.68)
        c.stroke([(226, 299), (239, 293), (265, 290)], "#fff6cd", 3, brush="satin")
        c.stroke(
            [(238, 314), (257, 317), (287, 317), (298, 314)],
            "#06162e",
            7,
            brush="soft",
            opacity=0.75,
        )
    c.save(out / "study.impasto")
    c.export(out / "study.png")
    d = Canvas.open(out / "study.impasto")
    np.testing.assert_array_equal(c.read(), d.read())
    d.undo()
    np.testing.assert_array_equal(old.read(), d.read())
    print("One reversible edit", old.changes(c.snapshot()))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("output", type=Path)
    a = p.parse_args()
    study(a.source, a.output)
