"""Anemones • a stroke-only study with dual-loaded brushes on a woven texture."""

from math import cos, pi, sin

import numpy as np
from impasto import Brush
from studio import Studio, mix, path, tone

s = Studio(1420, 904, 175)
c, r, pick = s.c, s.u, s.pick
L = s.stroke
y, x = np.mgrid[0:48, 0:48]
weave = np.uint8(
    np.clip(
        215 + 22 * np.cos(x * pi / 2) + 27 * np.sin(y * pi / 3) + 13 * np.sin((x + y) * pi / 4),
        0,
        255,
    )
)
petal = Brush.preset(
    "filbert",
    bristles=70,
    hardness=0.98,
    flow=0.77,
    aspect=0.72,
    spacing=0.048,
    variation=0.04,
    depletion=0.22,
).with_texture(weave, strength=0.45)
fine = Brush.preset("dry", spacing=0.09, flow=0.75, hardness=0.87, bristles=44, aspect=0.93)


def shape(curve, col, alt, w, tip=petal, peak=0.55, start=0.06, end=0.015, **kw):
    pts = path(*curve)
    t = np.linspace(0, 1, len(pts))
    pressure = np.where(t < peak, t / peak, (1 - t) / (1 - peak))
    pressure = np.clip(np.sin(pressure * pi / 2), 0, 1) ** 0.84
    pressure = np.minimum(1, pressure + np.interp(t, [0, peak, 1], [start, 0, end]))
    return L(col, w, *curve, brush=tip, secondary=alt, pressure=pressure, **kw)


def background():
    c.configure(name="Prussian blue")
    with c.batch("Ground"):
        c.gradient((190, 30), (1100, 756), "#316367", "#131e2d", radial=True)
        for step in [1, 2]:
            for _ in range(2300):
                x = r(-25, 1460)
                y = r(-25, 935)
                sky = mix("438387", "12172a", min(1, (x + y * 0.87) / 1700 + r(-0.22, 0.22)))
                s.mark(x, y, r(-44, 16), r(-125, -14), r(8, 63) / step, tone(sky, r(-17, 13)))
            s.flush("dry", spacing=0.22, opacity=0.28, aspect=0.82)
        for _ in range(950):
            x = r(0, 1420)
            y = r(5, 890)
            s.mark(x, y, r(-12, 12), r(-16, 4), r(1, 5), pick(["f7d58a", "6caa91", "4d879d"]))
        s.flush("dry", opacity=0.58)


