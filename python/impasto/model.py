"""Value objects shared by the document, renderer and SQLite codec."""

from __future__ import annotations

import math
import struct
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from functools import lru_cache
from uuid import uuid4

import numpy as np
from PIL import ImageColor

from .brush import Brush

HEADER = struct.Struct("<If4BI")
POINT = struct.Struct("<7f")
Rect = tuple[int, int, int, int]
Color = tuple[int, int, int, int]


def uid() -> str:
    return uuid4().hex


@lru_cache(maxsize=4096)
def _parse(name: str) -> Color:
    return ImageColor.getcolor(name, "RGBA")


def color(c) -> Color:
    if isinstance(c, str):
        return _parse(c)
    values = tuple(c)
    if len(values) not in (3, 4) or not all(
        isinstance(v, (int, np.integer)) and 0 <= v <= 255 for v in values
    ):
        raise ValueError("color must be a CSS string or 3/4 bytes")
    return tuple(map(int, values)) + (255,) * (len(values) == 3)


def point(p):
    x, y = map(float, p)
    if not (abs(x) < 1e7 and abs(y) < 1e7):
        raise ValueError("coordinates must be finite and smaller than 10,000,000 px")
    return x, y


def rect(points, pad=0.0) -> Rect:
    xs, ys = zip(*points)
    return (
        math.floor(min(xs) - pad),
        math.floor(min(ys) - pad),
        math.ceil(max(xs) + pad),
        math.ceil(max(ys) + pad),
    )


def overlaps(a: Rect, b: Rect) -> bool:
    return a[0] < b[2] and a[1] < b[3] and b[0] < a[2] and b[1] < a[3]


def union(boxes: Iterable[Rect]) -> Rect:
    x, y, u, v = zip(*boxes)
    return min(x), min(y), max(u), max(v)


@dataclass(frozen=True, slots=True)
class Op:
    """One addressable drawing operation, with no live references to the generator."""

    id: str
    kind: str
    bbox: Rect
    args: tuple = ()
    data: bytes = b""
    brush: Brush | None = None
    lock: bool = False
    selection: bytes | None = None

    @property
    def reads_neighbors(self):
        return self.kind == "filter" or bool(self.brush and self.brush.wet)

    def info(self):
        result = dict(id=self.id, kind=self.kind, bounds=self.bbox)
        if self.kind == "stroke":
            _, size, r, g, b, a, seed = HEADER.unpack_from(self.data)
            result.update(
                size=size,
                color=(r, g, b, a),
                seed=seed,
                brush=self.brush,
                points=np.frombuffer(self.data, dtype="<f4", offset=16).reshape(-1, 7).copy(),
            )
        else:
            result["args"] = self.args
        return result


@dataclass(frozen=True, slots=True)
class Block:
    """An anonymous paint page or a named, replaceable generation."""

    ops: tuple[Op, ...]
    id: str | None = None
    name: str = ""
    modified: bool = False


@dataclass(slots=True)
class Layer:
    id: str
    name: str
    children: list[str] | None = None
    visible: bool = True
    locked: bool = False
    opacity: float = 1.0
    mode: str = "normal"
    clip: bool = False
    alpha_lock: bool = False
    mask: bytes | None = None
    blocks: list[Block] = field(default_factory=list)

    def clone(self):
        return replace(
            self,
            children=None if self.children is None else self.children.copy(),
            blocks=self.blocks.copy(),
        )

    @property
    def count(self):
        return sum(len(b.ops) for b in self.blocks)


@dataclass(slots=True)
class State:
    roots: list[str]
    nodes: dict[str, Layer]
    active: str
    tags: dict[str, tuple[str, ...]] = field(default_factory=dict)

    def clone(self):
        return State(
            self.roots.copy(),
            {k: v.clone() for k, v in self.nodes.items()},
            self.active,
            self.tags.copy(),
        )


@dataclass(frozen=True, slots=True)
class Revision:
    id: str
    parent: str | None
    label: str
    created: str
    state: State
    restored_from: str | None = None
    request: str | None = None
    digest: str | None = None


