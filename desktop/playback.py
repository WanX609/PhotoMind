"""Read-only playback along the current native history branch.

Expose exact stroke order only for recorded append runs. A compound change
without a cross-layer order, a deletion, or a correction stays a single edit.
"""

from bisect import bisect_left
from dataclasses import dataclass, replace
from operator import attrgetter

from impasto.model import Page
from impasto.render import Renderer, items, pixels
from PIL import Image


def branch(doc):
    ids = []
    key = doc.version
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
    if before and not before.nodes.keys() <= after.nodes.keys():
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


class Timeline:
    def __init__(self, doc):
        self.size = doc.size
        self.revision = doc.version
        self.ends = []
        self.parts = []
        self.count = 0
        self.marks = 0
        self.renderer = Renderer(*doc._renderer.size, cache_mb=128)
        prev = None
        for rev in branch(doc):
            entry = doc._history[rev]
            piece = _part(prev, entry.state, entry.label, entry.runs)
            if piece:
                self.count += piece.added
                self.marks += piece.added if piece.tracks else 0
                self.parts.append(piece)
                self.ends.append(self.count)
            prev = entry.state

    def frame(self, index, max_side=1152):
        if type(index) is not int or not 0 <= index <= self.count:
            raise ValueError("回放位置超出范围")
        if not index:
            image = Image.new("RGBA", self.size)
            label = "起稿"
        else:
            pos = bisect_left(self.ends, index)
            piece = self.parts[pos]
            step = piece.added - (self.ends[pos] - index)
            state, last = piece.at(step)
            label = "编辑"
            if last:
                label = {
                    "stroke": "笔触",
                    "polygon": "形状",
                    "gradient": "渐变",
                    "raster": "图像",
                    "filter": "滤镜",
                    "shade": "明暗",
                }.get(last.kind, "编辑")
            image = Image.fromarray(pixels(self.renderer.draw(state), (0, 0, *self.size)))
        if max_side:
            image.thumbnail((max_side, max_side), Image.Resampling.BILINEAR)
        return label, image
