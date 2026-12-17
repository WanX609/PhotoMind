"""Agent-facing drawing operations. Nothing in the replay path executes a user script."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable
from contextlib import contextmanager
from dataclasses import replace

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from ._native import Surface
from .brush import Brush
from .document import Document, mask_bytes
from .geometry import cubic, ellipse, transform
from .model import Op, point, rect, stroke_array, stroke_op, uid
from .model import color as rgba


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


class Drawing(Document):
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

        Use pairs, x/y/pressure triples, or seven columns including seconds, tilt X/Y,
        and rotation in degrees. Keyword inputs override columns. A single point stamps a tip.
        """
        target = self._target(layer)
        op = stroke_op(
            path,
            brush=_brush(brush, settings),
            color_value=rgba(color),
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
        ops = stroke_array(
            paths, _brush(brush, settings), sizes, colors, seed, target.alpha_lock, self._selection
        )
        return self._add(target.id, ops, "Draw strokes")

    def bezier(self, p0, p1, p2, p3, *, steps=32, **kwargs):
        """Stroke a sampled cubic. The resulting path retains its individual samples."""
        return self.stroke(cubic(p0, p1, p2, p3, steps=steps), **kwargs)

    def erase(self, path, size=10, **kwargs):
        return self.stroke(path, size=size, mode="erase", **kwargs)

    def _shape(self, kind, box, args, layer, data=b""):
        node = self._target(layer)
        op = Op(uid(), kind, box, args, data, lock=node.alpha_lock, selection=self._selection)
        return self._add(node.id, [op], kind.title())[0]

    def gradient(self, start, end, color1, color2, *, layer=None, radial=False):
        """Linear-light gradient over the entire layer or current selection."""
        a, b = point(start), point(end)
        if a == b:
            raise ValueError("gradient endpoints must differ")
        return self._shape(
            "gradient", self._renderer.full, (a, b, rgba(color1), rgba(color2), bool(radial)), layer
        )

    def fill(self, color, *, layer=None):
        return self.gradient((0, 0), (1, 0), color, color, layer=layer)

    def polygon(self, path, color, *, layer=None):
        vertices = tuple(map(point, path))
        if len(vertices) < 3:
            raise ValueError("a polygon needs at least three vertices")
        return self._shape("polygon", rect(vertices, 1), (vertices, rgba(color)), layer)

    def ellipse(self, cx, cy, rx, ry, color, *, steps=96, layer=None):
        return self.polygon(ellipse(cx, cy, rx, ry, steps), color, layer=layer)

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

    def filter(self, kind, amount, *, layer=None):
        """Append a removable 8-bit display-space adjustment or blur to this layer."""
        if kind not in ("brightness", "saturation", "contrast", "sharpness", "blur"):
            raise ValueError("unknown filter")
        if not 0 <= float(amount) <= (256 if kind == "blur" else 10):
            raise ValueError("invalid filter amount")
        if self._target(layer).alpha_lock and kind == "blur":
            raise ValueError("unlock alpha before blurring")
        return self._shape("filter", self._renderer.full, (kind, float(amount)), layer)

    def lasso(self, path, *, feather=0):
        """Return a reusable 8-bit selection from a closed contour. Does not add a mark."""
        self._check_owner()
        vertices = tuple(map(point, path))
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

    @contextmanager
    def selection(self, mask):
        """Limit new marks to an 8-bit mask, L image or box (x0,y0,x1,y1)."""
        self._check_owner()
        previous = self._selection
        if isinstance(mask, (tuple, list)) and len(mask) == 4 and all(np.isscalar(x) for x in mask):
            x, y, u, v = map(int, mask)
            if u <= x or v <= y:
                raise ValueError("empty selection")
            mask = Image.new("L", self.size)
            ImageDraw.Draw(mask).rectangle((x, y, u - 1, v - 1), fill=255)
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
            self._selection = previous

    def operations(self, layer=None, *, box=None, batch=None, limit=None, offset=0, details=False):
        """Query candidates, not pixel attribution. Boxes can include brush padding."""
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
        layer, i, j = self._locate(op_id)
        block = self._node(layer).blocks[i]
        op = block[j]
        item = dict(layer=layer, batch=block.id, **op.info())
        item.update(op.summary(endpoints=False))
        if "points" not in item:
            item["points"] = np.array(op.coordinates(), dtype=float).reshape(-1, 2)
        return item

    def _modify(self, ids, fn, label):
        self._ordinary()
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
            for k, i, new in changes:
                self._node(k).blocks[i] = new

    def update(
        self,
        ids,
        *,
        color=None,
        size=None,
        path=None,
        brush=None,
        seed=None,
        pressure=None,
        time=None,
        tilt=None,
        rotation=None,
        **settings,
    ):
        """Modify one or several strokes in place, retaining their IDs."""

        def change(mark):
            if (
                mark.kind == "polygon"
                and color is not None
                and size is path is brush is seed is pressure is time is tilt is rotation is None
                and not settings
            ):
                return replace(mark, args=(mark.args[0], rgba(color)))
            if not mark.brush:
                raise TypeError("update expects strokes (or polygon color)")
            info = mark.info()
            return stroke_op(
                info["points"] if path is None else path,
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

        self._modify(ids, change, "Edit marks")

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
            if mark.kind == "gradient":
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

        self._modify(ids, change, "Transform marks")

    def delete(self, ids):
        ids = [ids] if isinstance(ids, str) else list(ids)
        self._check_refs(set(ids))
        self._modify(ids, lambda _: None, "Remove marks")

    def duplicate(self, ids: Iterable[str], *, layer=None) -> list[str]:
        target = self._target(layer)
        ops = []
        ids = (ids,) if isinstance(ids, str) else tuple(ids)
        locations = self._locations(ids)
        for key in ids:
            k, i, j = locations[key]
            ops.append(replace(self._node(k).blocks[i][j], id=uid(), lock=target.alpha_lock))
        return self._add(target.id, ops, "Duplicate marks")
