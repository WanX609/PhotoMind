"""The headland · late light in gouache. Run from the repository root."""

from math import cos, exp, pi, sin, sqrt

import numpy as np
from studio import Studio, mix, palette, tone

W, H = 1800, 1200
S = Studio(W, H, 9712)
c, u, pick = S.c, S.u, S.pick
poly, oval, line, mark, flush = S.poly, S.oval, S.stroke, S.mark, S.flush
horizon = 640


def sky():
    c.configure(name="Ultramarine wash")
    with c.batch("Sky"):
        c.gradient((0, -65), (0, 655), "#2566a3", "#faecc4")
        for _ in range(3400):
            x, y = u(-100, 1850), u(-40, 646)
            shade = palette(["2368a6", "438ec1", "7cbbd3", "add9db", "feeaba"], (y + 30) / 680)
            mark(x, y, u(16, 145), u(-20, 6), u(9, 52), tone(shade, u(-9, 9)))
        flush("filbert", opacity=0.75, variation=0.04, bristles=49, aspect=0.5)
    S.layer("High wind")
    with c.batch("Cloud ribbons"):
        for x, y, w, col in [
            (1220, 81, 600, "ffedcd"),
            (1500, 45, 320, "d2eced"),
            (910, 482, 480, "ffedc2"),
            (350, 349, 620, "f8edda"),
            (1267, 551, 900, "ffe0a4"),
            (-40, 198, 240, "ffe2c3"),
        ]:
            for _ in range(80):
                off = u(-w * 0.53, w * 0.45)
                yy = y + u(-14, 14) + off * (-0.14 if y < 300 else -0.042)
                mark(x + off, yy, u(15, 180), u(-17, 1), u(2, 15), tone(col, u(-12, 6)))
        flush("dry", opacity=0.52, spacing=0.21, aspect=0.4)
    S.layer("Cumulus")
    with c.batch("Afternoon clouds"):
        for main_x, base, scale in [
            (125, 458, 0.78),
            (1670, 462, 1.2),
            (1211, 485, 0.56),
            (1031, 494, 0.22),
            (41, 327, 0.37),
            (1778, 365, 0.78),
            (756, 534, 0.17),
        ]:
            bubbles = []
            for dx, dy, sz in [
                (0, -79, 99),
                (-62, -86, 79),
                (52, -103, 104),
                (95, -152, 72),
                (-131, -45, 46),
                (165, -48, 70),
                (-188, -22, 32),
                (-104, -35, 59),
                (254, -18, 48),
                (-248, -9, 23),
                (209, -38, 40),
            ]:
                bubbles.append((dx, dy, sz * u(0.72, 1.2)))
                for k in range(4):
                    a = u(0, 2 * pi)
                    bubbles.append(
                        (dx + sz * 0.74 * cos(a), dy + sz * 0.78 * sin(a), sz * u(0.18, 0.51))
                    )
            # Squat cloud billows with a cooler lower plane and warm sunlit rims.
            for dx, dy, r in sorted(bubbles, key=lambda item: item[1]):
                x = main_x + dx * scale
                y = base + dy * scale
                R = scale * r
                if x > W + R or x < -R:
                    continue
                for _ in range(int(10 + r * scale * 0.38)):
                    a = u(-pi, pi)
                    rad = sqrt(u(0, 1))
                    xx = x + cos(a) * R * rad
                    yy = min(y + sin(a) * R * rad * 0.8, base + scale * u(0, 8))
                    lit = (
                        (xx - x) / R * 0.26
                        - (yy - y) / R * 0.22
                        + (base - yy) / (300 * scale)
                        + u(-0.1, 0.08)
                    )
                    col = palette(["9995ae", "a5adc3", "dbb9ad", "ffdaaa", "fff3ca"], lit + 0.1)
                    mark(
                        xx, yy, u(9, 52) * scale, u(-11, 9) * scale, max(2, R * u(0.26, 0.81)), col
                    )
            flush("filbert", grain=0.11, hardness=0.78, bristles=38, flow=0.9, opacity=0.94)
            for _ in range(300):
                dx = u(-345, 286)
                y = base + scale * (u(-16, 19) - max(0, 1 - abs(dx) / 233) * u(0, 37))
                col = pick(["ffdca5", "ffe3ac", "f4c7a5", "f3d2b3", "c1b6ba"])
                mark(
                    main_x + dx * scale,
                    y,
                    scale * u(8, 87),
                    scale * u(-6, 2),
                    scale * u(3, 19),
                    col,
                )
            flush("flat", angle=-3, opacity=0.59)
    S.layer("Islands")
    for x, y, w, h, col in [
        (-40, 622, 492, 141, "69889a"),
        (556, 647, 590, 46, "a4acaf"),
        (1130, 644, 1200, 113, "c8b8af"),
        (1350, 650, 870, 83, "8997a3"),
        (1630, 648, 620, 47, "617990"),
    ]:
        ridge = [
            (
                x + i * w / 70,
                y
                - h
                * (
                    0.1
                    + 0.46 * sin(i * pi / 70)
                    + 0.05 * sin(i * 0.84)
                    + 0.11 * sin(i * 0.3)
                    + u(0, 0.06)
                ),
            )
            for i in range(71)
        ]
        poly(col, (x, 655), *ridge, (x + w, 655))
        for j, (xx, yy) in enumerate(ridge[:-1]):
            mark(xx, yy + 4, w / 52, u(-4, 6), u(4, 16), tone(col, u(-8, 10)))
        flush("dry", opacity=0.65)
    line("ffdda5", 3, (670, 639), (1799, 639), opacity=0.78)


