"""Disposable display data. Every real project is still decoded and validated normally.

A warm view is keyed by the complete source file and display codec version. It
cannot load an edit, authorize a save, alter a layer, or replace a deliverable.
"""

from __future__ import annotations

import base64
import io
import json
import os
import re
import stat
import struct
import zlib
from hashlib import sha256
from pathlib import Path
from threading import Thread
from time import time
from uuid import uuid4

from impasto import _native
from PIL import Image

from .playback import MAX_TRACK_BYTES, SIDE, Views

LIMIT = 384 * 1024**2
AGE = 14 * 86400
CODEC = b"photomind-view/2"
PACK = struct.Struct("<I32s")
HEADER = struct.Struct("<II")
OWNED = re.compile(r"[a-f\d]{64}\.pmview")
TEMP = re.compile(r"[a-f\d]{32}\.pmview\.part")
FAILURES = (
    OSError,
    RecursionError,
    ValueError,
    OverflowError,
    TypeError,
    KeyError,
    struct.error,
    zlib.error,
)


def _normal(path):
    flags = getattr(path.lstat(), "st_file_attributes", 0)
    return not (flags & stat.FILE_ATTRIBUTE_REPARSE_POINT or path.is_symlink())


def _write(handle, raw):
    handle.write(PACK.pack(len(raw), sha256(raw).digest()))
    handle.write(raw)


def _read(handle, maximum):
    length, digest = PACK.unpack(handle.read(PACK.size))
    if length > maximum:
        raise ValueError("oversized preview section")
    data = handle.read(length)
    if len(data) != length or sha256(data).digest() != digest:
        raise ValueError("damaged preview")
    return data


def _image(handle):
    w, h = HEADER.unpack(_read(handle, HEADER.size))
    if not 0 < w <= 8192 or not 0 < h <= 8192 or w * h > 16_000_000:
        raise ValueError("invalid preview dimensions")
    pixels = _read(handle, w * h * 4)
    if len(pixels) != w * h * 4:
        raise ValueError("incomplete preview")
    return Image.frombytes("RGBA", (w, h), pixels)


def _trim(root, now):
    files = []
    for path in root.iterdir():
        if not (OWNED.fullmatch(path.name) or TEMP.fullmatch(path.name)):
            continue
        try:
            if not _normal(path) or not path.is_file():
                continue
            entry = path.stat()
            if TEMP.fullmatch(path.name):
                if now - entry.st_mtime > 3600:
                    path.unlink()
            else:
                files.append((entry.st_mtime, path, entry.st_size))
        except OSError:
            continue
    used = 0
    for i, (when, path, n) in enumerate(sorted(files, reverse=True)):
        if i >= 32 or used + n > LIMIT or now - when > AGE:
            try:
                path.unlink()
            except OSError:
                continue
        else:
            used += n


