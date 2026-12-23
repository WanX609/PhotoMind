"""Returning an Agent edit must not commit an unreadable original."""

import sqlite3
import zlib
from contextlib import closing

import numpy as np
import pytest
from impasto import Canvas, ConflictError, storage


def draft(folder, *, compact=False):
    src, work = folder / "base.photomind", folder / "work.photomind"
    author = Canvas(64, 48)
    author.stroke([(5, 1), (47, 28)], "navy", 8, opacity=0.58)
    if compact:
        author.export(src, policy="compact")
    else:
        author.save(src)
    opened = Canvas.open(src)
    storage.working_copy(opened, src, work)
    child = Canvas.open(work)
    child.layer("second")
    child.stroke([(4, 20), (40, 7)], "red", 4)
    child.save(work)
    return src, work, opened


@pytest.mark.parametrize("compact", [False, True])
@pytest.mark.parametrize("kind", ["brush", "page", "block", "state", "revision"])
def test_return_checks_original_in_the_writing_transaction(tmp_path, compact, kind):
    src, work, opened = draft(tmp_path, compact=compact)
    pending = storage.read_continuation(opened, src, work)
    expected = pending.read(linear=True)
    # A storage fault while the candidate was open leaves the save token alone.
    with closing(sqlite3.connect(src)) as db, db:
        if kind == "revision":
            db.execute("UPDATE revisions SET record=zeroblob(length(record))")
        else:
            db.execute("UPDATE objects SET data=zeroblob(length(data)) WHERE kind=?", (kind,))
        assert db.execute("SELECT changes()").fetchone()[0] > 0
        prior = db.execute("SELECT * FROM current").fetchall()
        ids = db.execute("SELECT id FROM revisions").fetchall()
    with pytest.raises(ConflictError):
        pending.save(src)
    with closing(sqlite3.connect(src)) as db:
        assert db.execute("SELECT * FROM current").fetchall() == prior
        assert db.execute("SELECT id FROM revisions").fetchall() == ids
    np.testing.assert_array_equal(Canvas.open(work).read(linear=True), expected)
    copy = tmp_path / "salvage.photomind"
    pending.save(copy)
    np.testing.assert_array_equal(Canvas.open(copy).read(linear=True), expected)


def test_handoff_refuses_removed_original(tmp_path):
    src, work, opened = draft(tmp_path)
    pending = storage.read_continuation(opened, src, work)
    src.rename(tmp_path / "moved.photomind")
    with pytest.raises(ConflictError):
        pending.save(src)
    assert not src.exists()
    assert Canvas.open(work).version == pending.version


def test_handoff_accepts_recompression_and_checks_only_once(tmp_path, monkeypatch):
    src, work, opened = draft(tmp_path)
    pending = storage.read_continuation(opened, src, work)
    with closing(sqlite3.connect(src)) as db, db:
        digest, data = db.execute("SELECT digest,data FROM objects WHERE kind='brush'").fetchone()
        alternate = zlib.compress(zlib.decompress(data), 0)
        assert data != alternate
        db.execute("UPDATE objects SET data=? WHERE digest=?", (alternate, digest))
        db.execute("INSERT INTO objects VALUES('unused', 'brush', x'00')")
    read = storage._unpack
    checks = []

    def trace(packed, key, kind):
        if key == digest:
            checks.append(key)
        return read(packed, key, kind)

    monkeypatch.setattr(storage, "_unpack", trace)
    pending.save(src)
    assert checks == [digest]
    pending.undo()
    pending.save(src)
    assert checks == [digest]
    reopened = Canvas.open(src)
    np.testing.assert_array_equal(reopened.read(linear=True), pending.read(linear=True))
    assert reopened.redo() == Canvas.open(work).version
