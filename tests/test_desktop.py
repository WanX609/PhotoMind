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
from desktop.playback import Timeline, playback_info


def rgba(uri):
    if isinstance(uri, Image.Image):
        return np.asarray(uri)
    with Image.open(io.BytesIO(base64.b64decode(uri.split(",")[1]))) as im:
        return np.array(im.convert("RGBA"))


@pytest.mark.parametrize("ok", [True, False])
def test_status_precedes_payload_in_desktop_wire_protocol(ok):
    # Wire.Succeeded reads only this prefix, even if a drawing, plugin
    # or diagnostic message has a field named "ok" of its own.
    pipe = io.BytesIO()
    result = {"ok": True, "data": {"ok": False}} if ok else {"ok": False, "error": '{"ok":true}'}
    write_reply(pipe, result)
    body = pipe.getvalue()[8:]
    assert body.startswith(b'{"ok":true,' if ok else b'{"ok":false,')
    assert json.loads(body) == result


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


def test_live_open_reuses_only_a_matching_preview_and_syncs_native_layers(desk, tmp_path):
    path = tmp_path / "岸边.impasto"
    source = Canvas(180, 140)
    with source.edit("港湾"):
        source.fill("navy")
        source.layer("岸")
        source.stroke([(30, 20), (160, 105)], "orange", 16)
    source.save(path)
    expected = source.read()
    revision = source.version
    ready = desk.request("open", "live", {"preview": revision}, path)
    assert ready["loading"] and ready["revision"] == revision and ready["saved"] == revision
    assert "image" not in ready and len(ready["layers"]) == 2
    assert not desk.sessions["live"].doc._renderer.cache
    full = call(desk, "sync", "live")
    assert all(layer.get("thumb") for layer in full["layers"])
    np.testing.assert_array_equal(rgba(full["image"]), expected)
    paint(desk, "live")
    assert Canvas.open(path).version == revision
    source.fill("teal")
    source.save(path)
    newer = desk.request("open", "next", {"preview": revision}, path)
    assert newer["revision"] == source.version and "loading" not in newer
    np.testing.assert_array_equal(rgba(newer["image"]), source.read())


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
    assert call(desk, "toolCatalog")["saved"] == [
        {"scope": "workspace", "name": "油彩", "description": recipe["description"]}
    ]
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
    assert final["focus"] is None and final["size"] == doc.size
    assert final["label"] == "编辑"
    np.testing.assert_array_equal(rgba(final["image"]), doc.read())
    call(desk, "endReplay")
    assert desk.sessions["a"].timeline is None
    with pytest.raises(ConflictError):
        call(desk, "frame", index=1)
    with pytest.raises(ConflictError):
        call(desk, "frame", index=1, base="old", resume=True)
    assert desk.sessions["a"].timeline is None
    recovered = call(desk, "frame", index=result["count"], resume=True)
    np.testing.assert_array_equal(rgba(recovered["image"]), doc.read())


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


