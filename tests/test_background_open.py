"""A loading tab can't edit or save. The preview cache is disposable."""

import threading
import time
import weakref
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


def test_reference_tab_shares_only_unused_tile_budget(tmp_path, monkeypatch, request):
    from desktop import changes

    path = tmp_path / "coast.photomind"
    landscape(path)
    app = Studio(tmp_path)
    request.addfinalizer(app.loader.shutdown)
    monkeypatch.setattr(changes, "STANDBY_BYTES", 4096)
    monkeypatch.setattr(engine, "STANDBY_BYTES", 4096)
    app.request("openStart", 1, path=path)
    finish(app, 1)
    original = app.sessions[1]
    expected = original.doc.read(linear=True)
    app.request("new", 2, {"width": 128, "height": 96})
    assert not original.doc._renderer.cache
    assert 4096 < sum(row.size for row in app.standby.layers) <= app._spare(2)
    # A detour to a small document needs no wet redraw anywhere on return.
    app._activate(1)
    assert not app.standby
    original.doc.render_stats(reset=True)
    np.testing.assert_array_equal(original.doc.read(linear=True), expected)
    assert original.doc.render_stats()["operations"] == 0
    app._activate(2)
    assert app.standby
    reference = app.sessions[2].doc._renderer
    reference.budget = reference.cached_bytes
    app._limit_memory()
    assert not app.standby or sum(row.size for row in app.standby.layers) <= 4096
    app._activate(1)
    np.testing.assert_array_equal(original.doc.read(linear=True), expected)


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


def test_reopen_reuses_only_matching_original_native_layers(tmp_path, request):
    path = tmp_path / "coast.photomind"
    landscape(path)
    app = Studio(tmp_path, recovery=Recovery(tmp_path / "recovery"))
    request.addfinalizer(app.recovery.flush)
    request.addfinalizer(app.loader.shutdown)
    app.request("openStart", 1, path=path)
    finish(app, 1)
    app.previews.writer.join(5)
    s = app.sessions[1]
    k = s.doc.active
    raw = s.doc._renderer.cache[k][1]
    app.request("close", 1)
    assert app.standby and not s.doc._renderer.cache
    app.request("openStart", 2, path=path)
    assert finish(app, 2)["fromCache"]
    s = app.sessions[2]
    assert s.doc._renderer.cache[k][1] is raw
    app.request("new", 3, {"width": 420, "height": 220})
    assert not s.doc._renderer.cache and app.standby
    app.request("timeline", 2, {"base": s.doc.version})
    assert s.doc._renderer.cache[k][1] is raw and app.standby is None
    stamp = s.doc.version
    app.request(
        "edit",
        2,
        {
            "kind": "stroke",
            "layer": k,
            "base": stamp,
            "label": "试色",
            "args": {"color": "#d38a65", "path": [(90, 100), (92, 102)]},
        },
    )
    edited = s.doc._renderer.cache[k][1]
    assert edited is not raw
    app.request("timeline", 3, {"base": app.sessions[3].doc.version})
    assert app.standby and app.standby[0] == s.buffer_key()
    app.request("close", 2)
    assert app.standby is None  # discarded paint must not survive the closed tab
    app.request("openStart", 4, path=path)
    assert finish(app, 4)["fromCache"]
    assert app.sessions[4].doc.version == stamp and not app.sessions[4].doc._renderer.cache


def test_changed_file_and_old_layer_cache_cannot_restore_stale_brushwork(tmp_path):
    path = tmp_path / "marsh.photomind"
    doc = landscape(path)
    app = Studio(tmp_path, recovery=Recovery(tmp_path / "recovery"))
    app.request("openStart", 1, path=path)
    finish(app, 1)
    app.previews.writer.join(5)
    s = app.sessions[1]
    k = s.doc.active
    raw = s.doc._renderer.cache[k][1]
    app.request("close", 1)
    doc.stroke([(30, 32)], "red", 32)
    doc.save(path)
    app.request("openStart", 2, path=path)
    result = finish(app, 2)
    app.previews.writer.join(5)
    assert not result.get("fromCache")
    new = app.sessions[2]
    assert app.standby[0] != new.buffer_key()
    app._resume_layers(new)
    assert new.doc._renderer.cache[k][1] is not raw
    np.testing.assert_array_equal(new.doc.read(), doc.read())
    # An unsaved append with no render leaves old layer pixels behind.
    new.doc.stroke([(10, 25)], "white", 5)
    assert all(row[0] != k for row in new.keep_layers()[1])


