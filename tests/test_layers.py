import numpy as np
import pytest
from impasto import Canvas, ConflictError


def test_parent_visibility_order_and_lock():
    c = Canvas(63, 41)
    bottom = c.active
    c.fill("#6f4021")
    parent = c.group("Crown")
    nested = c.group("Highlights", parent=parent)
    leaf = c.layer("Leaf", parent=nested)
    key = c.stroke([(20, 20)], "#89bb46", 20)
    assert c.inspect(key)["layer"] == leaf
    assert c.sample(20, 20) == (137, 187, 70, 255)
    c.configure(parent, visible=False)
    assert c.sample(20, 20) == (111, 64, 33, 255)
    c.configure(parent, visible=True, locked=True)
    with pytest.raises(PermissionError):
        c.update(key, color="red")
    with pytest.raises(PermissionError):
        c.remove_layer(leaf)
    with pytest.raises(PermissionError):
        c.configure(leaf, locked=False)
    c.configure(parent, locked=False)
    c.move_layer(parent, index=0)
    assert c.sample(20, 20) == (111, 64, 33, 255)
    c.move_layer(bottom, index=0)
    assert c.sample(20, 20) == (137, 187, 70, 255)
    with pytest.raises(ValueError):
        c.move_layer(parent, parent=nested)
    assert len(c.layers()) == 4


def test_edited_mark_and_duplicate_are_independent():
    c = Canvas(96, 64)
    key = c.stroke([(18, 31)], "red", 18)
    (dup,) = c.duplicate(key)
    c.transform(dup, translate=(40, 0))
    c.update(dup, color="lime")
    assert c.sample(18, 31) == (255, 0, 0, 255)
    assert c.sample(58, 31) == (0, 255, 0, 255)
    assert c.inspect(key)["color"] == (255, 0, 0, 255)
    c.tag("pair", [key, dup])
    with pytest.raises(ConflictError):
        c.delete(key)
    c.tag("pair", [])
    c.delete(dup)
    assert not c.sample(58, 31)[3]
    c.undo()
    assert c.sample(58, 31)[1] == 255


def test_geometry_transform_and_layer_removal():
    c = Canvas(128, 88)
    first = c.active
    g = c.group("g")
    second = c.layer("detail", parent=g)
    p = c.polygon([(5, 5), (12, 10), (5, 15)], "red")
    c.transform(p, scale=(2, 2), angle=90, translate=(90, 0))
    assert c.sample(70, 14)[0] == 255
    assert c.read(layer=first).max() == 0
    old = c.read()
    c.move_layer(second, parent=None)
    c.remove_layer(g)
    np.testing.assert_array_equal(c.read(), old)
    c.remove_layer(first)
    with pytest.raises(ValueError):
        c.remove_layer(second)
