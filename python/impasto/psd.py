"""8/16-bit sRGB and 16-bit linear RGB PSD writer. See Adobe's Photoshop File Formats Specification.

Only final pixels and layer metadata cross the interchange boundary. The core renderer
provides the composite, so the saved preview never depends on another editor's blend math.
"""

from __future__ import annotations

import shutil
import struct
import tempfile
import zlib
from pathlib import Path

import numpy as np
from PIL import Image

from .layered import external_id
from .model import Layer
from .render import pixels

_MODES = {
    "normal": b"norm",
    "multiply": b"mul ",
    "screen": b"scrn",
    "overlay": b"over",
    "darken": b"dark",
    "lighten": b"lite",
    "add": b"lddg",
    "difference": b"diff",
    "soft_light": b"sLit",
    "hard_light": b"hLit",
    "color_dodge": b"div ",
    "color_burn": b"idiv",
    "linear_burn": b"lbrn",
    "exclusion": b"smud",
    "subtract": b"fsub",
    "divide": b"fdiv",
    "hue": b"hue ",
    "saturation": b"sat ",
    "color": b"colr",
    "luminosity": b"lum ",
}
_LIMIT = 2**31 - 1


def pack(fmt, *args):
    return struct.pack(">" + fmt, *args)


def sized(data):
    return pack("I", len(data)) + data


def pad(data, alignment):
    return data + b"\0" * (-len(data) % alignment)


def tag(key, data):
    return b"8BIM" + key + sized(pad(data, 4))


