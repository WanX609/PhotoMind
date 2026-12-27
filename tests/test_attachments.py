"""Opaque data and ordinary paint travel through one revision and save guard."""

import sqlite3
import zlib
from contextlib import closing

import pytest
from impasto import Canvas, ConflictError, attachments, storage

from desktop.recovery import frozen

KEY = "studio.design"
ASSET = KEY + ".asset-" + "a" * 64


def test_single_edit_undo_restore_and_saved_peek(tmp_path):
    path = tmp_path / "poster.photomind"
    doc = Canvas(32, 16)
    doc.autosave(path)
    base = doc.version
    with storage._snapshot(path) as (db, _, manifest):
        assert "attachments" not in manifest
        assert not db.execute("SELECT 1 FROM objects WHERE kind LIKE 'attachment%'").fetchall()
    assert Canvas.peek_attachment(path, KEY) == (base, None)
    with doc.edit("Title", base=base):
        doc.fill("red")
        doc.set_attachment(KEY, b"headline")
        doc.set_attachment(ASSET, b"")
        assert doc.attachment(KEY) == b"headline"
        assert doc.attachment(KEY, revision=base) is None
        assert Canvas.peek_attachment(path, KEY) == (base, None)
    title = doc.version
    assert doc.attachment_names() == (KEY, ASSET)
    assert doc.summary()["history"] == 2
    assert "attachments" not in doc.summary()
    assert Canvas.peek_attachment(path, KEY) == (title, b"headline")
    assert Canvas.peek_attachment(path, ASSET) == (title, b"")
    doc.set_attachment(KEY, b"headline")
    doc.set_attachment("studio.absent", None)
    assert doc.version == title
    doc.undo()
    assert doc.version == base and Canvas.open(path).attachment_names() == ()
    assert Canvas.open(path).image().getbbox() is None
    doc.redo()
    doc.set_attachment(KEY, None)
    assert Canvas.peek_attachment(path, KEY) == (doc.version, None)
    reopened = Canvas.open(path)
    assert reopened.attachment_names() == (ASSET,)
    assert reopened.attachment(KEY, revision=title) == b"headline"
    reopened.restore(title)
    assert reopened.attachment(KEY) == b"headline"
    assert reopened.image().getpixel((0, 0)) == (255, 0, 0, 255)


def test_rollback_stale_writer_and_frozen_recovery(tmp_path):
    path = tmp_path / "file.photomind"
    doc = Canvas(24, 12)
    doc.set_attachment(KEY, b"a")
    doc.autosave(path)
    base = doc.version
    snapshot = frozen(doc)
    with pytest.raises(RuntimeError, match="rollback"), doc.edit():
        doc.set_attachment(KEY, b"lost")
        raise RuntimeError("rollback")
    assert doc.version == base and doc.attachment(KEY) == b"a"
    other = Canvas.open(path)
    other.set_attachment(KEY, b"b")
    other.save()
    with pytest.raises(ConflictError):
        doc.set_attachment(KEY, b"stale")
    assert doc.attachment(KEY) == b"a"
    assert Canvas.peek_attachment(path, KEY) == (other.version, b"b")
    recovery = tmp_path / "backup.photomind"
    storage.save(snapshot, recovery)
    assert Canvas.open(recovery).attachment(KEY) == b"a"


@pytest.mark.parametrize("name", ["x", "a.", ".a", "a.b/c", "a..b", "a.B", "a." + "x" * 127, 1])
def test_bad_names(name):
    doc = Canvas(24, 12)
    with pytest.raises(ValueError):
        doc.set_attachment(name, b"data")
    with pytest.raises(ValueError):
        doc.attachment(name)


def test_limits_count_aliases_per_revision_and_unique_content_across_history(tmp_path, monkeypatch):
    monkeypatch.setattr(attachments, "MAX_BYTES", 4)
    monkeypatch.setattr(attachments, "MAX_REVISION", 8)
    monkeypatch.setattr(attachments, "MAX_HISTORY", 8)
    path = tmp_path / "budget.photomind"
    doc = Canvas(24, 12)
    with pytest.raises(TypeError):
        doc.set_attachment(KEY, bytearray(b"x"))
    with pytest.raises(ValueError):
        doc.set_attachment(KEY, b"abcde")
    doc.set_attachment(KEY, b"abcd")
    doc.set_attachment(ASSET, bytes(bytearray(b"abcd")))
    with pytest.raises(ValueError, match="revision"):
        doc.set_attachment("demo.note", b"x")
    doc.set_attachment(KEY, b"efgh")
    doc.set_attachment(ASSET, None)
    doc.save(path)
    after = Canvas.open(path)
    with pytest.raises(ValueError, match="history"):
        after.set_attachment(KEY, b"x")
    assert after.version == doc.version
    assert after.attachment(KEY) == b"efgh"
    with storage._snapshot(path) as (db, _, _):
        assert db.execute("SELECT count(*) FROM objects WHERE kind='attachment'").fetchone() == (2,)
    monkeypatch.setattr(attachments, "MAX_HISTORY", 7)
    with pytest.raises(ValueError):
        Canvas.open(path)


