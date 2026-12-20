"""Reproducible painting studies. All artwork is built from Impasto primitives."""

from __future__ import annotations

import hashlib
import os
import random
from functools import lru_cache
from pathlib import Path
from uuid import uuid4

from impasto import Canvas, geometry


@lru_cache(maxsize=256)
def rgb(code):
    return tuple(bytes.fromhex(code.lstrip("#")))


def mix(a, b, t):
    a = rgb(a) if isinstance(a, str) else a
    b = rgb(b) if isinstance(b, str) else b
    t = max(0, min(1, t))
    return tuple(round(i + (j - i) * t) for i, j in zip(a, b))


def tone(a, amount):
    a = rgb(a) if isinstance(a, str) else a
    return tuple(max(0, min(255, round(i + amount))) for i in a)


def palette(stops, t):
    t = min(1, max(0, t)) * (len(stops) - 1)
    i = min(len(stops) - 2, int(t))
    return mix(stops[i], stops[i + 1], t - i)


def path(*segments):
    """Absolute line points and cubic segments with (cx1,cy1,cx2,cy2,x,y)."""
    pts = [segments[0]]
    for seg in segments[1:]:
        if len(seg) == 2:
            pts.append(seg)
        else:
            pts.extend(geometry.cubic(pts[-1], seg[:2], seg[2:4], seg[4:6], 24)[1:])
    return pts


class Studio:
    def __init__(self, width, height, seed=14):
        self.c = Canvas(width, height)
        self.rand = random.Random(seed)
        self.u = self.rand.uniform
        self.pick = self.rand.choice
        self.cloud = []

    def stroke(self, col, width, *segments, brush="round", **kw):
        if isinstance(kw.get("secondary"), str):
            kw["secondary"] = rgb(kw["secondary"])
        return self.c.stroke(
            path(*segments),
            rgb(col) if isinstance(col, str) else col,
            width,
            brush=brush,
            seed=self.rand.randrange(2**31),
            **kw,
        )

    def poly(self, col, *segments):
        return self.c.polygon(path(*segments), rgb(col) if isinstance(col, str) else col)

    def oval(self, col, x, y, w, h):
        return self.c.ellipse(x, y, w, h, rgb(col) if isinstance(col, str) else col)

    def mark(self, x, y, dx, dy, size, col):
        self.cloud.append(
            (((x, y), (x + dx, y + dy)), size, rgb(col) if isinstance(col, str) else col)
        )

    def flush(self, brush="filbert", **kw):
        if self.cloud:
            coords, sizes, colors = zip(*self.cloud)
            self.c.strokes(
                coords, colors, sizes, brush=brush, seed=self.rand.randrange(2**31), **kw
            )
            self.cloud.clear()

    def layer(self, name, **kw):
        return self.c.layer(name, **kw)

    def save(self, title):
        """Reopen a fresh project, then refresh the generated copy outside the gallery."""
        c = self.c
        out = Path(os.getenv("IMPASTO_GALLERY", "gallery"))
        projects = Path(os.getenv("IMPASTO_PROJECTS", ".artifacts/projects"))
        out.mkdir(exist_ok=True, parents=True)
        projects.mkdir(exist_ok=True, parents=True)
        frame = c.read()
        digest = hashlib.sha256(frame.tobytes()).hexdigest()
        c.export(out / (title + ".png"))
        if not os.environ.get("IMPASTO_PREVIEW"):
            project = projects / (title + ".impasto")
            if project.exists():
                # Keep any manually edited earlier study.
                project = projects / f"{title}-{uuid4().hex[:8]}.impasto"
            c.save(project)
            c.clear_cache()
            restored = Canvas.open(project)
            assert digest == hashlib.sha256(restored.read().tobytes()).hexdigest()
            assert c.summary() == restored.summary()
            print("project", project)
        print(
            title,
            c.size,
            "strokes",
            sum(1 for n in c.layers() for m in c.operations(n["id"]) if m["kind"] == "stroke"),
            "layers",
            len(c.layers()),
            "sha256",
            digest,
            c.render_stats(),
        )
