"""锦池 · an original study of two koi. Every visible mark is an editable Impasto operation."""

from __future__ import annotations

import argparse
import hashlib
import json
from cmath import exp
from math import cos, pi, sin
from pathlib import Path
from random import Random
from uuid import uuid4

import numpy as np
from impasto import Canvas
from studio import mix, rgb, tone

W, H = 1600, 1920
TAU = 2 * pi


def xy(z):
    return z.real, z.imag


def rgba(col, opacity=1):
    col = rgb(col) if isinstance(col, str) else col
    return (*col[:3], max(1, min(255, round(opacity * 255))))


def curve(a, b, c, d, steps=22):
    return [
        a * (1 - t) ** 3 + 3 * b * t * (1 - t) ** 2 + 3 * c * t * t * (1 - t) + d * t**3
        for t in np.linspace(0, 1, steps + 1)
    ]


def oval(center, u, v, start=0, stop=TAU, steps=42):
    return [center + u * cos(t) + v * sin(t) for t in np.linspace(start, stop, steps + 1)]


class Pond:
    def __init__(self):
        self.c = Canvas(W, H)
        self.rng = Random(528)
        self.u = self.rng.uniform
        self.dabs = []

    def line(self, points, col, w, alpha=1, brush="round", **kw):
        return self.c.stroke(
            [xy(p) for p in points],
            rgba(col),
            w,
            opacity=alpha,
            seed=self.rng.randrange(2**31),
            brush=brush,
            **kw,
        )

    def wash(self, pos, w, col, alpha):
        return self.line([pos], col, w, alpha, hardness=0)

    def fill(self, points, col, alpha=1):
        return self.c.polygon([xy(p) for p in points], rgba(col, alpha))

    def dab(self, p, q, w, col, alpha=1):
        self.dabs.append(((xy(p), xy(q)), w, rgba(col, alpha)))

    def flush(self, brush="round", **kw):
        if self.dabs:
            paths, sizes, colors = zip(*self.dabs, strict=True)
            self.c.strokes(paths, colors, sizes, brush=brush, seed=self.rng.randrange(2**31), **kw)
            self.dabs.clear()

    def water(self):
        c, u = self.c, self.u
        c.configure(name="靛青底色")
        with c.batch("深水"):
            c.gradient((1340, 1740), (180, 250), "#07192a", "#13586a")
            for z, w, color, opacity in [
                (300 + 1280j, 1870, "032038", 0.96),
                (808 + 910j, 1560, "0c273a", 0.88),
                (1385 + 716j, 1170, "298483", 0.64),
                (146 + 214j, 1150, "10292d", 0.84),
                (400 + 1800j, 1070, "276965", 0.63),
                (816 + 68j, 1120, "061934", 0.97),
                (622 + 729j, 980, "093450", 0.4),
                (1620 + 1679j, 1160, "071b2a", 0.98),
            ]:
                self.wash(z, w, color, opacity)
        c.layer("水下 · 青苔与流影")
        with c.batch("松散的干笔"):
            palette = ["082439", "061929", "256876", "348584", "073445", "174752"]
            for _ in range(6300):
                p = complex(u(-130, W + 110), u(-120, H + 120))
                direction = exp(1j * (p.imag / 260 + sin(p.real / 290) + u(-0.24, 0.24)))
                self.dab(
                    p,
                    p + direction * u(16, 116),
                    u(8, 62),
                    self.rng.choice(palette),
                    u(0.045, 0.24),
                )
            self.flush("dry", spacing=0.24, grain=0.72, aspect=0.95)
            for _ in range(660):
                p = complex(u(0, W), u(0, H))
                self.wash(
                    p, u(15, 166), self.rng.choice(["4a9f92", "487e78", "031328"]), u(0.012, 0.094)
                )
        c.layer("水草 · 倒影")
        with c.batch("水草"):
            for root, direction in [
                (-125 + 1590j, -0.83),
                (1280 + 2060j, -2.1),
                (1805 + 213j, 2.8),
                (-114 + 817j, -0.56),
            ]:
                for _ in range(19):
                    q = root + complex(u(-80, 80), u(-70, 70))
                    v = exp(1j * (direction + u(-0.71, 0.71))) * u(280, 950)
                    trail = curve(q, q + v * (0.38 + 0.19j), q + v * (0.63 - 0.16j), q + v, 40)
                    color = self.rng.choice(["105455", "275f58", "356c5c", "10383c"])
                    width = u(11, 33)
                    self.line(trail, color, width, 0.58, pressure=np.linspace(1, 0.03, len(trail)))
                    self.line(trail, "75a572", 1.5, 0.23, brush="ink")
            for _ in range(7200):
                pos = complex(u(0, W), u(0, H))
                color = self.rng.choice(["e7b95a", "b6fff4", "1d92a3", "040f21"])
                self.dab(
                    pos, pos + exp(1j * u(0, TAU)) * u(0.25, 4), u(0.6, 3.6), color, u(0.07, 0.48)
                )
            self.flush(spacing=0.55)


