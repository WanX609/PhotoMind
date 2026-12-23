"""A held proposal can prove its base on both reuse and approval."""

import gc
import os
import sqlite3
import zlib
from contextlib import closing

import pytest
from impasto import Canvas, ConflictError, storage
from impasto.bridge import Workspace


def pager_available():
    with closing(sqlite3.connect(":memory:")) as db:
        return all(
            db.execute(f"PRAGMA {field}").fetchone() for field in ("page_size", "page_count")
        )


needs_image = pytest.mark.skipif(
    not hasattr(sqlite3.Connection, "serialize") or not pager_available(),
    reason="optional SQLite snapshot support",
)


def painting(path, compact=False, page_size=4096):
    doc = Canvas(48, 32)
    with doc.edit():
        with doc.selection((4, 0, 24, 30)):
            doc.stroke([(1, 1), (30, 8)], "navy", 3, seed=123)
        for i in range(600):
            doc.stroke([(i % 48, i % 32)], "blue", 3, opacity=(i + 1) / 601, angle=i / 1000, seed=i)
    if compact:
        doc.export(path, policy="compact")
    else:
        doc.save(path)
    # Sparse 64 KiB pages can legitimately exceed the fast-path allowance.
    with closing(sqlite3.connect(path)) as db:
        current = db.execute("PRAGMA page_size").fetchone()
        if current and current != (page_size,):
            db.execute(f"PRAGMA page_size={page_size}")
            db.execute("VACUUM")
            if db.execute("PRAGMA page_size").fetchone() != (page_size,):
                pytest.skip("SQLite build cannot create this test page size")
    return doc.version


def try_mark(ws, path, version, color="red"):
    mark = {"op": "stroke", "path": [[3, 4], [14, 12]], "color": color, "size": 6, "seed": 55}
    result = ws.preview_edit(path.name, version, {"try": [mark]}, size=48)
    ws.release_covered()
    return result


def arm(path, compact=False):
    version = painting(path, compact)
    ws = Workspace(path.parent, resident=True)
    try_mark(ws, path, version, "green")
    try_mark(ws, path, version, "yellow")
    return ws, version


@needs_image
@pytest.mark.parametrize("compact", [False, True])
def test_proposals_reuse_only_the_committed_snapshot(tmp_path, monkeypatch, compact):
    path = tmp_path / "paint.photomind"
    version = painting(path, compact)
    ws = Workspace(path.parent, resident=True)
    events = []
    read = storage._read_history
    digest = storage._trial_digest

    def full(*args, **kwargs):
        events.append("read")
        return read(*args, **kwargs)

    def scan(db, limit):
        events.append("scan")
        return digest(db, limit)

    monkeypatch.setattr(storage, "_read_history", full)
    monkeypatch.setattr(storage, "_trial_digest", scan)
    try_mark(ws, path, version, "green")
    try_mark(ws, path, version, "yellow")
    _, first = try_mark(ws, path, version)
    proposal, second = try_mark(ws, path, version)
    assert events == ["read", "scan", "scan", "scan", "scan"]
    held = ws._cache._trial
    assert held() is not None
    assert first == second == try_mark(Workspace(tmp_path), path, version)[1]
    events.clear()
    accepted = ws._proposal.doc
    ws.apply(path.name, version, {"accept": proposal["trial"]})
    assert events == ["scan"]
    gc.collect()
    assert held() is None and accepted.version != version
    doc = Canvas.open(path)
    assert ws.preview(path.name, size=48)[1] == second
    assert doc.undo() == version
    doc.redo()
    assert Workspace._preview(doc, None, 48)[1] == second


@pytest.mark.parametrize("kind", ["page", "brush", "block", "asset", "layer", "state", "revision"])
def test_repeated_try_cannot_hide_corruption(tmp_path, kind):
    path = tmp_path / "paint.photomind"
    ws, version = arm(path)
    stamp = path.stat()
    with closing(sqlite3.connect(path)) as db, db:
        if kind == "revision":
            changed = db.execute("UPDATE revisions SET record=zeroblob(length(record))")
        else:
            changed = db.execute(
                "UPDATE objects SET data=zeroblob(length(data)) WHERE kind=?", (kind,)
            )
        assert changed.rowcount
    os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    with pytest.raises((ValueError, zlib.error)):
        try_mark(ws, path, version)


