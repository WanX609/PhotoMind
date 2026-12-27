"""Append-only revision graph and content-addressed pages in SQLite.

Only explicit data types are decoded. There is no pickle, code execution, external path
resolution or dependency on Python generators in the file format.
"""

from __future__ import annotations

import json
import os
import sqlite3
import struct
import sys
import zlib
from collections import OrderedDict
from contextlib import closing, contextmanager
from dataclasses import fields
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from typing import NamedTuple

from ._native import ENGINE_VERSION, Surface
from .brush import LAYER_MODES, _BrushReader, _Variant
from .model import (
    HEADER,
    PAGE_SIZE,
    POINT,
    STAMP,
    Block,
    ConflictError,
    Layer,
    Op,
    Page,
    Revision,
    State,
    check_ppi,
    history_rows,
    uid,
    version_title,
)

APP_ID = 0x494D5031
FORMAT = 1
COMPACT_FORMAT = 2
LAYER_ATTRS = tuple(f.name for f in fields(Layer) if f.name not in ("mask", "blocks"))
MAX_BYTES = 540_000_000
_SMALL_RECORDS = """SELECT kind, digest, CASE
                    WHEN kind IN ('brush', 'page') AND length(data) <= ? THEN data
                    WHEN kind = 'block' AND length(data) <= ? THEN data
                    END FROM objects NOT INDEXED LIMIT ?"""


def _json(data):
    return json.dumps(
        data, ensure_ascii=False, allow_nan=False, separators=(",", ":"), sort_keys=True
    ).encode("utf-8")


def _freeze(v):
    if isinstance(v, list):
        return tuple(map(_freeze, v)) if v else ()
    return v


def _hash(kind, data):
    h = sha256(kind.encode())
    h.update(data)
    return h.hexdigest()


def _packed_hash(key, data):
    # A Save As can change the encoding. Bind compressed bytes to their raw digest.
    return key, sha256(data).digest()


def _packed(db, key, kind):
    row = db.execute("SELECT data FROM objects WHERE digest=? AND kind=?", (key, kind)).fetchone()
    if row is None:
        raise ValueError(f"missing {kind} resource {key}")
    return row[0]


def _unpack(packed, key, kind, limit=MAX_BYTES):
    z = zlib.decompressobj()
    payload = z.decompress(packed, limit)
    if not z.eof or z.unused_data or _hash(kind, payload) != key:
        raise ValueError(f"corrupt {kind} resource {key}")
    return payload


def _read_blob(db, key, kind):
    return _unpack(_packed(db, key, kind), key, kind)


def _resources(entries):
    """Record the stored keys, including those of brushes from older encoders."""
    refs = set()
    for _, _, _, _, _, brush, selection, asset, _, *_ in entries:
        if brush:
            refs.add(("variant", brush[0]) if isinstance(brush, list) else ("brush", brush))
        if selection is not None:
            refs.add(("asset", selection))
        if asset is not None:
            refs.add(("asset", asset))
    return tuple(sorted(refs))


class _Saved(NamedTuple):
    """Per-file write token and an immutable set of verified structural keys."""

    token: str
    added: frozenset[str]
    shared: _Saved | None = None

    @property
    def links(self):
        if self.shared is None:
            return self.added
        keys = set(self.added)
        part = self.shared
        while part is not None:
            keys.update(part.added)
            part = part.shared
        return keys

    @classmethod
    def capture(cls, token, keys, shared):
        # Sharing is a storage optimization *after* verifying the destination.
        # A path never inherits write authority or unverified keys from another.
        if isinstance(shared, cls):
            prior = shared.links
            if prior <= keys:
                if len(prior) == len(keys):
                    return shared._replace(token=token)
                return cls(token, frozenset(keys - prior), shared)
        return cls(token, frozenset(keys))


# Keep structural keys, not an extra index of every individual brush or revision.
_LINKS = frozenset(("page", "block", "layer", "asset", "attachments", "attachment"))


class _Writer:
    def __init__(self, db, *, fresh, compact=False, page_keys=None, verified=None):
        self.db = db
        self.fresh = fresh
        self.links = set(verified or ())
        self.batch = set()
        self.identities = {}
        self.recipes = {} if compact else None
        self.page_keys = page_keys

    def put(self, kind, data, *, page=None):
        key = _hash(kind, data)
        known = self.links if kind in _LINKS else self.batch
        if key not in known:
            row = (
                None
                if self.fresh
                else self.db.execute(
                    "SELECT kind,data FROM objects WHERE digest=?", (key,)
                ).fetchone()
            )
            if row is None:
                packed = zlib.compress(data, 3)
                self.db.execute("INSERT INTO objects VALUES (?,?,?)", (key, kind, packed))
                if page is not None and len(data) < MAX_BYTES:
                    page.packed_hash = _packed_hash(key, packed)
            else:
                # A previously unreachable row can become part of the new
                # history. Existence alone says nothing about its contents.
                try:
                    if row[0] != kind:
                        raise ValueError("resource type mismatch")
                    _unpack(row[1], key, kind, min(MAX_BYTES, len(data) + 1))
                except (ValueError, TypeError, zlib.error) as exc:
                    raise ConflictError("原工程校验失败，未写入修改") from exc
            known.add(key)
        return key

    def ref(self, kind, source, encode):
        if source is None:
            return None
        idx = (kind, id(source))
        if idx not in self.identities:
            self.identities[idx] = self.put(kind, encode(source))
        return self.identities[idx]

    def asset(self, value):
        return self.ref("asset", value, bytes)

    def brush(self, value):
        if value is None:
            return None
        if self.recipes is None or value.opacity in (0.0, 1.0):
            return self.ref("brush", value, type(value)._pack_project)
        # A compact page references one complete recipe plus the exact scalar.
        # Brush alpha and 8-bit colour alpha must remain independently editable.
        if isinstance(value, _Variant):
            # These share a validated full-opacity base. Memoize it directly,
            # without building and retaining an index entry for every scalar.
            base = value.base
            return [self.ref("brush", base, type(base)._pack_project), value.opacity]
        idx = "brush", id(value)
        if idx not in self.identities:
            key = value._recipe_key()
            if key not in self.recipes:
                self.recipes[key] = self.put("brush", value._pack_project(1.0))
            self.identities[idx] = [self.recipes[key], value.opacity]
        return self.identities[idx]

    def page(self, page):
        # An export or a background checkpoint may encode a shared page in
        # a different format. Never publish its keys back to the live canvas.
        key = page.digest if self.page_keys is None else self.page_keys.get(page, page.digest)
        # A failed transaction, a trial or another save path can assign a page
        # digest without ever committing its dependencies in this database.
        if key and key in self.links:
            return key
        key = self.encode_page(page)
        if self.page_keys is not None:
            self.page_keys[page] = key
        return key

    def encode_page(self, page):
        # Variable metadata is inspectable JSON. Stroke samples are raw little-endian floats.
        raw = bytearray()
        entries = []
        for op in page.ops:
            brush = self.brush(op.paint)
            asset = self.asset(op.data) if op.kind == "raster" else None
            kind = op.kind
            if kind == "raster":
                w, h = op.args[1]
                if len(op.data) == w * h * 8:
                    kind = "raster16"
            n = 0 if asset else len(op.data)
            entries.append(
                [
                    op.id,
                    kind,
                    op.bbox,
                    op.args,
                    op.lock,
                    brush,
                    self.asset(op.selection),
                    asset,
                    n,
                ]
            )
            if op.frame:
                entries[-1].append(op.frame)
            if n:
                raw.extend(op.data)
        head = _json(entries)
        key = self.put(
            "page",
            struct.pack("<I", len(head)) + head + raw,
            page=page if self.page_keys is None else None,
        )
        if self.page_keys is None:
            page.digest = key
            page.resources = _resources(entries)
        return key

    def encode_block(self, block):
        pages = [self.page(page) for page in block.pages]
        return _json([block.id, block.name, block.modified, pages])

    def state(self, state, original):
        layers = []
        for n in state.nodes.values():
            node = {k: getattr(n, k) for k in LAYER_ATTRS}
            if n.adjustment is None:
                node.pop("adjustment")
            node["mask"] = self.asset(n.mask)
            node["blocks"] = [self.ref("block", block, self.encode_block) for block in n.blocks]
            layers.append(self.put("layer", _json(node)))
        record = [state.roots, layers, state.active, state.tags]
        if state.composite_space != "linear" or state.channel_depth != 16:
            record.append([*state.size, state.ppi, state.composite_space, state.channel_depth])
        elif state.size != original or state.ppi != 72:
            record.append([*state.size, state.ppi])
        return self.put("state", _json(record))


