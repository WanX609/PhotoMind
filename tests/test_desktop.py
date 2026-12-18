"""Exercise the same bounded request protocol the Windows editor uses."""

import base64
import io
import json
import struct

import numpy as np
import pytest
from impasto import Canvas, ConflictError
from PIL import Image

from desktop.engine import Studio, write_reply
from desktop.playback import Timeline


def rgba(uri):
    if isinstance(uri, Image.Image):
        return np.asarray(uri)
    with Image.open(io.BytesIO(base64.b64decode(uri.split(",")[1]))) as im:
        return np.array(im.convert("RGBA"))


@pytest.fixture
def desk(tmp_path):
    app = Studio(tmp_path)
    app.request("new", "a", {"width": 207, "height": 125, "background": "white"})
    return app


def call(app, cmd, doc="a", dest=None, **params):
    payload = {"base": app.sessions[doc].doc.version, **params}
    result = app.request(cmd, doc, payload, dest)
    pipe = io.BytesIO()
    write_reply(pipe, {"ok": True, "data": result})
    data = pipe.getvalue()
    meta, size = struct.unpack("<II", data[:8])
    assert len(data) == 8 + meta + size
    body = json.loads(data[8 : 8 + meta])["data"]
    if size:
        assert body["image"] == list(result["image"].size)
        assert data[8 + meta :] == result["image"].tobytes()
    return result


def paint(app, key, args=None, **kw):
    return call(
        app,
        "edit",
        key,
        layer=app.sessions[key].doc.active,
        label="笔触",
        kind="stroke",
        args=args or {"path": [[8, 9], [38, 22], [73, 50]], "size": 10, "color": "navy"},
        **kw,
    )


def test_native_paint_save_undo_and_export(desk, tmp_path):
    base = desk.sessions["a"].doc
    state = base.read().copy()
    edit = paint(desk, "a", selection=[1, 4, 50, 62])
    x, y, r, b = edit["box"]
    state[y:b, x:r] = rgba(edit["image"])
    assert r < base.width
    np.testing.assert_array_equal(state, base.read())
    mark = base.operations(base.active)[0]["id"]
    path = tmp_path / "photo.impasto"
    call(desk, "save", dest=path)
    before = path.read_bytes()
    d = desk.request("open", "b", path=path)
    np.testing.assert_array_equal(rgba(d["image"]), state)
    assert desk.sessions["b"].doc.inspect(mark)["id"] == mark
    for fmt in ["png", "psd", "ora", "jpg", "webp", "tiff"]:
        target = tmp_path / ("deliver." + fmt)
        call(desk, "export", "b", dest=target)
        assert target.stat().st_size > 32
    assert path.read_bytes() == before
    result = call(desk, "navigate", "b", revision=d["history"][-2]["revision"])
    assert (rgba(result["image"]) == 255).all()
    result = call(desk, "navigate", "b", revision=d["revision"])
    assert result["revision"] == result["saved"]
    np.testing.assert_array_equal(rgba(result["image"]), state)
    desk.request("close", "b")
    assert list(desk.sessions) == ["a"]


def test_trial_cancel_commit_and_revision_check(desk, tmp_path):
    doc = desk.sessions["a"].doc
    paint(desk, "a")
    before = doc.version
    opt = {"threshold": 6, "sizes": [25, 7], "budget": 500, "focus": [0, 0, 170, 90]}
    trial = call(desk, "preview", options=opt)
    assert doc.version == before and len(doc.layers()) == 2
    call(desk, "discard", ticket=trial["ticket"])
    with pytest.raises(ConflictError):
        call(desk, "adopt", ticket=trial["ticket"])
    recipe = call(desk, "saveRecipe", name="油彩", actions=[{"op": "overpaint", **opt}])
    assert call(desk, "listRecipes", query="油彩")["list"] == [recipe]
    rep = call(desk, "preview", recipe={"name": "油彩", "revision": recipe["revision"]})
    assert rep["image"] == trial["image"]
    done = call(desk, "adopt", ticket=rep["ticket"])
    assert len(done["layers"]) == 3 and done["layers"][-1]["count"] == rep["marks"] > 1
    assert doc.history()[-1]["parent"] == before
    with pytest.raises(ConflictError):
        desk.request("edit", "a", {"base": before})
    call(desk, "save", dest=tmp_path / "oil.impasto")
    test = Canvas.open(tmp_path / "oil.impasto")
    np.testing.assert_array_equal(test.read(), rgba(trial["image"]))
    assert test.undo() == before


