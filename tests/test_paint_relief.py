import numpy as np
import pytest
from impasto import Brush, Canvas


def test_height_light_and_tile_boundary():
    def draw(height, y):
        c = Canvas(520, 70)
        c.relief_stroke(
            [(23, 35), (490, 35)], "#898989", 44, height=height, ridges=0, light=(0, y, 1)
        )
        return c.read()

    flat = draw(0, -1)
    above = draw(4, -1)
    below = draw(4, 1)
    np.testing.assert_array_equal(above[..., 3], below[..., 3])
    assert above[17, 150, 0] > flat[17, 150, 0] > below[17, 150, 0]
    assert above[52, 150, 0] < flat[52, 150, 0] < below[52, 150, 0]
    assert np.ptp(above[35, 380:388, 0]) <= 2


def test_local_asset_roundtrip(tmp_path):
    c = Canvas(460, 220)
    mark = c.relief_stroke("M30 70 Q130 20 250 70", "red", 37, secondary="blue", opacity=0.5)
    original = c.read()
    assert len(c.operations()) == 1
    assert 125 <= original[..., 3].max() <= 128
    assert original[63, 30, 0] > original[63, 30, 2]
    c.save(tmp_path / "test.impasto")
    d = Canvas.open(tmp_path / "test.impasto")
    np.testing.assert_array_equal(original, d.read())
    d.transform([mark], translate=(0, 90))
    np.testing.assert_array_equal(original[:120], d.read()[90:210])
    d.delete([mark])
    assert not d.read().any()


@pytest.mark.parametrize("name", ["fan", "palette_knife", "wet_push"])
def test_new_tips(name):
    brush = Brush.preset(name)
    assert brush == Brush.unpack(brush.pack())
    c = Canvas(180, 80)
    if name == "wet_push":
        c.fill("blue")
        c.stroke([(36, 40)], "red", 60)
    before = c.read()
    c.stroke([(36, 40), (145, 40)], "lime", 38, brush=brush)
    after = c.read()
    assert not np.array_equal(before, after)
    if name == "wet_push":
        assert after[40, 80, 0] > 0
        assert after[..., 1].max() == 0


@pytest.mark.parametrize("bad", [{"light": (0, 0, 0)}, {"height": -1}, {"ridges": 200}])
def test_invalid_relief(bad):
    c = Canvas(50, 50)
    with pytest.raises(ValueError):
        c.relief_stroke([(0, 0), (25, 25)], "red", **bad)
    assert not c.operations()