class Koi:
    """Work in an arc-length spine and a signed distance across the body."""

    def __init__(self, pond, name, control, size, white):
        self.p, self.c, self.name = pond, pond.c, name
        self.u = pond.u
        self.scale, self.white = size, white
        spine = np.array(curve(*control[:4], steps=260) + curve(*control[3:], steps=180)[1:])
        dist = np.r_[0, np.cumsum(abs(np.diff(spine)))]
        self.length = dist[-1]
        points = np.linspace(0, 1, 1201)
        self.centers = np.interp(points, dist / dist[-1], spine)
        slopes = np.gradient(self.centers)
        self.dir = slopes / abs(slopes)
        self.width = (
            np.interp(
                points,
                [
                    0,
                    0.004,
                    0.013,
                    0.034,
                    0.064,
                    0.105,
                    0.16,
                    0.21,
                    0.29,
                    0.39,
                    0.49,
                    0.58,
                    0.69,
                    0.8,
                    0.89,
                    0.96,
                    1,
                ],
                [0, 19, 37, 57, 73, 88, 101, 111, 118, 118, 109, 95, 77, 55, 37, 27, 29],
            )
            * size
        )
        # Smooth the silhouette at the junctions between shoulder, belly and tail.
        self.width[15:-15] = np.convolve(self.width, np.hanning(31) / 15, mode="valid")
        self.group = self.c.group(name)
        self.gold = "ffe8ac" if white else "ffc15e"

    def axes(self, t):
        k = max(0, min(1199.999, t * 1200))
        i = int(k)
        return (
            self.centers[i] + (k - i) * (self.centers[i + 1] - self.centers[i]),
            self.dir[i],
            self.width[i] + (k - i) * (self.width[i + 1] - self.width[i]),
        )

    def at(self, t, q=0):
        p, d, width = self.axes(t)
        return p + 1j * d * width * q

    def skin(self, t, q):
        # Hand-placed color islands, rough edges and cool reflected light from the pond.
        rough = (
            0.05 * sin(t * 96 + q * 11)
            + 0.081 * sin(57 * t - 7 * q)
            + 0.032 * cos(180 * t + q * 17)
        )
        x = t + 0.009 * sin(q * 9 + t * 63) + 0.022 * sin(q * 3.1 + t * 18)
        left = max(0, -q) ** 2
        right = max(0, q) ** 2
        if self.white:
            red = (
                min(
                    ((x - 0.113) / 0.077) ** 2 + ((q + 0.04) / 0.72) ** 2,
                    ((x - 0.36) / 0.119) ** 2 + ((q - 0.31) / 0.94) ** 2,
                    ((x - 0.447) / 0.064) ** 2 + ((q + 0.59) / 0.47) ** 2,
                    ((x - 0.605) / 0.106) ** 2 + ((q + 0.34) / 0.95) ** 2,
                    ((x - 0.738) / 0.059) ** 2 + ((q - 0.79) / 0.61) ** 2,
                    ((x - 0.871) / 0.058) ** 2 + ((q - 0.12) / 0.91) ** 2,
                )
                < 1 + rough * 1.65
            )
            if red:
                main, shade, bounce = "fa4223", "861c32", "ff7938"
            else:
                main, shade, bounce = "fff3d7", "62849b", "eee5c7"
        else:
            black = (
                sin(x * 36 + q * 3.9)
                + 0.59 * sin(q * 6.7 - x * 26)
                + sin(x * 19 - 1.9 * q)
                + 0.41 * sin(q * 12 + x * 78)
            ) > 0.93 + rough and t > 0.08
            if black:
                main, shade, bounce = "273044", "101829", "49545b"
            else:
                main, shade, bounce = "ff9222", "ad3022", "ffd13c"
        col = mix(main, shade, 0.91 * left + 0.51 * right + 0.085 * (1 + cos(t * 24)))
        col = mix(col, bounce, 0.48 * max(0, 1 - abs(q - 0.26) * 2.4))
        return mix(col, "217484", 0.48 * (abs(q) ** 8) + 0.19 * t**4)

    def fins(self):
        p, u = self.p, self.u
        p.c.layer("薄纱 · 尾与胸鳍", parent=self.group)
        with p.c.batch("鳍条"):
            for t in (1, 0.57, 0.255):
                for side in (1, -1):
                    tail = t == 1
                    base, d, width = self.axes(t)
                    n = 1j * d * side
                    factor = self.scale * (1 if tail else 0.83 if t < 0.5 else 0.51)
                    anchor = base - d * 26 * factor + n * width * (0 if tail else 0.67)
                    rays = []
                    for i in range(25):
                        a = i / 24
                        if tail:
                            b = anchor + factor * (d * 90 + n * 34 * a)
                            e = anchor + factor * (
                                d
                                * (
                                    119
                                    + 154 * sin(a * pi * 0.67) ** 2.1
                                    + (26 if self.white else -17) * a * side
                                )
                                + n * (157 * a**1.15)
                                + 1j * d * (32 + 14 * a)
                            )
                            middle = (
                                e - d * 87 * factor - 1j * d * 32 * factor - n * factor * 48 * a
                            )
                            origin = anchor + n * width * a
                        else:
                            origin = anchor + d * factor * 65 * (1 - a)
                            e = anchor + factor * (
                                d * (231 - 146 * a) + n * (87 + 125 * sin(a * pi * 0.78))
                            )
                            b = origin + factor * (d * (72 - 109 * a) + n * (30 + 80 * a))
                            middle = e - factor * (d * (57 + 20 * a) + n * (71 - 100 * a))
                        e += factor * d * (5 * sin(a * 29) + u(-4, 5)) * (a if tail else 1)
                        rays.append(curve(origin, b, middle, e))
                    edge = rays[0] + [r[-1] for r in rays[1:-1]] + rays[-1][::-1]
                    p.fill(edge, "a4babc" if self.white else "d97b36", 0.55)
                    for i, line in enumerate(rays):
                        pigment = (
                            mix("b2c8bc", "fef7d7", i / 24)
                            if self.white
                            else mix("a43f21", "ffbc51", i / 24)
                        )
                        p.line(
                            line,
                            pigment,
                            u(4, 11) * factor,
                            u(0.28, 0.59),
                            brush="filbert",
                            grain=0.25,
                        )
                        if tail:
                            p.line(
                                line[4:17],
                                "a45143" if not self.white else "eb9e76",
                                u(1, 3.5),
                                0.51,
                                brush="ink",
                            )
                        p.line(
                            line,
                            "fff9d2" if self.white else "ffd77a",
                            u(0.6, 2.3) * factor,
                            u(0.21, 0.69),
                            brush="ink",
                        )
                    for k, ray in enumerate(rays[::2]):
                        p.line(
                            ray[:13],
                            "914822" if not self.white else "536e77",
                            u(3, 6),
                            0.52,
                            brush="ink",
                            taper=0.44,
                        )
                    p.line(rays[-1], self.gold, 4.5 * factor, 0.9, brush="ink")
                    p.line([r[-1] for r in rays], self.gold, 1.45 * factor, 0.82)

    def body(self):
        p, u, c = self.p, self.u, self.c
        path = [self.at(t, 1) for t in np.linspace(0, 1, 220)]
        path += [self.at(t, -1) for t in np.linspace(1, 0, 220)]
        layer = c.layer("鱼身 · 轮廓", parent=self.group)
        c.polygon([xy(z) for z in path], "#768e96" if self.white else "#b74320")
        self.mask = c.read(layer=layer)[:, :, 3]
        c.layer("珠光与色斑", parent=self.group, mask=self.mask)
        with c.batch("色面"):
            for j in range(126):
                t = j / 126
                for q in np.linspace(-1, 1, 25):
                    pt = self.at(t, q)
                    toward = self.at(t + 0.015, q + u(-0.04, 0.04))
                    p.dab(pt, toward, 21 * self.scale + 2, tone(self.skin(t, q), u(-4, 4)))
            p.flush(hardness=0.53, spacing=0.21)
            for _ in range(2100):
                t, q = u(0, 1), u(-1, 1)
                p.dab(
                    self.at(t, q),
                    self.at(t + u(0.003, 0.024), q + u(-0.034, 0.034)),
                    u(3, 19) * self.scale,
                    tone(self.skin(t, q), u(-30, 29)),
                    u(0.16, 0.59),
                )
            p.flush("filbert", spacing=0.14, variation=0.08)
            for side in (1, -1):
                p.wash(
                    self.at(0.16, side * 0.73),
                    110 * self.scale,
                    "c16858" if self.white else "d6431b",
                    0.55,
                )
        c.layer("叠鳞 · 细金", parent=self.group, mask=self.mask)
        with c.batch("珠母细鳞"):
            t = 0.2
            row = 0
            while t < 0.971:
                span = 0.023 * self.scale * 1100 / self.length * (1.14 - 0.52 * t)
                for i in range(-9, 10):
                    angle = (i + (row % 2) * 0.5) * pi / 19
                    q = sin(angle)
                    step = 0.091 * max(0.36, cos(angle))
                    mid = t + 0.018 * (1 - q * q) + u(-0.0015, 0.0015)
                    arc = [
                        self.at(mid + span * (0.49 * (1 - s * s) - 0.17 * abs(s)), q + s * step)
                        for s in np.linspace(-1, 1, 8)
                    ]
                    tint = self.skin(t, q)
                    if self.white:
                        highlight = "fffbea" if tint[1] > 135 else "ffb347"
                    else:
                        highlight = "ffe58c" if tint[0] > 130 else "deb46d"
                    strength = u(0.19, 0.64) * min(1, (t - 0.19) * 20)
                    p.line(
                        arc,
                        mix(tint, "102839", 0.74),
                        u(1.8, 3.7) * self.scale,
                        strength * 0.95,
                        brush="ink",
                    )
                    p.line(
                        [z - self.dir[int(t * 1200)] * 1.6 for z in arc[2:]],
                        highlight,
                        u(0.9, 2.6) * self.scale,
                        strength,
                        brush="ink",
                    )
                    if u(0, 1) < 0.32:
                        p.dab(arc[3], arc[5], u(1.2, 3.1), highlight, u(0.44, 0.95))
                t += span * 0.86
                row += 1
            p.flush("ink")

    def shadow(self):
        self.c.layer("浮影", parent=self.group)
        with self.c.batch("池底的投影"):
            for d, w, alpha in [
                (78 + 116j, 450, 0.43),
                (43 + 64j, 330, 0.63),
                (15 + 19j, 255, 0.78),
            ]:
                pts = [self.at(t) + d * self.scale for t in np.linspace(0, 1, 114)]
                widths = [
                    max(0.08, self.axes(t)[2] / (120 * self.scale)) for t in np.linspace(0, 1, 114)
                ]
                self.p.line(
                    pts,
                    "001124",
                    w * self.scale,
                    alpha,
                    hardness=0.03,
                    pressure=widths,
                    spacing=0.066,
                )

    def features(self):
        p, c, u, magnitude = self.p, self.c, self.u, self.scale
        c.layer("脊鳍 · 金丝", parent=self.group)
        with c.batch("脊鳍"):
            for side in (1, -1):
                root = self.at(1)
                d = self.dir[-1]
                n = 1j * d * side
                for j in range(10):
                    a = j / 10
                    line = curve(
                        self.at(0.925 + 0.025 * a, a * side * 0.62),
                        self.at(0.98, a * side * 0.89),
                        root + magnitude * (d * 32 + n * 27 * a),
                        root + magnitude * (d * (53 - 22 * a) + n * 34 * a + d * 4j),
                    )
                    p.line(
                        line, "eadfb8" if self.white else "eb9a32", u(1.45, 3.3), 0.47, brush="ink"
                    )
                    p.line(line, self.gold, 0.88, u(0.27, 0.72), brush="ink")
            # A raised, translucent dorsal sail with a dark fold on one edge.
            points = [self.at(t, -0.1) for t in np.linspace(0.285, 0.79, 52)]
            p.line(points, "4a2021", 19 * magnitude, 0.32, hardness=0.08, brush="ink")
            for k in range(55):
                t = 0.289 + k * 0.0085
                a = (k + 1) / 56
                z, d, _ = self.axes(t)
                h = (1 - a) ** 0.79 * sin(a * pi) ** 0.55
                e = z + magnitude * (d * (37 + 81 * h) + 1j * d * (6 + 31 * h + 3 * sin(k * 0.73)))
                line = curve(z - d * 5j, z + d * 34, e - d * (14 + 10 * h) - 6j * d, e)
                p.line(
                    line,
                    "e19772" if self.white else "974126",
                    u(7, 15) * magnitude,
                    0.48,
                    brush="ink",
                )
                p.line(line, self.gold, u(1, 4) * magnitude, 0.7, brush="ink")
            for shift, w, color in [
                (-0.051, 3, "8d472a"),
                (0.012, 4, self.gold),
                (0.052, 1, "fffde1"),
            ]:
                p.line(
                    [self.at(t, shift + 0.023 * sin(t * 21)) for t in np.linspace(0.25, 0.837, 88)],
                    color,
                    w,
                    0.78,
                    brush="ink",
                )
            for side in (1, -1):
                backlight = "fcffe4" if side > 0 else "8ebfbf"
                p.line(
                    [self.at(t, side * 0.989) for t in np.linspace(0.03, 0.96, 92)],
                    backlight,
                    2.9,
                    0.73,
                    brush="ink",
                )
                for _ in range(82):
                    t = u(0.23, 0.88)
                    a = u(0.2, 0.99) * side
                    p.dab(
                        self.at(t, a),
                        self.at(t + u(0.002, 0.007), a + 0.029),
                        u(0.7, 3.8),
                        self.gold,
                        u(0.33, 0.87),
                    )
            p.flush("ink")
        c.layer("面颊 · 鳃与须", parent=self.group)
        with c.batch("腮红与鳃盖"):
            under = "73252d" if self.white else "71211e"
            for side in (1, -1):
                z, d, w = self.axes(0.15)
                n = 1j * d * side

                for start, color, width, alpha in [
                    (0, under, 15, 0.26),
                    (0.002, under, 4, 0.81),
                    (-0.006, self.gold, 5, 0.84),
                    (-0.014, "fff5c8", 2, 0.63),
                ]:
                    gill = curve(
                        self.at(0.118 + start, side * 0.53),
                        self.at(0.155 + start, side * 0.67),
                        self.at(0.215 + start, side * 0.44),
                        self.at(0.221 + start, side * 0.987),
                    )
                    p.line(gill, color, width * magnitude, alpha, brush="ink", taper=0.28)
                p.line(
                    curve(
                        self.at(0.099, 0.7 * side),
                        self.at(0.119, 0.86 * side),
                        self.at(0.147, 0.99 * side),
                        self.at(0.187, 0.87 * side),
                    ),
                    under,
                    4,
                    0.66,
                    brush="ink",
                )
                # Paired sensory barbels curl back from either corner of the mouth.
                start = self.at(0.028, 0.86 * side)
                for k in (0, 1):
                    length, reach = (96, 62) if k == 0 else (48, 36)
                    arc = curve(
                        start,
                        start + n * (reach * 0.57) - d * 36,
                        start + d * length * 0.28 + n * reach,
                        start + d * length + n * (reach + 21),
                    )
                    p.line(
                        arc, under, 6 * magnitude, 0.5, pressure=np.linspace(0.85, 0.03, len(arc))
                    )
                    p.line(
                        arc,
                        self.gold,
                        3.7 * magnitude,
                        0.97,
                        pressure=np.linspace(0.95, 0.06, len(arc)),
                    )
                for _ in range(38):
                    t, q = u(0.112, 0.213), side * u(0.6, 0.98)
                    p.dab(
                        self.at(t, q), self.at(t + 0.003, q), u(0.9, 3.4), self.gold, u(0.22, 0.78)
                    )
                p.flush("ink")
                # A nostril with a warm rim.
                z, d, w = self.axes(0.054)
                nose = self.at(0.049, 0.54 * side)
                p.fill(oval(nose, d * 6, n * 4), under, 0.8)
                p.line(oval(nose, d * 7, n * 5, -0.1, 3.2), self.gold, 2.2, 0.96, brush="ink")
            mouth = curve(
                self.at(0.027, -0.91),
                self.at(0.004, -0.68),
                self.at(0.004, 0.68),
                self.at(0.027, 0.91),
            )
            p.line(mouth, under, 7, 0.68, brush="ink")
            p.line([z - self.dir[0] * 5 for z in mouth], self.gold, 4, 0.98, brush="ink")
            p.line(
                curve(
                    self.at(0.047, 0),
                    self.at(0.066, 0.16),
                    self.at(0.125, 0.18),
                    self.at(0.158, 0.27),
                ),
                "ffebbd",
                17,
                0.23,
                hardness=0.04,
                brush="ink",
                taper=0.4,
            )
        c.layer("眼 · 点睛", parent=self.group)
        gloss = []
        with c.edit("眼中浮光"):
            for side in (1, -1):
                z, d, w = self.axes(0.094)
                n = 1j * d * side
                eye = z + n * w * 0.83
                a, b = d * 16 * magnitude, n * 11 * magnitude
                for s, color in [
                    (1.38, "712820"),
                    (1.2, self.gold),
                    (1.01, "442524"),
                    (0.88, "b56b28"),
                    (0.70, "0b1725"),
                ]:
                    p.fill(oval(eye, a * s, b * s), color)
                p.line(
                    oval(eye, a * 0.87, b * 0.88, 0.35, 2.3),
                    "ffce5c",
                    3 * magnitude,
                    0.92,
                    brush="ink",
                )
                p.line(oval(eye, a * 0.66, b * 0.6, -0.97, 0.36), "67d6df", 2, 0.82)
                gloss.append(p.line([eye - 5 - 5j], "fffef2", 6.1 * magnitude))
                p.line([eye - 6 + 1j], "ffffff", 2.2 * magnitude)
                p.line(oval(eye, a * 1.49, b * 1.6, -2.92, 0.29), under, 3, 0.73, brush="ink")
            c.tag(self.name + "·眼光", gloss)


