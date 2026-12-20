"""A client asks for just the old handle, not an undo of the rest of the painting."""

import numpy as np
import pytest
from impasto import Canvas, ConflictError
from impasto.bridge import Workspace


def test_restore_marks_after_reopen(tmp_path):
    c = Canvas(98, 64)
    with c.edit("red can"):
        ink = c.layer("ink")
        with c.selection((0, 0, 45, 64)):
            handle = c.stroke([(2, 22), (50, 20)], "red", 5, brush="silk", wet=0.25)
        body = c.ellipse(35, 45, 16, 14, "#ad1725")
        rim = c.layer("rim")
        light = c.shade((10, 21), (25, 24), [(0, "red"), (1, "white")])
        c.tag("top", [handle, light])
    red = c.version
    original = c.read(only=[handle, light])
    with c.edit("green can"):
        c.update(handle, color="cyan", size=9, path=[(4, 25), (30, 18)])
        c.update(body, color="#009985")
        c.transform(light, translate=(4, 1))
        c.configure(ink, name="colored")
    with c.edit("flowers"):
        flower = c.ellipse(35, 43, 5, 6, "white")
    green = c.version
    path = tmp_path / "edit.impasto"
    c.save(path)
    c = Canvas.open(path)
    assert c.find(since=red, kind="shade").ids == (light,)
    assert set(c.find(since=red).ids) == {handle, body, flower}
    assert c.find(layers="colored", since=red, limit=1).next == 1
    assert c.find(since=green).ids == ()
    assert c.find((0, 0, 26, 29), since=red, kind="stroke").ids == (handle,)
    c.restore_marks([handle, light, handle], red)
    assert c.tags()["top"] == (handle, light)
    assert c.find(since=red, kind="shade").ids == ()
    assert c.find(since=red).ids == (flower, body)
    assert [m["id"] for m in c.operations(ink)] == [handle, body]
    assert c.active == rim and c.layer_id("colored") == ink
    np.testing.assert_array_equal(c.read(only=[handle, light]), original)
    np.testing.assert_array_equal(
        c.read(only=[body, flower]), c.read(only=[body, flower], revision=green)
    )
    c.save(path)
    copy = Canvas.open(path)
    assert copy.undo() == green
    assert copy.redo() == c.version
    np.testing.assert_array_equal(copy.read(), c.read())
    copy.update(handle, color="black")
    assert copy.find(since=red, kind="stroke").ids == (handle,)


def test_restore_marks_transaction_and_optional_remove():
    c = Canvas(64, 64)
    a = c.stroke([(3, 4)], "red", 5)
    p = c.group("g")
    c.layer("inside", parent=p)
    b = c.ellipse(43, 36, 6, 8, "yellow")
    past = c.version
    c.update([a, b], color="blue")
    new = c.stroke([(16, 18)], "white", 3)
    c.configure(p, locked=True)
    current = c.version
    with pytest.raises(PermissionError):
        c.restore_marks([a, b], past)
    with pytest.raises(KeyError):
        c.restore_marks([a, new], past)
    with pytest.raises(KeyError):
        c.restore_marks([a, "missing"], past, remove_new=True)
    with pytest.raises(TypeError):
        c.restore_marks(a, past, remove_new="false")
    assert c.version == current and c.inspect(a)["color"][:3] == (0, 0, 255)
    c.configure(p, locked=False)
    c.tag("snow", new)
    with pytest.raises(ConflictError):
        c.restore_marks([a, new], past, remove_new=True)
    c.tag("snow", [])
    c.restore_marks([a, new], past, remove_new=True)
    assert c.find(since=past).ids == (b,)
    c.delete(a)
    with pytest.raises(KeyError):
        c.restore_marks(a, past)
    before = c.version
    c.restore_marks([], past)
    assert c.version == before


def test_region_raw_preserves_transparency_properties_and_outside(tmp_path):
    c = Canvas(80, 40)
    layer = c.layer("cloud", opacity=0.7, mask=np.full((40, 80), 180, dtype="u1"))
    with c.selection((0, 0, 25, 40)):
        c.fill("red")
    past = c.version
    c.fill("blue")
    c.configure(layer, name="mist", opacity=0.4)
    c.layer("bird")
    c.ellipse(30, 10, 5, 4, "yellow")
    before = c.version
    expected = c.read().copy()
    patch = c.restore_region("mist", past, (10, 5, 40, 27))
    expected[5:27, 10:25] = (255, 0, 0, round(0.4 * 180))
    expected[5:27, 25:40] = c.read(layer="bird")[5:27, 25:40]
    assert c.inspect(patch)["kind"] == "raster"
    assert c.operations("mist")[-1]["bounds"] == (10, 5, 40, 27)
    np.testing.assert_array_equal(c.read(), expected)
    path = tmp_path / "raw.impasto"
    c.save(path)
    d = Canvas.open(path)
    np.testing.assert_array_equal(d.read(), expected)
    d.delete(patch)
    np.testing.assert_array_equal(d.read(), c.read(revision=before))
    d.undo()
    assert d.undo() == before
    d.redo()
    np.testing.assert_array_equal(d.read(), expected)


def test_region_soft_selection_and_guardrails():
    c = Canvas(32, 24)
    initial = c.version
    key = c.layer("paint")
    blank = c.version
    c.fill("white")
    before = c.version
    with pytest.raises(ValueError, match="did not exist"):
        c.restore_region("paint", initial, (1, 1, 3, 3))
    with pytest.raises(ValueError, match="box"):
        c.restore_region(key, blank)
    with pytest.raises(ValueError):
        c.restore_region(key, blank, (0, 0, 44, 12))
    with c.selection((2, 3, 8, 15)):
        assert c.restore_region(key, blank, (10, 5, 14, 7)) is None
    assert c.version == before
    mask = np.zeros((24, 32), dtype="u1")
    mask[2:12, 6:14] = 128
    mask[6, 9] = 0
    with c.selection(mask):
        patch = c.restore_region(key, blank, (8, 5, 22, 14))
    assert c.operations()[-1]["bounds"] == (8, 5, 14, 12)
    assert c.sample(9, 6)[3] == c.sample(7, 9)[3] == 255
    assert c.sample(10, 6)[3] == 127
    c.delete(patch)
    c.configure(key, alpha_lock=True)
    with pytest.raises(ValueError, match="alpha"):
        c.restore_region(key, blank, (1, 1, 5, 5))
    c.configure(key, alpha_lock=False, locked=True)
    with pytest.raises(PermissionError):
        c.restore_region(key, blank, (1, 1, 5, 5))


def test_restore_actions(tmp_path):
    c = Canvas(24, 32)
    key = c.active
    a = c.stroke([(4, 8)], "red", 5)
    blank = c.version
    c.update(a, color="green")
    c.stroke([(14, 24)], "green", 5)
    c.save(tmp_path / "file.impasto")
    w = Workspace(tmp_path)
    assert w.find("file.impasto", since=blank)["checked"] == 2
    w.apply(
        "file.impasto",
        c.version,
        [
            {"op": "restore_marks", "revision": blank, "ids": a},
            {"op": "restore_region", "layer": key, "revision": blank, "box": [8, 19, 23, 31]},
        ],
    )
    d = w.open("file.impasto")
    assert d.sample(4, 8)[0] == 255 and d.sample(14, 24)[3] == 0
    assert d.undo() == c.version