def test_partial_read_is_independent_of_paint_and_unrelated_payloads(tmp_path):
    path = tmp_path / "view.photomind"
    doc = Canvas(24, 12)
    doc.fill("navy")
    doc.set_attachment(KEY, b"small")
    doc.set_attachment(ASSET, b"large")
    doc.save(path)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(
            "UPDATE objects SET data=? WHERE digest=?",
            (zlib.compress(b"tampered"), storage._hash("attachment", b"large")),
        )
    assert Canvas.peek_attachment(path, KEY) == (doc.version, b"small")
    with pytest.raises(ValueError, match="corrupt attachment"):
        Canvas.open(path)
    with pytest.raises(ValueError, match="corrupt attachment"):
        Canvas.peek_attachment(path, ASSET)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("DELETE FROM objects WHERE kind IN ('page', 'state', 'layer')")
    assert Canvas.peek_attachment(path, KEY) == (doc.version, b"small")


def test_incremental_saves_reuse_old_assets_but_new_files_store_them(tmp_path, monkeypatch):
    src, copy = tmp_path / "original.photomind", tmp_path / "copy.photomind"
    doc = Canvas(24, 12)
    photo = b"image" * 65536
    with doc.edit():
        doc.set_attachment(KEY, b"v1")
        doc.set_attachment(ASSET, photo)
    doc.save(src)
    doc = Canvas.open(src)
    calls = []
    original = storage._hash

    def count(kind, data):
        if kind == "attachment" and data == photo:
            calls.append(kind)
        return original(kind, data)

    monkeypatch.setattr(storage, "_hash", count)
    doc.fill("red")
    doc.save()
    doc.set_attachment(KEY, b"v2")
    doc.save()
    assert not calls
    doc.save(copy)
    assert calls == ["attachment"]
    for path in (src, copy):
        restored = Canvas.open(path)
        assert restored.attachment(KEY) == b"v2"
        assert restored.attachment(ASSET) == photo


def test_invalid_directory_and_compressed_size_boundary(tmp_path, monkeypatch):
    path = tmp_path / "limits.photomind"
    doc = Canvas(24, 12)
    doc.set_attachment(KEY, bytes(65537))
    doc.save(path)
    monkeypatch.setattr(attachments, "MAX_BYTES", 65536)
    with pytest.raises(ValueError):
        Canvas.peek_attachment(path, KEY)
    with pytest.raises(ValueError):
        Canvas.open(path)
    with closing(sqlite3.connect(path)) as db, db:
        _, meta = storage._metadata(db)
        invalid = storage._json({"other.path/invalid": "a" * 64})
        key = storage._hash("attachments", invalid)
        db.execute(
            "INSERT INTO objects VALUES (?,?,?)", (key, "attachments", zlib.compress(invalid))
        )
        meta["attachments"][doc.version] = key
        data = storage._json(meta)
        db.execute(
            "UPDATE current SET manifest=?, digest=?", (data, storage._hash("manifest", data))
        )
    with pytest.raises(ValueError, match="dotted"):
        Canvas.peek_attachment(path, KEY)
    with pytest.raises(ValueError, match="dotted"):
        Canvas.open(path)


def test_save_as_compact_resize_psd_roundtrip_and_fork(tmp_path):
    doc = Canvas(24, 12)
    doc.fill("navy")
    doc.set_attachment(KEY, b"old")
    old = doc.version
    doc.resize(48, 24)
    doc.save(tmp_path / "v1.photomind")
    doc.set_attachment(KEY, b"new")
    path = tmp_path / "v2.photomind"
    doc.export(path, policy="compact")
    reopened = Canvas.open(path)
    assert reopened.fork(old).attachment(KEY) == b"old"
    assert reopened.attachment(KEY) == b"new"
    layered = tmp_path / "edited.psd"
    doc.fill("red")
    doc.export(layered)
    assert Canvas.open(layered).attachment_names() == ()
    reopened.receive_layers(layered)
    assert reopened.attachment(KEY) == b"new"


def test_switch_preserves_unrelated_keys_and_rejects_conflicts(tmp_path):
    doc = Canvas(24, 12)
    choices = tmp_path / "draft.photomind"
    doc.try_edit(
        {
            "A": lambda d: d.set_attachment(KEY, b"first"),
            "B": lambda d: d.set_attachment(KEY, b"second"),
        },
        keep=choices,
    )
    doc.accept(choices, choice="A")
    doc.set_attachment("other.note", b"preserve")
    doc.accept(choices, choice="B", replace="A")
    assert doc.attachment(KEY) == b"second"
    assert doc.attachment("other.note") == b"preserve"
    doc.set_attachment(KEY, b"human")
    with pytest.raises(ConflictError, match="attachment"):
        doc.accept(choices, choice="A", replace="B")
    assert doc.attachment(KEY) == b"human"


def test_working_copy_cannot_reassign_an_old_revision(tmp_path):
    src, work = tmp_path / "base.photomind", tmp_path / "working.photomind"
    doc = Canvas(24, 12)
    doc.set_attachment(KEY, b"old")
    doc.save(src)
    storage.working_copy(doc, src, work)
    copy = Canvas.open(work)
    copy.set_attachment(KEY, b"new")
    copy.save()
    continuation = storage.read_continuation(doc, src, work)
    assert continuation.attachment(KEY) == b"new"
    with closing(sqlite3.connect(work)) as db, db:
        _, meta = storage._metadata(db)
        meta["attachments"][doc.version] = meta["attachments"][copy.version]
        data = storage._json(meta)
        db.execute(
            "UPDATE current SET manifest=?, digest=?", (data, storage._hash("manifest", data))
        )
    with pytest.raises(ConflictError, match="旧版本"):
        storage.read_continuation(doc, src, work)
    continuation.save(src)
    assert Canvas.open(src).attachment(KEY, revision=doc.version) == b"old"
    assert Canvas.open(src).attachment(KEY) == b"new"
