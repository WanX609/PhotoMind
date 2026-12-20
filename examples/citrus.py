"""Still life in blue and gold. Analytic light fields drive editable oil strokes."""

import math
from math import cos, exp, pi, sin, sqrt

import numpy as np
from impasto import Canvas
from studio import Studio, mix, palette, tone

S = Studio(1600, 1400, 1948)
c, u, pick = S.c, S.u, S.pick
poly, line, oval, mark, flush = S.poly, S.stroke, S.oval, S.mark, S.flush
W, H = c.size


def plume(x, y, size, angle, col, lean=1.2):
    d = size * lean * u(0.6, 1.4)
    a = cos(angle) * d * 0.5
    b = sin(angle) * d * 0.5
    mark(x - a, y - b, 2 * a, 2 * b, size, tone(col, u(-6, 6)))


def ground():
    c.configure(name="Burnt umber")
    with c.batch("Thin scumble"):
        c.gradient((1255, 280), (200, 1027), "#505036", "#0c1b23", radial=True)
        for layer in range(2):
            for _ in range(3000 if not layer else 8000):
                x, y = u(-65, 1680), u(-100, 898)
                f = exp(-(((x - 1210) / 550) ** 2) - ((y - 359) / 617) ** 2)
                q = (
                    sin(x * 0.013 + y * 0.01)
                    + sin(y * 0.018 - x * 0.001)
                    + sin(y * 0.023 + x * 0.026)
                )
                value = f * 0.65 + 0.2 * (y / 780) + 0.033 * q + u(-0.096, 0.083)
                color = palette(["101a20", "1c2929", "33382d", "5c5336", "796338"], value)
                plume(x, y, u(26, 96) if not layer else u(10, 43), u(-1.8, -1.1), color, 1.75)
            flush(
                "filbert" if not layer else "dry",
                opacity=0.82 if not layer else 0.53,
                spacing=0.2,
                variation=0.16,
                aspect=0.64,
            )
        for _ in range(310):
            x = u(0, 1600)
            mark(
                x,
                u(320, 796),
                u(-14, 4),
                -u(50, 370),
                u(0.6, 7),
                pick(["bca162", "24423d", "d08c51", "3a4841"]),
            )
        flush("dry", opacity=0.098)
    S.layer("Walnut")
    with c.batch("Table"):
        poly("704529", (-1, 825), (W, 778), (W, H), (0, H))
        for _ in range(5900):
            x, y = u(-75, 1650), u(820, 1450)
            y -= 0.028 * x
            t = 0.93 - 0.00046 * x + 0.14 * sin(y * 0.063 + x * 0.0016) + u(-0.15, 0.12)
            col = palette(["292425", "643426", "94502a", "c07937", "f0b861"], t)
            mark(x, y, u(13, 180), u(-8, 1), u(2, 35), col)
        flush("filbert", opacity=0.93, spacing=0.21, aspect=0.63, variation=0.12)
        for _ in range(1200):
            x = u(-50, 1600)
            y = u(848, H + 50) - x * 0.03
            mark(
                x,
                y,
                u(10, 125),
                u(-3.5, 0),
                u(0.9, 5),
                pick(["ffd282", "713e24", "4c241d", "c04b27"]),
            )
        flush("dry", opacity=0.65)
    S.layer("Bunched linen")
    with c.batch("Cloth"):

        def hem(x):
            return 924 + 0.376 * x - 95 * exp(-(((x - 248) / 353) ** 2)) + 18 * sin(x * 0.019)

        poly("405256", *[(x, hem(x) + 10) for x in range(-5, 1540, 8)], (1540, 1401), (0, 1401))
        for _ in range(12300):
            x, y = u(-70, 1540), u(838, 1440)
            edge = hem(x)
            if y < edge:
                continue
            s = y + 0.29 * x + 27 * sin(x * 0.008 - y * 0.007) - 0.00048 * x * x
            k = (
                sin(s * 0.033)
                + 0.58 * sin(s * 0.054)
                + 0.37 * sin(s * 0.088)
                + 0.14 * sin(s * 0.21)
            )
            t = 0.46 + 0.22 * k + 0.00023 * (560 - x)
            # shadows in the folds lie on the far side of bright crests
            col = palette(["101d26", "263841", "4c6565", "829084", "bcb591", "fce2a5"], t)
            plume(x, y, u(7, 36), u(-0.43, -0.1) + x * 0.00067, tone(col, u(-8, 9)), 1.86)
        flush("filbert", grain=0.3, opacity=0.93, bristles=28, spacing=0.19)
        for j in range(80):
            x = u(0, 1320)
            mark(
                x,
                hem(x) + u(-2, 6),
                20,
                hem(x + 20) - hem(x),
                u(1, 5),
                pick(["c1c8a1", "7b8b7a", "1b353b"]),
            )
        flush("dry", opacity=0.85)

    S.layer("Contact and cast shadows", mode="multiply")
    with c.batch():
        for x, y, w, h in [
            (746, 1004, 504, 104),
            (1089, 1033, 567, 143),
            (873, 1218, 292, 69),
            (461, 1172, 221, 44),
            (1328, 1203, 246, 42),
        ]:
            for i in range(6):
                line(
                    "53384c",
                    h * (1.9 - 0.16 * i),
                    (x - w * 0.79, y),
                    (x + w * 0.75, y - 23),
                    brush="soft",
                    flow=0.38,
                    opacity=0.28,
                    pressure=[0.53, 1],
                )
            line(
                "382733",
                h * 0.69,
                (x - w * 0.67, y - 8),
                (x + w * 0.04, y - 18),
                (x + w * 0.47, y - 19),
                brush="oil",
                opacity=0.48,
                pressure=[0.03, 0.97, 0.08],
            )
        for x, y, w, h in [(578, 1019, 189, 53), (750, 1206, 119, 39), (1189, 1200, 124, 41)]:
            line(
                "26192a",
                h * 2.6,
                (x - w, y - 7),
                (x, y + 8),
                (x + w, y - 6),
                brush="soft",
                opacity=0.84,
                pressure=[0.22, 1, 0.4],
            )
        line(
            "2d1716",
            42,
            (1098, 1183),
            (1189, 1207),
            (1309, 1185),
            brush="soft",
            opacity=0.94,
            pressure=[0.14, 1, 0.14],
        )


