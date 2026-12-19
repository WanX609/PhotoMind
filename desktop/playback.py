"""Interactive viewport acceleration. Editing, SDK playback and exports keep native pixels."""

from itertools import chain

from impasto import _native
from impasto.playback import Timeline, branch
from impasto.render import StackRenderer, items
from PIL import Image

__all__ = ["Timeline", "Views", "branch"]

# Per active window. Large recordings, edits to previously drawn strokes and
# unsupported effects can always fall through to the normal timeline.
MAX_TRACK_BYTES = 112 * 1024**2
SIDE = 1152


def extent(size, side=SIDE):
    scale = min(1, side / max(size))
    return tuple(max(1, round(d * scale)) for d in size)


def _prefix(before, after):
    """A revision may share its last block only partially with the final layer."""
    pos = 0
    while pos < min(len(before), len(after)) and before[pos] is after[pos]:
        pos += 1
    if pos == len(before):
        return True
    rest = items(after[pos:])
    return all(op == next(rest, None) for op in items(before[pos:]))


class _Viewport(StackRenderer):
    """Restore only the touched layer. Reuse normal group and clip composition."""

    def __init__(self, size, tracks):
        super().__init__(*size, 64, cache_mb=96)
        self.tracks = tracks
        self.used = None

    def layer(self, node, window=None):
        count = node.count
        if not count:
            return _native.Surface(*self.size)
        previous = self.cache.pop(node.id, None)
        if previous and previous[0] == count:
            current = previous[1]
        else:
            track = self.tracks[node.id]
            if self.used is not None and self.used is not track:
                self.used.release()
            self.used = track
            current = track.frame(count, self.size[2])
        self.cache[node.id] = (count, current)
        while self.cache and self.cached_bytes > self.budget:
            self.cache.popitem(last=False)
        return current


class Views:
    """Per-layer changes derived from actual native brush imprints, in their original order."""

    def __init__(self, source):
        self.source = source
        self.size = extent(source.size)
        self.tracks = {}
        self.costs = {}
        self.used = 0
        self.checked = {}
        self.viewport = None
        self.terminal = None
        self.progress = None

    def last_frame(self, image):
        self.terminal = image.copy()
        self.terminal.thumbnail((SIDE, SIDE), Image.Resampling.BILINEAR)

    @staticmethod
    def eligible(doc):
        if not hasattr(_native, "ViewTrack") or not doc._renderer.parallel:
            return False
        nodes = doc._state.nodes.values()
        if any(n.mask is not None or n.adjustment for n in nodes):
            return False
        return 1024 <= sum(n.count for n in nodes) <= 500000

    def inherit(self, earlier):
        """Reuse completed traces only when every paint operation is unchanged."""
        if not earlier or earlier.source.size != self.source.size:
            return
        for key, track in earlier.tracks.items():
            node = self.source.nodes.get(key)
            before = earlier.source.nodes[key]
            if node and node.count == before.count and _prefix(before.blocks, node.blocks):
                self.tracks[key] = track
                self.costs[key] = earlier.costs[key]
                self.used += self.costs[key]

    def record(self, renderer, node, cached=None):
        # Called by Renderer.warm_layers. Full brush math stays on the source
        # canvas; the display stream is never a base for the next brush.
        if node.id in self.tracks:
            if self.progress:
                self.progress(node.id, 0)
            surface = renderer._redraw(cached, tuple(node.blocks))
            if self.progress:
                self.progress(node.id, node.count)
            return surface
        track = _native.ViewTrack(self.source.size, self.size)
        total = 0
        renderer.stats["full"] += 1
        surface = _native.Surface(*renderer.size)
        rest = items(node.blocks)
        for i, op in enumerate(rest):
            if self.progress and i % 32 == 0:
                self.progress(node.id, i)
            if self.used > MAX_TRACK_BYTES or op.frame is not None:
                renderer._paint(surface, chain((op,), rest))
                break
            renderer._paint_run(surface, (op,), renderer.full)
            try:
                cost = track.append(surface, op.bbox)
            except (ValueError, OverflowError):
                renderer._paint(surface, rest)
                break
            self.used += cost
            total += cost
        else:
            if self.used <= MAX_TRACK_BYTES:
                track.finish()
                self.tracks[node.id] = track
                self.costs[node.id] = total
        if self.progress:
            self.progress(node.id, node.count)
        return surface

    def release(self):
        if self.viewport and self.viewport.used is not None:
            self.viewport.used.release()
        self.viewport = None

    def supports(self, state):
        # Only complete, immutable revision states can be checked and memoized.
        # A stroke ID alone is not evidence that a stroke has not been edited.
        cached = self.checked.get(id(state))
        if cached is not None and cached[0] is state:
            return cached[1]
        valid = state.size == self.source.size
        if valid:
            for key, node in state.nodes.items():
                if node.mask is not None or node.adjustment:
                    valid = False
                    break
                if node.blocks and (
                    key not in self.tracks
                    or not _prefix(node.blocks, self.source.nodes[key].blocks)
                ):
                    valid = False
                    break
        if len(self.checked) >= 128:
            self.checked.clear()
        self.checked[id(state)] = (state, valid)
        return valid

    def render(self, state):
        if state is self.source and self.terminal is not None:
            return self.terminal.copy()
        if self.viewport is None:
            self.viewport = _Viewport(self.size, self.tracks)
        # The viewport already has the correct downsampled layer rasters.
        # Keep the lower composition as long as its actual contents match.
        surface = self.viewport.compose(state, state.roots[-1] if state.roots else None)
        return Image.frombytes("RGBA", self.size, surface.read((0, 0, *self.size), False, True))

    def frame(self, timeline, index):
        if type(index) is int and index == 0:
            image = Image.new("RGBA", extent(timeline.initial_size))
            image.info.update(focus=None, extent=timeline.initial_size)
            return "起稿", image
        pos, _, state, op = timeline.position(index)
        if not self.supports(timeline.parts[pos].state):
            return timeline.frame(index)
        image = self.render(state)
        image.info.update(focus=op.bbox if op else None, extent=state.size)
        return timeline.mark_label(op), image