def test_reopen_reuses_recolored_history_and_preserves_original_pixels(tmp_path, monkeypatch):
    path = tmp_path / "coast.photomind"
    doc = landscape(path)
    with doc.edit("前景"):
        doc.layer("船")
        doc.strokes([[(13, 67 + y), (91, 72 + y)] for y in range(22)], "blue", 3)
    painted = doc.version
    ids = [op.id for op in doc._state.nodes[doc.active].blocks[0].pages[0].ops]
    doc.update(ids, color="gold")
    doc.save(path)
    app = Studio(tmp_path, recovery=Recovery(tmp_path / "recovery"))
    app.request("openStart", 1, path=path)
    first = finish(app, 1)
    app.previews.writer.join(5)
    initial = app.sessions[1].views
    assert (painted, doc.active) in initial.archived
    seen = initial.render(app.sessions[1].doc._history[painted].state)
    assert np.abs(np.asarray(seen).astype("i2") - doc.read(revision=painted)).mean() < 0.2
    app.request("close", 1)

    def unexpected(*args, **kwargs):
        raise AssertionError("rendered a cold layer during cached replay")

    monkeypatch.setattr(engine.Views, "_capture", unexpected)
    app.request("openStart", 2, path=path)
    warm = finish(app, 2)
    assert warm["fromCache"]
    np.testing.assert_array_equal(warm["image"], first["image"])
    fresh = app.sessions[2].views
    assert (painted, doc.active) in fresh.archived
    for _ in range(2):
        restored = fresh.render(app.sessions[2].doc._history[painted].state)
        np.testing.assert_array_equal(restored, seen)
        fresh.release()
        assert fresh.used == sum(fresh.costs.values())
    app.request("close", 2)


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


def test_cancel_plain_render_releases_loader_before_the_remaining_thumbnails(tmp_path, monkeypatch):
    from concurrent.futures import CancelledError

    path = tmp_path / "six.photomind"
    doc = Canvas(100, 92)
    for i in range(5):
        doc.layer(str(i))
    doc.save(path)
    other = tmp_path / "two.photomind"
    Canvas(53, 45).save(other)
    app = Studio(tmp_path)
    entered, release = threading.Event(), threading.Event()
    calls = []
    canvases = []
    original = engine._thumbnail

    def hold(canvas, ref):
        if canvas.size == doc.size:
            calls.append(ref)
            canvases.append(weakref.ref(canvas))
            entered.set()
            assert release.wait(5)
        return original(canvas, ref)

    monkeypatch.setattr(engine, "_thumbnail", hold)
    try:
        app.request("openStart", 1, path=path)
        old = app.opening[1].future
        assert entered.wait(3)
        app.request("close", 1)
        app.request("openStart", 2, path=other)
        release.set()
        with pytest.raises(CancelledError):
            old.result(timeout=5)
        assert finish(app, 2)["image"].size == (53, 45)
        assert len(calls) == 1 and app.sessions[2].doc._renderer.check is None
        # The UI still owns the cancelled Future while opening another tab.
        assert canvases[0]() is None
    finally:
        release.set()
        app.loader.shutdown(wait=True)


def test_cancelled_upper_layer_does_not_hold_paint_in_a_future_cycle(monkeypatch):
    import gc
    from concurrent.futures import CancelledError, ThreadPoolExecutor

    from impasto import _native

    doc = Canvas(52, 48)
    doc.fill("red")
    doc.layer("upper")
    doc.fill("blue")
    renderer = doc._renderer
    renderer.parallel = True
    doc.clear_cache()
    layers = [doc._state.nodes[key] for key in doc._state.roots]
    upper = layers[1]
    refs = []
    submit = ThreadPoolExecutor.submit

    def finish_early(pool, prepare, node, prior):
        future = submit(pool, prepare, node, prior)
        if node is upper:
            # An upper job ends before the lower surface enters the cache.
            assert isinstance(future.exception(timeout=5), CancelledError)
            refs.append(weakref.ref(future))
        return future

    def paint(worker, node):
        if node is upper:
            raise CancelledError()
        return _native.Surface(*worker.size)

    monkeypatch.setattr(ThreadPoolExecutor, "submit", finish_early)
    enabled = gc.isenabled()
    gc.disable()
    try:
        with pytest.raises(CancelledError):
            engine._run_loader(lambda: renderer.warm_layers(layers, record=paint))
        assert len(refs) == 1 and refs[0]() is None
    finally:
        if enabled:
            gc.enable()


def test_cancellable_batches_keep_wet_pickup_and_abort_before_the_next_packet():
    from concurrent.futures import CancelledError

    doc = Canvas(174, 100, tile_size=32)
    with doc.edit():
        doc.fill("teal")
        for i in range(161):
            doc.stroke([(21, i % 68), (147, 71)], "red", 7, brush="wet_oil", seed=i)
    expected = doc.read(linear=True)
    doc.clear_cache()
    renderer = doc._renderer
    renderer.check = lambda: None
    np.testing.assert_array_equal(doc.read(linear=True), expected)
    doc.clear_cache()
    renderer.reset_stats()

    def stop():
        if renderer.stats["operations"] >= 64:
            raise CancelledError()

    renderer.check = stop
    with pytest.raises(CancelledError):
        doc.read(linear=True)
    assert renderer.stats["operations"] == 64
    assert not renderer.cache
    renderer.check = None
    np.testing.assert_array_equal(doc.read(linear=True), expected)