def test_external_revisions_auto_refresh_only_clean_session(desk, tmp_path):
    path = tmp_path / "共享.impasto"
    call(desk, "save", dest=path)
    other = Canvas.open(path)
    other.fill("teal")
    other.save(path)
    assert call(desk, "status") == {"changed": True}
    assert call(desk, "reload")["revision"] == other.version
    assert call(desk, "status") == {"changed": False}
    paint(desk, "a")
    other.fill("gold")
    other.save(path)
    assert call(desk, "status")["conflict"]
    with pytest.raises(ConflictError):
        call(desk, "reload")
    with pytest.raises(ConflictError):
        call(desk, "save")
    assert Canvas.open(path).version == other.version
    call(desk, "save", dest=tmp_path / "manual.impasto")
    assert call(desk, "status") == {"changed": False}


def test_layers_and_cropped_copy_leave_original(desk):
    doc = desk.sessions["a"].doc
    paint(desk, "a")
    src = doc.active

    def change(what, layer, **args):
        return call(desk, "edit", kind=what, label="test", layer=layer, args=args)

    dup = change("duplicate", src)["select"]
    assert dup != src
    assert {x["id"] for x in doc.operations(dup)}.isdisjoint(x["id"] for x in doc.operations(src))
    change("move", dup, translate=[13, 26])
    change("configure", dup, opacity=0.6, mode="multiply")
    change("reorder", dup, parent=None, index=1)
    change("gray", dup)
    before = doc.version
    output = desk.request(
        "copyRegion", "crop", {"source": "a", "base": before, "box": [4, 3, 50, 60]}
    )
    assert output["size"] == (46, 57)
    np.testing.assert_array_equal(rgba(output["image"]), doc.read((4, 3, 50, 60)))
    assert doc.version == before
    change("remove", dup)
    assert len(doc.layers()) == 2


def test_native_timeline_matches_saved_prefixes_after_reload(tmp_path):
    doc = Canvas(133, 77)
    doc.fill("navy")
    rng = np.random.default_rng(33)
    points = rng.integers([0, 0], [133, 77], size=(600, 2, 2))
    with doc.edit("many marks"):
        top = doc.layer("oil", opacity=0.73)
        ids = doc.strokes(points, "orange", 4, layer=top)
    doc.update(ids[7], color="white")
    doc.configure(top, visible=False)
    file = tmp_path / "replay.impasto"
    doc.save(file)
    doc = Canvas.open(file)
    replay = Timeline(doc)
    assert replay.count == 603 and replay.marks == 601
    assert replay.frame(0)[1].getbbox() is None
    rev = doc.history()[-3]["id"]
    for i in [1, 59, 600, 293, 4, 255, 258, 599]:
        label, canvas = replay.frame(i + 1, max_side=None)
        assert label == "笔触"
        np.testing.assert_array_equal(np.asarray(canvas), doc.read(revision=rev, without=ids[i:]))
    for i in [-2, -1]:
        label, canvas = replay.frame(604 + i)
        assert label == "编辑"
        np.testing.assert_array_equal(np.asarray(canvas), doc.read(revision=doc.history()[i]["id"]))
    assert doc.version == replay.revision


def test_compound_revision_stays_atomic(desk):
    doc = desk.sessions["a"].doc
    with doc.edit("两个图层"):
        doc.stroke([(10, 10)], "blue")
        doc.layer("a")
        doc.stroke([(100, 80)], "red")
    result = call(desk, "timeline")
    assert result == {"count": 2, "marks": 1}
    final = call(desk, "frame", index=result["count"])
    assert final["label"] == "编辑"
    np.testing.assert_array_equal(rgba(final["image"]), doc.read())
    call(desk, "endReplay")
    assert desk.sessions["a"].timeline is None
