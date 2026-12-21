"""Read editable RGB PSD records, never Photoshop scripts or linked objects.

Layout: https://www.adobe.com/devnet-apps/photoshop/fileformatashtml/
All offsets are constrained to their enclosing length-prefixed section.
"""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass

import numpy as np

from .layered import MAX_BYTES, MAX_DEPTH, MAX_LAYERS, MAX_METADATA, Sheet, check_bounds, raster
from .model import Block, Page
from .profiles import MAX_ICC, Profile
from .psd import _MODES

_MODES_IN = {code: key for key, code in _MODES.items()}
_ADJUSTMENT = set(
    b"brit levl curv expA vibA hue2 hue_ blnc blwh phfl mixr clrL nvrt post thrs grdm selc CgEd".split()
)
_RASTERIZED = {b"TySh", b"tySh", b"SoLd", b"PlLd", b"plLd", b"SoLE", b"lnkD"}
_FILL = {b"SoCo", b"GdFl", b"PtFl"}


class Section:
    def __init__(self, stream, start, size):
        self.stream = stream
        self.start = self.pos = start
        self.end = start + size

    def __len__(self):
        return self.end - self.pos

    def take(self, count):
        if count < 0 or count > len(self):
            raise ValueError("Invalid PSD section length")
        start = self.pos
        self.pos += count
        return Section(self.stream, start, count)

    def read(self, count):
        start = self.take(count).start
        if self.stream.tell() != start:
            self.stream.seek(start)
        block = self.stream.read(count)
        if len(block) != count:
            raise ValueError("Truncated PSD data")
        return block

    def fields(self, fmt):
        layout = struct.Struct(">" + fmt)
        return layout.unpack(self.read(layout.size))

    def u32(self):
        return self.fields("I")[0]

    def u16(self):
        return self.fields("H")[0]

    def byte(self):
        return self.read(1)[0]

    def pascal(self, alignment):
        length = self.byte()
        text = self.read(length).decode("mac_roman")
        self.take(-(length + 1) % alignment)
        return text


def _rle(source, counts, width):
    # PackBits packets must end inside their row. This catches truncated rows
    # even when subsequent rows would make up the expected byte count.
    result = bytearray(width * len(counts))
    out = 0
    for count in counts:
        line = source.read(int(count))
        pos = 0
        end = out + width
        while pos < len(line):
            kind = line[pos]
            pos += 1
            if kind == 128:
                continue
            if kind < 128:
                n = kind + 1
                packet = line[pos : pos + n]
                pos += n
            else:
                n = 257 - kind
                packet = line[pos : pos + 1] * n
                pos += 1
            if pos > len(line) or out + n > end:
                raise ValueError("Invalid PSD PackBits packet")
            result[out : out + n] = packet
            out += n
        if out != end:
            raise ValueError("Incomplete PSD PackBits row")
    return result


