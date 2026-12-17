import numpy as np
import pytest
from impasto import Brush, Canvas


def test_wet_mix_and_dry_depletion():
    def swatch(name):
        c = Canvas(210, 48)
        c.fill("#23345f")
        c.stroke([(16, 24), (194, 24)], "#fd6621", 34, brush=name, seed=4)
        return c.read()[10:38, :, 0].astype(float) - 35

    loaded = swatch("loaded_oil")
    wet = swatch("wet_oil")
    dry = swatch("dry_knife")
    assert 0 < wet.mean() < loaded.mean() * 0.75
    assert 0 < dry[:, 150:190].mean() < dry[:, 20:60].mean() * 0.7
    for name in ("loaded_oil", "wet_oil", "dry_knife"):
        b = Brush.preset(name)
        assert Brush.unpack(b.pack()) == b


def test_impasto_edit_and_replay(tmp_path):
    c = Canvas(224, 100)
    c.fill("#323740")
    before = c.read()
    with c.selection((0, 0, 170, 100)):
        ids = c.impasto("M20 70 Q120 0 200 70", "#cf4123", 50, secondary="gold", seed=6)
    assert len(set(ids)) == 9
    painted = c.read()
    np.testing.assert_array_equal(before[:, 170:], painted[:, 170:])
    c.undo()
    np.testing.assert_array_equal(before, c.read())
    c.redo()
    c.save(tmp_path / "oil.impasto")
    d = Canvas.open(tmp_path / "oil.impasto")
    np.testing.assert_array_equal(painted, d.read())
    d.delete(ids[1:])
    assert np.count_nonzero(painted != d.read()) > 500
    d.delete(ids[0])
    np.testing.assert_array_equal(before, d.read())


def test_impasto_zero_relief_and_seed():
    def draw(**options):
        c = Canvas(144, 66)
        ids = c.impasto([(20, 32), (124, 32)], "#b04e39", 42, **options)
        return len(ids), c.read()

    count, base = draw(relief=0)
    assert count == 1
    np.testing.assert_array_equal(base, draw(ridges=0)[1])
    count, painted = draw(ridges=3, seed=0)
    assert count == 7
    np.testing.assert_array_equal(painted, draw(ridges=3, seed=0)[1])
    diff = painted[:, :, 0].astype(int) - base[:, :, 0]
    assert (diff > 8).sum() > 30 and (diff < -8).sum() > 30
    assert not draw(opacity=0)[1].any()


@pytest.mark.parametrize("options", [{"ridges": 13}, {"relief": -1}, {"ridges": 1.5}])
def test_impasto_invalid_settings_are_atomic(options):
    c = Canvas(60, 60)
    with pytest.raises(ValueError):
        c.impasto([(10, 20), (50, 20)], "blue", **options)
    assert not c.operations()
