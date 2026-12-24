"""Public canvas, stable observation snapshots, and view-space editing."""

from __future__ import annotations

import itertools
import math
from contextlib import nullcontext
from pathlib import Path

import numpy as np
from PIL import Image
from PIL import __version__ as pillow_version

from .document import ConflictError, mask_bytes
from .drawing import Drawing, _box, _brush, _coordinates
from .files import is_project, publish
from .focus import Focus
from .model import PAGE_SIZE, Block, Page, point
from .overpaint import coverage, plan
from .paint_tools import brush_sheet, parallel_path
from .render import pixels
from .search import find_marks
from .tones import swatches

# Pillow 13 chooses the pass order for a smaller intermediate on tall
# reductions. Rounding after each pass makes this visible at soft edges.
_ADAPTIVE_LANCZOS = int(pillow_version.split(".")[0]) >= 13
_FEEDBACK_SIZE = 384


def _mask_bounds(mask):
    """Half-open bounds without enumerating every selected pixel."""
    rows = np.flatnonzero(mask.any(axis=1))
    if not len(rows):
        return None
    cols = np.flatnonzero(mask.any(axis=0))
    return int(cols[0]), int(rows[0]), int(cols[-1]) + 1, int(rows[-1]) + 1


def _sample_points(points, size):
    p = np.asarray(points, dtype=np.float64)
    if p.ndim != 2 or p.shape[1] != 2 or not ((p >= 0) & (p < size)).all():
        raise ValueError("expected N x 2 points inside canvas")
    return p.astype("<i4")


class Snapshot:
    """Stable image from one committed revision or instant in an edit."""

    def __init__(self, surface, version, size, parallel):
        self._surface = surface
        self.version = version
        self.size = size
        self.parallel = parallel

    def sample(self, x, y):
        """Read a single canvas point as a straight RGBA8 tuple."""
        x, y = map(math.floor, point((x, y)))
        if x < 0 or y < 0:
            raise ValueError("sample outside canvas")
        return tuple(self._surface.sample(x, y))

    def sample_many(self, points):
        """Vectorized Nx2 coordinates to a read-only Nx4 byte array."""
        return self._sample(_sample_points(points, self.size))

    def _sample(self, p):
        data = self._surface.sample_many(p.tobytes())
        return np.frombuffer(data, "u1").reshape(-1, 4)

    def read(self, box=None, *, linear=False):
        """Read straight RGBA. Default is sRGB bytes, linear=True returns linear float32."""
        return pixels(self._surface, _box(box, self.size), linear, self.parallel)

    def region(self, x, y, *, tolerance=0, within=None):
        """Return the 4-connected displayed RGBA8 region as a read-only H x W byte mask."""
        x, y = map(math.floor, point((x, y)))
        if not (0 <= x < self.size[0] and 0 <= y < self.size[1]):
            raise ValueError("region seed outside canvas")
        if not isinstance(tolerance, (int, np.integer)) or not 0 <= tolerance <= 255:
            raise ValueError("tolerance must be an integer in [0,255]")
        limit = within if isinstance(within, bytes) else mask_bytes(within, self.size)
        data = self._surface.region((x, y), int(tolerance), limit or b"")
        return np.frombuffer(data, "u1").reshape(self.size[::-1])

    def _scaled(self, box, size, *, sharp=False):
        """Render an integer crop. For small previews of large areas skip the full RGBA copy."""
        x, y, r, b = box
        w, h = r - x, b - y
        if w * h >= 65536 and size[0] <= w and size[1] <= h and size != (w, h):
            # Match a Lanczos resize of the exported sRGB image. The live
            # player's linear box grid is for sparse, per-stroke updates.
            vertical = _ADAPTIVE_LANCZOS and h - size[1] > 2 * (w - size[0])
            data = self._surface.overview(
                box, size, self.parallel, lanczos_order="yx" if vertical else "xy"
            )
            return Image.frombytes("RGBA", size, data)
        im = Image.fromarray(self.read(box))
        if im.size == size:
            return im
        return im.resize(
            size,
            Image.Resampling.NEAREST
            if sharp and max(im.size) < max(size)
            else Image.Resampling.LANCZOS,
        )

    def image(self, box=None, *, max_side=None):
        """Return a detached Pillow RGBA image."""
        if max_side is not None:
            if int(max_side) < 1:
                raise ValueError("max_side must be positive")
            box = _box(box, self.size)
            x, y, right, bottom = box
            if max(right - x, bottom - y) > int(max_side):
                return self._scaled(box, _view_size(box, int(max_side)))
        return Image.fromarray(self.read(box))

    def diff(self, other, box=None):
        """Absolute displayed RGBA differences in int-safe byte arithmetic."""
        if self.size != other.size:
            raise ValueError("canvas sizes differ")
        return np.abs(self.read(box).astype("i2") - other.read(box)).astype("u1")

    def _compare(self, other, area, within=None, tolerance=0, *, details=False):
        count, inside, peak, bounds, regions = self._surface.differences(
            other._surface, area, within or area, tolerance, details, self.parallel
        )
        report = {"count": count, "bounds": bounds, "max_delta": peak}
        if within is not None:
            report.update(inside=inside, outside=count - inside)
        return report, regions

    def changes(self, other, box=None, *, within=None, translate=None, tolerance=0):
        """Compare RGBA8. For a move, shift this image with transparent padding and premultiply both."""
        if self.size != other.size:
            raise ValueError("canvas sizes differ")
        if type(tolerance) is not int or not 0 <= tolerance <= 255:
            raise ValueError("tolerance must be an integer in [0,255]")
        area = _box(box, self.size)
        if within is not None:
            within = _box(within, self.size)
            u, v, right_edge, bottom_edge = within
        if translate is None:
            return self._compare(other, area, within, tolerance)[0]
        dx, dy = translate
        if type(dx) is not int or type(dy) is not int:
            raise ValueError("translation must be two integer pixels")
        x, y, r, b = area
        inside = 0
        count = peak = 0
        left, top, right, bottom = r, b, x, y
        for j in range(y, b, 128):
            end = min(j + 128, b)
            actual = other.read((x, j, r, end)).astype("i4")
            expected = np.zeros_like(actual)
            l, t = max(x, dx), max(j, dy)
            u1, v1 = min(r, self.size[0] + dx), min(end, self.size[1] + dy)
            if l < u1 and t < v1:
                expected[t - j : v1 - j, l - x : u1 - x] = self.read(
                    (l - dx, t - dy, u1 - dx, v1 - dy)
                )
            for rgba in (actual, expected):
                rgba[:, :, :3] = (rgba[:, :, :3] * rgba[:, :, 3:] + 127) // 255
            delta = np.abs(actual - expected)
            peak = max(peak, int(delta.max()))
            changed = (delta > tolerance).any(axis=2) if tolerance else delta.any(axis=2)
            n = int(np.count_nonzero(changed))
            if n:
                if within is not None:
                    x0, x1 = max(x, u), min(r, right_edge)
                    y0, y1 = max(j, v), min(j + len(changed), bottom_edge)
                    if x0 < x1 and y0 < y1:
                        inside += int(np.count_nonzero(changed[y0 - j : y1 - j, x0 - x : x1 - x]))
                cols = np.flatnonzero(changed.any(axis=0))
                rows = np.flatnonzero(changed.any(axis=1))
                count += n
                left, top = min(left, x + int(cols[0])), min(top, j + int(rows[0]))
                right, bottom = (
                    max(right, x + int(cols[-1]) + 1),
                    max(bottom, j + int(rows[-1]) + 1),
                )
        report = {
            "count": count,
            "bounds": (left, top, right, bottom) if count else None,
            "max_delta": peak,
        }
        if within is not None:
            report.update(inside=inside, outside=count - inside)
        return report