def ocean():
    S.layer("Sea • tide")
    with c.batch("Horizontal planes"):
        poly("135879", (0, 640), (W, 640), (W, H), (0, H))
        for _ in range(9900):
            x = u(0, W)
            t = u(0, 1) ** 1.55
            y = horizon + 610 * t
            color = palette(["385f81", "3f8cab", "49adac", "298d98", "115872", "203e58"], t)
            # A cool band of reflected light just offshore.
            patch = (
                sin(0.018 * x + 0.044 * y + 1.8 * sin(x * 0.012)) * 0.46
                + sin(x * 0.007 - y * 0.079) * 0.3
            )
            color = mix(color, "065067" if patch > 0 else "80dbc3", abs(patch) * u(0.16, 0.7))
            length = u(24, 155) * (0.49 + t)
            mark(
                x - length * 0.5,
                y,
                length,
                u(-2.0, 2.0) * (1 + t * 2),
                u(5, 29) * (t + 0.26),
                tone(color, u(-11, 12)),
            )
        flush("flat", hardness=0.82, opacity=0.93, angle=1, aspect=0.68, spacing=0.23)
        for _ in range(4100):
            x, y = u(0, W), u(640, 1170)
            t = (y - 640) / 530
            color = pick(["fddcab", "fffad6", "9cddd2", "6cbcc2", "0a4f63", "12486a", "2f6c85"])
            mark(x, y, u(3, 80) * (0.22 + t), u(-4, 3) * t, u(1.4, 8.2) * (t + 0.44), color)
        flush("filbert", aspect=0.62, opacity=0.78, bristles=23)
        for _ in range(760):
            y = u(642, 1120)
            t = (y - 640) / 480
            x = S.rand.gauss(1512 - t * 84, 96 + 260 * t)
            mark(
                x,
                y,
                u(2, 39) * (t + 0.45),
                u(-3, 2) * (t + 0.3),
                u(0.8, 4) * (t + 0.5),
                pick(["fffadd", "ffe496", "fffbcf"]),
            )
        flush("flat", opacity=0.9, angle=-4, aspect=0.74)
    S.layer("Homebound")
    for x, y, size in [(1240, 727, 1.1), (1560, 679, 0.32), (1125, 663, 0.18)]:

        def xy(dx, dy, x=x, y=y, size=size):
            return (x + dx * size, y + dy * size)

        for _ in range(42):
            mark(
                *xy(u(-11, 14), u(5, 68)),
                u(2, 28) * size,
                0,
                max(1, u(1, 4) * size),
                pick(["ffdfa1", "ffefcc", "457785"]),
            )
        flush("flat", opacity=0.58)
        line("394962", max(1, 2 * size), xy(0, 2), xy(0, -116))
        poly("fff6cf", xy(3, -114), xy(40, -21), xy(4, -16))
        poly("f2ac76", xy(4, -100), xy(16, -23), xy(4, -19))
        poly("fffbe3", xy(-4, -93), xy(-6, -14), xy(-32, -15))
        line("e46443", 4 * size, xy(-1, -108), xy(-17, -113))
        poly("253748", xy(-44, -9), xy(43, -8), xy(30, 0), xy(-29, 1))
        line("fadca2", max(1, 3 * size), xy(-52, 2), xy(61, 1))
        line("ffebbf", max(1, 2 * size), xy(-148, 3), xy(-60, 2), brush="dry")