def test_human_library_matches_action_registry_and_indexes_by_scope(desk, tmp_path):
    from impasto import Kit, TechniqueBook
    from impasto.bridge import ACTIONS, PORTABLE

    catalog = desk.request("toolCatalog", "home")
    assert set(catalog["actions"]) == ACTIONS - {"use"}
    assert set(catalog["portable"]) == PORTABLE
    assert catalog["project"] is None
    with pytest.raises(ValueError):
        call(desk, "readRecipe", name="glow", scope="project")
    personal = TechniqueBook(tmp_path)
    personal.save("glow", [{"op": "fill", "color": "navy"}])
    root = tmp_path / "other"
    root.mkdir()
    call(desk, "save", dest=root / "test.impasto")
    kit = Kit()

    @kit.tool
    def glow(c, path, color="orange"):
        c.stroke(path, color, 8, brush="ink")
        c.stroke(path, "#fff7e5", 1)

    book = TechniqueBook(root)
    published = kit.publish("glow", book)
    assert call(desk, "toolCatalog")["saved"] == [
        {"scope": "project", "name": "glow", "description": published["description"]},
        {"scope": "workspace", "name": "glow", "description": ""},
    ]
    assert (
        call(desk, "readRecipe", name="glow", scope="project")["revision"] == published["revision"]
    )
    info = call(desk, "readRecipe", name="glow", scope="workspace")
    assert info["actions"][0]["color"] == "navy"
    ref = {
        "name": "glow",
        "revision": published["revision"],
        "params": {"path": [[0, 40], [199, 40]]},
    }
    doc = desk.sessions["a"].doc
    target = doc.active
    other = doc.layer("keep me")
    before = doc.version
    trial = call(
        desk,
        "preview",
        recipe=ref,
        label="叠笔",
        scope="project",
        selection=[22, 28, 70, 54],
        layer=target,
    )
    assert trial["marks"] == 2 and doc.active == other
    original = doc.read().copy()
    pixels = rgba(trial["image"])
    assert not np.array_equal(original[:, 22:70], pixels[:, 22:70])
    np.testing.assert_array_equal(original[:, :22], pixels[:, :22])
    np.testing.assert_array_equal(original[:, 70:], pixels[:, 70:])
    call(desk, "adopt", ticket=trial["ticket"])
    assert not doc.operations(other) and len(doc.operations(target)) == 2
    np.testing.assert_array_equal(doc.read(), pixels)
    assert doc.undo() == before and doc.active == other
    np.testing.assert_array_equal(doc.read(), original)
    book.save("glow", [{"op": "fill", "color": "black"}], overwrite=True)
    with pytest.raises(ValueError, match="changed"):
        call(desk, "preview", recipe=ref, scope="project")
    with pytest.raises(ValueError, match="changed"):
        call(
            desk,
            "exportTool",
            dest=tmp_path / "skip.json",
            scope="project",
            name="glow",
            revision=published["revision"],
        )
    assert not (tmp_path / "skip.json").exists()


def test_extract_import_and_try_without_installation(desk, tmp_path):
    doc = desk.sessions["a"].doc
    paint(desk, "a")
    mark = doc.operations()[0]["id"]
    brush = call(desk, "extractBrush", mark=mark)
    assert not call(desk, "toolCatalog")["saved"]
    saved = call(desk, "saveRecipe", name="brush", **brush)
    target = tmp_path / "shared.json"
    call(desk, "exportTool", dest=target, name="brush", revision=saved["revision"])
    with pytest.raises(FileExistsError):
        call(desk, "exportTool", dest=target, name="brush", revision=saved["revision"])
    data = desk.request("importTool", "home", path=target)
    assert data["name"] == "shared" and data["actions"] == brush["actions"]
    clean = {k: data[k] for k in ("actions", "defaults", "description")}
    prepared = desk.request("prepareTool", "home", clean)
    assert prepared["required"] == ["path"] and prepared["revision"] == saved["revision"]
    prior = doc.version
    trial = call(desk, "preview", spec=clean, params={"path": [[5, 85], [168, 107]]})
    assert trial["marks"] == 1
    call(desk, "discard", ticket=trial["ticket"])
    assert doc.version == prior
    assert call(desk, "toolCatalog")["saved"] == [
        {"scope": "workspace", "name": "brush", "description": saved["description"]}
    ]
    assert call(desk, "readRecipe", name="brush")["revision"] == saved["revision"]
    with pytest.raises(FileExistsError):
        call(desk, "saveRecipe", name="brush", **clean)
    assert call(desk, "saveRecipe", name="shared", **clean)["name"] == "shared"


def test_inspection_coexists_with_trials_and_displays_real_mark_geometry(desk):
    doc = desk.sessions["a"].doc
    ids = [doc.stroke([[3, i * 7], [133, i * 7]], "red", 4) for i in range(1, 15)]
    rev = doc.version
    trial = call(desk, "preview", action={"op": "update", "ids": ids[:3], "color": "purple"})
    found = call(desk, "inspectTool", op="find", params={"box": [0, 0, 207, 125]})
    assert found["value"]["ids"] == tuple(reversed(ids[2:]))
    assert found["image"].width <= 560
    second = call(desk, "inspectTool", op="find", params={"offset": found["value"]["next"]})
    assert second["value"]["ids"] == tuple(reversed(ids[:2]))
    for op, params in [
        ("sample", {"x": 3, "y": 7}),
        ("probe", {"x": 3, "y": 7}),
        ("palette", {}),
        ("summary", {}),
        ("history", {}),
        (
            "try_brushes",
            {"path": [[24, 6], [89, 33]], "color": "red", "size": 9, "brushes": ["ink", "filbert"]},
        ),
    ]:
        result = call(desk, "inspectTool", op=op, params=params)
        assert result.get("value") or result["image"].width
    assert doc.version == rev
    call(desk, "adopt", ticket=trial["ticket"])
    assert [op["id"] for op in doc.operations()] == ids
    assert doc.undo() == rev


