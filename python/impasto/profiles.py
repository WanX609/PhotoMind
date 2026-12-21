"""Colour at file boundaries. Paint is always stored in linear sRGB.

A document may request encoded-sRGB layer compositing without changing the
meaning of either the brush parameters or the native pixel buffers.
"""

from __future__ import annotations

import io
import struct
from functools import lru_cache

import numpy as np
from PIL import Image

MAX_ICC = 4 * 1024**2


@lru_cache(maxsize=1)
def srgb_profile():
    from PIL import ImageCms

    return ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()


def _signature(data):
    if len(data) < 132 or data[16:20] != b"RGB " or data[36:40] != b"acsp":
        return {}
    count = struct.unpack_from(">I", data, 128)[0]
    if count > 1024 or 132 + 12 * count > len(data):
        return {}
    result = {}
    for key, start, size in struct.iter_unpack(">4sII", data[132 : 132 + count * 12]):
        if start + size > len(data):
            return {}
        if key in (b"rTRC", b"gTRC", b"bTRC", b"rXYZ", b"gXYZ", b"bXYZ"):
            result[key] = data[start : start + size]
        if key.startswith((b"A2B", b"B2A")):
            return {}  # Lut-based profiles must be interpreted by LittleCMS.
    return result


def _linear(tag):
    if tag[:4] == b"curv":
        return tag[8:12] == bytes(4) or tag[8:14] == b"\0\0\0\1\1\0"
    return tag[:4] == b"para" and tag[8:16] == b"\0\0\0\0\0\1\0\0"


@lru_cache(maxsize=1)
def _linear_lut():
    values = np.arange(65536, dtype=np.float64) / 65535
    values = np.where(values <= 0.04045, values / 12.92, ((values + 0.055) / 1.055) ** 2.4)
    return np.rint(values * 65535).astype("<u2")


@lru_cache(maxsize=2)
def _encoded_lut(depth):
    values = np.arange(65536, dtype=np.float64) / 65535
    srgb = np.where(values <= 0.0031308, 12.92 * values, 1.055 * values ** (1 / 2.4) - 0.055)
    return np.rint(srgb * ((1 << depth) - 1)).astype("u1" if depth == 8 else "u2")


def original_raster(node, depth, linear):
    """Fast path for one untransformed pixel layer, including off-paper pixels.

    Only the editable pixels cross this boundary. Opacity, mask and blend
    are still written separately by the layered format.
    """
    if len(node.blocks) != 1 or node.count != 1:
        return None
    op = node.blocks[0].pages[0].ops[0]
    if op.kind != "raster" or len(op.args) != 3 or op.selection or op.frame or op.lock:
        return None
    at, (w, h), _ = op.args
    high = len(op.data) == w * h * 8
    values = np.frombuffer(op.data, dtype="<u2" if high else "u1").reshape(h, w, 4)
    if not high and depth == 8:
        return values, at
    if high and linear:
        return values, at
    out = np.empty_like(values, dtype="u1" if depth == 8 else "u2")
    if high:
        for channel in range(3):
            out[..., channel] = _encoded_lut(depth)[values[..., channel]]
        out[..., 3] = values[..., 3] if depth == 16 else (values[..., 3].astype("u4") + 128) // 257
    else:
        out[:] = values.astype("u2") * 257
        if linear:
            for channel in range(3):
                out[..., channel] = _linear_lut()[out[..., channel]]
    return out, at


