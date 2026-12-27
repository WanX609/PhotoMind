"""Value objects shared by the document, renderer and SQLite codec."""

from __future__ import annotations

import math
import re
import struct
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from functools import lru_cache
from itertools import chain
from uuid import uuid4

from ._native import intersections
from .brush import Brush, _Variant

# One little-endian run per submitted call: number of marks and UTC microseconds.
# A vectorized stroke array is one simultaneous submission, never invented intervals.
STAMP = struct.Struct("<Iq")
HEADER = struct.Struct("<If4BI")
POINT = struct.Struct("<7f")
Rect = tuple[int, int, int, int]
Color = tuple[int, int, int, int]


class ConflictError(RuntimeError):
    """The requested edit would overwrite unknown or newer data."""


def check_ppi(ppi):
    if type(ppi) is not int or not 1 <= ppi <= 12000:
        raise ValueError("ppi must be an integer from 1 to 12000")
    return ppi


def version_title(value: str) -> str:
    if not isinstance(value, str) or not value.isprintable() or len(value) > 80:
        raise ValueError("a version name must be a single line up to 80 characters")
    return value.strip()


def _box(box, size):
    if box is None:
        return (0, 0, *size)
    import numpy as np

    if len(box) != 4 or not all(isinstance(v, (int, np.integer)) for v in box):
        raise ValueError("box must be (left, top, right, bottom) in integer pixels")
    x, y, r, b = map(int, box)
    if not (0 <= x < r <= size[0] and 0 <= y < b <= size[1]):
        raise ValueError("empty or out-of-canvas box")
    return x, y, r, b


def uid() -> str:
    return uuid4().hex


@lru_cache(maxsize=4096)
def _parse(name: str) -> Color:
    # Preserve Pillow's integer alpha bytes. Decimal alpha uses CSS's 0..1 scale.
    if len(name) <= 100 and name[:5].lower() == "rgba(":
        match = re.fullmatch(
            r"rgba\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d*\.\d+)\s*\)",
            name,
            re.IGNORECASE,
        )
        if match:
            r, g, b = map(int, match.groups()[:3])
            alpha = float(match[4])
            if max(r, g, b) > 255 or not 0 <= alpha <= 1:
                raise ValueError("expected RGB bytes and decimal alpha in [0,1]")
            return r, g, b, math.floor(alpha * 255 + 0.5)
    from PIL import ImageColor

    return ImageColor.getcolor(name, "RGBA")


def color(c) -> Color:
    if isinstance(c, str):
        return _parse(c)
    import numpy as np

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
    paint: Brush | _Variant | None = None
    lock: bool = False
    selection: bytes | None = None
    # After a border change, samples/masks stay on the paper they were drawn on.
    # This is its (x, y, width, height) in the current canvas. bbox stays searchable.
    frame: Rect | None = None

    @property
    def brush(self):
        return self.paint.expand() if isinstance(self.paint, _Variant) else self.paint

    @property
    def recipe(self):
        return self.paint.base if isinstance(self.paint, _Variant) else self.paint

    def canvas_args(self):
        if not self.frame or self.kind in ("stroke", "filter"):
            return self.args
        dx, dy = self.frame[:2]

        def shift(p):
            return p[0] + dx, p[1] + dy

        if self.kind == "polygon":
            return tuple(map(shift, self.args[0])), self.args[1]
        if self.kind == "raster":
            pos, size, flag, *corners = self.args
            return shift(pos), size, flag, *map(shift, corners)
        a, b, *other = self.args
        return shift(a), shift(b), *other

    @property
    def reads_neighbors(self):
        return self.kind == "filter" or bool(self.paint and self.recipe.wet)

    def coordinates(self):
        """Read geometry without expanding brush settings or copying raster data."""
        if self.kind == "stroke":
            import numpy as np

            pts = np.frombuffer(self.data, dtype="<f4", offset=HEADER.size).reshape(-1, 7)
            if self.frame:
                pts = pts.copy()
                pts[:, :2] += self.frame[:2]
            return pts
        args = self.canvas_args()
        if self.kind == "polygon":
            return args[0]
        if self.kind in ("gradient", "shade"):
            return args[:2]
        if self.kind == "raster":
            (x, y), (w, h), _, *frame = args
            return ((x, y), *(frame or [(x + w, y), (x, y + h)]))
        return ()

    def summary(self, *, endpoints=True):
        points = self.coordinates()
        result = {"has_selection": self.selection is not None, "point_count": len(points)}
        if endpoints and len(points):
            result.update(
                start=tuple(map(float, points[0][:2])), end=tuple(map(float, points[-1][:2]))
            )
        if self.kind == "stroke":
            _, size, r, g, b, a, _ = HEADER.unpack_from(self.data)
            result.update(color=(r, g, b, a), size=size)
        elif self.kind == "polygon":
            result["color"] = self.args[1]
        elif self.kind == "shade":
            result.update(
                stops=self.args[2],
                radial=self.args[3],
                aspect=self.args[4],
                grain=self.args[5],
                seed=self.args[6],
                smooth=len(self.args) > 7 and self.args[7],
            )
        return result

    def info(self):
        result = {"id": self.id, "kind": self.kind, "bounds": self.bbox}
        if self.kind == "stroke":
            _, size, r, g, b, a, seed = HEADER.unpack_from(self.data)
            result.update(
                size=size,
                color=(r, g, b, a),
                seed=seed,
                brush=self.brush,
                points=self.coordinates().copy(),
            )
        else:
            result["args"] = self.canvas_args()
        return result