def test_tool_controls_target_only_structurally_eligible_layers(desk):
    doc = desk.sessions["a"].doc
    paint(desk, "a")
    assert call(desk, "toolTargets", op="transform_layer")["options"] == [[doc.active, "图层 1"]]
    flt = doc.filter("contrast", 1.1)
    adj = doc.adjustment("色彩", "saturation", 0.5)
    assert call(desk, "toolTargets", op="transform_layer")["options"] == []
    choices = call(desk, "toolTargets", op="tune")["options"]
    assert [r[0] for r in choices] == [adj, flt]
    for ref in (adj, flt):
        trial = call(desk, "preview", action={"op": "tune", "ids": ref, "amount": 1.15})
        call(desk, "discard", ticket=trial["ticket"])
    gradient = doc.gradient([11, 8], [22, 36], "red", "green")
    match = call(desk, "inspectTool", op="find", params={"kind": "gradient"})
    assert gradient in match["value"]["ids"]
    trial = call(
        desk, "preview", action={"op": "recolor", "ids": [gradient], "stops": ["teal", "navy"]}
    )
    call(desk, "discard", ticket=trial["ticket"])


def test_plugin_handoff_is_per_document_repeatable_and_does_not_overwrite(desk, tmp_path):
    from impasto import TechniqueBook

    call(desk, "save", dest=tmp_path / "test.photomind")
    book = TechniqueBook(tmp_path)
    book.save("edge", [{"op": "fill", "color": "red"}])
    body = {
        "id": "atelier.mix",
        "name": "边缘",
        "version": "1.0.0",
        "tools": {"edge": json.loads(book.dump("edge"))},
    }
    before = desk.sessions["a"].doc.version
    saved = call(desk, "shareTools", **body)
    assert call(desk, "shareTools", **body) == saved
    catalog = call(desk, "toolCatalog")
    assert catalog["packs"] == [{"scope": "agent", "pack": saved["pack"]}]
    agent = TechniqueBook(catalog["agent"])
    assert agent.dump("edge", pack=saved["pack"]) == book.dump("edge")
    target = agent.root / saved["pack"]
    target.write_bytes(b"new user data")
    with pytest.raises(FileExistsError):
        call(desk, "shareTools", **body)
    assert call(desk, "shareTools", **(body | {"version": "1.0.1"})) != saved
    assert target.read_bytes() == b"new user data"
    assert desk.sessions["a"].doc.version == before


def test_desktop_and_agent_share_controls_preview_and_pinned_data_pack(desk, tmp_path):
    from impasto import TechniqueBook, reference

    call(desk, "save", dest=tmp_path / "test.photomind")
    pack = "artist.line.pmpack"
    folder = tmp_path / "Agent" / call(desk, "agentInfo")["key"]
    fields = {
        "actions": [{"op": "stroke", "path": "@track", "size": "@width", "color": "@ink"}],
        "defaults": {"width": 8, "ink": "#aa6020"},
        "controls": {"width": {"type": "number", "minimum": 1, "maximum": 24}},
        "example": {"track": [[20, 10], [130, 50]]},
    }
    call(desk, "saveRecipe", name="line", scope="agent", **fields)
    book = TechniqueBook(folder)
    book.pack(pack, ["line"])
    (folder / "techniques/line.json").unlink()
    call(
        desk,
        "saveRecipe",
        name="line",
        scope="workspace",
        actions=[{"op": "fill", "color": "blue"}],
    )
    catalog = call(desk, "toolCatalog")
    assert catalog["packs"] == [{"scope": "agent", "pack": pack}]
    tools = call(desk, "toolCatalog", **catalog["packs"][0])["tools"]
    row = call(desk, "readRecipe", scope="agent", pack=pack, name="line")
    topic = "tool:line:" + pack
    card = reference(topic, root=folder)[topic]
    assert card["revision"] == tools[0]["revision"] == row["revision"]
    for key in ("required", "controls", "defaults", "bindings", "use", "penControls"):
        assert card[key] == row[key]
    master = desk.sessions["a"].doc
    base = master.version
    target = master.draft()
    book.use(target, "line", card["use"]["params"], pack=pack, revision=card["revision"])
    for request in (
        {"recipe": card["use"], "scope": "agent"},
        {"spec": fields, "params": fields["example"]},
    ):
        trial = call(desk, "preview", **request)
        np.testing.assert_array_equal(rgba(trial["image"]), target.read())
        assert master.version == base
        call(desk, "discard", ticket=trial["ticket"])
    bad = fields["example"] | {"width": 25}
    for request in (
        {"recipe": card["use"] | {"params": bad}, "scope": "agent"},
        {"spec": fields, "params": bad},
    ):
        with pytest.raises(ValueError, match="width"):
            call(desk, "preview", **request)
    with pytest.raises(ValueError, match="width"):
        call(
            desk,
            "edit",
            layer=master.active,
            kind="toolStroke",
            label="test",
            args={"params": bad, "spec": fields, "opacity": 1},
        )
    assert master.version == base
    trial = call(desk, "preview", scope="agent", recipe=row["use"])
    exported = tmp_path / "line.json"
    call(
        desk,
        "exportTool",
        scope="agent",
        name="line",
        pack=pack,
        revision=row["revision"],
        dest=exported,
    )
    assert exported.read_bytes() == book.dump("line", pack=pack)
    (folder / pack).unlink()
    call(desk, "adopt", ticket=trial["ticket"])
    np.testing.assert_array_equal(master.read(), target.read())
    assert master.undo() == base