def plants():
    s.layer("Stems • double-loaded olive green")
    with c.batch():
        for start, controls, w in [
            ((452, 978), (560, 652, 382, 647, 362, 403), 21),
            ((544, 977), (600, 674, 825, 407, 832, 292), 16),
            ((838, 910), (806, 739, 1013, 747, 1072, 570), 17),
            ((598, 936), (610, 457, 967, 134, 1145, 190), 11),
            ((308, 943), (230, 671, 137, 790, 126, 578), 9),
            ((514, 967), (574, 732, 755, 725, 680, 629), 12),
            ((957, 944), (1117, 851, 1380, 563, 1286, 408), 13),
        ]:
            L("19332e", w + 6, start, controls, brush="filbert")
            L("dbd571", w, start, controls, brush=petal, secondary="1a483c")
        for start, controls, w in [
            ((446, 787), (209, 785, 238, 638, 80, 674), 88),
            ((489, 804), (312, 736, 265, 632, 323, 589), 96),
            ((456, 736), (421, 512, 597, 584, 596, 382), 99),
            ((277, 803), (135, 842, 122, 712, -47, 851), 97),
            ((533, 648), (625, 550, 573, 418, 708, 403), 47),
            ((684, 642), (705, 423, 917, 505, 956, 380), 72),
            ((1011, 422), (945, 298, 1067, 289, 1082, 219), 78),
            ((771, 519), (877, 341, 1022, 495, 1086, 336), 94),
            ((353, 442), (297, 309, 161, 349, 50, 246), 73),
            ((1005, 769), (1220, 731, 1324, 733, 1450, 498), 101),
            ((1108, 760), (1230, 620, 1411, 821, 1490, 749), 99),
            ((845, 899), (712, 816, 856, 581, 790, 523), 111),
            ((497, 879), (684, 670, 736, 883, 856, 687), 117),
            ((900, 919), (981, 778, 1186, 884, 1310, 710), 90),
            ((274, 916), (153, 909, 31, 775, -47, 827), 90),
            ((483, 857), (347, 932, 216, 821, 144, 859), 78),
            ((412, 658), (373, 364, 120, 581, 85, 491), 75),
            ((557, 727), (505, 577, 633, 591, 670, 523), 66),
            ((665, 618), (620, 382, 758, 215, 647, 38), 61),
        ]:
            shade = pick(["163d39", "152735", "1b292d", "294939", "1e4940"])
            glow = pick(["a4b961", "93b470", "97c491", "e8cf61", "4d9d89", "84914e"])
            shape([start, controls], shade, glow, w, peak=r(0.34, 0.66))
            shape([start, controls], shade, "99b775", w * 0.12, tip=fine, peak=0.64)
            if w >= 85:
                points = path(start, controls)
                for j in range(2, 18, 3):
                    x, y = points[j]
                    end = points[j + 5]
                    dx = end[0] - x
                    dy = end[1] - y
                    L(
                        "aac26e",
                        r(1.4, 5),
                        (x, y),
                        (x + dx * 0.66 - dy * 0.25, y + dy * 0.66 + dx * 0.25),
                        brush="ink",
                        opacity=0.42,
                    )
    s.layer("Wild bells")
    with c.batch():
        for x, y, a, col in [
            (126, 558, -1.31, "ff8759"),
            (1152, 191, 0.37, "ffe6c2"),
            (681, 612, -1.83, "ec6c47"),
            (1284, 390, -1.95, "f2ae7f"),
        ]:
            for i in range(8):
                direction = a + (i - 4) * 0.22
                L(
                    mix("a53244", col, i / 7),
                    r(19, 37),
                    (x, y),
                    (x + cos(direction) * 45, y + sin(direction) * 41),
                    brush=petal,
                    secondary="faf6b6",
                    pressure=[0.23, 1],
                )
            L(
                "294639",
                38,
                (x - 34 * cos(a), y - 34 * sin(a)),
                (x, y),
                brush=petal,
                secondary="bbc250",
                pressure=[0.4, 1],
            )
        for x, y in [(148, 412), (560, 186), (905, 552), (1315, 595), (507, 715), (962, 843)]:
            L("97b568", 4, (x - 110, y + 260), (x + 90, y + 148, x - 16, y + 51, x, y), brush="ink")
            for _ in range(23):
                dx = r(-38, 35)
                dy = r(-62, 23)
                L("9aa04b", 2, (x, y + 12), (x + dx, y + dy), brush="ink")
                L(pick(["e37524", "f5b146", "ffd765"]), r(4, 10), (x + dx, y + dy), brush="filbert")


