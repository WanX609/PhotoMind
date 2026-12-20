import runpy
from pathlib import Path

import numpy as np
import pytest
from impasto import Canvas, ConflictError
from PIL import Image


def test_documented_example():
    code = runpy.run_path(str(Path(__file__).parents[1] / "examples/observe.py"))
    assert code["run"]().sample(1000, 500) == (255, 0, 0, 255)


def test_views_stale_and_cropped():
    c = Canvas(400, 300)
    a = c.view((100, 100, 300, 200), size=(100, 50))
    b = a.crop((10, 0, 60, 50), size=200)
    b.stroke([(100, 80)], color="red", size=12)
    assert c.sample(170, 140) == (255, 0, 0, 255)
    assert b.sample(100, 80) == (0, 0, 0, 0)
    with pytest.raises(ConflictError):
        a.stroke([(30, 30)])
    assert a.image().size == (100, 50)
    b.stroke([(101, 80)], color="blue")
    assert c.sample(170, 140) == (0, 0, 255, 255)


def test_numpy_readback_and_selection():
    c = Canvas(50, 50)
    a = np.full((18, 18, 4), [70, 202, 2, 128], dtype="u1")
    c.write(a, (5, 5))
    a[:] = 0
    snap = c.snapshot()
    pts = np.array([[5, 6], [16, 17], [39, 40]])
    assert snap.sample_many(pts).tolist() == [list(c.sample(x, y)) for x, y in pts]
    with pytest.raises(ValueError):
        c.sample_many([(-0.01, 0)])
    with pytest.raises(ValueError):
        c.read((0, 3, 80, 80))
    c.write(a, (5, 5), replace=True)
    assert not c.read().any()
    assert snap.sample(6, 6) == (70, 202, 2, 128)


def test_export_does_not_modify_or_flatten_project(tmp_path):
    c = Canvas(80, 80)
    c.fill("navy")
    c.configure(visible=False)
    c.layer("Dot")
    k = c.stroke([(40, 40)], "red", 16)
    before = c.summary()
    assert "history" in c.export_info()["omitted"]
    assert c.export(tmp_path / "a.png")["flattened"]
    with Image.open(tmp_path / "a.png") as image:
        assert image.size == c.size
        np.testing.assert_array_equal(np.array(image), c.read())
        assert np.array(image)[::79, ::79, 3].max() == 0
    with pytest.raises(ValueError):
        c.export(tmp_path / "a.unsupported")
    assert not (tmp_path / "a.unsupported").exists()
    assert c.summary() == before
    c.update(k, color="blue")
    assert c.sample(40, 40) == (0, 0, 255, 255)


def test_omission_is_read_only_even_with_tags_hidden_marks_and_masks():
    c = Canvas(205, 276)
    lower = c.active
    a = c.stroke([(41, 150)], "red", 10)
    c.tag("spot", [a])
    c.configure(locked=True)
    c.layer("cover")
    b = c.stroke([(41, 150)], "blue", 15)
    prior = c.summary()
    shown = c.snapshot()
    hidden = c.snapshot(without=a)
    assert not shown.changes(hidden)["count"]
    assert c.snapshot(layer=lower, without=a).sample(41, 150) == (0, 0, 0, 0)
    removed = c.snapshot(without=[a, b])
    change = removed.changes(shown, (0, 4, 170, 200))
    assert change["max_delta"] == 255
    assert change["count"] == np.any(shown.diff(removed), axis=2).sum()
    assert change["bounds"] == (33, 142, 49, 158)
    assert removed.changes(shown, (0, 0, 5, 5)) == {"bounds": None, "count": 0, "max_delta": 0}
    with pytest.raises(KeyError):
        c.snapshot(without=["unknown", b])
    np.testing.assert_array_equal(shown.read(), c.read())
    assert c.summary() == prior
    assert c.tags()["spot"] == (a,)


