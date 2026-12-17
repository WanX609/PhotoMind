import numpy as np
import pytest
from impasto import Canvas
from impasto.bridge import Workspace


def test_radial_stops_are_linear_premultiplied_and_elliptical():
    doc = Canvas(61, 51)
    glow = doc.shade(
        (30.5, 25.5),
        (50.5, 25.5),
        [(0, "#ffff00"), (0.5, "#ff0000"), (1, "#0000ff00")],
        radial=True,
        aspect=0.5,
    )
    assert doc.sample(30, 25) == (255, 255, 0, 255)
    assert doc.sample(35, 25) == (255, 188, 0, 255)
    assert doc.sample(40, 25) == doc.sample(30, 30) == (255, 0, 0, 255)
    assert doc.sample(45, 25) == (255, 0, 0, 128)
    assert doc.sample(30, 35) == (0, 0, 0, 0)
    doc.transform(glow, angle=90, origin=(30.5, 25.5))
    assert doc.sample(30, 35) == (255, 0, 0, 255)


def test_recolor_mask_and_replay(tmp_path):
    c = Canvas(147, 84, tile_size=16)
    k = c.layer("silk")
    f = c.ellipse(37, 30, 17, 18, "red")
    active = c.layer("lights")
    with c.selection((0, 0, 38, 84)):
        g = c.shade((0, 0), (0, 80), ["blue", "green", "ivory"], inside=f, grain=0.34, seed=27)
    assert c.inspect(g)["layer"] == k and c.active == active
    assert c.sample(41, 30) == (255, 0, 0, 255)
    assert not c.sample(5, 3)[3]
    v = c.version
    before = c.read()
    c.tag("shine", g)
    c.recolor(g, ["#487455", "#85ccee"])
    assert c.inspect(g)["grain"] == 0.34 and c.tags()["shine"] == (g,)
    assert np.array_equal(before[:, 38:], c.read()[:, 38:])
    assert np.any(before != c.read())
    assert c.review_versions([v, None, v], box=(0, 0, 60, 40)).size == (188, 40)
    c.activate("silk")
    m = c.stroke([(30, 25), (41, 34)], "brown", 3)
    c.read()
    c.update(m, color="blue")
    incremental = c.read()
    p = tmp_path / "partial.impasto"
    c.save(p)
    d = Canvas.open(p)
    np.testing.assert_array_equal(incremental, d.read())
    np.testing.assert_array_equal(before, d.read(revision=v))


def test_old_gradients_recolor_and_atomic_failure():
    c = Canvas(16, 16)
    g = c.gradient((0, 0), (0, 15), "red", "blue")
    p = c.ellipse(4, 5, 2, 3, "ivory")
    v = c.version
    with pytest.raises(TypeError):
        c.recolor([g, p], ["red", "green"])
    assert c.version == v and c.inspect(g)["kind"] == "gradient"
    c.recolor(g, ["green", "orange", "blue"])
    assert c.inspect(g)["kind"] == "shade"
    assert c.undo() == v
    c.configure(locked=True)
    with pytest.raises(PermissionError):
        c.recolor(g, ["red", "green"])


@pytest.mark.parametrize(
    "stops",
    [
        [],
        ["green"],
        [(0, "red"), (0.3, "red"), (0.3, "blue"), (1, "green")],
        [(0, "green"), (0.99, "red")],
        [(0, "red"), (float("nan"), "blue"), (1, "green")],
    ],
)
def test_invalid_stops_do_not_commit(stops):
    c = Canvas(15, 20)
    v = c.version
    with pytest.raises(ValueError):
        c.shade((0, 0), (0, 20), stops)
    assert c.version == v


def test_broken_marks_are_editable_and_reproducible():
    a = Canvas(160, 96)
    b = Canvas(160, 96)

    def run(c):
        return c.broken_stroke("M0 30 Q80 90 150 30", "#7fae96", 10, length=15, seed=345)

    ids = run(a)
    assert len(ids) == len(run(b)) > 5
    np.testing.assert_array_equal(a.read(), b.read())
    a.delete(ids[1])
    assert np.any(a.read() != b.read())
    assert a.inspect(ids[2])["kind"] == "stroke"


def test_shade_bridge_alias_and_batch(tmp_path):
    ws = Workspace(tmp_path)
    p = "sample.impasto"
    ws.create(p, 60, 40)
    base = ws.info(p)["revision"]
    actions = [
        dict(op="ellipse", cx=30, cy=20, rx=14, ry=8, color="red", **{"as": "plate"}),
        dict(
            op="shade",
            start=[20, 20],
            end=[40, 20],
            inside="$plate",
            stops=["blue", "white"],
            **{"as": "wash"},
        ),
    ]
    result = ws.apply(p, base, actions, label="first", batch={})
    doc = ws.open(p)
    assert doc.inspect(result["refs"]["wash"])["has_selection"]
    ws.apply(
        p,
        doc.version,
        [{"op": "recolor", "ids": result["refs"]["wash"], "stops": ["red", "green"]}],
    )
    assert ws.open(p).sample(30, 20)[2] == 0


def test_layer_names_follow_revision_and_reject_ambiguity(tmp_path):
    c = Canvas(48, 36)
    c.group("scene")
    sky = c.layer("sky", parent="scene")
    c.layer("boat")
    with c.batch("cloud", layer="sky"):
        mark = c.stroke([(24, 18)], "red", 18, layer="sky")
    assert c.batches("sky")[0]["name"] == "cloud"
    assert c.operations("sky")[0]["id"] == mark
    assert c.probe(24, 18, layer="sky")["tested"][0]["layer"] == sky
    old = c.version
    c.configure("sky", name="night")
    assert c.sample(24, 18, revision=old, layer="sky") == c.sample(24, 18, layer="night")
    np.testing.assert_array_equal(c.read(revision=old, layer="sky"), c.read(layer="night"))
    c.export(tmp_path / "cloud.png", layer="sky", revision=old)
    c.move_layer("night", index=0)
    c.remove_layer("scene")
    c.layer("night")
    with pytest.raises(ValueError, match="ambiguous"):
        c.fill("red", layer="night")
    with pytest.raises(ValueError, match="ambiguous"):
        c.read(layer="night")