@pytest.mark.parametrize("repeated", [False, True])
@pytest.mark.parametrize("kind", ["asset", "page", "brush", "revision"])
def test_adoption_rechecks_the_original_and_keeps_the_trial_on_failure(tmp_path, kind, repeated):
    path = tmp_path / "trial.photomind"
    ws, version = Workspace(tmp_path, resident=repeated), painting(path)
    # A second connection damages an old dependency, leaving the saved
    # revision, token and even the main database file unchanged.
    with closing(sqlite3.connect(path)) as writer:
        assert writer.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
        writer.execute("PRAGMA wal_autocheckpoint=0")
        if repeated:
            try_mark(ws, path, version, "green")
        proposal, _ = try_mark(ws, path, version)
        ticket = {"accept": proposal["trial"]}
        original = path.read_bytes()
        row = writer.execute("SELECT * FROM current").fetchone()
        if kind == "revision":
            key, data = writer.execute("SELECT id,record FROM revisions LIMIT 1").fetchone()
            writer.execute("UPDATE revisions SET record=x'00' WHERE id=?", (key,))
        else:
            key, data = writer.execute(
                "SELECT digest,data FROM objects WHERE kind=? LIMIT 1", (kind,)
            ).fetchone()
            writer.execute("DELETE FROM objects WHERE digest=?", (key,))
        writer.commit()
        with pytest.raises(ConflictError):
            ws.apply(path.name, version, ticket, feedback="preview", label="Not committed")
        assert writer.execute("SELECT * FROM current").fetchone() == row
        assert path.read_bytes() == original
        with writer:
            if kind == "revision":
                writer.execute("UPDATE revisions SET record=? WHERE id=?", (data, key))
            else:
                writer.execute("INSERT INTO objects VALUES (?,?,?)", (key, kind, data))
    # Same ticket, same logical base, different SQLite page layout.
    saved = ws.apply(path.name, version, ticket, label="Approved")
    doc = Canvas.open(path)
    assert doc.version == saved["revision"] and doc.history()[-1]["label"] == "Approved"
    assert doc.undo() == version


@needs_image
def test_adoption_without_snapshot_space_validates_the_history(tmp_path, monkeypatch):
    path = tmp_path / "trial.photomind"
    ws, version = arm(path)
    assert ws._cache._trial() is not None
    ws._proposal.doc._renderer.budget = 0
    reads = []
    read = storage._read_history

    def track(db, *args, **kwargs):
        reads.append(db.in_transaction)
        return read(db, *args, **kwargs)

    monkeypatch.setattr(storage, "_read_history", track)
    result = ws.apply(path.name, version, {"accept": ws._proposal.key})
    assert reads == [True]
    assert result["revision"] == Canvas.open(path).version != version


def test_original_moved_while_preparing_adoption_feedback(tmp_path, monkeypatch):
    path = tmp_path / "trial.photomind"
    other = tmp_path / "moved.photomind"
    ws = Workspace(tmp_path)
    version = painting(path)
    proposal, _ = try_mark(ws, path, version)
    ticket = {"accept": proposal["trial"]}
    feedback = Canvas._feedback

    def move_after_feedback(self, *args, **kwargs):
        result = feedback(self, *args, **kwargs)
        path.rename(other)
        return result

    monkeypatch.setattr(Canvas, "_feedback", move_after_feedback)
    with pytest.raises(ConflictError):
        ws.apply(path.name, version, ticket, feedback="changes")
    assert not path.exists() and Canvas.open(other).version == version
    monkeypatch.setattr(Canvas, "_feedback", feedback)
    other.rename(path)
    assert ws.apply(path.name, version, ticket)["revision"] != version


@needs_image
def test_wal_writer_between_metadata_and_scan(tmp_path, monkeypatch):
    path = tmp_path / "paint.photomind"
    version = painting(path)
    ws = Workspace(tmp_path, resident=True)
    with closing(sqlite3.connect(path)) as writer:
        assert writer.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
        writer.execute("PRAGMA wal_autocheckpoint=0")
        try_mark(ws, path, version)
        _, expected = try_mark(ws, path, version)
        assert ws._cache._trial() is not None
        digest = storage._trial_digest

        def write_during_read(db, limit):
            monkeypatch.setattr(storage, "_trial_digest", digest)
            with writer:
                assert writer.execute(
                    "UPDATE objects SET data=zeroblob(length(data)) WHERE kind='brush'"
                ).rowcount
            return digest(db, limit)

        main = path.read_bytes()
        monkeypatch.setattr(storage, "_trial_digest", write_during_read)
        assert try_mark(ws, path, version)[1] == expected
        assert path.read_bytes() == main
        with pytest.raises((ValueError, zlib.error)):
            try_mark(ws, path, version)


def test_smaller_budget_and_external_write(tmp_path):
    path = tmp_path / "paint.photomind"
    ws, version = arm(path)
    ws._cache.budget = 1
    proposal, _ = try_mark(ws, path, version)
    assert not ws._cache.objects and ws._cache._trial is None
    other = Canvas.open(path)
    other.fill("navy")
    other.save(path)
    with pytest.raises(ConflictError):
        try_mark(ws, path, version)
    with pytest.raises(ConflictError):
        ws.apply(path.name, version, {"accept": proposal["trial"]})
    assert Canvas.open(path).version == other.version


