import numpy as np
import pytest
from impasto import Canvas


@pytest.mark.parametrize("kind", ["stroke", "polygon", "gradient", "raster"])
def test_masked_move_survives_history_and_reopen(kind, tmp_path):
    c = Canvas(96, 64)
    mask = np.zeros((64, 96), "u1")
    mask[12:23, 54:67] = 255
    mask[14:18, 57:61] = 76
    with c.selection(mask):
        key = {
            "stroke": lambda: c.stroke([(60, 18)], "red", 42),
            "polygon": lambda: c.polygon([(45, 5), (76, 5), (76, 33), (45, 33)], "red"),
            "gradient": lambda: c.fill("red"),
            "raster": lambda: c.write(np.full((36, 36, 4), 255, "u1"), (43, 1)),
        }[kind]()
    original = c.read()
    np.testing.assert_array_equal(original[:, :, 3], mask)
    fixed = c.draft()
    fixed.transform(key, translate=(-38, 22), move_selection=False)
    assert not np.array_equal(fixed.read()[:, :, 3], np.roll(mask, (22, -38), (0, 1)))
    c.transform(key, translate=(-38, 22))
    expected = np.roll(original, (22, -38), (0, 1))
    np.testing.assert_array_equal(c.read(), expected)
    p = tmp_path / "test.impasto"
    c.save(p)
    d = Canvas.open(p)
    np.testing.assert_array_equal(d.read(), expected)
    d.undo()
    np.testing.assert_array_equal(d.read(), original)
    d.redo()
    np.testing.assert_array_equal(d.read(), expected)


def test_mask_rotation_scale_and_clipping():
    c = Canvas(64, 64)
    with c.selection((8, 12, 16, 24)):
        key = c.fill("blue")
    original = c.read()
    rotated = c.draft()
    rotated.transform(key, origin=(32, 32), angle=90)
    np.testing.assert_array_equal(rotated.read(), np.rot90(original, -1))
    scaled = c.draft()
    scaled.transform(key, scale=(-2, 1), translate=(40, 0))
    assert scaled.sample(10, 18)[3] == 255 and scaled.sample(25, 18)[3] == 0
    c.transform(key, translate=(-12, 0))
    assert (c.read()[:, :, 3] > 0).sum() == 48
    c.transform(key, translate=(64, 0))
    assert not c.read().any()


def test_mask_shared_within_batch_and_singular_failure_is_atomic():
    c = Canvas(84, 64)
    plain = c.stroke([(10, 10)])
    with c.selection((10, 10, 50, 50)):
        ids = c.strokes(np.array([[[18, 20]], [[30, 30]]]))
    head = c.version
    with pytest.raises(ValueError, match="singular"):
        c.transform([plain, *ids], scale=(0, 1))
    assert c.version == head
    c.transform(ids, translate=(12, 0))

    def mask(key):
        layer, i, j = c._locate(key)
        return c._node(layer).blocks[i][j].selection

    assert mask(ids[0]) is mask(ids[1])
    assert c.sample(30, 20)[3] > 0


def test_geometry_and_compact_query(tmp_path):
    from impasto.bridge import Workspace

    c = Canvas(96, 64)
    with c.selection((1, 1, 78, 55)):
        a = c.stroke([(10, 10), (15, 20)], "red", 8)
        b = c.polygon([(30, 40), (42, 41), (30, 48)], "blue")
        g = c.gradient((0, 0), (80, 0), "red", "blue")
        r = c.write(np.zeros((4, 7, 4), "u1"), (13, 12))
        f = c.filter("blur", 1)
    ops = c.operations(details=True)
    assert [o["point_count"] for o in ops] == [2, 3, 2, 3, 0]
    assert all(o["has_selection"] and "points" not in o for o in ops)
    assert ops[1]["color"] == (0, 0, 255, 255)
    assert ops[0]["start"] == (10, 10) and ops[3]["end"] == (13, 16)
    assert "start" not in ops[-1]
    for key in (a, b, g, r, f):
        values = c.inspect(key)["points"]
        assert values.ndim == 2 and values.shape[1] == (7 if key == a else 2)
        values[:] = 0
    assert c.inspect(b)["args"][0][0] == (30, 40)
    c.save(tmp_path / "summary.impasto")
    ws = Workspace(tmp_path)
    assert ws.operations("summary.impasto", details=True)["operations"] == ops
    assert ws.inspect("summary.impasto", b, limit=1)["points"] == [[30, 40]]
    assert ws.inspect("summary.impasto", g)["point_count"] == 2


