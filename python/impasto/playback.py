"""Read-only playback along the current native history branch.

Expose exact stroke order only for recorded append runs. A compound change
without a cross-layer order, a deletion, or a correction stays a single edit.
"""

from bisect import bisect_left
from collections import OrderedDict
from dataclasses import dataclass, replace
from datetime import datetime
from functools import cached_property
from operator import attrgetter

from PIL import Image

from .model import STAMP, Page
from .render import Renderer, items, pixels


def branch(doc, revision=None):
    ids = []
    key = doc.version if revision is None else revision
    while key:
        ids.append(key)
        key = doc._history[key].parent
    return ids[::-1]


def _prefix(blocks, length):
    """Share all complete blocks/pages. Copy at most one page of the active run."""
    output = []
    for block in blocks:
        if not length:
            break
        if length >= len(block):
            output.append(block)
            length -= len(block)
            continue
        pages = []
        for page in block.pages:
            if not length:
                break
            take = min(length, len(page.ops))
            pages.append(page if take == len(page.ops) else Page(page.ops[:take]))
            length -= take
        output.append(replace(block, pages=tuple(pages)))
    return output


@dataclass(frozen=True, slots=True)
class Run:
    # Relative step interval (begin, end] and layer length before this run.
    begin: int
    end: int
    first: int


@dataclass
class Part:
    state: object
    label: str
    tracks: dict[str, list[Run]] | None = None
    added: int = 1

    def at(self, step):
        if not self.tracks:
            return self.state, None
        # One binary search per changed layer. A jump never allocates a
        # snapshot for every intervening stroke or every switch of layer.
        state = self.state if step == self.added else self.state.clone()
        last = None
        for key, track in self.tracks.items():
            pos = bisect_left(track, step, key=attrgetter("end"))
            if pos == len(track):
                continue
            run = track[pos]
            node = state.nodes[key]
            if step < track[-1].end:
                length = run.first + max(0, step - run.begin)
                node.blocks = _prefix(node.blocks, length)
            if run.begin < step:
                last = node.blocks[-1].pages[-1].ops[-1]
        return state, last


def _appended(before, after):
    """Require a true per-layer append. Never infer an interleaving from z-order."""
    if before and (before.size != after.size or not before.nodes.keys() <= after.nodes.keys()):
        return {}
    changed = {}
    for key, node in after.nodes.items():
        previous = before.nodes.get(key) if before else None
        old = previous.blocks if previous else []
        if old == node.blocks:
            continue
        count = sum(map(len, old))
        added = node.count - count
        if added <= 0:
            return {}
        # Skip shared blocks, then compare the tail (append can repack it).
        i = 0
        while i < min(len(old), len(node.blocks)) and old[i] is node.blocks[i]:
            i += 1
        if any(a != b for a, b in zip(items(old[i:]), items(node.blocks[i:]))):
            return {}
        changed[key] = (count, added)
    return changed


def _part(before, after, label, runs):
    changed = _appended(before, after)
    if len(changed) == 1 and not runs:
        key, (_, added) = next(iter(changed.items()))
        runs = ((key, added),)
    tracks = {}
    lengths = {key: first for key, (first, _) in changed.items()}
    cursor = 0
    for key, n in runs:
        if key not in lengths:
            break
        tracks.setdefault(key, []).append(Run(cursor, cursor + n, lengths[key]))
        lengths[key] += n
        cursor += n
    else:
        if tracks and all(lengths[key] == first + n for key, (first, n) in changed.items()):
            return Part(after, label, tracks, cursor)
    if before is not None:
        return Part(after, label)
    return None


@dataclass(frozen=True, slots=True)
class _Checkpoint:
    step: int
    layer: tuple
    bytes: int


