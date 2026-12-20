import json

import numpy as np
import pytest
from impasto import Canvas, ConflictError
from impasto.bridge import Workspace
from impasto.cli import main


def test_edit_report_occlusion_and_checkpoint(tmp_path):
    c = Canvas(64, 64)
    low = c.layer("under")
    c.layer("cover")
    c.fill("blue")
    before = c.version
    c.stroke([(24, 24)], "white", 9, layer=low)
    result = c.edit_report(before)
    assert result["pixels"] == {"count": 0, "bounds": None, "max_delta": 0}
    assert result["layers"] == [{"id": low, "name": "under", "marks_delta": 1, "removed": False}]
    c.stroke([(24, 24)], "white", 9)
    assert c.edit_report(before, box=(0, 0, 4, 4))["pixels"]["count"] == 0
    file = tmp_path / "out.impasto"
    with pytest.raises(KeyError):
        c.checkpoint(file, before="unknown")
    assert not file.exists()
    report = c.checkpoint(file, before=before)["changes"]
    assert report["pixels"]["count"] > 0 and len(report["layers"]) == 2
    assert Canvas.open(file).edit_report(before) == report


def test_include_shading_opt_in(tmp_path):
    c = Canvas(100, 80)
    a = c.stroke([(20, 20)], "red", 5)
    b = c.shade((22, 20), (25, 20), [(0, "red"), (1, "blue")], radial=True)
    c.shade((22, 20), (70, 20), [(0, "red"), (1, "blue")])
    box = (10, 10, 40, 40)
    assert c.focus(box).ids == (a,)
    f = c.focus(box, shading=True)
    assert f.ids == (a, b)
    trial = f.trial((8, 0))
    c.save(tmp_path / "s.impasto")
    ws = Workspace(tmp_path)
    info, _ = ws.focus("s.impasto", box, shading=True)
    ws.apply(
        "s.impasto",
        info["revision"],
        [{"op": "transform", "ids": info["selector"], "translate": [8, 0]}],
    )
    np.testing.assert_array_equal(trial.read(), ws.open("s.impasto").read())
    with pytest.raises(ValueError):
        c.focus(box, shading="false")


from PIL import Image


def test_focus_paths_and_scoped_draft(tmp_path):
    c = Canvas(96, 64)
    base = c.layer("under")
    c.fill("white")
    a = c.stroke([(12, 15), (25, 15)], "red", 12)
    c.stroke([(15, 15), (35, 15)], "gold", 2)
    c.stroke([(10, 10), (45, 10)], "red", 1)
    c.layer("top")
    b = c.ellipse(20, 20, 4, 3, "blue")
    c.layer("locked")
    c.stroke([(20, 20)], "black", 2)
    c.configure("locked", locked=True)
    group = c.group("hide")
    c.layer("child", parent=group)
    c.stroke([(20, 20)], "cyan", 2)
    c.configure(group, visible=False)
    box = (10, 10, 35, 32)
    f = c.focus(box)
    assert f.ids == (a, b)
    assert [g["start"] for g in f.groups] == [0, 1]
    assert f.nearby == [{"layer": base, "name": "under", "candidates": 2}]
    empty = c.focus((11, 9, 14, 17))
    assert not empty.ids and empty.nearby
    with pytest.raises(ValueError):
        empty.trial((1, 0))
    assert c.focus(box, layers=base).ids == (a,)
    before = c.read()
    d = f.trial((6, 0), ids=b)
    np.testing.assert_array_equal(c.read(), before)
    assert np.any(d.read() != before)
    np.testing.assert_array_equal(c.inspect(a)["points"], d.inspect(a)["points"])
    assert f.image(size=48).size == f.image(d, size=48).size
    d.save(tmp_path / "d.impasto")
    reopened = Canvas.open(tmp_path / "d.impasto")
    np.testing.assert_array_equal(reopened.read(), d.read())
    reopened.undo()
    np.testing.assert_array_equal(reopened.read(), before)
    assert f.trial((1, 0), origin=(20, 20), radius=12).version != c.version
    with pytest.raises(ValueError):
        f.trial((5, 0), ids="bad")
    with pytest.raises(ValueError):
        f.trial((1, 0), angle=1, radius=4)
    c.layer("other")
    c.undo()
    with pytest.raises(ConflictError):
        f.trial((1, 1))


def test_focus_cli_paged_selection_and_edit(tmp_path, capsys):
    c = Canvas(100, 80)
    c.layer("light")
    keys = [c.stroke([(x, 20)], "red", 3) for x in (13, 22, 29)]
    file = tmp_path / "a.impasto"
    c.save(file)
    path = tmp_path / "test.png"
    assert (
        main(
            [
                "focus",
                str(file),
                str(path),
                "--box",
                "10",
                "10",
                "30",
                "40",
                "--limit",
                "1",
                "--layers",
                "light",
            ]
        )
        == 0
    )
    data = json.loads(capsys.readouterr().out)
    assert data["count"] == 3 and data["ids"] == keys[:1] and data["next"] == 1
    assert Image.open(path).width > 256
    ws = Workspace(tmp_path)
    action = {"op": "transform", "ids": data["selector"], "translate": [12, 0]}
    rev = data["revision"]
    ws.apply(file.name, rev, [action])
    fresh = ws.open(file.name)
    assert [fresh.inspect(k)["points"][0, 0] for k in keys] == [25, 34, 41]
    with pytest.raises(ConflictError):
        ws.apply(file.name, rev, [action])
    for bad in [None, [0, 0, 3, 4], [0, 0, 120, 120]]:
        with pytest.raises(ValueError):
            ws.apply(file.name, fresh.version, [{**action, "ids": {"box": bad}}])
    assert ws.open(file.name).version == fresh.version
