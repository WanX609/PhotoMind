"""Replay ordered operations. A tile cache never owns an edit."""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Iterable
from itertools import chain, groupby

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter

from ._native import Surface
from .model import Op, State, union


def pixels(surface, box, linear=False, parallel=True):
    x, y, r, b = box
    data = surface.read(box, linear, parallel)
    return np.frombuffer(data, dtype="<f4" if linear else "u1").reshape((b - y, r - x, 4))


def apply_filter(surface, box, op, parallel):
    kind, amount = op.args
    buf = pixels(surface, box, False, parallel)
    im = Image.fromarray(buf)
    if kind == "blur":
        # Premultiply before filtering transparent edges in the 8-bit effect path.
        im = im.convert("RGBa").filter(ImageFilter.GaussianBlur(amount)).convert("RGBA")
    else:
        enhancers = {
            "brightness": ImageEnhance.Brightness,
            "contrast": ImageEnhance.Contrast,
            "saturation": ImageEnhance.Color,
            "sharpness": ImageEnhance.Sharpness,
        }
        im = enhancers[kind](im).enhance(amount)
    surface.write((0, 0), im.size, im.tobytes(), True, False)


def items(blocks):
    return chain.from_iterable(blocks)


def pages(blocks):
    return chain.from_iterable(b.pages for b in blocks)


def _draw_key(op):
    # A feathered selection must be applied after each stroke, not after the entire batch.
    return (op.kind, op.brush, op.lock, op.id if op.selection is not None else None)


def _changed(before, after):
    """Conservative union for inserts/removals/reorders, retaining unchanged tails."""
    i = 0
    end = min(len(before), len(after))
    while i < end and before[i] is after[i]:
        i += 1
    j = 0
    while j < end - i and before[-1 - j] is after[-1 - j]:
        j += 1
    return before[i : len(before) - j], after[i : len(after) - j]


class Renderer:
    def __init__(self, width, height, tile, parallel=True, cache_mb=512):
        self.size = (width, height, tile)
        self.parallel = parallel
        self.budget = cache_mb * 1024**2
        self.cache = OrderedDict()
        self.full = (0, 0, width, height)
        self.stats = {}
        self.reset_stats()

    def reset_stats(self):
        self.stats = {
            "full": 0,
            "incremental": 0,
            "appends": 0,
            "cache_hits": 0,
            "operations": 0,
            "dabs": 0,
            "paint_calls": 0,
        }

    def clear(self):
        self.cache.clear()

    @property
    def cached_bytes(self):
        return sum(s.tile_count() * self.size[2] ** 2 * 16 for _, s in self.cache.values())

    def _paint(self, s, ops: Iterable[Op]):
        for (kind, brush, lock, _), group in groupby(ops, key=_draw_key):
            if kind == "stroke":
                marks = list(group)
                old = s.fork() if marks[0].selection is not None else None
                records = b"".join(op.data for op in marks)
                self.stats["dabs"] += s.paint(
                    brush.settings(), records, brush.tip, lock, brush.texture
                )
                self.stats["operations"] += len(marks)
                self.stats["paint_calls"] += 1
                if old is not None:
                    s.restrict(old, marks[0].selection)
                continue
            for op in group:
                self.stats["operations"] += 1
                old = s.fork() if op.selection is not None else None
                if kind == "gradient":
                    s.ramp(*op.args, lock)
                elif kind == "polygon":
                    s.fill_path(*op.args, lock)
                elif kind == "raster":
                    pos, size, replace = op.args
                    s.write(pos, size, op.data, replace, lock)
                elif kind == "filter":
                    apply_filter(s, self.full, op, self.parallel)
                else:
                    raise ValueError(f"unknown operation: {kind}")
                if old is not None:
                    s.restrict(old, op.selection)

    def _redraw(self, old, blocks):
        if old is not None:
            before, base = old
            removed, added = _changed(before, blocks)
            if not removed and not added:
                self.stats["cache_hits"] += 1
                return base
            if (
                not removed
                and len(blocks) == len(before) + len(added)
                and (not before or blocks[len(before) - 1] is before[-1])
            ):
                s = base.fork()
                self._paint(s, items(added))
                self.stats["appends"] += 1
                return s
            # A generation can hold 100k marks. Its container identity changes even for
            # one edited point, so trim the unchanged operation prefix and suffix too.
            old_pages, new_pages = _changed(tuple(pages(removed)), tuple(pages(added)))
            old_ops = tuple(chain.from_iterable(page.ops for page in old_pages))
            new_ops = tuple(chain.from_iterable(page.ops for page in new_pages))
            if (
                added
                and removed
                and added[-1] is blocks[-1]
                and removed[-1] is before[-1]
                and new_pages
                and added[-1].pages
                and new_pages[-1] is added[-1].pages[-1]
                and len(new_ops) > len(old_ops)
                and all(a is b for a, b in zip(old_ops, new_ops))
            ):
                s = base.fork()
                self._paint(s, new_ops[len(old_ops) :])
                self.stats["appends"] += 1
                return s
            gone, fresh = _changed(old_ops, new_ops)
            changed = gone + fresh
            if not changed:
                return base
            left, top, right, bottom = union(m.bbox for m in changed)
            x, y = max(left, 0), max(top, 0)
            r, b = min(self.full[2], right), min(self.full[3], bottom)
            if r <= x or b <= y:
                return base
            # Wet dabs read previously painted pixels. A bounded replay cannot establish
            # their incoming state, so any such layer is replayed completely.
            if (r - x) * (b - y) < 0.65 * self.full[2] * self.full[3] and not any(
                page.reads_neighbors for page in pages(blocks)
            ):
                area = (x, y, r, b)
                s = base.fork()
                s.set_clip(area)
                s.clear()
                self._paint(s, (m for page in pages(blocks) for m in page.within(area)))
                s.set_clip(self.full)
                self.stats["incremental"] += 1
                return s
        self.stats["full"] += 1
        s = Surface(*self.size)
        self._paint(s, items(blocks))
        return s

    def layer(self, node):
        blocks = tuple(node.blocks)
        s = self._redraw(self.cache.pop(node.id, None), blocks)
        self.cache[node.id] = (blocks, s)
        while self.cache and self.cached_bytes > self.budget:
            self.cache.popitem(last=False)
        return s

    def draw(self, state: State, source=None, point=None):
        def render_layer(node):
            raw = self.layer(node) if node.children is None else stack(node.children)
            mask = node.mask or b""
            if point is not None:
                if node.children is None:
                    raw = raw.one(*point)
                if mask:
                    offset = point[1] * self.size[0] + point[0]
                    mask = mask[offset : offset + 1]
            if node.mask is not None or node.opacity != 1:
                raw = raw.fork()
                raw.mask(mask, node.opacity)
            return raw

        def stack(ids):
            combined = Surface(*self.size) if point is None else Surface.blank_pixel()
            i = 0
            while i < len(ids):
                node = state.nodes[ids[i]]
                i += 1
                if node.clip or not node.visible:
                    # An orphaned clip, including one whose base is hidden, contributes nothing.
                    continue
                base = render_layer(node)
                if i < len(ids) and state.nodes[ids[i]].clip:
                    base = base.fork()
                    while i < len(ids) and state.nodes[ids[i]].clip:
                        overlay = state.nodes[ids[i]]
                        if overlay.visible:
                            base.composite(
                                render_layer(overlay), 1, overlay.mode, self.parallel, True
                            )
                        i += 1
                combined.composite(base, 1, node.mode, self.parallel)
            return combined

        return stack(state.roots) if source is None else render_layer(state.nodes[source]).fork()