class Timeline:
    def __init__(self, doc, revision=None):
        self.revision = doc.version if revision is None else revision
        if self.revision not in doc._history:
            raise ValueError("unknown replay revision")
        chain = branch(doc, self.revision)
        self.size = doc._history[self.revision].state.size
        self.initial_size = doc._history[chain[0]].state.size
        self.ends = []
        self.parts = []
        self.count = 0
        self.marks = 0
        self.renderer = Renderer(*doc._renderer.size, cache_mb=128)
        self._recent = OrderedDict()
        self._recent_bytes = 0
        self._anchor = None
        self._cursor = None
        prev = None
        stamp = None
        self.pace = []
        # Retain the history's immutable byte strings. Video and frame
        # requests need the duration, not one Python tuple per submission.
        self._timings = []
        first_stamp = latest_stamp = None
        valid_clock = True
        last_us = None
        for rev in chain:
            entry = doc._history[rev]
            try:
                now = datetime.fromisoformat(entry.created)
                elapsed = (now - stamp).total_seconds() if stamp else 0
            except (TypeError, ValueError, OverflowError):
                now, elapsed = None, 0
            stamp = now
            piece = _part(prev, entry.state, entry.label, entry.runs)
            if piece:
                self.count += piece.added
                self.marks += piece.added if piece.tracks else 0
                self.parts.append(piece)
                self.ends.append(self.count)
                if piece.tracks:
                    total = 0
                    for n, us in STAMP.iter_unpack(entry.timing):
                        total += n
                        if first_stamp is None:
                            first_stamp = us
                        if latest_stamp is not None and us < latest_stamp:
                            valid_clock = False
                        latest_stamp = us
                    if total == piece.added and total:
                        self._timings.append((self.count - total, last_us, entry.timing))
                        last_us = latest_stamp
                    else:
                        # Missing stamps break the chain. Structural edits do not.
                        valid_clock = False
                        last_us = None
                # Revision time includes planning. Ignore long breaks between sessions.
                if piece.tracks and piece.added > 1 and 0 < elapsed <= 120:
                    self.pace.append(
                        (
                            self.count - piece.added,
                            self.count,
                            min(1800, max(1, round(piece.added / elapsed))),
                        )
                    )
            prev = entry.state
        self.elapsed_us = (
            latest_stamp - first_stamp if valid_clock and first_stamp is not None else 0
        )

    def iter_clock(self, *, grouped=False):
        """Stream step ranges and delays. Group equal times only within a revision."""
        for start, previous, data in self._timings:
            stamps = STAMP.iter_unpack(data)
            n, us = next(stamps)
            for count, stamp in stamps:
                if grouped and stamp == us:
                    n += count
                    continue
                yield start, start + n, max(0, us - previous) if previous is not None else 0
                start += n
                previous, us, n = us, stamp, count
            yield start, start + n, max(0, us - previous) if previous is not None else 0

    @cached_property
    def clock(self):
        """Materialize the original submission boundaries only on explicit access."""
        return list(self.iter_clock())

    def _prepare(self, pos, step, state):
        """Keep one earlier raw surface. Wet brushes must see the original incoming paint."""
        part = self.parts[pos]
        previous = self._cursor
        self._cursor = (pos, step)
        if not part.tracks or len(part.tracks) != 1 or step < 128:
            self._anchor = None
            return
        key = next(iter(part.tracks))
        node = state.nodes[key]
        # Avoid speculative work for hidden/nested layers or very large surfaces.
        w, h, tile = self.renderer.size
        maximum = ((w + tile - 1) // tile) * ((h + tile - 1) // tile) * tile**2 * 16
        if maximum > 32 * 1024**2 or not node.visible or node.clip or key not in state.roots:
            self._anchor = None
            return

        cache = self.renderer.cache
        if previous and previous[0] == pos and key in cache and 0 <= step - previous[1] <= 128:
            # Forward play already has the exact previous prefix. Retain a reference
            # periodically. Renderer appends fork these tiles on write.
            if not self._anchor or step - self._anchor.step > 128:
                self._anchor = _Checkpoint(previous[1], cache[key], maximum)
            return
        if (
            previous
            and previous[0] == pos
            and self._anchor
            and self._anchor.step <= step
            and (step < previous[1] or key not in cache)
        ):
            cache[key] = self._anchor.layer
            if step - self._anchor.step <= 128:
                return
        # A distant seek needs the prefix anyway. Split that one render 64 marks
        # before the requested step so the next backward steps can append to it.
        self._anchor = None
        earlier = replace(node, blocks=_prefix(node.blocks, node.count - 64))
        self.renderer.layer(earlier)
        if key in cache:
            self._anchor = _Checkpoint(step - 64, cache[key], maximum)

    def _remember(self, key, label, image):
        # The renderer, rewind point and small display LRU share one 128 MiB
        # budget. Count shared tiles conservatively. Nothing survives endReplay.
        room = self.renderer.budget - self.renderer.cached_bytes
        if self._anchor:
            if self._anchor.bytes > room:
                self._anchor = None
            else:
                room -= self._anchor.bytes
        room = min(room, 16 * 1024**2)
        size = image.width * image.height * 4
        while self._recent and (len(self._recent) >= 24 or self._recent_bytes + size > room):
            _, (_, old) = self._recent.popitem(last=False)
            self._recent_bytes -= old.width * old.height * 4
        if size <= room:
            self._recent[key] = (label, image.copy())
            self._recent_bytes += size

    def position(self, index):
        """Resolve a non-empty step without rendering or retaining display pixels."""
        if type(index) is not int or not 1 <= index <= self.count:
            raise ValueError("回放位置超出范围")
        pos = bisect_left(self.ends, index)
        piece = self.parts[pos]
        step = piece.added - (self.ends[pos] - index)
        state, last = piece.at(step)
        return pos, step, state, last

    @staticmethod
    def mark_label(last):
        return (
            {
                "stroke": "笔触",
                "polygon": "形状",
                "gradient": "渐变",
                "raster": "图像",
                "filter": "滤镜",
                "shade": "明暗",
            }.get(last.kind, "编辑")
            if last
            else "编辑"
        )

    def frame(self, index, max_side=1152):
        if type(index) is not int or not 0 <= index <= self.count:
            raise ValueError("回放位置超出范围")
        key = (index, max_side)
        if key in self._recent:
            self._recent.move_to_end(key)
            label, image = self._recent[key]
            return label, image.copy()
        last = None
        if not index:
            extent = self.initial_size
            image = Image.new("RGBA", extent)
            label = "起稿"
        else:
            pos, step, state, last = self.position(index)
            label = self.mark_label(last)
            extent = state.size
            if self.renderer.size[:2] != extent:
                self.renderer = self.renderer.for_size(extent)
                self._cursor = self._anchor = None
            self._prepare(pos, step, state)
            image = Image.fromarray(pixels(self.renderer.draw(state), (0, 0, *extent)))
        image.info["focus"] = last.bbox if last else None
        image.info["extent"] = extent
        if max_side:
            image.thumbnail((max_side, max_side), Image.Resampling.BILINEAR)
        self._remember(key, label, image)
        return label, image