def jug():
    S.layer("Ceramic • handle")
    with c.batch("Handle"):
        for width, dy, col in [
            (74, 7, "0b1524"),
            (63, 0, "122f47"),
            (36, -12, "1c4758"),
            (13, -23, "6e8170"),
        ]:
            line(
                col,
                width,
                (654, 446 + dy),
                (966, 249 + dy, 1142, 508 + dy, 822, 815 + dy),
                brush="round",
                hardness=0.93,
            )

        def handle(t):
            k = 1 - t
            return (
                654 * k**3 + 3 * 966 * t * k * k + 3 * 1142 * t * t * k + 822 * t**3,
                446 * k**3 + 3 * 249 * t * k * k + 3 * 508 * t * t * k + 815 * t**3,
            )

        for _ in range(1530):
            t = u(0.025, 0.978)
            x, y = handle(t)
            x2, y2 = handle(t + u(0.006, 0.031))
            dx, dy = x2 - x, y2 - y
            a = u(-1, 1)
            dist = 32 * a / math.hypot(dx, dy)
            col = palette(["142535", "224557", "284855", "172a3d", "0b1a2b"], (a + 1) * 0.5)
            if a < -0.38:
                col = mix(col, "bfca9e", (-a - 0.38) * max(0.04, 1 - t * 1.4))
            if t > 0.48:
                col = mix(col, "ce9742", max(0, -a) ** 4 * 0.47)
            mark(x - dy * dist, y + dx * dist, dx, dy, u(2, 11), tone(col, u(-11, 13)))
        flush("filbert", opacity=0.84)
        line("809995", 6, (738, 376), (816, 338, 915, 354, 962, 433), brush="filbert")
        line("e9c98a", 6, (884, 367), (906, 376), brush="filbert")
    S.layer("Ceramic • ultramarine")
    cx = 578
    profile = [
        (265, 137),
        (287, 140),
        (306, 119),
        (337, 110),
        (389, 113),
        (424, 127),
        (459, 168),
        (501, 222),
        (548, 264),
        (603, 294),
        (667, 309),
        (732, 311),
        (791, 301),
        (862, 278),
        (917, 237),
        (968, 187),
        (991, 179),
        (1012, 176),
    ]
    ys, rs = zip(*profile)
    radii = np.interp(np.arange(H), ys, rs)
    # Round the joins sufficiently to produce continuous diffuse shading.
    radii[366:962] = np.convolve(radii, np.ones(51) / 51, "same")[366:962]
    slope = np.gradient(radii)

    def radius(y):
        return radii[int(y)]

    def rim(y, sign):
        return cx + sign * (
            radius(y) + 1.06 * sin(0.097 * y) + 0.47 * sin(0.73 * y + 0.02 * y * y)
        ), y

    profile_shape = [rim(y, -1) for y in range(265, 1013, 2)] + [
        rim(y, 1) for y in range(1012, 264, -2)
    ]
    mask = Canvas(W, H)
    mask.polygon(profile_shape, "white")
    mask.ellipse(cx, 265, 147, 36, "white")
    mask.ellipse(cx, 1005, 176, 31, "white")
    c.configure(mask=mask.read()[..., 3].copy())

    def pigment(x, y):
        t = (x - cx) / radius(y)
        z = sqrt(max(0, 1 - t * t))
        k = slope[int(y)]
        normal = sqrt(1 + k * k)
        light = (-t * 0.65 + 0.39 * z + k * 0.6) / normal
        reflected = exp(-(((y - 860) / 130) ** 2)) * (0.5 + 0.5 * z)
        diffuse = palette(
            ["081325", "0c203a", "123860", "16568a", "28769a", "8ca699"],
            0.27 + light * 0.64 + 0.042 * sin(y * 0.103) + u(-0.035, 0.035),
        )
        diffuse = mix(diffuse, "b06523", 0.115 * reflected)
        # Broken vertical window reflections and a warm rim on the shadow side.
        glare = exp(-(((t + 0.55) / 0.155) ** 2) - ((y - 582) / 109) ** 2)
        glint = exp(-(((t + 0.46) / 0.047) ** 2) - ((y - 570) / 75) ** 2)
        edge = exp(-(((t - 0.94) / 0.11) ** 2) - ((y - 646) / 246) ** 2)
        diffuse = mix(diffuse, "e7e5c2", min(0.98, glare * 0.67 + glint * u(0, 0.78)))
        diffuse = mix(diffuse, "d69654", edge * 0.39)
        if y > 823 and t > 0.36:
            diffuse = mix(
                diffuse, "dc6128", exp(-(((t - 0.69) / 0.18) ** 2) - ((y - 887) / 48) ** 2) * 0.47
            )
        return diffuse

    with c.batch("Turned form"):
        poly("152539", *profile_shape)
        oval("131e27", cx, 1005, 176, 31)
        for j, count in enumerate((4800, 8100, 3200)):
            for _ in range(count):
                y = u(272, 1010)
                x = cx + u(-0.989, 0.989) * radius(y)
                t = (x - cx) / radius(y)
                col = pigment(x, y)
                w = min((1 - abs(t)) * radius(y) * 1.76 + 3, u(*[(17, 51), (6, 28), (2, 14)][j]))
                angle = -t * 0.24 + u(-0.29, 0.27)
                if u(0, 1) < 0.27:
                    angle += 1.57
                plume(x, y, w, angle, col, u(0.42, 1.54))
            flush(
                "filbert" if j != 2 else "dry",
                opacity=[0.97, 0.85, 0.73][j],
                bristles=36,
                flow=0.94,
                spacing=0.16,
                aspect=0.81,
                variation=0.18,
            )
        # Glaze bands follow the thrown form. Each stroke remains editable.
        for y0, amount in [
            (314, 7),
            (329, 2.8),
            (398, 5.1),
            (415, 2.2),
            (482, 3.5),
            (952, 9),
            (965, 4),
            (1006, 4),
        ]:
            for _ in range(140):
                t = u(-0.96, 0.96)
                y = y0 + sqrt(1 - t * t) * (15 if y0 < 500 else 23)
                x = cx + t * radius(y)
                col = palette(["caa552", "e9cd87", "897541", "484032"], (t + 1) * 0.5)
                mark(x, y + u(-2, 2), u(2, 10), u(-1, 1) - t * 1.45, u(0.7, amount), col)
            flush("filbert", opacity=0.85)
        # Elliptic lip with an interior shadow.
        oval("191e28", cx, 265, 146, 35)
        oval("3e5d60", cx, 260, 135, 25)
        oval("101d2a", cx + 12, 265, 119, 19)
        for _ in range(410):
            a = u(0, 2 * pi)
            d = sqrt(u(0, 1))
            col = palette(
                ["101828", "152433", "3a575d"], 0.25 - 0.24 * d * cos(a) + 0.19 * d * sin(a)
            )
            mark(
                cx + 4 + 112 * d * cos(a),
                265 + 16 * d * sin(a),
                u(3, 12),
                u(-1, 2),
                u(2, 7),
                tone(col, u(-5, 5)),
            )
        flush("filbert", opacity=0.73)
        for k in range(2):
            for i in range(410):
                a = u(0, pi * 2)
                x = cx + (137 + u(-4, 4)) * cos(a)
                y = 263 + u(-4, 4) + 30 * sin(a)
                shade = palette(["eece80", "b98c46", "9b6a33", "533333"], (cos(a) + 1) * 0.5)
                mark(x, y, -sin(a) * 9, cos(a) * 2, u(2, 8), tone(shade, u(-24, 19)))
            flush("filbert", opacity=0.82)
        for _ in range(92):
            x, y = S.rand.gauss(411, 12), S.rand.gauss(563, 22)
            mark(
                x, y, u(-4, 8), u(2, 12), u(1.6, 8), pick(["ebdfb0", "f5edbf", "a9c6b3", "d4d9b4"])
            )
        flush("dry", opacity=0.84)
        for x, y, dx, dy, size in [
            (444, 253, 19, -6, 8),
            (454, 264, 18, 8, 5),
            (480, 342, 3, 21, 8),
            (476, 384, 9, 9, 6),
            (408, 546, 5, 24, 11),
            (422, 559, -2, 16, 5),
            (372, 649, -5, 18, 3),
        ]:
            line("fff0bd", size, (x, y), (x + dx, y + dy), brush="filbert")