PAGE_SIZE = 128
_BOX = struct.Struct("<iiii")


class Page:
    """Shared run of immutable marks. Its optional digest describes the exact persisted data."""

    __slots__ = (
        "_bounds",
        "digest",
        "lookup",
        "ops",
        "packed_hash",
        "reads_neighbors",
        "resources",
    )

    def __init__(self, ops, digest=None):
        self.ops = tuple(ops)
        if not 1 <= len(self.ops) <= PAGE_SIZE:
            raise ValueError("empty or oversized operation page")
        self.lookup = {op.id: j for j, op in enumerate(self.ops)}
        if len(self.lookup) != len(self.ops):
            raise ValueError("duplicate operation ID")
        self.reads_neighbors = any(op.reads_neighbors for op in self.ops)
        self._bounds = self._pack_bounds() if len(self.ops) >= 24 else None
        self.digest = digest
        # Dependencies of the exact serialized page, populated by the storage codec.
        self.resources = None
        self.packed_hash = None

    def _pack_bounds(self):
        return b"".join(_BOX.pack(*op.bbox) for op in self.ops)

    def packed_bounds(self):
        """Borrow the search index. Short pages only need one while scheduling."""
        return self._bounds if self._bounds is not None else self._pack_bounds()

    def within(self, box):
        if self._bounds is not None:
            return (self.ops[j] for j in intersections(self._bounds, box))
        return (op for op in self.ops if overlaps(op.bbox, box))


@dataclass(frozen=True, slots=True, eq=False)
class Block:
    """A recording or generation. Unchanged pages are shared across revisions."""

    pages: tuple[Page, ...]
    id: str | None = None
    name: str = ""
    modified: bool = False

    def __iter__(self):
        return chain.from_iterable(p.ops for p in self.pages)

    def __len__(self):
        return sum(len(p.ops) for p in self.pages)

    def __getitem__(self, index):
        page, offset = index
        return self.pages[page].ops[offset]

    def modify(self, indices, fn):
        changes = {}
        for i, j in indices:
            if i not in changes:
                changes[i] = list(self.pages[i].ops)
            changes[i][j] = fn(changes[i][j])
        pages = list(self.pages)
        for i, ops in changes.items():
            keep = tuple(op for op in ops if op is not None)
            pages[i] = Page(keep) if keep else None
        return replace(self, pages=tuple(p for p in pages if p), modified=self.id is not None)

    def map_marks(self, transform, *, check=None):
        """Map in storage order, sharing immutable pages with no replacements."""
        pages = []
        for page in self.pages:
            if check is not None:
                check()
            marks = tuple(map(transform, page.ops))
            if not all(a is b for a, b in zip(marks, page.ops, strict=True)):
                page = Page(marks)
            pages.append(page)
        pages = tuple(pages)
        if self.pages == pages:
            return self
        return replace(self, pages=pages, modified=self.id is not None)


