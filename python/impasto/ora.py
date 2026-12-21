"""Baseline OpenRaster input: bounded ZIP reads only, never extract members."""

from __future__ import annotations

import io
import math
import struct
import zipfile
import zlib
from pathlib import PurePosixPath
from xml.etree import ElementTree as ET

from PIL import Image

from .exporting import _ORA_OP
from .layered import MAX_DEPTH, MAX_LAYERS, MAX_METADATA, Sheet, check_bounds, raster
from .model import Block, Page
from .profiles import Profile

_MODES = {"svg:" + op: key for key, op in _ORA_OP.items()}
PM = "{https://github.com/WanX609/PhotoMind/openraster/1}"


def _index(stream):
    # ZipFile eagerly creates one object per central directory entry. Bound
    # this work before constructing it, including for ZIP64 sentinel values.
    end = stream.seek(0, 2)
    stream.seek(max(0, end - 65557))
    tail = stream.read()
    pos = tail.rfind(b"PK\x05\x06")
    if pos < 0 or pos + 22 > len(tail):
        raise ValueError("Missing OpenRaster ZIP directory")
    count, size, offset, comment = struct.unpack_from("<HIIH", tail, pos + 10)
    # ZIP readers follow a ZIP64 locator even if the 32-bit directory fields
    # look small. Neither ZIP64 nor multi-volume archives are needed here.
    locator = tail[pos - 20 : pos - 16] if pos >= 20 else b""
    if (
        count > MAX_LAYERS * 2 + 128
        or size > MAX_METADATA
        or locator == b"PK\x06\x07"
        or any(tail[pos + 4 : pos + 8])
        or pos + 22 + comment != len(tail)
        or size + offset + 22 + comment != end
    ):
        raise ValueError("OpenRaster ZIP directory too large")
    stream.seek(0)


def _member(archive, name, limit):
    path = PurePosixPath(name)
    if (
        not name
        or "\\" in name
        or ":" in name
        or ".." in path.parts
        or path.is_absolute()
        or str(path) != name
    ):
        raise ValueError("Invalid OpenRaster member path")
    try:
        item = archive.getinfo(name)
    except KeyError:
        raise ValueError(f"Missing OpenRaster member {name[:120]!r}") from None
    if item.flag_bits & 1 or item.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
        raise ValueError("Unsupported OpenRaster ZIP compression")
    if item.file_size > limit:
        raise ValueError("OpenRaster member exceeds import budget")
    return archive.read(item)


def _bitmap(archive, sheet, name, x, y):
    payload = _member(archive, name, min(sheet.remaining + MAX_METADATA, 272 * 1024**2))
    if not payload.startswith(b"\x89PNG\r\n\x1a\n") or len(payload) < 26:
        raise ValueError("Only PNG pixel layers are supported in OpenRaster")
    width, height, depth = struct.unpack_from(">IIB", payload, 16)
    check_bounds(x, y, width, height)
    sheet.reserve(width * height * 4)
    with Image.open(io.BytesIO(payload), formats=("PNG",)) as image:
        if image.size != (width, height):
            raise ValueError("Invalid PNG dimensions")
        if depth > 8:
            sheet.warn("16-bit OpenRaster PNG layers are converted to 8-bit sRGB")
        if image.info.get("icc_profile"):
            from .profiles import display_rgba

            result = display_rgba(image)
            sheet.warn("Embedded PNG profiles converted to sRGB")
        else:
            result = image.convert("RGBA")
        return raster(result.tobytes(), x, y, width, height)


def _read(archive, limit):
    if len(set(archive.namelist())) != len(archive.filelist):
        raise ValueError("Duplicate OpenRaster member")
    if _member(archive, "mimetype", 128).strip() != b"image/openraster":
        raise ValueError("Not an OpenRaster document")
    xml = _member(archive, "stack.xml", MAX_METADATA).decode("utf-8-sig")
    if "<!DOCTYPE" in xml or "<!ENTITY" in xml or "\0" in xml:
        raise ValueError("OpenRaster DTD and entity declarations are not supported")
    if xml.count("<") > MAX_LAYERS * 2 + 128:
        raise ValueError("Too many OpenRaster elements")
    image = ET.fromstring(xml)
    if image.tag != "image" or len(image) != 1 or image[0].tag != "stack":
        raise ValueError("Expected one OpenRaster root stack")
    resolution = float(image.get("xres", "72"))
    ppi = round(resolution) if 1 <= resolution <= 12000 else 72
    sheet = Sheet(
        "ORA", int(image.get("w", "0")), int(image.get("h", "0")), ppi, Profile(), 8, limit
    )
    sheet.has_resolution = image.get("xres") is not None
    if image.get(PM + "composite") == "linear":
        sheet.state.composite_space = "linear"
        sheet.state.channel_depth = 16
    if image.get("yres") and float(image.get("yres")) != resolution:
        sheet.warn("Non-square resolution converted to a single PPI value")
    seen = set()

    def stack(parent, ids, level):
        if level > MAX_DEPTH:
            raise ValueError("OpenRaster groups nested too deeply")
        for entry in reversed(parent):
            group = entry.tag == "stack"
            if not group and (entry.tag != "layer" or len(entry)):
                raise ValueError("Unsupported OpenRaster effect or layer. Rasterize a copy first.")
            blend = entry.get("composite-op", "svg:src-over")
            mode = _MODES.get(blend)
            opacity = float(entry.get("opacity", "1"))
            if not math.isfinite(opacity) or not 0 <= opacity <= 1:
                raise ValueError("Invalid OpenRaster opacity")
            if not mode:
                raise ValueError(f"Unsupported OpenRaster blend mode {blend[:64]!r}")
            if group and entry.get("isolation", "isolate") == "auto" and mode == "normal":
                mode = "pass_through"
            key = int(entry.get(PM + "id", "0"))
            node = sheet.add(
                ids,
                entry.get("name", "Group" if group else "Layer"),
                number=key,
                children=[] if group else None,
                mode=mode,
                opacity=opacity,
                visible=entry.get("visibility", "visible") != "hidden",
                locked=entry.get("edit-locked") == "true",
            )
            if group:
                stack(entry, node.children, level + 1)
            else:
                source = entry.get("src", "")
                if source in seen:
                    # Each independent editable layer still counts against
                    # the decoded budget even when multiple layers share a PNG.
                    sheet.warn("Shared PNGs imported as independent paint layers")
                seen.add(source)
                op = _bitmap(
                    archive, sheet, source, int(entry.get("x", "0")), int(entry.get("y", "0"))
                )
                node.blocks.append(Block((Page([op]),)))
                if entry.get("selected") == "true":
                    sheet.state.active = node.id

    stack(image[0], sheet.state.roots, 0)
    return sheet


def read_ora(stream, limit):
    _index(stream)
    try:
        with zipfile.ZipFile(stream) as archive:
            return _read(archive, limit)
    except (
        zipfile.BadZipFile,
        zlib.error,
        ET.ParseError,
        UnicodeError,
        OSError,
        Image.DecompressionBombError,
    ) as exc:
        raise ValueError("Damaged or unsupported OpenRaster document") from exc
