"""The viewport may accelerate history. It must never become a source of paint."""

import numpy as np
import pytest
from impasto import Canvas, _native

from desktop import playback
from desktop.engine import Session, Studio


def scene(width=341, height=259, **props):
    doc = Canvas(width, height)
    rng = np.random.default_rng(74)
    with doc.edit("首层"):
        doc.fill("#dcb46d")
        doc.strokes(
            rng.integers([-20, -20], [width + 20, height + 20], (540, 2, 2)),
            "red",
            3,
            brush="wet_oil",
        )
    with doc.edit("交错"):
        first = doc.layer("青", **props)
        second = doc.layer("黄", opacity=0.6)
        for i in range(6):
            doc.strokes(
                rng.integers([0, 0], [width, height], (96, 2, 2)),
                "#3588bb",
                4,
                brush="oil",
                layer=second if i % 2 else first,
            )
    return doc


def test_every_view_step_matches_same_native_layer_even_backwards_with_odd_dimensions():
    s = _native.Surface(301, 209, 64)
    track = _native.ViewTrack((301, 209), (111, 85))
    snapshots = []
    for x in range(0, 310, 7):
        s.write((x, x // 2), (14, 17), bytes([x % 256, 40, 120, 117]) * 238, False, False)
        track.append(s, (x, x // 2, x + 14, x // 2 + 17))
        snapshots.append(s.overview((0, 0, 301, 209), (111, 85), False))
    raw = track.store()
    track.finish()
    track.restore(raw, len(snapshots))
    for i in (3, 28, 29, 28, len(snapshots), 1, 32, 2):
        seen = track.frame(i, 64).read((0, 0, 111, 85), False, False)
        assert seen == snapshots[i - 1]
    with pytest.raises(ValueError):
        track.restore(raw[:-1], len(snapshots))
    with pytest.raises(ValueError):
        track.frame(len(snapshots) + 1, 64)


def test_rapid_seek_uses_native_order_and_never_repaints_completed_layers(tmp_path):
    path = tmp_path / "pond.photomind"
    doc = scene()
    expected = doc.read()
    doc.save(path)
    app = Studio(tmp_path)
    meta = app.request("open", 1, path=path)
    assert np.array_equal(np.asarray(meta["image"]), expected)
    session = app.sessions[1]
    assert session.views and len(session.views.tracks) == 3
    base = {"base": doc.version}
    total = app.request("timeline", 1, base)["count"]
    for step in (97, 1005, 883, 612, 644, 645, 644, 503, total, 0):
        args = {**base, "index": step}
        fast = app.request("frame", 1, args | {"viewport": True})
        exact = app.request("frame", 1, args)
        assert fast["label"] == exact["label"] and fast["focus"] == exact["focus"]
        delta = np.abs(np.asarray(fast["image"]).astype("i2") - np.asarray(exact["image"]))
        assert delta.mean() < 0.2 and (step != total or not delta.any())
    app.request("endReplay", 1)
    assert session.views.viewport is None
    assert np.array_equal(session.doc.read(), expected)
    np.testing.assert_array_equal(
        np.asarray(app.request("historyFrame", 1, base | {"revision": doc.version})["image"]),
        expected,
    )


def test_recolored_layer_chooses_its_actual_history_even_at_equal_counts():
    doc = scene()
    before = doc._state
    original = doc.read()
    layer = before.nodes[before.roots[1]]
    doc.update([op.id for op in layer.blocks[0].pages[0].ops], color="green")
    doc.clear_cache()
    session = Session(doc)
    final = np.asarray(session.display()["image"])
    assert not np.array_equal(original, final)
    views = session.views
    views.terminal = None  # force both directions to exercise layer selection
    for state, pixels in ((before, original), (doc._state, final), (before, original)):
        seen = np.asarray(views.render(state))
        assert np.abs(seen.astype("i2") - pixels).mean() < 0.2
        assert (views.viewport.tracks[layer.id] is views.tracks[layer.id]) == (state is doc._state)
    assert views.used <= playback.MAX_TRACK_BYTES
    views.release()
    assert views.viewport is None
    assert not views.checked
    assert views.used == sum(views.costs.values())


def test_masked_document_preview_uses_each_versions_mask():
    mask = np.zeros((259, 341), dtype=np.uint8)
    mask[:, :167] = 155
    doc = scene(mask=mask)
    old = doc._state
    original = doc.read()
    doc.configure(old.roots[1], mask=255 - mask)
    doc.clear_cache()
    session = Session(doc)
    final = np.asarray(session.display()["image"])
    assert not np.array_equal(original, final)
    views = session.views
    views.terminal = None
    for state, pixels in ((old, original), (doc._state, final), (old, original)):
        seen = np.asarray(views.render(state))
        assert np.abs(seen.astype("i2") - pixels).mean() < 0.2


def test_scaled_nested_masks_are_disposable_and_preserve_original():
    w, h = 1600, 640
    doc = Canvas(w, h)
    mask = np.zeros((h, w), np.uint8)
    mask[:, :800] = 255
    with doc.edit("剪影"):
        doc.fill("black")
        parent = doc.group("左", mask=mask)
        mask[:320] = 0
        leaf = doc.layer("左下", parent=parent, mask=mask)
        doc.fill("red")
        doc.layer("右")
        doc.strokes([[(1400, 5), (1410, 5)]] * 1024, "blue", 2)
    initial = doc._state.nodes[leaf].mask
    session = Session(doc)
    session.display()
    views = session.views
    assert views.size[0] < w
    timeline = playback.Timeline(doc)
    _, image = views.frame(timeline, timeline.count - 1)
    assert image.size == views.size
    assert image.getpixel((10, 10)) == (0, 0, 0, 255)
    assert image.getpixel((10, image.height - 10)) == (255, 0, 0, 255)
    assert image.getpixel((image.width - 10, image.height - 10)) == (0, 0, 0, 255)
    assert len(views.viewport.masks) == 2
    assert doc._state.nodes[leaf].mask is initial and initial == mask.tobytes()


def test_overflow_uses_native_layer_only_and_keeps_other_tracks(monkeypatch):
    doc = scene()
    old = doc._state.roots[0]
    session = Session(doc)
    session.display()
    views = session.views
    # Force one missing trace as if a single heavy layer exceeded the byte cap.
    views.used -= views.costs.pop(old)
    del views.tracks[old]
    monkeypatch.setattr(playback, "MAX_TRACK_BYTES", views.used)
    timeline = playback.Timeline(doc)
    for step in (890, 1011, 676):
        _, seen = views.frame(timeline, step)
        _, correct = timeline.frame(step)
        diff = np.abs(np.asarray(seen).astype("i2") - np.asarray(correct))
        assert diff.mean() < 0.2
    assert views.viewport.fallback.stats["operations"] == doc._state.nodes[old].count
    assert views.viewport.fallback.stats["full"] == 1


def test_trace_budget_exhausted_during_a_layer_preserves_native_pixels(monkeypatch):
    doc = scene()
    exact = doc.read()
    doc.clear_cache()
    monkeypatch.setattr(playback, "MAX_TRACK_BYTES", 16)
    session = Session(doc)
    np.testing.assert_array_equal(np.asarray(session.display()["image"]), exact)
    assert session.views is None