def orange(x, y, r, angle, light, seed):
    S.layer("Mandarin " + str(seed))
    with c.batch("Rind"):
        oval("72311d", x, y, r, 0.9 * r)
        for step, count in enumerate((900, 2300, 1100)):
            for _ in range(count):
                a = u(0, 2 * pi)
                radius = 0.996 * sqrt(u(0, 1))
                dx = cos(a) * radius
                dy = sin(a) * radius
                dz = sqrt(1 - radius**2)
                X = x + r * dx
                Y = y + 0.9 * r * dy
                f = (-dx * 0.59 - dy * 0.72 + dz * 0.33) + u(-0.045, 0.045)
                # Stem dimple and irregular highlight
                d = sqrt((dx + 0.04 - angle) ** 2 + ((dy + 0.73) * 1.6) ** 2)
                f -= 0.31 * exp(-((d / 0.21) ** 2))
                band = 0.16 * sin(9 * a + radius * 3) * max(0, 1 - dz)
                t = (f * 0.86 + 0.28 + band * 0.4) * light
                hue = palette(["4c1d19", "8d2911", "c0400c", "e8640b", "fc9e13", "ffe263"], t)
                hue = mix(
                    hue,
                    "ff9740",
                    0.44 * exp(-(((dy - 0.67) / 0.21) ** 2) - ((dx - 0.28) / 0.62) ** 2),
                )
                hue = mix(hue, "ffd380", max(0, dx) ** 11 * 0.35)
                spec = exp(-(((dx + 0.49) / 0.2) ** 2) - ((dy + 0.48) / 0.19) ** 2)
                hue = mix(hue, "fffabd", spec * u(0.06, 0.77))
                w = min((1 - radius) * r * 1.4 + 3, u(*[(14, 39), (4, 18), (2, 9)][step]))
                plume(X, Y, w, a + pi / 2 + u(-0.54, 0.54), hue, 0.98)
            flush(
                ("filbert", "oil", "dry")[step],
                spacing=0.17,
                variation=0.12,
                wet=0.12,
                bristles=21,
                opacity=(0.99, 0.94, 0.73)[step],
            )
        for _ in range(int(r * 2.1)):
            a = u(0.92 * pi, 1.94 * pi)
            d = u(0.41, 0.96)
            px, py = x + r * d * cos(a), y + 0.9 * r * d * sin(a)
            mark(
                px,
                py,
                u(-3, 2),
                u(1, 3),
                u(0.9, 4.3),
                pick(["a84c0a", "ffd442", "fff18d", "913b0a"]),
            )
        flush("filbert", opacity=0.58)
        xp = x + angle * r
        yp = y - 0.66 * r
        for i in range(7):
            a = i * 2 * pi / 7
            line(
                pick(["413826", "63511e", "423221"]),
                r * 0.052,
                (xp, yp),
                (xp + cos(a) * r * 0.19, yp + sin(a) * r * 0.08),
                brush="ink",
            )
        line("3f321b", r * 0.068, (xp + 4, yp + 3), (xp - 7, yp - r * 0.138))
        line("b59c42", r * 0.02, (xp - 2, yp + 1), (xp - 10, yp - r * 0.137))
        for i in range(32):
            xx = S.rand.gauss(x - r * 0.48, 9)
            yy = S.rand.gauss(y - r * 0.46, 6)
            mark(xx, yy, u(-2, 7), u(-5, 0), u(2, 7), pick(["ffeebb", "ffc947", "ffe5a7"]))
        flush("filbert", opacity=0.82)
    return xp - 7, yp - 0.137 * r


