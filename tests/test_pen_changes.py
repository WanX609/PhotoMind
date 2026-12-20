"""Small desktop undos keep full float precision, including transparent tiles."""

import numpy as np
import pytest
from impasto import Canvas, ConflictError, _native

from desktop.engine import Session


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