def pad(p, center, radius, angle, warm):
    """A floating leaf whose veins, bite marks and waxy highlights share one contour."""
    u = p.u

    def leaf(a, s=1):
        edge = (
            1
            + 0.043 * sin(3 * a + 2)
            + 0.018 * cos(6 * a - 4)
            + 0.016 * sin(16 * a)
            + 0.009 * cos(34 * a)
            + 0.003 * cos(103 * a)
        )
        edge -= max(0, cos(a * 6 + 0.7)) ** 14 * 0.037
        q = a + angle
        return center + radius * s * edge * complex(cos(q), 0.83 * sin(q))

    sequence = np.linspace(0.12, TAU - 0.09, 212)
    outline = [center] + [leaf(a) for a in sequence]
    shade = "123a38" if warm else "112e34"
    light = "82a954" if warm else "448463"
    p.wash(center + radius * (0.15 + 0.25j), radius * 2.9, "011729", 0.83)
    p.fill([z + 17 + 29j for z in outline], "021628", 0.72)
    p.line([z + 7 + 12j for z in outline], "71c8ba", 2, 0.52)
    p.fill([z + 7j for z in outline], "ac9849")
    p.fill(outline, shade)
    for a in sequence:
        base = leaf(a, 0.03)
        edge = leaf(a, 0.985)
        shade_angle = (0.52 + 0.42 * cos(angle + a + 2.22)) * 0.96
        color = mix(shade, light, shade_angle)
        p.dab(base, edge, radius * 0.047, tone(color, u(-6, 9)), u(0.47, 0.92))
    p.flush("filbert", hardness=0.82, spacing=0.18, variation=0.08)
    for _ in range(round(radius * 1.6)):
        a, f = u(0.12, TAU - 0.11), u(0.08, 0.91)
        col = p.rng.choice(["c3d584", "1c6974", "0d3f32", "bb8e4b"])
        p.dab(
            leaf(a, f), leaf(a + u(-0.02, 0.02), f + u(0.011, 0.095)), u(1.2, 7), col, u(0.1, 0.35)
        )
    p.flush("dry", spacing=0.19)
    for a in np.linspace(0.14, TAU - 0.12, 17):
        path = curve(center, leaf(a - 0.1, 0.32), leaf(a + 0.08, 0.64), leaf(a, 0.98))
        p.line(path, "032d33", radius * 0.021, 0.66, brush="ink")
        p.line(
            [z - 2j for z in path], "baba58" if warm else "9daf65", radius * 0.01, 0.69, brush="ink"
        )
        for b in range(4, 21, 3):
            for sign in (1, -1):
                if a < 0.2 and sign == -1 or a > 6 and sign == 1:
                    continue
                end = leaf(a + u(0.086, 0.194) * sign, min(0.975, b / 24 + 0.143))
                p.line(
                    [path[b], (path[b] + end) * 0.5 - 2j, end], "a8b858", 1.15, 0.43, brush="ink"
                )
    p.line(outline + [center], "ddc674" if warm else "7bbf8a", 2.6, 0.63)
    p.line([leaf(a) for a in np.linspace(3.3, 4.88, 72)], "ffdf83", 2.4, 0.68, brush="ink")
    for _ in range(10):
        q = leaf(u(0.36, TAU - 0.36), u(0.33, 0.86))
        r = u(0.009, 0.046) * radius
        p.fill(oval(q + r * (0.15 + 0.19j), r, 0.89j * r), "011e27", 0.7)
        p.fill(oval(q, r, 0.89j * r), "5dbeab", 0.44)
        p.line(oval(q, r, 0.88j * r, 0.16, 1.97), "d6ecaf", max(0.82, r * 0.18), 0.77, brush="ink")
        p.line([q - r * (0.36 + 0.39j)], "fdffed", max(1.2, r * 0.43), 0.92)