def test_omit_also_replays_dependent_marks_across_tiles():
    c = Canvas(140, 60, tile_size=32)
    c.fill("white")
    origin = c.stroke([(15, 31)], "red", 20)
    c.stroke([(15, 31), (120, 31)], brush="smudge", size=20, pickup=0.05)
    a = c.snapshot()
    b = c.snapshot(without=origin)
    box = a.changes(b)["bounds"]
    assert box[2] > 65
    assert c.sample(65, 31, without=origin) == b.sample(65, 31) != a.sample(65, 31)
    c.delete(origin)
    np.testing.assert_array_equal(c.read(), b.read())
    c.undo()
    np.testing.assert_array_equal(c.read(), a.read())


def test_point_omission_matches_composite_and_history():
    c = Canvas(99, 85, tile_size=32)
    first = c.fill("white")
    group = c.group("eye", opacity=0.83)
    mask = np.arange(99 * 85, dtype="u1").reshape((85, 99))
    base = c.layer("iris", parent=group, mask=mask)
    dot = c.stroke([(37, 41)], "#059a98aa", 34)
    c.layer("fleck", clip=True, parent=group, mode="screen")
    top = c.stroke([(37, 41)], "salmon", 15)
    version = c.version
    c.update(top, color="black")
    prior = c.summary()
    for rev in (version, None):
        for source in (None, base, group):
            for omit in (None, first, dot, top, [first, top]):
                options = {"without": omit, "revision": rev, "layer": source}
                pixel = c.snapshot(**options).sample(37, 41)
                assert c.sample(37.9, 41.1, **options) == pixel
    assert c.summary() == prior
    with pytest.raises(KeyError):
        c.sample(37, 41, without="unknown")
    with c.batch():
        pending = c.stroke([(37, 41)], "pink", 14)
        assert c.sample(37, 41, without=pending) == c.sample(37, 41, revision=c.version)


def test_probe_ignores_occluded_or_coincident_colors():
    probe = runpy.run_path(str(Path(__file__).parents[1] / "examples/trace_eye.py"))["probe"]
    c = Canvas(48, 48)
    c.fill("gold")
    c.layer("cover")
    c.stroke([(20, 20)], "blue", 13)
    top = c.stroke([(20, 20)], "red", 13)
    result = probe(c, 20, 20)
    assert result["candidates"] == 3
    assert [m["id"] for m in result["changed"]] == [top]
    c.stroke([(20, 20)], "red", 13)
    assert not probe(c, 20, 20)["changed"]


def test_child_view_after_authorized_writes_retains_snapshot():
    c = Canvas(20, 20)
    v = c.view()
    v.stroke([(7, 8)], "lime")
    child = v.crop((2, 2, 18, 18))
    assert child.sample(5, 6)[3] == 0
    child.stroke([(5, 6)], "red")
    assert c.sample(7, 8)[0] == 255


def test_nested_fractional_crop_keeps_mapping_and_filter_modes():
    c = Canvas(197, 163)
    c.gradient((0, 0), (197, 56), "#280400", "#caff93")
    v = c.view((7, 13, 192, 159), size=(31, 42))
    a = v.crop((1, 2, 30, 18), size=(29, 16))
    b = a.crop((1, 2, 26, 13), size=(100, 44))
    x, y = b.to_canvas(43.5, 27)
    assert (x, y) == pytest.approx(v.to_canvas(2 + 43.5 / 4, 4 + 27 / 4))
    assert b.to_local(x, y) == pytest.approx((43.5, 27))
    assert b.sample(43.5, 27) == c.sample(x, y)
    assert b.sample(43.5, 27, filtered=True) == b.image().getpixel((43, 27))
    assert v.sample(0, 0, filtered=True) != v.sample(0, 0)
    b.image().putpixel((43, 27), (0, 0, 0, 0))
    assert b.sample(43, 27, filtered=True)[3] == 255
    b.stroke([(43.5, 27)], "magenta", 10)
    assert c.sample(x, y) == (255, 0, 255, 255)
    with pytest.raises(ValueError):
        v.sample(31, 2)
    with pytest.raises(ValueError):
        c.view(size=-1)
