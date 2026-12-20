"""Two handoff techniques from field-kit. Import this file explicitly to paint with them."""

import math
from random import Random

from impasto import Kit

kit = Kit()


@kit.tool
def spruce(
    c,
    x,
    y,
    h,
    colors=("#183449", "#376070", "#839cb3", "#d5e0e8"),
    *,
    seed=0,
    width=0.18,
    lean=0,
    snow=0.72,
    tiers=16,
):
    """从根部 (x,y) 向上画云杉，width 为半宽与树高之比，lean 为树梢水平偏移，snow 为积雪概率。
    四色依次为树影、针叶、雪影、雪光。只落在当前绘画层。
    """
    if not 0 <= snow <= 1 or not math.isfinite(h) or h <= 0 or tiers < 1:
        raise ValueError("expected positive height, tiers >= 1 and snow in [0, 1]")
    rng = Random(seed)
    ink, pine, cool, light = colors
    c.stroke([(x, y, 1), (x + lean, y - h, 0.05)], ink, h * 0.028)
    for j in range(tiers):
        level = 0.025 + 0.88 * j / tiers
        cx = x + lean * (1 - level)
        cy = y - h * (1 - level)
        radius = width * h * (0.06 + level**0.7)
        size = h * (1.1 + level) * 0.51 / tiers
        for sign in [-1, 1, rng.choice([-1, 1])]:
            dx = sign * radius * rng.uniform(0.55, 1.16)
            dy = rng.uniform(0.06, 0.135) * h
            path = [(cx, cy, 0.42), (cx + 0.4 * dx, cy + dy * 0.68, 1), (cx + dx, cy + dy, 0.13)]
            c.stroke(path, ink, size * 1.4, brush="oil", seed=rng.randrange(1000))
            for i in range(5):
                t = i * 0.19 + rng.uniform(0.02, 0.15)
                px, py = cx + dx * t, cy + dy * t**0.68
                tip = [
                    (px, py - size * 0.46, 0.65),
                    (px + dx * 0.18, py + size * rng.uniform(0.2, 1), 0.1),
                ]
                c.stroke(tip, rng.choice([ink, pine]), size, brush="oil")
            if rng.random() < snow:
                for color, offset, scale in [(cool, 0.38, 0.8), (light, 0.62, 0.39)]:
                    edge = [
                        (cx + dx * t, cy + dy * t**0.68 - size * offset, pressure)
                        for t, pressure in [
                            (0.19, 0.18),
                            (0.42, 0.91),
                            (0.63, 0.56),
                            (0.8, 1),
                            (0.98, 0.1),
                        ]
                    ]
                    c.stroke(edge, color, size * scale, brush="oil")


@kit.tool
def reflection(c, x, y, w, h, color, *, seed=1, opacity=0.6, chop=3, taper=0.9):
    """从水线中心向下抹倒影，w 为全宽，h 为深度，chop 为水平错位，taper 为 1 时收尖，负值时放宽。"""
    if not math.isfinite(h) or h <= 0 or not 0 <= opacity <= 1:
        raise ValueError("expected positive depth and opacity in [0, 1]")
    rng = Random(seed)
    t = 0
    while t < h:
        ratio = t / h
        center = x + rng.gauss(0, chop * (0.3 + ratio))
        radius = w * 0.5 * (1 - ratio * taper) * rng.uniform(0.68, 1.2)
        path = [
            (center - radius, y + t, 0.25),
            (center, y + t, 1),
            (center + radius, y + t + 0.4, 0.24),
        ]
        c.stroke(
            path,
            color,
            rng.uniform(2, 5),
            opacity=opacity * (1 - 0.68 * ratio),
            brush="oil",
            seed=rng.randrange(500),
        )
        t += rng.uniform(0.53, 1.6)


if __name__ == "__main__":
    print(kit.catalog())
