"""Read-only playback along the current native history branch.

Expose exact stroke order only for recorded append runs. A compound change
without a cross-layer order, a deletion, or a correction stays a single edit.
"""

from bisect import bisect_left
from dataclasses import dataclass, replace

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


@dataclass
class Part:
    state: object
    label: str
    layer: str | None = None
    first: int = 0
    added: int = 1


def _part(before, after, label):
    # Multiple layers can be created together. Only one may have acquired marks.
    changed = []
    for node in after.nodes.values():
        previous = before.nodes.get(node.id) if before else None
        old = previous.blocks if previous else []
        if old != node.blocks:
            changed.append((node, old))
    if len(changed) == 1:
        node, old = changed[0]
        count = sum(map(len, old))
        if node.count > count:
            op_iter = items(node.blocks)
            if all(a == next(op_iter) for a in items(old)):
                return Part(after, label, node.id, count, node.count - count)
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
            piece = _part(prev, entry.state, entry.label)
            if piece:
                self.count += piece.added
                self.marks += piece.added if piece.layer else 0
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
            state = piece.state
            label = "编辑"
            if piece.layer:
                length = piece.first + piece.added - (self.ends[pos] - index)
                if index != self.ends[pos]:
                    state = state.clone()
                    node = state.nodes[piece.layer]
                    node.blocks = _prefix(node.blocks, length)
                last = state.nodes[piece.layer].blocks[-1].pages[-1].ops[-1]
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
