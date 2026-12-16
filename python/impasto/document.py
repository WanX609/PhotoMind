"""Single-writer document, immutable operations, undo paths, and scoped batch replacement."""

from __future__ import annotations

import json
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

import numpy as np
from PIL import Image

from ._native import Surface
from .brush import MODES
from .model import Block, Layer, Revision, State, uid
from .render import Renderer, items


class ConflictError(RuntimeError):
    """The requested edit would overwrite unknown or newer data."""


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


def _request_hash(target, name, marks):
    h = sha256(json.dumps([target, name]).encode())
    for op in marks:
        # The same producer may allocate new object IDs on retry.
        h.update(json.dumps([op.kind, op.args, op.lock], separators=(",", ":")).encode())
        for buf in (op.data, op.brush.pack() if op.brush else b"", op.selection or b""):
            h.update(len(buf).to_bytes(8, "little"))
            h.update(buf)
    return h.hexdigest()


class Document:
    def __init__(
        self,
        width: int,
        height: int,
        *,
        tile_size: int = 128,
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
        self._state = State([initial.id], {initial.id: initial}, initial.id)
        self._head = uid()
        self._history = {self._head: Revision(self._head, None, "New canvas", _now(), self._state)}
        self._redo = []
        self._requests = {}
        self._selection = None
        self._in_edit = False
        self._pending = None
        self._owner = threading.get_ident()
        self._epoch = 0
        self._auto = None
        self._file_versions = {}
        self._indexes = {}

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

    def _commit(self, label, *, origin=None, request=None, digest=None):
        head = uid()
        previous = self._head
        old_redo = self._redo
        self._history[head] = Revision(
            head, previous, label, _now(), self._state, origin, request, digest
        )
        self._head = head
        self._redo = []
        if request:
            self._requests[request] = head
        self._epoch += 1
        self._indexes.clear()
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

    @contextmanager
    def edit(self, label="Edit", *, base=None):
        """Group writes as one undoable action. An exception aborts the entire edit."""
        self._idle()
        if base is not None and base != self.version:
            raise ConflictError("stale base revision")
        before = self._state
        self._state = before.clone()
        self._in_edit = True
        self._indexes.clear()
        try:
            yield self
            self._in_edit = False
            self._commit(str(label))
        except BaseException:
            self._state = before
            self._indexes.clear()
            self._epoch += 1
            raise
        finally:
            self._in_edit = False

    @contextmanager
    def _change(self, label):
        self._check_owner()
        self._indexes.clear()
        if self._in_edit:
            yield
        else:
            with self.edit(label):
                yield

    def _move_history(self, head, redo):
        self._idle()
        prior = self._head, self._state, self._redo
        self._head, self._state, self._redo = head, self._history[head].state, redo
        self._epoch += 1
        self._indexes.clear()
        try:
            if self._auto:
                self.save(self._auto)
        except BaseException:
            self._head, self._state, self._redo = prior
            raise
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

    def history(self, limit=None):
        values = list(self._history.values())
        if limit is not None:
            values = values[-limit:] if limit > 0 else []
        return [
            dict(
                id=r.id,
                parent=r.parent,
                label=r.label,
                time=r.created,
                current=r.id == self.version,
                restored_from=r.restored_from,
            )
            for r in values
        ]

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

    def _new_node(self, name, parent, group, props):
        self._ordinary()
        with self._change("New " + str(name)):
            children = self._children(parent, write=True)
            node = Layer(uid(), str(name), [] if group else None)
            self._state.nodes[node.id] = node
            children.append(node.id)
            if not group:
                self._state.active = node.id
            if props:
                self.configure(node.id, **props)
            return node.id

    def layer(self, name: str, *, parent=None, **props) -> str:
        """Create a paint layer at the top of its group and make it active."""
        return self._new_node(name, parent, False, props)

    def group(self, name: str, *, parent=None, **props) -> str:
        return self._new_node(name, parent, True, props)

    def activate(self, layer: str):
        self._ordinary()
        self._node(layer, paint=True)
        with self._change("Set drawing target"):
            self._state.active = layer

    def configure(self, layer=None, **props):
        """Change name, visible, locked, opacity, mode, clip, mask or alpha_lock."""
        self._ordinary()
        allowed = {"name", "visible", "locked", "opacity", "mode", "clip", "mask", "alpha_lock"}
        if not props or props.keys() - allowed:
            raise ValueError(f"expected properties: {sorted(allowed)}")
        for k, v in props.items():
            if k == "mask":
                props[k] = mask_bytes(v, self.size)
            elif k == "mode":
                if v not in MODES:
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
            for k, v in props.items():
                setattr(node, k, v)

    def move_layer(self, layer, *, parent=None, index=None):
        """Move under a parent (None means root), index 0 is the bottom."""
        self._ordinary()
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
                if n.id not in removed and n.children is None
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
        result = []

        def collect(parent):
            for k in self._children(parent):
                n = self._node(k)
                result.append(
                    dict(
                        id=k,
                        parent=parent,
                        name=n.name,
                        group=n.children is not None,
                        visible=n.visible,
                        locked=n.locked,
                        mode=n.mode,
                        opacity=n.opacity,
                        clip=n.clip,
                        mask=n.mask is not None,
                        alpha_lock=n.alpha_lock,
                        count=n.count,
                    )
                )
                if n.children is not None:
                    collect(k)

        collect(None)
        return result

    def _check_refs(self, removed):
        refs = [key for key, ids in self._state.tags.items() if removed.intersection(ids)]
        if refs:
            raise ConflictError(f"referenced marks in {refs}. Update tags before deleting.")

    def tag(self, name, ids):
        """Associate arbitrary cross-layer operation IDs. An empty list clears a tag."""
        self._ordinary()
        ids = tuple(dict.fromkeys(ids))
        for key in ids:
            self._locate(key)
        with self._change("Tag " + str(name)):
            if ids:
                self._state.tags[str(name)] = ids
            else:
                self._state.tags.pop(str(name), None)

    def tags(self):
        return self._state.tags.copy()

    def _locate(self, key):
        if not self._indexes:
            for node in self._state.nodes.values():
                for i, block in enumerate(node.blocks):
                    for j, op in enumerate(block.ops):
                        self._indexes[op.id] = (node.id, i, j)
        if key not in self._indexes:
            raise KeyError(f"unknown operation {key!r}")
        return self._indexes[key]

    def batches(self, layer=None):
        return [
            dict(id=b.id, name=b.name, modified=b.modified, count=len(b.ops))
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
        node = self._node(layer, write=True, paint=True)
        if request_id is not None and (not isinstance(request_id, str) or not request_id):
            raise ValueError("request_id must be a nonempty string")
        retry = self._requests.get(request_id)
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
                self._check_refs({o.id for o in old.ops})
        batch = Batch(replace or uid(), node.id, str(name))
        before = self._state
        self._state = before.clone()
        target = self._node(node.id)
        if replace is not None:
            del target.blocks[index]
        self._in_edit = True
        marks = []
        self._pending = (batch, index, marks)
        self._indexes.clear()
        try:
            yield batch
            self._in_edit = False
            self._pending = None
            digest = None
            if request_id:
                digest = _request_hash([batch.layer, replace], batch.name, marks)
            if retry:
                prior = self._history[retry]
                prior_key, prior_hash = prior.digest.split(":", 1)
                if digest != prior_hash:
                    raise ConflictError("request ID reused with different content")
                batch.id, batch.revision, batch.replayed = prior_key, retry, True
                self._state = before
            else:
                target.blocks.insert(index, Block(tuple(marks), batch.id, batch.name))
                self._commit(
                    batch.name,
                    request=request_id,
                    digest=batch.id + ":" + digest if digest else None,
                )
                batch.revision = self.version
        except BaseException:
            self._state = before
            self._epoch += 1
            raise
        finally:
            self._in_edit = False
            self._pending = None
            self._indexes.clear()

    def _display_state(self):
        if self._pending is None:
            return self._state
        batch, i, marks = self._pending
        state = self._state.clone()
        state.nodes[batch.layer].blocks.insert(i, Block(tuple(marks), batch.id, batch.name))
        return state

    def _target(self, key):
        if self._pending:
            layer = self._pending[0].layer
            if key is not None and key != layer:
                raise ValueError("a batch targets one layer")
            key = layer
        return self._node(key, write=True, paint=True)

    def _add(self, layer, ops, label):
        if not ops:
            return
        with self._change(label):
            target = self._target(layer)
            if self._pending:
                self._pending[2].extend(ops)
            else:
                target.blocks.append(Block(tuple(ops)))

    def save(self, path):
        from .storage import save

        self._idle()
        save(self, Path(path))

    @classmethod
    def open(cls, path, *, parallel=True, cache_mb=512):
        from .storage import load

        return load(cls, Path(path), parallel=parallel, cache_mb=cache_mb)

    def autosave(self, path=None):
        """Enable saving at commit/undo/redo boundaries, or disable with None."""
        self._idle()
        if path is not None:
            self.save(path)
        self._auto = Path(path).resolve() if path is not None else None
