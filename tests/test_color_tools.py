import json

import numpy as np
import pytest
from impasto import Brush, Canvas, ConflictError


def test_tint_preserves_each_source_value_and_alpha_across_layers(tmp_path):
    c = Canvas(180, 110)
    with c.edit("red copper"):
        a = c.stroke(
            [(10, 42), (32, 55)], "#ba1616d1", 19, secondary="pink", seed=11, brush="filbert"
        )
        b = c.ellipse(50, 55, 22, 30, "#fd79453a")
        c.layer("glaze")
        g = c.gradient((0, 0), (155, 86), "#5d260ddc", "#fff7d4aa")
        h = c.shade((10, 10), (97, 45), ["#c31d53a6", "#fcb0a7c2", "white"], smooth=True)
        c.tag("can", [a, b, g, h])
    before = c.version
    pts = c.inspect(a)["points"].copy()
    old = c.read()
    initial = c.inspect(a)["color"]
    old_secondary = c.inspect(a)["brush"].secondary

    def value(x):
        return 299 * x[0] + 587 * x[1] + 114 * x[2]

    c.tint(c.tags()["can"], "#0caaaa")
    color = c.inspect(a)["color"]
    assert abs(value(color) - value(initial)) <= 500
    assert color[3] == initial[3] and color[1] > color[0]
    tip = c.inspect(a)["brush"]
    assert (
        tip.secondary != old_secondary and abs(value(tip.secondary) - value(old_secondary)) <= 500
    )
    assert c.inspect(h)["smooth"] and c.inspect(h)["stops"][2][1] == (255, 255, 255, 255)
    assert c.inspect(g)["kind"] == "gradient"
    np.testing.assert_array_equal(c.inspect(a)["points"], pts)
    np.testing.assert_array_equal(c.read()[:, :, 3], old[:, :, 3])
    assert c.tags()["can"] == (a, b, g, h)
    p = tmp_path / "tone.impasto"
    c.save(p)
    d = Canvas.open(p)
    np.testing.assert_array_equal(d.read(), c.read())
    d.restore_marks([a, b, g, h], before)
    np.testing.assert_array_equal(d.read(), old)


def test_tint_bounds_failure_and_batch_guard():
    c = Canvas(22, 20)
    with c.batch("paint") as batch:
        a = c.ellipse(5, 5, 3, 4, "#ff4433")
    raster = c.write(np.zeros((3, 3, 4), dtype="u1"))
    old = c.version
    with pytest.raises(TypeError):
        c.tint([a, raster], "orange")
    for args in ({"amount": 1.2}, {"amount": True}, {"amount": float("nan")}):
        with pytest.raises(ValueError):
            c.tint(a, "red", **args)
    with pytest.raises(ValueError):
        c.tint(a, "#ffff0022")
    assert old == c.version
    for target in ("black", "white", "gray"):
        d = c.draft()
        d.tint(a, target)
        r, g, b, _ = d.inspect(a)["color"]
        assert r == g == b
    c.tint(a, "navy", amount=0.5)
    with pytest.raises(ConflictError), c.batch("paint", replace=batch.id):
        pass


def test_palette_exact_sampling_history_and_no_canvas_writes():
    c = Canvas(120, 60)
    assert c.palette() == []
    layer = c.active
    with c.selection((0, 0, 80, 60)):
        c.fill("#ca291b30")
    v = c.version
    c.layer("green")
    with c.selection((82, 0, 120, 60)):
        c.fill("#118229")
    now = c.version
    assert c.palette() == ["#118229", "#ca291b"]
    assert c.palette(count=1) == ["#118229"]
    assert (
        c.palette((0, 0, 51, 50)) == c.palette(revision=v) == c.palette(layer=layer) == ["#ca291b"]
    )
    assert c.palette((80, 0, 82, 60)) == []
    assert c.version == now
    with pytest.raises(ValueError):
        c.palette(count=0)


@pytest.mark.parametrize(("name", "key"), [("ridged_oil", "relief"), ("watercolor", "wicking")])
def test_brush_detail_replay_caps_and_tiling(name, key, tmp_path):
    base = Brush.preset(name)
    tip = base.with_settings(opacity=0.67, wet=0)
    assert Brush.unpack(tip.pack()) == tip
    assert key not in json.loads(Brush().settings())
    assert json.loads(tip.pack())["version"] == 3
    with pytest.raises(ValueError):
        tip.with_settings(**{key: 1.1})
    path = [(22, 40, 0.87), (93, 52, 1), (145, 69, 0.78), (175, 48, 0.62)]
    c = Canvas(210, 120, tile_size=16)
    s = c.stroke(path, "#c44436", 48, brush=tip, seed=7)
    data = c.read()
    assert data[:, :, 3].max() <= round(255 * tip.opacity)
    p = tmp_path / "paint.impasto"
    c.save(p)
    np.testing.assert_array_equal(Canvas.open(p).read(), data)
    d = Canvas(210, 120, tile_size=128)
    d.stroke(path, "#c44436", 48, brush=tip, seed=7)
    np.testing.assert_array_equal(d.read(), data)
    c.update(s, **{key: 0})
    assert np.count_nonzero(data != c.read()) > 300
    assert len(c.operations()) == 1
    if name == "ridged_oil":
        np.testing.assert_array_equal(c.read()[:, :, 3], data[:, :, 3])
    c.undo()
    np.testing.assert_array_equal(c.read(), data)


def test_brush_detail_settings_require_a_compatible_shape():
    with pytest.raises(ValueError):
        Brush(relief=0.8)
    with pytest.raises(ValueError):
        Brush(shape="fiber", wicking=1)