def stroke_op(
    path,
    *,
    brush: Brush,
    color_value: Color,
    size: float,
    seed: int,
    pressure=None,
    time=None,
    tilt=None,
    rotation=None,
    identity=None,
    lock=False,
    selection=None,
) -> Op:
    """Path columns are x,y[,pressure[,seconds[,tilt_x,tilt_y[,rotation]]]]."""
    size = float(size)
    if not 0.01 <= size <= 4096 or not 0 <= seed < 2**32:
        raise ValueError("diameter must be 0.01..4096 px and seed must be uint32")
    p = np.asarray(path, dtype="<f4")
    if p.ndim != 2 or not 1 <= len(p) <= 1_000_000 or p.shape[1] not in (2, 3, 4, 6, 7):
        raise ValueError("path must have 1..1,000,000 points of 2, 3, 4, 6 or 7 columns")
    n, width = p.shape
    arr = np.zeros((n, 7), dtype="<f4")
    arr[:, 2] = 1
    arr[:, :width] = p
    if width < 4:
        arr[:, 3] = np.arange(n, dtype=np.float32) / 120
    for channel, values in ((2, pressure), (3, time), (slice(4, 6), tilt), (6, rotation)):
        if values is not None:
            arr[:, channel] = values
    validate_points(arr)
    pad = (1 + brush.scatter) * size + 5
    bbox = (
        math.floor(float(arr[:, 0].min()) - pad),
        math.floor(float(arr[:, 1].min()) - pad),
        math.ceil(float(arr[:, 0].max()) + pad),
        math.ceil(float(arr[:, 1].max()) + pad),
    )
    return Op(
        identity or uid(),
        "stroke",
        bbox,
        (),
        HEADER.pack(n, size, *color_value, int(seed)) + arr.tobytes(),
        brush,
        lock,
        selection,
    )


def validate_points(a):
    if not np.isfinite(a).all() or np.max(np.abs(a)) >= 1e7:
        raise ValueError("all trajectory values must be finite and below 10,000,000")
    if a[..., 2].min() < 0 or a[..., 2].max() > 1 or np.abs(a[..., 4:6]).max() > 1:
        raise ValueError("pressure must be in [0,1], tilt components in [-1,1]")
    if a[..., 3].min() < 0 or np.any(np.diff(a[..., 3], axis=-1) < 0):
        raise ValueError("stroke time must be nonnegative and nondecreasing")
    lengths = np.linalg.norm(np.diff(a[..., :2].astype("f8"), axis=-2), axis=-1).sum(axis=-1)
    if np.any(lengths > 999_999):
        raise ValueError("stroke is too long")


def stroke_array(paths, brush, sizes, colors, seed, lock, selection) -> list[Op]:
    """Vectorized validation and packing of equal-length N x P x (2..7) paths."""
    a = np.asarray(paths, dtype="<f4")
    if a.ndim != 3 or a.shape[2] not in (2, 3, 4, 6, 7) or not 1 <= a.shape[1] <= 1_000_000:
        raise ValueError("expected N x P x (2,3,4,6 or 7) trajectory data")
    n, count, width = a.shape
    if n == 0:
        return []
    if not 0 <= seed < 2**32:
        raise ValueError("seed must be uint32")
    points = np.zeros((n, count, 7), dtype="<f4")
    points[:, :, 2] = 1
    points[:, :, 3] = np.arange(count, dtype="f4") / 120
    points[:, :, :width] = a
    validate_points(points)
    sizes = np.broadcast_to(np.asarray(sizes, dtype="<f4"), (n,))
    if not ((sizes >= 0.01) & (sizes <= 4096)).all():
        raise ValueError("invalid diameter")
    if isinstance(colors, str) or (
        len(colors) in (3, 4) and isinstance(colors[0], (int, np.integer))
    ):
        colors = [color(colors)] * n
    else:
        if len(colors) != n:
            raise ValueError("expected one color per stroke")
        colors = [color(c) for c in colors]
    pad = sizes.astype("f8")[:, None] * (1 + brush.scatter) + 5
    low = np.floor(points[:, :, :2].min(axis=1) - pad)
    high = np.ceil(points[:, :, :2].max(axis=1) + pad)
    boxes = np.column_stack((low, high)).astype(np.int32).tolist()
    return [
        Op(
            uid(),
            "stroke",
            tuple(boxes[i]),
            (),
            HEADER.pack(count, sizes[i], *colors[i], (int(seed) + i) & 0xFFFFFFFF)
            + points[i].tobytes(),
            brush,
            lock,
            selection,
        )
        for i in range(n)
    ]
