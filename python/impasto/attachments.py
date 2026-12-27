"""Optional, content-addressed revision attachments. The payload is always inert bytes."""

from __future__ import annotations

import json
import re
import zlib

from .storage import _json, _revision, _snapshot, _unpack

MAX_BYTES = 16 << 20
MAX_REVISION = 64 << 20
MAX_HISTORY = 256 << 20
MAX_NAMES = 256
MAX_ENTRIES = 262144
_NAME = re.compile(r"[a-z][a-z0-9-]*(?:\.[a-z][a-z0-9-]*)+")
_DIGEST = re.compile(r"[0-9a-f]{64}")


def check_name(name):
    if type(name) is not str or len(name) > 128 or not _NAME.fullmatch(name):
        raise ValueError("expected a dotted attachment name such as studio.notes (max 128)")


def check_size(entries):
    if len(entries) > MAX_NAMES or any(len(data) > MAX_BYTES for data in entries.values()):
        raise ValueError("attachment count or individual size limit exceeded")
    if sum(map(len, entries.values())) > MAX_REVISION:
        raise ValueError("attachment revision size limit exceeded")


def check_commit(history, entries):
    """Enforce the reader's total budget before committing, including trial merges."""
    check_size(entries)
    maps = {id(entries): entries}
    for rev in history.values():
        previous = rev.state.attachments
        if previous:
            maps[id(previous)] = previous
    # Unchanged snapshots share a mapping. Count equal byte strings once, even
    # when two different writers supplied independently allocated copies.
    if (
        sum(map(len, maps.values())) > MAX_ENTRIES
        or sum(map(len, {value for row in maps.values() for value in row.values()})) > MAX_HISTORY
    ):
        raise ValueError("attachment history budget exceeded")


def write(writer, entries, previous, directory):
    # Painting can reuse a verified parent directory. When only a note changed,
    # look up identical immutable values in this file instead of hashing large
    # assets again. New files still verify and store every reachable object.
    if directory in writer.links and entries is previous:
        return directory

    def encode(values):
        refs = {}
        known = None
        for name, data in values.items():
            if (
                not writer.fresh
                and len(data) >= 65536
                and directory in writer.links
                and data is previous.get(name)
            ):
                if known is None:
                    known = _directory(writer.db, directory)
                if known.get(name) in writer.links:
                    refs[name] = known[name]
                    continue
            refs[name] = writer.ref("attachment", data, bytes)
        return _json(refs)

    return writer.ref("attachments", entries, encode)


def _read(db, key, kind, limit):
    if not isinstance(key, str) or not _DIGEST.fullmatch(key):
        raise ValueError("invalid attachment digest")
    # Bound both the incoming SQLite BLOB and the decompressed output. Leave
    # room for deflate overhead when the input was already compressed.
    row = db.execute(
        "SELECT data FROM objects WHERE digest=? AND kind=? AND length(data)<=?",
        (key, kind, limit + 65536),
    ).fetchone()
    if not row or type(row[0]) is not bytes:
        raise ValueError("missing or oversized attachment record")
    try:
        data = _unpack(row[0], key, kind, limit + 1)
    except zlib.error as exc:
        raise ValueError("invalid attachment compression") from exc
    if len(data) > limit:
        raise ValueError("attachment size limit exceeded")
    return data


def _directory(db, key):
    # A compact map with 256 ASCII names (128 chars) and digests fits in 64 KiB.
    data = _read(db, key, "attachments", 65536)
    try:
        names = json.loads(data)
    except RecursionError as exc:
        raise ValueError("invalid attachment directory") from exc
    if not isinstance(names, dict) or not 1 <= len(names) <= MAX_NAMES or _json(names) != data:
        raise ValueError("invalid attachment directory")
    for name, digest in names.items():
        check_name(name)
        if not isinstance(digest, str) or not _DIGEST.fullmatch(digest):
            raise ValueError("invalid attachment digest")
    return names


class Reader:
    """Verify every reachable item once. Revisions can share whole directories."""

    def __init__(self, reader):
        self.reader = reader
        self.directories = {}
        self.values = {}
        self.remaining = MAX_HISTORY
        self.entries = MAX_ENTRIES

    def load(self, key):
        if not isinstance(key, str) or not _DIGEST.fullmatch(key):
            raise ValueError("invalid attachment directory digest")
        if key in self.directories:
            return self.directories[key]
        names = _directory(self.reader.db, key)
        self.entries -= len(names)
        if self.entries < 0:
            raise ValueError("attachment history budget exceeded")
        entries = {}
        remaining = MAX_REVISION
        for name, digest in names.items():
            if digest not in self.values:
                if self.reader.check:
                    self.reader.check()
                limit = min(self.remaining, remaining, MAX_BYTES)
                data = _read(self.reader.db, digest, "attachment", limit)
                self.remaining -= len(data)
                self.values[digest] = data
                self.reader.links.add(digest)
            entries[name] = self.values[digest]
            remaining -= len(entries[name])
            if remaining < 0:
                raise ValueError("attachment revision size limit exceeded")
        self.reader.links.add(key)
        self.directories[key] = entries
        return entries


def peek(path, name):
    check_name(name)
    with _snapshot(path.resolve(strict=True)) as (db, _, meta):
        head = meta["head"]
        row = db.execute("SELECT record,digest FROM revisions WHERE id=?", (head,)).fetchone()
        if row is None:
            raise ValueError("incomplete history")
        _revision(head, *row)
        index = meta.get("attachments", {})
        if not isinstance(index, dict) or len(index) > meta["count"]:
            raise ValueError("invalid attachment index")
        if head not in index:
            return head, None
        names = _directory(db, index[head])
        if name not in names:
            return head, None
        return head, _read(db, names[name], "attachment", MAX_BYTES)