def leaf(x, y, endx, endy, w, turn, lit):
    dx, dy = endx - x, endy - y
    l = math.hypot(dx, dy)
    nx, ny = -dy / l, dx / l

    def spot(t, a):
        off = turn * sin(t * pi) + w * a * sin(t * pi) ** 0.76
        return x + dx * t + nx * off, y + dy * t + ny * off

    poly(
        "293526",
        *[spot(t, 1) for t in np.linspace(0, 1, 35)],
        *[spot(t, -1) for t in np.linspace(1, 0, 35)],
    )
    for _ in range(int(l * 1.8)):
        t = u(0, 0.98)
        a = u(-1.0, 1.0)
        shade = lit + (0.22 if a < 0 else -0.17) + 0.17 * sin(8 * t) + u(-0.12, 0.17)
        col = palette(["102327", "193731", "4f622d", "829439", "c9be56"], shade)
        xx, yy = spot(t, a)
        x2, y2 = spot(min(1, t + 0.052), a * 0.93)
        mark(xx, yy, x2 - xx, y2 - yy, u(2, 8.5), col)
    flush("filbert", opacity=0.91)
    c.stroke(
        [spot(t, 0) for t in np.linspace(0, 1, 32)], "#ba9a45", w * 0.073, brush="ink", opacity=0.63
    )
    c.stroke(
        [spot(t, -1) for t in np.linspace(0.07, 0.92, 14)],
        "#e4c965",
        w * 0.065,
        brush="dry",
        opacity=0.77,
    )


