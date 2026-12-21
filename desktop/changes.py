"""A bounded, in-memory shortcut for consecutive desktop pen undo/redo.

The revision graph decides what to restore. Only an exact cached layer for
the outgoing revision may borrow unmodified, linear tiles for the next one.
"""

from collections import OrderedDict
from typing import NamedTuple

from impasto.model import union

STANDBY_BYTES = 128 * 1024**2
PEN_BYTES = 24 * 1024**2


class RecentPaint:
    def __init__(self):
        self.steps = OrderedDict()
        self.used = 0

    def remember(self, doc, layer, box, prior):
        # The editor has already rendered both sides of a pen gesture. Save
        # references to touched tiles only, never trigger a second drawing pass.
        if not box:
            return
        renderer = doc._renderer
        parent = doc._history[doc.version].parent
        old = doc._history[parent].state.nodes[layer]
        node = doc._state.nodes[layer]
        new = renderer.cache.get(layer)
        cost = 256
        tiles = None
        if (
            prior
            and new
            and hasattr(new[1], "replace_tiles")
            and tuple(old.blocks) == prior[0]
            and tuple(node.blocks) == new[0]
        ):
            tiles = (prior[1].window_tiles(box), new[1].window_tiles(box))
            cost += sum(renderer._surface_bytes(raw) for raw in tiles)
        limit = min(renderer.budget // 8, PEN_BYTES)
        if cost > limit:
            return
        self.steps[doc.version] = (layer, box, tiles, cost)
        self.used += cost
        self.trim(limit)

    def trim(self, limit):
        while self.used > limit or len(self.steps) > 128:
            self.used -= self.steps.popitem(last=False)[1][-1]

    def focus(self, doc):
        """Last stroke, or the next one on the redo branch after an undo."""
        step = self.steps.get(doc.version)
        if not step and doc._redo:
            step = self.steps.get(doc._redo[-1])
        return step

    def move(self, doc, full, start, end):
        if start == end or abs(end - start) > len(self.steps):
            return None
        backwards = start > end
        revisions = full[min(start, end) + 1 : max(start, end) + 1]
        if not all(rev in self.steps for rev in revisions):
            return None
        renderer = doc._renderer
        original = doc._history[full[start]].state
        touched = {}
        boxes = []
        for rev in reversed(revisions) if backwards else revisions:
            layer, box, tiles, _ = self.steps[rev]
            boxes.append(box)
            if layer not in touched:
                entry = renderer.cache.get(layer)
                if entry and entry[0] == tuple(original.nodes[layer].blocks):
                    touched[layer] = entry[1].fork()
                else:
                    touched[layer] = None
            if tiles is None:
                touched[layer] = None
            elif touched[layer] is not None:
                touched[layer].replace_tiles(tiles[0 if backwards else 1], box)
        for layer, surface in touched.items():
            if surface is not None:
                renderer._retain(layer, tuple(doc._state.nodes[layer].blocks), surface)
        return union(boxes)


class _Layer(NamedTuple):
    key: str
    size: int
    pixels: object
    window: tuple | None = None


class Standby(NamedTuple):
    """One tab's native tiles. No documents, blocks or preview pixels."""

    key: tuple
    layers: list[_Layer]
    paint: RecentPaint | None

    @classmethod
    def capture(cls, key, doc, costs, paint, *, borrow=0):
        renderer = doc._renderer
        focus = paint.focus(doc) if paint else None
        # Without a costly playback trace (e.g. an imported photo), a pen
        # detour should not pin an entire large raster in the background.
        budget = (
            max(STANDBY_BYTES, min(borrow, renderer.budget))
            if costs
            else min(STANDBY_BYTES, PEN_BYTES)
        )
        remain = budget - (paint.used if paint else 0)
        active = focus[0] if focus else None
        region = None
        if focus and renderer.cached_bytes > remain:
            # A continuation normally lands near the previous stroke. Share
            # tiles only, leaving room to upgrade expensive layers below.
            w, h, side = renderer.size
            x, y, r, b = focus[1]
            pad = side // 2
            region = max(0, x - pad), max(0, y - pad), min(w, r + pad), min(h, b + pad)
        saved = {}
        upgrades = []
        for slot, (signature, raw) in sorted(
            renderer.cache.items(),
            key=lambda item: (item[0] == active, costs.get(item[0], 0)),
            reverse=True,
        ):
            window = None
            if isinstance(slot, tuple):
                if not focus:
                    continue
                slot, _ = slot
                window, signature = signature
                if slot in saved or not renderer._covers(window, focus[1]):
                    continue
            node = doc._state.nodes.get(slot)
            if node is None or signature != tuple(node.blocks):
                continue
            entry = _Layer(slot, renderer._surface_bytes(raw), raw, window)
            if region and not window and slot != active:
                cropped = raw.window_tiles(region)
                size = renderer._surface_bytes(cropped)
                if size < entry.size:
                    upgrades.append(entry)
                    entry = _Layer(slot, size, cropped, region)
            if entry.size <= remain:
                saved[slot] = entry
                remain -= entry.size
        for entry in upgrades:
            if entry.key in saved:
                extra = entry.size - saved[entry.key].size
                if extra <= remain:
                    saved[entry.key] = entry
                    remain -= extra
        return cls(key, list(saved.values()), paint) if saved else None

    def trim(self, limit):
        if self.paint:
            self.paint.trim(limit)
            limit -= self.paint.used
        used = sum(row.size for row in self.layers)
        while used > limit:
            used -= self.layers.pop().size
        return bool(self.layers)

    def restore(self, doc):
        renderer = doc._renderer
        for row in reversed(self.layers):
            node = doc._state.nodes.get(row.key)
            if node is None or row.key in renderer.cache:
                continue
            blocks = tuple(node.blocks)
            if row.window is None:
                renderer._retain(row.key, blocks, row.pixels)
            else:
                # The renderer must check coverage and the current pages
                # before using a partial surface, even on the original tab.
                renderer._retain((row.key, "window"), (row.window, blocks), row.pixels)
