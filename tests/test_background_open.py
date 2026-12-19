"""A loading tab can't edit or save. The preview cache is disposable."""

import threading
import time
from pathlib import Path

import numpy as np
import pytest
from impasto import Canvas, ConflictError

from desktop import engine, previews
from desktop.engine import Studio
from desktop.recovery import Recovery


def landscape(path):
    doc = Canvas(340, 225)
    rng = np.random.default_rng(411)
    with doc.edit("Landscape"):
        doc.write(rng.integers(0, 256, (225, 340, 4), dtype=np.uint8))
        doc.layer("Leaves")
        doc.strokes(rng.integers([0, 0], [340, 225], (1080, 2, 2)), "blue", 1.7)
    doc.save(path)
    return doc


def finish(app, uid):
    job = app.opening[uid]
    job.future.exception(timeout=15)
    return app.request("openPoll", uid)


def test_background_reload_uses_verified_preview_and_visits_real_mutable_document(tmp_path):
    path = tmp_path / "woods.photomind"
    doc = landscape(path)
    app = Studio(tmp_path, recovery=Recovery(tmp_path / "recovery"))
    assert app.request("openStart", 1, path=path)["opening"]
    assert 1 not in app.sessions
    first = finish(app, 1)
    assert not first.get("fromCache")
    assert np.array_equal(np.asarray(first["image"]), doc.read())
    app.previews.writer.join(5)
    cached = app.previews.locate(path)
    assert cached and cached.is_file()
    app.request("close", 1)
    app.request("openStart", 2, path=path)
    second = finish(app, 2)
    assert second["fromCache"] and second["layers"] == first["layers"]
    assert np.array_equal(np.asarray(second["image"]), doc.read())
    s = app.sessions[2]
    assert s.views and s.thumbs
    s.views = None
    app.request("timeline", 2, {"base": doc.version})
    frame = app.request("frame", 2, {"base": doc.version, "viewport": True, "index": 670})
    assert frame["image"].size == doc.size and s.views
    # Transfer to the UI command thread permits real painting.
    s.doc.stroke([(5, 5), (28, 8)], "red", 8)
    assert s.doc.version != doc.version
    app.request("close", 2)
    assert Canvas.open(path).version == doc.version
    # A corrupt cache must not prevent opening the original.
    with cached.open("r+b") as f:
        f.truncate(cached.stat().st_size - 14)
    app.request("openStart", 3, path=path)
    third = finish(app, 3)
    assert not third.get("fromCache") and np.array_equal(np.asarray(third["image"]), doc.read())
    app.previews.writer.join(5)
    doc.stroke([(3, 1), (33, 4)], "red", 1)
    doc.save(path)
    assert app.previews.locate(path) != cached


def test_cancel_queued_and_started_open_no_stale_session_during_other_edit(tmp_path, monkeypatch):
    path = tmp_path / "out.photomind"
    Canvas(100, 120).save(path)
    started = threading.Event()
    release = threading.Event()
    orig = engine._from_path

    def hold(*args, **kwargs):
        started.set()
        assert release.wait(3)
        return orig(*args, **kwargs)

    monkeypatch.setattr(engine, "_from_path", hold)
    app = Studio(tmp_path)
    meta = app.request("new", 3, {"width": 120, "height": 100})
    app.request("openStart", 1, path=path)
    assert started.wait(2)
    try:
        app.request("openStart", 2, path=path)
        assert app.request("openPoll", 2)["phase"] == "queued"
        assert app.request("openPoll", 1)["phase"] == "loading"
        assert app.request("timeline", 3, {"base": meta["revision"]})["count"] >= 0
        with pytest.raises(ValueError, match="正在打开"):
            app.request("save", 1, path=path)
        app.request("close", 2)
        app.request("close", 1)
    finally:
        release.set()
    app.loader.shutdown(wait=True)
    assert list(app.sessions) == [3] and not app.opening
    with pytest.raises(ValueError, match="取消"):
        app.request("openPoll", 1)


def test_async_reload_keeps_last_document_until_verified_or_cancelled(tmp_path):
    path = tmp_path / "lake.photomind"
    doc = landscape(path)
    app = Studio(tmp_path)
    app.request("openStart", 1, path=path)
    old = finish(app, 1)
    previous = app.sessions[1]
    assert previous.views
    doc.layer("雨")
    doc.stroke([(3, 50), (5, 20)], "white", 3)
    doc.save(path)
    comment = {"backgroundOpen": True}
    assert app.request("reload", 1, comment)["opening"]
    assert app.sessions[1] is previous
    with pytest.raises(ValueError, match="正在打开"):
        app.request("save", 1, path=path)
    with pytest.raises(ValueError, match="已取消"):
        app.request("openPoll", 1)
    app.request("reloadCancel", 1)
    assert app.sessions[1] is previous
    assert previous.doc.version == old["revision"]
    assert app.request("status", 1)["changed"]

    app.request("reload", 1, comment)
    app.opening[1].future.result(timeout=10)
    doc.stroke([(100, 0), (103, 40)], "gray", 8)
    doc.save(path)
    with pytest.raises(ConflictError):
        app.request("reloadPoll", 1)
    assert app.sessions[1] is previous
    app.request("reload", 1, comment)
    app.opening[1].future.result(timeout=10)
    result = app.request("reloadPoll", 1)
    assert result["revision"] == doc.version
    assert np.array_equal(np.asarray(result["image"]), doc.read())
    assert not app.request("status", 1)["changed"]
    updated = app.sessions[1]
    assert updated is not previous and updated.views
    for key, track in previous.views.tracks.items():
        assert updated.views.tracks[key] is track
    assert updated.views.used == sum(updated.views.costs.values())
    updated.doc.fill("yellow")
    with pytest.raises(ConflictError):
        app.request("reload", 1, comment)


