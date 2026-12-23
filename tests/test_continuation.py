"""Returning an Agent edit must not commit an unreadable original."""

import sqlite3
import zlib
from contextlib import closing

import numpy as np
import pytest
from impasto import Canvas, ConflictError, storage
from impasto.bridge import Workspace


def draft(folder, *, compact=False, trial=False):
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
    if trial:
        child.stroke([(4, 20), (40, 7)], "red", 4, flow=0.25)
    else:
        child.layer("second")
        child.stroke([(4, 20), (40, 7)], "red", 4)
    child.save(work)
    return src, work, opened


def test_handoff_requires_a_known_saved_source(tmp_path):
    src, work, opened = draft(tmp_path)
    with pytest.raises(ConflictError):
        storage.read_continuation(opened, tmp_path / "unknown.photomind", work)
    pending = storage.read_continuation(opened, src, work)
    with pytest.raises(ConflictError):
        storage.read_continuation(pending, src, work)
    pending.save(src)
    assert Canvas.open(src).version == pending.version


def insert_bad_link(src, work, kind):
    """Only the candidate references this key. The original still opens."""
    with closing(sqlite3.connect(src)) as db, closing(sqlite3.connect(work)) as copy, db:
        known = {key for (key,) in db.execute("SELECT digest FROM objects")}
        key, packed = next(
            row
            for row in copy.execute("SELECT digest,data FROM objects WHERE kind=?", (kind,))
            if row[0] not in known
        )
        db.execute("INSERT INTO objects VALUES (?,?,?)", (key, kind, b"bad"))
    return key, packed


def test_save_as_shares_only_proven_links_and_keeps_write_tokens_separate(tmp_path):
    doc = Canvas(48, 32)
    doc.stroke([(5, 1), (30, 14)], "navy", 8)
    paths = [(tmp_path / f"v{i}.photomind").resolve() for i in range(5)]
    original = doc.version
    doc.save(paths[0])
    base = doc._file_versions[paths[0]]
    doc.save(paths[1])
    twin = doc._file_versions[paths[1]]
    assert base.token != twin.token and base.added is twin.added
    prior = twin
    for i, path in enumerate(paths[2:]):
        doc.stroke([(i, 12)], "red", 3, seed=i)
        doc.save(path)
        stamp = doc._file_versions[path]
        assert stamp.shared is prior and stamp.added.isdisjoint(prior.links)
        assert stamp.links == Canvas.open(path)._file_versions[path].links
        prior = stamp

    # A normal save replaces this file's suffix, even when switching paths.
    for path in (paths[2], paths[-1], paths[2]):
        parent = doc._file_versions[path].shared
        doc.stroke([(17, 10)], "white", 4)
        doc.save(path)
        assert doc._file_versions[path].shared is parent
        loaded = Canvas.open(path)
        assert list(loaded._history) == list(doc._history)
        np.testing.assert_array_equal(loaded.read(linear=True), doc.read(linear=True))

    # This page was verified in a later copy, never in the first file.
    key, packed = insert_bad_link(paths[0], paths[-1], "page")
    with pytest.raises(ConflictError):
        doc.save(paths[0])
    assert Canvas.open(paths[0]).version == original and doc._file_versions[paths[0]] is base
    with closing(sqlite3.connect(paths[0])) as db, db:
        db.execute("UPDATE objects SET data=? WHERE digest=?", (packed, key))
    doc.save(paths[0])
    other = Canvas.open(paths[1])
    other.stroke([(18, 8)], "green", 6)
    other.save(paths[1])
    with pytest.raises(ConflictError):
        doc.save(paths[1])
    assert Canvas.open(paths[1]).version == other.version
    assert Canvas.open(paths[0]).version == doc.version


@pytest.mark.parametrize("compact", [False, True])
@pytest.mark.parametrize("kind", ["brush", "page", "block", "layer", "state"])
def test_handoff_checks_new_links_to_orphaned_objects(tmp_path, compact, kind):
    src, work, opened = draft(tmp_path, compact=compact)
    child = Canvas.open(work)
    child.stroke([(7, 6)], "lime", 3, flow=0.25)
    child.save(work)
    pending = storage.read_continuation(opened, src, work)
    key, packed = insert_bad_link(src, work, kind)
    assert Canvas.open(src).version == opened.version
    with pytest.raises(ConflictError):
        pending.save(src)
    assert Canvas.open(src).version == opened.version
    assert Canvas.open(work).version == child.version
    with closing(sqlite3.connect(src)) as db, db:
        db.execute("UPDATE objects SET data=? WHERE digest=?", (packed, key))
    pending.save(src)
    np.testing.assert_array_equal(Canvas.open(src).read(linear=True), child.read(linear=True))


@pytest.mark.parametrize("compact", [False, True])
@pytest.mark.parametrize("kind", ["brush", "page", "block", "layer", "state"])
def test_accept_validates_new_links_before_committing(tmp_path, compact, kind):
    src, work, doc = draft(tmp_path, compact=compact, trial=True)
    key, data = insert_bad_link(src, work, kind)
    ws = Workspace(tmp_path, resident=True)
    with pytest.raises(ConflictError):
        ws.accept(src.name, work.name, doc.version)
    assert Canvas.open(src).version == doc.version
    # A retry can adopt the original candidate after repairing the unreachable row.
    with closing(sqlite3.connect(src)) as db, db:
        db.execute("UPDATE objects SET data=? WHERE digest=?", (data, key))
    receipt = ws.accept(src.name, work.name, doc.version)
    restored = Canvas.open(src)
    assert receipt["revision"] == restored.version
    np.testing.assert_array_equal(restored.read(linear=True), Canvas.open(work).read(linear=True))


