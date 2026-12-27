"""Single-writer document, immutable operations, undo paths, and scoped batch replacement."""

from __future__ import annotations

import json
import logging
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

import numpy as np
from PIL import Image

from . import live
from ._native import Surface
from .brush import LAYER_MODES
from .model import (
    STAMP,
    ConflictError,
    Layer,
    Recording,
    Revision,
    State,
    check_ppi,
    history_rows,
    uid,
    version_title,
)
from .render import Renderer, items


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def mask_bytes(mask, size):
    if mask is None:
        return None
    if isinstance(mask, Image.Image):
        mask = np.asarray(mask.convert("L"))
    a = np.asarray(mask)
    if a.shape != size[::-1]:
        raise ValueError(f"mask must have shape {size[::-1]}")
    if a.dtype == np.bool_:
        a = a.astype("u1") * 255
    if a.dtype != np.uint8:
        raise TypeError("mask must be uint8 or boolean")
    return a.tobytes()


@dataclass
class Batch:
    id: str
    layer: str
    name: str
    revision: str | None = None
    replayed: bool = False
    replaced_ids: tuple[str, ...] = ()


def _request_hash(target, name, marks, *, legacy=False):
    h = sha256(json.dumps([target, name]).encode())
    resources = {}

    def digest(value, encode):
        if value is None:
            return b""
        key = id(value)
        if key not in resources:
            resources[key] = sha256(encode(value)).digest()
        return resources[key]

    for op in marks:
        # The same producer may allocate new object IDs on retry.
        h.update(json.dumps([op.kind, op.args, op.lock], separators=(",", ":")).encode())
        if legacy:
            brush, selection = op.brush.pack() if op.brush else b"", op.selection or b""
        else:
            brush = digest(op.brush, type(op.brush).pack) if op.brush else b""
            selection = digest(op.selection, bytes)
        for buf in (op.data, brush, selection):
            h.update(len(buf).to_bytes(8, "little"))
            h.update(buf)
    return h.hexdigest() if legacy else "2/" + h.hexdigest()


