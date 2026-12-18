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


def test_old_compound_revision_without_order_stays_atomic(desk):
    from dataclasses import replace

    doc = desk.sessions["a"].doc
    with doc.edit("两个图层"):
        doc.stroke([(10, 10)], "blue")
        doc.layer("a")
        doc.stroke([(100, 80)], "red")
    # Earlier v1 files retained only the final per-layer mark lists.
    doc._history[doc.version] = replace(doc._history[doc.version], runs=())
    result = call(desk, "timeline")
    assert result == {"count": 2, "marks": 1}
    final = call(desk, "frame", index=result["count"])
    assert final["label"] == "编辑"
    np.testing.assert_array_equal(rgba(final["image"]), doc.read())
    call(desk, "endReplay")
    assert desk.sessions["a"].timeline is None


def test_interleaved_paint_order_survives_trial_save_reopen_and_undo(tmp_path):
    doc = Canvas(139, 71)
    doc.fill("#ded2c0")
    low = doc.active
    base = doc.version
    draft = doc.draft()
    frames = [doc.read()]
    with draft.edit("painting one gesture across three layers"):
        mid = draft.layer("leaves")
        high = draft.layer("glints")
        for index, layer in enumerate((mid, low, low, high, low, mid, high, mid, high)):
            draft.stroke(
                [(index * 9 + 4, 33), (84, 18 + index * 4)],
                ["teal", "red", "coral"][index % 3],
                size=10,
                opacity=0.68,
                brush="wet_oil",
                layer=layer,
            )
            frames.append(draft.read())
        draft.strokes([[[66, 41]], [[99, 42]]], "orchid", sizes=15, layer=low)
        frames.append(None)
        frames.append(draft.read())
    assert len(draft._history[draft.version].runs) == 9
    doc.accept(draft)
    path = tmp_path / "mixed.impasto"
    doc.save(path)
    doc = Canvas.open(path)
    doc.undo()
    assert doc.version == base
    doc.redo()
    doc.save(path)
    other = tmp_path / "copy.impasto"
    doc.save(other)
    replay = Timeline(Canvas.open(other))
    assert replay.count == replay.marks == len(frames)
    for i in [4, 7, 2, len(frames), 5, *range(1, len(frames) + 1)]:
        label, image = replay.frame(i)
        if i > 1:
            assert label == "笔触"
        if frames[i - 1] is not None:
            np.testing.assert_array_equal(rgba(image), frames[i - 1])


def test_mixed_revision_does_not_fake_order_for_corrections():
    doc = Canvas(50, 60)
    old = doc.stroke([(3, 3)], "white")
    with doc.edit():
        doc.update(old, color="black")
        doc.stroke([(18, 17)], "blue")
        doc.layer("red")
        doc.stroke([(32, 30)], "red")
    replay = Timeline(doc)
    assert replay.count == 2 and replay.marks == 1
    assert replay.frame(2)[0] == "编辑"
    np.testing.assert_array_equal(rgba(replay.frame(2)[1]), doc.read())


def test_single_stroke_reply_is_bounded_and_forks_after_undo(desk):
    doc = desk.sessions["a"].doc
    for i in range(450):
        doc.stroke([[i % 200, i % 120]], "gold", 4)
    head = doc.version
    before = call(desk, "sync")
    full = before["history"]
    assert len(full) > 450
    previous = full[-2]["revision"]
    states = call(desk, "navigate", revision=previous)
    assert states["history"][-1]["revision"] == head
    changed = paint(desk, "a")
    assert changed["append"]["parent"] == previous
    assert "history" not in changed and "index" not in changed
    short = {k: v for k, v in changed.items() if k != "image"}
    assert len(json.dumps(short, ensure_ascii=False)) < 18000
    after = call(desk, "sync")
    assert after["history"][:-1] == full[:-1]
    assert after["history"][-1]["revision"] == changed["revision"] != head
    assert after["index"] == len(full) - 1
    with pytest.raises(ConflictError):
        call(desk, "navigate", revision=head)


def test_reverse_wet_strokes_restores_raw_paint_before_masking(tmp_path):
    doc = Canvas(131, 79)
    doc.fill("#90a7b8")
    rng = np.random.default_rng(9)
    paths = rng.integers([10, 11], [116, 62], size=(420, 2, 2))
    mask = rng.integers(0, 256, size=(79, 131), dtype=np.uint8)
    with doc.edit("多笔湿油彩"):
        top = doc.layer("oil", mask=mask, opacity=0.65)
        ids = doc.strokes(paths, ["red", "blue"] * 210, 5, brush="wet_oil", layer=top)
    path = tmp_path / "mixed-wet.impasto"
    doc.save(path)
    tape = Timeline(Canvas.open(path))
    assert tape.marks == 421
    tape.frame(322)
    assert tape._anchor and tape._anchor.step < 320
    tape.renderer.reset_stats()
    # The first step backward has never been displayed. It should be a short append.
    label, seen = tape.frame(321)
    assert label == "笔触" and 0 < tape.renderer.stats["operations"] <= 64
    np.testing.assert_array_equal(np.asarray(seen), doc.read(without=ids[320:]))
    expected = seen.tobytes()
    seen.paste("white", (0, 0, 16, 16))
    tape.renderer.reset_stats()
    assert tape.frame(321)[1].tobytes() == expected
    assert tape.renderer.stats["operations"] == 0
    assert tape.frame(321, max_side=29)[1].width == 29

    for n in [318, 256, 253, 127, 128, 193, 310, 399, 420, 404, 318]:
        _, image = tape.frame(n + 1, max_side=None)
        np.testing.assert_array_equal(np.asarray(image), doc.read(without=ids[n:]))
    assert doc.version == tape.revision


def test_replay_extra_surfaces_and_images_obey_the_tile_budget():
    doc = Canvas(141, 90)
    with doc.edit("many"):
        doc.strokes([[[x % 140, x % 89]] for x in range(435)], "navy", 7)
    tape = Timeline(doc)
    for n in range(380, 346, -1):
        tape.frame(n)
    assert len(tape._recent) <= 24
    assert tape._recent_bytes == sum(im.width * im.height * 4 for _, im in tape._recent.values())
    assert tape._recent_bytes <= 16 * 1024**2
    tape.renderer.budget = 1
    _, image = tape.frame(431)
    assert not tape._recent and tape._anchor is None and tape._recent_bytes == 0
    assert not tape.renderer.cached_bytes
    assert image.size == doc.size