class Recording:
    """Seal full pages once. A live read can only need a fresh copy of the tail."""

    def __init__(self, previous=None):
        self.sealed = []
        self.tail = []
        self.previous = iter(previous) if previous is not None else None

    def extend(self, ops):
        if self.previous is not None:
            # Map provisional calls to the original IDs. A digest check at commit still
            # rejects changed or extra operations, even if the call grouping differs.
            ops = [replace(op, id=next(self.previous, op).id) for op in ops]
        start = 0
        if self.tail:
            start = min(PAGE_SIZE - len(self.tail), len(ops))
            self.tail.extend(ops[:start])
            if len(self.tail) == PAGE_SIZE:
                self.sealed.append(Page(self.tail))
                self.tail.clear()
        while start + PAGE_SIZE <= len(ops):
            self.sealed.append(Page(ops[start : start + PAGE_SIZE]))
            start += PAGE_SIZE
        self.tail.extend(ops[start:])
        return ops

    def freeze(self, key=None, name=""):
        pages = tuple(self.sealed)
        if self.tail:
            pages += (Page(self.tail),)
        return Block(pages, key, name)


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
    adjustment: tuple[str, float] | None = None

    def clone(self):
        return replace(
            self,
            children=None if self.children is None else self.children.copy(),
            blocks=self.blocks.copy(),
        )

    def matches(self, other):
        """Compare all properties and original operations, including IDs, across sessions."""
        if self == other:
            return True
        if (
            other is None
            or len(self.blocks) != len(other.blocks)
            or replace(self, blocks=[]) != replace(other, blocks=[])
        ):
            return False
        for x, y in zip(self.blocks, other.blocks, strict=True):
            if x is y:
                continue
            if (x.id, x.name, x.modified, len(x.pages)) != (y.id, y.name, y.modified, len(y.pages)):
                return False
            for p, q in zip(x.pages, y.pages, strict=True):
                if p is q or (p.digest and p.digest == q.digest):
                    continue
                if p.ops != q.ops:
                    return False
        return True

    @property
    def count(self):
        return sum(map(len, self.blocks))


_LAYER_DEFAULTS = {
    "parent": None,
    "group": False,
    "visible": True,
    "locked": False,
    "mode": "normal",
    "opacity": 1.0,
    "clip": False,
    "mask": False,
    "alpha_lock": False,
}


@dataclass(slots=True)
class State:
    roots: list[str]
    nodes: dict[str, Layer]
    active: str
    tags: dict[str, tuple[str, ...]] = field(default_factory=dict)
    size: tuple[int, int] | None = None
    ppi: int = 72
    composite_space: str = "linear"
    channel_depth: int = 16
    # Replace the mapping on write. Clones and frozen recovery jobs share the old one.
    attachments: dict[str, bytes] = field(default_factory=dict)

    def layer_rows(self, *, brief=False, masked=(), counts=None):
        # Iterative so inspecting the tree cannot keep tile caches in a closure cycle.
        result = []
        pending = [(None, k) for k in reversed(self.roots)]
        while pending:
            parent, k = pending.pop()
            n = self.nodes[k]
            row = {
                "id": k,
                "parent": parent,
                "name": n.name,
                "group": n.children is not None,
                **({"adjustment": n.adjustment} if n.adjustment else {}),
                "visible": n.visible,
                "locked": n.locked,
                "mode": n.mode,
                "opacity": n.opacity,
                "clip": n.clip,
                "mask": n.mask is not None or k in masked,
                "alpha_lock": n.alpha_lock,
            }
            if brief:
                row = {
                    k: v
                    for k, v in row.items()
                    if k not in _LAYER_DEFAULTS or v != _LAYER_DEFAULTS[k]
                }
            else:
                row["count"] = n.count if counts is None else counts[k]
            result.append(row)
            if n.children:
                pending.extend((k, child) for child in reversed(n.children))
        return result

    def brief(self, revision, *, masked=()):
        return {
            "size": self.size,
            "ppi": self.ppi,
            **(
                {"composite_space": self.composite_space, "channel_depth": self.channel_depth}
                if self.composite_space != "linear" or self.channel_depth != 16
                else {}
            ),
            "revision": revision,
            "active": self.active,
            "layers": self.layer_rows(brief=True, masked=masked),
            "tags": list(self.tags),
        }

    def summary(self, head, history, redo, names, choices, *, masked=(), counts=None):
        """The same wire representation for a loaded canvas and its on-disk index."""
        return {
            "size": self.size,
            "ppi": self.ppi,
            "revision": head,
            "active": self.active,
            "history": len(history),
            **({"version_name": names[head]} if head in names else {}),
            "undo": history[head].parent is not None,
            "redo": bool(redo),
            "layers": self.layer_rows(masked=masked, counts=counts),
            "tags": list(self.tags),
            **({"choices": choices.copy()} if choices else {}),
        }

    def clone(self):
        return State(
            self.roots.copy(),
            {k: v.clone() for k, v in self.nodes.items()},
            self.active,
            self.tags.copy(),
            self.size,
            self.ppi,
            self.composite_space,
            self.channel_depth,
            self.attachments,
        )

    def share_pages(self, original):
        """Reattach verified immutable pages when importing a separately opened trial.

        Operation IDs survive edits, so only identical persisted page contents can
        establish sharing. Preserve all incoming block metadata and layer order.
        """
        # Unframed legacy masks inherit their paper. A resize can change their
        # decoded bounds even when the serialized page and pixel count match.
        if self.size != original.size:
            return
        for key, layer in self.nodes.items():
            if key not in original.nodes or not layer.blocks:
                continue
            previous = original.nodes[key].blocks
            known = {p.digest: p for block in previous for p in block.pages if p.digest}
            if not known:
                continue
            for i, block in enumerate(layer.blocks):
                shared = tuple(known.get(p.digest, p) for p in block.pages)
                if shared != block.pages:
                    layer.blocks[i] = replace(block, pages=shared)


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
    # Only multi-layer appends need a separate run order. Marks are already
    # ordered inside each layer. A revision is still one undo operation.
    runs: tuple[tuple[str, int], ...] = ()
    timing: bytes = b""