class Profile:
    """Recognize the native linear profile by primaries and curves, never by name."""

    def __init__(self, data=None, *, mode="RGB"):
        self.linear = False
        self.transform = None
        self.name = "sRGB"
        if not data:
            return
        if len(data) > MAX_ICC:
            raise ValueError("ICC profile exceeds 4 MiB")
        try:
            from PIL import ImageCms
        except ImportError:
            raise ValueError("Embedded profiles need Pillow with ImageCms") from None
        signature = _signature(data)
        target = _signature(srgb_profile())
        matrix = mode == "RGB" and len(signature) == 6
        if matrix and all(signature.get(k) == v for k, v in target.items() if k.endswith(b"XYZ")):
            if all(_linear(signature[c + b"TRC"]) for c in (b"r", b"g", b"b")):
                self.linear = True
                self.name = "Linear sRGB"
                return
            if signature == target:
                return
        try:
            src = ImageCms.ImageCmsProfile(io.BytesIO(data))
            self.name = ImageCms.getProfileDescription(src).strip()[:128] or "embedded ICC"
            self.transform = ImageCms.buildTransformFromOpenProfiles(
                src,
                ImageCms.createProfile("sRGB"),
                mode,
                "RGB",
                renderingIntent=ImageCms.Intent.RELATIVE_COLORIMETRIC,
            )
        except (OSError, ValueError, TypeError, ImageCms.PyCMSError) as exc:
            raise ValueError("Invalid or unsupported embedded ICC profile") from exc
        if matrix:
            # Many editors rewrite the ICC container. Keep all 16 bits when
            # a matrix profile's RGB transfer curves are equivalent to sRGB.
            ramp = np.arange(256, dtype=np.uint8)
            test = np.zeros((4, 256, 3), dtype=np.uint8)
            for i in range(3):
                test[i, :, i] = ramp
            test[3] = ramp[:, None]
            probe = Image.fromarray(test)
            if ImageCms.applyTransform(probe, self.transform).tobytes() == probe.tobytes():
                self.transform = None
                self.name = "sRGB"

    def to_srgb(self, image):
        if self.transform is not None:
            from PIL import ImageCms

            return ImageCms.applyTransform(image, self.transform)
        if self.linear:
            # 8-bit RGB inputs need only 256 entries. Avoid several full-size
            # float arrays when loading a large linear reference or ORA layer.
            return image.point(_encoded_lut(8)[::257].tolist() * 3)
        return image

    def raster(self, rgba):
        """Return straight RGBA8 sRGB or RGBA16 little-endian linear bytes."""
        if self.transform is not None:
            rgb = rgba[..., :3]
            if rgba.itemsize == 2:
                rgb = ((rgb.astype("u4") + 128) // 257).astype("u1")
            converted = np.asarray(self.to_srgb(Image.fromarray(rgb)))
            if rgba.itemsize == 1:
                rgba[..., :3] = converted
            else:
                rgba[..., :3] = converted.astype("u2") * 257
        if self.linear and rgba.itemsize == 1:
            rgba = rgba.astype("<u2") * 257
        if rgba.itemsize == 2:
            rgba = rgba.astype("<u2", copy=False)
            if not self.linear:
                for i in range(3):
                    rgba[..., i] = _linear_lut()[rgba[..., i]]
        return rgba.tobytes()


def display_rgba(image):
    """Convert a tagged flat image once. Transparency is coverage, not colour."""
    embedded = image.info.get("icc_profile")
    if not embedded:
        return image.convert("RGBA")
    mode = image.mode if image.mode in ("CMYK", "LAB", "L") else "RGB"
    if image.mode == "LA":
        mode = "L"
    profile = Profile(embedded, mode=mode)
    if mode == "RGB" and not profile.linear and profile.transform is None:
        result = image.convert("RGBA")
        result.info.pop("icc_profile", None)
        return result
    alpha = None
    if image.mode in ("RGBA", "LA", "PA"):
        alpha = image.getchannel("A")
    elif "transparency" in image.info or image.mode in ("P", "RGBa", "La"):
        alpha = image.convert("RGBA").getchannel("A")
    rgb = image if image.mode == mode else image.convert(mode)
    result = profile.to_srgb(rgb).convert("RGBA")
    # The returned bytes are display sRGB. Never carry the source tag
    # through paste/save and accidentally transform them a second time.
    result.info.pop("icc_profile", None)
    if alpha is not None:
        result.putalpha(alpha)
    return result