def test_verify_isolated_move_across_strips_and_layers(tmp_path):
    from impasto.bridge import Workspace

    c = Canvas(110, 257)
    c.fill("navy")
    a = c.polygon([(34, 94), (50, 103), (46, 139)], "red")
    c.layer("top")
    b = c.stroke([(50, 115), (52, 140)], "blue", 7)
    c.stroke([(80, 70)], "white")
    start = c.version
    base = c.snapshot(only=[b, a])
    assert base.sample(0, 0)[3] == 0 and base.sample(51, 122)[2] == 255
    assert c.sample(0, 0)[3] == 255
    c.transform([a, b], translate=(-21, 36))
    moved = c.snapshot(only=[a, b])
    assert base.changes(moved, translate=(-21, 36), tolerance=1)["count"] == 0
    ref = base.changes(moved, translate=(5, -13), within=(15, 70, 90, 125))
    assert ref["outside"] > 0 and ref["inside"] > 0
    assert c.snapshot(only=a, revision=start).sample(43, 109)[0] == 255
    c.save(tmp_path / "test.impasto")
    ws = Workspace(tmp_path)
    assert (
        ws.changes("test.impasto", before=start, only=[a, b], translate=[-21, 36], tolerance=1)[
            "count"
        ]
        == 0
    )
    with pytest.raises(KeyError):
        c.snapshot(only=["missing"])
    with pytest.raises(ValueError):
        c.snapshot(only=a, without=b)
    with pytest.raises(ValueError):
        base.changes(moved, translate=(0.1, 0))
    with pytest.raises(ValueError):
        base.changes(moved, tolerance=256)


def test_move_comparison_crops_without_wrap_and_keeps_peak():
    c = Canvas(64, 64)
    c.write(np.full((4, 6, 4), 255, "u1"), (0, 10))
    before = c.snapshot()
    after = Canvas(64, 64)
    assert before.changes(after.snapshot(), translate=(-6, 0))["count"] == 0
    after.write(np.full((4, 3, 4), 254, "u1"), (0, 10))
    delta = before.changes(after.snapshot(), (0, 4, 19, 20), translate=(-3, 0), tolerance=2)
    assert delta == {"count": 0, "bounds": None, "max_delta": 2}


def test_cli_move_report(tmp_path, monkeypatch, capsys):
    import json

    from impasto.cli import main

    monkeypatch.chdir(tmp_path)
    c = Canvas(96, 64)
    with c.selection((10, 10, 30, 30)):
        key = c.fill("gold")
    start = c.version
    c.transform(key, translate=(40, 0))
    c.save("m.impasto")
    assert main(["ops", "m.impasto", "--details"]) == 0
    assert json.loads(capsys.readouterr().out)["operations"][0]["has_selection"]
    assert main(["preview", "m.impasto", "only.png", "--only", key]) == 0
    assert json.loads(capsys.readouterr().out)["only"] == [key]
    assert main(["sample", "m.impasto", "55", "15", "--only", key]) == 0
    assert json.loads(capsys.readouterr().out)["rgba"] == [[255, 215, 0, 255]]
    np.testing.assert_array_equal(np.asarray(c.image(only=key)), c.read())
    assert (
        main(
            [
                "diff",
                "m.impasto",
                "--before",
                start,
                "--only",
                key,
                "--translate",
                "40",
                "0",
                "--tolerance",
                "1",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["count"] == 0


@pytest.mark.parametrize("name", ["satin", "glaze"])
def test_fabric_and_glaze_are_portable(name, tmp_path):
    c = Canvas(192, 96)
    key = c.stroke([(20, 48, 0.5), (96, 48, 1), (172, 48, 0.5)], "red", 48, brush=name)
    original = c.read()
    alpha = original[:, 96, 3]
    assert len(np.unique(alpha)) > 8
    if name == "glaze":
        assert 0 < alpha.max() <= 92
    else:
        assert alpha[:48].max() > alpha[48:].max()
    path = tmp_path / "tip.impasto"
    c.save(path)
    saved = Canvas.open(path)
    assert saved.inspect(key)["brush"] == c.inspect(key)["brush"]
    np.testing.assert_array_equal(saved.read(), original)
