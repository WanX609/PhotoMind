import sqlite3

import numpy as np
import pytest
from impasto import Canvas


def test_bucket_uses_frozen_linework_and_seed_tolerance(tmp_path):
    c = Canvas(255, 103, tile_size=32)
    line_layer = c.active
    mask = np.full((103, 255, 4), [255, 251, 226, 255], "u1")
    mask[:, 64:130, 0] = 253
    mask[:, 130:132] = [34, 22, 68, 255]
    c.write(mask)
    drawing = c.snapshot()
    assert np.count_nonzero(drawing.region(20, 100)) == 103 * 64
    c.layer("Color")
    item = c.flood(7, 94, "red", source=drawing, tolerance=2)
    assert c.sample(129, 102) == (255, 0, 0, 255)
    assert c.sample(130, 1) == (34, 22, 68, 255)
    assert c.sample(131, 76, layer=c.active)[3] == 0
    c.configure(line_layer, visible=False)
    assert c.sample(129, 1)[0] == 255 and c.sample(132, 70)[3] == 0
    c.update(item, color="lime")
    c.save(tmp_path / "bucket.impasto")
    d = Canvas.open(tmp_path / "bucket.impasto")
    np.testing.assert_array_equal(c.read(), d.read())
    assert d.sample(129, 1) == (0, 255, 0, 255)
    d.undo()
    assert d.sample(129, 1) == (255, 0, 0, 255)


def test_bucket_selection_blocks_connectivity_and_applies_feather_once():
    c = Canvas(100, 80)
    mask = np.full((80, 100), 127, "u1")
    mask[:, 32] = 0
    with c.selection(mask):
        c.flood(5, 6, "teal")
        with pytest.raises(ValueError, match="outside selection"):
            c.flood(32, 1, "olive")
    assert c.sample(10, 20) == (0, 128, 128, 127)
    assert c.sample(33, 1) == (0, 0, 0, 0)
    assert not c.snapshot().region(51, 35).flags.writeable
    with pytest.raises(ValueError):
        c.flood(0, -1, "red")
    with pytest.raises(ValueError):
        c.flood(1, 2, "red", tolerance=300)


def test_scanline_fill_matches_four_connected_reference():
    rng = np.random.default_rng(709)
    c = Canvas(185, 132, tile_size=16)
    occupied = rng.random((132, 185)) < 0.651
    c.write(np.repeat((occupied * 255).astype("u1")[:, :, None], 4, axis=2))
    snap = c.snapshot()
    for x, y in [(0, 0), (184, 131), (96, 51), (51, 101), (17, 11), (99, 100)]:
        todo = [(x, y)]
        expected = np.zeros_like(occupied)
        while todo:
            i, j = todo.pop()
            if (
                not 0 <= i < 185
                or not 0 <= j < 132
                or expected[j, i]
                or occupied[j, i] != occupied[y, x]
            ):
                continue
            expected[j, i] = True
            todo.extend([(i - 1, j), (i + 1, j), (i, j - 1), (i, j + 1)])
        np.testing.assert_array_equal(snap.region(x, y), expected.astype("u1") * 255)


def test_raster_transform_is_exact_for_quarter_turns_and_reversible(tmp_path):
    c = Canvas(128, 128, tile_size=32)
    src = np.random.default_rng(103).integers(0, 256, (14, 22, 4), dtype="u1")
    src[..., 3] = 199
    key = c.write(src, (21, 13))
    before = c.read()
    c.transform(key, angle=90, origin=(48, 48))
    np.testing.assert_array_equal(c.read((69, 21, 83, 43)), np.rot90(src, -1))
    c.transform(key, angle=-90, origin=(48, 48))
    np.testing.assert_array_equal(c.read(), before)
    c.transform(key, scale=(-2, 2), translate=(96, 0))
    transformed = c.read()
    assert c.inspect(key)["bounds"] == (10, 26, 54, 54)
    c.save(tmp_path / "asset.impasto")
    with sqlite3.connect(tmp_path / "asset.impasto") as db:
        assert db.execute("SELECT count(*) FROM objects WHERE kind='asset'").fetchone() == (1,)
    d = Canvas.open(tmp_path / "asset.impasto")
    np.testing.assert_array_equal(transformed, d.read())
    d.undo()
    np.testing.assert_array_equal(d.read(), before)
    with pytest.raises(ValueError, match="singular"):
        c.transform(key, scale=(0, 1))


def test_rotated_clear_does_not_damage_outside_corners_or_hidden_channels():
    c = Canvas(128, 128)
    c.fill("magenta")
    stamp = c.write(np.zeros((24, 24, 4), "u1"), (52, 52), replace=True)
    c.transform(stamp, angle=45, origin=(64, 64))
    assert c.sample(64, 64)[3] == 0
    assert c.sample(49, 49) == (255, 0, 255, 255)
    assert 0 < c.sample(80, 64)[3] < 255
    c.undo()
    src = np.zeros((22, 22, 4), "u1")
    src[:, :, :] = [0, 255, 0, 0]
    src[:, 11:] = [255, 0, 0, 255]
    c.layer("interpolation")
    stamp = c.write(src, (22, 22))
    c.transform(stamp, scale=(2, 2))
    assert c.sample(65, 65, layer=c.active) == (255, 0, 0, 64)
    old = c.read()
    c.clear_cache()
    np.testing.assert_array_equal(c.read(), old)