@needs_image
def test_large_page_overhead_can_exclude_an_otherwise_dense_trial(tmp_path):
    path = tmp_path / "large-pages.photomind"
    version = painting(path, page_size=65536)
    ws = Workspace(tmp_path, resident=True)
    expected = try_mark(Workspace(tmp_path), path, version)[1]
    for _ in range(3):
        assert try_mark(ws, path, version)[1] == expected
        assert ws._cache.objects and path.stat().st_size > ws._cache._charge // 2
        assert ws._cache._trial is None


@needs_image
def test_save_as_rebinds_pages(tmp_path):
    path = tmp_path / "compact.photomind"
    ws, version = arm(path, compact=True)
    held = ws._cache._trial()
    ws._proposal.doc.save(tmp_path / "copy.photomind")
    assert any(page.digest != key for key, page in held.pages)
    assert try_mark(ws, path, version)[1] == try_mark(Workspace(tmp_path), path, version)[1]
    assert ws._cache._trial() is not held


@pytest.mark.skipif(not pager_available(), reason="test simulates partial pager support")
def test_scan_falls_back_but_never_resumes_after_transaction_loss(tmp_path):
    path = tmp_path / "paint.photomind"
    painting(path)
    calls = []

    class Probe(sqlite3.Connection):
        missing = None

        def execute(self, sql, parameters=()):
            if sql == self.missing:
                return super().execute("SELECT 0 WHERE 0")
            return super().execute(sql, parameters)

        def serialize(self):
            calls.append(1)
            if len(calls) == 1:
                return bytes(path.stat().st_size)
            if len(calls) == 2:
                raise MemoryError
            self.rollback()
            raise sqlite3.OperationalError("read aborted")

    with closing(sqlite3.connect(path, factory=Probe)) as db:
        db.execute("BEGIN")
        limit = path.stat().st_size
        for missing in ("PRAGMA main.page_size", "PRAGMA main.page_count"):
            db.missing = missing
            assert storage._trial_digest(db, limit) is None
        db.missing = None
        assert storage._trial_digest(db, limit - 1) is None
        assert not calls
        assert storage._trial_digest(db, limit) is None
        assert storage._trial_digest(db, limit) is None
        with pytest.raises(sqlite3.OperationalError, match="ended early"):
            storage._trial_digest(db, limit)
        db.execute("ALTER TABLE objects RENAME TO original")
        db.execute("CREATE VIEW objects AS SELECT * FROM original")
        db.execute("BEGIN")
        assert storage._trial_digest(db, limit * 2) is None
        assert len(calls) == 3


@needs_image
def test_cancelled_load_does_not_bypass_or_replace_a_proposal(tmp_path):
    path = tmp_path / "cancel.photomind"
    ws, version = arm(path)
    proposal = ws._proposal
    held = ws._cache._trial()
    assert held is not None

    def cancel():
        raise InterruptedError

    ws._cache.check = cancel
    with pytest.raises(InterruptedError):
        try_mark(ws, path, version)
    assert ws._proposal is proposal and ws._cache._trial() is held
    ws._cache.check = None
    assert try_mark(ws, path, version)[1] == try_mark(Workspace(tmp_path), path, version)[1]
    assert ws._cache._trial() is held


@needs_image
def test_trial_restores_legacy_mask_for_each_paper_shape(tmp_path):
    path = tmp_path / "legacy.photomind"
    painting(path)
    doc = Canvas.open(path)
    with doc.selection((0, 0, 48, 32)):
        doc.gradient((0, 0), (12, 8), "navy", "red")
    layer, before = doc.active, doc.version
    doc.resize(32, 48)
    # Early projects could share mask data across paper sizes without a frame.
    doc._state.nodes[layer].blocks = doc._history[before].state.nodes[layer].blocks.copy()
    doc.save(path)
    cold = Canvas.open(path)
    ws = Workspace(tmp_path, resident=True)
    try_mark(ws, path, doc.version)
    try_mark(ws, path, doc.version)
    held = ws._cache._trial()
    assert held is not None
    proposal, png = try_mark(ws, path, doc.version)
    assert ws._cache._trial() is held
    assert png == try_mark(Workspace(tmp_path), path, doc.version)[1]
    ws.apply(path.name, doc.version, {"accept": proposal["trial"]})
    saved = Canvas.open(path)
    for revision in [before, doc.version]:
        assert (
            saved.read(linear=True, revision=revision).tobytes()
            == cold.read(linear=True, revision=revision).tobytes()
        )
