"""Controlled study: a flat underpainting, curved brush passes, then wet edges and glints."""

import argparse
from pathlib import Path

import numpy as np
from impasto import Canvas, geometry

LEFT = "M147 60 C160 90 151 108 120 131 C73 172 96 235 128 271"
RIGHT = "M225 60 C212 90 221 108 252 131 C299 172 276 235 244 271"
PALETTE = [
    "#17374f",
    "#337c93",
    "#9dc7bb",
    "#63afbf",
    "#2b7991",
    "#23516b",
    "#12324d",
    "#182739",
    "#65424a",
]


def study(out):
    out.mkdir(exist_ok=True, parents=True)
    c = Canvas(400, 320)
    outline = geometry.path(LEFT) + geometry.path(RIGHT)[::-1]
    with c.edit("Underpainting"):
        c.gradient((20, 0), (370, 255), "#797452", "#19282b")
        c.polygon([(0, 230), (400, 220), (400, 320), (0, 320)], "#9d6846")
        c.ellipse(265, 267, 140, 20, "#44282a")
        c.filter("blur", 6)
        c.layer("Porcelain")
        body = c.polygon(outline, "#245574")
        c.ellipse(186, 269, 58, 9, "#193a51")
        c.ellipse(186, 61, 40, 9, "#9bb6ab")
        c.ellipse(186, 60, 36, 6, "#0e2637")
    c.export(out / "base.png")
    view = c.view((72, 35, 300, 293), size=325)
    with c.edit("Turn the form"):
        ids = c.flow_fill(LEFT, RIGHT, PALETTE, 14, brush="oil", pitch=2.9, seed=94, wet=0.14)
        c.push([body, *ids], (99, 198), (-8, 3), 54)
        c.ellipse(186, 61, 40, 9, "#8ba9a5")
        c.ellipse(186, 60, 37, 6, "#112838")
    c.export(out / "rows.png")
    with c.edit("Reflected light"):
        with c.selection(c.lasso(outline)):
            c.blend_edge("M150 124 Q116 169 135 223", 19, reach=11, strength=0.43)
            for path, color, width, opacity in [
                ("M128 237 Q190 271 262 227", "#c38863", 23, 0.25),
                ("M118 226 Q186 274 267 217", "#e09c66", 5, 0.45),
                ("M132 141 Q155 120 165 108", "#f9eed0", 12, 0.58),
                ("M139 147 Q125 162 124 186", "#ddffed", 18, 0.47),
                ("M128 171 Q125 182 126 192", "#faffe8", 5, 0.97),
                ("M250 138 Q280 176 263 213", "#c29c83", 4, 0.7),
                ("M150 98 Q185 108 222 98", "#0e3859", 6, 0.55),
                ("M150 101 Q185 113 222 101", "#f2d799", 2, 0.53),
            ]:
                c.stroke(
                    geometry.path(path), color, width, brush="filbert", opacity=opacity, taper=0.25
                )
        c.stroke(geometry.path("M149 59 Q158 52 181 53"), "#fff4c9", 3, brush="ink")
        c.stroke(geometry.path("M147 62 Q162 71 195 69"), "#f1f0cc", 2, brush="ink")
        f = c.filter("contrast", 1.12)
    c.tune(f, 1.06)
    c.export(out / "final.png")
    view.compare().save(out / "compare.png")
    c.save(out / "glaze.impasto")
    d = Canvas.open(out / "glaze.impasto")
    np.testing.assert_array_equal(c.read(), d.read())
    for _ in range(3):
        d.undo()
    np.testing.assert_array_equal(view.image(), d.view((72, 35, 300, 293), size=325).image())


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    study(p.parse_args().out)
