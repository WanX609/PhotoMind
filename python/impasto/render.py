"""Replay ordered operations. A tile cache never owns an edit."""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Iterable
from dataclasses import replace
from functools import lru_cache, partial
from itertools import chain, groupby, islice, pairwise
from operator import attrgetter
from struct import calcsize
from typing import NamedTuple

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter

from . import _native
from ._native import Surface, WetWindow
from .brush import _settings
from .model import PAGE_SIZE, Op, State, overlaps, union

_SERIES_LIMIT = getattr(_native, "SERIES_LIMIT", 64)
_StoredSurface = getattr(_native, "StoredSurface", ())
_MAX_PATCHES = 4  # each separate clip requires a walk through the layer's pages


def painted_area(bbox, paper):
    """Clip a canvas-space (left, top, right, bottom) box to paper (x, y, width, height)."""
    l, t, r, b = bbox
    x, y, w, h = paper
    if x <= l <= r <= x + w and y <= t <= b <= y + h:
        return (r - l) * (b - t)
    if r <= x or l >= x + w or b <= y or t >= y + h:
        return 0
    return max(0, min(x + w, r) - max(x, l)) * max(0, min(y + h, b) - max(y, t))


def paint_packets(run: Iterable[Op], full, *, parallel_batch=False):
    """Yield complete operations for progress, cancellation and replay.

    Bound both command count and estimated overdraw. A two-point wash can
    cover the paper while occupying the same bytes as a dot. Check between
    operations only, never inside a stroke or its final selection blend.
    """
    # Unrecorded parallel runs can split dry paths across tile rows. Keep
    # enough work for the native split. Recording yields after each large
    # wash, which can already use multiple rows on its own.
    minimum, pixels = (16, 4 * 1024**2) if parallel_batch else (1, 1024**2)
    batch = []
    area = 0
    for op in run:
        area += painted_area(op.bbox, op.frame or full)
        batch.append(op)
        if len(batch) == 64 or (area >= pixels and len(batch) >= minimum):
            yield batch
            batch = []
            area = 0
    if batch:
        yield batch


def _working_copy(image, window, point):
    """Get writable tiles without expanding or replacing the idle backing."""
    if isinstance(image, _StoredSurface):
        if point is None:
            return image.restore(window)
        x, y = point
        image = image.restore((x, y, x + 1, y + 1))
    if point is not None:
        return image.one(*point)
    return image.fork() if window is None else image.window_tiles(window)


def pixels(surface, box, linear=False, parallel=True):
    x, y, r, b = box
    data = surface.read(box, linear, parallel)
    return np.frombuffer(data, dtype="<f4" if linear else "u1").reshape((b - y, r - x, 4))


def apply_filter(surface, box, effect, parallel):
    kind, amount = effect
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


def paste_raster(s, op):
    pos, (w, h), replace, *frame = op.args
    if not frame:
        s.write(pos, (w, h), op.data, replace, op.lock)
        return
    x, y = pos
    (rx, ry), (bx, by) = frame
    u, v = (rx - x) / w, (ry - y) / w
    p, q = (bx - x) / h, (by - y) / h
    det = u * q - v * p
    if not det:
        raise ValueError("singular raster transform")
    inverse = (q / det, -p / det, (p * y - q * x) / det, -v / det, u / det, (v * x - u * y) / det)
    box = op.bbox
    if op.frame:
        dx, dy = op.frame[:2]
        box = (box[0] - dx, box[1] - dy, box[2] - dx, box[3] - dy)
    s.affine(op.data, (w, h), box, inverse, replace, op.lock)


def pages(blocks):
    return chain.from_iterable(b.pages for b in blocks)


def _draw_key(op):
    # Shared immutable masks can cross the native boundary once. Compare identity
    # to avoid scanning whole canvas buffers for adjacent independently made masks.
    return (op.kind, op.paint, op.lock, id(op.selection))


@lru_cache(maxsize=256)
def _template(values):
    return _native.BrushTemplate(_settings(values))


def _paint_settings(brush, opacity=None):
    if not hasattr(_native, "BrushTemplate"):
        return (
            brush.settings() if opacity is None else brush.with_settings(opacity=opacity).settings()
        )
    return _template(brush._base_values()), repr(brush.opacity if opacity is None else opacity)


def _pickup_brush(trace, op):
    recipe = op.recipe
    trace.set_brush(_paint_settings(recipe, op.paint.opacity), recipe.tip, recipe.texture)
    return op.paint


def _changed(before, after, *, compare_values=False):
    """Changed runs and the first unchanged index following them in the new sequence."""
    i = 0
    end = min(len(before), len(after))
    while i < end and (before[i] is after[i] or (compare_values and before[i] == after[i])):
        i += 1
    j = 0
    while j < end - i and (
        before[-1 - j] is after[-1 - j] or (compare_values and before[-1 - j] == after[-1 - j])
    ):
        j += 1
    return before[i : len(before) - j], after[i : len(after) - j], len(after) - j


def _same_pages(blocks, previous):
    # Reopening a validated document creates new Block wrappers. Only the
    # immutable pages they contain determine the raw pixels of a layer.
    return len(blocks) == len(previous) and all(
        a.pages == b.pages for a, b in zip(blocks, previous, strict=True)
    )


def _same_properties(node, base):
    # Layer locks constrain future commands. Existing operations recorded
    # their alpha locks at creation. Compare every other field by default.
    return (
        replace(
            node, name=base.name, locked=base.locked, alpha_lock=base.alpha_lock, blocks=base.blocks
        )
        == base
    )


def _same_layer(node, base):
    return node is not None and (
        node == base or (node.blocks == base.blocks and _same_properties(node, base))
    )


class _Composite(NamedTuple):
    state: State
    image: Surface | _native.StoredSurface
    release_pending: bool = False


class _LayerCache(OrderedDict):
    """LRU of immutable surfaces. Stored layers still cost their expanded tiles."""

    tiles = 0

    def __setitem__(self, key, entry):
        old = self.get(key)
        charge = entry[1].tile_count() - (old[1].tile_count() if old else 0)
        super().__setitem__(key, entry)
        self.tiles += charge

    def __delitem__(self, key):
        entry = self[key]
        super().__delitem__(key)
        self.tiles -= entry[1].tile_count()

    def pop(self, key, *default):
        present = key in self
        entry = super().pop(key, *default)
        if present:
            self.tiles -= entry[1].tile_count()
        return entry

    def popitem(self, last=True):
        key, entry = super().popitem(last)
        self.tiles -= entry[1].tile_count()
        return key, entry

    def clear(self):
        super().clear()
        self.tiles = 0

    def copy(self):
        # Trial forks share read-only tiles, never the accounting or LRU order.
        other = type(self)()
        for key, entry in self.items():
            OrderedDict.__setitem__(other, key, entry)
        other.tiles = self.tiles
        return other

    __copy__ = copy