def flower(p, z, radius):
    u = p.u
    p.wash(z + 24 + 37j, radius * 2.45, "001521", 0.86)
    for ring, n, length in [(0, 14, 1), (1, 12, 0.84), (2, 10, 0.65), (3, 8, 0.48)]:
        for i in range(n):
            theta = TAU * (i + 0.23 * ring) / n + u(-0.063, 0.063)
            d = complex(cos(theta), 0.82 * sin(theta))
            petal = radius * length * u(0.84, 1.09)
            side = d * 1j * petal * (0.314 + 0.026 * ring)
            origin = z + radius * 0.046 * d
            end = origin + d * petal - (ring + 1) * 9j
            curl = u(-0.46, 0.46) * side
            a = curve(
                origin,
                origin + side * 0.98 + d * petal * 0.24,
                end + side * 0.52 + curl - d * petal * 0.21,
                end,
            )
            b = curve(
                origin,
                origin - side * 1.1 + d * petal * 0.19,
                end - side * 0.49 + curl - d * petal * 0.13,
                end,
            )
            shadow = mix("853955", "cb7765", 0.51 + 0.33 * cos(theta))
            mid = mix("d46074", "fff1d1", 0.46 + 0.46 * cos(theta + 2.18))
            p.fill([z + 4 + 9j for z in a + b[::-1]], "55233c", 0.54)
            p.fill(a + b[::-1], shadow)
            for k in range(11):
                f = k / 10
                edge = [i * (1 - f) + j * f for i, j in zip(a, b, strict=True)]
                sheen = mix(mid, "fffacb", 0.5 * cos(f * pi) + 0.5)
                p.line(
                    edge,
                    tone(sheen, u(-19, 8)),
                    petal * 0.091,
                    0.94,
                    brush="filbert",
                    secondary=rgb("f9b399"),
                    spacing=0.067,
                    pressure=np.sin(np.linspace(0.03, pi - 0.1, len(edge))) ** 0.82,
                )
                p.line(edge[5:], sheen, u(0.78, 2.5), 0.71, brush="ink")
                p.line(edge[:12], shadow, petal * 0.059, 0.38, brush="ink")
            p.line(a, "fff9da", 3, 0.98, brush="ink")
            p.line(b, "f5b094", 1.1, 0.8, brush="ink")
            p.line(
                [i * 0.47 + j * 0.53 for i, j in zip(a, b, strict=True)][5:],
                "fff4d4",
                2.1,
                0.84,
                brush="ink",
            )
    z -= 5j
    p.wash(z, radius * 0.67, "ed8424", 0.94)
    for _ in range(172):
        a = u(0, TAU)
        base = radius * complex(cos(a), sin(a) * 0.79)
        end = z + base * u(0.08, 0.32) - 13j
        p.line([z + base * 0.032, end], "f9ac24", u(1.5, 3.8), 0.92)
        p.line([end], p.rng.choice(["ffe09a", "ffb21b", "ffffca", "9f4728"]), u(2.1, 6))
    p.fill(oval(z - 9j, 17, 12j), "c88118")
    for _ in range(36):
        q = z - 11j + u(0, 15) * exp(1j * u(0, TAU))
        p.line([q], "ffe692", u(1.3, 4.2))


