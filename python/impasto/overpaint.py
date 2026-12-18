"""Plan ordinary pressure strokes from one frozen, cropped colour field."""

import math

import numpy as np
from PIL import Image, ImageChops, ImageFilter


def coverage(pixels, protect):
    """Suppress high-frequency accents without dimming broad flat shapes."""
    alpha = pixels[:, :, 3]
    if protect == 0:
        return alpha
    source = Image.fromarray(pixels).convert("RGBa")
    blur = source.filter(ImageFilter.GaussianBlur(1.6))
    difference = np.asarray(ImageChops.difference(source, blur)).max(axis=2)
    # Ignore 8-bit rounding and quiet gradients. Saturate at a 40-level edge.
    guard = np.clip((np.arange(256) - 3) / 37, 0, 1)
    gain = np.rint(255 * (1 - protect * guard)).astype("u2")
    return ((alpha * gain[difference] + 127) // 255).astype("u1")


def _centres(rng, width, height, size, limit):
    # Jitter one point per cell. Increase spacing before allocating a grid on large images.
    step = max(size * 0.73, math.sqrt(width * height / (4 * limit)), 1.0)
    nx = math.ceil(width / step)
    ny = math.ceil(height / step)
    index = rng.choice(nx * ny, min(nx * ny, limit * 5), replace=False)
    return np.stack(
        (
            (index % nx + rng.random(len(index))) * (width / nx),
            (index // nx + rng.random(len(index))) * (height / ny),
        ),
        axis=1,
    )


def _sample(field, xy):
    h, w = field.shape[:2]
    x, y = xy.astype(np.intp).T
    return field[y.clip(0, h - 1), x.clip(0, w - 1)].astype(np.float32)


def _sparse_centres(rng, support, size, limit):
    # Sample occupied pixels by rank. Only index the chosen rows, even on an 8k canvas.
    ends = np.count_nonzero(support, axis=1).cumsum()
    count = int(ends[-1])
    ranks = rng.choice(count, min(count, limit * 5), replace=False)
    rows = np.searchsorted(ends, ranks, side="right")
    cols = np.empty_like(rows)
    order = rows.argsort()
    for indices in np.split(order, np.flatnonzero(np.diff(rows[order])) + 1):
        row = rows[indices[0]]
        start = ends[row - 1] if row else 0
        cols[indices] = np.flatnonzero(support[row])[ranks[indices] - start]
    # Keep one random point per brush cell, preserving the random order for truncation.
    step = max(size * 0.73, 1.0)
    cells = (rows // step) * math.ceil(support.shape[1] / step) + cols // step
    first = np.unique(cells, return_index=True)[1]
    return np.column_stack((cols, rows))[np.sort(first)] + 0.5


def _orientation(field, xy, radius):
    # Fit the local RGB+alpha structure tensor in two rotated frames. Chromatic seams
    # still carry direction when the luminances on their two sides coincide.
    normal = np.zeros(len(xy))
    shear = np.zeros(len(xy))
    energy = np.zeros(len(xy))
    for u, v in ((radius, 0), (radius * 0.7071, radius * 0.7071)):
        dx = _sample(field, xy + [u, v]) - _sample(field, xy - [u, v])
        dy = _sample(field, xy + [-v, u]) - _sample(field, xy - [-v, u])
        a = (dx * dx - dy * dy).sum(axis=1)
        b = 2 * (dx * dy).sum(axis=1)
        if v:
            a, b = -b, a
        normal += a
        shear += b
        energy += (dx * dx + dy * dy).sum(axis=1)
    # Angle is axial, so 0 and pi describe the same tangent.
    angle = 0.5 * np.arctan2(-shear, -normal)
    return angle, np.sqrt(energy * 0.5), np.hypot(normal, shear) / (energy + 1)


def _trace(rng, field, centres, size, angles, edge):
    count = len(centres)
    paths = np.empty((count, 7, 3), dtype=np.float32)
    paths[:, 3, :2] = centres
    paths[:, :, 2] = [0.36, 0.74, 0.93, 1, 0.94, 0.68, 0.17]
    paths[:, :, 2] *= rng.uniform(0.82, 1, (count, 1))
    base = _sample(field, centres)
    stride = (size * rng.uniform(0.33, 0.72, count))[:, None]
    curvature = rng.normal(0, 0.07, count)
    for sign in (-1, 1):
        here = centres.copy()
        angle = angles.copy()
        running = np.ones(count, dtype=bool)
        for step in range(1, 4):
            if step > 1:
                local, _, consistency = _orientation(field, here, size * 0.36)
                angle += 0.43 * edge * consistency * np.sin(2 * (local - angle))
            angle += sign * curvature
            trial = here + sign * stride * np.column_stack((np.cos(angle), np.sin(angle)))
            gap = np.abs(_sample(field, trial) - base).max(axis=1)
            running &= gap <= 32
            here[running] = trial[running]
            paths[:, 3 + sign * step, :2] = here
    return paths


def _prioritize(xy, source, painted, support, threshold):
    """Rank sampled cells by visible RGB error or a hole in brush coverage.

    Work only at candidate centres. Avoid a full-canvas float residual map per pass.
    Existing paint of exactly the right colour but low alpha still benefits from
    a thin second pass; true colour discontinuities get first priority.
    """
    wanted = _sample(source, xy)
    got = _sample(painted, xy)
    weight = _sample(support, xy)
    alpha = np.minimum(weight, got[:, 3])
    error = np.abs(wanted[:, :3] - got[:, :3]).max(axis=1) * (alpha / 255)
    score = np.maximum(error, (weight - alpha) * 0.25)
    eligible = np.flatnonzero(score > threshold)
    return xy[eligible[np.argsort(-score[eligible], kind="stable")]]


def plan(
    pixels,
    support,
    sizes,
    budget,
    seed,
    direction,
    variation,
    *,
    painted=None,
    threshold=None,
    focus=None,
):
    """Bound work per pass, reserving some of the stroke budget for small details."""
    rng = np.random.default_rng(seed)
    height, width = support.shape
    image = Image.fromarray(pixels).convert("RGBa")
    remaining = budget
    for i, size in enumerate(sizes):
        if remaining == 0:
            break
        quota = max(1, remaining // (len(sizes) - i))
        fine = i == len(sizes) - 1 and focus is not None
        left, top, right, bottom = focus if fine else (0, 0, width, height)
        if right <= left or bottom <= top:
            continue
        area = support[top:bottom, left:right]
        grid = _centres(rng, right - left, bottom - top, size, quota)
        xy = grid[_sample(area, grid) > 0]
        if len(xy) < quota and len(xy) * 4 < len(grid) and area.any():
            xy = _sparse_centres(rng, area, size, quota)
        if not len(xy):
            continue
        xy += [left, top]
        if i and threshold is not None:
            xy = _prioritize(xy, pixels, painted(), support, threshold)[:quota]
            if not len(xy):
                continue
        field = np.asarray(image.filter(ImageFilter.GaussianBlur(size * 0.14)))
        angle, contrast, coherence = _orientation(field, xy, size * 0.46)
        if i and threshold is None:
            # Spend finer passes on structure and local colour transitions.
            choice = rng.random(len(xy)) < np.minimum(1, contrast / 48)
            xy, angle, contrast, coherence = (v[choice] for v in (xy, angle, contrast, coherence))
        if not len(xy):
            continue
        xy, angle, contrast, coherence = (v[:quota] for v in (xy, angle, contrast, coherence))
        edge = np.clip(contrast / 18, 0, 1) * coherence
        fallback = math.radians(direction)
        angle = np.where(edge > 0.24, angle, fallback)
        angle += rng.normal(0, 0.21 - 0.17 * edge)
        angle += rng.integers(0, 2, len(xy)) * np.pi
        paths = _trace(rng, field, xy, size, angle, edge)
        widths = size * rng.uniform(0.74, 1.17, len(xy)) / (1 + contrast / 115)
        colors = _sample(pixels, xy)[:, :3]
        tint = rng.uniform(-1, 1, (len(xy), 1)) * np.array([0.42, 0.04, -0.42])
        colors += 255 * variation * (rng.uniform(-1, 1, (len(xy), 1)) + tint)
        yield paths, colors.clip(0, 255).round().astype("u1"), widths, fine
        remaining -= len(paths)