def _plane(chunk, size, depth, *, encoding=None, rows=None):
    w, h = size
    item = depth // 8
    expected = w * h * item
    if encoding is None:
        encoding = chunk.u16()
    if encoding == 0:
        data = chunk.read(expected)
    elif encoding == 1:
        if rows is None:
            rows = np.frombuffer(chunk.read(2 * h), dtype=">u2")
        data = _rle(chunk, rows, w * item)
    elif encoding in (2, 3):
        if len(chunk) > expected + max(65536, expected // 50):
            raise ValueError("Oversized PSD ZIP stream")
        decoder = zlib.decompressobj()
        data = decoder.decompress(chunk.read(len(chunk)), expected + 1)
        if not decoder.eof or len(data) != expected or decoder.unused_data.strip(b"\0"):
            raise ValueError("Invalid PSD ZIP channel")
    else:
        raise ValueError("Unsupported PSD channel compression")
    plane = np.frombuffer(data, dtype=">u2" if item == 2 else "u1").reshape(h, w)
    if encoding == 3:
        return np.cumsum(plane, axis=1, dtype=np.uint16 if item == 2 else np.uint8)
    return plane


def _resources(chunk):
    ppi, icc, current = None, None, None
    blocks = 0
    while len(chunk) >= 12:
        blocks += 1
        if blocks > 16384 or chunk.read(4) not in (b"8BIM", b"MeSa", b"8B64"):
            raise ValueError("Invalid Photoshop image resources")
        key = chunk.u16()
        chunk.pascal(2)
        length = chunk.u32()
        block = chunk.take(length)
        if key == 1005 and length >= 16:
            value = block.u32() / 65536
            if 1 <= value <= 12000:
                ppi = round(value)
        if key == 1039:
            if length > MAX_ICC:
                raise ValueError("Oversized PSD colour profile")
            icc = block.read(length)
        if key == 1024 and length >= 2:
            current = block.u16()
        chunk.take(length % 2)
    return ppi, Profile(icc), current


def _tags(chunk, alignment):
    count = 0
    while len(chunk) >= 12:
        count += 1
        magic = chunk.read(4)
        if count > 16384 or magic not in (b"8BIM", b"8B64"):
            raise ValueError("Invalid PSD tagged block")
        key = chunk.read(4)
        length = chunk.u32()
        yield key, chunk.take(length)
        chunk.take((-length) % alignment)


@dataclass
class Mask:
    box: tuple
    default: int
    flags: int
    density: int = 255


def _mask(chunk, sheet):
    if not chunk:
        return None
    box = chunk.fields("4i")
    mask = Mask(box, chunk.byte(), chunk.byte())
    if mask.flags & 16:
        params = chunk.byte()
        if params & 1:
            mask.density = chunk.byte()
        if params & 2 and chunk.fields("d")[0] != 0:
            sheet.warn("Photoshop mask feathering is not editable. Check the mask edge.")
    return mask


@dataclass
class Record:
    box: tuple
    channels: list
    name: str
    props: dict
    mask: Mask | None
    divider: int = 0
    number: int = 0
    fill: bool = False
    vector: bool = False


def _record(info, sheet):
    box = info.fields("4i")
    count = info.u16()
    if count > 56:
        raise ValueError("Too many PSD channels")
    channels = [info.fields("hI") for _ in range(count)]
    if len({c for c, _ in channels}) != len(channels):
        raise ValueError("Duplicate PSD layer channels")
    if info.read(4) != b"8BIM":
        raise ValueError("Invalid PSD blend signature")
    blend = info.read(4)
    opacity, clip, flags, _ = info.fields("4B")
    extra = info.take(info.u32())
    mask = _mask(extra.take(extra.u32()), sheet)
    ranges = extra.take(extra.u32())
    # Photoshop writes identical default Blend If ranges for all channels.
    if len(ranges) > MAX_METADATA:
        raise ValueError("Invalid PSD blending ranges")
    length = len(ranges)
    if ranges and ranges.read(length) != b"\0\0\xff\xff" * (length // 4):
        sheet.warn("Custom Blend If ranges are not reproduced")
    name = extra.pascal(4)
    props = {"visible": not (flags & 2), "alpha_lock": bool(flags & 1), "clip": bool(clip)}
    record = Record(box, channels, name, props, mask)
    fill_opacity = 255
    for tag, block in _tags(extra, 1):
        if tag == b"luni":
            length = block.u32()
            if length > 4096:
                raise ValueError("PSD layer name too long")
            record.name = block.read(2 * length).decode("utf-16-be").rstrip("\0")
        elif tag == b"lyid":
            record.number = block.u32()
        elif tag == b"lspf":
            lock = block.u32()
            props.update(
                locked=bool(lock & 0x80000002), alpha_lock=props["alpha_lock"] or bool(lock & 1)
            )
            if lock & 4:
                sheet.warn("Photoshop position-only locks are not enforced")
        elif tag == b"iOpa":
            fill_opacity = block.byte()
        elif tag in (b"lsct", b"lsdk"):
            record.divider = block.u32()
            if record.divider not in (0, 1, 2, 3):
                raise ValueError("Unknown PSD layer divider")
            if len(block) >= 8 and block.read(4) == b"8BIM":
                blend = block.read(4)
        elif tag in _ADJUSTMENT:
            raise ValueError(
                "Photoshop adjustment layer detected. Rasterize or merge its affected group in a copy first."
            )
        elif tag in (b"lfx2", b"lrFX", b"lmfx"):
            sheet.warn(
                "Photoshop layer styles are not reproduced. Rasterize effects in a copy for exact appearance."
            )
        elif tag in _RASTERIZED:
            sheet.warn("Text and smart objects imported as cached pixels")
        elif tag in _FILL:
            record.fill = True
        elif tag in (b"vmsk", b"vsms"):
            record.vector = True
    if record.vector and not mask:
        raise ValueError("Photoshop vector mask detected. Rasterize the mask in a copy first.")
    if record.vector:
        sheet.warn("Vector mask imported from Photoshop's raster mask channel")
    mode = _MODES_IN.get(blend)
    if record.divider in (1, 2) and blend == b"pass":
        mode = "pass_through"
    if not mode:
        raise ValueError(
            f"Unsupported Photoshop blend mode {blend!r}. Rasterize this group in a copy."
        )
    props.update(opacity=(opacity * fill_opacity) / 65025, mode=mode)
    if fill_opacity != 255:
        sheet.warn("Fill opacity combined with layer opacity")
    return record


def _coverage(chunk, meta, sheet):
    # Masks are coverage, including for documents with a non-sRGB ICC.
    if not meta or meta.flags & 2:
        if meta:
            sheet.warn("Disabled Photoshop masks were not applied")
        return None
    w, h = sheet.state.size
    top, left, bottom, right = meta.box
    width, height = right - left, bottom - top
    sheet.reserve(w * h)
    result = np.full((h, w), meta.default, dtype="u1")
    if width and height:
        check_bounds(left, top, width, height)
        a, b = max(0, left), max(0, top)
        c, d = min(w, right), min(h, bottom)
        values = _plane(chunk, (width, height), sheet.depth)
        if c > a and d > b:
            crop = values[b - top : d - top, a - left : c - left]
            if sheet.depth == 16:
                crop = (crop.astype("u4") + 128) // 257
            result[b:d, a:c] = crop
    if meta.flags & 4:
        np.subtract(255, result, out=result)
    if meta.density != 255:
        lut = 255 - np.rint((255 - np.arange(256)) * meta.density / 255).astype("u1")
        result = lut[result]
        sheet.warn("Photoshop mask density applied to the editable mask")
    return result.tobytes()


def _pixels(record, channels, sheet):
    top, left, bottom, right = record.box
    w, h = right - left, bottom - top
    if not w or not h:
        if record.fill or record.vector:
            raise ValueError(
                "Photoshop fill or shape has no cached pixels. Rasterize a copy first."
            )
        if w < 0 or h < 0:
            raise ValueError("Invalid PSD layer bounds")
        return []
    check_bounds(left, top, w, h)
    if record.fill:
        sheet.warn("Photoshop fill layers imported as cached pixels")
    if not all(k in channels and len(channels[k]) >= 2 for k in (0, 1, 2)):
        raise ValueError("Missing Photoshop RGB layer channels. Rasterize a copy first.")
    depth = sheet.depth
    sheet.reserve(w * h * (8 if depth == 16 or sheet.profile.linear else 4))
    values = np.empty((h, w, 4), dtype="u1" if depth == 8 else "<u2")
    for channel in (0, 1, 2, -1):
        section = channels.get(channel)
        if section is None or (channel == -1 and len(section) <= 2):
            values[..., channel] = (1 << depth) - 1
            continue
        values[..., channel] = _plane(section, (w, h), depth)
        if len(section) > 3 or section.read(len(section)).strip(b"\0"):
            raise ValueError("Trailing data in PSD layer channel")
    op = raster(sheet.profile.raster(values), left, top, w, h)
    return [Block((Page([op]),))]


def _layers(info, sheet, current):
    count = abs(info.fields("h")[0])
    if count > MAX_LAYERS:
        raise ValueError("Too many PSD layer records")
    records = [_record(info, sheet) for _ in range(count)]
    stack = [sheet.state.roots]
    for index, record in enumerate(records):
        blocks = {kind: info.take(length) for kind, length in record.channels}
        if record.divider == 3:
            if len(stack) > MAX_DEPTH:
                raise ValueError("PSD groups nested too deeply")
            stack.append([])
            continue
        props = record.props
        if record.mask is not None:
            if -2 not in blocks and not record.mask.flags & 2:
                raise ValueError("Missing PSD pixel mask")
            props["mask"] = _coverage(blocks.get(-2), record.mask, sheet)
        if record.divider:
            if len(stack) < 2:
                raise ValueError("Unmatched PSD group")
            props["children"] = stack.pop()
        else:
            props["blocks"] = _pixels(record, blocks, sheet)
        node = sheet.add(stack[-1], record.name, number=record.number, **props)
        if index == current and not record.divider:
            sheet.state.active = node.id
    if len(stack) != 1:
        raise ValueError("Unterminated PSD group")
    return count


def _flat(stream, sheet, channels):
    w, h = sheet.state.size
    depth = sheet.depth
    sheet.reserve(w * h * (8 if depth == 16 or sheet.profile.linear else 4))
    encoding = stream.u16()
    counts = None
    if encoding == 1:
        counts = np.frombuffer(stream.read(2 * h * channels), dtype=">u2").reshape(channels, h)
    # Without a negative layer count, extra channels are saved selections,
    # not the merged transparency channel.
    values = np.full((h, w, 4), (1 << depth) - 1, dtype="u1" if depth == 8 else "<u2")
    if encoding in (2, 3):
        # The composite uses one ZIP stream for all planes. Prediction
        # restarts per scanline even at the boundary between channels.
        if channels * w * h * (depth // 8) > MAX_BYTES:
            raise ValueError("Oversized PSD composite")
        decoded = _plane(stream, (w, h * channels), depth, encoding=encoding)
        values[..., :3] = decoded.reshape(channels, h, w)[:3].transpose(1, 2, 0)
    else:
        for i in range(3):
            rows = None if counts is None else counts[i]
            values[..., i] = _plane(stream, (w, h), depth, encoding=encoding, rows=rows)
    op = raster(sheet.profile.raster(values), 0, 0, w, h)
    sheet.add(sheet.state.roots, "Background", blocks=[Block((Page([op]),))])
    sheet.warn("This PSD contains a composite image only")
    if channels > 3:
        sheet.warn("Additional channels are not editable")


def read_psd(stream, size, limit):
    try:
        file = Section(stream, 0, size)
        magic, version, channels, h, w, depth, mode = file.fields("4sH6xHIIHH")
        if magic != b"8BPS" or version != 1:
            raise ValueError("Expected a PSD version 1 file. Convert PSB to PSD first.")
        if mode != 3 or depth not in (8, 16) or not 3 <= channels <= 56:
            raise ValueError(
                "Convert a copy to RGB 8 or 16 bits/channel in Photoshop before importing."
            )
        file.take(file.u32())
        ppi, profile, current = _resources(file.take(file.u32()))
        result = Sheet("PSD", w, h, ppi or 72, profile, depth, limit)
        result.has_resolution = ppi is not None
        outer = file.take(file.u32())
        if outer:
            primary = outer.take(outer.u32())
            if len(outer) >= 4:
                outer.take(outer.u32())  # global layer mask
            found = None
            for tag, section in _tags(outer, 4):
                if tag == (b"Lr16" if depth == 16 else b"Layr") and section:
                    found = section
            info = found or primary
            if info and _layers(info, result, current):
                return result
        _flat(file, result, channels)
        return result
    except (zlib.error, struct.error, UnicodeError, OSError) as exc:
        raise ValueError("Damaged or unsupported Photoshop document") from exc
