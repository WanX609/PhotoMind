import numpy as np
import pytest
from impasto import Canvas


@pytest.mark.parametrize("kind", ["stroke", "polygon", "gradient", "raster"])
def test_masked_move_survives_history_and_reopen(kind, tmp_path):
    c = Canvas(96, 64)
    mask = np.zeros((64, 96), "u1")
    mask[12:23, 54:67] = 255
    mask[14:18, 57:61] = 76
    with c.selection(mask):
        key = {
            "stroke": lambda: c.stroke([(60, 18)], "red", 42),
            "polygon": lambda: c.polygon([(45, 5), (76, 5), (76, 33), (45, 33)], "red"),
            "gradient": lambda: c.fill("red"),
            "raster": lambda: c.write(np.full((36, 36, 4), 255, "u1"), (43, 1)),
        }[kind]()
    original = c.read()
    np.testing.assert_array_equal(original[:, :, 3], mask)
    fixed = c.draft()
    fixed.transform(key, translate=(-38, 22), move_selection=False)
    assert not np.array_equal(fixed.read()[:, :, 3], np.roll(mask, (22, -38), (0, 1)))
    c.transform(key, translate=(-38, 22))
    expected = np.roll(original, (22, -38), (0, 1))
    np.testing.assert_array_equal(c.read(), expected)
    p = tmp_path / "test.impasto"
    c.save(p)
    d = Canvas.open(p)
    np.testing.assert_array_equal(d.read(), expected)
    d.undo()
    np.testing.assert_array_equal(d.read(), original)
    d.redo()
    np.testing.assert_array_equal(d.read(), expected)


def test_mask_rotation_scale_and_clipping():
    c = Canvas(64, 64)
    with c.selection((8, 12, 16, 24)):
        key = c.fill("blue")
    original = c.read()
    rotated = c.draft()
    rotated.transform(key, origin=(32, 32), angle=90)
    np.testing.assert_array_equal(rotated.read(), np.rot90(original, -1))
    scaled = c.draft()
    scaled.transform(key, scale=(-2, 1), translate=(40, 0))
    assert scaled.sample(10, 18)[3] == 255 and scaled.sample(25, 18)[3] == 0
    c.transform(key, translate=(-12, 0))
    assert (c.read()[:, :, 3] > 0).sum() == 48
    c.transform(key, translate=(64, 0))
    assert not c.read().any()


def test_mask_shared_within_batch_and_singular_failure_is_atomic():
    c = Canvas(84, 64)
    plain = c.stroke([(10, 10)])
    with c.selection((10, 10, 50, 50)):
        ids = c.strokes(np.array([[[18, 20]], [[30, 30]]]))
    head = c.version
    with pytest.raises(ValueError, match="singular"):
        c.transform([plain, *ids], scale=(0, 1))
    assert c.version == head
    c.transform(ids, translate=(12, 0))

    def mask(key):
        layer, i, j = c._locate(key)
        return c._node(layer).blocks[i][j].selection

    assert mask(ids[0]) is mask(ids[1])
    assert c.sample(30, 20)[3] > 0
