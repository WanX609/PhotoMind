"""Bounded bilinear deformation of editable paths and their stored lasso masks."""

import numpy as np

from .model import point


class Mesh:
    def __init__(self, box, offsets):
        x, y = point(box[:2])
        r, b = point(box[2:])
        grid = np.asarray(offsets, dtype=float)
        if grid.ndim != 3 or grid.shape[2] != 2 or not all(3 <= n <= 32 for n in grid.shape[:2]):
            raise ValueError("expected a 3..32 by 3..32 grid of XY displacements")
        if not np.isfinite(grid).all() or grid[[0, -1]].any() or grid[:, [0, -1]].any():
            raise ValueError("mesh must have finite offsets and a fixed outer boundary")
        rows, cols = grid.shape[:2]
        cell = np.array([(r - x) / (cols - 1), (b - y) / (rows - 1)])
        if min(cell) < 1:
            raise ValueError("each mesh cell must span at least one pixel per axis")
        # Bound the Jacobian norm throughout each cell, including its seams.
        slopes = [
            np.max(np.linalg.norm(np.diff(grid, axis=i), axis=2)) / cell[1 - i] for i in (0, 1)
        ]
        if np.linalg.norm(slopes) > 0.65:
            raise ValueError("mesh changes too steeply, use smaller displacements")
        self.origin = np.array([x, y])
        self.upper = np.array([r, b])
        self.cell = cell
        self.grid = grid

    def offset(self, points):
        uv = np.clip((points - self.origin) / self.cell, 0, np.array(self.grid.shape[1::-1]) - 1)
        ij = np.minimum(uv.astype(int), np.array(self.grid.shape[1::-1]) - 2)
        x, y = ij[..., 0], ij[..., 1]
        s, t = np.moveaxis(uv - ij, -1, 0)
        g = self.grid
        return (1 - t[..., None]) * ((1 - s[..., None]) * g[y, x] + s[..., None] * g[y, x + 1]) + t[
            ..., None
        ] * ((1 - s[..., None]) * g[y + 1, x] + s[..., None] * g[y + 1, x + 1])

    def path(self, samples):
        p = np.asarray(samples, dtype=float)
        xy = p[:, :2]
        if (xy.max(axis=0) <= self.origin).any() or (xy.min(axis=0) >= self.upper).any():
            return None
        # Clip each segment to the box. Long segments with both ends outside can cross it.
        d = np.diff(xy, axis=0)
        lower = np.zeros(len(d))
        upper = np.ones(len(d))
        for axis in (0, 1):
            col = d[:, axis]
            start = xy[:-1, axis]
            fixed = col == 0
            upper[fixed & ((start < self.origin[axis]) | (start > self.upper[axis]))] = -1
            denom = np.where(fixed, 1, col)
            a = (self.origin[axis] - start) / denom
            b = (self.upper[axis] - start) / denom
            lower = np.maximum(lower, np.where(fixed, 0, np.minimum(a, b)))
            upper = np.minimum(upper, np.where(fixed, 1, np.maximum(a, b)))
        lengths = np.max(np.abs(d / self.cell), axis=1) * np.maximum(upper - lower, 0)
        pieces = np.ceil(lengths * 8 - 1e-10).astype(int)
        extra = np.where(pieces > 1, pieces + 1, 0)
        if extra.sum() + len(p) > 1_000_000:
            raise ValueError("too many mesh samples")
        if extra.any():
            idx = np.repeat(np.arange(len(d)), extra)
            j = np.arange(len(idx)) - (np.cumsum(extra) - extra)[idx]
            t = lower[idx] + (upper[idx] - lower[idx]) * j / pieces[idx]
            # Include the exact grid crossings where the bilinear slope changes.
            parts = [np.arange(len(p)), idx + t]
            for axis, n in enumerate(self.grid.shape[1::-1]):
                active = np.flatnonzero((pieces > 0) & (d[:, axis] != 0))
                for i in range(1, n - 1):
                    edge = self.origin[axis] + i * self.cell[axis]
                    u = (edge - xy[active, axis]) / d[active, axis]
                    keep = (u > lower[active]) & (u < upper[active])
                    parts.append(active[keep] + u[keep])
            knots = np.unique(np.round(np.concatenate(parts), decimals=10))
            if len(knots) > 1_000_000:
                raise ValueError("too many mesh samples")
            p = np.stack([np.interp(knots, np.arange(len(p)), v) for v in p.T], axis=1)
        else:
            p = p.copy()
        move = self.offset(p[:, :2])
        if not move.any():
            return None
        p[:, :2] += move
        return p

    def mask(self, data, size):
        w, h = size
        x, y = np.maximum(np.floor(self.origin).astype(int), 0)
        r, b = np.minimum(np.ceil(self.upper).astype(int), size)
        if x >= r or y >= b:
            return data
        src = np.frombuffer(data, "u1").reshape(h, w)
        dst = src.copy()
        for top in range(y, b, max(1, 65536 // (r - x))):
            bottom = min(b, top + max(1, 65536 // (r - x)))
            yy, xx = np.mgrid[top:bottom, x:r]
            pixel = np.stack([xx, yy], axis=2) + 0.5
            pos = pixel
            for _ in range(56):
                nxt = pixel - self.offset(pos)
                if np.max(np.abs(nxt - pos)) < 1e-7:
                    pos = nxt
                    break
                pos = nxt
            ix, iy = np.moveaxis(np.floor(pos - 0.5).astype(int), -1, 0)
            fx, fy = pos[..., 0] - 0.5 - ix, pos[..., 1] - 0.5 - iy
            values = np.zeros_like(fx)
            for i, wx in enumerate((1 - fx, fx)):
                for j, wy in enumerate((1 - fy, fy)):
                    valid = (ix + i >= 0) & (ix + i < w) & (iy + j >= 0) & (iy + j < h)
                    values[valid] += (wx * wy)[valid] * src[iy[valid] + j, ix[valid] + i]
            dst[top:bottom, x:r] = np.rint(values).astype("u1")
        return dst.tobytes()
