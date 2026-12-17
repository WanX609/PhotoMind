"""Compare masked native replay with the independent full-surface restriction path."""

import numpy as np
import pytest
from impasto import Brush, Canvas
from impasto._native import Surface
from impasto.model import stroke_op


@pytest.mark.parametrize("tile", [32, 128])
@pytest.mark.parametrize("preset", ["loaded_oil", "wash", "pencil", "wet_push", "eraser"])
def test_repeated_feather_per_mark_matches_fork_and_restrict(preset, tile):
    size = (466, 395)
    box = (0, 0, *size)
    rng = np.random.default_rng(4)
    mask = rng.integers(0, 256, size[::-1], dtype="u1").tobytes()
    brush = Brush.preset(preset)
    paths = [
        [(84, 50), (128, 124), (129, 132)],
        [(148, 148), (117, 116)],
        [(-48, -123), (476, 424)],
        [(130, 130), (110, 101)],
        [(0, 0), (0, 15)],
    ]
    data = [
        stroke_op(path, brush=brush, color_value=(130, 67, 232, 230), size=35, seed=i).data
        for i, path in enumerate(paths)
    ]
    expected = Surface(*size, tile)
    expected.ramp((0, 0), size, (132, 200, 82, 255), (77, 150, 255, 100), False, False)
    expected.set_clip((2, 3, 416, 289))
    actual = expected.fork()
    kwargs = {
        "settings": brush.settings(),
        "tip": brush.tip,
        "lock": False,
        "texture": brush.texture,
    }
    for chunk in data:
        old = expected.fork()
        expected.paint(records=chunk, **kwargs)
        expected.restrict(old, mask, False)
    actual.paint(records=b"".join(data), selection=mask, **kwargs)
    assert actual.read(box, True, False) == expected.read(box, True, False)
    with pytest.raises(ValueError, match="selection"):
        actual.paint(records=data[0], selection=b"x", **kwargs)


def test_mask_identity_grouping_and_reload(tmp_path):
    c = Canvas(180, 120)
    paths = np.array([[(50, 50), (151, 81)]] * 12)
    for x in (0, 90):
        with c.selection((x, 0, x + 90, 120)):
            c.strokes(paths, "navy" if x == 0 else "salmon", 18, brush="wash")
    original = c.read(linear=True)
    assert c.render_stats()["paint_calls"] == 2
    c.save(tmp_path / "doc.impasto")
    loaded = Canvas.open(tmp_path / "doc.impasto")
    np.testing.assert_array_equal(loaded.read(linear=True), original)
    assert loaded.render_stats()["paint_calls"] == 2


@pytest.mark.parametrize("preset", ["round", "wash"])
@pytest.mark.parametrize("path,diameter", [([(32, 32), (216, 216)], 10), ([(113, 113, 0)], 90)])
def test_selection_does_not_allocate_empty_tiles(preset, path, diameter):
    brush = Brush.preset(preset)
    record = stroke_op(
        path, brush=brush, color_value=(140, 82, 31, 255), size=diameter, seed=0
    ).data

    def draw(mask):
        s = Surface(512, 512, 32)
        s.paint(brush.settings(), record, brush.tip, False, brush.texture, mask)
        return s.tile_count()

    tiles = draw(None)
    assert draw(bytes([128]) * (512 * 512)) == tiles
    assert tiles == 0 if diameter == 90 else 0 < tiles < 32
