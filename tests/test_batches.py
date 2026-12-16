import numpy as np
import pytest
from impasto import Canvas, ConflictError


def test_crown_and_foreground():
    c = Canvas(300, 200)
    c.fill("#457789")
    lower = c.active
    trunk = c.layer("Trunk")
    c.stroke([(120, 175), (144, 50)], "#512512", 21)
    crown = c.layer("Crown")
    rng = np.random.default_rng(704)
    paths = rng.uniform((80, 40), (188, 106), size=(3000, 1, 2))
    with c.batch("Crown", request_id="v1") as b:
        old = c.strokes(paths, "#56844f", 8)
    p = c.stroke([(151, 71)], "yellow", 14)
    q = c.stroke([(119, 78)], "white", 8)
    bg = c.read(layer=lower)
    tree = c.read(layer=trunk)
    with c.batch("Thinner", replace=b.id, request_id="v2") as second:
        assert c.sample(151, 71, layer=crown) == (255, 255, 0, 255)
        assert c.sample(125, 62, layer=crown) == (0, 0, 0, 0)
        new = c.strokes(paths[:2000], "#3f7756", 9)
    assert b.id == second.id and set(old).isdisjoint(new)
    assert len(c.operations()) == 2002
    assert [op["id"] for op in c.operations()[-2:]] == [p, q]
    assert c.sample(151, 71) == (255, 255, 0, 255)
    np.testing.assert_array_equal(c.read(layer=lower), bg)
    np.testing.assert_array_equal(c.read(layer=trunk), tree)
    c.undo()
    assert len(c.operations()) == 3002
    c.redo()
    assert c.operations()[-1]["id"] == q


def test_conflict_hand_edits_and_stale_base():
    c = Canvas(100, 80)
    with c.batch() as b:
        p = c.stroke([(20, 20)])
    base = c.version
    c.update(p, color="green")
    with pytest.raises(ConflictError), c.batch(replace=b.id):
        pass
    with pytest.raises(ConflictError), c.batch(replace=b.id, overwrite=True, base=base):
        pass
    c.tag("tree", [p])
    with pytest.raises(ConflictError), c.batch(replace=b.id, overwrite=True, base=c.version):
        pass
    c.tag("tree", [])
    with c.batch(replace=b.id, overwrite=True, base=c.version):
        c.stroke([(77, 66)])
    assert c.operations()[0]["id"] != p


def test_atomic_failures_and_retry():
    c = Canvas(80, 40)
    with c.batch(request_id="x") as original:
        c.stroke([(20, 20)], "green")
    old = c.read()
    summary = c.summary()
    with c.batch(request_id="x") as repeat:
        c.stroke([(20, 20)], "green")
    assert repeat.replayed and repeat.id == original.id and repeat.revision == original.revision
    with pytest.raises(ConflictError), c.batch(request_id="x"):
        c.stroke([(22, 20)], "blue")
    with pytest.raises(RuntimeError), c.batch(replace=original.id):
        c.fill("blue")
        assert c.read()[0, 0, 2] == 255
        raise RuntimeError("generator stopped")
    assert c.summary() == summary
    np.testing.assert_array_equal(c.read(), old)
    with pytest.raises(KeyboardInterrupt), c.edit():
        c.layer("temp")
        c.fill("red")
        raise KeyboardInterrupt()
    assert c.summary() == summary


def test_cannot_modify_unrelated_layer_inside_batch():
    c = Canvas(80, 40)
    off = c.layer("other")
    primary = c.layer("primary")
    with pytest.raises(ValueError), c.batch(layer=off):
        c.fill("red", layer=primary)
    with pytest.raises(RuntimeError), c.batch():
        c.configure(opacity=0.5)
    assert not c.read().any()