_SCAN_MIN = 512
_TABLES = (
    "CREATE TABLE objects(digest TEXT PRIMARY KEY, kind TEXT NOT NULL, data BLOB NOT NULL)",
    "CREATE TABLE revisions(id TEXT PRIMARY KEY, record BLOB NOT NULL, digest TEXT NOT NULL)",
    "CREATE TABLE current(id INTEGER PRIMARY KEY CHECK(id=1), token TEXT, manifest BLOB, digest TEXT)",
)


def _trial_digest(db, limit):
    """Prove an exact repeat inside the current transaction, including pending WAL pages."""
    limit = min(48 * 1024**2, limit)
    if limit <= 0 or not hasattr(db, "serialize"):
        return None
    try:
        # SQLite can omit pager pragmas independently of serialization.
        (page,) = db.execute("PRAGMA main.page_size").fetchone() or (0,)
        (count,) = db.execute("PRAGMA main.page_count").fetchone() or (0,)
        size = page * count
        if not 0 < size <= limit:
            return None
        # The same bytes in a view need not produce the same rows.
        schema = db.execute(
            "SELECT sql FROM sqlite_master WHERE name IN ('objects','revisions','current')"
        )
        if {sql for (sql,) in schema} != set(_TABLES):
            return None
        image = db.serialize()
        # Some SQLite versions substitute a zero page for a failed pager read.
        # A false miss (padding across pages) only costs a normal verification.
        if len(image) == size and bytes(page) not in image:
            return sha256(image).digest()
    except (sqlite3.Error, MemoryError, OverflowError):
        pass
    finally:
        if not db.in_transaction:
            raise sqlite3.OperationalError("project read transaction ended early")
    return None


class _TrialBase:
    """A held trial already owns its input revisions. Never extend their lifetime."""

    def __init__(self, doc, saved, proof, objects):
        self.proof = proof
        self.saved = saved
        self.history = doc._history.copy()
        self.pages = tuple(
            (key, entry[1]) for (kind, key), entry in objects.items() if kind == "page"
        )

    def matches(self, proof, token):
        # A cross-format save can rebind metadata on a shared page.
        return (
            self.saved.token == token
            and self.proof == proof
            and all(page.digest == key for key, page in self.pages)
        )


