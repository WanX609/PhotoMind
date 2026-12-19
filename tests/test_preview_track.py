"""The viewport may accelerate history. It must never become a source of paint."""

import numpy as np
import pytest
from impasto import Canvas, _native

from desktop.engine import Studio
from desktop.playback import Views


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


def test_recolored_marks_reject_stale_acceleration():
    doc = scene()
    source = doc._state
    layer = source.nodes[source.roots[1]]
    index = Views(source)
    index.tracks = dict.fromkeys(source.nodes)
    assert index.supports(source)
    doc.update([layer.blocks[0].pages[0].ops[-1].id], color="green")
    assert not index.supports(doc._state)
    assert index.supports(source)


def test_masked_document_keeps_full_fidelity_fallback():
    doc = scene(mask=np.ones((259, 341), dtype=np.uint8) * 155)
    assert not Views.eligible(doc)