class PreviewStore:
    def __init__(self, root):
        self.root = Path(root)
        self.writer = None
        self.pending = None

    def locate(self, path, *, check=None):
        """Avoid a second scan of huge assets or SQLite's uncommitted side files."""
        try:
            if not 128 * 1024 <= path.stat().st_size <= 256 * 1024**2:
                return None
            if any(Path(str(path) + ext).exists() for ext in ("-wal", "-journal")):
                return None
            if self.root.exists() and not _normal(self.root):
                return None
            key = sha256(CODEC + HEADER.pack(SIDE, _native.ENGINE_VERSION))
            with path.open("rb") as source:
                while part := source.read(1024**2):
                    if check:
                        check()
                    key.update(part)
            return self.root / (key.hexdigest() + ".pmview")
        except OSError:
            return None

    def current_image(self, path):
        # A fast close/reopen can race compression. Retain the one immutable
        # result already owned by the writer, never the previous document.
        pending = self.pending
        if pending and pending[0] == path:
            return pending[1]
        return self.read(path)

    def read(self, path, *, preview=None, session=None, check=None):
        if not path:
            return None
        try:
            if not _normal(self.root) or not _normal(path) or path.stat().st_size > LIMIT:
                return None
            with path.open("rb") as src:
                if _read(src, 80) != path.stem.encode("ascii"):
                    return None
                if preview is None:
                    preview = _image(src)
                else:
                    # Only skip pixels we already verified from this exact object.
                    size = preview.width * preview.height * 4
                    src.seek(2 * PACK.size + HEADER.size + size, 1)
                if session is None:
                    return preview
                doc = session.doc
                if doc.size != preview.size:
                    return None
                meta = json.loads(_read(src, 4 * 1024**2))
                if not isinstance(meta, dict) or meta.get("revision") != doc.version:
                    return None
                result = session.metadata()
                leaves = [n for n in result["layers"] if not n["group"] and not n.get("adjustment")]
                thumbs = meta["thumbs"]
                if not isinstance(thumbs, dict):
                    return None
                for node in leaves:
                    if check:
                        check()
                    thumb = thumbs[node["id"]]
                    if (
                        not isinstance(thumb, str)
                        or not thumb.startswith("data:image/png;base64,")
                        or len(thumb) > 65536
                    ):
                        return None
                    pixels = base64.b64decode(thumb.partition(",")[2], validate=True)
                    with Image.open(io.BytesIO(pixels), formats=("PNG",)) as image:
                        if max(image.size) > 86:
                            return None
                        image.load()
                    node["thumb"] = thumb
                view = self._tracks(src, meta["tracks"], doc, check)
                if src.read(1):
                    return None
                session.views = view
                if view:
                    view.last_frame(preview)
                try:
                    os.utime(path, None)
                except OSError:
                    pass
                return result | {"image": preview, "box": None, "fromCache": True}
        except FAILURES:
            return None

    @staticmethod
    def _tracks(src, entries, doc, check=None):
        if not entries:
            return None
        if not isinstance(entries, list) or not Views.eligible(doc):
            raise ValueError("invalid preview track list")
        views = Views(doc._state)
        for entry in entries:
            if check:
                check()
            if isinstance(entry, str):
                key = entry
                node = doc._state.nodes[key]
            elif (
                isinstance(entry, list)
                and len(entry) == 2
                and all(isinstance(v, str) for v in entry)
                and len(views.archived) < 12
            ):
                key = tuple(entry)
                state = doc._history[key[0]].state
                if not views.supports(state):
                    raise ValueError("invalid preview revision")
                node = state.nodes[key[1]]
            else:
                raise ValueError("invalid preview layer")
            count = node.count
            if key in views.costs or not count:
                raise ValueError("duplicate or empty track")
            budget = MAX_TRACK_BYTES - views.used - 8 * count
            if budget < 4 * count:
                raise ValueError("preview history too large")
            encoded = _read(src, budget + 65536)
            stream = zlib.decompressobj()
            data = stream.decompress(encoded, budget + 1)
            if len(data) > budget or not stream.eof or stream.unused_data:
                raise ValueError("invalid preview track")
            track = _native.ViewTrack(doc.size, views.size)
            track.restore(data, count)
            if isinstance(key, str):
                views.tracks[key] = track
            else:
                views.archived[key] = tuple(node.blocks), track
            views.costs[key] = len(data) + 8 * count
            views.used += views.costs[key]
        return views

    def save(self, path, session, result):
        if not path or (self.writer and self.writer.is_alive()):
            return
        # Do not call back into a mutable canvas or PyO3 cursor from a worker.
        # The display payload is already detached. At most one write is in flight.
        try:
            image = result["image"]
            thumbs = {n["id"]: n["thumb"] for n in result["layers"] if "thumb" in n}
            tracks = {}
            if session.views:
                tracks.update(session.views.tracks)
                tracks.update((key, v[1]) for key, v in session.views.archived.items())
            meta = json.dumps(
                {"revision": session.doc.version, "thumbs": thumbs, "tracks": list(tracks)},
                separators=(",", ":"),
            ).encode()
            if len(meta) > 4 * 1024**2:
                return
            self.root.mkdir(exist_ok=True, parents=True)
            if not _normal(self.root):
                return
            blobs = [track.store() for track in tracks.values()]
            self.writer = Thread(
                target=self._publish,
                args=(path, image, meta, blobs),
                name="PhotoMind previews",
                daemon=True,
            )
            self.pending = path, image
            self.writer.start()
        except FAILURES + (RuntimeError,):
            self.pending = None
            return

    def _publish(self, path, image, meta, blobs):
        tmp = self.root / (uuid4().hex + ".pmview.part")
        try:
            with tmp.open("xb") as dest:
                _write(dest, path.stem.encode("ascii"))
                _write(dest, HEADER.pack(*image.size))
                _write(dest, image.tobytes())
                _write(dest, meta)
                for blob in blobs:
                    _write(dest, zlib.compress(blob, 1))
            if _normal(self.root) and tmp.stat().st_size <= LIMIT:
                os.replace(tmp, path)
                _trim(self.root, time())
        except FAILURES:
            pass
        finally:
            self.pending = None
            try:
                if _normal(self.root):
                    tmp.unlink(missing_ok=True)
            except OSError:
                pass
