"""Source color changes that leave editable geometry and alpha intact."""

from dataclasses import replace
from functools import lru_cache

import numpy as np

from .model import HEADER, color


def _value(rgb):
    # Integer weights matching the grayscale preview, scaled by 1000.
    return 299 * rgb[0] + 587 * rgb[1] + 114 * rgb[2]


def tint_transform(target, amount):
    target = color(target)
    if target[3] != 255 or type(amount) not in (int, float) or not 0 <= amount <= 1:
        raise ValueError("choose an opaque tint and amount in 0..1")
    middle = _value(target)

    @lru_cache(maxsize=1024)
    def tint(source):
        value = _value(source)
        # Interpolate along black -> target -> white with the original
        # grayscale value. Avoid clipping individual channels in highlights.
        if value == middle:
            rgb = target[:3]
        elif value < middle:
            rgb = [c * value / middle for c in target[:3]]
        else:
            rgb = [255 - (255 - c) * (255000 - value) / (255000 - middle) for c in target[:3]]
        return (
            tuple(round(a + (b - a) * amount) for a, b in zip(source[:3], rgb, strict=True))
            + source[3:]
        )

    return map_colors(tint)


def map_tip(tip, tint):
    if tip.secondary is not None:
        secondary = tint(tip.secondary)
        if secondary != tip.secondary:
            return tip.with_settings(secondary=secondary)
    return tip


def map_stops(kind, args, tint):
    if kind == "polygon":
        return args[0], tint(args[1])
    if kind == "gradient":
        return (*args[:2], tint(args[2]), tint(args[3]), args[4])
    if kind == "shade":
        stops = tuple((pos, tint(c)) for pos, c in args[2])
        return (*args[:2], stops, *args[3:])
    raise TypeError("tint requires strokes, polygons or gradients")


def map_colors(tint):
    """Transform the editable palette, including secondary paint and gradient stops."""

    def change(op):
        if op.kind == "stroke":
            count, size, r, g, b, a, seed = HEADER.unpack_from(op.data)
            source = (r, g, b, a)
            primary = tint(source)
            original = tip = op.paint
            if op.recipe.secondary is not None:
                original = op.brush
                tip = map_tip(original, tint)
            if primary == source and tip is original:
                return op
            header = HEADER.pack(count, size, *primary, seed)
            return replace(op, paint=tip, data=header + op.data[HEADER.size :])
        args = map_stops(op.kind, op.args, tint)
        return op if args == op.args else replace(op, args=args)

    return change


def swatches(snapshot, box, count):
    """Up to 384 samples per axis. Pick real, alpha-weighted RGB samples per bin."""
    if type(count) is not int or not 1 <= count <= 32:
        raise ValueError("count must be 1..32")
    x, y, u, v = box

    def axis(start, end):
        n = min(end - start, 384)
        return start + (np.arange(n) * 2 + 1) * (end - start) // (2 * n)

    xs, ys = np.meshgrid(axis(x, u), axis(y, v))
    samples = snapshot.sample_many(np.column_stack((xs.ravel(), ys.ravel())))
    samples = samples[samples[:, 3] > 0]
    if not len(samples):
        return []
    bins = (samples[:, :3] >> 4).astype("i4") @ np.array([256, 16, 1], dtype="i4")
    weights = np.bincount(bins, weights=samples[:, 3])
    index = np.argsort(-weights, kind="stable")
    result = []
    for i in index[:count]:
        if weights[i] == 0:
            break
        colors = samples[bins == i]
        rgb = colors[:, :3]
        mean = np.average(rgb, weights=colors[:, 3], axis=0)
        sample = rgb[np.argmin(((rgb - mean) ** 2).sum(axis=1))]
        result.append("#" + sample.tobytes().hex())
    return result
