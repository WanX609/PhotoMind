"""Single-owner native editor. Only the Windows host can supply file paths.

Requests are local JSON lines. Replies are length-prefixed JSON with optional RGBA bytes. Keep native layers, history, masks
and mark IDs alive in the worker; only display pixels cross into the WebView.
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import os
import struct
import sys
from bisect import bisect_left, bisect_right
from concurrent.futures import CancelledError, ThreadPoolExecutor
from contextlib import nullcontext
from functools import cache
from hashlib import sha256
from itertools import islice
from pathlib import Path
from threading import Event, get_ident

import numpy as np
from impasto import Canvas, ConflictError, ExportError, TechniqueBook
from impasto.files import is_project, project_stamp
from impasto.render import items
from impasto.storage import ReadCache, load, read_continuation, working_copy
from PIL import Image, ImageOps

from . import toolbox
from .changes import STANDBY_BYTES, RecentPaint, Standby
from .playback import Timeline, Views, branch, playback_info
from .previews import PreviewStore

# Limit a single viewport, not the native file format or the headless renderer.
PIXELS = 16_000_000
BUDGET = 384


def _dimensions(w, h):
    if (
        type(w) is not int
        or type(h) is not int
        or not 1 <= w <= 8192
        or not 1 <= h <= 8192
        or w * h > PIXELS
    ):
        raise ValueError("桌面编辑支持单边 1–8192 像素，总计不超过 1600 万像素")


def _png(image):
    data = io.BytesIO()
    image.save(data, "PNG", compress_level=1)
    return "data:image/png;base64," + base64.b64encode(data.getvalue()).decode()


def _decode(source):
    if not isinstance(source, str) or not source.startswith(
        ("data:image/png;base64,", "data:image/webp;base64,")
    ):
        raise ValueError("图层像素格式无效")
    with Image.open(
        io.BytesIO(base64.b64decode(source.partition(",")[2], validate=True)),
        formats=("PNG", "WEBP"),
    ) as image:
        _dimensions(*image.size)
        return image.convert("RGBA")


# Only the desktop process supplies these labels. Never translate names
# already present in the document, or use a display name as an identifier.
_LABELS = json.loads(os.environ.get("PHOTOMIND_EDITOR_LABELS", "{}"))


def _label(key):
    return _LABELS.get(key, key)


@cache
def _layer_notices():
    # Loaded only for a file warning or error, never for ordinary paint. The
    # CLI and SDK retain their stable English diagnostic text.
    return json.loads(Path(__file__).with_name("layer-notices.json").read_bytes())


def _from_image(image, label=None):
    from impasto.profiles import display_rgba

    _dimensions(*image.size)
    dpi = image.info.get("dpi")
    ppi = 72
    if (
        isinstance(dpi, (tuple, list))
        and dpi
        and isinstance(dpi[0], (int, float))
        and 1 <= dpi[0] <= 12000
    ):
        ppi = round(dpi[0])
    doc = Canvas(*image.size, cache_mb=BUDGET, ppi=ppi)
    with doc.edit(_label("打开图像")):
        doc.configure(name=label if label is not None else _label("原图"))
        doc.write(np.asarray(display_rgba(image)))
    return doc


def _from_draft(path):
    if path.stat().st_size > 180_000_000:
        raise ValueError("分层草稿过大")
    record = json.loads(path.read_bytes())
    if record.get("format") not in ("photomind-1", "impasto-ui-1"):
        raise ValueError("请选择 PhotoMind 分层草稿")
    w, h = record["w"], record["h"]
    _dimensions(w, h)
    if not record["layers"] or w * h * len(record["layers"]) > 90_000_000:
        raise ValueError("草稿的图层数量或尺寸无效")
    doc = Canvas(w, h, cache_mb=BUDGET)
    with doc.edit(_label("导入分层草稿")):
        for i, desc in enumerate(record["layers"]):
            if i:
                doc.layer(str(desc["name"]))
            else:
                doc.configure(name=str(desc["name"]))
            image = _decode(desc["c"])
            if image.size != (w, h):
                raise ValueError("图层尺寸不一致")
            doc.write(np.asarray(image), (int(desc.get("x", 0)), int(desc.get("y", 0))))
            mode = desc.get("mode", "normal")
            doc.configure(
                mode="normal" if mode == "source-over" else mode,
                opacity=desc.get("alpha", 100) / 100,
                visible=bool(desc.get("visible", True)),
                locked=bool(desc.get("locked", False)),
            )
    return doc


def _fingerprint(path):
    if not path:
        return None
    try:
        stat = path.stat()
        return stat.st_mtime_ns, stat.st_size, stat.st_ino
    except FileNotFoundError:
        return None


def _from_path(path, *, resident=None):
    if is_project(path):
        doc = Canvas.open(path, cache_mb=BUDGET, _resident=resident)
        _dimensions(*doc.size)
        return doc
    if path.suffix.lower() in (".psd", ".ora"):
        from impasto.layered import read

        sheet = read(path, limit=PIXELS)
        _dimensions(*sheet.state.size)
        return sheet.document(Canvas, cache_mb=BUDGET)
    if path.name.lower().endswith((".photomind.json", ".impasto-ui.json")):
        return _from_draft(path)
    with Image.open(path, formats=("PNG", "JPEG", "WEBP", "GIF", "AVIF", "BMP", "TIFF")) as image:
        _dimensions(*image.size)
        return _from_image(ImageOps.exif_transpose(image))


def _new(body):
    w, h = body["width"], body["height"]
    _dimensions(w, h)
    doc = Canvas(w, h, cache_mb=BUDGET, ppi=body.get("ppi", 72))
    with doc.edit(_label("新建画布")):
        if body.get("background"):
            doc.configure(name=_label("背景"))
            doc.fill(body["background"])
            doc.configure(locked=True)
            doc.layer(_label("图层 1"))
        else:
            doc.configure(name=_label("图层 1"))
    return doc


def _thumbnail_size(doc):
    scale = min(1, 86 / max(doc.size))
    return tuple(max(1, round(d * scale)) for d in doc.size)


def _thumbnail(doc, layer, raw=None):
    # At 86px, a full RGBA export and Lanczos resize dominated pen latency.
    # Use the native, alpha-weighted linear overview even on smaller canvases.
    surface = (
        doc.snapshot(layer=layer)._surface
        if raw is None
        else doc._renderer.draw(doc._state, source=layer, prepared=lambda _: raw)
    )
    size = _thumbnail_size(doc)
    data = surface.overview((0, 0, *doc.size), size, doc._renderer.parallel)
    return Image.frombytes("RGBA", size, data)


def _patch_thumbnail(doc, key, box, previous):
    """The previous icon is for display only. Never feed it into the renderer."""
    icon = _decode(previous)
    if icon.size != _thumbnail_size(doc):
        return _thumbnail(doc, key)

    def cells(n, count, start, end):
        # Match Surface.overview_region's rounded source boundaries. An
        # edge bin needs every source pixel in it, including unchanged ones.
        grid = [(i * n + count // 2) // count for i in range(count + 1)]
        first, last = bisect_right(grid, start) - 1, bisect_left(grid, end)
        return first, last, grid[first], grid[last]

    x, r, left, right = cells(doc.width, icon.width, box[0], box[2])
    y, b, top, bottom = cells(doc.height, icon.height, box[1], box[3])
    raw = doc._renderer.layer(doc._state.nodes[key], (left, top, right, bottom))
    icon.paste(_thumbnail(doc, key, raw).crop((x, y, r, b)), (x, y))
    return icon


def _layer_key(node, size):
    return (size, tuple(id(b) for b in node.blocks), id(node.mask), node.opacity)


def _bounds(doc, layer, count):
    if any(n.adjustment for n in doc._state.nodes.values()):
        return None
    # A gesture may append several strokes, even across page boundaries. Only walk
    # that suffix, never rescan the whole layer or arrange a second full-frame read.
    blocks = doc._state.nodes[layer].blocks
    recent = (
        op.bbox
        for block in reversed(blocks)
        for page in reversed(block.pages)
        for op in reversed(page.ops)
    )
    boxes = islice(recent, count)
    l, t, r, b = next(boxes)
    for x, y, u, v in boxes:
        l, t, r, b = min(l, x), min(t, y), max(r, u), max(b, v)
    l, t, r, b = max(l, 0), max(t, 0), min(r, doc.width), min(b, doc.height)
    return (l, t, r, b) if l < r and t < b else None


def _source_tags(entries):
    """Optional source index convention. Never read or execute a source payload."""
    indexes = {key.rpartition(".source-")[0] for key in entries if ".source-" in key}
    tags = {}
    for index in sorted(indexes):
        data = entries.get(index)
        kind = index.rpartition(".")[2]
        if not data or len(data) > 2 << 20 or len(kind) > 10:
            continue
        try:
            manifest = json.loads(data.decode("utf-8"))
        except (ValueError, RecursionError):
            continue
        if not isinstance(manifest, dict):
            continue
        schema = manifest.get("schema")
        if type(schema) is not int or schema != 1:
            continue
        records = manifest.get("records")
        if not isinstance(records, dict) or len(records) > len(entries):
            continue
        for key, record in records.items():
            if not key.isascii() or not isinstance(record, dict):
                continue
            layer = record.get("layer")
            if (
                isinstance(layer, str)
                and index + ".source-" + sha256(key.encode()).hexdigest() in entries
            ):
                tags.setdefault(layer, kind.upper())
    return tags


class Session:
    def __init__(self, doc, path=None):
        self.doc = doc
        self.path = path
        self.stamp = _fingerprint(path)
        self.saved = doc.version
        self.awaiting_recovery = None
        self.initial = doc.version
        self._buffer_key = object()
        self.recent_paint = RecentPaint()
        self.thumbs = {}
        self.icons = {}
        self._tag_entries = None
        self._tags = {}
        self.trial = self.receipt = None
        self.timeline = None
        self.views = None
        self.view_file = None

    def buffer_key(self, closing=False):
        # A different tab may reuse these exact, native surfaces only after a
        # complete byte-for-byte match and a successful document load. No layer
        # or pixel from a .pmview file ever becomes editable.
        if (
            self.view_file
            and self.path
            and self.initial == self.doc.version == self.saved
            and (closing or not self.doc._redo)
        ):
            return self.view_file, self.initial, self.doc._renderer.size
        return None if closing else (self._buffer_key, self.doc.version)

    def keep_layers(self, *, closing=False, borrow=0):
        key = self.buffer_key(closing)
        if not key or not self.doc._renderer.cache:
            return None
        # Local undo and partial tiles may only follow this very tab. On
        # close/reopen keep the original policy of complete layers only.
        paint = self.recent_paint if key[0] is self._buffer_key and self.recent_paint.used else None
        if not self.views and not paint:
            return None
        return Standby.capture(
            key,
            self.doc,
            self.views.costs if self.views else {},
            paint,
            borrow=0 if closing else borrow,
        )

    def mark_thumbnails(self, result=None):
        previous = self.thumbs
        self.thumbs = {
            key: _layer_key(node, self.doc.size)
            for key, node in self.doc._state.nodes.items()
            if node.children is None and not node.adjustment
        }
        # A receipt contains only changed icons. Retain verified originals
        # for a future full UI sync, even after the raw tiles are evicted.
        self.icons = {
            k: icon
            for k, icon in self.icons.items()
            if k in self.thumbs and previous.get(k) == self.thumbs[k]
        }
        if result:
            self._remember_icons(result)

    def _remember_icons(self, result):
        # Bound encoded UI data, including for projects with thousands of layers.
        for row in result["layers"]:
            key = row["id"]
            if "thumb" in row:
                self.icons.pop(key, None)
                if row["count"] >= 128:
                    self.icons[key] = row["thumb"]
        while len(self.icons) > 64:
            self.icons.pop(next(iter(self.icons)))

    def release_display(self):
        self.recent_paint = RecentPaint()
        self.timeline = None
        if self.views:
            self.views.release()
        self.doc.clear_cache()

    @property
    def saved(self):
        # A title changes the manifest only. It must protect the file on close
        # without adding a fake drawing step or disturbing redo.
        return self._saved if self._saved_names == self.doc._version_names else None

    @saved.setter
    def saved(self, version):
        self._saved = version
        self._saved_names = self.doc._version_names

    def updated(self, doc):
        """Share verified pages, raster caches and unchanged thumbnails across a disk edit."""
        other = Session(doc, self.path)
        if doc._renderer.size != self.doc._renderer.size:
            return other
        for key, node in doc._state.nodes.items():
            previous = self.doc._state.nodes.get(key)
            if not previous or node.children is not None or node.adjustment:
                continue
            # A renderer compares unchanged pages by identity. Only copy the cache
            # entry, never the combined image or the old document's mutable state.
            if key in self.doc._renderer.cache:
                doc._renderer.cache[key] = self.doc._renderer.cache[key]
            if (
                key in self.thumbs
                and previous.opacity == node.opacity
                and previous.mask == node.mask
                and len(previous.blocks) == len(node.blocks)
                and all(
                    a.pages == b.pages for a, b in zip(previous.blocks, node.blocks, strict=True)
                )
            ):
                other.thumbs[key] = _layer_key(node, doc.size)
                if key in self.icons:
                    other.icons[key] = self.icons[key]
        return other

    def info(self):
        return {
            "path": str(self.path) if self.path else None,
            # Windows FILETIME has 100 ns ticks. Keep them in a string so
            # WebView never rounds a file identity to a JavaScript Number.
            "fileStamp": project_stamp(*self.stamp[:2]) if self.stamp else None,
            "saved": self.saved,
            "revision": self.doc.version,
        }

    def metadata(self, parent=None):
        doc = self.doc
        head = doc._history[doc.version]
        if parent is not None and head.parent == parent:
            history = {"append": {"parent": parent, "label": head.label}}
        else:
            chain = branch(doc)
            history = {
                "history": [
                    {"label": doc.version_title(k), "revision": k} for k in chain + doc._redo[::-1]
                ],
                "index": len(chain) - 1,
            }
        layers = doc.layers()
        # Attachment maps are copy-on-write. A brush stroke keeps the same index.
        entries = doc._state.attachments
        if entries is not self._tag_entries:
            self._tags = _source_tags(entries) if entries else {}
            self._tag_entries = entries
        if self._tags:
            for node in layers:
                if tag := self._tags.get(node["id"]):
                    node["sourceTag"] = tag
        for node in layers:
            marks = doc._state.nodes[node["id"]].blocks
            if marks and marks[-1].pages and marks[-1].pages[-1].ops:
                last = marks[-1].pages[-1].ops[-1]
                if last.kind == "stroke":
                    node["pen"] = last.id
        return {
            "size": doc.size,
            "ppi": doc.ppi,
            "blendSpace": doc.composite_space,
            "depth": doc._state.channel_depth,
            "layers": layers,
            "active": doc.active,
            **history,
            "initial": self.initial,
            "versionCount": len(doc._history),
            **self.info(),
        }

    def display(
        self,
        box=None,
        *,
        cached=None,
        force=False,
        paint=True,
        parent=None,
        progress=None,
        previous=None,
    ):
        doc = self.doc
        result = self.metadata(parent)
        if cached and cached["revision"] == doc.version:
            self.mark_thumbnails()
            result["cached"] = True
            return result
        prev = self.thumbs
        composed = None
        if not prev and paint and box is None:
            views = Views(doc._state) if Views.eligible(doc) and not doc._renderer.cache else None
            record = None
            if views:
                views.progress = progress
                record = views.record
                if previous:
                    traces, layers = previous
                    views.inherit(traces)

                    def record(renderer, node):
                        return views.record(renderer, node, layers.get(node.id))

            rows = {row["id"]: row for row in result["layers"]}

            def thumbnail(node, raw):
                rows[node.id]["thumb"] = _png(_thumbnail(doc, node.id, raw))

            composed = doc._renderer.warm_layers(
                (doc._state.nodes[key] for key in rows),
                record=record,
                compose=doc._state,
                visit=thumbnail,
            )
            if views and views.tracks:
                views.progress = None
                views.index_history(doc)
                self.views = views
        keys = {}
        patches = []
        for layer in result["layers"]:
            if doc._renderer.check:
                doc._renderer.check()
            ref = layer["id"]
            node = doc._state.nodes[ref]
            if node.children is not None or node.adjustment:
                continue
            keys[ref] = _layer_key(node, doc.size)
            if force and keys[ref] == prev.get(ref) and ref in self.icons:
                layer["thumb"] = self.icons[ref]
                continue
            if "thumb" not in layer and (force or keys[ref] != prev.get(ref)):
                if (
                    box
                    and paint
                    and not force
                    and ref in prev
                    and ref in self.icons
                    and ref not in doc._renderer.cache
                    and (box[2] - box[0]) * (box[3] - box[1]) * 4 < doc.width * doc.height
                ):
                    patches.append(layer)
                else:
                    layer["thumb"] = _png(_thumbnail(doc, ref))
        self.thumbs = keys
        if paint:
            if doc._renderer.check:
                doc._renderer.check()
            if composed is None:
                image = doc.image(box)
            else:
                pixels = composed.read((0, 0, *doc.size), False, doc._renderer.parallel)
                image = Image.frombytes("RGBA", doc.size, pixels)
            result.update(image=image, box=box)
            if (
                self.views
                and self.views.source is doc._state
                and self.views.terminal is None
                and box is None
            ):
                self.views.last_frame(result["image"])
        # Let the canvas render first, so the thumbnail can share its wet
        # crop instead of forcing a full paint pass on a cache-only reopen.
        for row in patches:
            ref = row["id"]
            row["thumb"] = _png(_patch_thumbnail(doc, ref, box, self.icons[ref]))
        self.icons = {k: v for k, v in self.icons.items() if k in keys}
        self._remember_icons(result)
        return result

    def edit(self, body):
        doc = self.doc
        action = body["kind"]
        layer = body.get("layer")
        args = body.get("args", {})
        box = None
        paint = True
        select = None
        pen = action in ("stroke", "erase")
        prior = doc._renderer.cache.get(layer) if pen else None
        with doc.edit(body["label"]):
            if action in ("stroke", "erase", "toolStroke"):
                clip = body.get("selection")
                with doc.selection(clip) if clip else nullcontext():
                    if action == "toolStroke":
                        count = toolbox.draw_pen(doc, layer, args)
                    else:
                        getattr(doc, action)(layer=layer, **args)
                        count = 1
                box = _bounds(doc, layer, count)
            elif action == "resize":
                _dimensions(args.get("width", doc.width), args.get("height", doc.height))
                before = doc.size
                doc.resize(**args)
                _dimensions(*doc.size)
                if before != doc.size:
                    self.thumbs.clear()
                else:
                    paint = False
            elif action == "configure":
                doc.configure(layer, **args)
                paint = not set(args) <= {"locked", "name"}
            elif action == "add":
                select = doc.layer(args["name"], above=layer)
                paint = False
            elif action == "remove":
                doc.remove_layer(layer)
                select = doc.active
            elif action == "duplicate":
                source = doc._node(layer, paint=True)
                select = doc.layer(source.name + " " + _label("副本"), above=layer)
                ids = [op.id for op in items(source.blocks)]
                if ids:
                    doc.duplicate(ids, layer=select)
                mask = None
                if source.mask is not None:
                    mask = np.frombuffer(source.mask, np.uint8).reshape(doc.height, doc.width)
                doc.configure(
                    select,
                    opacity=source.opacity,
                    visible=source.visible,
                    mode=source.mode,
                    mask=mask,
                    alpha_lock=source.alpha_lock,
                    clip=source.clip,
                )
            elif action == "move":
                doc.transform_layer(layer, translate=args["translate"])
            elif action == "reorder":
                doc.move_layer(layer, parent=args["parent"], index=args["index"])
            elif action == "gray":
                doc.filter("saturation", 0, layer=layer)
            elif action == "text":
                image = _decode(args["image"])
                if image.size != doc.size:
                    raise ValueError("文字尺寸不一致")
                select = doc.layer(args["name"])
                doc.write(np.asarray(image))
            else:
                raise ValueError("不支持这项编辑")
        self.trial = self.receipt = None
        result = self.display(box, paint=paint, parent=body["base"])
        if pen:
            self.recent_paint.remember(doc, layer, box, prior)
            if self.views:
                self.views.remember_edit(doc, layer)
        return result | {"select": select}

    def version_page(self, body):
        doc = self.doc
        start = body.get("offset", 0)
        if focus := body.get("focus"):
            if focus not in doc._history:
                raise ValueError("所选版本已不在该工程中")
            at = next(i for i, k in enumerate(reversed(doc._history)) if k == focus)
            start = (at // 60) * 60
        if type(start) is not int or not 0 <= start <= len(doc._history):
            raise ValueError("无效的版本页")
        keys = islice(reversed(doc._history), start, start + 60)
        return {
            "total": len(doc._history),
            "offset": start,
            "items": [
                {
                    "revision": key,
                    "title": doc.version_title(key),
                    "name": doc._version_names.get(key),
                    "time": doc._history[key].created,
                    "count": len(doc._history) - start - i,
                    "size": doc._size_at(key),
                }
                for i, key in enumerate(keys)
            ],
        }

    def navigate(self, body):
        doc = self.doc
        key = body["revision"]
        ids = branch(doc)
        if key in doc._history:
            _dimensions(*doc._size_at(key))
            if doc._size_at(key) != doc.size:
                self.thumbs.clear()
        mode = body.get("mode", "jump")
        if mode == "name":
            doc.name_version(key, body["name"])
            return self.metadata()
        box = None
        if mode == "restore" and key in doc._history:
            doc.restore(key)
        elif mode == "jump" and (key in ids or key in doc._redo):
            full = ids + doc._redo[::-1]
            end = full.index(key)
            doc._move_history(key, full[end + 1 :][::-1])
            if body.get("partial") is True:
                box = self.recent_paint.move(doc, full, len(ids) - 1, end)
        else:
            raise ConflictError("所选历史已不在当前分支")
        self.trial = self.receipt = None
        return self.display(box)

    def preview(self, body, book):
        self.trial = self.receipt = None
        if len({"action", "recipe", "spec", "options"} & body.keys()) != 1:
            raise ValueError("请选择一个试画工具")
        draft = self.doc.draft()
        with draft.edit(body.get("label", _label("自动铺笔"))):
            if "options" not in body:
                mark_count = toolbox.paint_tool(draft, body, book)
            else:
                options = body["options"]
                if options.keys() - {
                    "budget",
                    "sizes",
                    "brush",
                    "threshold",
                    "protect",
                    "variation",
                    "direction",
                    "seed",
                    "box",
                    "focus",
                }:
                    raise ValueError("不支持的铺笔参数")
                mark_count = len(draft.overpaint(**options))
        if not mark_count:
            raise ValueError("这里没有可画的内容，请检查可见图层和选区")
        result = {"marks": mark_count, "image": draft.image(), "ticket": draft.version}
        self.trial = draft
        return result

    def adopt(self, body):
        draft = self.trial
        if draft is None or body["ticket"] != draft.version:
            raise ConflictError("试画已过期，请重新预览")
        if self.receipt:
            stamps, thumbnails = self.receipt
            if (
                any(_fingerprint(path) != stamp for path, stamp in stamps.items())
                or _fingerprint(self.path) != self.stamp
            ):
                self.trial = self.receipt = None
                raise ConflictError("打开时工程有更新，请重新打开最新版本。")
        self.doc.accept(draft)
        if self.receipt:
            result = self.metadata(parent=body["base"])
            for row in result["layers"]:
                if row["id"] in thumbnails:
                    row["thumb"] = thumbnails[row["id"]]
            self.mark_thumbnails(result)
        else:
            result = self.display(paint=False, parent=body["base"])
        self.trial = self.receipt = None
        return result | {
            "select": self.doc.active,
            "accepted": draft.version,
        }


class VideoJob:
    """One background encode per desktop. No canvas owner or UI locks on this worker."""

    def __init__(self, key, movie, path, body):
        from threading import Event, Thread

        self.key = key
        self.stop = Event()
        self.state = {"status": "running", "percent": 0}
        self.worker = Thread(target=self._run, args=(movie, Path(path), body), name="MP4 export")
        self.worker.start()

    def _run(self, movie, path, body):
        from impasto.video import Cancelled

        def progress(done, total):
            self.state = {"status": "running", "percent": min(99, done * 100 // total)}

        try:
            result = movie.encode(
                path,
                duration=body.get("duration"),
                speed=body.get("speed"),
                resolution=body["resolution"],
                background=body.get("background"),
                overwrite=not body.get("quick", False),
                progress=progress,
                cancel=self.stop,
            )
            self.state = {"status": "done", "file": path.name, **result}
        except Cancelled:
            self.state = {"status": "cancelled"}
        except Exception as exc:  # noqa: BLE001 - surface worker failures to the originating UI
            self.state = {"status": "error", "message": str(exc)[:480]}


def _run_loader(task, *args):
    """Keep abandoned documents out of the Future's cancellation traceback."""
    try:
        return task(*args)
    except CancelledError:
        pass
    # Raise outside the handler so __context__ cannot retain paint workers,
    # surfaces or the owner of this Future. Preserve all real error traces.
    del task, args
    raise CancelledError()