def names(text):
    legacy = text.encode("mac_roman", "replace")[:255]
    legacy = pad(bytes([len(legacy)]) + legacy, 4)
    unicode = text.encode("utf-16-be")
    return legacy, tag(b"luni", pack("I", len(unicode) // 2) + unicode)


def layer_order(plan):
    # PSD stores bottom-to-top, with children bracketed by two structural records.
    def stack(keys):
        for key in keys:
            node = plan.tree.nodes[key]
            if node.children is None:
                yield node, 0
            else:
                yield Layer("", "</Layer group>"), 3
                yield from stack(node.children)
                yield node, 1

    return stack(plan.tree.roots)


def linear_planes(plan, surface, area, *, matte=False):
    """Straight float32 from the renderer, directly to big-endian RGB16+alpha.

    Bound the float scratch to one strip instead of allocating a second full
    float image. Only merged transparency uses the PSD white matte.
    """
    x, y, r, b = area
    data = np.empty((4, b - y, r - x), dtype=">u2")
    rows = max(1, 262144 // (r - x))
    for t in range(y, b, rows):
        end = min(t + rows, b)
        rgba = pixels(surface, (x, t, r, end), linear=True, parallel=plan.renderer.parallel)
        work = np.empty(rgba.shape[:2], dtype="f4")
        for i in range(4):
            np.copyto(work, rgba[..., i])
            np.clip(work, 0, 1, out=work)
            if i < 3:
                if not plan.linear:
                    work[:] = np.where(
                        work <= 0.0031308, 12.92 * work, 1.055 * work ** (1 / 2.4) - 0.055
                    )
                if matte:
                    work -= 1
                    work *= rgba[..., 3]
                    work += 1
            work *= 65535
            np.rint(work, out=work)
            data[i, t - y : end - y] = work
    return data


def linear_paint(plan, node):
    from .profiles import original_raster

    original = original_raster(node, 16, plan.linear)
    if original is not None:
        values, (left, top) = original
        h, w = values.shape[:2]
        return np.moveaxis(values, 2, 0).astype(">u2"), (top, left, top + h, left + w)
    surface = plan.paint_surface(node)
    area = surface.tile_bounds()
    if area is None:
        return None, (0, 0, 0, 0)
    data = linear_planes(plan, surface, area)
    alpha = data[3]
    rows = np.flatnonzero(alpha.any(axis=1))
    if not len(rows):
        return None, (0, 0, 0, 0)
    cols = np.flatnonzero(alpha.any(axis=0))
    y, b = int(rows[0]), int(rows[-1]) + 1
    x, r = int(cols[0]), int(cols[-1]) + 1
    return data[:, y:b, x:r], (area[1] + y, area[0] + x, area[1] + b, area[0] + r)


def record(plan, node, divider, index, channels):
    w, h = plan.size
    area = (0, 0, 0, 0)
    planes = None
    if not divider and plan.depth == 16:
        planes, area = linear_paint(plan, node)
    elif not divider:
        planes, (left, top) = plan.cropped_paint(node)
        if planes is not None:
            area = top, left, top + planes.height, left + planes.width
    identifiers = [-1, 0, 1, 2]
    if node.mask is not None:
        identifiers.append(-2)
    header = pack("4iH", *area, len(identifiers))
    for channel in identifiers:
        start = channels.tell()
        if channel == -2:
            data = node.mask
            if plan.depth == 16:
                data = (np.frombuffer(data, dtype="u1").astype("u2") * 257).astype(">u2").tobytes()
        elif planes is None:
            data = b""
        elif plan.depth == 16:
            data = planes[channel].tobytes()
        else:
            data = planes.getchannel("RGBA"[channel]).tobytes()
        if data:
            # Each channel is a separate zlib stream, not a PNG file or a single
            # compressed RGBA block. A short raw channel is cheaper without zlib.
            compressed = zlib.compress(data, 3)
            if len(compressed) < len(data):
                channels.write(pack("H", 2))
                channels.write(compressed)
            else:
                channels.write(pack("H", 0))
                channels.write(data)
        else:
            channels.write(pack("H", 0))
        header += pack("hI", channel, channels.tell() - start)
    blend = b"norm" if node.mode == "pass_through" else _MODES[node.mode]
    flags = int(node.alpha_lock) | (0 if node.visible else 2) | (24 if divider else 8)
    header += b"8BIM" + blend + pack("4B", round(255 * node.opacity), node.clip, flags, 0)
    mask = b""
    if node.mask is not None:
        # Absolute full-canvas coordinates, independent of the cropped paint bounds.
        mask = pack("4iBB2x", 0, 0, h, w, 0, 0)
    legacy, unicode = names(node.name)
    extra = sized(mask) + sized(b"") + legacy + unicode + tag(b"lyid", pack("I", index))
    if node.locked or node.alpha_lock:
        lock = (0x80000000 if node.locked else 0) | int(node.alpha_lock)
        extra += tag(b"lspf", pack("I", lock))
    if divider:
        group_mode = b"pass" if node.mode == "pass_through" else blend
        extra += tag(b"lsct", pack("I", divider) + b"8BIM" + group_mode)
    return header + sized(extra)


def linear_profile(source):
    """Keep the D50-adapted sRGB primaries, replace all three TRCs by identity.

    ICC.1, curveType with zero entries. Rebuild the v4 tag table so the
    original profile name and fingerprint cannot identify this as gamma sRGB.
    """
    count = struct.unpack_from(">I", source, 128)[0]
    head = bytearray(source[:132])
    head[84:100] = bytes(16)
    encoded = "PhotoMind Linear sRGB".encode("utf-16-be")
    desc = b"mluc" + pack("III4sII", 0, 1, 12, b"enUS", len(encoded), 28) + encoded
    trc = b"curv" + pack("II", 0, 0)
    directory = bytearray()
    payload = bytearray()
    seen = {}
    base = 132 + 12 * count
    for name, start, length in struct.iter_unpack(">4sII", source[132:base]):
        body = source[start : start + length]
        if name in (b"rTRC", b"gTRC", b"bTRC"):
            body = trc
        if name == b"desc":
            body = desc
        if body not in seen:
            seen[body] = base + len(payload)
            payload.extend(pad(body, 4))
        directory.extend(pack("4sII", name, seen[body], len(body)))
    head[:4] = pack("I", base + len(payload))
    return bytes(head + directory + payload)


def resources(plan):
    # 16.16 pixels per inch. No paths, generation scripts or document history are embedded.
    resolution = pack("IHHIHH", plan.ppi << 16, 1, 1, plan.ppi << 16, 1, 1)
    items = b"8BIM" + pack("H2x", 1005) + sized(resolution)
    try:
        from .profiles import srgb_profile

        profile = srgb_profile()
    except ImportError:
        if plan.linear:
            raise ValueError("16-bit PSD requires Pillow with ImageCms") from None
        return items
    if plan.linear:
        profile = linear_profile(profile)
    return items + b"8BIM" + pack("H2x", 1039) + pack("I", len(profile)) + pad(profile, 2)


def write_psd(plan, file):
    width, height = plan.size
    depth = plan.depth
    file.write(pack("4sH6xHIIHH", b"8BPS", 1, 4, height, width, depth, 3))
    file.write(sized(b""))
    file.write(sized(resources(plan)))
    records = []
    # Channel lengths precede all channel data. Spool next to the output so a large
    # project does not require a second in-memory copy of every layer.
    with tempfile.TemporaryFile(dir=Path(file.name).parent) as channels:
        used = set()
        for index, (node, divider) in enumerate(layer_order(plan), 1):
            number = external_id(node.id)
            if divider == 3 or number in used:
                number = 0x40000000 + index
            used.add(number)
            records.append(record(plan, node, divider, number, channels))
            if channels.tell() > _LIMIT:
                raise ValueError("PSD exceeds 2 GiB. Keep the original project or use OpenRaster.")
        length = 2 + sum(map(len, records)) + channels.tell()
        padded = length + (-length % (4 if depth == 16 else 2))
        size = padded + (20 if depth == 16 else 8)
        if file.tell() + 4 + size + 2 + width * height * (depth // 2) > _LIMIT:
            raise ValueError("PSD exceeds 2 GiB. Keep the original project or use OpenRaster.")
        # Negative count declares transparency for the merged image.
        file.write(pack("I", size))
        if depth == 16:
            # 16-bit layers belong in the Lr16 tagged block after an empty
            # legacy layer info and global mask, including all channel streams.
            file.write(bytes(8) + b"8BIMLr16")
        file.write(pack("Ih", padded, -len(records)))
        file.writelines(records)
        channels.seek(0)
        shutil.copyfileobj(channels, file, length=1024**2)
        file.write(bytes(padded - length))
    if depth == 8:
        file.write(sized(b""))  # global mask
    file.write(pack("H", 0))  # raw composite channels
    if depth == 16:
        surface = plan.composite_surface()
        file.write(linear_planes(plan, surface, (0, 0, width, height), matte=True))
        return
    im = plan.composite()
    # Photoshop's merged transparency stores RGB against a white matte. Individual
    # layers above use straight colors. Keep alpha as a separate fourth channel.
    if im.getextrema()[3][0] < 255:
        matte = Image.new("RGB", im.size, "white")
        matte.paste(im, mask=im.getchannel("A"))
    else:
        matte = im
    for name in "RGB":
        file.write(matte.getchannel(name).tobytes())
    file.write(im.getchannel("A").tobytes())