def history_rows(history, head, names, limit):
    """Describe both stored revision records and fully materialized revisions."""
    from itertools import islice

    tail = history.values()
    if limit is not None:
        tail = reversed(list(islice(reversed(tail), max(0, limit))))
    return [
        {
            "id": r.id,
            "parent": r.parent,
            "label": r.label,
            **({"name": names[r.id]} if r.id in names else {}),
            "time": r.created,
            "current": r.id == head,
            "restored_from": r.restored_from,
        }
        for r in tail
    ]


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
    import numpy as np

    size = float(size)
    if not 0.01 <= size <= 4096:
        raise ValueError(f"diameter must be 0.01..4096 px, got {size}")
    if not 0 <= seed < 2**32:
        raise ValueError(f"seed must be uint32, got {seed}")
    try:
        p = np.asarray(path, dtype="<f4")
    except ValueError:
        if (
            not isinstance(path, (list, tuple))
            or not 1 <= len(path) <= 1_000_000
            or not all(
                isinstance(row, (list, tuple, np.ndarray))
                and np.ndim(row) == 1
                and len(row) in (2, 3)
                for row in path
            )
        ):
            raise ValueError(
                "use XY or XY-pressure points, or a uniform trajectory width"
            ) from None
        p = np.asarray([(*row, 1.0) if len(row) == 2 else row for row in path], dtype="<f4")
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
    import numpy as np

    if not np.isfinite(a).all() or np.max(np.abs(a)) >= 1e7:
        raise ValueError("all trajectory values must be finite and below 10,000,000")
    if a[..., 2].min() < 0 or a[..., 2].max() > 1 or np.abs(a[..., 4:6]).max() > 1:
        raise ValueError("pressure must be in [0,1], tilt components in [-1,1]")
    if a[..., 3].min() < 0 or np.any(np.diff(a[..., 3], axis=-1) < 0):
        raise ValueError("stroke time must be nonnegative and nondecreasing")
    lengths = np.linalg.norm(np.diff(a[..., :2].astype("f8"), axis=-2), axis=-1).sum(axis=-1)
    if np.any(lengths > 999_999):
        raise ValueError("stroke is too long")


def stroke_array(paths, brush, sizes, colors, seed, lock, selection, *, tint=None) -> list[Op]:
    """Vectorized validation and packing of equal-length N x P x (2..7) paths."""
    import numpy as np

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
        ink = color(colors)
        colors = [tint(ink) if tint else ink] * n
    else:
        if len(colors) != n:
            raise ValueError("expected one color per stroke")
        colors = [tint(color(c)) for c in colors] if tint else [color(c) for c in colors]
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