class View:
    """A fixed observation with a canvas transform. Its own writes advance the write guard."""

    def __init__(self, canvas, snapshot, box, size):
        self._canvas = canvas
        self.snapshot = snapshot
        self.version = snapshot.version
        self._epoch = canvas._epoch
        self.box = box
        self.size = size
        self._preview = None
        x, y, r, b = box
        self.scale = ((r - x) / size[0], (b - y) / size[1])

    def _filtered(self):
        if self._preview is None:
            x, y, r, b = self.box
            left, top = math.floor(x), math.floor(y)
            bounds = (left, top, math.ceil(r), math.ceil(b))
            if bounds == self.box:
                im = self.snapshot._scaled(bounds, self.size)
            else:
                im = self.snapshot.image(bounds)
                sample_box = (x - left, y - top, r - left, b - top)
                im = im.resize(self.size, Image.Resampling.LANCZOS, box=sample_box)
            self._preview = im
        return self._preview

    def image(self):
        """Return a copy of this view's filtered preview."""
        return self._filtered().copy()

    def to_canvas(self, x, y):
        x, y = point((x, y))
        return self.box[0] + x * self.scale[0], self.box[1] + y * self.scale[1]

    def refresh(self, *, layer=None, revision=None, without=None, only=None):
        """Observe the same fractional frame again. Defaults to the current composite."""
        snap = self._canvas.snapshot(layer=layer, revision=revision, without=without, only=only)
        return View(self._canvas, snap, self.box, self.size)

    def compare(self, **observation):
        """Return a side-by-side RGBA image of the frozen frame and a fresh observation."""
        current = self.refresh(**observation)
        w, h = self.size
        out = Image.new("RGBA", (2 * w, h))
        out.paste(self._filtered())
        out.paste(current._filtered(), (w, 0))
        return out

    def to_local(self, x, y):
        """Map a canvas point back into this view, without rounding."""
        x, y = point((x, y))
        return (x - self.box[0]) / self.scale[0], (y - self.box[1]) / self.scale[1]

    def sample(self, x, y, *, filtered=False):
        """Read the original pixel, or the visible preview color if filtered=True."""
        x, y = point((x, y))
        if not (0 <= x < self.size[0] and 0 <= y < self.size[1]):
            raise ValueError("sample outside view")
        if filtered:
            return self._filtered().getpixel((math.floor(x), math.floor(y)))
        return self.snapshot.sample(*self.to_canvas(x, y))

    def crop(self, box, *, size=None):
        x, y, r, b = _box(box, self.size)
        left, top = self.to_canvas(x, y)
        right, bottom = self.to_canvas(r, b)
        # Preserve fractional edges. Rounding here drifts at every nested crop.
        source = (left, top, min(right, self.box[2]), min(bottom, self.box[3]))
        v = View(self._canvas, self.snapshot, source, _view_size(source, size))
        v._epoch = self._epoch
        v.version = self.version
        return v

    def _write(self, method, path, *args, **kwargs):
        if self._canvas._epoch != self._epoch or self.version != self._canvas.version:
            raise ConflictError("stale view. Observe again before drawing.")
        coords = np.array(_coordinates(path), dtype=float, copy=True)
        if coords.ndim != 2 or coords.shape[1] < 2:
            raise ValueError("expected path coordinates")
        coords[:, :2] = coords[:, :2] * self.scale + self.box[:2]
        result = method(coords, *args, **kwargs)
        self._epoch = self._canvas._epoch
        self.version = self._canvas.version
        return result

    def stroke(self, path, *args, **kwargs):
        """Use local coordinates. Size is always measured in original canvas pixels."""
        return self._write(self._canvas.stroke, path, *args, **kwargs)

    def polygon(self, path, *args, **kwargs):
        return self._write(self._canvas.polygon, path, *args, **kwargs)

    def brush_fill(self, path, *args, **kwargs):
        return self._write(self._canvas.brush_fill, path, *args, **kwargs)


def _view_size(box, size):
    x, y, r, b = box
    if size is None:
        return max(1, round(r - x)), max(1, round(b - y))
    if isinstance(size, int):
        if size < 1:
            raise ValueError("view size must be positive")
        scale = size / max(r - x, b - y)
        size = (max(1, round((r - x) * scale)), max(1, round((b - y) * scale)))
    w, h = map(int, size)
    if min(w, h) < 1 or w * h > 134217728:
        raise ValueError("invalid view dimensions")
    return w, h