class Document:
    def __init__(
        self,
        width: int,
        height: int,
        *,
        tile_size: int = 128,
        ppi: int = 72,
        parallel: bool = True,
        cache_mb: int = 512,
    ):
        Surface(width, height, tile_size)  # validate once before creating any history
        self.width = width
        self.height = height
        self.size = width, height
        self._renderer = Renderer(width, height, tile_size, parallel, cache_mb)
        self._doc_id = uid()
        initial = Layer(uid(), "Paint")
        self._state = State(
            [initial.id], {initial.id: initial}, initial.id, size=self.size, ppi=check_ppi(ppi)
        )
        self._head = uid()
        self._history = {self._head: Revision(self._head, None, "New canvas", _now(), self._state)}
        self._redo = []
        self._requests = {}
        self._choices = {}
        self._version_names: dict[str, str] = {}
        self._selection = None
        self._in_edit = False
        self._pending = None
        self._owner = threading.get_ident()
        self._epoch = 0
        self._auto = None
        self._file_versions = {}
        self._viewers = set()
        self._timing = bytearray()
        self._edit_label = ""
        self._live_source = "Python"
        self._live_trial = False
        self._live_preview = None
        self._live_path = self._live_saved = None
        self._live_generation = 0
        self._live_permit = None
        self._live_saved_at = 0
        self._live_file_stamp = ""

    @property
    def _state(self):
        return self._current

    @_state.setter
    def _state(self, state):
        # Undo, redo, retry, trial acceptance and rollback all use this path.
        # Renderer caches and in-progress selections are canvas-sized.
        if state.size != self.size:
            self._renderer = self._renderer.for_size(state.size)
            self.width, self.height = self.size = state.size
            self._selection = None
        self._current = state

    @property
    def ppi(self):
        return self._state.ppi

    @property
    def composite_space(self):
        """Layer blend space. Brush math always uses linear light."""
        return self._state.composite_space

    def _size_at(self, revision):
        return self.size if revision is None else self._history[revision].state.size

    def resize(self, width=None, height=None, *, mode="image", anchor="center", ppi=None):
        """Scale editable art (image), change the boundary (canvas), or set only print PPI.

        A single image dimension keeps the aspect ratio. Canvas anchors are
        top-left, top, top-right, left, center, right, bottom-left, bottom, bottom-right.
        """
        from .resizing import resize_state

        self._check_owner()
        self._ordinary()
        if self._selection is not None:
            raise ValueError("finish the active selection before resizing the canvas")
        for n in (width, height):
            if n is not None and (type(n) is not int or not 1 <= n <= 32768):
                raise ValueError("width and height must be integer pixels in 1..32768")
        if mode == "image":
            if width is not None and height is None:
                height = max(1, round(self.height * width / self.width))
            if height is not None and width is None:
                width = max(1, round(self.width * height / self.height))
        size = (width or self.width, height or self.height)
        ppi = self.ppi if ppi is None else check_ppi(ppi)
        Surface(*size, self._renderer.size[2])
        resized = resize_state(self._state, size, mode, anchor, ppi)
        if size == self.size and self.ppi == ppi:
            return
        label = (
            "Print resolution"
            if size == self.size
            else "Canvas size"
            if mode == "canvas"
            else "Image size"
        )
        with self._change(label):
            self._state = resized

    def viewer(self, **options):
        """Serve a live, read-only studio on localhost. Close it or use a with block."""
        from .viewer import Viewer

        return Viewer(self, **options)

    def _notify(self, status, *, appended=0, reset=False):
        # No rendering or network access on the writer. Retried producers are
        # evaluated against a historical input, which must never go live.
        if live._ENABLED:
            live.publish(self, status, appended=appended, reset=reset)
        self._notify_viewers(status)

    def _notify_viewers(self, status):
        if self._viewers and not (self._pending and self._pending[0].replayed):
            for viewer in tuple(self._viewers):
                try:
                    viewer._publish(self, status)
                except Exception:
                    # A broken monitor must not undo a committed autosave.
                    logging.getLogger(__name__).debug("Viewer notification failed", exc_info=True)
                    viewer.notice = "本次预览失败，等待下一次更新"

    @property
    def version(self) -> str:
        return self._head

    @property
    def active(self) -> str:
        """Default target layer ID. Pass layer= explicitly for scripts spanning multiple layers."""
        return self._state.active

    def _check_owner(self):
        if threading.get_ident() != self._owner:
            raise RuntimeError(
                "Use a snapshot in other threads. Document writes require the owner thread."
            )

    def _idle(self):
        self._check_owner()
        if self._in_edit:
            raise RuntimeError("commit or abort the current edit first")

    def _ordinary(self):
        if self._pending is not None:
            raise RuntimeError("a generation batch may only append drawing operations")

    def _writable(self):
        if self._live_permit is not None:
            self._live_permit.check()

    def _commit(self, label, *, origin=None, request=None, digest=None, runs=()):
        self._writable()
        entries = self._state.attachments
        if entries and entries is not self._history[self._head].state.attachments:
            from .attachments import check_commit

            check_commit(self._history, entries)
        head = uid()
        previous = self._head
        old_redo = self._redo
        self._history[head] = Revision(
            head,
            previous,
            label,
            _now(),
            self._state,
            origin,
            request,
            digest,
            runs,
            bytes(self._timing),
        )
        self._head = head
        self._redo = []
        if request:
            self._requests[request] = head
        self._epoch += 1
        try:
            if self._auto:
                self.save(self._auto)
        except BaseException:
            del self._history[head]
            self._head = previous
            self._redo = old_redo
            if request:
                del self._requests[request]
            raise
        self._notify("committed")

    @contextmanager
    def edit(self, label="Edit", *, base=None):
        """Group writes as one undoable action. An exception aborts the entire edit."""
        self._idle()
        self._writable()
        if base is not None and base != self.version:
            raise ConflictError("stale base revision")
        before = self._state
        self._state = before.clone()
        self._edit_label = str(label)
        self._runs = []
        self._in_edit = True
        try:
            yield self
            self._in_edit = False
            self._commit(str(label), runs=tuple(self._runs) if len(self._runs) > 1 else ())
        except BaseException:
            self._state = before
            self._epoch += 1
            self._notify("rollback")
            raise
        finally:
            self._in_edit = False
            self._runs = []
            self._timing.clear()
            self._live_preview = None

    @contextmanager
    def _change(self, label, *, appended=0):
        self._check_owner()
        self._writable()
        if self._in_edit:
            yield
            self._notify("preview", appended=appended)
        else:
            with self.edit(label):
                yield
                # An implicit edit has no preview notification of its own.
                if appended and live._ENABLED:
                    live.publish(self, "preview", appended=appended, selected_only=True)

    def _move_history(self, head, redo):
        self._idle()
        self._writable()
        prior = self._head, self._state, self._redo
        self._head, self._state, self._redo = head, self._history[head].state, redo
        self._epoch += 1
        try:
            if self._auto:
                self.save(self._auto)
        except BaseException:
            self._head, self._state, self._redo = prior
            raise
        self._notify("committed", reset=True)
        return self._head

    def undo(self) -> str:
        parent = self._history[self._head].parent
        if parent is None:
            raise IndexError("already at the first revision")
        return self._move_history(parent, self._redo + [self._head])

    def redo(self) -> str:
        if not self._redo:
            raise IndexError("no redo available")
        return self._move_history(self._redo[-1], self._redo[:-1])

    def name_version(self, revision: str, name: str) -> None:
        """Name an existing version without editing its operation, time, or undo stack.

        Save normally to persist the name. An empty string removes it.
        """
        self._idle()
        self._writable()
        if revision not in self._history:
            raise KeyError("unknown revision")
        title = version_title(name)
        previous = self._version_names
        if previous.get(revision, "") == title:
            return
        self._version_names = previous.copy()
        if title:
            self._version_names[revision] = title
        else:
            self._version_names.pop(revision)
        try:
            if self._auto:
                self.save(self._auto)
        except BaseException:
            self._version_names = previous
            raise

    def version_title(self, revision: str) -> str:
        """Display title, falling back to the original operation label."""
        return self._version_names.get(revision, self._history[revision].label)

    def restore(self, revision: str) -> str:
        """Make a historical state current in a new commit, retaining its successors."""
        self._idle()
        before = self._state
        self._state = self._history[revision].state
        try:
            self._commit("Restore " + revision[:8], origin=revision)
        except BaseException:
            self._state = before
            raise
        return self.version

    def stroke_times(self, revision=None):
        """Yield UTC microseconds per recorded drawing action in this edit, in submission order.

        Simultaneous marks share a timestamp. Untimed legacy edits yield nothing.
        """
        entry = self._history[revision or self.version]
        for count, stamp in STAMP.iter_unpack(entry.timing):
            for _ in range(count):
                yield stamp

    def history(self, limit=None):
        return history_rows(self._history, self.version, self._version_names, limit)

    def _parent(self, key):
        for group in self._state.nodes.values():
            if group.children is not None and key in group.children:
                return group.id
        return None

    def _node(self, key=None, *, write=False, paint=False):
        key = self.active if key is None else key
        if key not in self._state.nodes:
            raise KeyError(f"unknown layer {key!r}")
        node = self._state.nodes[key]
        if paint and node.adjustment is not None:
            raise ValueError("an adjustment is not a paint layer")
        if paint and node.children is not None:
            raise ValueError("choose a paint layer instead of a group")
        if write:
            cur = key
            while cur is not None:
                if self._state.nodes[cur].locked:
                    raise PermissionError(f"layer or ancestor {cur} is locked")
                cur = self._parent(cur)
        return node

    def _children(self, parent, *, write=False):
        if parent is None:
            return self._state.roots
        children = self._node(parent, write=write).children
        if children is None:
            raise ValueError("parent is not a group")
        return children

    def layer_id(self, layer, *, revision=None):
        """Resolve an ID or an unambiguous exact layer name, including hidden layers."""
        self._check_owner()
        if not isinstance(layer, str) or not layer:
            raise ValueError("supply a layer ID or unique name")
        nodes = (self._state if revision is None else self._history[revision].state).nodes
        if layer in nodes:
            return layer
        matches = [k for k, n in nodes.items() if n.name == layer]
        if len(matches) != 1:
            raise ValueError("unknown or ambiguous layer name, supply its ID")
        return matches[0]

    def restore_layer_content(self, layer, revision, *, base=None):
        """Replace all marks of one existing paint layer, keeping its current properties."""
        self._ordinary()
        key = self.layer_id(layer)
        if base is not None and base != self.version:
            raise ConflictError("stale base revision")
        target = self._node(key, write=True, paint=True)
        if self._size_at(revision) != self.size:
            raise ValueError("restore the full revision before copying across canvas sizes")
        old = self._history[revision].state.nodes.get(key)
        if old is None:
            raise ValueError("layer did not exist in that revision")
        removed = {op.id for op in items(target.blocks)}
        removed.difference_update(op.id for op in items(old.blocks))
        self._check_refs(removed)
        with self._change("Restore content of " + target.name):
            self._node(key).blocks = old.blocks.copy()

    def _new_node(self, name, parent, group, props, *, effect=None, above=None, below=None):
        self._ordinary()
        if parent is not None:
            parent = self.layer_id(parent)
        if above is not None and below is not None:
            raise ValueError("choose above or below")
        index = None
        if above is not None or below is not None:
            if parent is not None:
                raise ValueError("a relative layer inherits the anchor's parent")
            key = self.layer_id(above if above is not None else below)
            parent = self._parent(key)
            siblings = self._children(parent)
            index = siblings.index(key) + (above is not None)
            # Do not silently transfer previously clipped siblings onto a new base.
            if not props.get("clip"):
                if below is not None and self._node(key).clip:
                    raise ValueError("cannot split a clipping stack, choose its base")
                while index < len(siblings) and self._node(siblings[index]).clip:
                    index += 1
        with self._change("New " + str(name)):
            children = self._children(parent, write=True)
            node = Layer(uid(), str(name), [] if group else None, adjustment=effect)
            self._state.nodes[node.id] = node
            children.insert(len(children) if index is None else index, node.id)
            if not group and effect is None:
                self._state.active = node.id
            if props:
                self.configure(node.id, **props)
            return node.id

    def layer(self, name: str, *, parent=None, above=None, below=None, **props) -> str:
        """Create and activate a paint layer. Use activate() to reuse an existing layer."""
        return self._new_node(name, parent, False, props, above=above, below=below)

    def group(self, name: str, *, parent=None, **props) -> str:
        return self._new_node(name, parent, True, props)

    def activate(self, layer: str):
        self._ordinary()
        layer = self.layer_id(layer)
        self._node(layer, paint=True)
        with self._change("Set drawing target"):
            self._state.active = layer

    def configure(self, layer=None, **props):
        """Change name, visible, locked, opacity, mode, clip, mask or alpha_lock."""
        self._ordinary()
        if layer is not None:
            layer = self.layer_id(layer)
        allowed = {"name", "visible", "locked", "opacity", "mode", "clip", "mask", "alpha_lock"}
        if not props or props.keys() - allowed:
            raise ValueError(f"expected properties: {sorted(allowed)}")
        for k, v in props.items():
            if k == "mask":
                props[k] = mask_bytes(v, self.size)
            elif k == "mode":
                if v not in LAYER_MODES and not (
                    v == "pass_through" and self._node(layer).children is not None
                ):
                    raise ValueError(f"unknown mode {v!r}")
            elif k == "opacity":
                if not 0 <= float(v) <= 1:
                    raise ValueError("opacity must be in [0,1]")
                props[k] = float(v)
            elif k == "name":
                props[k] = str(v)
            elif not isinstance(v, bool):
                raise TypeError(f"{k} must be bool")
        with self._change("Layer properties"):
            node = self._node(layer, write=not props.keys() <= {"locked", "visible"})
            parent = self._parent(node.id)
            if parent is not None:
                self._node(parent, write=True)
            if node.children is not None and props.get("alpha_lock"):
                raise ValueError("alpha_lock applies to paint layers")
            if node.adjustment and (
                props.get("clip")
                or props.get("alpha_lock")
                or props.get("mode", "normal") != "normal"
            ):
                raise ValueError("adjustment layers use normal mode without clipping or alpha lock")
            for k, v in props.items():
                setattr(node, k, v)

    def move_layer(self, layer, *, parent=None, index=None):
        """Move under a parent (None means root), index 0 is the bottom."""
        self._ordinary()
        layer = self.layer_id(layer)
        if parent is not None:
            parent = self.layer_id(parent)
        with self._change("Move layer"):
            self._node(layer, write=True)
            target = self._children(parent, write=True)
            cur = parent
            while cur is not None:
                if cur == layer:
                    raise ValueError("a group cannot contain itself")
                cur = self._parent(cur)
            if index is not None and type(index) is not int:
                raise TypeError("index must be an integer")
            self._children(self._parent(layer)).remove(layer)
            target.insert(len(target) if index is None else index, layer)

    def remove_layer(self, layer):
        self._ordinary()
        layer = self.layer_id(layer)
        with self._change("Remove layer"):
            stack = [layer]
            removed = set()
            while stack:
                k = stack.pop()
                stack.extend(self._node(k, write=True).children or [])
                removed.add(k)
            keep = [
                n.id
                for n in self._state.nodes.values()
                if n.id not in removed and n.children is None and n.adjustment is None
            ]
            if not keep:
                raise ValueError("cannot remove the last paint layer")
            if self._state.tags:
                self._check_refs({o.id for k in removed for o in items(self._node(k).blocks)})
            self._children(self._parent(layer)).remove(layer)
            for k in removed:
                del self._state.nodes[k]
            if self.active in removed:
                self._state.active = keep[-1]

    def layers(self):
        """Compact bottom-to-top tree, including hidden nodes and persistent IDs."""
        return self._state.layer_rows()

    def _check_refs(self, removed):
        refs = [key for key, ids in self._state.tags.items() if removed.intersection(ids)]
        if refs:
            raise ConflictError(f"referenced marks in {refs}. Update tags before deleting.")

    def tag(self, name, ids):
        """Associate arbitrary cross-layer operation IDs. An empty list clears a tag."""
        self._ordinary()
        ids = tuple(dict.fromkeys([ids] if isinstance(ids, str) else ids))
        self._locations(ids)
        with self._change("Tag " + str(name)):
            if ids:
                self._state.tags[str(name)] = ids
            else:
                self._state.tags.pop(str(name), None)

    def tags(self):
        return self._state.tags.copy()

    def attachment_names(self) -> tuple[str, ...]:
        """Return the current revision's namespaced data keys without their payloads."""
        self._check_owner()
        return tuple(sorted(self._state.attachments))

    def attachment(self, name: str, *, revision=None) -> bytes | None:
        """Read opaque data. The host never interprets its contents or follows paths."""
        from .attachments import check_name

        self._check_owner()
        check_name(name)
        state = self._state if revision is None else self._history[revision].state
        return state.attachments.get(name)

    def set_attachment(self, name: str, data: bytes | None) -> None:
        """Store immutable bytes or remove a key with None, in the same edit as its artwork."""
        from .attachments import check_name, check_size

        self._check_owner()
        self._ordinary()
        check_name(name)
        if data is not None and type(data) is not bytes:
            raise TypeError("attachment data must be bytes or None")
        current = self._state.attachments
        if current.get(name) == data:
            return
        entries = current.copy()
        if data is None:
            del entries[name]
        else:
            entries[name] = data
            check_size(entries)
        with self._change("Update attachment " + name):
            self._state.attachments = entries

    @classmethod
    def peek_attachment(cls, path, name: str) -> tuple[str, bytes | None]:
        """Read the saved head and one attachment in one transaction, without loading paint."""
        from .attachments import peek

        return peek(Path(path), name)

    def _locate(self, key):
        for node in self._state.nodes.values():
            for i, block in enumerate(node.blocks):
                for j, page in enumerate(block.pages):
                    at = page.lookup.get(key)
                    if at is not None:
                        return node.id, i, (j, at)
        raise KeyError(f"unknown operation {key!r}")

    def _locations(self, keys, *, state=None, missing=False):
        """Walk pages once for large selections without a document-wide mutable index."""
        if state is None and not missing and len(keys) < 4:
            return {key: self._locate(key) for key in keys}
        wanted = set(keys)
        found = {}
        for node in (self._state if state is None else state).nodes.values():
            for i, block in enumerate(node.blocks):
                for j, page in enumerate(block.pages):
                    for key in wanted.intersection(page.lookup.keys()):
                        found[key] = node.id, i, (j, page.lookup[key])
                        wanted.remove(key)
                    if not wanted:
                        return found
        if not wanted or missing:
            return found
        raise KeyError(f"unknown operation {next(iter(wanted))!r}")

    def batches(self, layer=None):
        if layer is not None:
            layer = self.layer_id(layer)
        return [
            {"id": b.id, "name": b.name, "modified": b.modified, "count": len(b)}
            for b in self._node(layer).blocks
            if b.id
        ]

    @contextmanager
    def batch(
        self,
        name="Generate",
        *,
        layer=None,
        replace=None,
        overwrite=False,
        base=None,
        request_id=None,
    ):
        """Generate into one isolated batch. On replacement, reads start without the old marks."""
        self._idle()
        self._writable()
        if request_id is not None and (not isinstance(request_id, str) or not request_id):
            raise ValueError("request_id must be a nonempty string")
        retry = self._requests.get(request_id)
        current = self._state
        try:
            # A producer may pick colors from its input. An idempotent retry must see that
            # same input even after subsequent painting, undo, or a change of active layer.
            if retry:
                prior = self._history[retry]
                self._state = self._history[prior.parent].state
                self._epoch += 1
            with self._record(name, layer, replace, overwrite, base, request_id, retry) as receipt:
                yield receipt
        finally:
            if retry:
                self._state = current
                self._epoch += 1

    @contextmanager
    def _record(self, name, layer, replace, overwrite, base, request_id, retry):
        if layer is not None:
            layer = self.layer_id(layer)
        node = self._node(layer, write=True, paint=True)
        if not retry and base is not None and base != self.version:
            raise ConflictError("stale base revision")
        if overwrite and base != self.version and not retry:
            raise ConflictError("explicit overwrite requires the inspected base revision")
        index = len(node.blocks)
        if replace is not None:
            index = next((i for i, b in enumerate(node.blocks) if b.id == replace), -1)
            if index < 0:
                raise KeyError(f"batch {replace!r} not found on target layer")
            old = node.blocks[index]
            if not retry and old.modified and not overwrite:
                raise ConflictError("batch has manual edits. Inspect before replacing.")
            if not retry and self._state.tags:
                self._check_refs({o.id for o in old})
        batch = Batch(replace or uid(), node.id, str(name))
        if replace is not None:
            batch.replaced_ids = tuple(op.id for op in old)
        previous_marks = None
        if retry:
            prior = self._history[retry]
            prior_key, prior_hash = prior.digest.split(":", 1)
            previous_marks = next(
                (b for b in prior.state.nodes[node.id].blocks if b.id == prior_key), None
            )
            if previous_marks is None:
                raise ConflictError("request ID reused for another target")
            batch.id = prior_key
            batch.replayed = True
        before = self._state
        self._state = before.clone()
        target = self._node(node.id)
        if replace is not None:
            del target.blocks[index]
        self._in_edit = True
        recording = Recording(previous_marks)
        self._pending = (batch, index, recording)
        try:
            yield batch
            self._in_edit = False
            self._pending = None
            marks = recording.freeze(batch.id, batch.name)
            digest = None
            if request_id:
                digest = _request_hash(
                    [batch.layer, replace],
                    batch.name,
                    marks,
                    legacy=bool(retry and not prior_hash.startswith("2/")),
                )
            if retry:
                if digest != prior_hash:
                    raise ConflictError("request ID reused with different content")
                batch.revision = retry
                self._state = before
            else:
                target.blocks.insert(index, marks)
                self._commit(
                    batch.name,
                    request=request_id,
                    digest=batch.id + ":" + digest if digest else None,
                )
                batch.revision = self.version
        except BaseException:
            self._state = before
            self._epoch += 1
            if not retry:
                self._notify("rollback")
            raise
        finally:
            self._in_edit = False
            self._pending = None
            self._timing.clear()

    def _display_state(self):
        if self._pending is None:
            return self._state
        batch, i, marks = self._pending
        state = self._state.clone()
        state.nodes[batch.layer].blocks.insert(i, marks.freeze(batch.id, batch.name))
        return state

    def _target(self, key):
        if key is not None and key not in self._state.nodes:
            key = self.layer_id(key)
        if self._pending:
            layer = self._pending[0].layer
            if key is not None and key != layer:
                raise ValueError("a batch targets one layer")
            key = layer
        return self._node(key, write=True, paint=True)

    def _add(self, layer, ops, label):
        if not ops:
            return []
        with self._change(label, appended=len(ops)):
            target = self._target(layer)
            timestamp = time.time_ns() // 1000
            if self._pending:
                recording = self._pending[2]
                if self._viewers and len(ops) > 1024 and not self._pending[0].replayed:
                    for i in range(0, len(ops), 1024):
                        recording.extend(ops[i : i + 1024])
                        self._notify_viewers("preview")
                else:
                    ops = recording.extend(ops)
            else:
                recording = Recording()
                if target.blocks:
                    last = target.blocks[-1]
                    if last.id is None and len(last.pages) == 1 and len(last) + len(ops) <= 32:
                        recording.extend(last.pages[0].ops)
                        target.blocks.pop()
                recording.extend(ops)
                target.blocks.append(recording.freeze())
                if self._runs and self._runs[-1][0] == target.id:
                    self._runs[-1] = target.id, self._runs[-1][1] + len(ops)
                else:
                    self._runs.append((target.id, len(ops)))
            self._timing.extend(STAMP.pack(len(ops), timestamp))
        return [op.id for op in ops]

    def save(self, path):
        from contextlib import nullcontext

        from .storage import save

        self._idle()
        permission = self._live_permit
        try:
            with permission.lock if permission else nullcontext():
                self._writable()
                self._live_path = save(self, Path(path), share_from=self._live_path)
                self._live_saved = self.version
                if live._ENABLED:
                    self._live_saved_at = int(datetime.now(timezone.utc).timestamp() * 1000)
                    self._live_file_stamp = None
                self._live_trial = False
                if permission:
                    # A preview failure cannot invalidate a completed save.
                    try:
                        permission.remember(self)
                    except Exception:
                        permission.saved = None
                        logging.getLogger(__name__).debug("Live checkpoint failed", exc_info=True)
        except Exception:
            if live._ENABLED and self._auto is None:
                live.publish(self, "save_failed")
            raise
        if live._ENABLED:
            live.publish(self, "saved")

    @classmethod
    def open(cls, path, *, parallel=True, cache_mb=512, _resident=None, _keep_base=False):
        """Open a native project, or import PSD/ORA without a save target."""
        from .storage import load

        if Path(path).suffix.lower() in (".psd", ".ora"):
            # Older projects could have a misleading export extension.
            with Path(path).open("rb") as stream:
                if stream.read(16) != b"SQLite format 3\0":
                    return cls.from_layered(path, parallel=parallel, cache_mb=cache_mb)
        doc = load(
            cls,
            Path(path),
            parallel=parallel,
            cache_mb=cache_mb,
            resident=_resident,
            keep_base=_keep_base,
        )
        doc._live_path = next(iter(doc._file_versions))
        doc._live_saved = doc.version
        return doc

    @classmethod
    def from_layered(cls, path, *, parallel=True, cache_mb=512):
        """Import PSD or OpenRaster as a new document. See doc.import_report."""
        from .layered import read

        return read(path).document(cls, parallel=parallel, cache_mb=cache_mb)

    def receive_layers(self, path, *, base=None, preview=False, blend="project"):
        """Receive a PSD or ORA in one revision. Use blend='file' for its layer math."""
        from .layered import prepare

        proposal = prepare(
            self, path, base=base, blend=blend, compose=self._live_trial and not preview
        )
        return proposal.report if preview else proposal.apply(self)

    def autosave(self, path=None):
        """Enable saving at commit/undo/redo boundaries, or disable with None."""
        self._idle()
        if path is not None:
            self.save(path)
        self._auto = Path(path).resolve() if path is not None else None