def wave(x, y, w, h):
    for _ in range(int(w * 0.4)):
        t = u(0, 1)
        v = sin(2 * pi * t) * h * 0.24 + sin(pi * t * 5) * h * 0.2
        dy = S.rand.gauss(0, h * 0.23 * sin(pi * t))
        color = pick(["f7e7c9", "87c7bc", "dfebce", "ffefca", "fbf2d7", "bee2cd"])
        mark(
            x + t * w, y + v + dy, u(3, 34), u(-3, 2), max(1, u(0.9, h * 0.37) * sin(pi * t)), color
        )
    flush("filbert", opacity=0.95)


def rock(x, y, w, h, bright=False):
    # Each outcrop is a loose cluster of offset fractured slabs.
    for off, span, rise in [(0, 1, 1), (-0.18, 0.61, 0.51), (0.42, 0.76, 0.53), (0.75, 0.49, 0.25)]:
        l = x + off * w
        sw = w * span
        sh = h * rise * u(0.71, 1.14)
        peak = u(0.25, 0.73)
        ridge = [
            (0, 0),
            (0.11, u(0.13, 0.58)),
            (peak - 0.12, u(0.52, 0.96)),
            (peak, 1),
            (peak + 0.14, u(0.81, 1.1)),
            (0.9, u(0.42, 0.67)),
            (1, 0),
        ]

        def pos(i, j, l=l, sw=sw, sh=sh, y=y):
            return (l + sw * i, y - sh * j)

        poly(pick(["253341", "213546", "29313d"]), *[pos(i, j) for i, j in ridge])
        poly(
            pick(["534552", "574552", "3d4257"]),
            pos(0.05, 0.16),
            pos(*ridge[2]),
            pos(peak, 1),
            pos(peak - 0.18, 0.24),
        )
        poly(
            pick(["995645", "b57055", "814b46"]),
            pos(peak, 1),
            pos(*ridge[4]),
            pos(*ridge[5]),
            pos(1, 0),
            pos(peak + 0.16, 0.34),
        )
        for _ in range(int(1.3 * sw)):
            xx = u(0.03, 0.97)
            limit = np.interp(xx, *zip(*ridge))
            yy = u(0.02, limit)
            k = xx - peak + 0.21 * (1 - yy) + 0.1 * sin(23 * xx + yy * 4)
            col = pick(["29404a", "2b3947", "454050", "493747", "192d3e"])
            if k > 0.19:
                col = pick(["794740", "bd6943", "d88b5b", "854a45", "60454a", "373647"])
            if limit - yy < 0.06 and xx > peak - 0.14:
                col = pick(["efa362", "cd754a", "faaf57"])
            mark(*pos(xx, yy), sw * u(-0.06, 0.04), sh * u(0.01, 0.19), u(0.012, 0.085) * sw, col)
        flush("filbert", opacity=0.87, bristles=17)
        for _ in range(5):
            j = u(peak - 0.12, peak + 0.12)
            mark(
                *pos(j, np.interp(j, *zip(*ridge))),
                sw * u(0.03, 0.12),
                sh * u(-0.04, 0.05),
                sw * 0.028,
                "edaa65",
            )
        flush("dry", grain=0.31)
    for _ in range(int(w * 0.52)):
        mark(
            x + u(-0.3, 1.32) * w,
            y + u(-6, 10),
            u(2, 37),
            u(-5, 2),
            u(1, 7),
            pick(["71b5b1", "cde3c9", "fff0c4", "256479"]),
        )
    flush("filbert", opacity=0.92)


