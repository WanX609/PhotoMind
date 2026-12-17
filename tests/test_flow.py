import numpy as np
import pytest
from impasto import Canvas, ConflictError, geometry
from impasto.bridge import Workspace

A = "M20 20 Q0 60 20 100"
B = "M75 20 Q120 60 75 100"
PALETTE = ["#153050", "#afdcff", "#295381"]


def test_agent_mixed_pressure_and_decimal_alpha():
    c = Canvas(60, 60)
    m = c.stroke([(5, 5, 0.9), (9, 7, 0.6), (11, 8)], "rgba(214,186,104,0.30)")
    np.testing.assert_allclose(c.inspect(m)["points"][:, 2], [0.9, 0.6, 1])
    assert c.inspect(m)["color"] == (214, 186, 104, 77)
    assert c.inspect(c.fill("rgba(1,2,3,1)"))["args"][2][-1] == 1
    assert c.inspect(c.fill("rgba(1,2,3,1.0)"))["args"][2][-1] == 255
    with pytest.raises(ValueError):
        c.fill("rgba(1,2,3,1.1)")
    with pytest.raises(ValueError):
        c.stroke([(2, 3), (5, 4, 0.7, 1.0)])


def test_two_rails_preserve_shape_and_editability(tmp_path):
    c = Canvas(120, 120)
    base = c.version
    ids = c.flow_fill(A, B, PALETTE, 12, brush="oil", pitch=3, seed=88)
    assert len(ids) == 30
    first, last = [c.inspect(i)["points"] for i in (ids[0], ids[-1])]
    assert first[8, 0] < first[0, 0] and last[8, 0] > last[0, 0]
    assert c.inspect(ids[15])["color"][0] > c.inspect(ids[0])["color"][0]
    mask = c.lasso(geometry.path(A) + geometry.path(B)[::-1])
    im = c.read()
    assert im.any() and not im[mask == 0].any()
    c.save(tmp_path / "band.impasto")
    d = Canvas.open(tmp_path / "band.impasto")
    np.testing.assert_array_equal(d.read(), im)
    assert d.undo() == base
    d.redo()
    d.update(ids[15], color="red", size=20)
    assert np.any(d.read() != im)


def test_flow_clips_and_accepts_uneven_knots():
    c = Canvas(120, 120)
    with c.selection((50, 0, 120, 120)):
        ids = c.flow_fill([(12, 0), (12, 0), (10, 70), (12, 119)], [(90, 0), (90, 119)], ["red"])
    assert ids and c.read()[:, 50:].any() and not c.read()[:, :50].any()
    assert not c.flow_fill("M-8 0 L-7 40", "M-15 0 L-17 40", PALETTE)
    assert len(c.flow_fill(A, B, PALETTE, pitch=500)) == 1


@pytest.mark.parametrize(
    "options",
    [
        {"start": []},
        {"end": "M1 1 L3 3Z"},
        {"colors": []},
        {"colors": "red"},
        {"size": -1},
        {"pitch": 0},
        {"pitch": np.nan},
        {"end": [(1e6, 0), (1e6, 10)]},
    ],
)
def test_bad_rails_are_atomic(options):
    c = Canvas(120, 120)
    base = c.version
    with pytest.raises(ValueError):
        c.flow_fill(**({"start": A, "end": B, "colors": PALETTE} | options))
    assert c.version == base


def test_view_comparison_preserves_guard_and_alignment():
    c = Canvas(120, 120)
    v = c.view(size=77).crop((1, 1, 66, 66), size=150)
    before = v.image()
    v.brush_fill([(5, 8), (100, 10), (90, 120)], "yellow", 12)
    c.stroke([(30, 30)], "red")
    pair = v.compare()
    np.testing.assert_array_equal(pair.crop((0, 0, 150, 150)), before)
    now = v.refresh()
    assert now.box == v.box and now.scale == v.scale
    np.testing.assert_array_equal(pair.crop((150, 0, 300, 150)), now.image())
    assert np.array(now.image()).any()
    with pytest.raises(ConflictError):
        v.stroke([(1, 2)])
    now.stroke([(5, 5)])


def test_flow_in_local_frame_and_named_output(tmp_path):
    ws = Workspace(tmp_path)
    p = "film.impasto"
    rev = ws.create(p, 240, 240)["revision"]
    frame = ws.preview(p, size=120)[0]["frame"]
    ws.apply(
        p,
        rev,
        [
            dict(
                op="flow_fill",
                start=A,
                end=geometry.path(B),
                colors=PALETTE,
                size=15,
                frame=frame,
                **{"as": "rows"},
            ),
            {"op": "tag", "name": "band", "ids": "$rows"},
        ],
    )
    c = ws.open(p)
    assert c.tags()["band"] and c.sample(100, 120)[3] and not c.sample(50, 30)[3]
