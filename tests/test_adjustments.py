import numpy as np
import pytest
from impasto import Canvas
from impasto.bridge import Workspace


def test_stack_scope_live_updates_mask_opacity_history(tmp_path):
    c = Canvas(64, 32)
    c.fill("red")
    detail = c.layer("ink")
    c.stroke([(12, 8)], "blue", 10)
    mask = np.zeros((32, 64), dtype="u1")
    mask[:, :32] = 255
    adj = c.adjustment("desaturate", "saturation", 0, mask=mask)
    assert c.active == detail
    assert c.sample(12, 8) == (29, 29, 29, 255)
    assert c.sample(22, 8) == (76, 76, 76, 255)
    assert c.sample(45, 8) == (255, 0, 0, 255)
    c.configure(adj, opacity=0.5)
    assert 76 < c.sample(22, 8)[0] < 255
    c.configure(adj, opacity=1)
    c.fill("lime")
    assert c.sample(22, 8) == (150, 150, 150, 255)
    c.layer("above")
    c.stroke([(12, 8)], "blue", 10)
    assert c.sample(12, 8) == (0, 0, 255, 255)
    before = c.read()
    c.tune(adj, 1)
    assert c.sample(22, 8) == (0, 255, 0, 255)
    c.save(tmp_path / "a.impasto")
    d = Canvas.open(tmp_path / "a.impasto")
    np.testing.assert_array_equal(d.read(), c.read())
    d.undo()
    np.testing.assert_array_equal(d.read(), before)
    d.configure(adj, visible=False)
    assert d.sample(22, 8) == (0, 255, 0, 255)


def test_group_scope_neighbors_and_export(tmp_path):
    c = Canvas(64, 32)
    c.fill("red")
    g = c.group("inside")
    ink = c.layer("ink", parent=g)
    c.stroke([(10, 12)], "white", 8)
    adj = c.adjustment("haze", "blur", 3, parent=g)
    assert c.sample(50, 12) == (255, 0, 0, 255)
    assert 0 < c.sample(16, 12)[1] < 255
    assert tuple(c.read()[12, 16]) == c.sample(16, 12)
    with pytest.raises(ValueError):
        c.activate(adj)
    with pytest.raises(ValueError):
        c.configure(adj, clip=True)
    with pytest.raises(ValueError):
        c.fill("white", layer=adj)
    c.configure(adj, locked=True)
    with pytest.raises(PermissionError):
        c.tune(adj, 0)
    assert not c.export_info("png", layer=adj)["ready"]
    for fmt in ("psd", "ora"):
        assert not c.export_info(fmt)["ready"]
        assert c.export(tmp_path / ("g." + fmt), policy="merge")["merged_layers"]
    c.remove_layer(ink)
    assert c.active != adj


def test_bridge_adjustment(tmp_path):
    ws = Workspace(tmp_path)
    p = "test.impasto"
    base = ws.create(p, 40, 40)["revision"]
    ws.apply(
        p,
        base,
        [
            {"op": "fill", "color": "red"},
            {"op": "adjustment", "name": "tone", "kind": "saturation", "amount": 0.5, "as": "tone"},
            {"op": "tune", "ids": "$tone", "amount": 0},
        ],
    )
    c = ws.open(p)
    assert c.sample(2, 2) == (76, 76, 76, 255)
    with pytest.raises(ValueError):
        c.remove_layer(c.active)
