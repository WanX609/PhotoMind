"""Agent-facing drawing operations. Nothing in the replay path executes a user script."""

from __future__ import annotations

import itertools
import math
from collections import defaultdict
from collections.abc import Iterable, Iterator
from contextlib import contextmanager, nullcontext
from dataclasses import replace

import numpy as np
from PIL import Image, ImageFilter

from ._native import Surface
from .brush import Brush
from .document import Document, mask_bytes
from .geometry import cubic, ellipse, transform
from .geometry import path as sample_path
from .mesh import Mesh
from .model import Op, point, rect, stroke_array, stroke_op, uid
from .model import color as rgba
from .tones import map_stops, map_tip, tint_transform


class _Inspection(dict):
    """Compare the reported fields as values while keeping NumPy point indexing."""

    def __eq__(self, other):
        if not isinstance(other, dict):
            return NotImplemented
        return self.keys() == other.keys() and all(
            np.array_equal(v, other[k]) if k == "points" else v == other[k] for k, v in self.items()
        )

    def __ne__(self, other):
        equal = self.__eq__(other)
        return NotImplemented if equal is NotImplemented else not equal


def _box(box, size):
    if box is None:
        return (0, 0, *size)
    if len(box) != 4 or not all(isinstance(v, (int, np.integer)) for v in box):
        raise ValueError("box must be (left, top, right, bottom) in integer pixels")
    x, y, r, b = map(int, box)
    if not (0 <= x < r <= size[0] and 0 <= y < b <= size[1]):
        raise ValueError("empty or out-of-canvas box")
    return x, y, r, b


def _coordinates(path):
    """Resolve a single absolute contour without copying the usual array input."""
    return sample_path(path) if isinstance(path, str) else path


def _vertices(path):
    vertices = tuple(map(point, _coordinates(path)))
    if len(vertices) < 3:
        raise ValueError("a polygon needs at least three vertices")
    return vertices


def _with_channels(path, old):
    xy = np.asarray(path, dtype="<f4")
    if xy.ndim != 2 or xy.shape[1] != 2 or not 1 <= len(xy) <= 1_000_000:
        raise ValueError("preserve_channels requires 1..1,000,000 XY pairs")
    if len(xy) == len(old):
        old[:, :2] = xy
        return old
    source = np.arange(len(old))
    target = np.linspace(0, len(old) - 1, len(xy))
    return np.column_stack((xy, *(np.interp(target, source, ch) for ch in old[:, 2:].T)))


def _palette(stops):
    if isinstance(stops, str) or not 2 <= len(stops) <= 256:
        raise ValueError("provide 2 to 256 colors or (position,color) pairs")
    explicit = not isinstance(stops[0], str) and len(stops[0]) == 2
    pairs = stops if explicit else [(i / (len(stops) - 1), c) for i, c in enumerate(stops)]
    result = tuple((float(np.float32(t)), rgba(c)) for t, c in pairs)
    if (
        result[0][0] != 0
        or result[-1][0] != 1
        or not all(a[0] < b[0] for a, b in itertools.pairwise(result))
    ):
        raise ValueError("stops must increase strictly from 0 to 1")
    return result


def _brush(value, settings):
    if isinstance(value, str):
        return Brush.preset(value, **settings)
    if isinstance(value, Brush):
        return value.with_settings(**settings)
    raise TypeError("brush must be a Brush or preset name")


def _move_raster(mark, move):
    """Keep three source-frame corners. Repeated transforms preserve original pixels."""
    (x, y), (w, h), flag, *frame = mark.args
    corners = [(x, y), *(frame or [(x + w, y), (x, y + h)])]

    def snap(v):
        return round(v) if abs(round(v) - v) < 1e-9 else v

    a, b, d = [point((snap(px), snap(py))) for px, py in move(corners)]
    ux, uy = b[0] - a[0], b[1] - a[1]
    vx, vy = d[0] - a[0], d[1] - a[1]
    if abs(ux * vy - uy * vx) < 1e-9:
        raise ValueError("raster transform is singular")
    if (ux, uy, vx, vy) == (w, 0, 0, h) and all(v.is_integer() for v in a):
        x, y = map(int, a)
        return replace(mark, args=((x, y), (w, h), flag), bbox=(x, y, x + w, y + h))
    end = point((b[0] + vx, b[1] + vy))
    return replace(mark, args=(a, (w, h), flag, b, d), bbox=rect((a, b, d, end)))


def _warp_selection(mask, size, translate, scale, angle, origin):
    """Map output pixel centres back to the saved canvas mask, outside is transparent."""
    tx, ty = translate
    sx, sy = scale
    ox, oy = origin
    if sx == 0 or sy == 0:
        raise ValueError("selection transform is singular")
    if sx == sy == 1 and angle % 360 == 0 and tx.is_integer() and ty.is_integer():
        if not tx and not ty:
            return mask
        dx, dy = int(tx), int(ty)
        w, h = size
        dest = np.zeros((h, w), dtype="u1")
        if abs(dx) < w and abs(dy) < h:
            x, y = max(0, dx), max(0, dy)
            r, b = min(w, w + dx), min(h, h + dy)
            dest[y:b, x:r] = np.frombuffer(mask, "u1").reshape(h, w)[
                y - dy : b - dy, x - dx : r - dx
            ]
        return dest.tobytes()
    theta = math.radians(math.fmod(angle, 360))
    cos, sin = math.cos(theta), math.sin(theta)
    if angle % 90 == 0:
        cos, sin = round(cos), round(sin)
    a, b, d, e = cos / sx, sin / sx, -sin / sy, cos / sy
    inverse = (a, b, ox - a * (ox + tx) - b * (oy + ty), d, e, oy - d * (ox + tx) - e * (oy + ty))
    if not all(map(math.isfinite, inverse)):
        raise ValueError("invalid selection transform")
    return (
        Image.frombytes("L", size, mask)
        .transform(
            size, Image.Transform.AFFINE, inverse, resample=Image.Resampling.BILINEAR, fillcolor=0
        )
        .tobytes()
    )


def _rail(points):
    """Parameterize an open boundary by normalized arc length."""
    xy = np.array([point(p) for p in _coordinates(points)])
    if len(xy) < 2:
        raise ValueError("each rail needs two distinct points")
    lengths = np.linalg.norm(np.diff(xy, axis=0), axis=1)
    xy = xy[np.r_[True, lengths > 0]]
    if len(xy) < 2 or np.array_equal(xy[0], xy[-1]):
        raise ValueError("use open rails with distinct endpoints")
    arc = np.r_[0.0, lengths[lengths > 0].cumsum()]
    return xy, arc / arc[-1]


