"""Shortcuts used by painters on independently reopened projects."""

import numpy as np
import pytest
from impasto import Canvas, Kit


def test_kit_attributes_share_decorator_undo_and_preserve_reserved_names():
    kit = Kit()

    @kit.tool
    def breaker(c):
        c.fill("blue")
        return c.ellipse(5, 5, 3, 3, "white")

    @kit.tool
    def names(c):
        return c.layer("Boat")

    @kit.tool
    def _helper(c):
        return c.layer("Spare")

    c = Canvas(12, 12)
    v = c.version
    assert kit.breaker is breaker
    assert c.inspect(kit.breaker(c))["kind"] == "polygon"
    assert c.undo() == v
    assert kit.names() == ["_helper", "breaker", "names"]
    assert kit.call("names", c) == c.layer_id("Boat")
    assert kit.call("_helper", c) == c.layer_id("Spare")
    assert not hasattr(kit, "_helper") and not hasattr(kit, "absent")
    assert not hasattr(Kit(), "breaker")


def test_shape_opacity_is_color_alpha_and_round_trips(tmp_path):
    c = Canvas(32, 24)
    front = c.layer("Glass")
    c.layer("Unused")
    dot = c.ellipse(8, 8, 5, 4, "blue", opacity=0.5, layer="Glass")
    base = c.polygon("M16 0 L32 0 L32 24 L16 24 Z", "#ff000081", opacity=0.5, layer=front)
    assert c.sample(8, 8) == (0, 0, 255, 128)
    assert c.sample(24, 8) == (255, 0, 0, 65)
    c.save(tmp_path / "glass.impasto")
    reopened = Canvas.open(tmp_path / "glass.impasto")
    assert [c.inspect(x) for x in (dot, base)] == [reopened.inspect(x) for x in (dot, base)]
    assert np.array_equal(c.read(), reopened.read())
    v = c.version
    for value in (True, "1", float("nan"), -0.01, 1.001):
        with pytest.raises(ValueError, match="opacity"):
            c.ellipse(10, 10, 2, 2, "red", opacity=value)
    assert c.version == v


def test_inspect_can_be_compared_when_preserving_an_editable_foreground(tmp_path):
    c = Canvas(32, 32)
    ref = c.stroke([(3, 4, 0.4), (19, 24, 0.7)], "#aa4422", 2)
    data = c.inspect(ref)
    assert isinstance(data, dict) and data["points"].shape == (2, 7)
    c.save(tmp_path / "bag.impasto")
    doc = Canvas.open(tmp_path / "bag.impasto")
    assert doc.inspect(ref) == data == dict(data)
    assert doc.inspect(ref) != [] and data != {}
    doc.update(ref, color="blue")
    assert doc.inspect(ref) != data
    assert dict(data, color=(0, 0, 255, 255)) == doc.inspect(ref)
    doc.undo()
    changed = doc.inspect(ref)
    changed["points"][0, 1] += 1
    assert changed != data == doc.inspect(ref)


def test_hide_by_layer_name_group_or_mark_is_local_to_the_observation():
    c = Canvas(30, 20)
    base = c.fill("green")
    group = c.group("Foreground")
    bag = c.layer("Suitcase", parent=group)
    c.fill("red")
    c.configure(bag, locked=True)
    old = c.version
    assert c.sample(8, 8, without="Suitcase") == (0, 128, 0, 255)
    assert c.version == old
    assert c.sample(8, 8, without=group) == c.snapshot(without=bag).sample(8, 8)
    assert not c.read(without=[base, "Foreground"]).any()
    assert not c.read(layer=group, without="Suitcase").any()
    assert c.sample(8, 8) == (255, 0, 0, 255)
    c.layer("Suitcase")
    with pytest.raises(KeyError, match="ambiguous"):
        c.view(without="Suitcase")
    assert c.sample(8, 8, without="Suitcase", revision=old) == (0, 128, 0, 255)
    assert c.view(without=bag).sample(8, 8) == (0, 128, 0, 255)
    for observe in [c.snapshot, lambda **kw: c.sample(4, 4, **kw)]:
        with pytest.raises(ValueError, match="omit"):
            observe(layer=bag, without=bag)


def test_without_mark_id_precedes_an_identical_layer_name_and_respects_clipping():
    c = Canvas(24, 24)
    under = c.fill("green")
    shape = c.layer(under)
    c.ellipse(12, 12, 4, 4, "black")
    c.layer("Light", clip=True)
    c.fill("yellow")
    assert c.sample(12, 12, without=shape) == (0, 128, 0, 255)
    assert c.sample(12, 12, without=under) == (255, 255, 0, 255)
    assert c.sample(1, 1, without=under) == (0, 0, 0, 0)
