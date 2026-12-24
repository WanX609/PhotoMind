"""Interactive viewport acceleration. Editing, SDK playback and exports keep native pixels."""

from bisect import bisect_left
from dataclasses import replace
from itertools import chain, groupby, islice
from operator import attrgetter
from threading import Lock

from impasto import _native
from impasto.playback import Timeline, branch
from impasto.render import Renderer, StackRenderer, items, paint_packets
from PIL import Image

__all__ = ["Timeline", "Views", "branch", "playback_info"]

# One budget for primary and historical traces, independent of the editable canvas.
MAX_TRACK_BYTES = 112 * 1024**2
SIDE = 1152


def playback_info(timeline):
    """Send one interval per distinct submission time, without changing step indices."""
    result = {"count": timeline.count, "marks": timeline.marks}
    if timeline.elapsed_us:
        # Same first-to-last span as MP4 export, before rounding to video frames.
        result["elapsedUs"] = timeline.elapsed_us
    elif timeline.pace:
        result["pace"] = timeline.pace
    if timeline.marks > 1:
        clock = []
        for start, end, delay in timeline.iter_clock(grouped=True):
            if timeline.elapsed_us:
                # Structural edits have step indices but no stroke timestamp.
                # Include them in the next submission, without inventing a wait.
                start = clock[-1][1] if clock else 0
            if clock and not delay and start == clock[-1][1]:
                clock[-1][1] = end
            else:
                clock.append([start, end, delay])
        if not clock:
            return result
        if timeline.elapsed_us:
            clock[-1][1] = timeline.count
        result["clock"] = clock
    return result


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


def _packets(blocks):
    # Never batch across paper frames or non-stroke effects. A native packet
    # still records one reversible delta for each individual brush path.
    for paint, run in groupby(items(blocks), lambda op: op.kind == "stroke" and op.frame is None):
        if paint:
            yield from paint_packets(run)
        else:
            for op in run:
                yield (op,)


def _display_size(state):
    # Use painted bounds (including overdraw), not the number of strokes. Dense
    # oil layers change far more pixels per action than fine hatching. The size
    # is deterministic for disk reuse. A hard byte cap still applies to marks
    # whose footprint is larger than estimated.
    w, h = state.size
    area = sum(
        max(0, min(w, r) - max(0, x)) * max(0, min(h, b) - max(0, y))
        for node in state.nodes.values()
        for x, y, r, b in (op.bbox for op in items(node.blocks))
    )
    scale = (MAX_TRACK_BYTES / max(1, area)) ** 0.5
    side = min(SIDE, max(512, int(max(w, h) * scale / 64) * 64))
    return extent(state.size, side)


class _Edits:
    """A short run of edits on top of the opened document, not a second full trace."""

    def __init__(self, base, count):
        self.base = base
        self.first = count
        self.blocks = ()
        self.patches = []

    def release(self):
        self.base.release()

    def frame(self, count, tile):
        image = self.base.frame(min(count, self.first), tile)
        for pos, size, pixels in islice(self.patches, max(0, count - self.first)):
            image.write(pos, size, pixels, True, False)
        return image


class _Viewport(StackRenderer):
    """Only changed layers require a new cursor, including prior versions."""

    def __init__(self, size):
        super().__init__(*size, 64, cache_mb=96)
        self.tracks = {}
        self.used = None
        self.masks = {}
        self.fallback = None

    def fit_masks(self, state):
        if state.size == self.size[:2]:
            return state
        nodes = state.nodes
        for key, node in state.nodes.items():
            if node.mask is None:
                continue
            if nodes is state.nodes:
                nodes = nodes.copy()
            hit = self.masks.get(id(node.mask))
            if not hit or hit[0] is not node.mask:
                plane = Image.frombytes("L", state.size, node.mask)
                mask = plane.resize(self.size[:2], Image.Resampling.BOX).tobytes()
                if len(self.masks) >= 8:
                    self.masks.clear()
                hit = self.masks[id(node.mask)] = (node.mask, mask)
            nodes[key] = replace(node, mask=hit[1])
        return replace(state, nodes=nodes, size=self.size[:2])

    def use(self, track):
        if self.used is not None and self.used is not track:
            self.used.release()
        self.used = track

    def layer(self, node, window=None):
        count = node.count
        if not count:
            return _native.Surface(*self.size)
        track = self.tracks.get(node.id)
        # Equal step counts can belong to completely different revisions.
        signature = (track, count) if track is not None else tuple(node.blocks)
        previous = self.cache.pop(node.id, None)
        if previous and previous[0] == signature:
            current = previous[1]
        elif track is None:
            # A very large or reframed layer may not fit the display stream.
            # Only that layer uses the original renderer, never the whole stack.
            raw = self.fallback.layer(node)
            data = raw.overview(self.fallback.full, self.size[:2], True)
            current = _native.Surface(*self.size)
            current.write((0, 0), self.size[:2], data, True, False)
        else:
            self.use(track)
            current = track.frame(count, self.size[2])
        self._retain(node.id, signature, current)
        return current


