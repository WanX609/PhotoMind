import numpy as np
import pytest
from impasto import Canvas, ConflictError, geometry
from impasto.bridge import Workspace

OUTLINE = [(12.5, 8), (108, 14), (80, 45), (104, 97), (30, 97)]


def test_one_contour_drives_both_strokes_and_lasso():
    pts = geometry.path("M0,0 Q10 20 20 0 L30 0 40 0 C50 0 50 30 60 30Z", steps=2)
    np.testing.assert_allclose(
        pts, [(0, 0), (10, 10), (20, 0), (30, 0), (40, 0), (50, 15), (60, 30), (0, 0)]
    )
    assert geometry.path("M.5 -1e2 4.5 2") == [(0.5, -100), (4.5, 2)]
    c = Canvas(72, 45)
    assert c.lasso(pts).any()
    assert c.stroke(pts)
    assert c.brush_fill(pts, "#123456")
    for bad in ("", "m1 2", "M1 2 C3 4", "M1 2 M3 4", "M1 2Z3 4", "M.5 1e900", "M1 2Q1 ? 2 3"):
        with pytest.raises(ValueError):
            geometry.path(bad)
    with pytest.raises(ValueError):
        geometry.path("M1 1 L1 2 Q1 1 2 3", steps=99999)


@pytest.mark.parametrize(
    "data,reason",
    [
        ("M107 61 C92 74 78 47 63 61 S38 65 30 61", "unsupported command 'S'"),
        ("M135 15 L119 58 M109 25 L149 38", "second M.*separate path"),
        ("M0 0 L3", "coordinate pair"),
        ("M0 0 L3 ?", "invalid path coordinate"),
    ],
)
def test_path_reports_the_failing_token(data, reason):
    with pytest.raises(ValueError, match=reason):
        geometry.path(data)


def test_lasso_matches_native_edges_and_composes():
    c = Canvas(128, 110)
    start = c.version
    m = c.lasso(OUTLINE)
    assert m.dtype == np.uint8 and not m.flags.writeable and c.version == start
    c.polygon(OUTLINE, "white")
    np.testing.assert_array_equal(m, c.read()[:, :, 3])
    assert np.any((m > 0) & (m < 255))
    feather = c.lasso(OUTLINE, feather=4)
    assert np.any((m == 0) & (feather > 0))
    c.undo()
    with c.selection(m), c.selection((0, 0, 64, 110)):
        c.fill("red")
    np.testing.assert_array_equal(c.read()[:, :64, 3], m[:, :64])
    assert not c.read()[:, 64:].any()


@pytest.mark.parametrize("direction,bend", [(0, 0), (90, -17), (38, 12)])
def test_editable_fill(direction, bend, tmp_path):
    c = Canvas(128, 110)
    start = c.version
    kwargs = {
        "brush": "oil",
        "size": 16,
        "direction": direction,
        "bend": bend,
        "seed": 7,
        "end_color": "red",
    }
    ids = c.brush_fill(OUTLINE, "blue", **kwargs)
    assert 5 < len(ids) < 50
    items = c.operations(details=True)
    assert [m["id"] for m in items] == ids
    assert all(m["kind"] == "stroke" and m["has_selection"] for m in items)
    assert items[0]["color"] == (0, 0, 255, 255)
    assert items[-1]["color"] == (255, 0, 0, 255)
    pixels = c.read()
    assert pixels.any() and not pixels[c.lasso(OUTLINE) == 0].any()
    path = tmp_path / "rows.impasto"
    c.save(path)
    saved = Canvas.open(path)
    np.testing.assert_array_equal(saved.read(), pixels)
    assert saved.undo() == start
    saved.redo()
    saved.update(ids[len(ids) // 2], color="white")
    assert not np.array_equal(saved.read(), pixels)
    c.undo()
    c.brush_fill(OUTLINE, "blue", **kwargs)
    np.testing.assert_array_equal(c.read(), pixels)


def test_selection_batch_retry_and_invalid_inputs():
    c = Canvas(128, 110)
    with c.selection((64, 0, 128, 110)):
        for _ in range(2):
            with c.batch("folds", request_id="one"):
                c.brush_fill(OUTLINE, "gold", pitch=4)
    assert len(c.batches()) == 1
    assert not c.read()[:, :64].any()
    head = c.version
    with pytest.raises(ConflictError), c.batch("folds", request_id="one"):
        c.brush_fill(OUTLINE, "green")
    for option in (
        {"feather": -1},
        {"pitch": 0},
        {"size": 0},
        {"bend": float("nan")},
        {"direction": float("inf")},
        {"brush": "unknown"},
    ):
        with pytest.raises(ValueError):
            c.brush_fill(OUTLINE, "red", **option)
    assert c.brush_fill([(-10, 0), (-11, 1), (-7, 5)], "blue") == []
    assert c.version == head
    c.stroke([(5, 5)], "lime")
    assert c.sample(5, 5)[1] == 255


@pytest.mark.parametrize("path", [OUTLINE, "M12.5 8 L108 14 80 45 104 97 30 97 Z"])
def test_bridge_reuses_fill_ids_and_preview_frame(tmp_path, path):
    ws = Workspace(tmp_path)
    project = "a.impasto"
    base = ws.create(project, 256, 220)["revision"]
    frame = ws.preview(project, size=128)[0]["frame"]
    actions = [
        {
            "op": "brush_fill",
            "path": path,
            "size": 22,
            "color": "gold",
            "frame": frame,
            "as": "marks",
        },
        {"op": "tag", "name": "shade", "ids": "$marks"},
    ]
    ws.apply(project, base, actions)
    c = ws.open(project)
    assert len(c.tags()["shade"]) == len(c.operations()) > 5
    assert c.sample(106, 99)[3] and not c.sample(15, 45)[3]