def cliffs():
    top = [
        (-10, 475),
        (125, 471),
        (210, 489),
        (312, 506),
        (440, 487),
        (524, 481),
        (590, 491),
        (656, 515),
        (692, 507),
        (733, 538),
        (808, 546),
        (851, 578),
        (900, 599),
        (929, 656),
        (978, 679),
        (1032, 734),
        (1102, 778),
    ]
    S.layer("Headland • violet underpaint")
    with c.batch():
        poly("373848", *top, (1081, 813), (714, 845), (512, 932), (0, 1010))
        for i in range(22):
            x = i * 46 + u(-30, 11)
            z = np.interp(x, *zip(*top)) + u(21, 59)
            h = 919 - x * 0.114 - z
            w = u(62, 158)
            shadow = pick(["344057", "283747", "2e414f", "594755", "3f4358", "354051"])
            light = pick(["bc7153", "d88d59", "e9a063", "f8b865", "af6b53"])
            a = u(0.23, 0.65)
            poly(
                shadow,
                (x - w * 0.24, z + h),
                (x - w * 0.11, z + 0.19 * h),
                (x + w * 0.42, z - 10),
                (x + w, z + 0.13 * h),
                (x + w * 0.78, z + 0.57 * h),
                (x + w, z + h * 0.88),
            )
            poly(
                light,
                (x + w * 0.42, z - 10),
                (x + w, z + 0.13 * h),
                (x + w * 1.12, z + h * 0.58),
                (x + w * 0.74, z + h * a),
                (x + w * 0.71, z + h * 0.86),
                (x + w * 0.34, z + h * 0.46),
            )
            for _ in range(112):
                fx = u(-0.1, 1.0)
                fy = u(0.04, 0.98)
                lightness = (
                    fx - 0.17 * fy + sin(fy * 18) * 0.15 + 0.19 * sin(fx * 21) + u(-0.21, 0.17)
                )
                col = palette([shadow, "49465a", "815252", light, "ffd088"], lightness)
                if fy > 0.6:
                    col = mix(col, "274558", 0.74 * (fy - 0.6) / 0.4)
                mark(x + w * fx, z + fy * h, u(-11, 21), u(2, 71), u(4, 26), tone(col, u(-13, 13)))
            flush("filbert", opacity=0.91, bristles=18, aspect=0.55)
        # Patches of dark scrub interrupt the exposed stone.
        for _ in range(1450):
            x = u(-40, 921)
            depth = 18 + 97 * (1 + sin(x * 0.029)) * 0.5 + 31 * sin(0.085 * x)
            y = np.interp(x, *zip(*top)) + u(-12, max(18, depth))
            mark(
                x,
                y,
                u(-20, 17),
                u(-13, 7),
                u(2, 28),
                pick(["152f36", "234138", "253e3b", "45503a", "575134", "323233"]),
            )
        flush("filbert")
        for _ in range(1780):
            x = u(0, 896)
            y = np.interp(x, *zip(*top)) + S.rand.gauss(0, 8)
            col = pick(["5c6232", "8a8030", "b08c36", "c6a53d", "737338", "e4ae49", "ffcb60"])
            mark(x, y, u(-26, 12), u(-9, 4), u(2, 14), col)
        flush("dry", grain=0.41)
        for a in [
            (592, 884, 160, 118),
            (794, 815, 169, 76),
            (834, 864, 118, 134),
            (935, 831, 158, 61),
            (1240, 834, 70, 29),
            (1227, 843, 29, 22),
            (1089, 920, 134, 74),
            (314, 955, 272, 183),
        ]:
            rock(*a, True)
    S.layer("Foam")
    with c.batch("Sea spray"):
        for a in [
            (953, 802, 236, 29),
            (885, 840, 322, 28),
            (1175, 842, 240, 15),
            (705, 868, 310, 50),
            (471, 910, 329, 72),
            (638, 971, 408, 43),
            (1042, 922, 298, 34),
            (1499, 976, 455, 17),
            (1254, 1090, 521, 24),
            (168, 1047, 808, 58),
        ]:
            wave(*a)
        for i in range(430):
            x = S.rand.gauss(760, 58)
            h = exp(-(((x - 760) / 80) ** 2))
            y = 891 - h * abs(S.rand.gauss(2, 31))
            mark(x, y, u(1, 12), u(-13, 0), u(0.8, 7), pick(["ffdca8", "ecf5d6", "74bfc1"]))
        flush("round", opacity=0.76)