class Renderer:
    def __init__(self, width, height, tile, parallel=True, cache_mb=512):
        self.size = (width, height, tile)
        self.parallel = parallel
        # A caller may attach a checkpoint only while preparing a private,
        # cancellable document. Regular editor/SDK paints keep native batches.
        self.check = None
        # A single-view request can retire the layers below a proven checkpoint
        # during composition. Ordinary drawing retains the editable surfaces.
        self.stream_covered = False
        self.budget = cache_mb * 1024**2
        # Window tiles share pixel buffers, but each Surface still owns a full
        # grid of Option<Arc<Pixels>> slots. Count that even for tiny crops.
        self._slots = ((width + tile - 1) // tile) * ((height + tile - 1) // tile)
        self._index_bytes = self._slots * calcsize("P")
        self._tile_bytes = tile**2 * 16 + 5 * calcsize("P")  # pixels + buffer and Arc
        self._dense_bytes = self._index_bytes + self._slots * self._tile_bytes
        self.cache = _LayerCache()
        self.composite = None
        self.full = (0, 0, width, height)
        self.stats = {}
        self.reset_stats()

    def for_size(self, size):
        if size == self.size[:2]:
            return self
        return type(self)(
            *size, self.size[2], parallel=self.parallel, cache_mb=self.budget / (1024**2)
        )

    def reset_stats(self):
        self.stats = {
            "full": 0,
            "windows": 0,
            "incremental": 0,
            "appends": 0,
            "cache_hits": 0,
            "composite_hits": 0,
            "operations": 0,
            "dabs": 0,
            "paint_calls": 0,
        }

    def clear(self):
        self.cache.clear()
        self.composite = None

    def _has_layers(self, state):
        return all(
            not node.visible
            or not node.blocks
            or (key in self.cache and _same_pages(self.cache[key][0], node.blocks))
            for key, node in state.nodes.items()
        )

    def release_covered(self):
        """Release redundant surfaces between requests, preserving editable layers."""
        cached = self.composite
        if cached is None:
            return
        if not cached.release_pending:
            # A small stack can retain every editable layer. Recombining
            # these on demand costs no brush replay. Preserve expensive
            # adjustment results and composites covering evicted layers.
            if self._has_layers(cached.state) and not any(
                n.adjustment for n in cached.state.nodes.values()
            ):
                self.composite = None
            return
        # Once per composition. Inspecting an individual lower layer later
        # should cache it normally until the next edit or eviction.
        self.composite = cached._replace(release_pending=False)
        for key, node in cached.state.nodes.items():
            entry = self.cache.get(key)
            # A crop or a later edit to an underlying layer may have its
            # own cache entry. Only retire the exact original underpainting.
            if entry is not None and _same_pages(entry[0], node.blocks):
                del self.cache[key]

    def store_tiles(self):
        """Compact idle full layers. Keep the budget charged at expanded size."""
        if not hasattr(Surface, "store_tiles") or self.cached_bytes < 8 * 1024**2:
            return
        for key, (blocks, image) in self.cache.items():
            if not isinstance(key, tuple) and isinstance(image, Surface):
                self.cache[key] = (blocks, image.store_tiles())
        if self.composite and isinstance(self.composite.image, Surface):
            self.composite = self.composite._replace(image=self.composite.image.store_tiles())

    def reuse(self, other, source, target):
        """Share copy-on-write tiles for a draft or its exact adopted clone."""
        if self.size != other.size or self.budget != other.budget:
            return
        self.cache = other.cache.copy()
        self.composite = other.composite
        if self.composite is not None and self.composite.state is source:
            # Accepted revisions own a cloned State. The visual content is
            # identical but the compositor keys committed frames by identity.
            self.composite = self.composite._replace(state=target)

    def resume(self, other, state):
        """Reuse only after validating the new document, including linked resources."""
        if self.size != other.size:
            return
        for key, entry in other.cache.items():
            layer = key[0] if isinstance(key, tuple) else key
            if layer in state.nodes:
                self.cache[key] = entry
        if other.composite is not None:
            old, image, _ = other.composite
            if (
                self._surface_bytes(image) <= self.budget
                and state.roots[: len(old.roots)] == old.roots
                and state.composite_space == old.composite_space
                and all(n.matches(state.nodes.get(k)) for k, n in old.nodes.items())
            ):
                # Rebind to the verified nodes so subsequent in-memory edits can
                # still use identity comparisons and release the earlier state.
                base = (
                    state
                    if state.roots == old.roots
                    else self._prefix(state, len(old.roots), old.nodes)
                )
                self.composite = other.composite._replace(state=base)
        self._trim()

    @property
    def cached_bytes(self):
        cost = self._layer_bytes()
        if self.composite is not None:
            cost += self._surface_bytes(self.composite.image)
        return cost

    def _layer_bytes(self):
        return len(self.cache) * self._index_bytes + self.cache.tiles * self._tile_bytes

    def _surface_bytes(self, surface):
        return self._index_bytes + surface.tile_count() * self._tile_bytes

    def _paint(self, s, ops: Iterable[Op], *, dry_clip=None):
        # A border change is a window onto the original paper. Run adjacent
        # marks there together so grain, offscreen wet pickup and filters keep
        # their exact context. Only blit overlapping linear pixels, never flatten.
        for frame, run in groupby(ops, attrgetter("frame")):
            if frame is None:
                self._paint_batches(s, run, self.full)
                continue
            x, y, width, height = frame
            if x >= self.size[0] or y >= self.size[1] or x + width <= 0 or y + height <= 0:
                continue
            paper = Surface(width, height, self.size[2])
            if dry_clip is not None:
                # For pixel-local marks the same clip applies in paper space.
                # Wet runs must still be able to read beyond the new canvas.
                l, t, r, b = dry_clip
                l, t = max(0, l - x), max(0, t - y)
                r, b = min(width, r - x), min(height, b - y)
                if l >= r or t >= b:
                    continue
                paper.set_clip((l, t, r, b))
            if s.tile_count():
                paper.blit(s, -x, -y)
            self._paint_batches(paper, run, (0, 0, width, height))
            s.blit(paper, x, y)

    def _paint_batches(self, surface, run, full):
        if self.check is None:
            self._paint_run(surface, run, full)
            return
        # Split inside the current paper frame, never between wet pickup
        # and its source surface. Each individual stroke stays intact.
        for batch in paint_packets(run, full, parallel_batch=self.parallel):
            self.check()
            self._paint_run(surface, batch, full)

    def _paint_run(self, s, ops, full, *, trace=None):
        paint = s.paint if trace is None else partial(s.paint, trace=trace)
        series = getattr(s, "paint_series", None) if self.parallel else None
        # Interactive playback keeps the shorter progress interval.
        limit = 64 if trace is not None else _SERIES_LIMIT
        pending = []
        pending_bytes = 0
        previous = template = None
        templates = hasattr(_native, "BrushTemplate")

        def flush():
            nonlocal pending_bytes
            if len(pending) == 1:
                self.stats["dabs"] += paint(*pending[0], None, True)
            else:
                self.stats["dabs"] += series(pending, trace)
            self.stats["paint_calls"] += 1
            pending.clear()
            pending_bytes = 0

        for (kind, ink, lock, _), group in groupby(ops, key=_draw_key):
            if kind == "stroke":
                marks = list(group)
                records = b"".join(op.data for op in marks)
                brush = marks[0].recipe
                if templates:
                    if previous is not brush:
                        previous = brush
                        template = _template(brush._base_values())
                    settings = template, repr(ink.opacity)
                else:
                    settings = _paint_settings(brush, ink.opacity)
                packet = (settings, records, brush.tip, lock, brush.texture)
                self.stats["operations"] += len(marks)
                # Mix short runs while retaining the dedicated large single-brush
                # and selection paths. Do not accumulate large raster buffers.
                if (
                    series
                    and marks[0].selection is None
                    and len(marks) < 16
                    and len(records) <= 65536
                ):
                    # Larger series are for short paths. Keep the old 4 MiB
                    # upper bound on concatenated records for long paths.
                    if pending_bytes + len(records) > 4 * 1024**2:
                        flush()
                    pending.append(packet)
                    pending_bytes += len(records)
                    if len(pending) == limit:
                        flush()
                else:
                    if pending:
                        flush()
                    self.stats["dabs"] += paint(*packet, marks[0].selection, self.parallel)
                    self.stats["paint_calls"] += 1
                continue
            if pending:
                flush()
            for op in group:
                self.stats["operations"] += 1
                if kind == "shade":
                    s.shade(
                        *op.args[:7], len(op.args) > 7 and op.args[7], lock, op.selection or b""
                    )
                    continue
                old = s.fork() if op.selection is not None else None
                if kind == "gradient":
                    s.ramp(*op.args, lock)
                elif kind == "polygon":
                    s.fill_path(*op.args, lock)
                elif kind == "raster":
                    paste_raster(s, op)
                elif kind == "filter":
                    apply_filter(s, full, op.args, self.parallel)
                else:
                    raise ValueError(f"unknown operation: {kind}")
                if old is not None:
                    s.restrict(old, op.selection, self.parallel)
        if pending:
            flush()

    def _paint_region(self, surface, blocks, area, *, clear=False):
        """Replay independent marks in document order, with their original coordinates."""
        surface.set_clip(area)
        if clear:
            surface.clear()
        marks = (op for page in pages(blocks) for op in page.within(area))
        self._paint(surface, marks, dry_clip=area)
        surface.set_clip(self.full)
        return surface

    def _append(self, base, marks, window, blocks):
        marks = iter(marks)
        first = next(marks, None)
        if first is None:
            return base
        if first.frame:
            # Undo can reattach the end of a run on an older paper. Its
            # off-canvas pigment was never copied into the cached surface.
            return None if window else self._full_layer(blocks)
        marks = chain((first,), marks)
        if window:
            # A cached crop is safe for a new dab only if every pickup it
            # can make is already inside the crop. Never promote it to full.
            marks = [op for op in marks if overlaps(window, op.bbox)]
            w, h, _ = self.size
            for op in marks:
                x, y, r, b = op.bbox
                visible = (max(0, x), max(0, y), min(w, r), min(h, b))
                if op.frame or op.kind == "filter" or not self._covers(window, visible):
                    return None
        s = base.fork()
        self._paint(s, marks)
        self.stats["appends"] += 1
        return s

    def _stroke_edits(self, previous, current):
        """Bound separate repairs to a few same-order edits of immutable pages."""
        if len(previous) != len(current):
            return None
        w, h, _ = self.size
        regions = []
        count = 0
        for i, (p, q) in enumerate(zip(previous, current, strict=True)):
            if p is q:
                continue
            if len(p.ops) != len(q.ops):
                return None
            compare = len(previous) == 1 and p.digest and q.digest
            for j, (old, new) in enumerate(zip(p.ops, q.ops, strict=True)):
                if old is new or (compare and old == new):
                    continue
                count += 1
                if (
                    count > 16
                    or old.id != new.id
                    or old.kind != "stroke"
                    or new.kind != "stroke"
                    or old.frame
                    or new.frame
                ):
                    return None
                # Moving a mark exposes the old paper as well as covering the new.
                boxes = (old.bbox,) if old.bbox == new.bbox else (old.bbox, new.bbox)
                for l, t, r, b in boxes:
                    box = max(0, l), max(0, t), min(w, r), min(h, b)
                    if box[0] >= box[2] or box[1] >= box[3]:
                        continue
                    for k, (other, page, offset) in enumerate(regions):
                        if overlaps(other, box):
                            # Keep the earliest change for forward wet pickup.
                            regions[k] = union((other, box)), page, offset
                            break
                    else:
                        if len(regions) == _MAX_PATCHES:
                            return None
                        regions.append((box, i, j))
        return regions

    def _redraw(self, old, blocks, *, window=None):
        if old is not None:
            before, base = old
            if isinstance(base, _StoredSurface):
                base = base.restore(window)
            removed, added, block_end = _changed(before, blocks)
            if not removed and not added:
                self.stats["cache_hits"] += 1
                return base
            if (
                not removed
                and len(blocks) == len(before) + len(added)
                and (not before or blocks[len(before) - 1] is before[-1])
            ):
                return self._append(base, items(added), window, blocks)
            # A generation can hold 100k marks. Its container identity changes even for
            # one edited point, so trim the unchanged operation prefix and suffix too.
            updated = tuple(pages(added))
            old_pages, new_pages, page_end = _changed(tuple(pages(removed)), updated)

            def following(rest, next_page):
                yield from rest
                later = chain(
                    islice(updated, next_page, None), pages(islice(blocks, block_end, None))
                )
                for page in later:
                    if page.reads_neighbors:
                        yield from page.ops

            edits = None if window else self._stroke_edits(old_pages, new_pages)
            if edits is not None:
                # A wet stroke between two edits may already have moved the first
                # colour. Start each dependency walk immediately after its own edit.
                start = page_end - len(new_pages)
                runs = [
                    (box, following(islice(new_pages[i].ops, j + 1, None), start + i + 1))
                    for box, i, j in edits
                ]
            else:
                # Insertions, deletions and reordering retain the whole changed run.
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
                    return self._append(base, new_ops[len(old_ops) :], window, blocks)
                if window:
                    return None
                # A reloaded page reconstructs even its unchanged marks.
                compare = (
                    max(len(old_ops), len(new_ops)) <= PAGE_SIZE
                    and all(p.digest for p in old_pages)
                    and all(p.digest for p in new_pages)
                )
                gone, fresh, op_end = _changed(old_ops, new_ops, compare_values=compare)
                if not gone and not fresh:
                    return base
                l, t, r, b = union(m.bbox for m in chain(gone, fresh))
                area = max(l, 0), max(t, 0), min(self.size[0], r), min(self.size[1], b)
                if area[0] >= area[2] or area[1] >= area[3]:
                    # Editing off-paper pigment, or removing a separator
                    # between two runs, can change an on-paper wet pickup.
                    if any(
                        p.reads_neighbors and any(m.frame and m.reads_neighbors for m in p.ops)
                        for p in pages(blocks)
                    ):
                        return self._full_layer(blocks)
                    return base
                runs = [(area, following(islice(new_ops, op_end, None), page_end))]
            if not runs:
                return base
            pixels = sum((r - l) * (b - t) for (l, t, r, b), _ in runs)
            if pixels < 0.65 * self.size[0] * self.size[1]:
                if any(page.reads_neighbors for page in pages(blocks)):
                    repaired = self._repair_wet(base, blocks, runs)
                else:
                    repaired = base.fork()
                    # Closely spaced marks share most of the page/tile work.
                    # Bound the extra paint area even on large tiles.
                    areas = [area for area, _ in runs]
                    if len(areas) > 1:
                        l, t, r, b = union(areas)
                        if (r - l) * (b - t) <= 2 * pixels:
                            areas = [(l, t, r, b)]
                    for area in areas:
                        self._paint_region(repaired, blocks, area, clear=True)
                if repaired is not None:
                    self.stats["incremental"] += 1
                    return repaired
        return self._full_layer(blocks)

    def _full_layer(self, blocks):
        self.stats["full"] += 1
        s = Surface(*self.size)
        self._paint(s, items(blocks))
        return s

    def _patch_area(self, area):
        """Cover whole tiles. Large edits are cheaper as a regular paint pass."""
        w, h, tile = self.size
        l, t, r, b = area
        l, t = max(0, l // tile * tile), max(0, t // tile * tile)
        r, b = min(w, (r + tile - 1) // tile * tile), min(h, (b + tile - 1) // tile * tile)
        if l >= r or t >= b or (r - l) * (b - t) * 4 >= w * h:
            return None
        return l, t, r, b

    def _patch_regions(self, areas):
        """Only replace disjoint, complete tiles covering less than a quarter of the canvas."""
        regions = []
        pixels = 0
        for area in areas:
            region = self._patch_area(area)
            if region is None or any(overlaps(region, prior) for prior in regions):
                return None
            l, t, r, b = region
            pixels += (r - l) * (b - t)
            if pixels * 4 >= self.size[0] * self.size[1]:
                return None
            regions.append(region)
        return regions

    def _append_bounds(self, before, after):
        """Prove a complete cover of changed pixels from immutable operations."""
        if before.roots != after.roots or before.nodes.keys() != after.nodes.keys():
            return None
        if before.composite_space != after.composite_space or before.size != after.size:
            return None
        area = None
        boxes = []
        for key, node in after.nodes.items():
            if node.adjustment:
                return None
            prior = before.nodes[key]
            if node == prior:
                continue
            if not _same_properties(node, prior):
                return None
            # The last short block can be repacked. Check actual immutable
            # operations, never infer damage from the requested preview box.
            removed, added, end = _changed(prior.blocks, node.blocks)
            extra = items(added)
            if end != len(node.blocks) or any(op is not next(extra, None) for op in items(removed)):
                return None
            for op in extra:
                if op.kind != "stroke" or op.frame:
                    return None
                if not overlaps(self.full, op.bbox):
                    continue
                area = op.bbox if area is None else union((area, op.bbox))
                if len(boxes) <= _MAX_PATCHES:
                    boxes.append(op.bbox)
        return (area, boxes) if area else None

    def comparison_window(self, before, after, box):
        """A cold proof needs both the requested view and *all* possible changes.

        Reuse an existing complete base when available. Keep reads contiguous so
        wet pickup dependencies need only one backward pass per layer.
        """
        if box is not None and self._patch_area(box) is None:
            return None
        if self.composite is not None or self._has_layers(before):
            return None
        bounds = self._append_bounds(before, after)
        if not bounds:
            return None
        area, _ = bounds
        area = union((area, box)) if box is not None else area
        if self._patch_area(area) is None:
            return None
        # No complete tiles will be replaced. Only read the exact rectangle.
        l, t, r, b = area
        return max(0, l), max(0, t), min(self.size[0], r), min(self.size[1], b)

    def update_snapshot(self, image, before, after, *, allow_undo=False):
        """Repair only proven append damage, optionally in the reverse direction."""
        bounds = self._append_bounds(before, after)
        if not bounds and allow_undo:
            bounds = self._append_bounds(after, before)
        if not bounds:
            return None
        area, boxes = bounds
        # Charge complete tiles for the copy-on-write budget. Reconstruct
        # only pixels that can change, so a cached crop covering the mark
        # can still serve a brush straddling a tile boundary.
        if self._patch_area(area):
            boxes = [area]
        elif not (2 <= len(boxes) <= _MAX_PATCHES and self._patch_regions(boxes)):
            return None

        cached = self.composite
        advance = (
            cached is not None
            and cached.state is before
            and (cached.image is image or isinstance(cached.image, Surface))
        )
        result = _working_copy(cached.image if advance else image, None, None)
        w, h, _ = self.size
        for l, t, r, b in boxes:
            region = max(0, l), max(0, t), min(w, r), min(h, b)
            patch = self.draw(after, committed=True, window=region)
            result.set_clip(region)
            result.blit(patch, 0, 0)
        result.set_clip(self.full)
        # Publish after every region succeeds. A comparison with a user's
        # snapshot cannot replace an unrelated prefix or stored backing.
        if (
            advance
            and self.composite is cached
            and self._layer_bytes() + self._surface_bytes(result) <= self.budget
        ):
            self.composite = cached._replace(state=after, image=result)
        self.stats["incremental"] += 1
        return result

    def _repair_wet(self, base, blocks, runs):
        """Propagate damage forward, then resolve actual pickup dependencies backwards."""
        w, h, tile = self.size
        # A patch replaces complete tiles. Tiny canvases have no work to skip.
        if tile * tile * 4 >= w * h:
            return None
        if len(runs) > 1:
            joined = union(area for area, _ in runs)
            if self._patch_area(joined):
                runs = [(joined, runs[0][1])]
            elif len(runs) > 2 or sum(map(len, blocks)) < PAGE_SIZE:
                return None
        precise = hasattr(WetWindow, "propagate") and self._traceable(blocks)
        areas = []
        for area, following in runs:
            area = self._wet_damage(base, area, following, precise)
            if area is None:
                return None
            areas.append(area)
        regions = self._patch_regions(areas)
        if not regions:
            return None
        result = base.fork()
        for region in regions:
            patch = self._wet_window(blocks, region, moved=True)
            if patch is None:
                return None
            result.replace_tiles(patch, region)
        return result

    def _traceable(self, blocks):
        # One bit per pixel, padded to 64-bit rows. At most 2 MiB per walk.
        w, h, _ = self.size
        return ((w + 63) // 64) * h <= 262_144 and sum(map(len, blocks)) >= PAGE_SIZE

    def _wet_damage(self, base, area, following, precise):
        """Release the forward mask before allocating a backward pickup mask."""
        w, h, _ = self.size
        trace = brush = None
        for index, op in enumerate(following):
            if self.check and index % 64 == 0:
                self.check()
            if not op.reads_neighbors or not overlaps(area, op.bbox):
                continue
            if op.kind == "filter" or op.frame:
                return None
            if precise:
                if trace is None:
                    trace = WetWindow(base, area)
                if brush is not op.paint:
                    brush = _pickup_brush(trace, op)
                area = trace.propagate(base, op.data)
                if area is None:
                    return None
            else:
                l, t, r, b = union((area, op.bbox))
                area = max(0, l), max(0, t), min(w, r), min(h, b)
            if (area[2] - area[0]) * (area[3] - area[1]) * 4 >= w * h:
                return None
        return area

    def _layer_capacity(self):
        # Bound cold work by worst-case fully painted layers, including edge tiles.
        return int(self.budget // self._dense_bytes)

    def _checkpoint_cut(self, state):
        """Number of flat roots below the working layer, zero if no safe cut."""
        roots = state.roots
        if (
            not self.budget
            or len(roots) != len(state.nodes)
            or len(roots) <= max(1, self._layer_capacity())
        ):
            return 0
        cut = roots.index(state.active) if state.active in roots[1:] else len(roots) - 1
        target = state.nodes[roots[cut]]
        if (
            not target.visible
            or target.clip
            or target.adjustment
            or target.mode == "pass_through"
            or (cut + 1 < len(roots) and state.nodes[roots[cut + 1]].clip)
        ):
            return 0
        return cut

    def _layer_cost(self, node, *, sparse):
        """Return overdraw for priority and a conservative tile reservation."""

        def bounds():
            for page in pages(node.blocks):
                if self.check:
                    self.check()
                unbounded = any(op.frame is not None or op.kind == "filter" for op in page.ops)
                yield page.packed_bounds(), unbounded

        work, tiles = _native.layer_cost(self.size, sparse, bounds())
        return work, self._index_bytes + tiles * self._tile_bytes

    def _cold_stack(self, state, *, resume=False):
        """Shared cold start for flat live and headless stacks, in display order."""
        if (
            not self.parallel
            or (self.cache and not resume)
            or self.composite is not None
            or len(state.roots) != len(state.nodes)
            or len(state.roots) < 2
            or self._layer_capacity() < (2 if self.cache else 1)
        ):
            return
        # Match the compositor's clip chains. A hidden or missing base
        # contributes no overlays. A thumbnail visit still needs all layers.
        visible = []
        base = False
        for key in state.roots:
            node = state.nodes[key]
            if not node.clip:
                base = node.visible and not node.adjustment
            if base and node.visible:
                visible.append(node)
        if sum(n.count for n in visible if n.id not in self.cache) >= 512:
            return self.warm_layers(visible, compose=state, resume=resume)

    def warm_layers(
        self, nodes, *, record=None, compose=None, visit=None, resume=False, resolve=None
    ):
        """Prepare cold layers in bounded batches. With a stack, consume them in
        bottom-to-top traversal order, including thumbnails of hidden layers.
        The caller passes the same traversal as Document.layers(). A detached
        review may resolve a source layer to a different set of blocks before
        the compositor consumes it. Keep callbacks and cache writes on the owner.
        """
        if not self.parallel or (not resume and (self.cache or self.composite is not None)):
            return
        if self.composite is not None and not resolve and (compose is not None or not visit):
            return
        capacity = self._layer_capacity()
        if capacity < 2 and record is None and compose is None:
            return
        layers = [n for n in nodes if n.blocks and not n.adjustment and n.children is None]
        if not layers or (
            record is None
            and (compose is None or len(layers) <= capacity)
            and (len(layers) < 2 or sum(n.count for n in layers) < 512)
        ):
            return

        import os

        # A stack of wet layers can contain long, sequential pickup chains.
        # Overlap independent chains in the same tile budget and Rayon pool.
        lanes = min(8, os.cpu_count() or 1, len(layers))
        # A full-layer window with no queued work can strand idle workers
        # behind the first slow layer. Pack a second wave by tile cost only
        # on a cold stack. Prior surfaces and caller-supplied painting need
        # not fit the source bounds.
        by_bytes = (
            0 < capacity <= lanes
            and capacity < len(layers)
            and compose is not None
            and not self.cache
            and record is None
            and resolve is None
        )
        sparse = by_bytes and capacity == 1 and lanes > 1 and sum(n.count for n in layers) >= 512
        # Allow two additional partial layers only when a full-layer window
        # would serialize the entire stack. More fan-out increases transient
        # allocation in the native workers even at the same retained budget.
        workers = min(lanes, 3 if sparse else max(1, capacity))
        if workers < 2 and record is None and (compose is None or (not visit and not resolve)):
            return

        if resolve:
            # A matching layer can become entirely empty, or the reverse.
            # The order of source surfaces must not depend on the edited pixels.
            prepared_ids = {n.id for n in layers}
            self.composite = None

        cut = self._checkpoint_cut(compose) if compose is not None else 0
        # Only the cold, ordered compositor owns all surfaces below this cut.
        # Reserve a full backdrop and all working layers even if they grow.
        working = None
        if (
            cut
            and self.stream_covered
            and not self.cache
            and record is None
            and visit is None
            and resolve is None
            and len(compose.roots) - cut < capacity
        ):
            working = set(compose.roots[cut:])
        reservations = {}

        def cost(node):
            # Distant dabs can span the paper while touching just two tiles.
            work, reservations[node.id] = self._layer_cost(
                node, sparse=sparse or working is not None
            )
            return work

        def prepare(node, prior):
            if self.check:
                self.check()
            # Native painting releases the GIL. Keep tile ownership and statistics
            # local until the whole layer has rendered successfully.
            worker = Renderer(*self.size, parallel=True, cache_mb=0)
            worker.check = self.check
            blocks = tuple(node.blocks)
            surface = record(worker, node) if record else worker._redraw(prior, blocks)
            return node.id, (blocks, surface), worker.stats

        # Waiting for a whole project to fit in the LRU causes a second or even
        # third paint pass on large documents. Keep only a sliding window of raw
        # layers and feed them directly to the regular compositor.
        if compose is None and record is None:
            layers = layers[:capacity]
        limit = min(len(layers), 2 * workers)
        ahead = min(limit, max(1, capacity))
        # Reserve at most half the full slots for expensive upper layers.
        # The rest, including all extra jobs, advance in stack order. Thus
        # the next required surface can always fit even if it covers the paper.
        early_count = min(workers - 1, ahead // 2)
        if by_bytes:
            ahead = workers if sparse else limit
        budget = self.budget
        ordered = sorted(layers, key=cost, reverse=True)
        if (
            sparse
            and not visit
            and not any(
                reservations[a.id] + reservations[b.id] <= budget for a, b in pairwise(layers)
            )
        ):
            # No pair can overlap. The ordinary painter retains actual tiles
            # without evicting a useful layer for a conservative reservation.
            return

        def reserve(key, job):
            # Charge actual tiles only on success. Re-raising a worker error
            # here would put the still-pending Future in its own traceback.
            # Consume errors in layer order after removing the Future below.
            if not job.done() or job.cancelled() or job.exception() is not None:
                return reservations[key]
            return self._surface_bytes(job.result()[1][1])

        def consume(pool):
            def submit(node):
                # An eyedropper or crop may already have promoted some wet
                # layers. Transfer full tiles to a worker only on the owner
                # thread. A cached window is never a complete layer.
                self.cache.pop((node.id, "window"), None)
                return pool.submit(prepare, node, self.cache.pop(node.id, None))

            rank = {n.id: i for i, n in enumerate(ordered)}
            for key in self.cache:
                rank.setdefault(key, len(rank))
            early = ordered[:early_count]
            running_first = {n.id for n in early}
            upcoming = chain(early, (n for n in layers if n.id not in running_first))
            following = next(upcoming, None)
            pending = {}
            remaining = self._dense_bytes + sum(reservations.values()) if working else 0
            streaming = False

            def fill(keep=0):
                nonlocal following
                held = sum(reserve(k, job) for k, job in pending.items())
                ready = []
                while following is not None and len(pending) + len(ready) < ahead:
                    charge = reservations[following.id]
                    if by_bytes:
                        # Required work must make progress. Extra reservations
                        # may use only spare bytes, never evict a painted layer
                        # on the strength of a wide but nearly empty rectangle.
                        extra = len(pending) + len(ready) >= capacity
                        if held + charge > (budget - keep if extra else budget):
                            break
                    held += charge
                    ready.append(following)
                    following = next(upcoming, None)
                for node in sorted(ready, key=lambda n: rank[n.id]):
                    pending[node.id] = submit(node)
                return held

            try:
                fill()
                for layer in layers:
                    key, (blocks, raw), stats = pending.pop(layer.id).result()
                    if self.check:
                        self.check()
                    keep = 0
                    if by_bytes and not sparse:
                        keep = self.cached_bytes + self._surface_bytes(raw)
                    self.budget = max(0, budget - fill(keep))
                    if resolve:
                        # Reuse unchanged tiles and append a local patch to
                        # the worker's surface while it is still resident.
                        layer = resolve(layer, raw)
                        next_blocks = tuple(layer.blocks)
                        if next_blocks != blocks:
                            raw = self._redraw((blocks, raw), next_blocks)
                            blocks = next_blocks
                    # Traversal order is unrelated to future edits. Keep the most
                    # expensive paint until the first real access takes over LRU.
                    covered = working is not None and key not in working
                    if not streaming or not covered:
                        self.cache[key] = (blocks, raw)
                    if not streaming and covered:
                        # When every raw layer fits but adding a composite would
                        # evict one, _remember_composite preserves the raw set.
                        # Wait for the first actual eviction or proof both fit.
                        remaining -= reservations[key]
                        if (
                            self.cached_bytes > self.budget
                            or self.cached_bytes + remaining <= budget
                        ):
                            self.cache.clear()
                            streaming = True
                    while self.cache and self.cached_bytes > self.budget:
                        del self.cache[max(self.cache, key=rank.__getitem__)]
                    for name, value in stats.items():
                        self.stats[name] += value
                    if visit:
                        visit(layer, raw)
                    yield key, raw
            finally:
                self.budget = budget
                for key in sorted(self.cache, key=rank.__getitem__, reverse=True):
                    self.cache.move_to_end(key)
                for task in pending.values():
                    task.cancel()

        # Import only after admission. A sparse stack can still be fully
        # serialized if every adjacent pair would exceed the tile budget.
        from concurrent.futures import ThreadPoolExecutor

        with ThreadPoolExecutor(max_workers=workers) as pool:
            ready = consume(pool)

            def take(node):
                if not node.blocks and (not resolve or node.id not in prepared_ids):
                    return Surface(*self.size)
                for key, raw in ready:
                    if key == node.id:
                        return raw
                raise ValueError("layers must follow the document stack order")

            try:
                image = None
                if compose:
                    image, lower = self._compose(compose, compose.roots, prepared=take, cut=cut)
                # Hidden nodes after the last visible layer still need thumbnails.
                for _ in ready:
                    pass
                if image is not None:
                    # Only now are all reservations returned and the most
                    # expensive layers at the back of the eviction queue.
                    self._remember_composite(compose, image, lower)
                return image
            finally:
                ready.close()

    def _wet_window(self, blocks, window, *, moved):
        # Resolve actual pickup pixels for small windows on dense layers.
        # Keep the conservative rectangle for large canvases and short lists.
        # Filters and legacy paper transforms require the full source context.
        surface = Surface(*self.size)
        w, h, _ = self.size
        l, t, r, b = window
        trace = None
        if (r - l) * (b - t) * 4 < w * h and self._traceable(blocks):
            trace = WetWindow(surface, window)
        brush = None
        area = window
        needed = []
        selected = total = 0
        for block in reversed(blocks):
            for page in reversed(block.pages):
                if self.check:
                    self.check()
                for op in reversed(page.ops):
                    if op.frame is not None or op.kind == "filter":
                        return None
                    x, y, r, b = op.bbox
                    cost = (r - x) * (b - y)
                    total += cost
                    if not overlaps(area, op.bbox):
                        continue
                    if op.reads_neighbors:
                        if trace is not None:
                            if brush is not op.paint:
                                brush = _pickup_brush(trace, op)
                            region = trace.trace(surface, op.data)
                            if region is None:
                                continue
                            area = region
                        else:
                            x, y, r, b = union((area, op.bbox))
                            area = max(0, x), max(0, y), min(w, r), min(h, b)
                    needed.append(op)
                    selected += cost
        # Dense wet underpainting can cover most of the layer even for a tiny
        # detail. If most of the work is already needed, render the real full
        # layer once so further inspections can move without replaying it.
        if (
            len(needed) >= 128
            and selected >= total * (0.5 if moved else 0.8)
            and self._layer_capacity() >= 2
        ):
            return None
        self.stats["windows"] += 1
        if not needed:
            return surface
        surface.set_clip(area)
        if trace is not None and area != window:
            trace.apply(surface)
        self._paint(surface, reversed(needed))
        return surface.window_tiles(window)

    def _retain(self, key, signature, surface, *, spare=False):
        if not self.budget and not self.cache:
            return
        if spare and self.cached_bytes + self._surface_bytes(surface) > self.budget:
            return
        self.cache[key] = (signature, surface)
        self._trim()

    def _trim(self):
        while self.cache and self.cached_bytes > self.budget:
            self.cache.popitem(last=False)

    @staticmethod
    def _prefix(state, cut, nodes=None):
        roots = state.roots[:cut]
        return State(
            roots,
            {k: state.nodes[k] for k in (nodes or roots)},
            roots[-1],
            size=state.size,
            composite_space=state.composite_space,
        )

    def _remember_composite(self, state, image, lower=None):
        if len(state.nodes) < 2:
            return
        cost = self._surface_bytes(image)
        if cost > self.budget:
            return
        # Never evict a complete set of raw layers to make room for a composite.
        if self.cached_bytes + cost > self.budget and self._has_layers(state):
            return
        if lower is not None:
            # Leave room for the working layers too. Reuse the single composite
            # slot, even when all raw layers fit but recomposing them is costly.
            cut, base = lower
            size = self._surface_bytes(base)
            working = state.roots[cut:]
            for key in working:
                if state.nodes[key].visible and state.nodes[key].blocks:
                    size += (
                        self._surface_bytes(self.cache[key][1])
                        if key in self.cache
                        else self._dense_bytes
                    )
            if size <= self.budget:
                self.composite = _Composite(self._prefix(state, cut), base, release_pending=True)
                for key in working:
                    if key in self.cache:
                        self.cache.move_to_end(key)
                self._trim()
                return
        self.composite = _Composite(state, image)
        self._trim()

    def _backdrop(self, state, repair):
        """Return the number of covered roots and their matching or repaired image."""
        base, image, _ = self.composite
        cut = len(base.roots)
        if state is base:
            self.stats["composite_hits"] += 1
            return cut, image
        # A new clip belongs to its immediate base, never to a merged stack.
        if (
            state.composite_space != base.composite_space
            or state.size != base.size
            or state.roots[:cut] != base.roots
            or (len(state.roots) > cut and state.nodes[state.roots[cut]].clip)
        ):
            return None
        # Inspect nested nodes too. Locks and labels do not affect prior marks.
        if all(_same_layer(state.nodes.get(k), node) for k, node in base.nodes.items()):
            self.stats["composite_hits"] += 1
            return cut, image
        if not repair:
            return None
        if cut < len(state.roots):
            # Like _compose, make new checkpoints only on a flat stack.
            if len(state.nodes) != len(state.roots):
                return None
            state = self._prefix(state, cut)
        updated = self.update_snapshot(image, base, state, allow_undo=True)
        return (cut, updated) if updated is not None else None

    @staticmethod
    def _covers(box, window):
        return (
            box[0] <= window[0]
            and box[1] <= window[1]
            and box[2] >= window[2]
            and box[3] >= window[3]
        )

    def _window_capacity(self):
        available = self.budget - self.cached_bytes
        return int(available // self._dense_bytes)

    def _warm_window(self, state, window, roots):
        """Prepare independent wet layers for a small edit or observation."""
        w, h, _ = self.size
        l, t, r, b = window
        if not self.parallel or (r - l) * (b - t) * 4 >= w * h:
            return
        slots = self._window_capacity()
        if slots <= 0:
            return
        jobs = []
        for key in roots:
            node = state.nodes[key]
            if (
                not node.visible
                or node.clip
                or node.children is not None
                or node.adjustment
                or key in self.cache
                or node.count < 128
            ):
                continue
            hit = self.cache.get((key, "window"))
            if hit and self._covers(hit[0][0], window):
                continue  # layer() still checks every page before using it
            if not any(p.reads_neighbors for p in pages(node.blocks)):
                continue
            if any(next(p.within(window), None) is not None for p in pages(node.blocks)):
                jobs.append((node, hit))
                if len(jobs) >= slots:
                    break
        if not jobs:
            return
        if len(jobs) == 1:
            node = jobs[0][0]
            return {node.id: self.layer(node, window)}

        from concurrent.futures import ThreadPoolExecutor

        def prepare(job):
            node, prior = job
            worker = Renderer(*self.size, cache_mb=0)
            worker.budget = self.budget
            worker.check = self.check
            if prior:
                worker.cache[node.id, "window"] = prior
            visible = worker.layer(node, window)
            return node.id, visible, worker.cache, worker.stats

        # Even a promotion to full paint in every worker fits the unspent
        # budget. Publish only complete surfaces back on their owner's thread.
        ready = {}
        # Slots bound retained surfaces. A smaller pool keeps consuming jobs
        # when one of the early layers contains a long chain of wet strokes.
        with ThreadPoolExecutor(max_workers=min(4, len(jobs))) as pool:
            for layer, visible, cache, stats in pool.map(prepare, jobs):
                ready[layer] = visible
                self.cache.pop((layer, "window"), None)
                for key, (signature, raw) in cache.items():
                    self._retain(key, signature, raw)
                for name, value in stats.items():
                    self.stats[name] += value
        return ready

    def layer(self, node, window=None):
        blocks = tuple(node.blocks)
        old = self.cache.get(node.id)
        if old is not None and isinstance(old[1], _StoredSurface):
            previous, stored = old
            if _same_pages(blocks, previous):
                self.stats["cache_hits"] += 1
                self.cache.move_to_end(node.id)
                return stored.restore(window)
            if window is not None:
                # A trial can borrow just these tiles. Never replace the full
                # saved layer with the small, modified window.
                patch = self._redraw(old, blocks, window=window)
                if patch is not None:
                    return patch
        # A partial surface must never be promoted to a layer. Keep at most
        # one expensive crop per layer, inside the existing LRU budget.
        slot = (node.id, "window")
        prior = self.cache.pop(slot) if slot in self.cache else None
        if window is not None and node.id not in self.cache:
            if prior:
                (box, previous), pixels = prior
                if not _same_pages(blocks, previous):
                    if self._covers(box, window):
                        extended = self._redraw((previous, pixels), blocks, window=box)
                        if extended is not None:
                            # Appending a dot can allocate a new tile even
                            # though the dimensions of the crop did not grow.
                            self._retain(slot, (box, blocks), extended, spare=True)
                            return extended.window_tiles(window)
                    prior = None
                elif self._covers(box, window):
                    self.cache[slot] = prior
                    self.stats["cache_hits"] += 1
                    return pixels if box == window else pixels.window_tiles(window)
            if not any(page.reads_neighbors for page in pages(blocks)):
                self.stats["windows"] += 1
                before = self.stats["dabs"]
                fragment = self._paint_region(Surface(*self.size), blocks, window)
                # A handful of long dry strokes can be as costly as an entire
                # page of dots. Admit by actual brush work, never by the
                # number of unrelated strokes elsewhere in the document.
                if (
                    self.stats["dabs"] - before >= PAGE_SIZE
                    and self._patch_area(window) is not None
                    and fragment.tile_count()
                ):
                    self._retain(slot, (window, blocks), fragment, spare=True)
                elif prior:
                    self.cache[slot] = prior
                return fragment
            # Give sequential layers the same small margin as worker layers.
            # A few pixels of motion must not force a second wet replay simply
            # because there were fewer free worker slots than visible layers.
            w, h, tile = self.size
            l, t, r, b = window
            region = window
            if self.budget and node.count >= 128 and (r - l) * (b - t) * 4 < w * h:
                # Keep a larger neighbourhood when there is room for concurrent
                # full layers. Under pressure prioritise the requested detail.
                margin = 64 if self._window_capacity() >= 2 else 24
                pad = min(tile, margin, max(r - l, b - t))
                region = (max(0, l - pad), max(0, t - pad), min(w, r + pad), min(h, b + pad))
            wet = self._wet_window(blocks, region, moved=prior is not None)
            if wet is not None:
                if wet.tile_count():
                    self._retain(slot, (region, blocks), wet)
                elif prior:
                    self.cache[slot] = prior
                return wet if region == window else wet.window_tiles(window)
        if old is not None and old[0] == blocks:
            self.stats["cache_hits"] += 1
            self.cache.move_to_end(node.id)
            self._trim()
            s = old[1]
        else:
            if old is not None:
                del self.cache[node.id]
            s = self._redraw(old, blocks)
            self._retain(node.id, blocks, s)
        return s.window_tiles(window) if window is not None else s

    def draw(
        self, state: State, source=None, point=None, *, committed=False, window=None, prepared=None
    ):
        # Only a committed state is immutable. During an edit the same object can
        # change after each call, so it must never be a composite-cache key.
        roots = state.roots
        backdrop = None
        if committed and source is None and self.composite is not None:
            match = self._backdrop(
                state, repair=window is None and point is None and prepared is None
            )
            if match is not None:
                cut, backdrop = match
                if cut == len(roots):
                    return _working_copy(backdrop, window, point)
                roots = roots[cut:]

        # Adjustment layers can depend on distant pixels in other layers.
        # A stack-wide contrast or blur still needs all source pixels.
        nearby = None
        if window is not None or point is not None:
            if any(n.adjustment for n in state.nodes.values()):
                if point is not None:
                    return self.draw(state, source, committed=committed).one(*point)
                window = None
            elif window is not None:
                x, y, r, b = window
                area = (r - x) * (b - y)
                if area * 2 >= self.size[0] * self.size[1]:
                    window = None
                else:
                    if source is None and prepared is None:
                        nearby = self._warm_window(state, window, roots)

        whole = committed and source is None and window is None and point is None
        if whole and prepared is None and backdrop is None:
            self.composite = None
            # No crop can supply a complete layer. Release them before
            # admitting the bottom layer, or an upper crop can displace a
            # costly full surface and disable parallel cold admission.
            if self.cache:
                for key in [k for k in self.cache if isinstance(k, tuple)]:
                    del self.cache[key]
            cold = self._cold_stack(state, resume=True)
            if cold is not None:
                return cold

        remember = whole and prepared is None and backdrop is None
        combined, lower = self._compose(
            state,
            roots,
            source=source,
            point=point,
            window=window,
            prepared=prepared,
            nearby=nearby,
            backdrop=backdrop,
            cut=self._checkpoint_cut(state) if remember else 0,
        )
        if remember:
            self._remember_composite(state, combined, lower)
        return combined

    def _compose(
        self,
        state,
        roots,
        *,
        source=None,
        point=None,
        window=None,
        prepared=None,
        nearby=None,
        backdrop=None,
        cut=0,
    ):
        parallel = self.parallel
        if window is not None:
            l, t, r, b = window
            if (r - l) * (b - t) < 4 * self.size[2] ** 2:
                parallel = False
        srgb = state.composite_space == "srgb"
        lower = None
        target = roots[cut] if cut else None

        def render_layer(node):
            if self.check:
                self.check()
            if node.children is not None:
                raw = stack(node.children)
            elif prepared is not None:
                raw = prepared(node)
            elif nearby and node.id in nearby:
                raw = nearby.pop(node.id)
            else:
                crop = window
                if point is not None:
                    entry = self.cache.get(node.id)
                    if entry is not None and isinstance(entry[1], _StoredSurface):
                        x, y = point
                        crop = (x, y, x + 1, y + 1)
                raw = self.layer(node, crop)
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

        def stack(ids, base_image=None, *, nested=False):
            nonlocal lower
            if base_image is None:
                combined = Surface(*self.size) if point is None else Surface.blank_pixel()
            elif nested:
                combined = base_image.fork()
            else:
                combined = _working_copy(base_image, window, point)
            i = 0
            while i < len(ids):
                node = state.nodes[ids[i]]
                i += 1
                if node.clip or not node.visible:
                    # An orphaned clip, including one whose base is hidden, contributes nothing.
                    continue
                clipped = i < len(ids) and state.nodes[ids[i]].clip
                if node.mode == "pass_through" and not clipped:
                    if node.opacity:
                        old = combined
                        combined = stack(node.children, old, nested=True)
                        if node.mask is not None or node.opacity < 1:
                            mask = node.mask or b""
                            if point is not None and mask:
                                p = point[1] * self.size[0] + point[0]
                                mask = mask[p : p + 1]
                            combined.restrict(old, mask, parallel, srgb, node.opacity)
                    continue
                if node.adjustment:
                    if not node.opacity:
                        continue
                    old = combined.fork()
                    apply_filter(combined, self.full, node.adjustment, self.parallel)
                    if node.mask is not None or node.opacity < 1:
                        if node.mask is None:
                            mask = bytes([round(node.opacity * 255)]) * (
                                self.size[0] * self.size[1]
                            )
                        else:
                            lut = bytes(round(i * node.opacity) for i in range(256))
                            mask = node.mask.translate(lut)
                        combined.restrict(old, mask, self.parallel, srgb)
                    continue
                base = render_layer(node)
                if clipped:
                    base = base.fork()
                    while i < len(ids) and state.nodes[ids[i]].clip:
                        overlay = state.nodes[ids[i]]
                        if overlay.visible:
                            mode = "normal" if overlay.mode == "pass_through" else overlay.mode
                            base.composite(render_layer(overlay), 1, mode, parallel, True, srgb)
                        i += 1
                mode = "normal" if node.mode == "pass_through" else node.mode
                if node.id == target:
                    lower = cut, combined.fork()
                combined.composite(base, 1, mode, parallel, False, srgb)
            return combined

        try:
            if source is not None:
                return render_layer(state.nodes[source]).fork(), None
            combined = stack(roots, backdrop)
        finally:
            # Break the mutual closure so closed editors promptly release large tile caches.
            stack = None
        return combined, lower


class StackRenderer(Renderer):
    """Reuse the composite below an independent top paint layer within one tile budget."""

    def __init__(self, *size, cache_mb=96):
        super().__init__(*size, cache_mb=cache_mb)
        self.limit = self.budget
        self.lower = self.backdrop = None

    def _matches(self, state, top):
        old = self.lower
        return (
            old is not None
            and old.composite_space == state.composite_space
            and old.roots == state.roots[:-1]
            and len(old.nodes) == len(state.nodes) - 1
            and all(
                node is old.nodes.get(key) or node.matches(old.nodes.get(key))
                for key, node in state.nodes.items()
                if key != top
            )
        )

    def _stack(self, state):
        # Replay cursors implement layer() at preview scale. They must never
        # paint the underlying operations directly onto a smaller canvas.
        return self.draw(state)

    def compose(self, state, target):
        top = state.nodes[state.roots[-1]] if len(state.roots) > 1 else None
        if (
            not top
            or top.clip
            or top.adjustment
            or top.children is not None
            or top.id != (target or state.active)
        ):
            self.lower = self.backdrop = None
            self.budget = self.limit
            return self._stack(state)

        if not self._matches(state, top.id):
            nodes = state.nodes.copy()
            del nodes[top.id]
            lower = State(
                state.roots[:-1], nodes, state.roots[-2], composite_space=state.composite_space
            )
            # A newly added top layer can promote the preceding composition.
            # Only recurse on an exact backdrop match, so this is one level deep.
            if self._matches(lower, lower.active):
                base = self.compose(lower, lower.active)
            else:
                base = None
            self.lower = self.backdrop = None
            self.budget = self.limit
            if base is None:
                base = self._stack(lower)
            cost = self._surface_bytes(base)
            if cost <= self.limit:
                self.lower, self.backdrop = lower, base
                self.budget -= cost
                self._trim()
        else:
            base = self.backdrop
        if not top.visible:
            return base
        result = base.fork()
        # Isolated rendering applies layer opacity, alpha mask and wet brushes.
        result.composite(
            self.draw(state, source=top.id),
            1,
            top.mode,
            self.parallel,
            srgb=state.composite_space == "srgb",
        )
        return result
