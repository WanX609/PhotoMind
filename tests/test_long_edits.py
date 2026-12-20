import numpy as np
import pytest
from impasto import Canvas, ConflictError


def test_relative_stack_and_silhouette():
    c = Canvas(32, 32)
    parent = c.group("scene")
    ridge = c.layer("ridge", parent=parent)
    mark = c.polygon([(0, 0), (16, 0), (16, 32), (0, 32)], "red")
    c.fill("blue")
    old = c.version
    c.configure(ridge, name="shore")
    mask = c.silhouette("ridge", only=mark, revision=old)
    assert mask[8, 8] == 255 and mask[8, 24] == 0
    clip = c.layer("shadow", above="shore", clip=True)
    top = c.layer("cloud", above=ridge)
    low = c.layer("sky", below="shore")
    assert [n["id"] for n in c.layers() if n["parent"] == parent] == [low, ridge, clip, top]
    with pytest.raises(ValueError, match="clipping"):
        c.layer("split", below=clip)
    c.activate("shore")
    assert c.active == ridge
    c.layer("shore")
    with pytest.raises(ValueError, match="ambiguous"):
        c.activate("shore")
    c.adjustment("tone", "saturation", 0)
    assert c.probe(8, 8)["candidates"] >= 2


def test_restore_only_content(tmp_path):
    c = Canvas(30, 30)
    early = c.version
    parent = c.group("scene")
    key = c.layer("ridge", parent=parent)
    first = c.fill("blue")
    old = c.version
    c.delete(first)
    new = c.fill("red")
    c.configure(key, opacity=0.6, name="coast", mask=np.full((30, 30), 200, dtype="u1"))
    other = c.layer("detail")
    c.stroke([(5, 5)], "yellow", 4)
    c.tag("important", new)
    with pytest.raises(ConflictError):
        c.restore_layer_content(key, old)
    c.tag("important", [])
    c.configure(parent, locked=True)
    with pytest.raises(PermissionError):
        c.restore_layer_content(key, old)
    c.configure(parent, locked=False)
    with pytest.raises(ConflictError):
        c.restore_layer_content(key, old, base=early)
    with pytest.raises(ValueError, match="did not exist"):
        c.restore_layer_content(key, early)
    before = c.version
    attrs = c.layers()
    c.restore_layer_content("coast", old, base=before)
    assert c.active == other and c.layers() == attrs
    assert c.operations(key)[0]["id"] == first
    assert c.sample(20, 20)[2] == 255
    path = tmp_path / "restored.impasto"
    c.save(path)
    d = Canvas.open(path)
    d.undo()
    assert d.version == before and d.operations(key)[0]["id"] == new
    d.redo()
    np.testing.assert_array_equal(c.read(), d.read())


def test_constrain_keeps_soft_coverage_and_ids():
    c = Canvas(32, 32)
    with c.selection((0, 0, 24, 16)):
        mark = c.fill("red")
    second = c.fill("blue")
    c.tag("tint", mark)
    c.constrain([mark, second], (8, 8, 32, 32))
    assert c.inspect(mark)["selection_bounds"] == (8, 8, 24, 16)
    assert c.inspect(second)["selection_bounds"] == (8, 8, 32, 32)
    c.constrain(mark, np.full((32, 32), 128, dtype="u1"))
    assert c.snapshot(only=mark).sample(9, 9)[3] == 128
    assert c.sample(2, 2)[3] == 0
    c.undo()
    assert c.snapshot(only=mark).sample(9, 9)[3] == 255


def test_review_preserves_one_pixel():
    c = Canvas(513, 280)
    old = c.version
    c.polygon([(512, 279), (513, 279), (513, 280), (512, 280)], "red")
    report, strip = c.review_changes(old, max_side=4, box=(0, 0, *c.size))
    assert report["count"] == 1 and strip.getpixel((strip.width - 1, strip.height - 1))[0] == 255
    assert c.review_changes(old)[0]["box"] == (500, 267, 513, 280)
    report, strip = c.review_changes(old, after=old)
    assert report["bounds"] is None and report["count"] == 0
    assert c.review_changes(old, tolerance=255)[0]["count"] == 0
