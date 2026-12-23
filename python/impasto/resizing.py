"""Resize a revision's native paint, retaining its editable marks and bitmaps."""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
from PIL import Image

from .drawing import _move_raster
from .model import HEADER, Page, point, rect

_ANCHORS = (
    "top-left",
    "top",
    "top-right",
    "left",
    "center",
    "right",
    "bottom-left",
    "bottom",
    "bottom-right",
)


def on_canvas(op, size, masks):
    """Put an old mark into current coordinates for a geometry edit or scaling."""
    if op.frame is None:
        return op
    x, y, w, h = op.frame
    l, t, r, b = op.bbox
    mask = op.selection
    if (
        mask is not None
        or l < x
        or t < y
        or r > x + w
        or b > y + h
        or op.kind in ("gradient", "shade", "filter")
    ):
        key = (op.frame, id(mask))
        if key not in masks:
            source = (
                Image.new("L", (w, h), 255) if mask is None else Image.frombytes("L", (w, h), mask)
            )
            target = Image.new("L", size)
            target.paste(source, (x, y))
            masks[key] = target.tobytes()
        mask = masks[key]
    data = op.data
    if op.kind == "stroke":
        data = data[: HEADER.size] + op.coordinates().tobytes()
    # A gradient's endpoints only set its direction. Once the old paper edge
    # becomes a movable mask, the ink can reach anywhere on the current canvas.
    bounds = (0, 0, *size) if op.kind in ("gradient", "shade") else op.bbox
    return replace(op, frame=None, bbox=bounds, selection=mask, args=op.canvas_args(), data=data)


def resize_state(original, size, mode, anchor, ppi):
    if mode not in ("canvas", "image"):
        raise ValueError("mode must be canvas or image")
    if anchor not in _ANCHORS or (mode == "image" and anchor != "center"):
        raise ValueError("canvas anchor must be one of " + ", ".join(_ANCHORS))
    state = original.clone()
    state.size, state.ppi = size, ppi
    if size == original.size:
        return state
    old_w, old_h = original.size
    w, h = size
    index = _ANCHORS.index(anchor)
    scaling = mode == "image"
    dx = 0 if scaling else int((w - old_w) * (index % 3) / 2)
    dy = 0 if scaling else int((h - old_h) * (index // 3) / 2)
    sx, sy = (w / old_w, h / old_h) if scaling else (1, 1)
    diameter = math.sqrt(sx * sy)
    whole = (0, 0, w, h)
    masks = {}

    frames = {}

    def mask(data):
        key = id(data)
        if key not in masks:
            image = Image.frombytes("L", original.size, data)
            if scaling:
                target = image.resize(size, Image.Resampling.LANCZOS)
            else:
                target = Image.new("L", size)
                target.paste(image, (dx, dy))
            masks[key] = target.tobytes()
        return masks[key]

    def move(points):
        return tuple(point((x * sx + dx, y * sy + dy)) for x, y in points)

    def effect(args):
        if scaling and args[0] == "blur":
            radius = args[1] * diameter
            if radius > 256:
                raise ValueError("scaled blur exceeds 256 px")
            return ("blur", radius)
        return args

    def mark(op):
        if not scaling:
            if op.frame not in frames:
                x, y, a, b = op.frame or (0, 0, old_w, old_h)
                frame = (x + dx, y + dy, a, b)
                if max(map(abs, frame)) >= 10_000_000:
                    raise ValueError("translated paper is outside the coordinate range")
                frames[op.frame] = None if frame == (0, 0, w, h) else frame
            l, t, r, b = op.bbox
            box = (l + dx, t + dy, r + dx, b + dy)
            if max(map(abs, box)) >= 10_000_000:
                raise ValueError("translated path is outside the coordinate range")
            return replace(op, frame=frames[op.frame], bbox=box)

        op = on_canvas(op, original.size, masks)
        selection = mask(op.selection) if op.selection is not None else None
        if op.kind == "stroke":
            count, d, *ink = HEADER.unpack_from(op.data)
            d *= diameter
            if not 0.01 <= d <= 4096:
                raise ValueError("scaled stroke diameter must be 0.01..4096 px")
            pts = op.coordinates().copy()
            pts[:, 0] *= sx
            pts[:, 1] *= sy
            pad = d * (1 + op.recipe.scatter) + 5
            box = (
                math.floor(float(pts[:, 0].min()) - pad),
                math.floor(float(pts[:, 1].min()) - pad),
                math.ceil(float(pts[:, 0].max()) + pad),
                math.ceil(float(pts[:, 1].max()) + pad),
            )
            if max(map(abs, box)) >= 10_000_000 or not np.isfinite(d):
                raise ValueError("scaled path is outside the coordinate range")
            return replace(
                op,
                args=(),
                data=HEADER.pack(count, d, *ink) + pts.tobytes(),
                bbox=box,
                selection=selection,
            )
        if op.kind == "raster":
            return replace(_move_raster(op, move), selection=selection)
        if op.kind == "polygon":
            path = move(op.args[0])
            return replace(op, args=(path, op.args[1]), bbox=rect(path, 1), selection=selection)
        if op.kind in ("gradient", "shade"):
            a, b = move(op.args[:2])
            if np.array_equal(np.float32(a), np.float32(b)):
                raise ValueError("gradient endpoints coincide after resizing")
            return replace(op, args=(a, b, *op.args[2:]), bbox=whole, selection=selection)
        if op.kind == "filter":
            return replace(op, args=effect(op.args), bbox=whole, selection=selection)
        raise ValueError("unsupported operation in resized canvas")

    for node in state.nodes.values():
        if node.mask is not None:
            node.mask = mask(node.mask)
        elif node.adjustment and not scaling and (w > old_w or h > old_h):
            # A blur on the old stack must not paint into the new margins.
            edge = Image.new("L", size)
            edge.paste(255, (dx, dy, dx + old_w, dy + old_h))
            node.mask = edge.tobytes()
        if node.adjustment:
            node.adjustment = effect(node.adjustment)
        node.blocks = [
            replace(
                block,
                pages=tuple(Page(mark(op) for op in p.ops) for p in block.pages),
                modified=block.modified or block.id is not None,
            )
            for block in node.blocks
        ]
    return state