def half(x, y, r):
    S.layer("Cut fruit • reflected light")
    mask = Canvas(W, H)
    mask.ellipse(x, y, r + 2, r * 0.66, "white")
    mask.ellipse(x, y + 43, r, r * 0.66, "white")
    mask.polygon([(x - r, y), (x + r, y), (x + r, y + 43), (x - r, y + 43)], "white")
    c.configure(mask=mask.read()[..., 3].copy())
    with c.batch():
        oval("9a300f", x, y + 39, r, r * 0.66)
        for i in range(1360):
            a = u(0, pi)
            xx = x + r * cos(a)
            yy = y + r * 0.61 * sin(a) + u(4, 56)
            color = palette(["53241d", "c9400d", "f27a09", "ffb328"], a / pi)
            mark(xx, yy, u(-3, 2), u(0, 17), u(4, 17), color)
        flush("filbert")
        for _ in range(460):
            a = u(0.07, pi - 0.07)
            xx = x + (r - 3) * cos(a)
            yy = y + r * 0.637 * sin(a) + u(10, 39)
            mark(xx, yy, u(-2, 1), u(1, 5), u(1, 4), pick(["9d290a", "ffb327", "ff9c22", "d44d09"]))
        flush("filbert", opacity=0.42)
        oval("ffc74d", x, y, r, r * 0.64)
        oval("ffe7ad", x, y, r * 0.935, r * 0.56)

        def loc(a, d):
            return x + r * d * cos(a), y + r * 0.61 * d * sin(a)

        for i in range(11):
            a0 = i * pi * 2 / 11
            a1 = (i + 1) * pi * 2 / 11
            poly(
                "e97511",
                loc(a0, 0.07),
                *[loc(t, 0.85) for t in np.linspace(a0 + 0.024, a1 - 0.024, 12)],
            )
            for _ in range(120):
                a = u(a0 + 0.02, a1 - 0.02)
                d = u(0.07, 0.80)
                col = palette(
                    ["ae370b", "dc600f", "ff981c", "ffc042", "fff2a4"],
                    0.51 + 0.18 * sin(i * 53) + u(-0.39, 0.29),
                )
                xx, yy = loc(a, d)
                mark(xx, yy, u(5, 16) * cos(a), u(5, 13) * sin(a), u(1, 9), col)
        flush("filbert", flow=0.98)
        for _ in range(520):
            a = u(0, 2 * pi)
            xx, yy = loc(a, u(0.85, 0.94))
            mark(xx, yy, -sin(a) * 5, cos(a) * 4, u(3, 10), pick(["fcca65", "fff3b5", "ffde7c"]))
        for _ in range(195):
            a = u(0, 2 * pi)
            xx, yy = loc(a, u(0.13, 0.81))
            mark(xx, yy, u(2, 7), u(-3, 1), u(1, 4), pick(["ffda52", "ffd66d", "fff8c3"]))
        flush("filbert")
        oval("ffe695", x, y, 14, 9)