def test_agent_tools_can_be_shared_selectively_without_crossing_project_boundaries(desk, tmp_path):
    from impasto import TechniqueBook

    line = [{"op": "stroke", "path": "@path", "color": "red", "size": 6}]
    with pytest.raises(ValueError, match="先保存"):
        call(desk, "saveRecipe", name="line", actions=line, scope="agent")
    master = tmp_path / "画面.impasto"
    call(desk, "save", dest=master)
    key = call(desk, "agentInfo")["key"]
    root = tmp_path / "Agent" / key
    own = TechniqueBook(tmp_path)
    own.save("wave", [{"op": "fill", "color": "navy"}])
    assert call(desk, "toolCatalog")["agent"] == str(root)
    assert not root.exists()
    call(desk, "saveRecipe", name="line", actions=line, scope="agent")
    book = TechniqueBook(root)
    assert [row["name"] for row in book.catalog()] == ["line"]
    wave = book.save("wave", line)
    (root / "techniques" / "bad.json").write_text("not a technique", encoding="utf8")
    other = Studio(tmp_path)
    other.request("open", "a", path=master)
    assert call(other, "agentInfo")["key"] == key
    records = call(other, "toolCatalog")["saved"]
    assert [(row["name"], row["scope"]) for row in records] == [
        ("wave", "workspace"),
        ("line", "agent"),
        ("wave", "agent"),
    ]
    assert call(other, "readRecipe", scope="agent", name="wave")["revision"] == wave["revision"]
    draw = {"name": "wave", "revision": wave["revision"], "params": {"path": [[4, 8], [40, 8]]}}
    trial = call(other, "preview", scope="agent", recipe=draw)
    assert rgba(trial["image"])[8, 20].tolist() == [255, 0, 0, 255]
    call(other, "discard", ticket=trial["ticket"])
    assert own.describe("wave", source=True)["actions"][0]["color"] == "navy"
    assert Canvas.open(master).version == other.sessions["a"].doc.version
    call(other, "save", dest=tmp_path / "画面2.impasto")
    assert call(other, "agentInfo")["key"] != key
    assert [x["scope"] for x in call(other, "toolCatalog")["saved"]] == ["workspace"]


def test_agent_tool_catalog_does_not_follow_a_redirected_directory(desk, tmp_path, request):
    call(desk, "save", dest=tmp_path / "sample.impasto")
    key = call(desk, "agentInfo")["key"]
    home = tmp_path / "Agent"
    home.mkdir()
    destination = tmp_path / "other"
    destination.mkdir()
    link = home / key
    if home.drive:
        # Windows junctions exercise the same redirect without requiring Developer Mode.
        import _winapi

        _winapi.CreateJunction(str(destination), str(link))
        request.addfinalizer(link.rmdir)
    else:
        link.symlink_to(destination, target_is_directory=True)
        request.addfinalizer(link.unlink)
    assert call(desk, "toolCatalog")["ignored"] == ["agent"]
    with pytest.raises(ValueError, match="链接"):
        call(desk, "saveRecipe", name="x", actions=[{"op": "fill", "color": "red"}], scope="agent")
    assert not (destination / "techniques").exists()