def blossom(cx, cy, rx, sy, angle, petals, colors, label):
    s.layer(label)

    def xy(a, dist):
        x = dist * rx * cos(a)
        y = dist * rx * sy * sin(a)
        return cx + x * cos(angle) - y * sin(angle), cy + x * sin(angle) + y * cos(angle)

    with c.batch("Underpetals"):
        for j in range(petals):
            a = j * 2 * pi / petals
            curve = [xy(a, 0.04), (*xy(a + 0.17, 0.42), *xy(a - 0.29, 0.78), *xy(a, 0.89))]
            shape(curve, colors[0], colors[1], rx * 0.76, peak=0.68, start=0.25, end=0.68)
    s.layer(label + " • petals")
    with c.batch("Top petals"):
        for j in range(petals):
            a = j * 2 * pi / petals + 0.27 + r(-0.09, 0.09)
            turn = r(-0.35, 0.35)
            length = r(0.88, 1.05)
            lit = 0.35 - 0.5 * sin(a + 0.43)
            base = mix(colors[1], colors[2], lit)
            highlight = mix(colors[2], colors[3], lit + 0.16)
            curve = [xy(a, 0.04), (*xy(a + turn, 0.28), *xy(a - 0.28, 0.74), *xy(a, length))]
            shape(curve, colors[0], base, rx * 0.77, peak=0.7, start=0.22, end=0.49)
            for i in range(13):
                delta = (i - 6) * 0.05
                d = length + r(-0.08, 0.07) - 0.23 * abs(delta)
                start = xy(a + turn + delta, 0.16)
                end = xy(a + delta, d)
                curve = [start, (*xy(a + turn + delta, 0.41), *xy(a + delta - 0.13, 0.64), *end)]
                col = base if i < 9 else colors[1]
                shape(
                    curve,
                    tone(col, r(-9, 9)),
                    highlight,
                    rx * r(0.073, 0.24),
                    peak=0.76,
                    end=r(0.12, 0.94),
                )
                if i % 2 == 0:
                    shape(
                        curve,
                        colors[0],
                        base,
                        rx * 0.073,
                        tip=fine,
                        peak=0.29,
                        end=0.19,
                        opacity=0.66,
                    )
                    L(
                        highlight,
                        rx * 0.031,
                        xy(a + delta - 0.04, d + 0.01),
                        end,
                        xy(a + delta + 0.06, d - 0.04),
                        brush="filbert",
                    )
            for _ in range(28):
                delta = r(-0.34, 0.31)
                d = length + r(-0.15, 0.063) - abs(delta) * 0.29
                x, y = xy(a + delta, d)
                s.mark(
                    x,
                    y,
                    rx * 0.042 * cos(a),
                    rx * 0.051 * sin(a),
                    r(1, 8),
                    pick([highlight, colors[3], base]),
                )
            s.flush("dry", opacity=0.79)
    s.layer(label + " • heart")
    with c.batch("Pollen"):
        L(
            "28182b",
            rx * 0.58,
            (cx, cy),
            brush=petal,
            aspect=sy,
            angle=angle * 180 / pi,
            secondary="461a3c",
        )
        for _ in range(182):
            a = r(0, 2 * pi)
            d = r(0.23, 0.4)
            L("302337", r(1, 5), xy(a, 0.06), xy(a, d), brush="ink")
            x, y = xy(a, d)
            s.mark(
                x, y, r(-3, 4), r(-5, 1), r(2, 9), pick(["ffbc48", "f29125", "ffea7a", "543231"])
            )
        s.flush("filbert", opacity=0.94)
        for _ in range(320):
            a = r(0, 2 * pi)
            d = r(0.03, 0.23)
            x, y = xy(a, d)
            s.mark(
                x,
                y,
                r(-2, 3),
                r(-5, 2),
                r(2, 10),
                mix("1d192a", "824742", r(0.02, 0.8) - 0.28 * sin(a)),
            )
        s.flush("filbert")
        for _ in range(60):
            x, y = xy(r(pi, 2 * pi), r(0.03, 0.16))
            s.mark(x, y, r(-1, 3), r(-4, 1), r(1, 5), pick(["df9759", "d1a950", "ffc35c"]))
        s.flush("filbert")


if __name__ == "__main__":
    background()
    plants()
    blossom(804, 278, 201, 0.79, -0.4, 8, ["a33251", "f1655e", "fd9976", "ffe6a1"], "Persimmon")
    blossom(363, 369, 237, 0.86, 0.23, 9, ["6b496e", "b99caf", "ffe5c8", "fffac8"], "Ivory")
    blossom(1078, 567, 179, 0.84, -0.76, 8, ["912c56", "db3352", "ff6874", "ffc87a"], "Rose")
    s.save("anemones")
