"""8-bit RGB PSD writer. Binary layout follows Adobe's Photoshop File Formats Specification.

Only final pixels and layer metadata cross the interchange boundary. The core renderer
provides the composite, so the saved preview never depends on another editor's blend math.
"""

from __future__ import annotations

import shutil
import struct
import tempfile
import zlib
from pathlib import Path

from PIL import Image, ImageChops

from .model import Layer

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


def record(plan, node, divider, index, channels, proof=None, correction=None):
    w, h = plan.size
    area = (0, 0, 0, 0)
    planes = None
    if not divider:
        if correction is not None:
            planes, (left, top) = correction, (0, 0)
        else:
            planes, (left, top) = plan.cropped_paint(node)
        if proof is not None and planes is not None and node.visible:
            alpha = planes.getchannel("A")
            if node.mask is not None:
                mask = Image.frombytes("L", plan.size, node.mask).crop(
                    (left, top, left + planes.width, top + planes.height)
                )
                alpha = ImageChops.multiply(alpha, mask)
            if node.opacity != 1:
                alpha = alpha.point(lambda x: round(x * node.opacity))
            proof.paste(planes, (left, top), alpha)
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
        elif planes is None:
            data = b""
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
    blend = _MODES[node.mode]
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
        extra += tag(b"lsct", pack("I", divider) + b"8BIM" + blend)
    return header + sized(extra)


def resources():
    # 72 pixels per inch. No paths, generation scripts or document history are embedded.
    resolution = pack("IHHIHH", 72 << 16, 1, 1, 72 << 16, 1, 1)
    items = b"8BIM" + pack("H2x", 1005) + sized(resolution)
    try:
        from PIL import ImageCms
    except ImportError:
        return items
    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    return items + b"8BIM" + pack("H2x", 1039) + pack("I", len(profile)) + pad(profile, 2)


def write_psd(plan, file):
    width, height = plan.size
    file.write(pack("4sH6xHIIHH", b"8BPS", 1, 4, height, width, 8, 3))
    file.write(sized(b""))
    file.write(sized(resources()))
    records = []
    # Channel lengths precede all channel data. Spool next to the output so a large
    # project does not require a second in-memory copy of every layer.
    with tempfile.TemporaryFile(dir=Path(file.name).parent) as channels:
        proof = Image.new("RGB", plan.size) if plan.proof else None
        for index, (node, divider) in enumerate(layer_order(plan), 1):
            records.append(record(plan, node, divider, index, channels, proof))
            if channels.tell() > _LIMIT:
                raise ValueError("PSD exceeds 2 GiB. Keep the original project or use OpenRaster.")
        if proof is not None:
            # Linear-light normal compositing is at least as bright as the same
            # blend in encoded sRGB. Add only the positive residual on black.
            delta = ImageChops.subtract(plan.composite().convert("RGB"), proof)
            fix = Layer("", "PhotoMind · sRGB 对色（改稿前隐藏）", mode="add")
            records.append(
                record(plan, fix, 0, len(records) + 1, channels, correction=delta.convert("RGBA"))
            )
        length = 2 + sum(map(len, records)) + channels.tell()
        padded = length + (length % 2)
        if file.tell() + 8 + padded + 4 + 2 + width * height * 4 > _LIMIT:
            raise ValueError("PSD exceeds 2 GiB. Keep the original project or use OpenRaster.")
        # Negative count declares transparency for the merged image.
        file.write(pack("IIh", padded + 8, padded, -len(records)))
        file.writelines(records)
        channels.seek(0)
        shutil.copyfileobj(channels, file, length=1024**2)
        if length % 2:
            file.write(b"\0")
    file.write(sized(b""))  # global mask
    file.write(pack("H", 0))  # raw composite channels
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
