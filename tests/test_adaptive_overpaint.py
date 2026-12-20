import numpy as np
import pytest
from impasto import Canvas
from impasto.bridge import Workspace
from impasto.overpaint import _prioritize


def ground():
    c = Canvas(208, 144)
    c.gradient((0, 0), (0, 140), "#4586aa", "#f8db9d")
    c.ellipse(98, 68, 30, 30, "#fff4bd")
    return c


def test_error_targets_only_residuals_in_priority_order():
    xy = np.array([[i, 0] for i in range(4)])
    wanted = np.full((1, 4, 4), 255, np.uint8)
    painted = wanted.copy()
    painted[0, 1, 3] = 0
    painted[0, 2, 0] = 0
    painted[0, 3, 1] = 0
    support = np.array([[255, 255, 255, 0]])
    np.testing.assert_array_equal(_prioritize(xy, wanted, painted, support, 12), xy[[2, 1]])
    np.testing.assert_array_equal(_prioritize(xy, wanted, painted, support, 64), xy[[2]])


@pytest.mark.parametrize("new_layer", [True, False])
def test_fine_only_inside_focus_and_raw_ids_survive_reload(tmp_path, new_layer):
    c = ground()
    dest = None if new_layer else c.layer("Oil")
    base = c.version
    kwargs = {
        "layer": dest,
        "sizes": [22, 5],
        "seed": 12,
        "box": (9, 7, 200, 137),
        "protect": 0,
        "focus": [79, 51, 144, 114],
        "budget": 600,
    }
    coarse = c.draft()
    with coarse.selection((14, 17, 188, 141)):
        first = coarse.overpaint(**kwargs, threshold=255)
    with c.selection((14, 17, 188, 141)):
        ids = c.overpaint(**kwargs, threshold=0)
    assert 0 < len(first) < len(ids) <= 600
    assert c.history()[-1]["parent"] == base
    diff = (c.read() != coarse.read()).any(axis=2)
    assert diff.any()
    diff[51:114, 79:144] = False
    assert not diff.any()
    dst = tmp_path / "paint.impasto"
    c.save(dst)
    d = Canvas.open(dst)
    np.testing.assert_array_equal(c.read(), d.read())
    assert [o["id"] for o in d.operations(d.active)] == ids
    d.update(ids[-1], color="red")
    assert tuple(d.inspect(ids[-1])["color"][:3]) == (255, 0, 0)
    d.undo()
    assert d.undo() == base


@pytest.mark.parametrize(
    "kw",
    [
        {"threshold": True},
        {"threshold": float("nan")},
        {"threshold": -1},
        {"threshold": 256},
        {"focus": [0, 0, 4, 200]},
    ],
)
def test_invalid_options_no_edit(kw):
    c = ground()
    v = c.version
    with pytest.raises(ValueError):
        c.overpaint(**kw)
    assert c.version == v


def test_empty_focus_intersection_single_pass():
    c = ground()
    v = c.version
    with c.selection((0, 0, 35, 35)):
        assert c.overpaint(sizes=[2], focus=(40, 40, 50, 50)) == []
    assert c.version == v


def test_preview_matches_commit_and_strokes_are_reusable(tmp_path):
    ws = Workspace(tmp_path)
    c = ground()
    c.save(tmp_path / "sun.impasto")
    actions = [
        {"op": "overpaint", "threshold": 9, "focus": [44, 25, 155, 100], "budget": 640, "seed": 17}
    ]
    _, trial = ws.preview_edit("sun.impasto", c.version, actions)
    final = ws.apply("sun.impasto", c.version, actions, box=[0, 0, *c.size])
    assert final["png"] == trial
    assert ws.open("sun.impasto").version == final["revision"]