def test_invalid_tool_data_stays_inert_and_cannot_replace_a_draft(desk, tmp_path):
    doc = desk.sessions["a"].doc
    prior = doc.version
    fill = {"op": "fill", "color": "red"}
    trial = call(desk, "preview", action=fill)
    for bad in [
        {"action": {"op": "use", "name": "unknown"}},
        {"action": {"op": "stroke", "path": [[1, 2]], "brush_file": "secret.brush"}},
        {"action": {"op": "save", "path": "anything.impasto"}},
        {"spec": {"actions": [fill, {"op": "delete", "ids": ["#unknown"]}]}},
        {"spec": {"actions": [fill, {"op": "stroke", "path": [], "size": -1}]}},
        {"action": fill, "spec": {"actions": [fill]}},
    ]:
        with pytest.raises(ValueError):
            call(desk, "preview", **bad)
    with pytest.raises(ConflictError):
        call(desk, "adopt", ticket=trial["ticket"])
    with pytest.raises(ValueError):
        call(desk, "inspectTool", op="save")
    with pytest.raises(ValueError):
        call(desk, "saveRecipe", name="x", actions=[fill], scope="../escape")
    with pytest.raises(ValueError):
        call(desk, "importTool", dest=tmp_path / "plugin.py")
    assert not (tmp_path / "techniques").exists()
    assert doc.version == prior and not doc.operations()


def test_agent_published_pen_uses_one_undo_and_updates_the_full_union(desk, tmp_path):
    from pathlib import Path

    from examples.publish_tool import gilded, publish

    publish(tmp_path)
    shipped = Path(__file__).resolve().parents[1] / "examples" / "techniques" / "鎏金勾线.json"
    assert shipped.read_bytes() == (tmp_path / "techniques" / shipped.name).read_bytes()
    entry = call(desk, "readRecipe", name="鎏金勾线", scope="workspace")
    assert entry["penControls"] == {"color": "color", "path": "path", "size": "size"}
    doc = desk.sessions["a"].doc
    # Carry the first of the two lines into the old block and the second into a new one.
    for _ in range(31):
        doc.stroke([[0, 0]], "navy", 3)
    before = doc.version
    previous = doc.read().copy()
    path = [[19, 20], [86, 30], [120, 83]]
    spec = {k: entry[k] for k in ("actions", "defaults")}
    trial = doc.draft()
    gilded(trial, path, size=7)
    (tmp_path / "techniques" / shipped.name).unlink()
    delta = call(
        desk,
        "edit",
        kind="toolStroke",
        label=entry["name"],
        layer=doc.active,
        args={"params": {"path": path, "size": 7}, "spec": spec, "opacity": 1},
    )
    assert len(doc.operations()) == 33
    x, y, r, b = delta["box"]
    assert r < doc.width
    previous[y:b, x:r] = rgba(delta["image"])
    np.testing.assert_array_equal(previous, trial.read())
    np.testing.assert_array_equal(doc.read(), trial.read())
    assert doc.undo() == before and len(doc.operations()) == 31


@pytest.mark.parametrize("op", ["stroke", "impasto", "relief_stroke", "broken_stroke"])
def test_tool_pen_mapped_controls_and_clipping(desk, op):
    step = {"op": op, "size": "@diameter", "color": "@ink", "path": "@curve"}
    defaults = {"diameter": 18, "ink": "#002255"}
    call(desk, "saveRecipe", name="适配笔", actions=[step], defaults=defaults)
    entry = call(desk, "readRecipe", name="适配笔")
    assert entry["penControls"] == {"color": "ink", "path": "curve", "size": "diameter"}
    doc = desk.sessions["a"].doc
    before = doc.read().copy()
    delta = call(
        desk,
        "edit",
        kind="toolStroke",
        layer=doc.active,
        label=op,
        selection=[66, 12, 138, 110],
        args={
            "spec": {"actions": [step], "defaults": defaults},
            "params": {"curve": [[17, 30, 0.4], [110, 68, 1], [180, 83, 0.2]]},
            "opacity": 0.55,
        },
    )
    x, y, r, b = delta["box"]
    assert (doc.read()[:, :66] == before[:, :66]).all() and (
        doc.read()[:, 138:] == before[:, 138:]
    ).all()
    assert not np.array_equal(before[:, 66:138], doc.read()[:, 66:138])
    before[y:b, x:r] = rgba(delta["image"])
    np.testing.assert_array_equal(before, doc.read())


