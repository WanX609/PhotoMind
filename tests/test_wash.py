import json

import numpy as np
import pytest
from impasto import Brush, Canvas


def test_fringe_is_path_level():
    def line(amount):
        c = Canvas(200, 100)
        c.stroke(
            [(14, 50), (184, 50)],
            "#427694",
            52,
            brush="wash",
            pooling=amount,
            grain=0,
            wet=0,
            pressure_flow=0,
            depletion=0,
        )
        return c.read()[:, :, 3]

    flat, wash = line(0), line(1)
    assert flat[50, 80] > flat[30, 80]
    assert wash[30, 80] > wash[50, 80] + 25
    assert wash.max() <= round(255 * Brush.preset("wash").opacity)
    assert np.ptp(wash[50, 43:110]) <= 1
    assert not wash[:23].any()


def test_optional_pooling():
    assert "pooling" not in json.loads(Brush().settings())
    for amount in (-1, 2, float("nan")):
        with pytest.raises(ValueError):
            Brush(pooling=amount)
    for brush in ("wash", "charcoal"):
        tip = Brush.preset(brush)
        assert Brush.unpack(tip.pack()) == tip
    c = Canvas(50, 50)
    c.stroke([(25, 25)], "red", 32, brush="smudge", pooling=1)
    assert not c.read().any()


def test_settled_pigment_respects_paper_acceptance():
    tooth = np.array([[0, 1, 128, 255]], dtype="u1")
    brush = Brush.preset("wash", pooling=1).with_texture(tooth, strength=1)
    c = Canvas(100, 100)
    c.stroke([(50, 50)], "red", 64, brush=brush)
    alpha = c.read()[:, :, 3]
    peaks = [alpha[:, i::4].max() for i in range(4)]
    assert np.all(peaks <= np.rint(brush.opacity * tooth.astype(float)))
    assert peaks[0] == 0 and 0 < peaks[2] < peaks[3]


def test_large_wash_matches_tiled_crop_and_reopens(tmp_path):
    def paint(doc):
        with doc.selection((20, 20, 1160, 1120)):
            doc.stroke([(0, 12), (1102, 1098)], "#285aaa", 40, brush="wash", seed=26, wet=0)
            doc.stroke([(23, 150), (458, 13)], "#404145", 18, brush="charcoal", seed=7)

    large = Canvas(1180, 1140, tile_size=128)
    small = Canvas(310, 266, tile_size=32)
    paint(large)
    paint(small)
    np.testing.assert_array_equal(large.read((0, 0, 310, 266)), small.read())
    small.save(tmp_path / "wash.impasto")
    d = Canvas.open(tmp_path / "wash.impasto")
    np.testing.assert_array_equal(small.read(), d.read())
    d.update(d.operations()[0]["id"], pooling=0)
    result = d.read()
    assert not np.array_equal(result, small.read())
    d.clear_cache()
    np.testing.assert_array_equal(result, d.read())
