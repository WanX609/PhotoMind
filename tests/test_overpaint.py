"""The generator may change, persisted strokes and edits must not."""

import numpy as np
import pytest
from impasto import Canvas, reference
from impasto.bridge import Workspace


def painting():
    c = Canvas(144, 96)
    with c.edit("Block in"):
        c.gradient((20, 0), (20, 96), "#31566d", "#faad68")
        c.ellipse(69, 46, 29, 32, "#962b44")
        c.stroke([(19, 2), (19, 93)], "white", 2)
    return c


def test_overpaint_history_and_replay(tmp_path):
    c = painting()
    source = c.read()
    base = c.version
    ids = c.overpaint(sizes=[16, 7, 3], budget=220, seed=3)
    assert 100 < len(ids) <= 220
    assert [op["id"] for op in c.operations(c.active)] == ids
    assert all(op["kind"] == "stroke" for op in c.operations(c.active))
    assert c.layers()[-1]["name"] == "Overpaint"
    final = c.read()
    assert not np.array_equal(final, source)
    assert c.undo() == base
    np.testing.assert_array_equal(c.read(), source)
    c.redo()
    c.save(tmp_path / "a.impasto")
    d = Canvas.open(tmp_path / "a.impasto", parallel=False)
    np.testing.assert_array_equal(d.read(), final)
    d.update(ids[-1], color="lime", size=24)
    assert not np.array_equal(d.read(), final)
    d.undo()
    np.testing.assert_array_equal(d.read(), final)
    d.delete(ids)
    np.testing.assert_array_equal(d.read(), source)


def test_overpaint_deterministic_and_protects_high_contrast_lines():
    images = []
    for protect, seed in [(0, 9), (1, 9), (0, 9), (0, 7)]:
        c = painting()
        before = c.read()
        c.overpaint(sizes=[23, 8], protect=protect, seed=seed)
        images.append(c.read())
    np.testing.assert_array_equal(images[0], images[2])
    assert not np.array_equal(images[0], images[3])
    line = np.s_[2:93, 18:20]
    np.testing.assert_array_equal(images[1][line], before[line])
    assert not np.array_equal(images[0][line], before[line])


@pytest.mark.parametrize("new", [True, False])
def test_source_selection_box_and_nested_edit(new):
    c = painting()
    start = c.version
    with c.edit("Local"):
        source = c.layer("source")
        c.ellipse(63, 46, 45, 31, "#f01020")
        gate = c.read(layer=source)[:, :, 3] > 0
        destination = None if new else c.layer("Target")
        with c.selection((0, 25, 91, 83)):
            ids = c.overpaint(
                source="source",
                layer=destination,
                budget=72,
                box=(55, 0, 144, 84),
                sizes=(9, 4),
                variation=0,
                brush="round",
            )
            assert ids
            red = c.read(layer=c.active)
            c.layer("check")
            c.fill("blue")
            assert c.sample(10, 15, layer=c.active)[3] == 0
            assert c.sample(10, 28, layer=c.active)[3] == 255
    y, x = np.ogrid[:96, :144]
    allowed = gate & (x >= 55) & (x < 91) & (y >= 25)
    assert not red[~allowed].any()
    assert red[allowed, 3].max() > 100
    assert red[allowed, 1].max() < 30
    assert c.undo() == start


def test_empty_sparse_and_small():
    c = Canvas(96, 48)
    v = c.version
    assert c.overpaint() == [] and c.version == v
    c.fill("blue")
    with c.selection((17, 23, 18, 24)):
        assert c.overpaint(budget=1, sizes=[3])
    assert c.sample(17, 23, layer=c.active)[3] > 0
    assert np.count_nonzero(c.read(layer=c.active)[:, :, 3]) == 1
    c = Canvas(1, 1)
    c.fill("red")
    assert len(c.overpaint(sizes=[1])) == 1


def test_repeated_passes_remain_addressable_by_name():
    c = painting()
    c.overpaint(budget=12)
    first = c.active
    c.overpaint(budget=12)
    assert c.layer_id("Overpaint") == first
    assert c.layer_id("Overpaint 2") == c.active


@pytest.mark.parametrize(
    "kwargs",
    [
        {"seed": -1},
        {"budget": 0},
        {"budget": True},
        {"budget": 100001},
        {"sizes": [9, 10]},
        {"sizes": [3, 3]},
        {"sizes": [float("nan")]},
        {"sizes": []},
        {"sizes": [0]},
        {"box": (0, 0, 1100, 99)},
        {"protect": 1.1},
        {"direction": float("inf")},
        {"variation": -1},
        {"source": 2},
        {"layer": "absent"},
        {"brush": "unavailable"},
    ],
)
def test_rejects_invalid_arguments_without_modifying_state(kwargs):
    c = painting()
    v = c.version
    with pytest.raises((ValueError, TypeError, KeyError)):
        c.overpaint(**kwargs)
    assert c.version == v and len(c.layers()) == 1


def test_action_compact_ids_and_tag(tmp_path):
    ws = Workspace(tmp_path)
    c = painting()
    c.save(tmp_path / "art.impasto")
    assert reference("overpaint")["overpaint"]["action"]
    result = ws.apply(
        "art.impasto",
        c.version,
        [
            {"op": "overpaint", "as": "work", "sizes": [11, 4], "budget": 100},
            {"op": "tag", "name": "Accents", "ids": "$work"},
        ],
    )
    ids = ws.open("art.impasto").tags()["Accents"]
    assert result["refs"]["work"] == {"count": len(ids), "first": ids[0], "last": ids[-1]}
