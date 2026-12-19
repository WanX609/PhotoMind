"""A bounded, in-memory shortcut for consecutive desktop pen undo/redo.

The revision graph decides what to restore. Only an exact cached layer for
the outgoing revision may borrow unmodified, linear tiles for the next one.
"""

from collections import OrderedDict

from impasto.model import union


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
        limit = min(renderer.budget // 8, 24 * 1024**2)
        if cost > limit:
            return
        self.steps[doc.version] = (layer, box, tiles, cost)
        self.used += cost
        while self.used > limit or len(self.steps) > 128:
            self.used -= self.steps.popitem(last=False)[1][-1]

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