class OpenJob:
    """Build a private document on the loader. Only a finished job may change owner."""

    def __init__(self, path, studio, intent, title, previous=None):
        self.path = path
        self.intent = intent
        self.title = title
        self.stop = Event()
        self.phase = "queued"
        self.counts = {}
        self.total = 0
        self.preview = None
        self.preview_sent = False
        # Recovery snapshots can be the only copy of unsaved work. Never put
        # a presentation copy of them into the general disk preview cache.
        previews = studio.previews if intent in ("project", "liveFork", "refresh") else None
        self.future = studio.loader.submit(
            _run_loader, self._load, previews, studio.resident, previous
        )

    def cancel(self):
        self.stop.set()
        self.future.cancel()

    def report(self):
        data = {"opening": True, "phase": self.phase}
        if self.total:
            data["percent"] = min(99, 100 * sum(self.counts.copy().values()) // self.total)
        if self.intent != "refresh" and self.preview and not self.preview_sent:
            self.preview_sent = True
            data["image"] = self.preview
        return data

    def _check(self):
        if self.stop.is_set():
            raise CancelledError()

    def _progress(self, key, count):
        self._check()
        self.counts[key] = count

    def _load(self, store, resident, previous):
        self._check()
        self.phase = "loading"
        path = self.path
        initial = _fingerprint(path)
        if initial is None:
            raise FileNotFoundError("工程已移动或磁盘已断开，请重新定位文件。")
        cache = store.locate(path, check=self._check) if store else None
        self._check()
        if cache:
            self.preview = store.current_image(cache)
        # Never share a mutable renderer cache with the editor or the next job.
        resident.check = self._check
        try:
            doc = _from_path(path, resident=resident)
        finally:
            resident.check = None
            resident.detach()
        self._check()
        session = Session(doc, path)
        if session.stamp != initial:
            raise ConflictError("打开时工程有更新，请重新打开最新版本。")
        if self.preview:
            pending = store.pending
            if pending and pending[0] == cache:
                # Wait on the loader only. Other documents remain responsive,
                # and cancelling the tab still releases this job immediately.
                for _ in range(40):
                    self._check()
                    store.writer.join(0.05)
                    if not store.writer.is_alive():
                        break
            result = store.read(cache, preview=self.preview, session=session, check=self._check)
            if result:
                session.mark_thumbnails(result)
        else:
            result = None
        if result is None:
            self.phase = "render"
            self.total = (
                sum(n.count for n in doc._state.nodes.values()) if Views.eligible(doc) else 0
            )
            doc._renderer.check = self._check
            try:
                result = session.display(progress=self._progress, previous=previous)
            finally:
                doc._renderer.check = None
        self._check()
        if _fingerprint(path) != initial:
            raise ConflictError("打开时工程有更新，请重新打开最新版本。")
        if cache:
            session.view_file = cache
            if not result.get("fromCache"):
                store.save(cache, session, result)
        return session, result | {"name": path.stem}


class FileReview:
    """One detached trial on the existing loader. Never give a file path to the page."""

    def __init__(self, studio, key, session, path, blend, reference, review=False):
        self.key = key
        self.source = path
        self.stamps = {path: _fingerprint(path)}
        self.original = session.path if review else None
        self.base = session.doc.version
        self.stop = Event()
        self.percent = 0
        draft = session.doc.draft()
        if review:
            request = path.with_suffix(".review.json")
            self.stamps[request] = _fingerprint(request)
            self.stamps[session.path] = session.stamp
            # A private read-only base for the loader. No transfer of autosave,
            # live permits or ownership of the editor's mutable canvas.
            draft._doc_id = session.doc._doc_id
            draft._choices = session.doc._choices.copy()
            draft._file_versions = {session.path: session.doc._file_versions[session.path]}
        self.future = studio.loader.submit(
            _run_loader, self._run, draft, session.thumbs.copy(), blend, reference
        )

    def cancel(self):
        self.stop.set()
        self.future.cancel()

    def _check(self):
        if self.stop.is_set():
            raise CancelledError()

    def _progress(self, done, total):
        self._check()
        self.percent = 10 + 70 * done // total

    def _layers(self, draft, blend):
        from impasto.layered import prepare, summary

        proposal = prepare(
            draft,
            self.source,
            base=self.base,
            blend=blend,
            limit=PIXELS,
            progress=self._progress,
            compose=True,
        )
        if proposal.report["changed"]:
            proposal.apply(draft)
        return summary(proposal.report)

    def _run(self, draft, previous, blend, reference):
        draft._owner = get_ident()
        draft._renderer.check = self._check
        try:
            self._check()
            if self.original:
                from impasto.review import prepare, stage

                report, candidate = prepare(draft, self.original, self.source, check=self._check)
                report.pop("ticket")  # Only the exact in-memory trial can be adopted here.
                if report["violations"]:
                    return (
                        draft,
                        {},
                        {"report": report, "file": self.source.name, "image": candidate.image()},
                    )
                if report["changed"]:
                    draft._renderer.check = None
                    draft = stage(draft, candidate, report["task"])
                    draft._renderer.check = self._check
            elif reference:
                report = draft.match_colors(self.source, base=self.base)
            else:
                report = self._layers(draft, blend)
            result = {"report": report, "file": self.source.name}
            thumbs = {}
            if report["changed"]:
                self.percent = 80
                self._check()
                preview = Session(draft)
                preview.thumbs = previous
                data = preview.display()
                thumbs = {row["id"]: row["thumb"] for row in data["layers"] if "thumb" in row}
                result.update(ticket=draft.version, image=data["image"])
            self._check()
            return draft, thumbs, result
        finally:
            draft._renderer.check = None

    def finish(self, session):
        draft, thumbs, result = self.future.result()
        if (
            session.doc.version != self.base
            or session.trial
            or any(_fingerprint(path) != stamp for path, stamp in self.stamps.items())
            or self.original
            and (session.path != self.original or session.saved != self.base)
        ):
            raise ConflictError("试画已过期，请重新预览")
        if "ticket" in result:
            draft._owner = get_ident()
            session.trial = draft
            session.receipt = self.stamps, thumbs
        return result


class Studio:
    """One process per app window. Document identifiers carry no filesystem authority."""

    def __init__(self, workspace, gallery=None, recovery=None):
        self.recovery = recovery
        self.workspace = Path(workspace).resolve()
        self.gallery = Path(gallery) if gallery else None
        self.samples = json.loads((self.gallery / "samples.json").read_bytes()) if gallery else {}
        self.sessions = {}
        self.active = None
        self.video = None
        self.exporting = None
        self.opening = {}
        self.receiving = None
        self.loader = ThreadPoolExecutor(max_workers=1, thread_name_prefix="PhotoMind open")
        # Retain one verified document between quick closes and reopens.
        # Its rendered tiles are always detached when the load finishes.
        self.resident = ReadCache(budget=128 * 1024**2)
        self.previews = PreviewStore(recovery.root.parent / "PreviewCache") if recovery else None
        self.standby = None

    def _resume_layers(self, session):
        if not self.standby or self.standby.key != session.buffer_key():
            return
        self.standby.restore(session.doc)
        if self.standby.paint:
            session.recent_paint = self.standby.paint
        self.standby = None

    def _spare(self, key, incoming=None):
        current = self.sessions.get(key) or incoming
        if not current:
            return 0
        renderer = current.doc._renderer
        return max(0, renderer.budget - renderer.cached_bytes - current.recent_paint.used)

    def _limit_memory(self, incoming=None):
        # One active viewport, plus at most 144 MiB of recently used dormant
        # stroke data. Old tabs retain their document and playback position.
        remaining = 144 * 1024**2
        for uid, session in reversed(self.sessions.items()):
            if uid == self.active or not session.views:
                continue
            size = session.views.used + 4 * session.views.size[0] * session.views.size[1]
            if size > remaining:
                session.views = None
            else:
                remaining -= size
        if self.standby:
            # Spare tiles may borrow unused space, never displace an active
            # layer or a paused viewport. The existing total cap is unchanged.
            spare = self._spare(self.active, incoming)
            limit = min(remaining + spare, max(STANDBY_BYTES, spare))
            if not self.standby.trim(limit):
                self.standby = None

    def _activate(self, key, incoming=None):
        if key != self.active:
            previous = self.sessions.get(self.active)
            if key in self.sessions:
                self.sessions[key] = self.sessions.pop(key)
                self._resume_layers(self.sessions[key])
            if previous:
                # One shared working set. A small reference canvas can borrow
                # the free part of the active tile budget. Opening another
                # large document or closing the canvas gives that space back.
                self.standby = (
                    previous.keep_layers(borrow=self._spare(key, incoming)) or self.standby
                )
                previous.release_display()
            self.active = key
            self._limit_memory(incoming)

    def _open_poll(self, key, has_preview):
        job = self.opening.get(key)
        if not job:
            raise ValueError("打开已取消")
        if not job.future.done():
            return job.report()
        del self.opening[key]
        session, result = job.future.result()
        # The single writer changes here. No loader or other worker touches
        # this document once its Future has completed.
        session.doc._owner = get_ident()
        if _fingerprint(job.path) != session.stamp:
            raise ConflictError("打开时工程有更新，请重新打开最新版本。")
        if job.intent == "refresh":
            source = self.sessions[key]
            if source.path != session.path or source.doc.version != source.saved or source.trial:
                raise ConflictError("本地有新的修改，已保留当前工程。")
        elif job.intent != "project":
            session.path = session.stamp = session.saved = None
            result.update(name=job.title, path=None, fileStamp=None, saved=None)
            if job.intent == "import":
                result["interchange"] = session.doc.import_report
            elif job.intent == "liveFork":
                self._accept_recovery(key, session, "recoverAgent", job.path, job.title)
            else:
                session.awaiting_recovery = (job.intent, job.path, job.title)
        self.sessions[key] = session
        if (
            has_preview
            and job.preview_sent
            and result.get("fromCache")
            and result.get("image") is job.preview
        ):
            result.pop("image")
            result["previewReady"] = True
        if self.active != key:
            session.release_display()
            self._limit_memory()
        elif result.get("fromCache"):
            self._resume_layers(session)
        return result

    def _register(self, key, doc, path=None, sample=None, preview=None):
        session = Session(doc, path)
        self._activate(key, session if not path and not sample else None)
        # The visible live frame can cover a cold render only for the saved
        # revision we just read. It never enters the document or native cache.
        if path and preview == doc.version:
            result = session.metadata() | {"loading": True}
        else:
            result = session.display(cached=sample)
        self.sessions[key] = session
        return result

    def _accept_recovery(self, key, session, mode, source, title):
        # Until the UI has decoded the pixels, a failure to open is never a discard.
        doc = session.doc
        if self.recovery:
            if mode == "recover":
                self.recovery.resume(key, doc, source, title)
            else:
                self.recovery.changed(key, session, title)
        doc._file_versions.clear()
        doc._live_path = None
        session.awaiting_recovery = None

    def _fresh(self, s):
        if not s.path:
            return {"changed": False}
        stamp = _fingerprint(s.path)
        if stamp == s.stamp:
            return {"changed": False}
        if stamp is None:
            return {"changed": True, "missing": True}
        if s.doc.version != s.saved or s.trial is not None:
            return {"changed": True, "conflict": True}
        return {"changed": True}

    def request(self, cmd, key, body=None, path=None):
        if cmd == "recoveryState":
            return self.recovery.state(key) if self.recovery else {}
        result = self._request(cmd, key, body, path)
        if self.standby and cmd not in ("status", "frame", "timeline", "endReplay"):
            self._limit_memory()
        if self.recovery:
            if cmd in ("edit", "adopt", "navigate", "paste", "copyRegion", "versionCopy") or (
                cmd in ("open", "openPoll") and "interchange" in result
            ):
                self.recovery.changed(
                    key, self.sessions[key], result.get("name") or (body or {}).get("title")
                )
            elif cmd in ("close", "save", "agentSave"):
                self.recovery.release(
                    key, preserve=cmd == "close" and bool((body or {}).get("failedOpen"))
                )
        if cmd in ("receivePoll", "open", "openPoll"):
            name = "report" if cmd == "receivePoll" else "interchange"
            if (report := result.get(name)) and report.get("warnings"):
                notice = _layer_notices()
                result[name] = {
                    **report,
                    "warnings": [notice.get(w, w) for w in report["warnings"]],
                }
        return result

    def _request(self, cmd, key, body=None, path=None):
        body = body or {}
        s = self.sessions.get(key)
        if cmd == "openStart":
            path = Path(path).resolve()
            intent = body.get("intent", "project")
            valid = (
                path.suffix.lower() in (".psd", ".ora") if intent == "import" else is_project(path)
            )
            if key in self.opening or s or not valid:
                raise ValueError("请使用新标签打开原生工程")
            if len(self.opening) >= 12:
                raise ValueError("请等待当前工程加载完成后再试。")
            if intent not in ("project", "liveFork", "recover", "recoverAgent", "import"):
                raise ValueError("无法识别打开方式")
            title = (body.get("title") or path.stem)[:150]
            self._activate(key)
            self.opening[key] = OpenJob(path, self, intent, title)
            return {
                "opening": True,
                "path": str(path) if intent == "project" else None,
                "name": title,
            }
        if cmd in ("openPoll", "reloadPoll", "reloadCancel"):
            job = self.opening.get(key)
            if not job or (cmd != "openPoll") != (job.intent == "refresh"):
                raise ValueError("打开已取消")
            if cmd == "reloadCancel":
                self.opening.pop(key).cancel()
                return {}
            return self._open_poll(key, body.get("previewReceived") is True)
        if cmd in ("exportStatus", "exportCancel", "videoStatus", "videoCancel"):
            # A job owns a frozen revision, independent of the editor currently
            # being reloaded. Status and cancellation must survive that reload.
            job = self.video if cmd.startswith("video") else self.exporting
            if not job or job.key != key:
                raise ValueError("该导出任务已结束")
            if cmd.endswith("Cancel"):
                job.stop.set()
            return job.state
        if key in self.opening and cmd != "close":
            raise ValueError("正在打开工程")
        if cmd == "recoveryReady":
            if not s or not s.awaiting_recovery:
                raise ValueError("恢复记录无效")
            mode, source, title = s.awaiting_recovery
            self._accept_recovery(key, s, mode, source, title)
            return {}
        if s and s.awaiting_recovery and cmd != "close":
            raise ValueError("正在打开恢复副本")
        if cmd in ("exportStart", "exportFile"):
            from .exports import ExportJob

            if self.exporting and self.exporting.worker.is_alive():
                raise ValueError("已有图片正在导出")
            if cmd == "exportStart":
                if not s or body.get("base") != s.doc.version:
                    raise ConflictError("当前工程已变化，请重新导出")
                self.exporting = ExportJob(key, path, body, document=s.doc)
            else:
                self.exporting = ExportJob(key, path, body, source=body["source"])
            return {"status": "running", "percent": 0}
        if cmd == "validateProject":
            _from_path(Path(path))
            return {}
        if cmd == "projectCopy":
            from impasto.storage import FORMAT, save

            source = Path(body["source"]).resolve()
            if not is_project(source) or not is_project(Path(path)):
                raise ValueError("需要原生工程")
            if s:
                if s.path != source:
                    raise ConflictError("工程位置已改变")
                # Include committed edits, even when the artist has not saved the original.
                s.doc._idle()
                save(s.doc, Path(path), copy_format=FORMAT)
            else:
                doc = _from_path(source)
                working_copy(doc, source, Path(path))
            return {"revision": s.doc.version if s else doc.version}
        if cmd == "discardAll":
            # Validate the entire group before retiring a single checkpoint. If a
            # canvas changed, all sessions and their rescue copies stay usable.
            targets = body["documents"]
            keys = {item["id"] for item in targets}
            for item in targets:
                session = self.sessions.get(item["id"])
                if not session or session.doc.version != item["revision"] or session.trial:
                    raise ConflictError("画布有新的修改，请重新检查。")
            if self.recovery:
                for uid in keys:
                    self.recovery.release(uid)
            return {}
        if cmd == "close":
            if job := self.opening.pop(key, None):
                job.cancel()
            if self.receiving and self.receiving.key == key:
                self.receiving.cancel()
                self.receiving = None
            if self.video and self.video.key == key and self.video.worker.is_alive():
                raise ValueError("请先取消视频导出，或等待导出完成")
            if s:
                if self.standby and (
                    self.standby.key[0] is s._buffer_key
                    or (
                        self.standby.key == s.buffer_key(closing=True)
                        and not self.standby.trim(STANDBY_BYTES)
                    )
                ):
                    self.standby = None
                self.standby = s.keep_layers(closing=True) or self.standby
                s.doc.clear_cache()
                self.sessions.pop(key)
            if self.active == key:
                self.active = None
            return {}
        if cmd == "new":
            return self._register(key, _new(body))
        if cmd == "sample":
            name = body["name"]
            sample = self.samples[name]
            doc = Canvas.open(self.gallery / (name + ".impasto"), cache_mb=BUDGET)
            return self._register(key, doc, sample=sample)
        if cmd in ("recover", "recoverAgent"):
            path = Path(path).resolve()
            doc = _from_path(path)
            session = Session(doc)
            session.saved = None
            result = session.display()
            self._activate(key)
            title = str(body.get("title", _label("恢复的工程")))[:150]
            if body.get("stage"):
                session.awaiting_recovery = (cmd, path, title)
            else:
                self._accept_recovery(key, session, cmd, path, title)
            self.sessions[key] = session
            return result | {"name": title}
        if cmd == "open":
            path = Path(path).resolve()
            doc = _from_path(path)
            native = path if is_project(path) else None
            result = self._register(key, doc, native, preview=body.get("preview"))
            if not native and getattr(doc, "import_report", None):
                self.sessions[key].saved = result["saved"] = None
                result["interchange"] = doc.import_report
            return result | {"name": path.stem}
        if cmd == "paste":
            result = self._register(key, _from_image(_decode(body["image"])))
            self.sessions[key].saved = result["saved"] = None
            return result
        if cmd == "versionCopy":
            original = self.sessions[body["source"]].doc
            if key in self.sessions or body["base"] != original.version:
                raise ConflictError("工程已变化，请重新选择版本")
            _dimensions(*original._size_at(body["revision"]))
            result = self._register(key, original.fork(body["revision"]))
            self.sessions[key].saved = result["saved"] = None
            return result
        if cmd == "copyRegion":
            source = self.sessions[body["source"]].doc
            if body["base"] != source.version:
                raise ConflictError("画布已变化，请重新选取")
            image = source.image(body.get("box"))
            if body.get("mirror"):
                image = ImageOps.mirror(image)
            result = self._register(key, _from_image(image, _label("合并副本")))
            self.sessions[key].saved = result["saved"] = None
            return result
        if cmd in toolbox.LIBRARY:
            return toolbox.library(self.workspace, s, cmd, body, path)
        if s is None:
            raise ValueError("项目未打开")
        if cmd == "status":
            return self._fresh(s)
        if cmd == "reload":
            if not s.path or s.trial or s.doc.version != s.saved:
                raise ConflictError("有未保存的修改，请先另存为新工程")
            if body.get("backgroundOpen"):
                if len(self.opening) >= 12:
                    raise ValueError("请等待当前工程加载完成后再试。")
                # Keep the last working document until the changed file is fully
                # validated, rendered and still current. No editor is shared.
                previous = None
                if s.views:
                    # No cursor is live while the loader borrows these buffers.
                    # A tab switch may now safely drop the old renderer.
                    s.views.release()
                    previous = s.views, s.doc._renderer.cache.copy()
                self.opening[key] = OpenJob(s.path, self, "refresh", s.path.stem, previous)
                return {"opening": True}
            doc = load(Canvas, s.path, reuse=s.doc, cache_mb=BUDGET)
            _dimensions(*doc.size)
            doc._live_path, doc._live_saved = s.path, doc.version
            self._activate(key)
            updated = s.updated(doc)
            result = updated.display()
            self.sessions[key] = updated
            return result
        if cmd == "sync":
            return s.display(force=True)
        if cmd == "discard":
            if s.trial and s.trial.version == body.get("ticket"):
                s.trial = s.receipt = None
            return {}
        if cmd in ("receivePoll", "receiveCancel"):
            job = self.receiving
            if not job or job.key != key:
                raise ValueError("打开已取消")
            if cmd == "receiveCancel":
                self.receiving = None
                job.cancel()
                return {}
            if not job.future.done():
                return {"working": True, "percent": job.percent}
            self.receiving = None
            return job.finish(s)
        if cmd == "endReplay":
            s.timeline = None
            if s.views:
                s.views.release()
            return {}
        if body.get("base") != s.doc.version:
            raise ConflictError("当前工程已变化，操作已停止")
        self._activate(key)
        if cmd == "receiveStart":
            if self.receiving or s.trial:
                raise ValueError("请先采用或取消试画")
            if self._fresh(s)["changed"]:
                raise ConflictError("打开时工程有更新，请重新打开最新版本。")
            review = body.get("review") is True
            if review and (not s.path or s.saved != s.doc.version or Path(path).is_symlink()):
                raise ConflictError("请先保存并同步工程，已保留现有修改")
            self.receiving = FileReview(
                self,
                key,
                s,
                Path(path).resolve(),
                body.get("blend", "project"),
                body.get("reference") is True,
                review,
            )
            return {"working": True}
        if cmd in ("agentInfo", "agentDraft", "agentFinish", "reviewDraft"):
            if not s.path or s.trial or self._fresh(s)["changed"]:
                raise ConflictError("请先保存并同步工程，已保留现有修改")
            if cmd == "agentInfo":
                return {"document": s.doc._doc_id, "key": toolbox.agent_key(s)}
            if s.doc.version != s.saved:
                raise ConflictError("请先保存工程")
            if cmd == "reviewDraft":
                from impasto.review import issue_saved

                return issue_saved(s.doc, s.path, **body)
            if cmd == "agentDraft":
                preview = None
                if body.get("attach"):
                    preview = _png(s.doc.image(body.get("box"), max_side=640))
                working_copy(s.doc, s.path, Path(path))
                return {"revision": s.doc.version, "size": s.doc.size, "preview": preview}
            candidate = read_continuation(s.doc, s.path, Path(path), cache_mb=BUDGET)
            if candidate is None:
                return {"changed": False}
            # Render and validate before attempting a guarded save. If another
            # writer won, both its file and the detached candidate stay intact.
            _dimensions(*candidate.size)
            next_session = s.updated(candidate)
            data = next_session.display()
            candidate.save(s.path)
            next_session.stamp = _fingerprint(s.path)
            self.sessions[key] = next_session
            return {**data, **next_session.info(), "changed": True}
        if cmd == "warm":
            s.doc.snapshot()
            return {}
        if cmd == "extractBrush":
            return TechniqueBook.brush_spec(s.doc, body["mark"])
        if cmd == "edit":
            return s.edit(body)
        if cmd == "navigate":
            return s.navigate(body)
        if cmd == "preview":
            return s.preview(body, toolbox.book_for(self.workspace, s, body.get("scope")))
        if cmd == "toolTargets":
            return toolbox.tool_targets(s.doc, body["op"])
        if cmd == "inspectTool":
            return toolbox.inspect_tool(s.doc, body)
        if cmd == "adopt":
            return s.adopt(body)
        if cmd == "agentSave":
            from impasto.projects import new_project

            if s.path is not None:
                raise ValueError("当前工程已有保存位置")
            with new_project(
                body.get("name"), body.get("agent") or "other", root=path or self.workspace
            ) as dest:
                return self.request("save", key, body, dest)
        if cmd == "save":
            dest = Path(path).resolve() if path else s.path
            if not dest or not is_project(dest):
                raise ValueError("请选择 .photomind 或 .impasto 工程")
            if s.path == dest and s.stamp and not dest.exists():
                raise ConflictError("磁盘上的工程已移动，请使用另存为")
            s.doc.save(dest)
            s.path = dest
            s.saved = s.doc.version
            s.stamp = _fingerprint(dest)
            return s.info()
        if cmd == "preflight":
            return s.doc.export_info(
                body["format"], policy="merge", psd_depth=body.get("psd_depth")
            )
        if cmd == "deliver":
            result = s.doc.deliver(path, policy=body.get("policy", "strict"))
            return {"folder": str(path), "count": result["psd"]["layer_count"]}
        if cmd == "videoInfo" or (cmd == "export" and body.get("format") == "mp4"):
            from impasto.video import Movie

            if self.video and self.video.worker.is_alive():
                raise ValueError("已有视频正在导出")
            movie = Movie(s.doc)
            if cmd == "videoInfo":
                rates = (0.25, 0.5, 0.75, 1, 1.25, 1.5, 2, 3, 4, 8, 16, 32, 64)
                return {
                    **movie.info(),
                    "speeds": [
                        [rate, frames]
                        for rate in rates
                        if (frames := movie.speed_frames(rate)) is not None
                    ],
                    "fullFrames": movie.timing(0, None)[0],
                }
            if not path or Path(path).suffix.lower() != ".mp4":
                raise ValueError("请选择 MP4 文件")
            self.video = VideoJob(key, movie, path, body)
            return {"status": "running", "percent": 0}
        if cmd == "export":
            if not path:
                raise ValueError("请选择导出位置")
            dest = Path(path)
            options = {"psd_depth": body.get("psd_depth")}
            if dest.suffix.lower() in (".jpg", ".jpeg"):
                options["background"] = "white"
            s.doc.export(
                dest,
                policy=body.get("policy", "strict"),
                output_size=body.get("output_size"),
                **options,
            )
            return {"file": dest.name}
        if (
            cmd in ("frame", "historyFrame")
            and body.get("viewport") is True
            and not s.views
            and self.previews
            and s.view_file
            and s.doc.version == s.initial
        ):
            # A discarded acceleration index may be rebuilt from a disposable
            # file. The actual document and its editor pixels stay untouched.
            self.previews.read(s.view_file, session=s)
            if not s.views:
                s.view_file = None
        if cmd == "timeline":
            s.timeline = Timeline(s.doc)
            info = playback_info(s.timeline)
            if s.views or s.view_file:
                info["ahead"] = True
            return info
        if cmd == "frame":
            # Inactive tabs release their renderer. A resumed player can
            # rebuild it only after the revision guard above has succeeded.
            if not s.timeline and body.get("resume") is True:
                s.timeline = Timeline(s.doc)
            if not s.timeline or s.timeline.revision != s.doc.version:
                raise ConflictError("回放已关闭，请重新打开")
            if (
                body.get("displayed") is True
                and type(body["index"]) is int
                and body["index"] == s.timeline.count > 0
            ):
                # The desktop already holds the full, revision-checked composite.
                # Return only the cursor for the last mark, even after a new edit.
                *_, op = s.timeline.position(body["index"])
                return {
                    "displayed": True,
                    "label": s.timeline.mark_label(op),
                    "focus": op.bbox if op else None,
                    "size": s.doc.size,
                }
            if s.views and body.get("viewport") is True:
                label, image = s.views.frame(s.timeline, body["index"], ahead=body.get("ahead"))
            else:
                label, image = s.timeline.frame(body["index"])
            return {
                "label": label,
                "image": image,
                "focus": image.info["focus"],
                "size": image.info["extent"],
            }
        if cmd == "versionPage":
            return s.version_page(body)
        if cmd == "historyFrame":
            if body["revision"] == s.doc.version:
                if body.get("displayed") is True:
                    return {"displayed": True, "size": s.doc.size}
                return {"image": s.doc.image(max_side=1152)}
            if s.views and body.get("viewport") is True:
                state = s.doc._history[body["revision"]].state
                if s.views.supports(state):
                    return {"image": s.views.render(state, head=s.doc._state)}
            return {"image": s.doc.image(revision=body["revision"], max_side=1152)}
        raise ValueError("未知的编辑请求")


def write_reply(stream, result):
    """Only small thumbnails use data URLs. Send a straight-alpha display buffer separately."""
    payload = result.get("data")
    image = payload.get("image") if payload else None
    updates = b""
    if image is not None:
        if image.mode != "RGBA":
            raise ValueError("expected RGBA pixels")
        result = {**result, "data": {**payload, "image": image.size}}
        if packet := image.info.get("replay_packet"):
            result["data"]["steps"], updates = packet
    meta = json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    pixels = image.tobytes() if image is not None else b""
    stream.write(struct.pack("<II", len(meta), len(pixels) + len(updates)))
    stream.write(meta)
    if pixels:
        stream.write(pixels)
    if updates:
        stream.write(updates)
    stream.flush()


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--gallery", required=True, type=Path)
    parser.add_argument("--recovery", type=Path)
    args = parser.parse_args()
    from .recovery import Recovery

    recovery = Recovery(args.recovery) if args.recovery else None
    app = Studio(args.workspace, args.gallery, recovery)
    try:
        for line in sys.stdin:
            try:
                data = json.loads(line)
                result = {
                    "ok": True,
                    "data": app.request(
                        data["cmd"], data["doc"], data.get("body"), data.get("path")
                    ),
                }
            except Exception as exc:  # noqa: BLE001 - report one rejected request without terminating other projects
                message = _layer_notices().get(str(exc), str(exc))
                if isinstance(exc, ConflictError) and message.startswith(
                    ("file changed", "target exists", "another writer")
                ):
                    message = (
                        "目标工程已存在或已被其他程序更新。请另存为新文件，或重新打开最新工程。"
                    )
                if isinstance(exc, ExportError):
                    message = (
                        _label("该格式无法完整保留这些图层，请保留原工程或改用 PNG。") + message
                    )
                result = {"ok": False, "error": message[:480], "type": type(exc).__name__}
            write_reply(sys.stdout.buffer, result)
            del result
    finally:
        for job in app.opening.values():
            job.cancel()
        if app.receiving:
            app.receiving.cancel()
        app.loader.shutdown(wait=False, cancel_futures=True)
        if app.video:
            app.video.stop.set()
        if app.exporting:
            app.exporting.stop.set()
        if recovery:
            recovery.flush()


if __name__ == "__main__":
    run()