def test_cancellation_cost_uses_only_the_original_paper_even_after_a_crop():
    from impasto.model import Op
    from impasto.render import paint_packets, painted_area

    full = (0, 0, 1152, 1050)
    outside = Op("a", "stroke", (1152, -2000, 4999, 2000))
    inside = Op("b", "stroke", (-2048, 0, 512, 1024))
    assert painted_area(inside.bbox, full) == 512 * 1024
    assert list(map(len, paint_packets([outside] * 65, full))) == [64, 1]
    assert list(map(len, paint_packets([inside] * 3, full))) == [2, 1]
    stripe = Op("s", "stroke", (0, 0, 128, 1024))
    parallel = paint_packets([stripe] * 70, full, parallel_batch=True)
    assert list(map(len, parallel)) == [32, 32, 6]
    assert list(map(len, paint_packets([outside] * 65, full, parallel_batch=True))) == [64, 1]
    # These strokes are still rendered on a wider original sheet, including
    # the area beyond today's left edge where a wet brush can pick up color.
    shifted = Op("c", "stroke", inside.bbox, frame=(-512, 0, 1152, 1050))
    assert list(map(len, paint_packets([shifted] * 2, full))) == [1, 1]


@pytest.mark.parametrize(
    ("record", "parallel", "count"), [(False, False, 1), (False, True, 16), (True, True, 1)]
)
def test_large_short_paths_cancel_and_retry_without_losing_a_step(record, parallel, count):
    from concurrent.futures import CancelledError

    from desktop.playback import Views

    doc = Canvas(1100, 1050)
    with doc.edit():
        for i in range(19):
            brush = "wet_oil" if i % 2 else "oil"
            doc.stroke([(0, 0), (1099, 1049 - i)], "teal", 4, brush=brush, seed=i)
    expected = doc.read(linear=True)
    doc.clear_cache()
    renderer = doc._renderer
    renderer.parallel = parallel
    renderer.reset_stats()
    node = doc._state.nodes[doc.active]
    views = Views(doc._state)
    views.used = 71  # Stand in for a finished layer sharing this budget.

    def stop():
        if renderer.stats["operations"]:
            raise CancelledError()

    renderer.check = stop
    with pytest.raises(CancelledError):
        if record:
            views.record(renderer, node)
        else:
            doc.read(linear=True)
    assert renderer.stats["operations"] == count
    assert not renderer.cache and not views.tracks and views.used == 71

    renderer.check = lambda: None
    if record:
        surface = views.record(renderer, node)
        assert surface.read(renderer.full, True, False) == expected.tobytes()
        track = views.tracks[node.id]
        assert views.used == 71 + views.costs[node.id] > 71
        first = Canvas(*doc.size)
        first.stroke([(0, 0), (1099, 1049)], "teal", 4, brush="oil", seed=0)
        layer = first._renderer.layer(first._state.nodes[first.active])
        for step, raw in ((node.count, surface), (1, layer)):
            frame = track.frame(step, 64)
            assert frame.read((0, 0, *views.size), False, False) == raw.overview(
                renderer.full, views.size, False
            )
    else:
        np.testing.assert_array_equal(doc.read(linear=True), expected)


@pytest.mark.parametrize("kind", ["export", "video"])
def test_frozen_export_control_survives_background_reload(tmp_path, kind):
    from threading import Event
    from types import SimpleNamespace

    path = tmp_path / "spring.photomind"
    doc = landscape(path)
    app = Studio(tmp_path)
    app.request("openStart", 1, path=path)
    old = finish(app, 1)
    job = SimpleNamespace(key=1, stop=Event(), state={"status": "running"})
    setattr(app, "video" if kind == "video" else "exporting", job)
    doc.fill("blue")
    doc.save(path)
    assert app.request("reload", 1, {"backgroundOpen": True})["opening"]
    try:
        with pytest.raises(ValueError, match="任务已结束"):
            app.request(kind + "Cancel", 2)
        assert not job.stop.is_set()
        assert app.request(kind + "Status", 1)["status"] == "running"
        app.request(kind + "Cancel", 1)
        assert job.stop.is_set()
        job.state = {"status": "done", "revision": old["revision"]}
        assert app.request(kind + "Status", 1) == job.state
        assert job.state["revision"] != doc.version
    finally:
        app.request("reloadCancel", 1)
        app.loader.shutdown(wait=True)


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