class ReadCache:
    """One resident client's verified immutable objects. Never holds a DB handle or cursor."""

    def __init__(self, budget=96 * 1024**2, *, shared=0):
        self.budget = budget
        self.shared = shared
        self.check = None
        self.identity = None
        self.objects = {}
        self.page_counts = {}
        self._charge = 0
        self._trial = None
        self._renderer = None

    @property
    def layers(self):
        return self._renderer.cache if self._renderer is not None else {}

    def detach(self):
        """A background job can pass the renderer to an editor on another thread."""
        self._charge = 0
        self._trial = None
        self._renderer = None

    def release_covered(self):
        if self._renderer is not None:
            self._renderer.release_covered()
            self._renderer.store_tiles()

    def preserve_base(self, doc):
        """A proposal can clear or replace its renderer without evicting the saved base."""
        renderer = doc._renderer
        if renderer is self._renderer:
            copy = type(renderer)(
                *renderer.size, parallel=renderer.parallel, cache_mb=renderer.budget / 1024**2
            )
            copy.reuse(renderer, doc._state, doc._state)
            self._renderer = copy

    def reuse_base(self, doc, path):
        if self._renderer is not None and self.identity == (path, doc._doc_id, doc._renderer.size):
            doc._renderer.resume(self._renderer, doc._state)

    def bind(self, identity):
        if self.identity != identity:
            self.identity = identity
            self.objects = {}
            self.page_counts.clear()
            self.detach()

    def finish(self, doc, reader, saved, keep_base):
        # Promote only a completely verified graph. Keep decoded pages and rendered
        # layers together or neither, so layer keys cannot pin an oversized project.
        self._trial = None
        self.objects = reader.verified or {}
        self.page_counts.clear()
        if not self.objects:
            self.detach()
            return
        self._charge = self.budget - reader.remaining
        self._resume(doc)
        if keep_base and (proof := self._proof(reader.db, doc)):
            from weakref import ref

            trial = _TrialBase(doc, saved, proof, self.objects)
            self._trial = ref(trial)
            return trial
        return None

    def _proof(self, db, doc):
        n = len(self.objects)
        if (
            n < _SCAN_MIN
            or self.check is not None
            or self._renderer is None
            or self._charge > self.budget
        ):
            return None
        # CPython may hold both SQLite's image and its own duplicate briefly.
        # Only consider dense small-resource workloads, never oversized rasters.
        free = min(doc._renderer.budget, self._renderer.budget) - self._renderer.cached_bytes
        return _trial_digest(db, min(self.budget // 4, n * 2048, self._charge // 2, free // 2))

    def trial_base(self, db, doc, token):
        prior = self._trial() if self._trial else None
        if prior is not None and prior.matches(self._proof(db, doc), token):
            return prior
        return None

    def _resume(self, doc):
        renderer = doc._renderer
        # Large paintings may borrow unused tile space for verified pages.
        # The two pools together never retain more than their old total.
        borrowed = max(0, self.shared - (self.budget - self._charge))
        renderer.budget = max(0, renderer.budget - borrowed)
        if self._renderer is not None:
            renderer.resume(self._renderer, doc._state)
        self._renderer = renderer


class _Reader:
    def __init__(self, db, size, reuse=None, resident=None, *, compact=False):
        self.db = db
        self.size = self.original = size
        self.extents = set()
        self.frames = {}
        self.brush = _BrushReader()
        # Bounding boxes repeatedly name the same pixel coordinates. Share
        # these integers only during this read, even on oversized canvases.
        self.decode_page = json.JSONDecoder(parse_int=lru_cache(maxsize=8192)(int)).decode
        self.variants = OrderedDict() if compact else None
        self.cache = {}
        self.links = set()
        self.check = resident.check if resident else None
        self.prior = resident.objects if resident else {}
        self.remaining = resident.budget if resident else 0
        self.verified = {} if self.remaining else None
        self.small_blocks = {}
        self.checked_brushes = {}
        self.checked = self._scan_prior() if self.remaining and len(self.prior) >= _SCAN_MIN else ()
        self.borrowed_brushes = None
        if reuse is not None and reuse.size == size and resident is None:
            # A saved trial usually shares most pages with the canvas. Borrow these
            # objects only for this read; the canvas owns them, not the MCP cache.
            self.borrowed_brushes = set()
            self.prior = {
                ("page", page.digest): (page.packed_hash, page, 0)
                for layer in reuse.nodes.values()
                for block in layer.blocks
                for page in block.pages
                if page.digest and page.resources is not None
            }
        self.ahead = None if self.prior else {}
        self.stream = None

    def _record(self, kind, key):
        """Cold readers consume short records near their insertion order.

        The writer appends each new brush before its page. Buffer one small
        group in this transaction, using indexed reads for gaps, large
        assets and repacked files with a different physical order.
        """
        if self.ahead is not None:
            idx = kind, key
            packed = self.ahead.pop(idx, None)
            if packed is None and len(self.ahead) < PAGE_SIZE:
                if self.stream is None:
                    self.stream = self.db.execute(_SMALL_RECORDS, (8192, -1, -1))
                rows = self.stream.fetchmany(PAGE_SIZE)
                for t, k, data in rows:
                    if data is not None:
                        self.ahead[t, k] = data
                packed = self.ahead.pop(idx, None)
                if not rows and not self.ahead:
                    self.ahead = None
            if packed is not None:
                return packed
        return _packed(self.db, key, kind)

    def _scan_prior(self):
        """Verify many small records sequentially in this read transaction.

        Keep matching fingerprints and a bounded set of short block records
        from this transaction (up to 1 MiB of payload). A previous version
        could contain unreachable records, so only promote an entry when
        the current graph requests it. Oversized, absent or changed records
        take the normal indexed path, as do records outside the scan budget.
        """
        matches = set()
        remaining = self.remaining
        # Bound the walk even if another writer replaced a small project
        # with a much larger one. Do not transfer raster assets to Python.
        rows = self.db.execute(_SMALL_RECORDS, (65536, 256, 2 * len(self.prior)))
        for i, (kind, key, data) in enumerate(rows):
            if self.check and i % PAGE_SIZE == 0:
                self.check()
            if data is None:
                continue
            remaining -= len(data)
            if remaining < 0:
                break
            if kind == "block" and len(self.small_blocks) < 4096:
                self.small_blocks[key] = data
                continue
            entry = self.prior.get((kind, key))
            if entry is None:
                continue
            stamp = entry[0]
            if kind == "brush":
                # Borrow the canonical key from the typed, validated entry.
                # Keeping SQLite's new string for every brush costs another
                # full digest index. Charge only on the first reachable link.
                if stamp[0] == key and stamp[1] == sha256(data).digest():
                    self.checked_brushes[stamp[0]] = entry
            elif stamp == _packed_hash(key, data):
                matches.add(stamp)
        return matches

    def get(self, kind, key, decode):
        # A mask must validate against each revision's own extent. Keep the
        # underlying byte assets shared when identical blocks span sizes.
        cache_key = kind, key, self.size
        if cache_key not in self.cache:
            if kind == "page":
                if self.check:
                    self.check()
                self.cache[cache_key] = self._verified((kind, key), decode)
            elif kind == "block" and key in self.small_blocks:
                self.cache[cache_key] = decode(_unpack(self.small_blocks.pop(key), key, kind))
            else:
                self.cache[cache_key] = decode(_read_blob(self.db, key, kind))
            self.links.add(key)
        return self.cache[cache_key]

    def _resource(self, idx):
        # Already verified assets and brushes are independent of canvas size.
        # The promotion table doubles as their read cache on resident opens.
        if idx[0] == "asset":
            # Only published after the entire graph has been validated.
            self.links.add(idx[1])
        if self.verified is not None:
            entry = self.checked_brushes.pop(idx[1], None) if idx[0] == "brush" else None
            if entry is not None:
                self._retain(idx, entry)
                value = entry[1]
            else:
                entry = self.verified.get(idx)
                if entry is not None:
                    return entry[1]
                value = self._verified(idx, self.brush if idx[0] == "brush" else bytes)
            if self.verified is None:
                self.cache[idx] = value
            return value
        if idx not in self.cache:
            kind, key = idx
            if kind == "brush":
                self.cache[idx] = self.brush(_unpack(self._record(kind, key), key, kind))
            else:
                self.cache[idx] = _read_blob(self.db, key, kind)
        return self.cache[idx]

    def _reusable_page(self, page, key):
        # Save As can re-encode a shared page (notably v2 opacity recipes
        # written as v1 brushes). Its old stamp no longer describes its links.
        if page.digest != key:
            return False
        if any(t == "asset" for t, _ in page.resources):
            for op in page.ops:
                if op.selection is None:
                    continue
                x, y, w, h = op.frame or (0, 0, *self.size)
                if len(op.selection) != w * h:
                    return False
                # page() repairs legacy bounds in the revision's paper space.
                # Equal pixel counts need not describe the same rectangle.
                if op.kind in ("gradient", "shade") and op.bbox != (x, y, x + w, y + h):
                    return False
        return True

    def _verified(self, idx, decode):
        kind, key = idx
        # Always read this transaction's bytes. A valid manifest, filename, mtime or
        # revision alone would not detect a damaged page or a changed linked mask.
        entry = self.prior.get(idx)
        if kind == "page" and entry is not None and not self._reusable_page(entry[1], key):
            entry = None
        if entry is not None:
            fingerprint, value, cost = entry
            if fingerprint not in self.checked:
                data = _packed(self.db, key, kind)
                current = _packed_hash(key, data)
                if current != fingerprint:
                    _unpack(data, key, kind)
                    fingerprint = current
                    entry = None
            if kind == "page":
                self._dependencies(value)
        else:
            data = self._record(kind, key) if kind != "asset" else _packed(self.db, key, kind)
            fingerprint = _packed_hash(key, data)
            raw = _unpack(data, key, kind)
            value = decode(raw)
            # Budget by decoded bytes plus an allowance for Python records and indexes.
            cost = len(raw) + 512
            if kind == "page":
                cost += 640 * len(value.ops)
                if self.variants is not None:
                    # Variants are attached to their pages, outside the brush table.
                    cost += 384 * len(
                        {id(op.paint) for op in value.ops if isinstance(op.paint, _Variant)}
                    )
        if kind == "page":
            value.packed_hash = fingerprint
        if self.verified is not None:
            self._retain(idx, entry or (fingerprint, value, cost))
        return value

    def _retain(self, idx, entry):
        self.remaining -= entry[2]
        if self.remaining < 0:
            # Finish this read without retaining the graph between calls.
            self.cache.update(
                (tag, old[1]) for tag, old in self.verified.items() if tag[0] != "page"
            )
            self.verified = None
            self.checked_brushes.clear()
        else:
            self.verified[idx] = entry

    def _dependencies(self, page):
        for idx in page.resources:
            if idx[0] == "variant":
                if self.variants is None:
                    raise ValueError("invalid brush variant")
                idx = ("brush", idx[1])
            if self.borrowed_brushes is not None and idx[0] == "brush":
                self.borrowed_brushes.add(idx[1])
            else:
                self._resource(idx)

    def verify_borrowed(self, handoff=None):
        """Borrowed pages already own their decoded brushes. Verify links in
        this snapshot before returning, independent of physical record order.
        Only check reachable keys. Changed pages decode their own brushes.
        """
        pending = self.borrowed_brushes
        if not pending:
            return
        pending.difference_update(key for kind, key, *_ in self.cache if kind == "brush")
        if len(pending) >= 512:
            rows = self.db.execute(
                """SELECT digest, CASE WHEN kind='brush' AND length(data)<=8192 THEN data END
                   FROM objects NOT INDEXED LIMIT ?""",
                (2 * (len(pending) + len(self.prior)),),
            )
            group = []
            # Use physical scan positions, so reusing a single already
            # decoded recipe doesn't shift every subsequent group.
            for index, (key, data) in enumerate(rows, 1):
                if data is not None and key in pending:
                    if handoff is None:
                        _unpack(data, key, "brush")
                    else:
                        group.append((key, data))
                    pending.remove(key)
                    if not pending:
                        break
                if group and index % 128 == 0:
                    handoff.check_brushes(group)
                    group.clear()
            if group:
                handoff.check_brushes(group)
        # Sparse requests, large tips, missing rows and links outside the scan.
        for key in pending:
            _read_blob(self.db, key, "brush")

    def asset(self, key, expected):
        if key is None:
            return None
        data = self._resource(("asset", key))
        if len(data) != expected:
            raise ValueError(f"invalid asset size {key}")
        return data

    def mask(self, key):
        return self.asset(key, self.size[0] * self.size[1])

    def read_brush(self, key):
        if not isinstance(key, list):
            return self._resource(("brush", key)) if key else None
        if (
            self.variants is None
            or len(key) != 2
            or not isinstance(key[0], str)
            or type(key[1]) is not float
            or not 0 < key[1] < 1
        ):
            raise ValueError("invalid brush variant")
        # Repeated pressure/opacity steps can alternate on every mark. Keep
        # one page worth of variants per read, keyed by the exact recipe digest.
        ref = tuple(key)
        if ref in self.variants:
            self.variants.move_to_end(ref)
            return self.variants[ref]
        base = self._resource(("brush", key[0]))
        if base.opacity != 1.0:
            raise ValueError("invalid base opacity")
        value = _Variant(base, key[1])
        self.variants[ref] = value
        if len(self.variants) > PAGE_SIZE:
            self.variants.popitem(last=False)
        return value

    def page(self, data, digest):
        length = struct.unpack_from("<I", data)[0]
        start = 4 + length
        entries = self.decode_page(data[4:start].decode("utf-8"))
        result = []
        # Consecutive marks typically share a brush. Resolve its stored key once per run.
        previous = brush = None
        for key, kind, box, args, lock, bkey, sel, asset, n, *extra in entries:
            frame = None
            if extra:
                if (
                    len(extra) != 1
                    or len(extra[0]) != 4
                    or any(type(v) is not int or abs(v) >= 10_000_000 for v in extra[0])
                ):
                    raise ValueError("invalid paper frame")
                frame = tuple(extra[0])
                if frame[2:] not in self.extents:
                    Surface(*frame[2:], 128)
                    self.extents.add(frame[2:])
                frame = self.frames.setdefault(frame, frame)
            if bkey != previous:
                brush = self.read_brush(bkey)
                previous = bkey
            args = _freeze(args)
            if not isinstance(n, int) or n < 0 or start + n > len(data):
                raise ValueError("invalid page length")
            if kind in ("raster", "raster16"):
                w, h = args[1]
                payload = self.asset(asset, w * h * (8 if kind == "raster16" else 4))
                kind = "raster"
                if payload is None or n:
                    raise ValueError("missing raster")
            elif kind == "stroke":
                payload = data[start : start + n]
                if (
                    not brush
                    or n < HEADER.size
                    or HEADER.unpack_from(payload)[0] * POINT.size != n - HEADER.size
                ):
                    raise ValueError(f"invalid stroke record {key}")
            elif kind in ("filter", "polygon", "gradient", "shade") and n == 0:
                payload = b""
            else:
                raise ValueError(f"unknown or invalid operation {kind!r}")
            start += n
            mask = self.asset(sel, frame[2] * frame[3]) if frame else self.mask(sel)
            if mask is not None and kind in ("gradient", "shade"):
                # Older projects could move a paper-edge mask while retaining
                # the pre-move bounds. Rebuild the search extent in memory only.
                x, y, w, h = frame or (0, 0, *self.size)
                box = (x, y, x + w, y + h)
            result.append(
                Op(key, sys.intern(kind), tuple(box), args, payload, brush, lock, mask, frame)
            )
        if start != len(data):
            raise ValueError("trailing page data")
        page = Page(result, digest)
        page.resources = _resources(entries)
        return page

    def block(self, data):
        key, name, modified, pages = json.loads(data)
        return Block(
            tuple(self.get("page", p, lambda data, key=p: self.page(data, key)) for p in pages),
            key,
            name,
            modified,
        )

    def layer(self, data):
        layer, blocks, mask = self.layer_header(data)
        layer.blocks = [self.get("block", key, self.block) for key in blocks]
        layer.mask = self.mask(mask)
        return layer

    @staticmethod
    def layer_header(data):
        node = json.loads(data)
        group_mode = node["mode"] == "pass_through" and node["children"] is not None
        if (node["mode"] not in LAYER_MODES and not group_mode) or not 0 <= node["opacity"] <= 1:
            raise ValueError("invalid layer metadata")
        if node.get("adjustment") is not None:
            kind, amount = node["adjustment"]
            if (
                kind not in ("brightness", "saturation", "contrast", "sharpness", "blur")
                or not 0 <= amount <= (256 if kind == "blur" else 10)
                or node["children"] is not None
                or node["blocks"]
                or node["mode"] != "normal"
                or node["clip"]
                or node["alpha_lock"]
            ):
                raise ValueError("invalid adjustment layer")
            node["adjustment"] = (kind, amount)
        blocks = node.pop("blocks")
        mask = node.pop("mask")
        return Layer(**node), blocks, mask

    def state_header(self, key):
        roots, layers, active, tags, *extent = json.loads(_read_blob(self.db, key, "state"))
        if len(extent) > 1:
            raise ValueError("invalid canvas record")
        space, depth = "linear", 16
        if extent:
            width, height, ppi, *colour = extent[0]
            if colour:
                space, depth = colour
                if (
                    space not in ("linear", "srgb")
                    or type(depth) is not int
                    or depth not in (8, 16)
                ):
                    raise ValueError("invalid document colour settings")
            self.size = width, height
        else:
            self.size, ppi = self.original, 72
        check_ppi(ppi)
        if not all(type(n) is int and n > 0 for n in self.size) or len(self.size) != 2:
            raise ValueError("invalid canvas size")
        return roots, layers, active, tags, ppi, space, depth

    def state(self, key):
        roots, layers, active, tags, ppi, space, depth = self.state_header(key)
        if self.size not in self.extents:
            Surface(*self.size, 128)
            self.extents.add(self.size)
        nodes = {}
        for k in layers:
            layer = self.get("layer", k, self.layer)
            nodes[layer.id] = layer
        todo = roots.copy()
        visited = set()
        while todo:
            cur = todo.pop()
            if cur in visited or cur not in nodes:
                raise ValueError("invalid layer tree")
            visited.add(cur)
            todo.extend(nodes[cur].children or [])
        if (
            visited != nodes.keys()
            or active not in nodes
            or nodes[active].children is not None
            or nodes[active].adjustment is not None
        ):
            raise ValueError("incomplete layer graph")
        return State(
            roots,
            nodes,
            active,
            {k: tuple(v) for k, v in tags.items()},
            self.size,
            ppi,
            space,
            depth,
        )


class _OutlineReader(_Reader):
    """Read only the current layer tree. Never publish partial layers to a document or cache."""

    def __init__(self, db, size):
        super().__init__(db, size)
        self.masked = set()
        self.blocks = {}

    def layer(self, data):
        layer, blocks, mask = self.layer_header(data)
        self.blocks[layer.id] = blocks
        if mask is not None:
            self.masked.add(layer.id)
        return layer

    def counts(self, manifest, resident):
        counts = manifest.get("layer_counts")
        if counts is not None:
            if (
                not isinstance(counts, dict)
                or counts.keys() != self.blocks.keys()
                or any(type(v) is not int or v < 0 for v in counts.values())
            ):
                raise ValueError("invalid layer counts")
            return counts

        # Legacy pages can be partially full anywhere after a delete. Only read
        # their checksummed headers, without decoding paths, masks or brushes.
        # A resident reader can remember just counts until it opens the real
        # pages. Never trust an ID alone or keep the underlying payload here.
        def page_count(key):
            packed = _packed(self.db, key, "page")
            if resident is not None:
                stamp = _packed_hash(key, packed)
                entry = resident.objects.get(("page", key))
                if entry is not None and stamp == entry[0]:
                    return len(entry[1].ops)
                if stamp in resident.page_counts:
                    return resident.page_counts[stamp]
            data = _unpack(packed, key, "page")
            length = struct.unpack_from("<I", data)[0]
            count = len(json.loads(data[4 : 4 + length]))
            if (
                resident is not None
                and not resident.objects
                and len(resident.page_counts) < min(4096, resident.budget // 512)
            ):
                resident.page_counts[stamp] = count
            return count

        def block_count(data):
            return sum(page_count(key) for key in json.loads(data)[3])

        return {
            k: sum(self.get("block", key, block_count) for key in blocks)
            for k, blocks in self.blocks.items()
        }

    def paint_key(self, record):
        # Roots encode paint order. Layer digests include every block, mask
        # and group child. Selecting a target or changing tags is not a repaint.
        roots, layers, *_ = self.state_header(record.root)
        return self.size, roots, frozenset(layers)


def _metadata(db):
    if db.execute("PRAGMA application_id").fetchone()[0] != APP_ID:
        raise ValueError("not a PhotoMind project")
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version not in (FORMAT, COMPACT_FORMAT):
        raise ValueError("unsupported project format")
    row = db.execute("SELECT token,manifest,digest FROM current WHERE id=1").fetchone()
    if not row or _hash("manifest", row[1]) != row[2]:
        raise ValueError("missing or corrupt project manifest")
    meta = json.loads(row[1])
    if meta.get("format", FORMAT) != version:
        raise ValueError("inconsistent project format")
    if meta["engine"] != ENGINE_VERSION:
        raise ValueError(f"engine version {meta['engine']} required for exact replay")
    generation = meta.get("generation", 0)
    if type(generation) is not int or not 0 <= generation < 2**53:
        raise ValueError("invalid save generation")
    return row[0], meta


def _initialize(db, version):
    db.execute(f"PRAGMA application_id={APP_ID}")
    db.execute(f"PRAGMA user_version={version}")
    for statement in _TABLES:
        db.execute(statement)


def _publish(db, doc, token, indices):
    # Recovery writers carry only the frozen history and head. Derive the
    # index from the exact revision being published, never a live canvas.
    state = doc._history[doc.version].state
    payload = _json(
        {
            "doc": doc._doc_id,
            "width": doc.width,
            "height": doc.height,
            "tile": doc._renderer.size[2],
            "engine": ENGINE_VERSION,
            "head": doc.version,
            "redo": doc._redo,
            "count": len(doc._history),
            "layer_counts": {k: n.count for k, n in state.nodes.items()},
            **indices,
            **({"choices": list(doc._choices.items())} if doc._choices else {}),
            **({"version_names": doc._version_names} if doc._version_names else {}),
        }
    )
    db.execute(
        "INSERT OR REPLACE INTO current VALUES (1,?,?,?)",
        (token, payload, _hash("manifest", payload)),
    )


class _BrushGroups:
    """Only the return of an independent file can share these checks."""

    def __init__(self):
        self.checked: set[bytes] = set()

    def check_brushes(self, group):
        # The working copy and original usually have the same record order.
        # Match bounded groups of exact (digest, compressed bytes) pairs. A
        # repack or reordering costs a normal decode, never a weaker check.
        h = sha256()
        for key, data in group:
            name = key.encode()
            h.update(struct.pack("<II", len(name), len(data)))
            h.update(name)
            h.update(data)
        signature = h.digest()
        if signature not in self.checked:
            for key, data in group:
                _unpack(data, key, "brush")
            if len(self.checked) < 4096:
                self.checked.add(signature)


class _Handoff(NamedTuple):
    """A delayed write must prove the original again, even with an unchanged token."""

    token: str
    head: str
    proof: _TrialBase | _BrushGroups | None

    def verify(self, db, meta, doc):
        if meta["head"] != self.head:
            raise ConflictError("原工程已更新，请先同步磁盘版本")
        # An in-memory trial can prove the entire original without decoding
        # it again. A different SQLite layout (including a checkpoint), an
        # evicted proof or a small budget simply takes the checked path.
        if isinstance(self.proof, _TrialBase):
            free = doc._renderer.budget - doc._renderer.cached_bytes
            if self.proof.matches(_trial_digest(db, free // 2), self.token):
                return self.proof.saved.links
        # Work on the actual write snapshot. An unchanged token cannot rule out
        # missing or damaged resources in another copy. Borrow the validated
        # parent state even when the Agent has resized the canvas.
        groups = self.proof if isinstance(self.proof, _BrushGroups) else None
        try:
            base = doc._history[self.head].state
            _, _, _, reader = _read_history(db, meta, base, handoff=groups)
            # Keep only keys. The writer can now skip entire old pages, even
            # on large returns, without trusting orphan records in this file.
            return reader.links
        except (ValueError, KeyError, TypeError, zlib.error, struct.error) as exc:
            if groups is None:
                raise ConflictError("原工程校验失败，未写入修改") from exc
            raise ConflictError("原工程校验失败，已保留独立工作副本") from exc


def _persist(doc, path, token, *, created, copy_format=None, page_keys=None, shared=None):
    mode = "rwc" if created else "rw"
    with closing(sqlite3.connect(path.as_uri() + "?mode=" + mode, uri=True, timeout=5)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA synchronous=FULL")
        if created:
            # A full copy revisits the digest index in random order. Give
            # this connection up to 8 MiB, keeping incremental saves small.
            db.execute("PRAGMA cache_size=-8192")
        with db:
            db.execute("BEGIN IMMEDIATE")
            # Order successful writes to this file, including undo and redo.
            # A revision or a mark count alone cannot order concurrent senders.
            generation = 1
            verified = None
            if created:
                version = copy_format or FORMAT
                _initialize(db, version)
                orders = {}
                clocks = {}
                attachments = {}
            else:
                prior, meta = _metadata(db)
                version = meta.get("format", FORMAT)
                generation += meta.get("generation", 0)
                if generation >= 2**53:
                    raise ValueError("save generation exhausted")
                orders = meta.get("paint_order", {})
                clocks = meta.get("stroke_clock", {})
                attachments = meta.get("attachments", {})
                expected = doc._file_versions[path]
                if prior != expected.token or meta["doc"] != doc._doc_id:
                    raise ConflictError("file changed since open/save. Use a new path or reload.")
                if isinstance(expected, _Handoff):
                    verified = expected.verify(db, meta, doc)
                else:
                    verified = expected.links
                    # Replace this path's delta. Normal saves never grow the chain.
                    shared = expected.shared
            known = set() if created else {r[0] for r in db.execute("SELECT id FROM revisions")}
            writer = _Writer(
                db,
                fresh=created,
                compact=version == COMPACT_FORMAT,
                page_keys=page_keys,
                verified=verified,
            )
            original = next(iter(doc._history.values())).state.size
            for rev in doc._history.values():
                if rev.id in known:
                    continue
                root = writer.state(rev.state, original)
                if rev.state.attachments:
                    from .attachments import write

                    previous = doc._history[rev.parent].state.attachments if rev.parent else {}
                    attachments[rev.id] = write(
                        writer, rev.state.attachments, previous, attachments.get(rev.parent)
                    )
                if rev.timing:
                    clocks[rev.id] = writer.put("clock", rev.timing)
                if rev.runs:
                    # Optional, checksummed resources keep the v1 revision and
                    # state records readable by clients unaware of playback.
                    orders[rev.id] = writer.put("order", _json(rev.runs))
                data = _json(
                    [
                        rev.id,
                        rev.parent,
                        rev.label,
                        rev.created,
                        root,
                        rev.restored_from,
                        rev.request,
                        rev.digest,
                    ]
                )
                db.execute(
                    "INSERT INTO revisions VALUES (?,?,?)",
                    (rev.id, data, _hash("revision", data)),
                )
            indices = {"paint_order": orders, "stroke_clock": clocks, "generation": generation}
            if attachments:
                indices["attachments"] = attachments
            if version != FORMAT:
                indices["format"] = version
            if original != doc.size:
                indices["original_size"] = original
            _publish(db, doc, token, {k: v for k, v in indices.items() if v})
            saved = _Saved.capture(token, writer.links, shared)
    return generation, saved


def save(doc, path: Path, *, copy_format=None, page_keys=None, share_from=None):
    from .files import RENDER_FORMATS

    # Avoid putting SQLite under an export extension. Keep old, misnamed documents editable.
    suffix = path.suffix[1:].lower()
    path = path.resolve()
    if suffix in RENDER_FORMATS and path not in doc._file_versions:
        raise ValueError(
            f"save() writes native projects. Use save('art.photomind') and export('final.{suffix}')."
        )
    token = uid()
    if path.exists():
        if copy_format is not None:
            raise FileExistsError(f"{path} already exists")
        if path not in doc._file_versions:
            raise ConflictError("target exists. Open that project or choose a new path.")
        generation, saved = _persist(doc, path, token, created=False, page_keys=page_keys)
    else:
        pending = doc._file_versions.get(path)
        if isinstance(pending, _Handoff):
            if not isinstance(pending.proof, _BrushGroups):
                raise ConflictError("trial requires the original project and base")
            raise ConflictError("原工程已移走，已保留独立工作副本")
        # A crash before the first SQLite commit must not leave an empty file under the
        # requested name. Publish a closed file on the same volume, without replacing
        # a concurrently created document. Later saves use normal SQLite transactions.
        # Stage directly in the destination directory. On Windows a private temporary
        # folder would give the renamed project its owner-only ACL, blocking coworkers.
        staging = path.with_name(f".impasto-{uid()}.tmp")
        with staging.open("xb"):
            pass
        try:
            generation, saved = _persist(
                doc,
                staging,
                token,
                created=True,
                copy_format=copy_format,
                page_keys={} if copy_format is not None else page_keys,
                shared=(
                    doc._file_versions.get(share_from)
                    if copy_format is None and path not in doc._file_versions
                    else None
                ),
            )
            try:
                if os.name == "nt":
                    os.rename(staging, path)
                else:
                    os.link(staging, path)
            except FileExistsError as exc:
                raise ConflictError("another writer created the target file") from exc
        finally:
            staging.unlink(missing_ok=True)
    if copy_format is None:
        doc._file_versions[path] = saved
        doc._live_generation = generation
    return path


def _source_version(db, doc, source):
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA query_only=ON")
    db.execute("BEGIN")
    token, meta = _metadata(db)
    saved = doc._file_versions.get(source)
    if not isinstance(saved, _Saved) or token != saved.token or meta["head"] != doc.version:
        raise ConflictError("原工程已更新，请先同步磁盘版本")
    return meta


def working_copy(doc, source: Path, target: Path):
    """Copy a saved revision, including every branch and mark, without rerendering it."""
    doc._idle()
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as db:
        _source_version(db, doc, source)
        with target.open("xb"):
            pass
        try:
            with closing(sqlite3.connect(target)) as copy:
                db.backup(copy)
        except BaseException:
            target.unlink(missing_ok=True)
            raise


def read_continuation(doc, source: Path, target: Path, **options):
    """Bind a verified append-only continuation to the original save guard. No writes."""
    return check_continuation(doc, source, target, **options)[0]


def check_continuation(doc, source: Path, target: Path, **options):
    """Also return the work file's save token and head digest from the verified snapshot."""
    doc._idle()
    if target.is_symlink() or target.stat().st_nlink != 1:
        raise ValueError("工作副本需要是独立的原生工程")
    saved = doc._file_versions.get(source)
    if not isinstance(saved, _Saved):
        raise ConflictError("原工程已更新，请先同步磁盘版本")
    groups = _BrushGroups()
    candidate = load(type(doc), target, reuse=doc, _handoff=groups, **options)
    if (
        doc._doc_id != candidate._doc_id
        or doc._renderer.size[2] != candidate._renderer.size[2]
        or next(iter(doc._history.values())).state.size
        != next(iter(candidate._history.values())).state.size
        or doc._choices != candidate._choices
        or any(doc._version_names.get(k) != candidate._version_names.get(k) for k in doc._history)
    ):
        raise ConflictError("工作副本已被替换，原工程保持不变")
    with (
        closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as db,
        closing(sqlite3.connect(target.as_uri() + "?mode=ro", uri=True)) as copy,
    ):
        original = _source_version(db, doc, source)
        updated = _source_version(copy, candidate, target)
        indices = [
            (original.get(k, {}), updated.get(k, {}))
            for k in ("paint_order", "stroke_clock", "attachments")
        ]
        digests = dict(copy.execute("SELECT id,digest FROM revisions"))
        for key, digest in db.execute("SELECT id,digest FROM revisions"):
            if digests.get(key) != digest or any(a.get(key) != b.get(key) for a, b in indices):
                raise ConflictError("工作副本改写了旧版本，原工程保持不变")
    # Undoing back to the starting point can still leave a new redo branch.
    # The desktop discards the working copy after a successful return.
    proof = candidate._file_versions[target].token, digests[candidate.version]
    if candidate.version == doc.version and len(candidate._history) == len(doc._history):
        return None, proof
    key = candidate.version
    while key not in doc._history:
        key = candidate._history[key].parent
        if key is None:
            break
    if key != doc.version:
        raise ConflictError("改稿未接续当前版本，已保留独立副本")
    candidate._file_versions = {source: _Handoff(saved.token, doc.version, groups)}
    return candidate, proof


@contextmanager
def _snapshot(path):
    # Opening read/write permits SQLite recovery of a hot rollback journal after a crash.
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        token, m = _metadata(db)
        yield db, token, m


class _Record(NamedTuple):
    id: str
    parent: str | None
    label: str
    created: str
    root: str
    restored_from: str | None
    request: str | None
    request_hash: str | None


def _revision(key, data, digest):
    if _hash("revision", data) != digest:
        raise ValueError("history checksum mismatch")
    record = json.loads(data)
    if len(record) != 8 or record[0] != key:
        raise ValueError("broken history link")
    return _Record(*record)


def _records(db):
    known = set()
    for key, data, digest in db.execute("SELECT id,record,digest FROM revisions ORDER BY rowid"):
        record = _revision(key, data, digest)
        if record.parent is not None and record.parent not in known:
            raise ValueError("broken history link")
        known.add(key)
        yield record


def _index(m, history):
    if len(history) != m["count"] or m["head"] not in history:
        raise ValueError("incomplete history")
    names = m.get("version_names", {})
    if not isinstance(names, dict) or any(
        key not in history or not text or version_title(text) != text for key, text in names.items()
    ):
        raise ValueError("invalid version names")
    choices = {}
    if "choices" in m:
        from .trials import load_choices

        choices = load_choices(m["choices"], history)
    prev = m["head"]
    for k in reversed(m["redo"]):
        if k not in history or history[k].parent != prev:
            raise ValueError("bad redo cursor")
        prev = k
    return names, choices


def info(path, *, brief=False, tags=False, recent=0, resident=None):
    """Inspect published metadata in one transaction. Never construct a partial Canvas."""
    with _snapshot(path.resolve(strict=True)) as (db, _, m):
        head = m["head"]
        if brief and not recent:
            row = db.execute("SELECT record,digest FROM revisions WHERE id=?", (head,)).fetchone()
            if row is None:
                raise ValueError("incomplete history")
            current = _revision(head, *row)
        else:
            history = {r.id: r for r in _records(db)}
            names, choices = _index(m, history)
            current = history[head]
        size = m["width"], m["height"]
        reader = _OutlineReader(db, tuple(m.get("original_size", size)))
        state = reader.state(current.root)
        if state.size != size:
            raise ValueError("inconsistent canvas size")
        if brief:
            result = state.brief(head, masked=reader.masked)
        else:
            if resident is not None and m.get("layer_counts") is None:
                resident.bind((path.resolve(), m["doc"], (*size, m["tile"])))
            result = state.summary(
                head,
                history,
                m["redo"],
                names,
                choices,
                masked=reader.masked,
                counts=reader.counts(m, resident),
            )
        if tags:
            result["tags"] = state.tags
        if recent:
            versions = [current]
            if recent > 1:
                paint = reader.paint_key(current)
                while current.parent is not None and len(versions) < recent:
                    current = history[current.parent]
                    parent_paint = reader.paint_key(current)
                    if parent_paint != paint:
                        versions.append(current)
                    paint = parent_paint
            result["recent"] = [
                {"revision": r.id, "label": names.get(r.id, r.label)} for r in reversed(versions)
            ]
        return result


def brief(path, *, tags=False):
    return info(path, brief=True, tags=tags)


def history(path, limit):
    with _snapshot(path.resolve(strict=True)) as (db, _, m):
        rows = {r.id: r for r in _records(db)}
        names, _ = _index(m, rows)
        return {
            "revision": m["head"],
            "history": history_rows(rows, m["head"], names, limit),
        }


def _read_history(db, m, reuse, resident=None, *, handoff=None):
    size = m["width"], m["height"]
    reader = _Reader(db, size, reuse, resident, compact=m.get("format") == COMPACT_FORMAT)
    reader.original = tuple(m.get("original_size", size))
    history = {}
    clocks = m.get("stroke_clock", {})
    if not isinstance(clocks, dict) or not all(isinstance(v, str) for v in clocks.values()):
        raise ValueError("invalid stroke clock index")
    orders = m.get("paint_order", {})
    if not isinstance(orders, dict) or not all(isinstance(k, str) for k in orders.values()):
        raise ValueError("invalid paint order index")
    attachments = m.get("attachments", {})
    if not isinstance(attachments, dict):
        raise ValueError("invalid attachment index")
    if attachments:
        from .attachments import Reader

        payloads = Reader(reader)
    for key, parent, label, stamp, root, origin, request, request_hash in _records(db):
        state = reader.state(root)
        if key in attachments:
            state.attachments = payloads.load(attachments[key])
        runs = ()
        if key in orders:
            rows = json.loads(_read_blob(db, orders[key], "order"))
            if not isinstance(rows, list) or any(
                not isinstance(run, list)
                or len(run) != 2
                or not isinstance(run[0], str)
                or type(run[1]) is not int
                or run[1] <= 0
                for run in rows
            ):
                raise ValueError("invalid paint order")
            runs = tuple((layer, n) for layer, n in rows)
        timing = _read_blob(db, clocks[key], "clock") if key in clocks else b""
        if len(timing) % STAMP.size or any(n == 0 or t <= 0 for n, t in STAMP.iter_unpack(timing)):
            raise ValueError("invalid stroke timing")
        history[key] = Revision(
            key, parent, label, stamp, state, origin, request, request_hash, runs, timing
        )
    reader.verify_borrowed(handoff)
    if not clocks.keys() <= history.keys():
        raise ValueError("clock for unknown revision")
    if not orders.keys() <= history.keys():
        raise ValueError("paint order for unknown revision")
    if not attachments.keys() <= history.keys():
        raise ValueError("attachments for unknown revision")
    names, choices = _index(m, history)
    if (
        history[m["head"]].state.size != size
        or next(iter(history.values())).state.size != reader.original
    ):
        raise ValueError("inconsistent canvas size")
    return history, names, choices, reader


def load(cls, path, *, reuse=None, resident=None, _handoff=None, keep_base=False, **kwargs):
    path = path.resolve(strict=True)
    with _snapshot(path) as (db, token, m):
        doc = cls(m["width"], m["height"], tile_size=m["tile"], **kwargs)
        if resident is not None:
            resident.bind((path, m["doc"], doc._renderer.size))
        doc._doc_id = m["doc"]
        keep_base = keep_base and reuse is None and _handoff is None
        prior = resident.trial_base(db, doc, token) if keep_base and resident is not None else None
        if prior is not None:
            doc._history = prior.history.copy()
            doc._version_names, doc._choices = _index(m, doc._history)
            saved = prior.saved
        else:
            doc._history, doc._version_names, doc._choices, reader = _read_history(
                db, m, reuse._state if reuse is not None else None, resident, handoff=_handoff
            )
            saved = _Saved(token, frozenset(reader.links))
        doc._requests = {r.request: r.id for r in doc._history.values() if r.request}
        doc._head = m["head"]
        doc._state = doc._history[doc._head].state
        doc._redo = m["redo"]
        doc._live_generation = m.get("generation", 0)
        if resident is not None:
            if prior is not None:
                resident._resume(doc)
            else:
                prior = resident.finish(doc, reader, saved, keep_base)
        doc._file_versions[path] = _Handoff(token, doc.version, prior) if keep_base else saved
        return doc
