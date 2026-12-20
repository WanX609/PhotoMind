"""Image statistics only. This module is never imported by a drawing worker."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from PIL import Image


def rgb(path: Path, size=(1200, 800)):
    with Image.open(path) as image:
        rgba = image.convert("RGBA")
        bg = Image.new("RGB", rgba.size, "white")
        bg.paste(rgba, mask=rgba.getchannel("A"))
        return np.asarray(bg.resize(size, Image.Resampling.LANCZOS), dtype=float) / 255


def luma(a):
    return a @ np.array([0.2126, 0.7152, 0.0722])


def lab(a):
    linear = np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)
    matrix = np.array(
        [
            [0.4124564, 0.3575761, 0.1804375],
            [0.2126729, 0.7151522, 0.0721750],
            [0.0193339, 0.1191920, 0.9503041],
        ]
    )
    xyz = linear @ matrix.T / np.array([0.95047, 1, 1.08883])
    t = 6 / 29
    f = np.where(xyz > t**3, np.cbrt(xyz), xyz / (3 * t**2) + 4 / 29)
    return np.stack(
        (116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])),
        axis=-1,
    )


def mean7(x):
    return np.lib.stride_tricks.sliding_window_view(x, (7, 7)).mean(axis=(-2, -1))


def ssim(a, b):
    """Valid 7x7 equally weighted population windows, gamma-coded luminance in [0,1]."""
    x, y = mean7(a), mean7(b)
    vx = mean7(a * a) - x * x
    vy = mean7(b * b) - y * y
    cov = mean7(a * b) - x * y
    return float(
        (
            (2 * x * y + 0.01**2)
            * (2 * cov + 0.03**2)
            / ((x * x + y * y + 0.01**2) * (vx + vy + 0.03**2))
        ).mean()
    )


def texture(a):
    return math.sqrt(
        float((np.square(np.diff(a, axis=0)).mean() + np.square(np.diff(a, axis=1)).mean()) / 2)
    )


class Reference:
    def __init__(self, path):
        self.spatial = rgb(path, (96, 64))
        self.colors = lab(self.spatial)
        self.val = luma(self.spatial)
        self.edges = texture(luma(rgb(path)))

    def measure(self, path):
        with Image.open(path) as image:
            if image.size != (1200, 800):
                raise ValueError(f"Wrong output dimensions {image.size}")
        base = rgb(path, (96, 64))
        de = float(np.linalg.norm(self.colors - lab(base), axis=2).mean())
        ss = ssim(self.val, luma(base))
        return {
            "ssim": round(ss, 5),
            "deltaE": round(de, 4),
            "texture": round(texture(luma(rgb(path))) / self.edges, 4),
            "close": ss >= 0.65 and de <= 20,
        }


def changed_pixels(before, after):
    """Binary measurement, on the same white background as the other image metrics."""
    a, b = rgb(before), rgb(after)
    return np.max(np.abs(a - b), axis=2) > 3.0001 / 255


def revision(before, after):
    """Report the area actually changed and the bounding box, independent of model descriptions."""
    changed = changed_pixels(before, after)
    yy, xx = np.nonzero(changed)
    box = [int(xx.min()), int(yy.min()), int(xx.max() + 1), int(yy.max() + 1)] if len(yy) else None
    return {"changed": round(float(changed.mean()) * 100, 4), "bbox": box}


def dollars(usage):
    """Equivalent standard short-context retail price, not a subscription invoice."""
    if not usage:
        return None
    total = usage["input_tokens"]
    cached = usage["cached_input_tokens"]
    writes = usage.get("cache_write_input_tokens", 0)
    if total > 272_000 or writes or not 0 <= cached <= total:
        return None
    return ((total - cached) * 8 + cached * 0.40 + usage["output_tokens"] * 40) / 1_000_000
