"""Local height-field rendering for a single paint deposit."""

import numpy as np


def _coordinates(start, end, arc, radius, origin, shape):
    """Closest distance, lateral offset and arc position at pixel centers."""
    x0, y0 = origin
    h, w = shape
    nearest = np.full(shape, radius + 3, dtype="f4")
    across = np.zeros_like(nearest)
    along = np.zeros_like(nearest)
    lo = np.floor(np.minimum(start, end) - radius - 2).astype(int) - origin
    hi = np.ceil(np.maximum(start, end) + radius + 2).astype(int) - origin
    for i in np.flatnonzero((lo < (w, h)).all(1) & (hi > 0).all(1)):
        l, t = np.maximum(lo[i], 0)
        r, b = np.minimum(hi[i], (w, h))
        region = np.s_[t:b, l:r]
        x = np.arange(l, r, dtype="f4") + (x0 + 0.5 - start[i, 0])
        y = np.arange(t, b, dtype="f4")[:, None] + (y0 + 0.5 - start[i, 1])
        length = arc[i + 1] - arc[i]
        dx, dy = (end[i] - start[i]) / length
        u = np.clip(x * dx + y * dy, 0, length)
        distance = np.hypot(x - dx * u, y - dy * u)
        closer = distance < nearest[region]
        np.copyto(nearest[region], distance, where=closer)
        np.copyto(across[region], y * dx - x * dy, where=closer)
        np.copyto(along[region], arc[i] + u, where=closer)
    return nearest, across / radius, along / arc[-1]


def _lighting(z, light):
    # Surface normal (-dz/dx, -dz/dy, 1) and Blinn half-vector for a frontal eye.
    dy, dx = np.gradient(z)
    inv = 1 / np.sqrt(1 + dx * dx + dy * dy)
    dot = light[2] - dx * light[0] - dy * light[1]
    diffuse = np.maximum(dot * inv, 0)
    half = np.clip((dot + 1) * inv / np.sqrt(2 + 2 * light[2]), 0, 1)
    gloss = half**32 - ((1 + light[2]) / 2) ** 16
    return 1 + 0.67 * (diffuse - light[2]), 64 * gloss


def render_relief(spine, size, colors, height, light, ridges, opacity, seed):
    light = np.asarray(light, dtype="f4")
    if light.shape != (3,) or not np.isfinite(light).all() or light[2] <= 0:
        raise ValueError("light needs finite (x, y, z) with positive z")
    light = light / np.abs(light).max()
    light /= np.linalg.norm(light)
    if not 1 <= size <= 4096 or not 0 <= height <= 4096 or not 0 <= opacity <= 1:
        raise ValueError("size must be 1..4096, height 0..4096 and opacity 0..1")
    if type(ridges) is not int or not 0 <= ridges <= 128:
        raise ValueError("ridges must be 0..128")
    radius = size / 2
    origin = np.floor(spine.min(0) - radius - 2).astype(int)
    w, h = np.ceil(spine.max(0) + radius + 2).astype(int) - origin
    if max(w, h) > 32768 or w * h > 16777216:
        raise ValueError("relief bounds too large, split the path into shorter sections")
    arc = np.r_[0, np.cumsum(np.linalg.norm(np.diff(spine, axis=0), axis=1))]
    rng = np.random.default_rng(seed)
    # Uneven furrows carried along the entire stroke. Keep the profile stable across tiles.
    knots = np.arange(2 * ridges + 1) + rng.uniform(-0.27, 0.27, 2 * ridges + 1)
    loads = rng.uniform(0.13, 0.39, len(knots))
    loads[::2] = 0
    hairs = rng.uniform(0, 0.095, 9 * ridges + 1)
    hairs[0] = 0
    phase = rng.uniform(0, 2 * np.pi)
    first, last = np.asarray(colors, dtype="f4")
    pixels = np.empty((h, w, 4), dtype="u1")
    for top in range(0, h, 384):
        for left in range(0, w, 384):
            tile = pixels[top : top + 384, left : left + 384]
            # One-pixel halo gives centered finite differences even on tile boundaries.
            shape = (tile.shape[0] + 2, tile.shape[1] + 2)
            d, v, t = _coordinates(
                spine[:-1], spine[1:], arc, radius, origin + (left - 1, top - 1), shape
            )
            lane = v + 0.045 * np.sin(7 * t + 3 * v + phase) + 0.013 * np.sin(16 * t - 7 * v)
            load = np.interp((lane + 1) * ridges, knots, loads).astype("f4")
            hair = np.interp((lane + 1) * 4.5 * ridges, np.arange(len(hairs)), hairs)
            load *= 0.68 + 0.32 * np.sin(9 * t + 13 * v + phase)
            load += hair
            edge = radius * (1 - 0.12 * t**3 - 0.055 * np.sin(10 * t + phase) ** 2) - d
            edge += radius * (hair - 0.095) * t**4
            body = np.sqrt(np.clip(edge / radius, 0, 1))
            lip = np.clip(edge / max(1, radius * 0.14), 0, 1)
            z = height * lip * (0.39 + 0.48 * body + load) * (1 - 0.35 * t)
            gain, gloss = _lighting(z, light)
            mix = np.clip(0.5 + 0.5 * lane, 0, 1)
            paint = first + mix[:, :, None] * (last - first)
            paint[:, :, :3] *= gain[:, :, None]
            paint[:, :, :3] += gloss[:, :, None]
            paint[:, :, 3] *= opacity * np.clip(edge + 0.5, 0, 1)
            tile[:] = np.rint(np.clip(paint[1:-1, 1:-1], 0, 255))
    return pixels, origin