def lotus(p):
    g = p.c.group("睡莲")
    p.c.layer("浮叶与露珠", parent=g)
    with p.c.batch("荷叶"):
        for args in [
            (1508 + 1656j, 317, 3.6, False),
            (1196 + 1855j, 166, -1.66, True),
            (1512 + 1320j, 106, 2.15, True),
            (356 + 72j, 179, 0.48, False),
            (85 + 343j, 272, 1.07, True),
            (327 + 392j, 116, 0.81, False),
        ]:
            pad(p, *args)
    p.c.layer("花瓣与花心", parent=g)
    with p.c.batch("晨光"):
        flower(p, 266 + 309j, 196)


def currents(p):
    """Broken bands of reflected sky, with luminous points along the turn."""
    u = p.u
    rings = p.c.layer("游丝 · 波光")
    with p.c.batch("水纹"):
        for z, radius, direction in [
            (930 + 513j, 217, -2.18),
            (598 + 1280j, 179, 0.83),
            (297 + 300j, 268, 0.07),
            (1440 + 1726j, 316, 3.76),
            (1294 + 158j, 64, 2.91),
            (231 + 1593j, 70, -1.8),
        ]:
            for i, ratio in enumerate([0.44, 0.61, 1, 1.08, 1.43]):
                phase = u(0, pi)

                def pos(a, offset=0, z=z, radius=radius, ratio=ratio, phase=phase):
                    r = (
                        radius * ratio
                        + 1.85 * sin(4 * a + 0.61)
                        + 1.3 * sin(9 * a + phase)
                        + offset
                    )
                    return z + r * complex(cos(a), 0.74 * sin(a)) * exp(-0.16j)

                for sign in [0, pi]:
                    start = direction + sign - u(0.83, 1.7)
                    t = start
                    for _ in range(3):
                        a = t + u(0.03, 0.31)
                        t = a + u(0.23, 0.91)
                        trail = np.linspace(a, t, 21)
                        opacity = (0.71 if sign == 0 else 0.105) * u(0.66, 1)
                        pigment = p.rng.choice(["95dccc", "9cdddd", "b4dbc0", "ffe9a8"])
                        p.line(
                            [pos(s, 4) for s in trail],
                            "061a2a",
                            u(2, 9),
                            opacity * 0.50,
                            brush="ink",
                        )
                        p.line(
                            [pos(s) for s in trail],
                            pigment,
                            u(1.4, 4.7),
                            opacity,
                            brush="ink",
                            taper=0.23,
                        )
                        if i < 3:
                            p.line(
                                [pos(s, -6) for s in trail[1:12]],
                                "b0f4d8",
                                1.6,
                                opacity * 0.71,
                                brush="ink",
                            )
                        if sign == 0:
                            for _ in range(4):
                                b = u(a, t)
                                p.dab(
                                    pos(b, u(-4, 3)),
                                    pos(b + 0.018),
                                    u(0.7, 3.3),
                                    "fffbe3",
                                    u(0.47, 0.94),
                                )
            p.flush("ink")
        for s in range(4):
            start = [-1.2, 0.44, 2.74, 4.84][s]
            rad = [718, 740, 694, 744][s]
            for i in range(5):
                r = rad + i * 10 + u(-3, 3)
                a = start + u(-0.3, 0.35)
                dt = u(0.33, 1.38)
                arc = oval(795 + 927j, r, r * 1.12j, a, a + dt, 58)
                p.line(
                    arc, "50968d" if i != 2 else "ceb36c", u(1.1, 3.7), u(0.18, 0.62), brush="ink"
                )
                for _ in range(55):
                    t = u(a, a + dt)
                    g = 795 + 927j + (r + u(-62, 62)) * complex(cos(t), sin(t) * 1.12)
                    q = exp(1j * t) * 1j
                    p.dab(
                        g,
                        g + q * u(0.3, 9),
                        u(0.6, 4.9),
                        p.rng.choice(["fff2bb", "d59340", "81cdba"]),
                        u(0.29, 0.98),
                    )
            p.flush("filbert")

    # Ripples pass over the fish and underneath the floating leaves.
    p.c.move_layer(rings, index=sum(n["parent"] is None for n in p.c.layers()) - 2)
    p.c.layer("落花 · 金箔碎光")
    with p.c.batch("漂流的花瓣"):
        for z, l, angle in [
            (1225 + 271j, 83, -0.77),
            (1330 + 214j, 40, -0.5),
            (1371 + 265j, 21, 0.26),
            (736 + 759j, 40, 0.3),
            (771 + 793j, 17, 0.58),
            (802 + 1027j, 36, 2.4),
            (174 + 1670j, 63, -0.48),
            (266 + 1538j, 45, -1.3),
            (119 + 1598j, 28, -1.4),
            (1090 + 1572j, 50, 2.6),
            (1237 + 1492j, 26, 0.5),
            (610 + 1531j, 36, 2.33),
        ]:
            d = exp(1j * angle) * l
            a = curve(z, z + 0.13 * d - 0.28j * d, z + 0.57 * d - 0.37j * d, z + d)
            b = curve(z, z + 0.28 * d + 0.32j * d, z + 0.76 * d + 0.12j * d, z + d)
            p.fill([v + 8 + 14j for v in a + b[::-1]], "031528", 0.62)
            p.fill(a + b[::-1], "de6a55")
            p.line(a, "ffe4bf", l * 0.063, 0.94, brush="ink")
            p.line(b, "f68b56", l * 0.035, 0.96, brush="ink")
            p.line(
                [x * 0.63 + y * 0.37 for x, y in zip(a, b, strict=True)],
                "fcc18e",
                l * 0.15,
                0.96,
                brush="filbert",
            )
            p.line([z], "fff1bc", l * 0.07)
        for center, size in [
            (884 + 445j, 39),
            (807 + 692j, 61),
            (687 + 1346j, 65),
            (146 + 1031j, 58),
            (721 + 562j, 15),
            (1314 + 791j, 34),
            (686 + 139j, 23),
            (785 + 1381j, 24),
            (385 + 629j, 54),
            (1072 + 1460j, 71),
            (189 + 1543j, 37),
        ]:
            for _ in range(7):
                z = center + complex(u(-size, size), u(-size, size))
                if u(0, 1) < 0.49:
                    r = u(2, 9)
                    p.fill(oval(z, r, r * 0.89j), "70beb8", 0.2)
                    p.line(
                        oval(z, r, r * 0.89j, -2.81, -1.19),
                        "e9fef4",
                        max(0.84, r * 0.21),
                        0.93,
                        brush="ink",
                    )
                    p.line(
                        oval(z, r, r * 0.89j, 0.2, 2.02),
                        "5ecaca",
                        max(0.84, r * 0.18),
                        0.74,
                        brush="ink",
                    )
                    p.line([z - 0.41 * r - 0.54j * r], "fff8d9", r * 0.37)
                else:
                    p.line([z], "fbd478", u(2, 7), u(0.54, 1))
            p.wash(center, 68, "ffca5e", 0.17)
            for angle in (0, 1.57):
                d = exp(1j * angle) * u(10, 23)
                p.line(
                    [center - d, center, center + d],
                    "fff6cb",
                    u(1.5, 3.7),
                    0.9,
                    pressure=[0.05, 1, 0.05],
                )
            p.line([center], "ffffe5", u(3, 7))