def arrangement():
    S.layer("Stem and leaves")
    with c.batch():
        line("3a2e1b", 10, (998, 888), (1091, 722, 1223, 612, 1272, 464), brush="ink")
        line("5c401e", 8, (1097, 749), (1105, 678, 1106, 640, 1098, 552), brush="ink")
        line("b48738", 3, (1096, 718), (1104, 640, 1102, 616, 1097, 559), brush="ink")
        line("534324", 5, (1116, 702), (1101, 625), (1092, 580))
        line(
            "4e361c",
            8,
            (1128, 701),
            (1156, 671),
            (1203, 597),
            (1234, 547),
            (1274, 465),
            brush="ink",
        )
        leaf(1156, 672, 1450, 618, 44, 47, 0.53)
        leaf(1103, 626, 977, 461, 37, 22, 0.33)
        leaf(1223, 557, 1418, 365, 40, -47, 0.49)
        leaf(1267, 477, 1204, 326, 29, -29, 0.28)
        leaf(1098, 559, 1092, 389, 26, -22, 0.74)
    x, y = orange(1030, 893, 179, -0.08, 0.94, 1)
    S.layer("Fresh leaves")
    with c.batch():
        line("564223", 8, (x + 5, y + 16), (1174, 644))
        leaf(x + 30, y - 22, 1206, 800, 38, -42, 0.61)
        leaf(x + 12, y - 7, 823, 791, 41, 42, 0.42)
    x, y = orange(733, 1066, 174, 0.22, 1.0, 2)
    S.layer("Fresh leaves • foreground")
    with c.batch():
        leaf(x, y, 550, 856, 34, 27, 0.64)
        leaf(x + 3, y, 882, 761, 29, -35, 0.58)
    half(1189, 1051, 163)
    S.layer("Fallen leaves")
    with c.batch():
        leaf(159, 1151, 489, 1183, 46, -32, 0.48)
        leaf(230, 1182, 464, 1253, 22, 21, 0.59)
        line("a47d3b", 6, (329, 1144), (483, 1177), (528, 1169), brush="ink")


if __name__ == "__main__":
    ground()
    jug()
    arrangement()
    S.save("citrus")