class Canvas(Drawing):
    """A layered, headless painting. Call summary() for compact, queryable state."""

    def overpaint(
        self,
        *,
        sizes=(32, 14, 6),
        budget=6000,
        box=None,
        source=None,
        layer=None,
        brush="loaded_oil",
        direction=0,
        variation=0.055,
        protect=0.65,
        threshold=None,
        focus=None,
        seed=0,
        **settings,
    ) -> list[str]:
        """Trace the frozen composite (or source layer) as editable strokes on a new
        top layer or an existing layer. Descending diameters in px, budget caps the
        stroke count. Box and selection clip paint. Direction in degrees for flat
        areas, variation controls colour jitter. Protect (0..1) retains fine accents.
        New layers use one adjustable mask, existing layers clip each mark.
        threshold=8 spends smaller passes on residual RGB or coverage error (0..255).
        focus=[left,top,right,bottom] clips only the finest pass.
        Returns mark IDs, empty if blank."""
        self._check_owner()
        self._ordinary()
        if layer is not None:
            layer = self._target(layer).id
        if source is not None and not isinstance(source, str):
            raise TypeError("source must be a layer ID or name")
        if source is not None:
            source = self.layer_id(source)
        if type(seed) is not int or not 0 <= seed < 2**32:
            raise ValueError("seed must be uint32")
        if type(budget) is not int or not 1 <= budget <= 100_000:
            raise ValueError("budget must be 1..100000 strokes")
        if not isinstance(sizes, (list, tuple)) or not 1 <= len(sizes) <= 8:
            raise ValueError("provide 1..8 descending brush sizes")
        if not all(type(v) in (int, float) and 1 <= v <= 512 for v in sizes) or any(
            a <= b for a, b in itertools.pairwise(sizes)
        ):
            raise ValueError("sizes must be descending diameters in [1,512]")
        if not 0 <= variation <= 1 or not -36000 <= direction <= 36000 or not 0 <= protect <= 1:
            raise ValueError("invalid variation, direction or protect")
        if threshold is not None and (
            type(threshold) not in (float, int) or not 0 <= threshold <= 255
        ):
            raise ValueError("threshold must be in [0,255]")
        if focus is not None:
            focus = _box(focus, self.size)
        tip = _brush(brush, settings)
        x, y, r, b = _box(box, self.size)
        selected = None
        if self._selection is not None:
            selected = np.frombuffer(self._selection, "u1").reshape(self.height, self.width)
            bounds = _mask_bounds(selected[y:b, x:r])
            if bounds is None:
                return []
            left, top, right, bottom = bounds
            x, y, r, b = x + left, y + top, x + right, y + bottom
        local_focus = None
        if focus is not None:
            left, top, right, bottom = focus
            local_focus = max(left - x, 0), max(top - y, 0), min(right, r) - x, min(bottom, b) - y
        pixels = self.read((x, y, r, b), layer=source)
        alpha = coverage(pixels, protect)
        support = alpha
        if selected is not None:
            support = ((alpha.astype("u2") * selected[y:b, x:r] + 127) // 255).astype("u1")
        if local_focus is not None and len(sizes) == 1:
            x0, y0, x1, y1 = local_focus
            if x1 <= x0 or y1 <= y0 or not support[y0:y1, x0:x1].any():
                return []
        elif not support.any():
            return []
        mask = None
        weights = support if layer is None else alpha
        if (x, y, r, b) != (0, 0, *self.size) or not np.all(weights == 255):
            mask = np.zeros((self.height, self.width), dtype="u1")
            mask[y:b, x:r] = weights
        ids = []
        # Restore the caller's selection on exit. A new layer needs only one mask,
        # applied after all its strokes, so overlaps cannot fill protected details.
        clipping = (
            self.selection(None)
            if layer is None
            else (self.selection(mask) if mask is not None else nullcontext())
        )
        # These colors are sampled from the painting and already include
        # any active palette. Never adjust them a second time.
        with self._change("Overpaint"), clipping, self._pigments(None):
            if layer is None:
                names = {node.name for node in self._state.nodes.values()}
                name = "Overpaint"
                i = 2
                while name in names:
                    name = f"Overpaint {i}"
                    i += 1
                layer = self.layer(name, mask=mask)
            for paths, colors, widths, fine in plan(
                pixels,
                support,
                sizes,
                budget,
                seed,
                direction,
                variation,
                painted=lambda: self.read((x, y, r, b), layer=layer),
                threshold=threshold,
                focus=local_focus,
            ):
                paths[:, :, :2] += (x, y)
                with self.selection(focus) if fine else nullcontext():
                    ids.extend(
                        self.strokes(
                            paths,
                            colors,
                            widths,
                            brush=tip,
                            layer=layer,
                            seed=(seed + len(ids)) % 2**32,
                        )
                    )
        return ids

    def _baseline(self, before):
        """Resolve an explicit revision or a separately opened, committed painting."""
        if isinstance(before, Canvas):
            before._idle()
            if before.size != self.size:
                raise ValueError("canvas sizes differ")
            return before, before.version
        return self, before

    def brush_usage(self):
        """Top six stroke settings in this revision, with one sample ID per setting.
        Includes hidden layers. Ignore opacity; count custom settings without guessing a preset."""
        from heapq import nlargest
        from operator import itemgetter

        from .brush import brush_key, preset_lookup

        self._idle()
        groups = {}
        # This revision owns every recipe for the duration of the scan. Resolve
        # repeated objects cheaply, but group by settings even across cache misses.
        recent = {}
        previous = object()
        for layer in self.layers():
            if layer["group"] or not layer["count"]:
                continue
            for block in self._node(layer["id"]).blocks:
                for mark in block:
                    if mark.kind != "stroke":
                        continue
                    recipe = mark.recipe
                    if recipe is not previous:
                        previous = recipe
                        row = recent.get(id(recipe))
                        if row is None:
                            if len(recent) >= PAGE_SIZE:
                                recent.clear()
                            row = groups.setdefault(brush_key(recipe), [mark, 0])
                            recent[id(recipe)] = row
                    row[1] += 1
        top = nlargest(6, groups.values(), key=itemgetter(1))
        if not top:
            return []
        names = preset_lookup(include_tips=any(mark.recipe.tip for mark, _ in top))
        return [
            {
                "preset": names.get(brush_key(mark.recipe)),
                "count": n,
                "id": mark.id,
                "shape": mark.recipe.shape,
            }
            for mark, n in top
        ]

    def find(
        self,
        box=None,
        *,
        layers=None,
        kind=None,
        color=None,
        hue=None,
        tolerance=None,
        size=None,
        opacity=None,
        shape=None,
        brush=None,
        visible=False,
        limit=12,
        offset=0,
        since=None,
    ):
        """Compact editable strokes and polygons, topmost first. Print results, edit q.ids.
        Set kind='shade' or 'gradient' to search by start point and first color instead.
        size/opacity are inclusive [min,max]. color matches source RGB (tolerance 0 by default).
        Alternatively hue="red" matches ±15° by default, excluding RGB spreads below 12.
        visible replays just this page. Follow q.next even on an empty page. brush matches a preset
        except for opacity. shape accepts a tip shape or 'polygon' as shown in rows.
        since=revision or another canvas returns new or modified marks at current bounds."""
        self._check_owner()
        other, version = self._baseline(since)
        return find_marks(
            self,
            _box(box, self.size),
            layers,
            kind,
            color,
            tolerance,
            size,
            opacity,
            shape,
            brush,
            visible,
            limit,
            offset,
            None if since is None else other._history[version].state,
            hue=hue,
        )

    def restore_region(self, layer, revision, box=None):
        """Append old raw layer pixels (including transparency) in a box or active selection.

        Returns a removable raster ID, or None for an empty selection. The layer's current
        opacity, mask, blend and clipping still apply. Use restore_marks for editable paths.
        """
        self._check_owner()
        self._ordinary()
        if layer is None or (box is None and self._selection is None):
            raise ValueError("supply a paint layer and box or selection")
        target = self._target(layer)
        if target.alpha_lock:
            raise ValueError("unlock alpha before restoring transparency")
        prior = self._history[revision].state.nodes.get(target.id)
        if prior is None:
            raise ValueError("layer did not exist in that revision")
        x, y, r, b = _box(box, self.size)
        if self._selection is not None:
            mask = np.frombuffer(self._selection, "u1").reshape(self.size[::-1])
            bounds = _mask_bounds(mask[y:b, x:r])
            if bounds is None:
                return None
            l, t, u, v = bounds
            x, y, r, b = x + l, y + t, x + u, y + v
        data = pixels(self._renderer.layer(prior), (x, y, r, b), parallel=self._renderer.parallel)
        return self.write(data, (x, y), layer=target.id, replace=True)

    def follow_stroke(self, source, color, size=5, *, offset=0, span=(0, 1), **settings):
        """Paint along an existing stroke or polygon ID on the active or specified layer.
        Span uses fractions of arc length. Positive offset goes down on a rightward path.
        Returns a new independent stroke ID. Use brush and settings as in stroke()."""
        return self.stroke(
            parallel_path(self.inspect(source), offset, span), color, size, **settings
        )

    def try_brushes(
        self, path, color, size, brushes, *, box=None, max_side=256, layer=None, seed=0, book=None
    ):
        """Return a PIL comparison on the unmodified painting outside edit blocks.
        Up to six brush names or dicts with brush and settings. Supports impasto and
        relief_stroke too. For pinned pens from book.catalog(pens=True), supply book.
        Box crops observation only. Use canvas coordinates."""
        return brush_sheet(self, path, color, size, brushes, box, max_side, layer, seed, book)

    def preview_selection(self, q, box=None, *, indices=None, variants=(), max_side=384):
        """Compare the original, numbered geometry and up to four independent drafts.

        q is a current find() result. Choose 1..16 zero-based rows via indices (default
        all). Each variant is a dict of transform keywords, e.g. [{"translate": (4, 0)}].
        Numbers identify source paths, even if masked or covered. All panels share the
        same canvas box (default full canvas). Returns a detached Pillow RGBA image.
        """
        from .selection_preview import selection_sheet

        self._idle()
        return selection_sheet(self, q, _box(box, self.size), indices, variants, max_side)

    def focus(self, box, *, layers=None, shading=False):
        """Select fully enclosed stroke centerlines and polygons across editable layers.
        f.ids, f.groups, f.image(), d=f.trial((dx,dy)), f.image(d). Bounds exclude right/bottom.
        shading=True adds gradients with both handles inside. Their coverage may extend outside.
        f.nearby counts overlapping bounds excluded by containment, grouped by layer.
        """
        if box is None:
            raise ValueError("supply a focus box")
        return Focus(self, _box(box, self.size), layers, shading)

    def edit_report(self, before, *, box=None, tolerance=0, within=None):
        """Compare a revision or another canvas. within also counts changes outside a box."""
        self._check_owner()
        other, version = self._baseline(before)
        initial = other._history[version].state
        current = self._display_state()
        old, new = initial.nodes, current.nodes
        layers = []
        for key in sorted(old.keys() | new.keys()):
            a, b = old.get(key), new.get(key)
            if a is None or not a.matches(b):
                layers.append(
                    {
                        "id": key,
                        "name": (b if b is not None else a).name,
                        "marks_delta": (b.count if b else 0) - (a.count if a else 0),
                        "removed": b is None,
                    }
                )
        window = (
            _box(box, current.size) if box is not None and initial.size == current.size else None
        )
        pixels = other._snapshot(window, revision=version).changes(
            self._snapshot(window), box, tolerance=tolerance, within=within
        )
        result = {"layers": layers, "pixels": pixels}
        if [k for k in initial.roots if k in new] != [k for k in current.roots if k in old]:
            result["root_order_changed"] = True
        return result

    def checkpoint(self, project, preview=None, *, max_side=640, box=None, before=None):
        """Save committed work, then atomically publish a small PNG for visual review."""
        self._idle()
        path = Path(project)
        dest = Path(preview) if preview is not None else path.with_suffix(".preview.png")
        if (
            not is_project(path)
            or dest.suffix.lower() != ".png"
            or path.resolve() == dest.resolve()
        ):
            raise ValueError("use separate .photomind and .png paths")
        if type(max_side) is not int or not 1 <= max_side <= 8192:
            raise ValueError("max_side must be 1..8192")
        area = _box(box, self.size)
        extra = {} if before is None else {"changes": self.edit_report(before, box=area)}
        self.save(path)
        im = self.image(area, max_side=max_side)
        publish(dest, lambda file: im.save(file, format="PNG", compress_level=1), True)
        return {
            "revision": self.version,
            "box": area,
            "size": im.size,
            "preview": str(dest),
            **extra,
        }

    def review_layer(self, layer, box=None, *, max_side=384):
        """Return one strip: composite, isolated layer, composite with that layer hidden."""
        self._check_owner()
        key = self.layer_id(layer)
        if type(max_side) is not int or not 1 <= max_side <= 2048:
            raise ValueError("max_side must be 1..2048")
        area = _box(box, self.size)
        frame = self.image(area, max_side=max_side)
        w, h = frame.size
        sheet = Image.new("RGBA", (w * 3 + 8, h), "#28292d")
        sheet.paste(frame)
        sheet.paste(self.image(area, layer=key, max_side=max_side), (w + 4, 0))
        sheet.paste(self.image(area, without=[key], max_side=max_side), (2 * w + 8, 0))
        return sheet

    def recent_versions(self, limit=3, *, revision=None):
        """Committed IDs on this branch, oldest first, skipping target and tag changes."""
        self._check_owner()
        if type(limit) is not int or limit < 1:
            raise ValueError("limit must be positive")
        cur = self._history[self.version if revision is None else revision]
        versions = [cur.id]
        while cur.parent is not None and len(versions) < limit:
            parent = self._history[cur.parent]
            a, b = parent.state, cur.state
            if (
                a.size != b.size
                or a.roots != b.roots
                or a.nodes.keys() != b.nodes.keys()
                or any(not x.matches(b.nodes[k]) for k, x in a.nodes.items())
            ):
                versions.append(parent.id)
            cur = parent
        return versions[::-1]

    def _review_order(self):
        if not self._in_edit and self.version in self._choices.values():
            return [self._history[self.version].parent, *self._choices.values()]
        revisions = self.recent_versions(2 if self._in_edit else 3)
        if self._in_edit:
            revisions.append(None)
        return revisions

    def review_versions(self, revisions=None, *, box=None, max_side=320):
        """Compare two to six versions in order at the same crop. None means current."""
        if revisions is None:
            revisions = self._review_order()
        if isinstance(revisions, str) or not 2 <= len(revisions) <= 6:
            raise ValueError("choose 2 to 6 revisions")
        if type(max_side) is not int or not 1 <= max_side <= 2048:
            raise ValueError("max_side must be 1..2048")
        frames = []
        layout = []
        left = 0
        for v in revisions:
            area = _box(box, self._size_at(v))
            frame = self.image(area, revision=v, max_side=max_side)
            layout.append({"left": left, "frame": {"revision": v, "box": area, "size": frame.size}})
            frames.append(frame)
            left += frame.width + 4
        sheet = Image.new("RGBA", (left - 4, max(im.height for im in frames)), "#28292d")
        for im, entry in zip(frames, layout, strict=True):
            sheet.paste(im, (entry["left"], 0))
        sheet.info["panels"] = layout
        return sheet

    def review_changes(self, before=None, *, after=None, box=None, max_side=384, tolerance=0):
        """Return exact RGBA8 statistics and a before / after / peak channel delta strip."""
        if type(max_side) is not int or not 1 <= max_side <= 2048:
            raise ValueError("max_side must be 1..2048")
        if before is None:
            self._check_owner()
            if after is None and self._in_edit:
                before = self.version
            else:
                recent = self.recent_versions(2, revision=after)
                before = recent[0] if len(recent) > 1 else None
            if before is None:
                raise ValueError("no previous revision to compare")
        if box is not None and self._size_at(before) == self._size_at(after):
            # The SDK strip reports changes *inside* its explicit crop. An
            # Agent write guard has a different contract (see _edit_proof).
            area = _box(box, self._size_at(after))
            a = self._snapshot(area, revision=before)
            b = self._snapshot(area, revision=after)
        else:
            a = self.snapshot(revision=before)
            b = self._updated_snapshot(a) if after is None else self.snapshot(revision=after)
        if a.size != b.size:
            return {"resized": [a.size, b.size], "count": None}, self.review_versions(
                [before, after], box=box, max_side=max_side
            )
        report = a.changes(b, box, tolerance=tolerance)
        area = _box(box, b.size)
        if box is None and report["bounds"]:
            x, y, r, bottom = report["bounds"]
            area = (
                max(0, x - 12),
                max(0, y - 12),
                min(b.size[0], r + 12),
                min(b.size[1], bottom + 12),
            )
        frame = a.image(area, max_side=max_side)
        w, h = frame.size
        sheet = Image.new("RGBA", (3 * w + 8, h), "#28292d")
        sheet.paste(frame, (0, 0))
        sheet.paste(b.image(area, max_side=max_side), (w + 4, 0))
        # Max-pool in strips so even isolated changed pixels survive downsampling.
        x, y, r, bottom = area
        heat = np.zeros((h, w), dtype="u1")
        starts = (np.arange(w) * (r - x) + w - 1) // w
        for j in range(y, bottom, 128):
            delta = a.diff(b, (x, j, r, min(j + 128, bottom))).max(axis=2)
            rows = (np.arange(len(delta)) + j - y) * h // (bottom - y)
            np.maximum.at(heat, rows, np.maximum.reduceat(delta, starts, axis=1))
        heat[heat <= tolerance] = 0
        sheet.paste(Image.fromarray(heat).convert("RGBA"), (2 * w + 8, 0))
        report.update(box=area, frame_size=frame.size, before=a.version, after=b.version)
        return report, sheet

    def silhouette(self, layer, *, only=None, revision=None):
        """Freeze the isolated layer's actual 8-bit alpha as a reusable selection."""
        key = self.layer_id(layer, revision=revision)
        return self.snapshot(layer=key, only=only, revision=revision).read()[:, :, 3].copy()

    def look(self, *boxes, size=384, grid=0, since=None, mode="color"):
        """Overview and up to four crops in canvas pixels. Modes: color, gray, values, mirror.

        since=revision or another canvas shows changed pixels and up to two details.
        Optionally supply your own boxes instead. Only the observation is transformed.
        """
        from .look import look

        return look(self, *boxes, size=size, grid=grid, since=since, mode=mode)

    def try_edit(self, paint, *, keep=None, box=None, size=384, label="Trial"):
        """Try a function or {name: function, ...} on independent drafts. Return a PIL image.

        A function shows before/after/difference. 2..4 named functions show the original
        and numbered choices in insertion order. keep saves the exact candidate(s) in a
        new .photomind for accept(path, choice=name). Reopen it with review_versions()
        to see the original and choices in order. Box only crops the view.
        """
        if isinstance(paint, dict):
            from .trials import compare

            self._idle()
            return compare(self, paint, box, size, keep, label)
        d = self.draft()
        d._selection = self._selection
        base = d.version
        with d.edit(label):
            paint(d)
        # An empty trial must show zero delta even if a prior revision changed pixels.
        _, image = d.review_changes(base, box=box, max_side=size)
        if keep is not None:
            d.save(keep)
        return image

    def accept(self, project, *, choice=None, label=None, replace=None):
        """Adopt a direct child. To switch after painting on top, pass replace=old_name.

        Switching checks every layer changed between the two choices. Later edits on
        those layers conflict. Unrelated edits and independent new top layers survive.
        """
        from .storage import load
        from .trials import select, switch

        self._idle()
        candidate = (
            project if isinstance(project, Canvas) else load(type(self), Path(project), reuse=self)
        )
        candidate._idle()
        base = self.version
        if replace is not None:
            title, adopted = switch(self, candidate, replace, choice)
            adopted.share_pages(self._state)
        else:
            change = select(self, candidate, choice)
            title, adopted = change.label, change.state.clone()
            if candidate._history[change.parent].state is not self._state:
                adopted.share_pages(self._state)
        with self.edit(title if label is None else label, base=base):
            self._state = adopted
            if replace is None:
                self._runs.extend(change.runs)
                self._timing.extend(change.timing)
        if (
            replace is None
            and candidate._history[base].state is self._history[base].state
            and change.state is candidate._state
            and self._state is adopted
        ):
            self._renderer.reuse(candidate._renderer, change.state, adopted)
        return self.version

    def _feedback(self, feedback, since=None, size=_FEEDBACK_SIZE):
        if feedback not in (None, "preview", "changes", "look") or (
            since is not None and feedback not in ("changes", "look")
        ):
            raise ValueError("use preview, changes or look; since requires changes or look")
        result = None
        if feedback == "preview":
            result = self.image(max_side=size)
        elif feedback == "changes":
            result = self.review_changes(since, max_side=size)[1]
        elif feedback == "look":
            result = self.look(
                size=size, since=since if since is not None else self._history[self.version].parent
            )
        return result

    def save(
        self, path=None, *, name=None, agent=None, feedback=None, since=None, size=_FEEDBACK_SIZE
    ):
        """Save a native project. Omit path to reuse its file or allocate a named project.
        With no path or feedback, return the chosen Path. Explicit paths still return None.
        Optional preview, changes or look returns a detached PIL image.
        A look compares with the parent by default, or shows the first canvas on its own."""
        self._idle()
        result = self._feedback(feedback, since, size)
        if path is None:
            if self._live_path in self._file_versions:
                super().save(self._live_path)
            else:
                from .projects import new_project

                self._live_agent = agent
                with new_project(name, agent) as destination:
                    super().save(destination)
            return self._live_path if feedback is None else result
        if name is not None or agent is not None:
            raise ValueError("choose an explicit path or a project name")
        super().save(path)
        return result

    def draft(self):
        """Try edits in a detached session, sharing immutable history and cached tiles.

        Viewers, file ownership, selections and autosave stay with the original canvas.
        The draft can be discarded, exported, or saved to a new project.
        """
        self._idle()
        renderer = self._renderer
        copy = type(self)(
            self.width,
            self.height,
            tile_size=renderer.size[2],
            parallel=renderer.parallel,
            cache_mb=renderer.budget / (1024**2),
        )
        copy._live_trial = True
        copy._live_source = self._live_source
        copy._live_path = self._live_path
        copy._head, copy._state = self._head, self._state
        copy._history = self._history.copy()
        copy._redo = self._redo.copy()
        copy._requests = self._requests.copy()
        copy._version_names = self._version_names.copy()
        copy._renderer.reuse(renderer, self._state, self._state)
        return copy

    def fork(self, revision=None):
        """Start an independent project at a version. Keep its history through that point."""
        key = self.version if revision is None else revision
        if key not in self._history:
            raise KeyError("unknown revision")
        result = self.draft()
        result._live_trial = False
        result._live_path = None
        result._head = key
        result._state = result._history[key].state
        result._redo.clear()
        # Retain earlier branches too. Restores can reference a non-ancestor.
        while next(reversed(result._history)) != key:
            result._history.popitem()
        result._requests = {k: v for k, v in self._requests.items() if v in result._history}
        result._version_names = {
            k: v for k, v in self._version_names.items() if k in result._history
        }
        return result

    def _observation(self, revision, without, source=None):
        self._check_owner()
        state = self._display_state() if revision is None else self._history[revision].state
        if without is None:
            return state, revision is not None or not self._in_edit
        excluded = set([without] if isinstance(without, str) else without)
        committed = not excluded and (revision is not None or not self._in_edit)
        if excluded:
            state = state.clone()
            for node in state.nodes.values():
                for i, block in enumerate(node.blocks):
                    matches = [
                        (j, page.lookup[k])
                        for j, page in enumerate(block.pages)
                        for k in excluded.intersection(page.lookup)
                    ]
                    if matches:
                        node.blocks[i] = block.modify(matches, lambda _: None)
                        excluded.difference_update(block[key].id for key in matches)
                        if not excluded:
                            break
                if not excluded:
                    break
            # A real mark ID always wins over a coincidentally identical layer name.
            for ref in excluded:
                try:
                    hidden = self.layer_id(ref, revision=revision)
                except ValueError:
                    raise KeyError(
                        f"unknown mark or ambiguous layer {ref!r}, supply its ID"
                    ) from None
                if source == hidden:
                    raise ValueError("cannot request a layer and omit it in the same observation")
                state.nodes[hidden].visible = False
        return state, committed

    def snapshot(self, *, layer=None, revision=None, without=None, only=None):
        """Observe a fixed state. Use only=ids to replay just those marks in layer order.

        `without` omits marks or hides layers/groups by ID or unique name for this read.
        Subsequent wet strokes, filters, masks and occlusion
        are evaluated normally. An omitted mark can have no effect on the final image.
        """
        return self._snapshot(None, layer, revision, without, only)

    def _updated_snapshot(self, before):
        """Reuse a full snapshot of an earlier committed state of this canvas."""
        self._check_owner()
        if not self._in_edit and before.size == self.size:
            prior = self._history[before.version].state
            surface = self._renderer.update_snapshot(before._surface, prior, self._state)
            if surface is not None:
                return Snapshot(surface, self.version, self.size, self._renderer.parallel)
        return self.snapshot()

    def _edit_proof(self, base, within, *, size=None, preserve=None):
        """Check a committed edit against the entire canvas, optionally returning its crop.

        A window is valid only when the renderer proves everything outside it
        unchanged. Partial snapshots stay private and never seed a full update.
        """
        self._idle()
        before = base if isinstance(base, Snapshot) else None
        old_size = before.size if before is not None else self._size_at(base)
        if old_size != self.size:
            view = self._view(within, size, windowed=True) if size is not None else None
            return {"resized": [old_size, self.size], "count": None}, view
        window = None
        if before is None:
            prior = self._history[base].state
            window = self._renderer.comparison_window(prior, self._state, within if size else None)
            before = self._snapshot(window, None, base)
        if preserve is not None:
            preserve(self)
        if window is None:
            after = self._updated_snapshot(before)
        else:
            after = self._snapshot(window)
        delta = before.changes(after, box=window, within=within)
        view = View(self, after, within, _view_size(within, size)) if size is not None else None
        return delta, view

    def _snapshot(self, window, layer=None, revision=None, without=None, only=None):
        # Only internal pixel reads may consume a windowed result. A public snapshot or
        # view can be sampled anywhere later, so it always retains all tiles.
        if only is not None and without is not None:
            raise ValueError("choose only or without")
        if layer is not None:
            layer = self.layer_id(layer, revision=revision)
        state, committed = self._observation(revision, without, layer)
        if only is not None:
            wanted = {only} if isinstance(only, str) else set(only)
            state, committed = state.clone(), False
            for node in state.nodes.values():
                keep = []
                for block in node.blocks:
                    for page in block.pages:
                        matched = wanted.intersection(page.lookup)
                        if matched:
                            keep.append(
                                page
                                if len(matched) == len(page.ops)
                                else Page(op for op in page.ops if op.id in matched)
                            )
                            wanted.difference_update(matched)
                node.blocks = [Block(tuple(keep))] if keep else []
            if wanted:
                raise KeyError(f"unknown operations {sorted(wanted)!r}")
        renderer = self._renderer.for_size(state.size)
        surface = renderer.draw(state, layer, committed=committed, window=window)
        return Snapshot(surface, revision or self.version, state.size, renderer.parallel)

    def view(self, box=None, *, size=None, layer=None, revision=None, without=None, only=None):
        """Observe a canvas box. Size is (width,height) or the desired longest side."""
        box = _box(box, self._size_at(revision))
        return self._view(box, size, layer, revision, without, only, windowed=False)

    def _view(
        self,
        box,
        size,
        layer=None,
        revision=None,
        without=None,
        only=None,
        *,
        windowed,
    ):
        dimensions = _view_size(box, size)
        snap = self._snapshot(box if windowed else None, layer, revision, without, only)
        return View(self, snap, box, dimensions)

    def read(self, box=None, *, linear=False, layer=None, revision=None, only=None, without=None):
        """Read RGBA pixels with the same filtering options as image() and sample()."""
        window = _box(box, self._size_at(revision)) if box is not None else None
        return self._snapshot(window, layer, revision, without, only).read(window, linear=linear)

    def sample(self, x, y, *, layer=None, revision=None, without=None, only=None):
        """Read one composited pixel, optionally omitting marks or sampling a past revision."""
        x, y = map(math.floor, point((x, y)))
        w, h = self._size_at(revision)
        if not (0 <= x < w and 0 <= y < h):
            raise ValueError("sample outside canvas")
        if only is not None:
            return self.snapshot(layer=layer, revision=revision, without=without, only=only).sample(
                x, y
            )
        if layer is not None:
            layer = self.layer_id(layer, revision=revision)
        state, committed = self._observation(revision, without, layer)
        single = self._renderer.for_size(state.size).draw(
            state, layer, point=(x, y), committed=committed
        )
        return tuple(single.sample(0, 0))

    def match_colors(self, reference, *, base=None, amount=1, layer=None, preview=False):
        """Align editable paint to a reference with the same composition.

        Preview measures the actual candidate without editing. Set amount=0
        for a measurement only. Optional layer restricts the marks to change.
        A change is accepted only when the rendered mean colour error falls.
        """
        from .match import propose

        if type(preview) is not bool:
            raise ValueError("preview must be a boolean")
        draft, report = propose(self, reference, base=base, amount=amount, layer=layer)
        if draft is not None and not preview:
            self.accept(draft)
        return dict(report, revision=self.version, preview=preview)

    def palette(self, box=None, *, count=6, layer=None, revision=None):
        """Up to count common RGB hex colors from visible pixels, ignoring transparent areas.

        Samples a regular grid of up to 384 points per axis. Quantizes to 16 bins per
        channel, ranks by total alpha and returns real samples closest to each bin mean.
        """
        box = _box(box, self._size_at(revision))
        return swatches(self._snapshot(box, layer, revision, None, None), box, count)

    def sample_many(self, points, *, layer=None, revision=None, without=None, only=None):
        """Sample a cluster of points without requiring a full canvas snapshot."""
        p = _sample_points(points, self._size_at(revision))
        box = None
        if len(p):
            x, y = p.min(axis=0).tolist()
            u, v = p.max(axis=0).tolist()
            box = (x, y, u + 1, v + 1)
        return self._snapshot(box, layer, revision, without, only)._sample(p)

    def probe(self, x, y, *, layer=None, limit=32, offset=0):
        """Test the displayed effect of omitting each spatial candidate, topmost first.

        layer limits the search, not the composite. A mark may influence another
        position indirectly through a later wet stroke or filter outside its bounds.
        """
        self._idle()
        if type(limit) is not int or limit < 1 or type(offset) is not int or offset < 0:
            raise ValueError("limit must be positive and offset nonnegative")
        x, y = map(math.floor, point((x, y)))
        current = self.sample(x, y)
        candidates = []
        layers = (
            [self.layer_id(layer)]
            if layer is not None
            else [n["id"] for n in self.layers() if not n["group"] and not n.get("adjustment")]
        )
        for key in reversed(layers):
            found = self.operations(key, box=(x, y, x + 1, y + 1))
            candidates.extend((key, op) for op in reversed(found))
        checked = []
        for key, op in candidates[offset : offset + limit]:
            color = self.sample(x, y, without=op["id"])
            checked.append(dict(op, layer=key, without_rgba=color, changed=color != current))
        end = offset + len(checked)
        return {
            "revision": self.version,
            "point": (x, y),
            "rgba": current,
            "candidates": len(candidates),
            "tested": checked,
            "next": end if end < len(candidates) else None,
        }

    def flood(self, x, y, color, *, layer=None, tolerance=0, source=None):
        """Fill one connected region. A supplied snapshot can come from an isolated layer.

        The mask is recorded at the time of the call, so changing the source cannot
        silently expand an earlier fill.
        """
        self._target(layer)
        if source is None:
            source = self.snapshot()
        if not isinstance(source, Snapshot) or source.size != self.size:
            raise ValueError("source must be a snapshot of the same size")
        mask = source.region(x, y, tolerance=tolerance, within=self._selection)
        bounds = _mask_bounds(mask)
        if bounds is None:
            raise ValueError("seed outside selection")
        l, t, r, b = bounds
        with self.selection(mask):
            return self.polygon([(l, t), (r, t), (r, b), (l, b)], color, layer=layer)

    def image(self, box=None, *, layer=None, revision=None, max_side=None, only=None, without=None):
        """Render a crop or full image. For overview, detail and editable paths use focus(box)."""
        window = _box(box, self._size_at(revision)) if box is not None else None
        return self._snapshot(window, layer, revision, without, only).image(
            window, max_side=max_side
        )

    def deliver(self, folder=None, *, revision=None, policy="strict", proof=False, psd_depth=None):
        """Write PSD, PNG and native history for the current revision to a new folder."""
        from .exporting import deliver

        self._idle()
        if revision is not None and revision != self.version:
            raise ConflictError("delivery requires the current revision")
        if folder is None:
            from .projects import export_path

            folder = export_path(self._live_path, bundle=True)
            result = deliver(self, folder, policy=policy, proof=proof, psd_depth=psd_depth)
            return {**result, "output": str(folder)}
        return deliver(self, folder, policy=policy, proof=proof, psd_depth=psd_depth)

    def export_info(
        self,
        format="png",
        *,
        revision=None,
        layer=None,
        policy="strict",
        background=None,
        proof=False,
        psd_depth=None,
        duration=None,
        speed=None,
        resolution=None,
        output_size=None,
    ):
        """List retained features, rasterization and any required layer merges before export."""
        from .exporting import preflight

        return preflight(
            self,
            format,
            revision,
            layer,
            policy,
            background,
            proof,
            psd_depth,
            duration=duration,
            speed=speed,
            resolution=resolution,
            output_size=output_size,
        )

    def export(
        self,
        path=None,
        *,
        format=None,
        revision=None,
        layer=None,
        policy="strict",
        background=None,
        quality=95,
        proof=False,
        psd_depth=None,
        overwrite=True,
        duration=None,
        speed=None,
        resolution=None,
        output_size=None,
    ):
        """Export an image, movie or new .photomind copy with all history.

        Project copies use v1 unless policy="compact" selects v2. Copies never replace files.
        For MP4 choose speed or duration. output_size resamples a flat image.
        """
        from .exporting import export

        automatic = path is None
        if automatic:
            from .projects import export_path

            path = export_path(self._live_path, format)
            overwrite = False
        elif format is not None:
            raise ValueError("specify an output file or format, not both")
        result = export(
            self,
            path,
            revision=revision,
            layer=layer,
            policy=policy,
            background=background,
            quality=quality,
            proof=proof,
            psd_depth=psd_depth,
            overwrite=overwrite,
            duration=duration,
            speed=speed,
            resolution=resolution,
            output_size=output_size,
        )
        return {**result, "output": str(path)} if automatic else result

    def summary(self, *, brief=False):
        """A brief summary keeps layer IDs and overrides, omitting counts and default flags."""
        if brief:
            return self._state.brief(self.version)
        return self._state.summary(
            self.version, self._history, self._redo, self._version_names, self._choices
        )

    def clear_cache(self):
        self._renderer.clear()

    def render_stats(self, *, reset=False):
        result = dict(self._renderer.stats, cached_bytes=self._renderer.cached_bytes)
        if reset:
            self._renderer.reset_stats()
        return result