def _push_points(samples, center, delta, radius):
    """Insert samples only where a segment intersects the deformation disk."""
    pts = np.asarray(samples, dtype=float)
    offset = pts[:, :2] - center
    seg = np.diff(offset, axis=0)
    length2 = (seg**2).sum(axis=1)
    nearest = np.clip(-(seg * offset[:-1]).sum(axis=1) / np.maximum(length2, 1e-30), 0, 1)
    hit = ((offset[:-1] + nearest[:, None] * seg) ** 2).sum(axis=1) < radius**2
    if not hit.any() and not (np.sum(offset**2, axis=1) < radius**2).any():
        return None
    # Bound added samples even for a line whose endpoints lie far outside the brush.
    indices = np.flatnonzero(hit & (length2 > (radius / 10) ** 2))
    if len(pts) + len(indices) * 21 > 1_000_000:
        raise ValueError("too many path samples after push")
    if len(indices):
        fraction = nearest[indices, None] + np.arange(-10, 11) * (radius / 10) / np.sqrt(
            length2[indices, None]
        )
        idx, col = np.nonzero((fraction > 1e-8) & (fraction < 1 - 1e-8))
        knots = np.sort(np.r_[np.arange(len(pts)), indices[idx] + fraction[idx, col]])
        pts = np.stack([np.interp(knots, np.arange(len(pts)), ch) for ch in pts.T], axis=1)
        offset = pts[:, :2] - center
    else:
        pts = pts.copy()
    weight = np.maximum(0, 1 - (offset**2).sum(axis=1) / radius**2) ** 2
    pts[:, :2] += weight[:, None] * delta
    return pts


def _push_mask(mask, size, center, delta, radius):
    """Invert the radial displacement along the drag vector, then sample bilinearly."""
    w, h = size
    x, y = np.maximum(0, np.floor(center - radius).astype(int))
    r, b = np.minimum(size, np.ceil(center + radius).astype(int))
    if x >= r or y >= b:
        return mask
    src = np.frombuffer(mask, "u1").reshape(h, w)
    dst = src.copy()
    for top in range(y, b, 64):
        yy, xx = np.mgrid[top : min(top + 64, b), x:r]
        dx, dy = xx + 0.5 - center[0], yy + 0.5 - center[1]
        low, high = np.zeros_like(dx), np.ones_like(dx)
        for _ in range(23):
            mid = (low + high) * 0.5
            dist = (dx - mid * delta[0]) ** 2 + (dy - mid * delta[1]) ** 2
            above = mid > np.maximum(0, 1 - dist / radius**2) ** 2
            high[above] = mid[above]
            low[~above] = mid[~above]
        sx, sy = xx - low * delta[0], yy - low * delta[1]
        ix, iy = np.floor(sx).astype(int), np.floor(sy).astype(int)
        fx, fy = sx - ix, sy - iy
        result = np.zeros_like(dx)
        for i, wx in enumerate([1 - fx, fx]):
            for j, wy in enumerate([1 - fy, fy]):
                valid = (ix + i >= 0) & (ix + i < w) & (iy + j >= 0) & (iy + j < h)
                result[valid] += (wx * wy)[valid] * src[iy[valid] + j, ix[valid] + i]
        dst[top : top + len(yy), x:r] = np.rint(result).astype("u1")
    return dst.tobytes()


