import numpy as np
import pytest
from impasto import Canvas
from impasto.bridge import Workspace


def test_multiple_pins_mask_and_history(tmp_path):
    c = Canvas(160, 120)
    grid = np.zeros((3, 4, 2))
    grid[1, 1] = (0, -8)
    grid[1, 2] = (0, 8)
    stroke = c.stroke([(0, 60, 0.2, 0), (159, 60, 0.95, 1)], "blue", 6)
    poly = [(0, 60), (160, 60), (160, 105), (0, 105)]
    with c.selection(c.lasso(poly)):
        fill = c.polygon(poly, "red")
    original = c.read()
    c.mesh([stroke, fill], (20, 20, 140, 100), grid)
    pts = c.inspect(stroke)["points"]
    assert np.allclose(pts[np.argmin(abs(pts[:, 0] - 60)), :2], (60, 52))
    assert np.allclose(pts[np.argmin(abs(pts[:, 0] - 100)), :2], (100, 68))
    assert np.all(np.diff(pts[:, 3]) >= 0)
    assert c.sample(60, 55)[0] == 255 and c.sample(100, 60)[3] == 0
    path = tmp_path / "mesh.impasto"
    c.save(path)
    d = Canvas.open(path)
    np.testing.assert_array_equal(d.read(), c.read())
    d.undo()
    np.testing.assert_array_equal(d.read(), original)


def test_mesh_bounds_and_atomicity():
    c = Canvas(90, 90)
    dot = c.stroke([(45, 45)])
    grad = c.fill("red")
    base = c.version
    g = np.zeros((3, 3, 2))
    for i, j, d in [(0, 0, 1), (1, 1, 50), (1, 1, float("nan"))]:
        g.fill(0)
        g[i, j] = d
        with pytest.raises(ValueError):
            c.mesh(dot, (0, 0, 90, 90), g)
    g[1, 1] = [3, 1]
    with pytest.raises(TypeError):
        c.mesh([dot, grad], (0, 0, 90, 90), g)
    assert c.version == base
    c.mesh(dot, (0, 0, 90, 90), g)
    np.testing.assert_equal(c.inspect(dot)["points"][0, :2], (48, 46))


def test_review_and_move_across_layers(tmp_path):
    c = Canvas(100, 100)
    c.fill("white")
    c.layer("A")
    dot = c.stroke([(30, 30)], "red")
    c.layer("B")
    shine = c.stroke([(29, 29)], "yellow", 4)
    before = c.version
    strip = c.review_layer("A", box=(0, 0, 60, 60))
    assert strip.size == (188, 60)
    assert strip.getpixel((94, 30)) == (255, 0, 0, 255)
    assert strip.getpixel((160, 30)) == (255, 255, 255, 255)
    assert strip.getpixel((157, 29)) == (255, 255, 0, 255)
    assert c.version == before
    c.transform_layer("A", ids=[shine, dot], translate=(20, 10))
    assert c.sample(49, 39)[:3] == (255, 255, 0)
    assert c.undo() == before
    c.layer("A")
    with pytest.raises(ValueError, match="ambiguous"):
        c.transform_layer("A", translate=(1, 2))
    f = tmp_path / "p.impasto"
    c.save(f)
    ws = Workspace(tmp_path)
    ws.apply(f.name, c.version, [{"op": "transform_layer", "layer": "B", "translate": [20, 10]}])
    assert ws.open(f.name).sample(49, 39)[:3] == (255, 255, 0)
