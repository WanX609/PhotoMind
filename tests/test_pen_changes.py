"""Small desktop undos keep full float precision, including transparent tiles."""

import numpy as np
import pytest
from impasto import Canvas, ConflictError, _native

from desktop import changes
from desktop.engine import Session, Studio, _decode, _thumbnail


def test_wet_stroke_after_preview_only_reopen_reuses_raw_crop_and_updates_thumbnail():
    doc = Canvas(779, 533, tile_size=64)
    with doc.edit("Wash"):
        doc.gradient((21, 51), (759, 398), "#af43c621", "#bad18d")
        doc.strokes(
            [
                [(i % 14 * 53, i // 14 * 29), (i % 14 * 53 + 13, i // 14 * 29 + 4)]
                for i in range(252)
            ],
            "#fe493c",
            8,
            brush="wet_oil",
        )
        doc.configure(
            opacity=0.72, mask=np.random.default_rng(7).integers(0, 256, (533, 779), "u1")
        )
    initial = Session(doc).display()
    doc.clear_cache()
    session = Session(doc)
    session.mark_thumbnails(initial)
    screen = initial["image"].copy()
    layer = doc.active
    for i in range(2):
        doc.render_stats(reset=True)
        result = draw(session, layer, i + 2)
        stats = doc.render_stats()
        assert stats["full"] == 0
        if i:
            assert stats["appends"] == 1
        screen.paste(result["image"], result["box"][:2])
        reference = doc.fork()
        reference.clear_cache()
        assert screen.tobytes() == reference.image().tobytes()
        icon = _decode(result["layers"][0]["thumb"])
        assert icon.tobytes() == _thumbnail(reference, layer).tobytes()
    assert layer not in doc._renderer.cache
    # A stroke that crosses the edge of the first crop must see new neighbours.
    doc.stroke([(721, 485), (50, 55)], "white", 20, brush="wet_oil")
    box = (38, 44, 64, 70)
    patch = doc.read(box, linear=True)
    doc.clear_cache()
    np.testing.assert_array_equal(patch, doc.read(linear=True)[44:70, 38:64])


def test_force_sync_reuses_only_valid_icons_after_adoption():
    doc = Canvas(218, 134)
    doc.strokes([[(2, i), (200, i)] for i in range(129)], "#bfe94c", 4)
    layer = doc.active
    session = Session(doc)
    initial = session.display()
    draft = doc.draft()
    with draft.edit():
        draft.layer("returned")
        draft.fill("red")
    doc.accept(draft)
    session.mark_thumbnails({"layers": []})
    doc.clear_cache()
    doc.render_stats(reset=True)
    result = session.display(force=True, paint=False)
    assert result["layers"][0]["thumb"] == initial["layers"][0]["thumb"]
    assert doc.render_stats()["operations"] == 1  # only the new layer

    def check():
        synced = session.display(force=True, paint=False)
        icon = _decode(synced["layers"][0]["thumb"])
        expected = _thumbnail(doc, layer)
        assert icon.size == expected.size and icon.tobytes() == expected.tobytes()

    doc.configure(layer, opacity=0.24)
    check()
    doc.configure(layer, mask=np.tile(np.arange(218, dtype=np.uint8), (134, 1)))
    check()
    doc.resize(324, 134, mode="canvas", anchor="top-left")
    check()
    doc.undo()
    check()


def draw(s, layer, i):
    args = {"size": 11 + i % 7, "path": [(i * 17 % 123, 42), (54, 63 + i % 6)], "seed": i}
    kind = "erase" if i % 3 == 2 else "stroke"
    if kind == "stroke":
        args.update(brush="wet_oil", color="#ab6319ab")
    return s.edit(
        {
            "kind": kind,
            "base": s.doc.version,
            "layer": layer,
            "label": "试画",
            "selection": [16, 21, 104, 96] if i % 4 else None,
            "args": args,
        }
    )


def test_reversible_edits_at_tile_edges_and_masked_layers():
    doc = Canvas(171, 109, tile_size=32)
    with doc.edit("底色"):
        base = doc.active
        doc.fill("#193849f1")
        mask = np.random.default_rng(181).integers(0, 256, (109, 171), dtype="u1")
        ink = doc.layer("空画层", mask=mask, opacity=0.79, mode="screen")
    s = Session(doc)
    result = s.display()
    screen = result["image"].copy()
    versions = [doc.version]
    for i in range(12):
        result = draw(s, ink if i % 2 else base, i)
        screen.paste(result["image"], result["box"][:2])
        versions.append(doc.version)
    assert 0 < s.recent_paint.used <= 24 * 1024**2
    for i in (10, 8, 0, 5, 3, 9, 12, 1):
        doc._renderer.reset_stats()
        data = s.navigate({"revision": versions[i], "partial": True})
        assert data["box"] is not None
        screen.paste(data["image"], data["box"][:2])
        # The reference renderer never sees the edited document's tile cache.
        reference = doc.fork()
        reference.clear_cache()
        assert doc.render_stats()["full"] == 0
        np.testing.assert_array_equal(np.asarray(screen), reference.read())
        for layer in (ink, base, None):
            np.testing.assert_array_equal(
                doc.read(linear=True, layer=layer), reference.read(linear=True, layer=layer)
            )
    assert doc.render_stats()["appends"] == 0
    draw(s, ink, 21)
    np.testing.assert_array_equal(doc.read(linear=True), doc.fork().read(linear=True))
    with pytest.raises(ConflictError, match="分支"):
        s.navigate({"revision": versions[-1], "partial": True})


def test_discarded_or_unrelated_buffers_fall_back_to_document():
    doc = Canvas(171, 109, tile_size=32)
    doc.fill("blue")
    s = Session(doc)
    first = doc.version
    s.display()
    draw(s, doc.active, 11)
    head = doc.version
    doc.clear_cache()
    s.navigate({"revision": first, "partial": True})
    assert doc.read()[40, 30].tolist() == [0, 0, 255, 255]
    s.release_display()
    assert s.recent_paint.used == 0
    assert s.navigate({"revision": head, "partial": True})["box"] is None
    s.edit({"kind": "gray", "label": "去色", "base": head, "layer": doc.active})
    assert s.navigate({"revision": first, "partial": True})["box"] is None


def test_small_retention_budget_preserves_local_undo_not_full_layer(tmp_path, monkeypatch):
    doc = Canvas(448, 320, tile_size=32)
    base = doc.active
    with doc.edit("Paper and wet glaze"):
        doc.fill("#a43621")
        glaze = doc.layer("Glaze", mode="screen", opacity=0.52)
        doc.fill("#da861a84")
        doc.stroke([(37, 43), (404, 268)], "#1425cb", 8, brush="wet_oil")
    studio = Studio(tmp_path)
    original = studio._register(1, doc)["image"]
    s = studio.sessions[1]
    assert not s.views  # Small drawings need no playback trace.
    initial = doc.version
    edited = original.copy()
    result = draw(s, base, 1)
    edited.paste(result["image"], result["box"][:2])
    head = doc.version
    cache = doc._renderer
    full_layer = cache._surface_bytes(cache.cache[base][1])
    cap = full_layer + full_layer // 2
    monkeypatch.setattr(changes, "PEN_BYTES", cap)
    for revision, expected in ((initial, original), (head, edited)):
        studio.request("new", 2, {"width": 120, "height": 84})
        saved = studio.standby
        assert saved.paint and sum(row.size for row in saved.layers) + saved.paint.used <= cap
        assert any(row.key == glaze and row.window for row in saved.layers)
        cache.reset_stats()
        patch = studio.request(
            "navigate", 1, {"base": doc.version, "revision": revision, "partial": True}
        )
        assert patch["box"] and not cache.stats["full"]
        assert glaze not in cache.cache and (glaze, "window") in cache.cache
        assert expected.crop(patch["box"]).tobytes() == patch["image"].tobytes()
        studio.request("close", 2)
    reference = doc.fork()
    reference.clear_cache()
    # Request a disjoint region and then full-precision pixels. Neither can
    # mistake the retained corner for a complete layer or reuse stale pixels.
    far = (374, 240, 417, 282)
    np.testing.assert_array_equal(doc.read(far), reference.read(far))
    np.testing.assert_array_equal(doc.read(linear=True), reference.read(linear=True))
    studio.request("new", 2, {"width": 120, "height": 84})
    saved = studio.standby
    assert not saved.trim(0)
    assert not saved.layers and not saved.paint.used


def test_unsaved_redo_is_private_to_the_tab_that_made_the_stroke(tmp_path):
    doc = Canvas(170, 110)
    doc.fill("#aa3366")
    path = tmp_path / "paper.photomind"
    doc.save(path)
    studio = Studio(tmp_path)
    studio._register(1, doc, path)
    s = studio.sessions[1]
    s.view_file = tmp_path / "paper.pmview"
    duplicate = Session(Canvas.open(path), path)
    duplicate.view_file = s.view_file
    initial = doc.version
    draw(s, doc.active, 1)
    head = doc.version
    s.navigate({"revision": initial, "partial": True})
    studio.request("new", 2, {"width": 120, "height": 84})
    studio._resume_layers(duplicate)
    assert studio.standby and not duplicate.recent_paint.steps
    assert not duplicate.doc._renderer.cache
    result = studio.request("navigate", 1, {"base": initial, "revision": head, "partial": True})
    assert result["box"] and doc.version == head
    studio.request("navigate", 1, {"base": head, "revision": initial, "partial": True})
    studio.request("close", 2)
    studio.request("new", 2, {"width": 120, "height": 84})
    assert studio.standby.paint
    studio.request("close", 1)
    assert studio.standby is None


def test_replacing_tiles_requires_matching_grid_and_is_copy_on_write():
    raw = _native.Surface(121, 83, 32)
    raw.write((30, 36), (2, 2), b"\xff" * 16, True, False)
    before = raw.fork()
    crop = (31, 31, 60, 39)
    with pytest.raises(ValueError):
        raw.replace_tiles(_native.Surface(121, 83, 64), crop)
    with pytest.raises(ValueError):
        raw.replace_tiles(before, (0, 0, 9999, 66))
    empty = _native.Surface(121, 83, 32)
    raw.replace_tiles(empty, crop)
    assert not raw.tile_count() and before.tile_count()
    raw.replace_tiles(before.window_tiles(crop), crop)
    raw.write((30, 36), (2, 2), bytes(16), True, False)
    assert before.read((30, 36, 32, 38), False, False) == b"\xff" * 16