def test_tool_brush_cannot_draw_to_other_layers_or_execute_unrelated_actions(desk):
    doc = desk.sessions["a"].doc
    rev = doc.version
    first = {"op": "stroke", "path": "@path", "size": "@size", "color": "@color"}
    for step in [
        {"op": "fill", "color": "red"},
        first | {"layer": doc.active},
        {"op": "follow_stroke", "source": "external", "color": "blue"},
    ]:
        with pytest.raises(ValueError):
            call(
                desk,
                "edit",
                label="bad",
                kind="toolStroke",
                layer=doc.active,
                args={
                    "spec": {"actions": [first, step], "defaults": {"color": "navy", "size": 8}},
                    "params": {"path": [[14, 18], [86, 25]]},
                    "opacity": 1,
                },
            )
        assert doc.version == rev and doc.operations() == []


def test_desktop_preflights_effects_before_delivery_and_rechecks_version(desk, tmp_path):
    doc = desk.sessions["a"].doc
    doc.layer("孔隙", mode="erase")
    doc.stroke([(32, 25)], "black", 11)
    before = doc.version
    plan = call(desk, "preflight", format="psd")
    assert plan["flattened"] and plan["merged_layers"][0]["affected"][-1]["name"] == "孔隙"
    folder = tmp_path / "移交"
    with pytest.raises(ValueError):
        call(desk, "deliver", dest=folder)
    doc.layer("点睛")
    with pytest.raises(ConflictError):
        call(desk, "deliver", dest=folder, policy="merge", base=before)
    assert not folder.exists()
    result = call(desk, "deliver", dest=folder, policy="merge")
    assert result["count"] == 2 and result["folder"] == str(folder)
    assert desk.sessions["a"].path is None
    assert Canvas.open(folder / "移交.photomind").version == doc.version


def test_agent_copy_accepts_only_appended_native_history_and_keeps_saved_cas(desk, tmp_path):
    src = tmp_path / "原稿.impasto"
    work = tmp_path / "试画.impasto"
    call(desk, "save", dest=src)
    start = Canvas.open(src)
    call(desk, "agentDraft", dest=work)
    with pytest.raises(FileExistsError):
        call(desk, "agentDraft", dest=work)
    assert call(desk, "agentFinish", dest=work) == {"changed": False}
    painting = Canvas.open(work)
    painting.layer("云")
    mark = painting.stroke([(40, 80), (50, 80)], "blue", 25)
    painting.save(work)
    assert Canvas.open(src).version == start.version
    display = call(desk, "agentFinish", dest=work)
    assert display["changed"] and display["revision"] == painting.version
    loaded = Canvas.open(src)
    assert loaded.inspect(mark) == painting.inspect(mark)
    assert loaded.history() == painting.history()
    np.testing.assert_array_equal(rgba(display["image"]), loaded.read())
    assert call(desk, "status") == {"changed": False}
    # An additional real desktop edit must still own the *source*, never the copy.
    session = desk.sessions["a"]
    session.doc.fill("teal")
    call(desk, "save")
    assert Canvas.open(src).version == session.doc.version
    assert Canvas.open(work).version == painting.version


def test_agent_resize_and_return_to_the_original_canvas_in_studio(desk, tmp_path):
    src, work = tmp_path / "framed.impasto", tmp_path / "work.impasto"
    first = paint(desk, "a")
    ref = desk.sessions["a"].doc.read()
    call(desk, "save", dest=src)
    call(desk, "agentDraft", dest=work)
    draft = Canvas.open(work)
    draft.resize(249, 173, mode="canvas", ppi=300)
    draft.save(work)
    display = call(desk, "agentFinish", dest=work)
    assert display["size"] == (249, 173) and display["ppi"] == 300
    np.testing.assert_array_equal(rgba(display["image"])[24:149, 21:228], ref)
    tape = call(desk, "timeline")
    assert call(desk, "frame", index=tape["count"] - 1)["size"] == (207, 125)
    assert call(desk, "frame", index=tape["count"])["size"] == (249, 173)
    original = call(desk, "navigate", revision=first["revision"])
    assert original["size"] == (207, 125) and original["ppi"] == 72
    np.testing.assert_array_equal(rgba(original["image"]), ref)
    again = call(desk, "navigate", revision=draft.version)
    assert again["size"] == (249, 173)
    np.testing.assert_array_equal(rgba(again["image"]), draft.read())


