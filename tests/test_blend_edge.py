import numpy as np
import pytest
from impasto import Canvas
from impasto.bridge import Workspace


def test_mix_only_samples_current_layer_and_clips(tmp_path):
    c = Canvas(120, 120)
    c.fill("red")
    c.polygon([(60, 0), (120, 0), (120, 120), (60, 120)], "blue")
    before = c.read()
    c.layer("clear")
    line = "M60 5 L60 115"
    c.blend_edge(line)
    np.testing.assert_array_equal(before, c.read())
    c.undo()
    c.undo()
    with c.selection((0, 0, 120, 60)):
        ids = c.blend_edge(line)
    assert len(ids) == 23
    pixels = c.read()
    np.testing.assert_array_equal(before[60:], pixels[60:])
    r, g, b, a = c.sample(60, 40)
    assert r > 0 and b > 0 and g == 0 and a == 255
    c.save(tmp_path / "mix.impasto")
    d = Canvas.open(tmp_path / "mix.impasto")
    np.testing.assert_array_equal(d.read(), pixels)
    d.delete(ids)
    np.testing.assert_array_equal(d.read(), before)


def test_filter_mask_and_later_marks_preserved(tmp_path):
    c = Canvas(50, 50)
    c.fill("red")
    with c.selection((0, 0, 25, 50)):
        f = c.filter("saturation", 0)
    top = c.stroke([(10, 10)], "blue")
    before = c.read()
    c.tune(f, 0.5)
    assert c.sample(10, 10) == (0, 0, 255, 255)
    assert c.sample(10, 30)[0] > before[30, 10, 0]
    np.testing.assert_array_equal(c.read()[:, 25:], before[:, 25:])
    with pytest.raises(TypeError):
        c.tune([f, top], 2)
    with pytest.raises(ValueError):
        c.tune(f, -1)
    c.save(tmp_path / "t.impasto")
    d = Canvas.open(tmp_path / "t.impasto")
    np.testing.assert_array_equal(d.read(), c.read())
    d.undo()
    np.testing.assert_array_equal(d.read(), before)


def test_bridge_blend_and_tune(tmp_path):
    ws = Workspace(tmp_path)
    p = "t.impasto"
    base = ws.create(p, 100, 100)["revision"]
    ws.apply(
        p,
        base,
        [
            {"op": "fill", "color": "red"},
            {"op": "blend_edge", "path": "M5 5 L45 5"},
            {"op": "filter", "kind": "saturation", "amount": 0.4, "as": "tone"},
            {"op": "tune", "ids": "$tone", "amount": 0},
        ],
    )
    assert len(set(ws.open(p).sample(5, 5)[:3])) == 1
