"""Optional reference matching. A single small colour transform, never image transfer."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from .profiles import display_rgba
from .tones import map_colors

# A broad cast should be correctable without turning saturated paint grey.
_MAX_SHIFT = 24
_GRID = 144
_KINDS = frozenset(("stroke", "polygon", "gradient", "shade"))


def _read(reference, size, grid):
    def read(image):
        if image.width * image.height > 64_000_000:
            raise ValueError("Reference exceeds 64 million pixels.")
        image.load()
        if image.getexif().get(274, 1) != 1:
            image = ImageOps.exif_transpose(image)
        w, h = size
        if abs(image.width * h - image.height * w) > max(image.width * h, image.height * w) * 0.01:
            raise ValueError("Crop the reference to the canvas aspect ratio first.")
        return _sample(
            image.size, grid, lambda box: display_rgba(image.crop(box) if box else image)
        )

    if isinstance(reference, Image.Image):
        return read(reference)
    try:
        with Image.open(Path(reference), formats=("PNG", "JPEG", "WEBP", "TIFF", "BMP")) as image:
            return read(image)
    except UnidentifiedImageError as exc:
        raise ValueError("Choose a PNG, JPEG, WebP, TIFF or BMP reference.") from exc
    except Image.DecompressionBombError as exc:
        raise ValueError("Reference exceeds 64 million pixels.") from exc


def _sample(size, grid, read):
    # Use the same display-sRGB, premultiplied reduction on both inputs.
    # Large native overviews normally average in linear light, which would
    # falsely measure a cast between a painting and its own PNG.
    w, h = size
    if w * h <= 4_194_304:
        view = read(None)
    else:
        # Bound temporary display buffers. Align strips to the integer
        # reduction cells so a strip boundary never splits a sample.
        factor = max(2, max(w, h) // (_GRID * 6))
        rows = factor * max(1, 1_048_576 // (w * factor))
        view = Image.new("RGBA", ((w + factor - 1) // factor, (h + factor - 1) // factor))
        for y in range(0, h, rows):
            strip = read((0, y, w, min(h, y + rows)))
            view.paste(strip.reduce(factor), (0, y // factor))
    view.thumbnail((_GRID * 3, _GRID * 3), Image.Resampling.LANCZOS)
    reduced = view.resize(grid, Image.Resampling.LANCZOS)
    return np.asarray(reduced, dtype=np.float64).reshape(-1, 4) / 255


def _painting(doc, grid, layer=None):
    snap = doc.snapshot(layer=layer)
    return _sample(doc.size, grid, lambda box: Image.fromarray(snap.read(box)))


def _lab(rgb):
    """CIELAB relative to the sRGB D65 white, consistent with the studio benchmark."""
    linear = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    xyz = (
        linear
        @ np.array(
            [
                [0.4124564, 0.3575761, 0.1804375],
                [0.2126729, 0.7151522, 0.0721750],
                [0.0193339, 0.1191920, 0.9503041],
            ]
        ).T
    )
    xyz /= [0.95047, 1.0, 1.08883]
    d = 6 / 29
    x, y, z = np.where(xyz > d**3, np.cbrt(xyz), xyz / (3 * d**2) + 4 / 29).T
    return np.column_stack([116 * y - 16, 500 * (x - y), 200 * (y - z)])


def _measure(rgb, goal, weight):
    offset = _lab(rgb) - goal
    distance = np.linalg.norm(offset, axis=1)
    return {
        "mean_de76": round(float(np.average(distance, weights=weight)), 4),
        "bias_lab": np.average(offset, axis=0, weights=weight).round(3).tolist(),
    }


def _mapping(rgb, reference, weight, amount):
    # Fit a global offset, luminance slope and two chroma slopes. No x/y
    # terms or reference pixels can be carried into any paint operation.
    r, g, b = rgb.T
    lum = rgb @ np.array([0.299, 0.587, 0.114])
    x = np.column_stack([np.ones(len(rgb)), 2 * lum - 1, 4 * (r - g), 4 * (b - g)])
    error = reference - rgb
    ridge = np.eye(4) * (0.006 * weight.sum())
    weights = weight
    # Limit the influence of geometry differences and misplaced highlights.
    for _ in range(5):
        xt = x.T * weights
        matrix = np.linalg.solve(xt @ x + ridge, xt @ error)
        weights = weight / (1 + 22 * np.linalg.norm(error - x @ matrix, axis=1))
    # A broad reference blur can fit by flattening highlights and shadows.
    # Keep only the scene-wide luma shift. Constrain all three slopes to
    # chroma, so two paint colours retain their luma difference before clipping.
    luma = matrix @ np.array([0.2126, 0.7152, 0.0722])
    lift = float(luma[0] + np.average(x[:, 1:], axis=0, weights=weight) @ luma[1:])
    lift = max(-_MAX_SHIFT, min(_MAX_SHIFT, lift * 255))
    matrix -= luma[:, None]
    coefficients = matrix.T.tolist()

    @lru_cache(maxsize=16384)
    def adjust(color):
        # Secondary pigments are RGB, primary colours include alpha.
        r, g, b = color[:3]
        if color[3:] == (0,):
            return color
        y = 2 * (0.299 * r + 0.587 * g + 0.114 * b) - 255
        u, v = 4 * (r - g), 4 * (b - g)
        # At a channel limit, shorten the whole chroma vector, not just
        # that channel. This avoids turning strong casts into contrast edits.
        offset = min(255 - max(r, g, b), max(-min(r, g, b), lift))
        chroma = []
        scale = 1.0
        for value, (k0, ky, ku, kv) in zip(color[:3], coefficients, strict=True):
            delta = k0 * 255 + ky * y + ku * u + kv * v
            chroma.append(delta)
            if delta > 0:
                scale = min(scale, (min(_MAX_SHIFT, 255 - value) - offset) / delta)
            elif delta < 0:
                scale = min(scale, (max(-_MAX_SHIFT, -value) - offset) / delta)
        return (
            tuple(
                round(value + amount * (offset + scale * delta))
                for value, delta in zip(color[:3], chroma, strict=True)
            )
            + color[3:]
        )

    return map_colors(adjust)


def _marks(doc, selected):
    skipped = set()
    for row in doc._state.layer_rows(brief=True):
        key = row["id"]
        node = doc._state.nodes[key]
        if (
            row.get("parent") in skipped
            or node.locked
            or not node.visible
            or not node.opacity
            or node.mode == "erase"
        ):
            skipped.add(key)
            continue
        if selected is not None and selected != key:
            continue
        for block in node.blocks:
            for op in block:
                if op.kind in _KINDS and not (op.brush and op.brush.mode == "erase"):
                    yield op.id


def propose(doc, reference, *, layer=None, amount=1, base=None):
    """Return a detached, scored candidate or None. An improvement must survive compositing."""
    from .document import ConflictError

    doc._idle()
    if base is not None and doc.version != base:
        raise ConflictError("stale base revision")
    if type(amount) not in (int, float) or not 0 <= amount <= 1:
        raise ValueError("amount must be in 0..1")
    selected = doc.layer_id(layer) if layer is not None else None
    if selected is not None:
        doc._node(selected, paint=True, write=amount > 0)
    scale = min(1, _GRID / max(doc.size))
    grid = tuple(max(1, round(s * scale)) for s in doc.size)
    target = _read(reference, doc.size, grid)
    current = _painting(doc, grid)
    weight = np.minimum(target[:, 3], current[:, 3])
    if not weight.any():
        raise ValueError("Reference and painting have no overlapping visible pixels.")
    goal = _lab(target[:, :3])
    before = _measure(current[:, :3], goal, weight)
    report = {"base": doc.version, "grid": grid, "before": before, "marks": 0, "changed": False}
    if not amount or not before["mean_de76"]:
        return None, report
    ids = list(_marks(doc, selected))
    if not ids:
        return None, dict(report, reason="no_editable_paint")
    fit = weight
    if selected is not None:
        # Estimate a layer's correction from its footprint. Continue to
        # judge the result on the entire rendered composition.
        fit = weight * _painting(doc, grid, selected)[:, 3]
        if not fit.any():
            return None, dict(report, reason="no_improvement")
    transform = _mapping(current[:, :3], target[:, :3], fit, amount)
    trial = doc.draft()
    trial._renderer.check = doc._renderer.check
    try:
        trial._modify(ids, transform, "Match colors")
        rendered = _painting(trial, grid)
    finally:
        trial._renderer.check = None
    after = _measure(rendered[:, :3], goal, weight)
    report["candidate"] = after
    if after["mean_de76"] >= before["mean_de76"]:
        return None, dict(report, reason="no_improvement")
    return trial, dict(report, changed=True, marks=len(ids))