def test_source_update_while_loading_cannot_publish_old_pixels(tmp_path):
    path = tmp_path / "change.photomind"
    doc = Canvas(120, 100)
    doc.save(path)
    app = Studio(tmp_path)
    app.request("openStart", 1, path=path)
    app.opening[1].future.result(timeout=8)
    doc.fill("blue")
    doc.save(path)
    with pytest.raises(ConflictError):
        app.request("openPoll", 1)
    assert not app.sessions and not app.opening
    app.request("openStart", 1, path=path)
    assert finish(app, 1)["revision"] == doc.version


def test_reopen_during_publish_shows_preview_and_validates_before_handoff(tmp_path, monkeypatch):
    path = tmp_path / "quick.photomind"
    landscape(path)
    app = Studio(tmp_path, recovery=Recovery(tmp_path / "Recovery"))
    writing, release = threading.Event(), threading.Event()
    save = app.previews._publish

    def delay(*args):
        writing.set()
        assert release.wait(5)
        return save(*args)

    monkeypatch.setattr(app.previews, "_publish", delay)
    app.request("openStart", 1, path=path)
    first = finish(app, 1)
    assert writing.wait(2)
    app.request("close", 1)
    app.request("openStart", 2, path=path)
    try:
        until = time.monotonic() + 2
        while not app.opening[2].preview and time.monotonic() < until:
            time.sleep(0.005)
        progress = app.request("openPoll", 2)
        assert progress["image"] is first["image"]
        assert 2 not in app.sessions
    finally:
        release.set()
    app.opening[2].future.result(timeout=5)
    result = app.request("openPoll", 2, {"previewReceived": True})
    assert result["previewReady"] and result["fromCache"] and "image" not in result
    assert app.sessions[2].doc.version == first["revision"]
    app.previews.writer.join(5)
    assert app.previews.pending is None and app.resident.check is None


@pytest.mark.parametrize("intent", ["recover", "recoverAgent", "liveFork"])
def test_ownership_of_background_copy_and_recovery_survives_cancel(tmp_path, intent):
    recovery = Recovery(tmp_path / "Recovery")
    recovery.root.mkdir()
    path = recovery.root / "original.photomind"
    source = landscape(path)
    app = Studio(tmp_path, recovery=recovery)
    try:
        body = {"intent": intent, "title": "重启恢复"}
        first = app.request("openStart", 1, body, path)
        assert not first["path"] and first["name"] == body["title"]
        app.request("close", 1, {"failedOpen": True})
        assert path.exists() and not recovery.records

        app.request("openStart", 2, body, path)
        ready = finish(app, 2)
        assert not ready["path"] and not ready["saved"]
        if intent != "liveFork":
            assert app.sessions[2].awaiting_recovery
            with pytest.raises(ValueError, match="恢复"):
                app.request("edit", 2, {"base": source.version})
            app.request("close", 2, {"failedOpen": True})
            assert not recovery.records and path.exists()
            app.request("openStart", 2, body, path)
            finish(app, 2)
            app.request("recoveryReady", 2)
            assert not app.previews.root.exists()
        assert not app.sessions[2].doc._file_versions
        assert (recovery.records[2].file == path) == (intent == "recover")
        app.request("close", 2, {"failedOpen": True})
    finally:
        recovery.flush()
        if app.previews.writer:
            app.previews.writer.join(5)
    assert source.version == Canvas.open(path).version


def test_cache_retention_never_deletes_neighbors_or_in_flight_parts(tmp_path, monkeypatch):
    now = time.time()
    near = tmp_path / "my data.pmview"
    near.write_bytes(b"important")
    part = tmp_path / ("a" * 32 + ".pmview.part")
    part.write_bytes(b"busy")
    expired = tmp_path / ("c" * 64 + ".pmview")
    expired.write_bytes(b"expire")
    previews.os.utime(expired, (now - 2 * previews.AGE,) * 2)
    oversize = tmp_path / ("d" * 64 + ".pmview")
    oversize.write_bytes(b"01234567890123456789")
    monkeypatch.setattr(previews, "LIMIT", 12)
    previews._trim(Path(tmp_path), now)
    assert near.read_bytes() == b"important" and part.read_bytes() == b"busy"
    assert not expired.exists() and not oversize.exists()