def buildings():
    S.layer("Cottage and trees")
    with c.batch():
        for x, y, h in [
            (187, 481, 103),
            (199, 489, 90),
            (256, 488, 52),
            (761, 541, 61),
            (783, 545, 45),
            (324, 489, 66),
        ]:
            line("322c32", 6, (x, y), (x + 8, y - h))
            for _ in range(70):
                t = u(0.12, 1)
                xx = x + t * 8 + S.rand.gauss(0, 6) * (1.4 - t)
                col = pick(["29433b", "344b37", "192f33", "333837"])
                if xx > x + 7:
                    col = pick(["656833", "a0923b", "334f37"])
                mark(xx, y - t * h, u(-13, 3), u(0, 13), u(2, 13) * (1.6 - t), col)
            flush("filbert")
        for x, y, s in [(363, 501, 0.86), (625, 512, 1.0)]:

            def pos(dx, dy, x=x, y=y, s=s):
                return x + dx * s, y + dy * s

            poly("a38b84", pos(-62, 0), pos(-62, -56), pos(24, -56), pos(24, 0))
            poly("ffdfa7", pos(24, 0), pos(24, -56), pos(42, -81), pos(67, -52), pos(67, 0))
            poly("bf4631", pos(-77, -49), pos(-45, -84), pos(43, -85), pos(20, -49))
            poly("edb480", pos(-37, -80), pos(-37, -100), pos(-24, -100), pos(-24, -80))
            line("913428", 5, pos(-39, -100), pos(-21, -100))
            for off in (-48, -20, 5):
                line("3d4452", 8, pos(off, -32), pos(off, -18))
            line("3b4247", 11, pos(44, -30), pos(44, -4))
            line("5e4345", 5, pos(16, -48), pos(42, -85), pos(73, -47))
            line("ffb460", 6, pos(-51, -84), pos(43, -85), brush="filbert")
            line("ffd291", 4, pos(24, -47), pos(30, -52))
    S.layer("Beacon")
    with c.batch("Whitewash and lantern"):
        poly("e1b498", (423, 491), (446, 223), (530, 223), (558, 491))
        poly("9498a0", (423, 491), (446, 223), (484, 223), (472, 493))
        poly("fff1c4", (487, 222), (529, 224), (558, 489), (481, 492))
        for _ in range(780):
            t = u(0.04, 1)
            y = 225 + t * 260
            v = u(0, 1)
            x = 449 - 24 * t + (75 + 50 * t) * v
            col = palette(["566781", "9b99a1", "d0b49b", "fff4c6", "fff9da", "ffe8ab"], v)
            if t < 0.11:
                col = mix(col, "635267", 0.5)
            mark(x, y, u(-6, 6), u(-10, 14), u(2, 12), tone(col, u(-8, 7)))
        flush("filbert", opacity=0.72)
        # A cinnabar daymark follows the curve of the tower.
        poly(
            "c74931",
            (438, 300),
            (465, 309, 510, 307, 538, 299),
            (543, 354),
            (511, 364, 465, 365, 434, 355),
        )
        poly("8b3841", (438, 300), (481, 306), (474, 360), (434, 355))
        for _ in range(162):
            v = u(0, 1)
            x = 438 + v * 97
            y = u(305, 350) + 7 * sin(v * pi)
            mark(
                x,
                y,
                u(-4, 6),
                u(-2, 6),
                u(3, 10),
                tone(palette(["7b3445", "a13835", "da4b2c", "f06e36"], v), u(-16, 13)),
            )
        flush("filbert")
        for x, y, size in [(490, 267, 16), (494, 335, 14), (493, 404, 18), (484, 472, 44)]:
            line("936357", size * 0.68, (x - 3, y - size * 0.62), (x - 4, y + size * 0.55))
            line("203343", size * 0.48, (x, y - size * 0.5), (x, y + size * 0.46))
            line("ffe3a0", 3, (x - size * 0.5, y + size * 0.67), (x + size * 0.5, y + size * 0.67))
        poly("3c3641", (425, 214), (553, 214), (532, 240), (444, 240))
        oval("313844", 489, 217, 69, 9)
        oval("b04b33", 488, 209, 52, 7)
        poly("ae4838", (441, 211), (441, 194), (534, 194), (534, 211))
        poly("314153", (448, 195), (448, 143), (527, 143), (527, 195))
        poly("fdaf4f", (475, 191), (475, 151), (519, 151), (519, 191))
        oval("fff6ae", 500, 170, 10, 13)
        for x in (449, 470, 494, 518, 526):
            line("293443", 4, (x, 145), (x, 194))
        for y in [150, 191, 212, 218]:
            line("292f39", 5, (434, y), (539, y))
        for x in range(423, 557, 13):
            line("303343", 2.4, (x, 217), (x, 191))
        line("353443", 3, (422, 191), (554, 191))
        poly("97343a", (436, 144), (445, 120, 474, 119, 485, 105), (502, 121, 524, 116, 539, 144))
        poly("d75131", (479, 136), (488, 106), (491, 119, 524, 117, 539, 144))
        line("ff983a", 4, (495, 118), (525, 129), (534, 141))
        line("362e39", 6, (433, 144), (540, 144))
        line("30313c", 3, (486, 110), (486, 65))
        oval("5a3e36", 486, 102, 6, 6)
        for _ in range(420):
            x = u(266, 782)
            y = np.interp(
                x, [266, 351, 451, 526, 620, 735, 782], [485, 500, 481, 476, 501, 528, 552]
            ) + u(-6, 21)
            mark(
                x,
                y,
                u(-12, 16),
                u(-7, 2),
                u(4, 17),
                pick(["57572a", "76682e", "c69530", "efa648", "9f812c", "f9cf5a"]),
            )
        flush("filbert")
        for x, y, r in [
            (850, 204, 25),
            (920, 150, 17),
            (967, 191, 12),
            (1072, 264, 14),
            (1115, 250, 7),
            (1442, 435, 12),
            (1040, 353, 8),
            (799, 242, 10),
        ]:
            line(
                "323f4e",
                r * 0.16,
                (x - r, y - r * 0.48),
                (x - 0.22 * r, y - 0.5 * r, x, y, x, y),
                (x + r * 0.16, y - r * 0.38, x + r * 0.55, y - r * 0.58, x + r * 1.33, y - r * 0.4),
                brush="ink",
            )