def study():
    pond = Pond()
    c = pond.c
    pond.water()
    for name, controls, scale, white in [
        (
            "乌金",
            [611 + 1259j, 301 + 1137j, 296 + 717j, 551 + 575j, 681 + 503j, 737 + 411j, 692 + 320j],
            0.90,
            False,
        ),
        (
            "红白",
            [
                951 + 527j,
                1195 + 690j,
                1337 + 965j,
                1118 + 1213j,
                969 + 1382j,
                814 + 1347j,
                767 + 1497j,
            ],
            1.12,
            True,
        ),
    ]:
        actor = Koi(pond, name, controls, scale, white)
        actor.shadow()
        actor.fins()
        actor.body()
        actor.features()

    lotus(pond)
    currents(pond)
    return c


def retouch(c):
    """Test a single glint in a draft, then verify that the accepted edit matches it."""
    point = c.tags()["红白·眼光"][0]
    x, y = c.inspect(point)["points"][0, :2]
    box = (int(x) - 18, int(y) - 18, int(x) + 18, int(y) + 18)
    base = c.snapshot()

    def edit(doc):
        with doc.edit("眼光 · 向光面提亮", base=base.version):
            doc.update(point, color="#fff7cf", size=9.8)
            doc.transform(point, translate=(-1.75, -0.75))

    draft = c.draft()
    edit(draft)
    trial = draft.snapshot()
    report = base.changes(trial, within=box)
    if report["outside"] or not report["inside"]:
        raise RuntimeError("The proposed glint would affect pixels beyond the intended eye")
    assert c.version == base.version
    edit(c)
    assert c.snapshot().changes(trial)["count"] == 0
    return {"box": box, "draft_matches": True, "delta": report}