def test_resident_trial_is_still_available_after_a_bad_resource(tmp_path):
    src, _, owner = draft(tmp_path)
    ws = Workspace(tmp_path, resident=True)
    mark = {"op": "stroke", "path": [[5, 8], [23, 14]], "color": "lime", "opacity": 0.63}
    trial = ws.preview_edit(src.name, owner.version, {"try": [mark]})[0]["trial"]
    ws.stage_edit(src.name, "other.photomind", owner.version, [mark])
    key, _ = insert_bad_link(src, tmp_path / "other.photomind", "brush")
    with pytest.raises(ConflictError):
        ws.apply(src.name, owner.version, {"accept": trial}, feedback="preview")
    assert Canvas.open(src).version == owner.version
    with closing(sqlite3.connect(src)) as db, db:
        db.execute("DELETE FROM objects WHERE digest=?", (key,))
    saved = ws.apply(src.name, owner.version, {"accept": trial}, feedback="preview")
    assert Canvas.open(src).version == saved["revision"] != owner.version


def test_resident_save_reuses_validated_masks_without_retaining_brush_keys(tmp_path, monkeypatch):
    path = tmp_path / "masked.photomind"
    canvas = Canvas(48, 32)
    canvas.configure(mask=np.arange(48 * 32, dtype="u1").reshape(32, 48))
    canvas.layer("edits")
    canvas.stroke([(2, 2)], "lime", 4)
    canvas.save(path)
    ws = Workspace(tmp_path, resident=True)
    ws.open(path.name)
    doc = ws.open(path.name)
    read = storage._unpack

    def trace(data, key, kind, *limits):
        assert kind != "asset", "redecoded a mask while saving another layer"
        return read(data, key, kind, *limits)

    monkeypatch.setattr(storage, "_unpack", trace)
    doc.stroke([(9, 5)], "pink", 3)
    doc.save(path)
    with closing(sqlite3.connect(path)) as db:
        assert not any(
            key in doc._file_versions[path.resolve()].links
            for (key,) in db.execute("SELECT digest FROM objects WHERE kind='brush'")
        )


def test_handoff_at_same_head_keeps_the_agents_redo_branch(tmp_path):
    src, work, opened = draft(tmp_path)
    agent = Canvas.open(work)
    tip = agent.version
    while agent.version != opened.version:
        agent.undo()
    agent.save(work)
    pending = storage.read_continuation(opened, src, work)
    pending.save(src)
    result = Canvas.open(src)
    assert result.version == opened.version
    assert result.redo() == agent.redo()
    assert result.redo() == agent.redo() == tip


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


@pytest.mark.parametrize("compact", [False, True])
@pytest.mark.parametrize("reuse", [False, True])
def test_large_handoff_rechecks_only_changed_brush_groups(tmp_path, monkeypatch, compact, reuse):
    src, work = tmp_path / "source.photomind", tmp_path / "working.photomind"
    doc = Canvas(32, 32)
    with doc.edit():
        # Include both complete groups and a short final group in each format.
        for i in range(543):
            doc.stroke([(8, 9), (18, 24)], "teal", 3, flow=(i + 1) / 550, seed=i)
    if compact:
        doc.export(src, policy="compact")
    else:
        doc.save(src)
    opened = Canvas.open(src)
    storage.working_copy(opened, src, work)
    agent = Canvas.open(work)
    agent.layer("next")
    if reuse:
        agent.stroke([(18, 6)], "teal", 3, flow=1 / 550, seed=0)
    else:
        agent.stroke([(18, 6)], "red", 6)
    agent.save(work)
    pending = storage.read_continuation(opened, src, work)
    checks = []
    unpack = storage._unpack

    def trace(data, key, kind, *limits):
        if kind == "brush":
            checks.append(key)
        return unpack(data, key, kind, *limits)

    monkeypatch.setattr(storage, "_unpack", trace)
    with closing(sqlite3.connect(src)) as db, db:
        records = db.execute(
            "SELECT digest,data FROM objects WHERE kind='brush' ORDER BY rowid"
        ).fetchall()
        assert len(records) == 543
        first, last = records[0], records[-1]
        db.execute("UPDATE objects SET data=? WHERE digest=?", (first[1], last[0]))
    with pytest.raises(ConflictError):
        pending.save(src)
    assert last[0] in checks and len(checks) <= (256 if reuse else 128)
    assert (first[0] in checks) == reuse
    with closing(sqlite3.connect(src)) as db, db:
        # A new encoding is legal and must still go through the full decoder.
        data = zlib.compress(zlib.decompress(last[1]), 0)
        assert data != last[1]
        db.execute("UPDATE objects SET data=? WHERE digest=?", (data, last[0]))
    checks.clear()
    pending.save(src)
    assert last[0] in checks and 1 <= len(checks) <= 128
    reopened = Canvas.open(src)
    np.testing.assert_array_equal(reopened.read(linear=True), agent.read(linear=True))
    assert reopened.version == agent.version
    assert reopened.undo() == agent.undo()