class Drawing(Document):
    _paint_transform = None

    @contextmanager
    def _pigments(self, transform):
        previous = self._paint_transform
        self._paint_transform = transform
        try:
            yield
        finally:
            self._paint_transform = previous

    @contextmanager
    def reference_palette(self, reference, *, amount=1):
        """Gently guide new pigments toward similar colors in an allowed reference.

        The image can have any framing. Only the distribution of colors matters.
        The scope adds no history. Combine it with edit or batch as usual for undo.
        Outside the scope, new paint again uses the exact colors you supply.
        """
        from .match import reference_palette

        self._check_owner()
        with self._pigments(reference_palette(reference, amount)):
            yield self

    def _inks(self, target, brush):
        # Choose pigments before packing paths or generating impasto ridges.
        # Copies, edits to existing marks and restored history stay literal.
        tint = self._paint_transform
        if tint is None or target.mode == "erase" or brush.mode == "erase":
            return brush, None
        return map_tip(brush, tint), tint

    def stroke(
        self,
        path,
        color="#222222",
        size=10,
        *,
        brush="round",
        layer=None,
        seed=0,
        pressure=None,
        time=None,
        tilt=None,
        rotation=None,
        **settings,
    ) -> str:
        """Append one path in canvas pixels. Return its persistent ID.

        Use an absolute M/L/Q/C/Z path, pairs, x/y/pressure triples, or seven columns
        including seconds, tilt X/Y and rotation in degrees. Keyword inputs override
        columns. A single point stamps a tip.
        """
        target = self._target(layer)
        tip, tint = self._inks(target, _brush(brush, settings))
        ink = rgba(color)
        op = stroke_op(
            _coordinates(path),
            brush=tip,
            color_value=tint(ink) if tint else ink,
            size=size,
            seed=seed,
            pressure=pressure,
            time=time,
            tilt=tilt,
            rotation=rotation,
            lock=target.alpha_lock,
            selection=self._selection,
        )
        return self._add(target.id, [op], "Stroke")[0]

    def strokes(
        self, paths, colors="#222222", sizes=10, *, brush="round", layer=None, seed=0, **settings
    ) -> list[str]:
        """Batch equally long paths from a NumPy array. Use a batch context for ragged paths."""
        target = self._target(layer)
        tip, tint = self._inks(target, _brush(brush, settings))
        ops = stroke_array(
            paths, tip, sizes, colors, seed, target.alpha_lock, self._selection, tint=tint
        )
        return self._add(target.id, ops, "Draw strokes")

    def bezier(self, p0, p1, p2, p3, *, steps=32, **kwargs):
        """Stroke a sampled cubic. The resulting path retains its individual samples."""
        return self.stroke(cubic(p0, p1, p2, p3, steps=steps), **kwargs)

    def erase(self, path, size=10, **kwargs):
        return self.stroke(path, size=size, mode="erase", **kwargs)

    def _shape(self, kind, box, args, layer, data=b""):
        node = self._target(layer)
        if (
            self._paint_transform is not None
            and node.mode != "erase"
            and kind in ("polygon", "shade", "gradient")
        ):
            args = map_stops(kind, args, self._paint_transform)
        op = Op(uid(), kind, box, args, data, lock=node.alpha_lock, selection=self._selection)
        return self._add(node.id, [op], kind.title())[0]

    def gradient(self, start, end, color1, color2, *, layer=None, radial=False, box=None):
        """Endpoints control color, not coverage. Optional box clips to [left,top,right,bottom)
        inside the current selection. Defaults to the entire selection or layer."""
        a, b = point(start), point(end)
        if a == b:
            raise ValueError("gradient endpoints must differ")
        args = (a, b, rgba(color1), rgba(color2), bool(radial))
        if box is None:
            return self._shape("gradient", self._renderer.full, args, layer)
        with self.selection(_box(box, self.size)):
            return self._shape("gradient", self._renderer.full, args, layer)

    def shade(
        self,
        start,
        end,
        stops,
        *,
        inside=None,
        box=None,
        layer=None,
        radial=False,
        aspect=1,
        grain=0,
        seed=0,
        smooth=False,
    ):
        """One editable multi-stop gradient. inside freezes a layer or mark's alpha and
        defaults to painting on its layer. Box further clips to [left,top,right,bottom).
        Radial aspect is perpendicular / axial radius."""
        a, b = point(start), point(end)
        if np.array_equal(np.float32(a), np.float32(b)):
            raise ValueError("shade endpoints must differ")
        if (
            not 0.01 <= aspect <= 100
            or not 0 <= grain <= 1
            or type(seed) is not int
            or not 0 <= seed < 2**32
        ):
            raise ValueError("invalid aspect, grain or seed")
        if not radial and aspect != 1:
            raise ValueError("aspect requires radial=True")
        args = (a, b, _palette(stops), bool(radial), float(aspect), float(grain), seed)
        if smooth:
            args += (True,)
        if layer is not None:
            layer = self.layer_id(layer)
        with self.selection(_box(box, self.size)) if box is not None else nullcontext():
            if inside is None:
                return self._shape("shade", self._renderer.full, args, layer)
            key, mask = self._inside_mask(inside)
            with self.selection(mask):
                return self._shape("shade", self._renderer.full, args, layer or key)

    def _inside_mask(self, inside):
        if not isinstance(inside, str):
            raise TypeError("inside needs a mark ID, layer ID or unique layer name")
        # A batch can shade a mark it just created, before it has a committed block.
        state = self._display_state()
        key = next(
            (
                n.id
                for n in state.nodes.values()
                for block in n.blocks
                for page in block.pages
                if inside in page.lookup
            ),
            None,
        )
        if key is None:
            key = self.layer_id(inside)
            mask = self.silhouette(key)
        else:
            mask = self.silhouette(key, only=inside)
        if not mask.any():
            raise ValueError("empty silhouette")
        return key, mask

    @contextmanager
    def inside(self, source, *, layer=None, feather=0):
        """Paint through a frozen layer or mark silhouette, restoring the prior target on exit.
        An optional inward feather preserves zero coverage outside the silhouette."""
        self._ordinary()
        if not 0 <= feather <= 256:
            raise ValueError("feather must be in [0,256]")
        key, mask = self._inside_mask(source)
        target = self._target(key if layer is None else layer)
        if feather:
            support = Image.fromarray(mask).point([0] + [255] * 255)
            blur = np.asarray(support.filter(ImageFilter.GaussianBlur(feather)))
            # Keep the blurred contour entirely on the inside, including antialiased edges.
            weight = np.maximum(blur.astype("i2") * 2 - 255, 0).astype("u2")
            mask = ((mask * weight + 127) // 255).astype("u1")
            if not mask.any():
                raise ValueError("feather removed the silhouette, decrease the radius")
        previous = self.active
        with self._change("Paint inside " + target.name), self.selection(mask):
            self._state.active = target.id
            try:
                yield self
            finally:
                if previous in self._state.nodes:
                    self._state.active = previous

    def tint(self, ids, color, *, amount=1):
        """Tint strokes, polygons and gradients in place, preserving source luma and alpha.

        Mix black, the target color and white to retain each input gray level.
        Use amount=0..1 for a partial tint, update for one flat color.
        """
        self._modify(ids, tint_transform(color, amount), "Tint marks")

    def recolor(self, ids, stops=None, *, smooth=None):
        """Replace gradient colors in place, preserving selection, geometry and stacking."""
        if stops is None and smooth is None:
            raise ValueError("supply stops or smooth")
        palette = _palette(stops) if stops is not None else None

        def change(op):
            if op.kind == "gradient":
                args = (*op.args[:2], _palette(op.args[2:4]), op.args[4], 1.0, 0.0, 0)
            elif op.kind == "shade":
                args = op.args
            else:
                raise TypeError("recolor requires a shade or gradient")
            use_smooth = (len(args) > 7 and args[7]) if smooth is None else smooth
            args = (*args[:2], palette or args[2], *args[3:7])
            return replace(op, kind="shade", args=args + ((True,) if use_smooth else ()))

        self._modify(ids, change, "Recolor shading")

    def fill(self, color, *, layer=None):
        return self.gradient((0, 0), (1, 0), color, color, layer=layer)

    def polygon(self, path, color, *, opacity=1, layer=None):
        """Fill a contour. Opacity multiplies the supplied color's alpha."""
        vertices = _vertices(path)
        if (
            not isinstance(opacity, (int, float, np.integer, np.floating))
            or isinstance(opacity, bool)
            or not 0 <= opacity <= 1
        ):
            raise ValueError("opacity must be a number in 0..1")
        r, g, b, a = rgba(color)
        ink = (r, g, b, math.floor(a * float(opacity) + 0.5))
        return self._shape("polygon", rect(vertices, 1), (vertices, ink), layer)

    def ellipse(self, cx, cy, rx, ry, color, *, steps=96, opacity=1, layer=None):
        return self.polygon(ellipse(cx, cy, rx, ry, steps), color, opacity=opacity, layer=layer)

    def write(self, pixels, xy=(0, 0), *, layer=None, replace=False):
        """Paste straight sRGB uint8 data. replace=True also overwrites transparent pixels."""
        if not isinstance(pixels, Image.Image):
            pixels = np.asarray(pixels)
            if pixels.dtype != np.uint8 or pixels.ndim != 3 or pixels.shape[2] not in (3, 4):
                raise ValueError("expected H x W x 3/4 uint8 pixels")
            pixels = Image.fromarray(pixels)
        x, y = map(math.floor, point(xy))
        w, h = pixels.size
        if not (1 <= w <= 32768 and 1 <= h <= 32768 and w * h <= 134217728):
            raise ValueError("invalid paste size")
        if pixels.info.get("icc_profile"):
            from .profiles import display_rgba

            pixels = display_rgba(pixels)
        return self._shape(
            "raster",
            (x, y, x + w, y + h),
            ((x, y), (w, h), bool(replace)),
            layer,
            pixels.convert("RGBA").tobytes(),
        )

    def paste(self, image, xy=(0, 0), *, layer=None):
        return self.write(image, xy, layer=layer)

    def copy(self, box=None, *, layer=None):
        return self.read(box, layer=layer).copy()

    def ribbon(
        self,
        path,
        width,
        colors,
        *,
        count=9,
        brush="silk",
        inside=None,
        layer=None,
        seed=0,
        irregularity=0.25,
        **settings,
    ):
        """Lay tapered strokes along a spine. Widths span the full bundle at equal arc intervals.
        Palette runs across the path, from top to bottom on a left-to-right stroke."""
        spine, knots = _rail(path)
        widths = np.atleast_1d(np.asarray(width, dtype=float))
        if (
            widths.ndim != 1
            or not 1 <= len(widths) <= 256
            or not ((widths >= 0) & (widths <= 4096)).all()
            or not widths.any()
        ):
            raise ValueError("provide 1..256 widths from 0 to 4096 with a positive maximum")
        if type(count) is not int or not 1 <= count <= 256 or not 0 <= irregularity <= 1:
            raise ValueError("count must be 1..256, irregularity 0..1")
        if isinstance(colors, str):
            colors = [colors]
        if not 1 <= len(colors) <= 256:
            raise ValueError("provide 1..256 colors")
        palette = np.array([rgba(c) for c in colors], dtype=float)
        length = np.linalg.norm(np.diff(spine, axis=0), axis=1).sum()
        n = max(33, len(widths) * 2, len(spine), math.ceil(length / 3))
        if n * count > 500000:
            raise ValueError("too many ribbon samples")
        t = np.linspace(0, 1, n)
        xy = np.stack([np.interp(t, knots, c) for c in spine.T], axis=1)
        normal = np.gradient(xy, axis=0)[:, ::-1] * [-1, 1]
        normal /= np.maximum(1e-10, np.linalg.norm(normal, axis=1)[:, None])
        w = np.interp(t, np.linspace(0, 1, len(widths)), widths)
        rng = np.random.default_rng(seed)
        lanes = (np.arange(count) + 0.5) / count
        phase = rng.uniform(0, 2 * np.pi, (count, 1))
        offset = (lanes[:, None] - 0.5) + irregularity / count * np.sin(phase + t * np.pi * 1.5)
        paths = np.empty((count, n, 3))
        paths[:, :, :2] = xy + (offset * w)[:, :, None] * normal
        paths[:, :, 2] = w / widths.max() * (1 - irregularity * 0.4 * rng.random((count, 1)))
        stops = np.linspace(0, 1, len(palette))
        u = np.linspace(0, 1, count) if count > 1 else [0.5]
        shades = np.rint(np.stack([np.interp(u, stops, c) for c in palette.T], axis=1)).astype("u1")
        diameter = min(4096, max(0.1, widths.max() * 2.45 / count))
        settings.setdefault("pressure_size", 1.0)

        def paint(target):
            return self.strokes(
                paths, shades, diameter, brush=brush, layer=target, seed=seed, **settings
            )

        if inside is None:
            return paint(layer)
        key, mask = self._inside_mask(inside)
        with self.selection(mask):
            return paint(layer or key)

    def impasto(
        self,
        path,
        color,
        size=32,
        *,
        secondary=None,
        relief=0.65,
        ridges=4,
        layer=None,
        seed=0,
        **settings,
    ) -> list[str]:
        """Drag loaded oil along an open XY or SVG path. Return the body ID followed
        by editable shadow/highlight pairs. A second RGB color loads the opposite
        edge. Relief (0..1) controls painted contrast, not physical height.
        Brush settings customize the body. Opacity and mode also apply to the ridges.
        """
        spine, knots = _rail(path)
        size = float(size)
        if type(ridges) is not int or not 0 <= ridges <= 12 or not 0 <= relief <= 1:
            raise ValueError("ridges must be 0..12, relief 0..1")
        target = self._target(layer)
        body = Brush.preset("loaded_oil", secondary=secondary, **settings)
        body, tint = self._inks(target, body)
        base = rgba(color)
        if tint:
            base = tint(base)
        lock, mask = target.alpha_lock, self._selection
        ops = stroke_array(spine[None], body, size, base, seed, lock, mask)
        if not ridges or not relief:
            return self._add(target.id, ops, "Impasto")

        length = np.linalg.norm(np.diff(spine, axis=0), axis=1).sum()
        n = max(17, len(spine), math.ceil(length / 4))
        if n * ridges * 2 > 500000:
            raise ValueError("too many impasto samples")
        rng = np.random.default_rng(seed)
        # Stagger the ends so that the paint breaks up as the brush lifts.
        u = np.linspace(0, 1, n)
        start = rng.uniform(0, 0.12, (ridges, 1))
        end = rng.uniform(0.74, 1, (ridges, 1))
        t = start + (end - start) * u
        xy = np.stack([np.interp(t, knots, c) for c in spine.T], axis=2)
        normal = np.gradient(xy, axis=1)[:, :, ::-1] * [-1, 1]
        normal /= np.maximum(1e-10, np.linalg.norm(normal, axis=2, keepdims=True))
        width = size * body.aspect
        if body.taper:
            width *= np.sqrt(np.minimum(1, np.minimum(t, 1 - t) / body.taper))
        lanes = (np.arange(ridges) + rng.uniform(0.15, 0.85, ridges)) / ridges
        phase = rng.uniform(0, 2 * np.pi, (ridges, 1))
        bend = np.sin(phase + u * 6)
        offset = 0.88 * (lanes[:, None] - 0.5) + 0.018 * bend
        pressure = np.sqrt(np.sin(np.pi * u)) * (0.76 + 0.24 * np.cos(phase + u * 11))
        thickness = size * rng.uniform(0.055, 0.13, ridges) * min(1, 5 / ridges)
        paths = np.empty((ridges, 2, n, 3))
        shades = np.empty((ridges, 2, 4), dtype="u1")
        rgb = np.array(base[:3], dtype=float)
        if body.secondary:
            # Match the renderer's linear-light interpolation across the loaded tip.
            codes = np.arange(256)
            s = codes / 255
            linear = np.where(s <= 0.04045, s / 12.92, ((s + 0.055) / 1.055) ** 2.4)
            first, second = linear[[base[:3], body.secondary]]
            mix = (0.5 + 0.88 * (lanes[:, None] - 0.5)) * (1 - body.wet)
            rgb = np.interp(first + mix * (second - first), linear, codes)
        for i, (shift, value) in enumerate(((0.32, rgb * 0.44), (-0.28, rgb * 0.48 + 132))):
            distance = width * offset + shift * pressure * thickness[:, None]
            paths[:, i, :, :2] = xy + distance[:, :, None] * normal
            paths[:, i, :, 2] = pressure
            shades[:, i, :3] = np.rint(value)
            shades[:, i, 3] = base[3]
        edge = Brush(
            mode=body.mode,
            opacity=body.opacity * relief,
            hardness=0.56,
            pressure_flow=0.85,
            spacing=0.19,
            flow=0.46,
            grain=0.33,
            depletion=0.48,
        )
        sizes = np.maximum(0.1, thickness[:, None] * [1.25, 0.72])
        ops.extend(
            stroke_array(
                paths.reshape(-1, n, 3),
                edge,
                sizes.ravel(),
                shades.reshape(-1, 4),
                (seed + 1) & 0xFFFFFFFF,
                lock,
                mask,
            )
        )
        return self._add(target.id, ops, "Impasto")

    def relief_stroke(
        self,
        path,
        color,
        size=32,
        *,
        secondary=None,
        height=3.0,
        light=(-1, -1, 1),
        ridges=7,
        opacity=1.0,
        seed=0,
        layer=None,
    ) -> str:
        """Shade a local height field along an open XY or SVG path.

        Size and height are in pixels. Light points toward the source (right,
        down, toward viewer). Secondary loads the opposite edge. Returns a
        single transformable raster ID. Lighting is baked per stroke, so redraw
        to relight. Neighboring strokes do not share height.
        """
        from .relief import render_relief

        spine, _ = _rail(path)
        colors = rgba(color), rgba(color if secondary is None else secondary)
        if self._paint_transform is not None and self._target(layer).mode != "erase":
            colors = tuple(map(self._paint_transform, colors))
        pixels, origin = render_relief(
            spine, float(size), colors, float(height), light, ridges, float(opacity), seed
        )
        return self.write(pixels, origin, layer=layer)

    def broken_stroke(
        self,
        path,
        color,
        size=6,
        *,
        length=None,
        spread=None,
        brush="filbert",
        seed=0,
        layer=None,
        **settings,
    ):
        """Follow a contour in irregular pressure-tapered touches, returning individual IDs."""
        pts, knots = _rail(path)
        size = float(size)
        length = 4 * size if length is None else float(length)
        spread = size * 0.35 if spread is None else float(spread)
        if not 0.02 <= size <= 4096 or not 0.25 <= length <= 65536 or not 0 <= spread <= 4096:
            raise ValueError("invalid size, length or spread")
        arc = np.linalg.norm(np.diff(pts, axis=0), axis=1).sum()
        n = math.ceil(arc / length)
        if n > 16384:
            raise ValueError("too many touches, increase length")
        rng = np.random.default_rng(seed)
        edges = np.r_[0.0, rng.uniform(0.45, 1.55, n).cumsum()]
        edges /= edges[-1]
        u = np.linspace(0, 1, 7)
        t = edges[:-1, None] + np.diff(edges)[:, None] * (
            rng.uniform(0.01, 0.14, (n, 1)) + u * rng.uniform(0.48, 0.85, (n, 1))
        )
        normal = np.diff(pts, axis=0)[np.searchsorted(knots, t[:, 3]) - 1, ::-1] * [-1, 1]
        normal /= np.linalg.norm(normal, axis=1)[:, None]
        offset = rng.uniform(-spread, spread, (n, 1)) + rng.uniform(
            -0.25, 0.25, (n, 1)
        ) * size * np.sin(np.pi * u)
        paths = np.empty((n, len(u), 3))
        paths[:, :, :2] = (
            np.stack([np.interp(t, knots, col) for col in pts.T], axis=2)
            + normal[:, None, :] * offset[:, :, None]
        )
        paths[:, :, 2] = rng.uniform(0.65, 1, (n, 1)) * (0.1 + 0.9 * np.sin(np.pi * u))
        return self.strokes(
            paths,
            color,
            size * rng.uniform(0.55, 1, n),
            brush=brush,
            seed=seed,
            layer=layer,
            **settings,
        )

    def blend_edge(
        self,
        path,
        size=16,
        *,
        reach=None,
        pitch=None,
        strength=0.6,
        pickup=0.22,
        layer=None,
        seed=0,
    ):
        """Soften a seam with alternating short wet strokes across it on the same layer."""
        diameter = float(size)
        reach = diameter * 0.55 if reach is None else float(reach)
        pitch = diameter * 0.3 if pitch is None else float(pitch)
        if not 0.01 <= diameter <= 4096 or not 0 < reach <= 4096 or not 0.25 <= pitch <= 65536:
            raise ValueError("invalid size, reach or pitch")
        pts, knots = _rail(path)
        length = np.linalg.norm(np.diff(pts, axis=0), axis=1).sum()
        count = max(1, math.ceil(length / pitch))
        if count > 16384:
            raise ValueError("too many strokes, increase pitch")
        t = (np.arange(count) + 0.5) / count
        centers = np.stack([np.interp(t, knots, ch) for ch in pts.T], axis=1)
        tangent = np.diff(pts, axis=0)[np.searchsorted(knots, t) - 1]
        normals = tangent[:, ::-1] * [-1, 1]
        normals *= reach / np.linalg.norm(normals, axis=1)[:, None]
        normals[1::2] *= -1
        paths = np.stack([centers - normals, centers + normals], axis=1)
        return self.strokes(
            paths,
            "white",
            diameter,
            brush="blender",
            opacity=strength,
            pickup=pickup,
            layer=layer,
            seed=seed,
        )

    @staticmethod
    def _filter_args(kind, amount):
        if kind not in ("brightness", "saturation", "contrast", "sharpness", "blur"):
            raise ValueError("unknown filter")
        if not 0 <= float(amount) <= (256 if kind == "blur" else 10):
            raise ValueError("invalid filter amount")
        return kind, float(amount)

    def tune(self, ids, amount):
        """Change an existing adjustment in place, preserving its mask and later strokes."""

        def change(mark):
            if mark.kind != "filter":
                raise TypeError("tune expects filter IDs")
            return replace(mark, args=self._filter_args(mark.args[0], amount))

        if isinstance(ids, str) and ids in self._state.nodes:
            self._ordinary()
            node = self._node(ids, write=True)
            if node.adjustment is None:
                raise TypeError("tune expects an adjustment layer or filter IDs")
            effect = self._filter_args(node.adjustment[0], amount)
            with self._change("Tune adjustment"):
                self._node(ids).adjustment = effect
            return
        self._modify(ids, change, "Tune filters")

    def adjustment(self, name, kind, amount, *, parent=None, opacity=1, mask=None):
        """Add a live effect on the stack below, leaving the paint target unchanged."""
        effect = self._filter_args(kind, amount)
        return self._new_node(
            name, parent, False, {"opacity": opacity, "mask": mask}, effect=effect
        )

    def filter(self, kind, amount, *, layer=None):
        """Append a removable 8-bit display-space adjustment or blur to this layer."""
        args = self._filter_args(kind, amount)
        if self._target(layer).alpha_lock and kind == "blur":
            raise ValueError("unlock alpha before blurring")
        return self._shape("filter", self._renderer.full, args, layer)

    def lasso(self, path, *, feather=0):
        """Return a reusable 8-bit selection from a closed contour. Does not add a mark."""
        self._check_owner()
        vertices = tuple(map(point, _coordinates(path)))
        if len(vertices) < 3:
            raise ValueError("lasso needs at least three vertices")
        radius = float(feather)
        if not 0 <= radius <= 256:
            raise ValueError("feather must be in [0,256]")
        x, y, r, b = rect(vertices)
        x, y, r, b = max(x, 0), max(y, 0), min(r, self.width), min(b, self.height)
        mask = Image.new("L", self.size)
        if r > x and b > y:
            surface = Surface(*self._renderer.size)
            surface.fill_path(vertices, (255, 255, 255, 255), False)
            for top in range(y, b, 256):
                bottom = min(top + 256, b)
                data = surface.read((x, top, r, bottom), False, self._renderer.parallel)
                mask.paste(Image.frombytes("L", (r - x, bottom - top), data[3::4]), (x, top))
        if radius:
            mask = mask.filter(ImageFilter.GaussianBlur(radius))
        return np.asarray(mask)

    def brush_fill(
        self,
        path,
        color,
        size=24,
        *,
        brush="filbert",
        direction=0,
        pitch=None,
        end_color=None,
        feather=0,
        bend=0,
        layer=None,
        seed=0,
        **settings,
    ):
        """Paint parallel editable strokes through a lasso. Pitch is row spacing in pixels."""
        diameter = float(size)
        step = diameter * 0.38 if pitch is None else float(pitch)
        if not 0.01 <= diameter <= 4096 or not 0.25 <= step <= 65536:
            raise ValueError("invalid diameter or pitch")
        theta = math.radians(float(direction))
        if not math.isfinite(theta):
            raise ValueError("direction must be finite")
        mask = self.lasso(path, feather=feather)
        rows = np.flatnonzero(mask.any(axis=1))
        cols = np.flatnonzero(mask.any(axis=0))
        if not len(rows):
            return []
        along = np.array([math.cos(theta), math.sin(theta)])
        across = np.array([-along[1], along[0]])
        corners = np.array(
            [(x, y) for x in (cols[0], cols[-1] + 1) for y in (rows[0], rows[-1] + 1)]
        )
        u = corners @ along
        bend = float(bend)
        if not math.isfinite(bend) or abs(bend) > 65536:
            raise ValueError("invalid bend")
        # Bound the swept lanes in the brush frame. Tighten to the occupied pixels
        # rather than extending a diagonal row all the way to each empty corner.
        mid = (u.min() + u.max()) / 2
        half = np.ptp(u) / 2 + diameter
        low, high = math.inf, -math.inf
        for top in range(int(rows[0]), int(rows[-1]) + 1, 64):
            yy, xx = np.nonzero(mask[top : top + 64, cols[0] : cols[-1] + 1])
            if not len(xx):
                continue
            xx, yy = xx + cols[0] + 0.5, yy + top + 0.5
            rel = (xx * along[0] + yy * along[1] - mid) / half
            lane = xx * across[0] + yy * across[1] - bend * (1 - rel * rel)
            low, high = min(low, float(lane.min())), max(high, float(lane.max()))
        count = max(1, math.ceil((high - low + 1) / step))
        if count > 16384:
            raise ValueError("too many strokes, increase pitch")
        centers = (low + high) / 2 + (np.arange(count) - (count - 1) / 2) * step
        t = np.linspace(-1, 1, 17 if bend else 2)
        axis = mid + t * half
        paths = (centers[:, None] + bend * (1 - t * t))[:, :, None] * across + axis[
            None, :, None
        ] * along
        colors = rgba(color)
        if end_color is not None:
            colors = np.rint(np.linspace(colors, rgba(end_color), count)).astype("u1")
        with self.selection(mask):
            return self.strokes(
                paths, colors, diameter, brush=brush, layer=layer, seed=seed, **settings
            )

    def flow_fill(
        self,
        start,
        end,
        colors,
        size=24,
        *,
        pitch=None,
        brush="filbert",
        feather=0,
        layer=None,
        seed=0,
        **settings,
    ):
        """Paint from one open rail toward a second, following both curves.

        Supply two paths running in the same direction and a palette across the band.
        Each row is a separately editable stroke clipped to the joined outline.
        """
        a, u = _rail(start)
        b, v = _rail(end)
        if isinstance(colors, str) or not 1 <= len(colors) <= 256:
            raise ValueError("provide a list of 1 to 256 colors")
        palette = np.array([rgba(c) for c in colors], dtype=float)
        diameter = float(size)
        step = diameter * 0.38 if pitch is None else float(pitch)
        if not 0.01 <= diameter <= 4096 or not 0.25 <= step <= 65536:
            raise ValueError("invalid diameter or pitch")
        # The union keeps both rails' corners even when their point counts differ.
        t = np.union1d(u, v)

        def at(xy, knots):
            return np.stack([np.interp(t, knots, c) for c in xy.T], axis=1)

        first = at(a, u)
        delta = at(b, v) - first
        span = float(np.linalg.norm(delta, axis=1).max())
        count = max(1, math.ceil(span / step))
        if count > 16384 or count * len(t) > 1_000_000:
            raise ValueError("too many samples, increase pitch or simplify rails")
        mask = self.lasso(np.vstack([a, b[::-1]]), feather=feather)
        if not mask.any():
            return []
        rows = (np.arange(count) + 0.5) / count
        paths = first + rows[:, None, None] * delta
        stops = np.linspace(0, 1, len(palette))
        shades = np.stack([np.interp(rows, stops, c) for c in palette.T], axis=1)
        with self.selection(mask):
            return self.strokes(
                paths,
                np.rint(shades).astype("u1"),
                diameter,
                brush=brush,
                layer=layer,
                seed=seed,
                **settings,
            )

    @contextmanager
    def selection(self, mask):
        """Limit new marks to an 8-bit mask, L image or box (x0,y0,x1,y1)."""
        self._check_owner()
        previous, extent = self._selection, self.size
        if isinstance(mask, (tuple, list)) and len(mask) == 4 and all(np.isscalar(x) for x in mask):
            x, y, u, v = map(int, mask)
            if u <= x or v <= y:
                raise ValueError("empty selection")
            mask = Image.new("L", self.size)
            mask.paste(255, (x, y, u, v))
        current = mask_bytes(mask, self.size)
        if current is not None and previous is not None:
            current = (
                (
                    (
                        np.frombuffer(current, "u1").astype("u2") * np.frombuffer(previous, "u1")
                        + 127
                    )
                    // 255
                )
                .astype("u1")
                .tobytes()
            )
        self._selection = current
        try:
            yield self
        finally:
            self._selection = previous if extent == self.size else None

    def operations(self, layer=None, *, box=None, batch=None, limit=None, offset=0, details=False):
        """Query candidate bounds including brush padding. Use focus(box) for enclosed paths
        across layers, an omission preview and a detached transform trial."""
        if layer is not None:
            layer = self.layer_id(layer)
        node = self._node(layer, paint=True)
        if box is not None:
            x, y = point(box[:2])
            r, b = point(box[2:])
            if x >= r or y >= b:
                raise ValueError("empty operation query box")
            box = (math.floor(x), math.floor(y), math.ceil(r), math.ceil(b))
        if (
            type(offset) is not int
            or offset < 0
            or (limit is not None and (type(limit) is not int or limit < 0))
        ):
            raise ValueError("offset and limit must be nonnegative integers")
        result = []
        for block in node.blocks:
            if batch is not None and block.id != batch:
                continue
            ops = block if box is None else (op for page in block.pages for op in page.within(box))
            for op in ops:
                if offset > 0:
                    offset -= 1
                    continue
                if limit is not None and len(result) >= limit:
                    return result
                result.append({"id": op.id, "kind": op.kind, "batch": block.id, "bounds": op.bbox})
                if details:
                    result[-1].update(op.summary())
        return result

    def inspect(self, op_id):
        """Editable fields for one mark. Equality compares these fields, not hidden pixel data."""
        layer, i, j = self._locate(op_id)
        block = self._node(layer).blocks[i]
        op = block[j]
        item = _Inspection(layer=layer, batch=block.id, **op.info())
        item.update(op.summary(endpoints=False))
        if op.selection is not None:
            from .resizing import on_canvas

            mask = on_canvas(op, self.size, {}).selection
            item["selection_bounds"] = Image.frombytes("L", self.size, mask).getbbox()
        if "points" not in item:
            item["points"] = np.array(op.coordinates(), dtype=float).reshape(-1, 2)
        return item

    def _modify(self, ids, fn, label, *, detach=False, geometry=False):
        self._ordinary()
        if geometry:
            from .resizing import on_canvas

            original, frames = fn, {}

            def fn(mark):
                return original(on_canvas(mark, self.size, frames))

        ids = tuple(dict.fromkeys([ids] if isinstance(ids, str) else ids))
        if not ids:
            return
        grouped = defaultdict(list)
        for k, i, j in self._locations(ids).values():
            grouped[k, i].append(j)
        changes = []
        for (k, i), indices in grouped.items():
            block = self._node(k, write=True).blocks[i]
            changes.append((k, i, block.modify(indices, fn)))
        with self._change(label):
            if detach:
                removed = set(ids)
                for name, refs in self.tags().items():
                    if removed.intersection(refs):
                        remaining = tuple(key for key in refs if key not in removed)
                        if remaining:
                            self._state.tags[name] = remaining
                        else:
                            del self._state.tags[name]
            for k, i, new in changes:
                self._node(k).blocks[i] = new

    def restore_marks(self, ids, revision, *, remove_new=False):
        """Restore the recorded operations by ID, keeping current order, layers and tags.

        Each ID must still exist. IDs absent in the old revision are errors unless
        remove_new=True, which removes only those IDs and respects tag protections.
        This restores source marks, not the effects of their surroundings.
        """
        self._check_owner()
        self._ordinary()
        if type(remove_new) is not bool:
            raise TypeError("remove_new must be a boolean")
        keys = tuple(dict.fromkeys([ids] if isinstance(ids, str) else ids))
        if self._size_at(revision) != self.size:
            raise ValueError("restore the full revision before copying across canvas sizes")
        old = self._history[revision].state
        locations = self._locations(keys, state=old, missing=remove_new)
        saved = {
            key: old.nodes[layer].blocks[block][offset]
            for key, (layer, block, offset) in locations.items()
        }
        self._check_refs(set(keys).difference(saved))
        self._modify(keys, lambda mark: saved.get(mark.id), "Restore marks")

    def constrain(self, ids, mask):
        """Intersect existing mark selections with a mask without replacing the marks."""
        if mask is None:
            raise ValueError("supply a mask or box")
        cache = {}

        def intersect(mark):
            if mark.selection not in cache:
                if mark.selection is None:
                    cache[None] = self._selection
                else:
                    old = np.frombuffer(mark.selection, "u1").reshape(self.size[::-1])
                    with self.selection(old):
                        cache[mark.selection] = self._selection
            return replace(mark, selection=cache[mark.selection])

        with self.selection(mask):
            self._modify(ids, intersect, "Constrain marks", geometry=True)

    def update(
        self,
        ids,
        *,
        color=None,
        size=None,
        path=None,
        preserve_channels=False,
        brush=None,
        seed=None,
        pressure=None,
        time=None,
        tilt=None,
        rotation=None,
        **settings,
    ):
        """Edit strokes or polygon paths/colors in place. Paths accept absolute M/L/Q/C/Z.

        For XY stroke replacements, preserve_channels interpolates recorded dynamics
        by normalized sample index. Explicit pressure/time/tilt/rotation take precedence.
        """
        if type(preserve_channels) is not bool:
            raise TypeError("preserve_channels must be a boolean")
        if isinstance(path, str):
            path = sample_path(path)
        elif isinstance(path, Iterator):
            path = list(path)

        def change(mark):
            if (
                mark.kind == "polygon"
                and (color is not None or path is not None)
                and size is brush is seed is pressure is time is tilt is rotation is None
                and not preserve_channels
                and not settings
            ):
                vertices, fill = mark.args
                if path is not None:
                    vertices = _vertices(path)
                return replace(
                    mark,
                    args=(vertices, fill if color is None else rgba(color)),
                    bbox=mark.bbox if path is None else rect(vertices, 1),
                )
            if not mark.brush:
                raise TypeError("update expects strokes or polygon path/color edits")
            info = (replace(mark, frame=None) if mark.frame else mark).info()
            points = info["points"] if path is None else path
            if preserve_channels and path is not None:
                points = _with_channels(path, info["points"])
            updated = stroke_op(
                points,
                color_value=info["color"] if color is None else rgba(color),
                size=info["size"] if size is None else size,
                brush=_brush(mark.brush if brush is None else brush, settings),
                seed=info["seed"] if seed is None else seed,
                pressure=pressure,
                time=time,
                tilt=tilt,
                rotation=rotation,
                identity=mark.id,
                lock=mark.lock,
                selection=mark.selection,
            )

            if mark.frame:
                dx, dy = mark.frame[:2]
                l, t, r, b = updated.bbox
                return replace(updated, frame=mark.frame, bbox=(l + dx, t + dy, r + dx, b + dy))
            return updated

        self._modify(ids, change, "Edit marks", geometry=path is not None)

    def transform_layer(
        self, layer, *, ids=(), translate=(0, 0), scale=(1, 1), angle=0, origin=(0, 0)
    ):
        """Transform all marks on one paint layer and optional extra IDs. Layer masks stay fixed."""
        self._check_owner()
        self._ordinary()
        node = self._node(self.layer_id(layer), write=True, paint=True)
        marks = [op.id for block in node.blocks for op in block]
        marks.extend([ids] if isinstance(ids, str) else ids)
        self.transform(marks, translate=translate, scale=scale, angle=angle, origin=origin)

    def transform(
        self, ids, *, translate=(0, 0), scale=(1, 1), angle=0, origin=(0, 0), move_selection=True
    ):
        """Move geometry and saved selections together. Stroke diameter stays in canvas pixels."""
        if type(move_selection) is not bool:
            raise TypeError("move_selection must be a boolean")
        masks = {}

        def geometry(mark):
            def move(path):
                return transform(path, translate=translate, scale=scale, angle=angle, origin=origin)

            if mark.kind == "polygon":
                path = tuple(move(mark.args[0]))
                return replace(mark, args=(path, mark.args[1]), bbox=rect(path, 1))
            if mark.kind in ("gradient", "shade"):
                a, b = map(point, move(mark.args[:2]))
                if a == b:
                    raise ValueError("gradient endpoints coincide after transform")
                return replace(mark, args=(a, b, *mark.args[2:]))
            if mark.kind == "raster":
                return _move_raster(mark, move)
            if not mark.brush:
                raise TypeError("this operation has no transformable geometry")
            info = mark.info()
            pts = info["points"]
            pts[:, :2] = move(pts[:, :2])
            if not mark.brush.follow:
                pts[:, 6] += angle
            return stroke_op(
                pts,
                brush=mark.brush,
                color_value=info["color"],
                size=info["size"],
                seed=info["seed"],
                identity=mark.id,
                lock=mark.lock,
                selection=mark.selection,
            )

        def change(mark):
            moved = geometry(mark)
            mask = mark.selection
            if not move_selection or mask is None:
                return moved
            if mask not in masks:
                masks[mask] = _warp_selection(
                    mask,
                    self.size,
                    tuple(map(float, translate)),
                    tuple(map(float, scale)),
                    float(angle),
                    tuple(map(float, origin)),
                )
            return replace(moved, selection=masks[mask])

        self._modify(ids, change, "Transform marks", geometry=True)

    def push(self, ids, center, delta, radius):
        """Locally push editable paths and their saved masks. Diameter is unchanged."""
        center, delta = np.array(point(center)), np.array(point(delta))
        radius = float(radius)
        # Maximum slope of (1-r²)² is 8/(3 sqrt(3)). Keep the map one-to-one.
        if not 0.25 <= radius <= 32768 or not 0 < np.linalg.norm(delta) <= radius * 0.5:
            raise ValueError(
                "radius must be 0.25..32768, drag must be positive and at most half the radius"
            )
        self._deform(
            ids,
            lambda pts: _push_points(pts, center, delta, radius),
            lambda data, size: _push_mask(data, size, center, delta, radius),
            "Push paths",
        )

    def mesh(self, ids, box, offsets):
        """Displace a grid of control points over paths. Outer pins are fixed."""
        warp = Mesh(box, offsets)
        self._deform(ids, warp.path, warp.mask, "Warp paths")

    def _deform(self, ids, deform, warp_mask, label):
        masks = {}

        def change(mark):
            if mark.kind == "polygon":
                path = mark.args[0]
                pts = deform((*path, path[0]))
                if pts is not None:
                    vertices = tuple(map(point, pts[:-1]))
                    mark = replace(mark, args=(vertices, mark.args[1]), bbox=rect(vertices, 1))
            elif mark.brush:
                info = mark.info()
                pts = deform(info["points"])
                if pts is not None:
                    mark = stroke_op(
                        pts,
                        brush=mark.brush,
                        color_value=info["color"],
                        size=info["size"],
                        seed=info["seed"],
                        identity=mark.id,
                        lock=mark.lock,
                        selection=mark.selection,
                    )
            else:
                raise TypeError("deformation expects strokes and polygons only")
            if mark.selection is not None:
                if mark.selection not in masks:
                    masks[mark.selection] = warp_mask(mark.selection, self.size)
                mark = replace(mark, selection=masks[mark.selection])
            return mark

        self._modify(ids, change, label, geometry=True)

    def delete(self, ids, *, detach=False):
        """Remove marks. Opt into detach to remove their tag references in the same edit."""
        if type(detach) is not bool:
            raise TypeError("detach must be a boolean")
        ids = [ids] if isinstance(ids, str) else list(ids)
        if not detach:
            self._check_refs(set(ids))
        self._modify(ids, lambda _: None, "Remove marks", detach=detach)

    def duplicate(self, ids: Iterable[str], *, layer=None) -> list[str]:
        target = self._target(layer)
        ops = []
        ids = (ids,) if isinstance(ids, str) else tuple(ids)
        locations = self._locations(ids)
        for key in ids:
            k, i, j = locations[key]
            ops.append(replace(self._node(k).blocks[i][j], id=uid(), lock=target.alpha_lock))
        return self._add(target.id, ops, "Duplicate marks")
