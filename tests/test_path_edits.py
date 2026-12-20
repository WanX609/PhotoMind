import numpy as np
import pytest
from impasto import Canvas, ConflictError


def test_polygon_path_preserves_selection_order_and_tag():
    c = Canvas(64, 64)
    with c.selection((0, 0, 40, 64)):
        mark = c.polygon([(1, 1), (10, 1), (1, 10)], "red")
    c.polygon([(25, 25), (35, 25), (35, 35), (25, 35)], "blue")
    c.tag("shape", mark)
    before = c.read()
    c.update(mark, path="M20 20 L60 20 L60 60 L20 60 Z")
    assert c.inspect(mark)["bounds"] == (19, 19, 61, 61)
    assert c.tags() == {"shape": (mark,)}
    assert tuple(c.sample(22, 22)) == (255, 0, 0, 255)
    assert tuple(c.sample(30, 30)) == (0, 0, 255, 255)
    assert not c.sample(50, 30)[3] and not c.sample(3, 3)[3]
    c.undo()
    np.testing.assert_array_equal(c.read(), before)
    c.update(mark, path=[(20, 20), (45, 20), (20, 45)], color="white")
    assert tuple(c.sample(22, 22)) == (255, 255, 255, 255)


def test_invalid_update_is_atomic():
    c = Canvas(64, 64)
    stroke = c.stroke([(1, 1)])
    polygon = c.polygon([(0, 0), (20, 0), (20, 20)], "red")
    head = c.version
    with pytest.raises(ValueError):
        c.update([stroke, polygon], path=[(5, 5), (10, 10)])
    with pytest.raises(TypeError):
        c.update(polygon, path="M1 1 L2 2 L3 1", size=3)
    assert c.version == head


def test_stroke_path_dynamics_opt_in():
    c = Canvas(64, 64)
    mark = c.stroke([(1, 1, 0.2, 0, -1, 0, 10), (5, 5, 1, 2, 1, 1, 90)])
    old = c.inspect(mark)["points"]
    c.update(mark, path=[(2, 2), (4, 4)], preserve_channels=True)
    np.testing.assert_array_equal(c.inspect(mark)["points"][:, 2:], old[:, 2:])
    c.update(mark, path="M10 10 L20 20 L30 30", preserve_channels=True)
    np.testing.assert_allclose(c.inspect(mark)["points"][1], [20, 20, 0.6, 1, 0, 0.5, 50])
    c.update(mark, path=[(6, 6)], preserve_channels=True, pressure=0.5)
    np.testing.assert_allclose(c.inspect(mark)["points"][0], [6, 6, 0.5, 0, -1, 0, 10])
    c.update(mark, path=[(7, 7)])
    np.testing.assert_array_equal(c.inspect(mark)["points"][0], [7, 7, 1, 0, 0, 0, 0])


def test_delete_detach_undo_and_rollback(tmp_path):
    c = Canvas(64, 64)
    a, b, d = [c.stroke([(x, 10)]) for x in (10, 20, 30)]
    c.tag("mixed", [d, a, b])
    c.tag("only", a)
    c.tag("other", b)
    before, tags, head = c.read(), c.tags(), c.version
    with pytest.raises(ConflictError):
        c.delete(a)
    with pytest.raises(TypeError):
        c.delete(a, detach="false")
    with pytest.raises(KeyError):
        c.delete([a, "missing"], detach=True)
    assert c.tags() == tags and c.version == head
    with c.edit():
        c.delete([a, a], detach=True)
        assert c.tags() == {"mixed": (d, b), "other": (b,)}
    c.save(tmp_path / "paths.impasto")
    c = Canvas.open(tmp_path / "paths.impasto")
    with pytest.raises(KeyError):
        c.inspect(a)
    assert c.undo() == head
    assert c.tags() == tags
    np.testing.assert_array_equal(c.read(), before)
    c.redo()
    assert c.tags() == {"mixed": (d, b), "other": (b,)}