def test_agent_cannot_overwrite_external_edits_or_replace_a_document(desk, tmp_path):
    src = tmp_path / "p.impasto"
    call(desk, "save", dest=src)
    wrong = tmp_path / "replacement.impasto"
    Canvas(207, 125).save(wrong)
    with pytest.raises(ConflictError):
        call(desk, "agentFinish", dest=wrong)
    work = tmp_path / "working.impasto"
    call(desk, "agentDraft", dest=work)
    agent = Canvas.open(work)
    agent.fill("red")
    agent.save(work)
    external = Canvas.open(src)
    external.fill("gold")
    external.save(src)
    with pytest.raises(ConflictError):
        call(desk, "agentFinish", dest=work)
    assert Canvas.open(src).version == external.version
    assert Canvas.open(work).version == agent.version
    assert call(desk, "status")["changed"]


def test_agent_refuses_new_branch_from_an_older_head(desk, tmp_path):
    src, work = tmp_path / "base.impasto", tmp_path / "old.impasto"
    call(desk, "save", dest=src)
    original = Canvas.open(src).version
    call(desk, "agentDraft", dest=work)
    draft = Canvas.open(work)
    draft.undo()
    draft.fill("red")
    draft.save(work)
    with pytest.raises(ConflictError):
        call(desk, "agentFinish", dest=work)
    assert Canvas.open(src).version == original


@pytest.mark.parametrize("explicit", [False, True])
def test_reload_reuses_only_unchanged_paint_and_preserves_selection_preview(tmp_path, explicit):
    source = tmp_path / "灯塔.impasto"
    doc = Canvas(840, 630)
    doc.fill("midnightblue")
    doc.layer("灯")
    mark = doc.stroke([(120, 103), (300, 260)], "orange", 29)
    doc.layer("浪")
    doc.stroke([(4, 400), (810, 410)], "white", 15)
    doc.save(source)
    desk = Studio(tmp_path)
    opened = desk.request("open", "a", path=source)
    before = desk.sessions["a"].doc
    key = before.layers()[0]["id"]
    original = before._renderer.cache[key][1]
    path = source
    if explicit:
        path = tmp_path / "draft.impasto"
        draft = call(desk, "agentDraft", dest=path, attach=True, box=[100, 100, 152, 127])
        np.testing.assert_array_equal(rgba(draft["preview"]), doc.read((100, 100, 152, 127)))
        assert draft["size"] == doc.size
    edit = Canvas.open(path)
    edit.update(mark, color="yellow")
    edit.save(path)
    data = call(desk, "agentFinish" if explicit else "reload", dest=path)
    np.testing.assert_array_equal(rgba(data["image"]), edit.read())
    assert [n["name"] for n in data["layers"] if "thumb" in n] == ["灯"]
    assert desk.sessions["a"].doc._renderer.cache[key][1] is original
    assert data["revision"] != opened["revision"]
    assert call(desk, "status") == {"changed": False}
    np.testing.assert_array_equal(Canvas.open(source).read(), edit.read())


def test_agent_rejects_tampered_pages_without_losing_the_previous_view(desk, tmp_path):
    import sqlite3

    paint(desk, "a")
    src, work = tmp_path / "base.impasto", tmp_path / "edit.impasto"
    call(desk, "save", dest=src)
    original = Canvas.open(src)
    assert call(desk, "agentDraft", dest=work)["preview"] is None
    edit = Canvas.open(work)
    edit.layer("Extra")
    edit.save(work)
    db = sqlite3.connect(work)
    try:
        db.execute("UPDATE objects SET data=x'03' WHERE kind='page'")
        db.commit()
    finally:
        db.close()
    with pytest.raises(ValueError):
        call(desk, "agentFinish", dest=work)
    np.testing.assert_array_equal(desk.sessions["a"].doc.read(), original.read())
    np.testing.assert_array_equal(Canvas.open(src).read(), original.read())


