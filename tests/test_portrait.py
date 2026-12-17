import json

import numpy as np
import pytest
from impasto import Brush, Canvas, reference
from impasto.bridge import Workspace


def test_pigment_is_opt_in_roundtrips_and_darkens_wet_mix(tmp_path):
    assert "pigment" not in json.loads(Brush().settings())
    assert Brush.unpack(Brush.preset("gouache").pack()) == Brush.preset("gouache")
    with pytest.raises(ValueError):
        Brush(pigment=1.01)

    def paint(pigment, wet):
        c = Canvas(32, 32)
        c.fill("blue")
        c.stroke([(16, 16)], "red", 18, wet=wet, pigment=pigment)
        return c

    c = paint(1, 0.5)
    assert c.sample(16, 16) == (137, 0, 137, 255)
    assert paint(0, 0.5).sample(16, 16) == (188, 0, 188, 255)
    for wet in (0, 1):
        np.testing.assert_array_equal(paint(0, wet).read(), paint(1, wet).read())
    path = tmp_path / "mix.impasto"
    c.save(path)
    np.testing.assert_array_equal(c.read(), Canvas.open(path).read())


def test_ribbon_tapers_is_constrained_and_revisable(tmp_path):
    c = Canvas(120, 100)
    layer = c.layer("lock")
    base = c.ellipse(60, 50, 36, 32, "navy")
    active = c.layer("top")
    original = c.read()
    ids = c.ribbon(
        "M0 60 Q60 5 120 60", [0, 24, 0], ["red", "white", "blue"], count=7, inside=base, seed=772
    )
    assert c.active == active and len(ids) == 7
    assert all(c.inspect(k)["layer"] == layer for k in ids)
    assert c.inspect(ids[0])["color"] == (255, 0, 0, 255)
    points = c.inspect(ids[3])["points"]
    assert points[0, 2] == points[-1, 2] == 0 and points[:, 2].max() > 0.8
    mask = c.silhouette(layer, only=base)
    np.testing.assert_array_equal(original[mask == 0], c.read()[mask == 0])
    assert np.any(c.read() != original)
    p = tmp_path / "lock.impasto"
    c.save(p)
    d = Canvas.open(p)
    np.testing.assert_array_equal(c.read(), d.read())
    d.update(ids[2], color="gold")
    assert d.review_changes()[0]["count"] > 0
    d.undo()
    np.testing.assert_array_equal(c.read(), d.read())


def test_ribbon_batch_and_determinism(tmp_path):
    ws = Workspace(tmp_path)
    path = "bundle.impasto"
    rev = ws.create(path, 120, 100)["revision"]
    actions = [
        {"op": "ellipse", "cx": 60, "cy": 50, "rx": 41, "ry": 40, "color": "white", "as": "base"},
        {
            "op": "ribbon",
            "path": "M5 10 Q55 70 117 80",
            "width": 19,
            "colors": "navy",
            "inside": "$base",
            "as": "ink",
            "seed": 23,
        },
    ]
    one = ws.apply(path, rev, actions, batch={"request_id": "fold"})
    two = ws.apply(path, rev, actions, batch={"request_id": "fold"})
    assert one["refs"] == two["refs"] and len(one["refs"]["ink"]) == 9
    assert ws.open(path).review_changes()[0]["count"] > 0


@pytest.mark.parametrize("width", [[], [0, 0], [1, -1], [1, float("nan")], [5000]])
def test_bad_ribbon_keeps_history(width):
    c = Canvas(50, 60)
    v = c.version
    with pytest.raises(ValueError):
        c.ribbon([(0, 0), (50, 50)], width, ["red", "green"])
    assert c.version == v


def test_automatic_comparison_uses_parent_not_last_inserted_revision():
    c = Canvas(50, 50)
    with pytest.raises(ValueError, match="previous"):
        c.review_changes()
    v = c.version
    c.fill("red")
    first = c.version
    c.undo()
    with c.edit("detail"):
        c.ellipse(25, 25, 5, 5, "blue")
        assert 0 < c.review_changes()[0]["count"] < 200
    assert c.review_changes()[0]["before"] == v
    assert c.review_changes(after=first)[0]["count"] == 2500


def test_inside_switches_and_restores_active_and_feathers_inward():
    c = Canvas(100, 100)
    src = c.layer("shape")
    key = c.polygon([(20, 20), (80, 20), (80, 80), (20, 80)], "#11223366")
    top = c.layer("light")
    before = c.version
    with c.selection((0, 0, 65, 100)), c.inside(key, layer="light", feather=4):
        assert c.active == top
        c.fill("white")
    assert c.sample(19, 50, layer=top)[3] == 0
    assert 0 < c.sample(20, 50, layer=top)[3] < 102
    assert c.sample(50, 50, layer=top)[3] == 102
    assert c.sample(66, 50, layer=top)[3] == 0
    assert c.undo() == before
    with pytest.raises(RuntimeError), c.inside("shape"):
        assert c.active == src
        c.fill("red")
        raise RuntimeError("cancel")
    assert c.version == before and c.active == top
    with c.inside("shape"):
        c.stroke([(50, 50)], "red", 50)
    assert c.active == top
    c.fill("green")
    assert c.sample(1, 1, layer=top)[3] == 255


def test_reference_topics_are_small_and_bound_to_real_methods():
    result = reference("stroke", "gouache", "ribbon", "inside")
    assert result["stroke"]["action"] and not result["inside"]["action"]
    assert result["gouache"]["brush"]["pigment"] == Brush.preset("gouache").pigment
    assert "count=9" in result["ribbon"]["signature"]
    assert len(json.dumps(result)) < len(json.dumps(reference()))
    with pytest.raises(ValueError):
        reference("_node")
    with pytest.raises(ValueError):
        reference("missing")


def test_recent_versions_ignore_target_and_tag_changes_without_losing_history(tmp_path):
    c = Canvas(30, 40)
    c.configure(name="back")
    c.layer("front")
    empty = c.version
    ink = c.fill("red")
    c.activate("back")
    c.tag("red", ink)
    c.activate("front")
    current = c.version
    assert c.recent_versions(2) == [empty, current]
    assert c.review_changes()[0]["count"] == 1200
    with c.edit("accent"):
        c.stroke([(14, 14)], "blue", 12)
        assert c.review_versions().size == (98, 40)
    last = c.version
    c.undo()
    c.fill("green")
    assert last not in c.recent_versions(10)
    path = tmp_path / "recent.impasto"
    c.save(path)
    saved = Canvas.open(path)
    assert saved.history() == c.history()
    assert saved.recent_versions() == [empty, current, c.version]
    report, _ = Workspace(tmp_path).review(path.name)
    assert [p["frame"]["revision"] for p in report["panels"]] == saved.recent_versions()
    assert saved.undo() == current
    saved.undo()
    assert saved.active == saved.layer_id("back")