class Views:
    """Per-layer changes derived from actual native brush imprints, in their original order."""

    def __init__(self, source):
        self.source = source
        self.size = _display_size(source)
        self.lock = Lock()
        self.variants = {}
        self.archived = {}
        self.extra = 0
        self.edits = {}
        self.edit_bytes = 0
        self.tracks = {}
        self.costs = {}
        self.used = 0
        self.checked = {}
        self.viewport = None
        self.terminal = None
        self.progress = None

    def last_frame(self, image):
        self.terminal = image.resize(self.size, Image.Resampling.BILINEAR)

    @staticmethod
    def eligible(doc):
        if (
            not hasattr(getattr(_native, "ViewTrack", None), "footprint")
            or not doc._renderer.parallel
        ):
            return False
        nodes = doc._state.nodes.values()
        if any(n.adjustment for n in nodes):
            return False
        return 1024 <= sum(n.count for n in nodes) <= 500000

    def inherit(self, earlier):
        """Reuse completed traces only when every paint operation is unchanged."""
        if not earlier or earlier.source.size != self.source.size or earlier.size != self.size:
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
        surface, track, cost = self._capture(renderer, node)
        if track is not None:
            self.tracks[node.id] = track
            self.costs[node.id] = cost
        return surface

    def _capture(self, renderer, node, *, needed=True):
        track = _native.ViewTrack(self.source.size, self.size)
        total = 0
        renderer.stats["full"] += 1
        surface = _native.Surface(*renderer.size)
        packets = _packets(node.blocks)
        done = 0
        check_at = 0
        committed = False
        try:
            for marks in packets:
                if renderer.check:
                    renderer.check()
                if done >= check_at:
                    if self.progress:
                        self.progress(node.id, done)
                    check_at = done + 32
                if self.used >= MAX_TRACK_BYTES or marks[0].frame is not None:
                    packets = chain((marks,), packets)
                    break
                if marks[0].kind == "stroke":
                    renderer._paint_run(surface, marks, renderer.full, trace=track)
                    current = track.footprint
                    if current is None:
                        break
                else:
                    renderer._paint_run(surface, marks, renderer.full)
                    try:
                        current = total + track.append(surface, marks[0].bbox)
                    except (ValueError, OverflowError):
                        break
                done += len(marks)
                with self.lock:
                    if self.used + current - total > MAX_TRACK_BYTES:
                        break
                    self.used += current - total
                    total = current
            else:
                track.finish()
                if self.progress:
                    self.progress(node.id, node.count)
                committed = True
                return surface, track, total
        finally:
            # A cancelled or failed capture must release only its own reservation.
            if not committed and total:
                with self.lock:
                    self.used -= total
        del track
        if needed:
            renderer._paint(surface, chain.from_iterable(packets))
        if self.progress:
            self.progress(node.id, node.count)
        return surface, None, 0

    def remember_edit(self, doc, key):
        """Reuse only a verified full layer already rendered for a single desktop mark."""
        # Never fetch, paint or load a layer on the input path. Crops, compound
        # edits and divergent branches still use normal revision matching.
        if doc.size != self.source.size or not hasattr(_native.ViewTrack, "patch"):
            return
        slot = doc._renderer.cache.get(key)
        if slot is None:
            return
        blocks, raw = slot
        node = doc._state.nodes[key]
        if tuple(node.blocks) != blocks:
            return
        budget = min(MAX_TRACK_BYTES - self.used, 8 * 1024**2 - self.edit_bytes) - 256
        if budget <= 0:
            return
        edits = self.edits.get(key)
        if edits is None:
            base = self.source.nodes.get(key)
            before = base.blocks if base else ()
            count = base.count if base else 0
            if count and key not in self.tracks:
                return
        else:
            if len(edits.patches) >= 512:
                return
            before = edits.blocks
            count = edits.first + len(edits.patches)
        if node.count != count + 1 or not _prefix(before, blocks):
            return
        if edits is None:
            track = self.tracks.get(key) or _native.ViewTrack(doc.size, self.size)
            edits = _Edits(track, count)
        mark = blocks[-1].pages[-1].ops[-1]
        patch = edits.base.patch(raw, mark.bbox, budget)
        if patch is None:
            return
        edits.patches.append(patch)
        edits.blocks = blocks
        self.edits[key] = edits
        cost = len(patch[2]) + 256
        self.edit_bytes += cost
        self.used += cost

    def index_history(self, doc):
        """Cover recent repaints without scanning or drawing an entire undo history."""
        from concurrent.futures import ThreadPoolExecutor

        # An edited layer often appears in several revisions. Walk newest first
        # so earlier partial layers can borrow the same trace. Spend spare
        # capacity only, never evict a current layer for an old one.
        jobs = {}
        remaining = min(20000, sum(n.count for n in self.source.nodes.values()) // 2)
        previous = doc._history[doc.version].parent
        checked = set()
        for _ in range(24):
            if not previous or len(jobs) >= 12:
                break
            if doc._renderer.check:
                doc._renderer.check()
            revision = doc._history[previous]
            previous = revision.parent
            if not self.supports(revision.state):
                continue
            for key, node in revision.state.nodes.items():
                if not node.blocks or key not in self.tracks:
                    continue
                token = key, tuple(node.blocks)
                if token in checked:
                    continue
                checked.add(token)
                if _prefix(node.blocks, self.source.nodes[key].blocks):
                    continue
                if any(
                    key == other.id and _prefix(node.blocks, other.blocks)
                    for other in jobs.values()
                ):
                    continue
                if node.count > remaining or self.used + 12 * node.count > MAX_TRACK_BYTES:
                    continue
                jobs[revision.id, key] = node
                remaining -= node.count
                if len(jobs) >= 12:
                    break
        if not jobs:
            return

        def prepare(entry):
            token, node = entry
            renderer = Renderer(*doc._renderer.size, cache_mb=0)
            renderer.check = doc._renderer.check
            _, track, cost = self._capture(renderer, node, needed=False)
            return token, track, cost

        workers = min(2, len(jobs), max(1, doc._renderer._layer_capacity() // 2))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for token, track, cost in pool.map(prepare, jobs.items()):
                if track is not None:
                    self.archived[token] = (tuple(jobs[token].blocks), track)
                    self.costs[token] = cost

    def release(self):
        if self.viewport and self.viewport.used is not None:
            self.viewport.used.release()
        self.viewport = None
        self.checked.clear()
        self.variants.clear()
        self.used -= self.extra
        self.extra = 0

    def supports(self, state):
        return state.size == self.source.size and not any(
            node.adjustment for node in state.nodes.values()
        )

    def _binding(self, state, head=None):
        # Match complete, immutable revisions, never a partial timeline slice.
        cached = self.checked.get(id(state))
        if cached is not None and cached[0] is state:
            return cached[1]
        tracks = {}
        for key, node in state.nodes.items():
            if not node.blocks:
                continue
            final = self.source.nodes.get(key)
            if key in self.tracks and _prefix(node.blocks, final.blocks):
                tracks[key] = self.tracks[key]
                continue
            edits = self.edits.get(key)
            if edits and _prefix(node.blocks, edits.blocks):
                tracks[key] = edits
                continue
            stored = (pair for (_, layer), pair in self.archived.items() if layer == key)
            for blocks, track in chain(stored, self.variants.get(key, ())):
                if _prefix(node.blocks, blocks):
                    tracks[key] = track
                    break
            else:
                if self.viewport.fallback is None:
                    self.viewport.fallback = Renderer(*state.size, 128, cache_mb=64)
                renderer = self.viewport.fallback
                if final and _prefix(node.blocks, final.blocks):
                    # Already attempted when opening this document.
                    continue
                # One trace of a later append also covers every verified prefix.
                # Sampling an older revision must never show a future mark.
                target = node
                if head is not None and head.size == state.size:
                    latest = head.nodes.get(key)
                    if latest and latest.count > node.count and _prefix(node.blocks, latest.blocks):
                        target = latest
                if self.used + 12 * target.count > MAX_TRACK_BYTES:
                    continue
                raw, track, cost = self._capture(renderer, target, needed=target is node)
                if track is None:
                    if target is node:
                        renderer._retain(key, tuple(node.blocks), raw)
                else:
                    self.extra += cost
                    tracks[key] = track
                    self.variants.setdefault(key, []).append((tuple(target.blocks), track))
        if len(self.checked) >= 128:
            self.checked.clear()
        self.checked[id(state)] = (state, tracks)
        return tracks

    def render(self, state, *, origin=None, head=None):
        if state is self.source and self.terminal is not None:
            return self.terminal.copy()
        if self.viewport is None:
            self.viewport = _Viewport(self.size)
        self.viewport.tracks = self._binding(origin or state, head)
        view = self.viewport.fit_masks(state)
        surface = self.viewport.compose(view, view.roots[-1] if view.roots else None)
        return Image.frombytes("RGBA", self.size, surface.read((0, 0, *self.size), False, True))

    def _read_ahead(self, part, step, state, ahead):
        """One contiguous run on one layer. Rebase on a full frame at any boundary."""
        if not part.tracks or not self.viewport or step >= part.added:
            return None
        for key, runs in part.tracks.items():
            pos = bisect_left(runs, step, key=attrgetter("end"))
            if pos < len(runs) and runs[pos].begin < step:
                end = min(step + ahead, runs[pos].end)
                break
        else:
            return None
        viewport = self.viewport
        track = viewport.tracks.get(key)
        if end <= step or key not in state.roots or not hasattr(track, "forward"):
            return None
        # Masks are already scaled on the viewport grid. Reuse the compositor
        # for every invariant layer, including any isolated groups above us.
        view = viewport.fit_masks(state)
        node = view.nodes[key]
        cut = view.roots.index(key)
        rest = [view.nodes[k] for k in view.roots[cut + 1 :]]
        if not node.visible or node.clip or node.children is not None or any(n.clip for n in rest):
            return None
        active = [n for n in rest if n.visible and (n.count or n.children)]
        # A pass-through group cannot be flattened into a fixed overlay. Its
        # child layers have to see the changing backdrop at every step.
        if len(active) > 8 or any(n.mode == "pass_through" for n in active):
            return None
        if not rest and viewport._matches(view, key):
            below = viewport.backdrop
        else:
            below = viewport.draw(replace(view, roots=view.roots[:cut]))
        above = [(viewport.draw(view, source=n.id), n.mode) for n in active]
        viewport.use(track)
        start = node.count
        count, pixels = track.forward(
            (start, start + end - step),
            4 * 1024**2,
            below,
            (node.mode, node.opacity, node.mask or b""),
            above,
            srgb=state.composite_space == "srgb",
        )
        if not count:
            return None
        # Skip entire immutable blocks instead of walking all earlier strokes.
        blocks = iter(part.state.nodes[key].blocks)
        for block in blocks:
            if start < len(block):
                changes = islice(chain(block, items(blocks)), start, start + count)
                return [(Timeline.mark_label(op), op.bbox) for op in changes], pixels
            start -= len(block)
        raise ValueError("invalid preview run")

    def frame(self, timeline, index, *, ahead=0):
        if type(index) is int and index == 0:
            image = Image.new("RGBA", extent(timeline.initial_size, max(self.size)))
            image.info.update(focus=None, extent=timeline.initial_size)
            return "起稿", image
        pos, step, state, op = timeline.position(index)
        origin = timeline.parts[pos].state
        # A partial edit can leave the opening traces useful, but their
        # independently scaled masks are never the final composite of a new head.
        if not self.supports(origin) or (
            index == timeline.count and (state is not self.source or self.terminal is None)
        ):
            return timeline.frame(index)
        image = self.render(state, origin=origin, head=timeline.parts[-1].state)
        image.info.update(focus=op.bbox if op else None, extent=state.size)
        if type(ahead) is int and 0 < ahead <= 2048 and index < timeline.count - 1:
            # The very last frame always comes from the saved composite.
            packet = self._read_ahead(
                timeline.parts[pos], step, state, min(ahead, timeline.count - 1 - index)
            )
            if packet:
                image.info["replay_packet"] = packet
        return timeline.mark_label(op), image