def test_replay_estimates_pace_from_revision_times(desk):
    from dataclasses import replace

    doc = desk.sessions["a"].doc
    doc._history[doc.version] = replace(doc._history[doc.version], created="2026-01-01T00:00:00Z")
    doc.strokes([[(10, 10), (12, 15)]] * 60, "red", 2)
    doc._history[doc.version] = replace(
        doc._history[doc.version], created="2026-01-01T00:00:00.200Z"
    )
    t = Timeline(doc)
    assert t.pace[-1] == (t.count - 60, t.count, 300)
    doc._history[doc.version] = replace(doc._history[doc.version], created="2026-01-02T00:00:00Z")
    assert not Timeline(doc).pace


def test_replay_uses_actual_submission_times_inside_an_edit(monkeypatch):
    from impasto import document

    doc = Canvas(32, 32)
    stamps = iter([2000, 2070, 7070])
    monkeypatch.setattr(
        document, "time", type("Clock", (), {"time_ns": lambda: next(stamps) * 1000})
    )
    with doc.edit():
        doc.stroke([(1, 1)])
        doc.stroke([(3, 1)])
        doc.strokes([[(8, 2)], [(9, 15)]], "green")
    t = Timeline(doc)
    assert t.clock == [(0, 1, 0), (1, 2, 70), (2, 4, 5000)]


def test_replay_duration_survives_bursts_layer_changes_and_reopen(desk, tmp_path, monkeypatch):
    from impasto import document

    doc = Canvas(32, 32)
    times = iter([1, 1, 1, 61_000_001, 121_000_001])
    with monkeypatch.context() as patch:
        patch.setattr(document, "time", type("Clock", (), {"time_ns": lambda: next(times) * 1000}))
        with doc.edit():
            doc.stroke([(1, 2)])
            doc.strokes([[(2, 2)], [(3, 2)]], "red")
            doc.stroke([(4, 2)])
        doc.layer("远山")
        doc.stroke([(5, 2)])
        doc.stroke([(6, 2)])
    path = tmp_path / "timed.photomind"
    doc.save(path)
    timeline = Timeline(doc)
    assert list(timeline.iter_clock(grouped=True)) == [
        (0, 4, 0),
        (5, 6, 61_000_000),
        (6, 7, 60_000_000),
    ]
    direct = playback_info(timeline)
    assert "clock" not in vars(timeline)
    assert timeline.clock == [
        (0, 1, 0),
        (1, 3, 0),
        (3, 4, 0),
        (5, 6, 61_000_000),
        (6, 7, 60_000_000),
    ]
    assert timeline.clock is timeline.clock
    desk.request("open", "b", path=path)
    tape = call(desk, "timeline", doc="b")
    assert tape["clock"] == direct["clock"]
    assert tape["elapsedUs"] == 121_000_000
    assert tape["marks"] == 6
    assert tape["clock"] == [[0, 4, 0], [4, 6, 61_000_000], [6, 7, 60_000_000]]
    assert sum(delay for _, _, delay in tape["clock"]) == tape["elapsedUs"]
    assert "pace" not in tape
    for i in (1, 3, 4, tape["count"]):
        frame = call(desk, "frame", doc="b", index=i)
        np.testing.assert_array_equal(rgba(frame["image"]), np.asarray(Timeline(doc).frame(i)[1]))


@pytest.mark.parametrize("stamps", [(5, 5), (6, 3)])
def test_replay_does_not_claim_a_duration_for_missing_or_reversed_time(stamps, monkeypatch):
    from impasto import document

    times = iter(stamps)
    doc = Canvas(32, 32)
    monkeypatch.setattr(
        document, "time", type("Clock", (), {"time_ns": lambda: next(times) * 1000})
    )
    doc.stroke([(1, 1)])
    doc.stroke([(1, 2)])
    assert "elapsedUs" not in playback_info(Timeline(doc))


@pytest.mark.parametrize("recorded", [0, 2])
def test_replay_missing_or_mismatched_stamps_break_only_the_current_chain(recorded):
    from dataclasses import replace

    from impasto.model import STAMP

    doc = Canvas(32, 32)
    for i, (n, us) in enumerate([(1, 40), (recorded, 300), (1, 41), (1, 70)]):
        doc.stroke([(1, i + 1)])
        doc._history[doc.version] = replace(
            doc._history[doc.version], timing=STAMP.pack(n, us) if n else b""
        )
    timeline = Timeline(doc)
    info = playback_info(timeline)
    assert "elapsedUs" not in info
    assert info["clock"] == [[0, 1, 0], [2, 3, 0], [3, 4, 29]]
    assert timeline.clock == [(0, 1, 0), (2, 3, 0), (3, 4, 29)]