def run(folder, layered):
    folder.mkdir(parents=True, exist_ok=False)
    c = study()
    report = retouch(c)
    report["size"] = c.size
    report["layers"] = sum(not n["group"] for n in c.layers())
    report["groups"] = sum(n["group"] for n in c.layers())
    report["history"] = len(c.history())
    report["strokes"] = sum(
        mark["kind"] == "stroke"
        for n in c.layers()
        if not n["group"]
        for mark in c.operations(n["id"])
    )
    report["sha256"] = hashlib.sha256(c.read()).hexdigest()
    path = folder / "koi.impasto"
    c.save(path)
    c.export(path.with_suffix(".png"))
    if layered:
        for ext in (".psd", ".ora"):
            c.export(path.with_suffix(ext))
    del c
    reopened = Canvas.open(path)
    assert hashlib.sha256(reopened.read()).hexdigest() == report["sha256"]
    head = reopened.version
    reopened.undo()
    assert (
        reopened.snapshot().changes(reopened.snapshot(revision=head), within=report["box"])
        == report["delta"]
    )
    assert reopened.redo() == head
    (folder / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")
    print(folder, report, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(".artifacts/koi") / uuid4().hex[:10],
        help="new folder to receive the painting, project and report",
    )
    parser.add_argument("--layered", action="store_true", help="also deliver PSD and OpenRaster")
    a = parser.parse_args()
    run(a.output, a.layered)
