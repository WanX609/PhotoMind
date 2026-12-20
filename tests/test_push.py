import numpy as np
import pytest
from impasto import Canvas
from impasto.bridge import Workspace


def test_local_deform_sparse_stroke_preserves_dynamics_and_history(tmp_path):
    c = Canvas(200, 100)
    line = c.stroke([(5, 50, 0.2, 0), (195, 50, 1, 2)], "red", 6)
    outside = c.stroke([(0, 10), (180, 10)], "blue", 10)
    original = c.read()
    other = c.inspect(outside)["points"]
    c.push([line, outside], (100, 50), (0, 16), 40)
    pts = c.inspect(line)["points"]
    np.testing.assert_allclose(pts[len(pts) // 2, :4], (100, 66, 0.6, 1), atol=1e-5)
    np.testing.assert_array_equal(c.inspect(outside)["points"], other)
    assert c.sample(100, 66)[3] and not c.sample(100, 50)[3]
    c.save(tmp_path / "p.impasto")
    d = Canvas.open(tmp_path / "p.impasto")
    np.testing.assert_array_equal(d.read(), c.read())
    d.undo()
    np.testing.assert_array_equal(d.read(), original)


def test_push_closing_edge_and_saved_selection():
    c = Canvas(180, 150)
    boundary = [(50, 20), (140, 20), (140, 125), (50, 125)]
    with c.selection(c.lasso(boundary)):
        mark = c.polygon(boundary, "red")
        fill = c.brush_fill(boundary, "green", size=10, pitch=3, brush="round")
    c.push([mark, *fill], (50, 70), (-15, 0), 35)
    assert c.sample(38, 70)[1] > 100 and not c.sample(32, 70)[3]
    assert c.snapshot(only=[mark]).sample(38, 70)[3] == 255
    assert not c.sample(38, 30)[3]
    assert c.sample(139, 70)[3] == 255


def test_atomic_invalid_push():
    c = Canvas(100, 100)
    line = c.stroke([(5, 5)])
    grad = c.fill("white")
    head = c.version
    with pytest.raises(TypeError):
        c.push([line, grad], (5, 5), (2, 0), 10)
    for radius in [0, 2, 1e9, float("nan")]:
        with pytest.raises(ValueError):
            c.push(line, (5, 5), (2, 0), radius)
    assert head == c.version


def test_push_alias_and_mask_touching_border(tmp_path):
    ws = Workspace(tmp_path)
    p = "v.impasto"
    rev = ws.create(p, 100, 100)["revision"]
    ws.apply(
        p,
        rev,
        [
            {
                "op": "brush_fill",
                "path": "M0 0 L50 0 50 50 0 50Z",
                "color": "red",
                "brush": "round",
                "as": "base",
            },
            {"op": "push", "ids": "$base", "center": [0, 20], "delta": [8, 0], "radius": 20},
        ],
    )
    d = ws.open(p)
    assert not d.sample(1, 20)[3] and d.sample(10, 20)[3]