def foreground():
    S.layer("Foreground • boulders")
    with c.batch():
        for args in [
            (1370, 1222, 283, 140),
            (1580, 1198, 277, 174),
            (1320, 1264, 301, 140),
            (772, 1149, 268, 76),
            (476, 1081, 341, 110),
            (530, 1220, 451, 116),
        ]:
            rock(*args, True)
        wave(1248, 1100, 209, 21)
        wave(710, 1107, 370, 29)
    S.layer("Coastal heath")
    with c.batch("Scrub and wind"):
        crest = [
            (0, 589),
            (122, 618),
            (196, 675),
            (277, 719),
            (359, 790),
            (472, 899),
            (538, 905),
            (640, 992),
            (785, 1082),
            (845, 1140),
            (1062, 1207),
        ]
        poly("253938", *crest, (0, H))
        for _ in range(2700):
            x = u(-25, 991)
            z = np.interp(x, *zip(*crest))
            y = u(z - 25, H + 40)
            v = (
                sin(x * 0.024 - y * 0.053) * 0.28
                + cos(x * 0.017 + y * 0.008) * 0.34
                + u(-0.17, 0.5)
            )
            if y < z + 80:
                v += 0.21
            col = palette(["0d2430", "202e29", "374021", "807434", "cea040"], v)
            mark(x, y, u(-20, 44), u(-59, 4), u(8, 37), tone(col, u(-14, 12)))
        flush("filbert", grain=0.28, bristles=19)
        for _ in range(3700):
            x = u(0, 910)
            z = np.interp(x, *zip(*crest))
            y = u(z + 14, 1270)
            k = u(0.18, 1.1)
            col = pick(
                [
                    "172c34",
                    "263d34",
                    "b58a33",
                    "d4ae4c",
                    "556734",
                    "113233",
                    "333827",
                    "717237",
                    "ddb04b",
                ]
            )
            mark(x, y, 26 * k + u(-23, 32), -k * u(20, 107), k * u(1, 11), col)
        flush("dry", grain=0.42, opacity=0.81, bristles=11)
    S.layer("Poppies and fleabane")
    with c.batch("Wildflowers"):
        for i in range(520):
            x = u(-35, 920)
            z = np.interp(x, *zip(*crest))
            y = u(z - 32, 1230)
            if sin(x * 0.037 + y * 0.06) + sin(x * 0.069 - y * 0.034) < u(-1.4, 0.8):
                continue
            k = u(0.25, 1.3) * max(0.33, (y - 412) / 670)
            if x < 200 and i < 60:
                y -= u(40, 160)
                k *= 1.25
            dx = k * u(15, 86)
            line(
                pick(["465837", "b58c3c", "29372c"]),
                u(0.8, 3.5) * k,
                (x - dx, y + u(90, 220) * k),
                (x - 13 * k, y + 15 * k),
                (x, y),
                brush="ink",
            )
            if i % 3 == 0:
                col = pick(["f35b23", "e8451a", "fc8021", "e53819"])
                oval("982921", x, y, 15 * k, 8 * k)
                for j in range(4):
                    line(
                        col,
                        u(8, 17) * k,
                        (x + u(-13, 13) * k, y - 10 * k),
                        (x, y + 3 * k),
                        brush="filbert",
                    )
                line("ffae35", 4 * k, (x + 3, y - 8 * k), (x + 11 * k, y - 6 * k))
                oval("5a3323", x - 3 * k, y - 3 * k, 4 * k, 2.5 * k)
            else:
                petal = pick(["ffefb4", "f4e5bb", "eec675", "ffdb92"])
                for j in range(5):
                    a = pi * 2 * j / 5
                    mark(x, y, 10 * k * cos(a), 6 * k * sin(a), max(1, 5 * k), petal)
                mark(x, y, 2, 0, 4 * k, "db8825")
        flush("round", opacity=0.9)


if __name__ == "__main__":
    sky()
    ocean()
    cliffs()
    buildings()
    foreground()
    S.save("headland")
