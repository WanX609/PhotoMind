import json
import sqlite3
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

import numpy as np
import pytest
from impasto import Brush, Canvas, ConflictError, storage
from impasto.bridge import Workspace, reference
from impasto.exporting import publish
from PIL import Image


@pytest.fixture
def ws(tmp_path):
    files = Workspace(tmp_path)
    files.create("a.impasto", 100, 64)
    return files


def test_brief_info_only_reads_current_headers_and_retains_editing_flags(tmp_path, monkeypatch):
    doc = Canvas(40, 48)
    base = doc.active
    group = doc.group("前景", opacity=0.5)
    leaf = doc.layer("草", parent=group, mode="multiply")
    key = doc.stroke([(2, 4), (30, 20)], "green", 4)
    doc.tag("subject", key)
    doc.configure(leaf, mask=np.ones((48, 40), dtype="u1"), locked=True, alpha_lock=True)
    doc.configure(group, visible=False)
    doc.adjustment("光照", "brightness", 0.8)
    doc.resize(64, 56, mode="canvas", ppi=240)
    doc.activate(base)
    name = "test.photomind"
    doc.save(tmp_path / name)
    workspace = Workspace(tmp_path, resident=True)
    full = workspace.info(name)
    brief = doc.summary(brief=True)
    assert [r["id"] for r in brief["layers"]] == [r["id"] for r in full["layers"]]
    assert brief["layers"][0] == {"id": base, "name": "Paint"}
    assert brief["layers"][1] == {
        "id": group,
        "name": "前景",
        "group": True,
        "opacity": 0.5,
        "visible": False,
    }
    assert brief["layers"][2] == {
        "id": leaf,
        "name": "草",
        "parent": group,
        "mode": "multiply",
        "locked": True,
        "alpha_lock": True,
        "mask": True,
    }
    assert brief["layers"][3]["adjustment"] == ("brightness", 0.8)
    assert brief["tags"] == ["subject"] and "tag_ids" not in brief
    assert (
        workspace.info(name, brief=True, recent=2)["recent"]
        == workspace.info(name, recent=2)["recent"]
    )
    assert workspace.info(name, brief=True, brushes=True)["brushes"] == doc.brush_usage()
    with monkeypatch.context() as m:
        read = storage._packed
        kinds = []

        def trace(db, key, kind):
            kinds.append(kind)
            return read(db, key, kind)

        m.setattr(storage, "_packed", trace)
        assert workspace.info(name, brief=True) == brief
        assert kinds == ["state"] + ["layer"] * 4
        assert workspace.info(name, brief=True, tags=True)["tags"] == {"subject": (key,)}
    assert workspace.info(name) == full
    doc.undo()
    doc.save(tmp_path / name)
    assert workspace.info(name, brief=True) == doc.summary(brief=True)
    with pytest.raises(ConflictError):
        workspace.apply(name, brief["revision"], [{"op": "fill", "color": "red"}])


@pytest.mark.parametrize("damage", ["layer", "revision", "brush"])
def test_brief_info_checks_its_dependencies_and_never_authorizes_a_damaged_edit(tmp_path, damage):
    name = "guard.photomind"
    doc = Canvas(24, 18)
    doc.stroke([(5, 9)], "red")
    doc.save(tmp_path / name)
    with sqlite3.connect(tmp_path / name) as db:
        if damage == "revision":
            db.execute("UPDATE revisions SET digest='bad' WHERE id=?", (doc.version,))
        else:
            db.execute("DELETE FROM objects WHERE kind=?", (damage,))
    workspace = Workspace(tmp_path, resident=True)
    if damage == "brush":
        assert workspace.info(name, brief=True)["revision"] == doc.version
    else:
        with pytest.raises(ValueError):
            workspace.info(name, brief=True)
    before = (tmp_path / name).read_bytes()
    with pytest.raises(ValueError):
        workspace.apply(name, doc.version, [{"op": "fill", "color": "blue"}])
    assert before == (tmp_path / name).read_bytes()


def test_revision_poll_reads_no_marks_and_honors_external_undo(tmp_path, monkeypatch):
    path = tmp_path / "poll.photomind"
    doc = Canvas(80, 60)
    head = doc.version
    doc.save(path)
    ws = Workspace(tmp_path, resident=True)
    expected = ws.look(path.name, since=head)[0]

    def poll():
        return ws.look(path.name, since=head, skip_unchanged=True)

    with monkeypatch.context() as m:
        m.setattr(Canvas, "open", lambda *a, **kw: pytest.fail("poll opened for editing"))
        assert poll() == ({**expected, "unchanged": True}, None)
        with pytest.raises(ValueError, match="size"):
            ws.look(path.name, since=head, size=0, skip_unchanged=True)
    doc.stroke([(13, 33)], "red", 5)
    doc.save()
    changed, image = poll()
    assert changed["changes"]["count"] and image.startswith(b"\x89PNG")
    doc.undo()
    doc.save()
    assert poll() == ({**expected, "unchanged": True}, None)
    doc.layer("transparent")
    doc.save()
    assert poll()[0]["unchanged"]
    assert ws.look(path.name, since=doc.version, mode="mirror")[1]
    assert ws.look(path.name, since=doc.version, boxes=[(0, 0, 5, 6)])[1]
    with sqlite3.connect(path) as db:
        db.execute("UPDATE revisions SET digest='bad' WHERE id=?", (doc.version,))
    with pytest.raises(ValueError, match="checksum"):
        ws.look(path.name, since=doc.version, skip_unchanged=True)


@pytest.mark.parametrize("legacy", [True, False])
def test_indexed_info_matches_canvas_with_sparse_pages_and_history(tmp_path, monkeypatch, legacy):
    path = tmp_path / "details.photomind"
    doc = Canvas(40, 40)
    ids = doc.strokes([[(i % 40, 2)] for i in range(70)], "red", 4)
    doc.delete(ids[2:6])
    doc.name_version(doc.version, "first pass")
    doc.tag("loop", ids[8:])
    doc.configure(mask=np.full((40, 40), 100, dtype="u1"))
    layer = doc.layer("ink")
    doc.stroke([(22, 9)], "gold")
    doc.activate(doc.layers()[0]["id"])
    doc.resize(45, 45, mode="canvas")
    doc.activate(layer)
    doc.undo()
    doc.save(path)
    if legacy:
        with sqlite3.connect(path) as db:
            m = storage._metadata(db)[1]
            del m["layer_counts"]
            raw = storage._json(m)
            db.execute(
                "UPDATE current SET manifest=?,digest=?", (raw, storage._hash("manifest", raw))
            )
    ws = Workspace(tmp_path)
    full = doc.summary()
    full["tags"] = doc.tags()
    full["recent"] = [
        {"revision": k, "label": doc.version_title(k)} for k in doc.recent_versions(32)
    ]
    assert full["redo"] and full["layers"][0]["count"] == 66
    read = storage._packed
    kinds = set()

    def trace(db, key, kind):
        kinds.add(kind)
        return read(db, key, kind)

    monkeypatch.setattr(storage, "_packed", trace)
    assert ws.history(path.name, limit=5) == {"revision": doc.version, "history": doc.history(5)}
    assert not kinds
    assert ws.tags(path.name) == {"revision": doc.version, "tags": doc.tags()}
    assert kinds == {"layer", "state"}
    assert ws.info(path.name, recent=32, tags=True) == full
    assert kinds == ({"layer", "state", "block", "page"} if legacy else {"layer", "state"})
    kinds.clear()
    assert ws.info(path.name, recent=32, brief=True) == {
        **doc.summary(brief=True),
        "recent": full["recent"],
    }
    assert kinds == {"layer", "state"}


def test_resident_legacy_counts_recheck_packed_pages_and_yield_to_decoded_pages(
    tmp_path, monkeypatch
):
    doc = Canvas(40, 40)
    doc.strokes([[(i % 40, 2)] for i in range(285)], "red", 4)
    path = tmp_path / "legacy.photomind"
    doc.save(path)
    with sqlite3.connect(path) as db:
        m = storage._metadata(db)[1]
        del m["layer_counts"]
        raw = storage._json(m)
        db.execute("UPDATE current SET manifest=?,digest=?", (raw, storage._hash("manifest", raw)))

    ws = Workspace(tmp_path, resident=True)
    unpack = storage._unpack
    pages = []

    def trace(data, key, kind):
        if kind == "page":
            pages.append(key)
        return unpack(data, key, kind)

    monkeypatch.setattr(storage, "_unpack", trace)
    expected = doc.summary()
    assert ws.info(path.name) == expected
    assert len(pages) == len(ws._cache.page_counts) == 3
    assert not ws._cache.objects and not ws._cache.layers
    pages.clear()
    assert ws.info(path.name) == expected
    assert not pages
    with sqlite3.connect(path) as db:
        key, packed = db.execute(
            "SELECT digest,data FROM objects WHERE kind='page' LIMIT 1"
        ).fetchone()
        db.execute("UPDATE objects SET data=? WHERE digest=?", (packed + b"!", key))
    with pytest.raises(ValueError, match="corrupt page"):
        ws.info(path.name)
    with sqlite3.connect(path) as db:
        db.execute("UPDATE objects SET data=? WHERE digest=?", (packed, key))
    assert ws.open(path.name).summary() == expected
    assert ws._cache.objects and not ws._cache.page_counts
    pages.clear()
    assert ws.info(path.name) == expected
    assert not pages


def test_reference_actions_aliases_and_history(ws):
    base = ws.info("a.impasto")["revision"]
    edit = reference()["example"]
    edit.update(base=base)
    result = ws.apply("a.impasto", **edit)
    doc = ws.open("a.impasto")
    key = result["refs"]["glint"]
    assert result["active"] == result["refs"]["light"]
    assert ws.info("a.impasto", tags=True)["tags"] == {"Highlight": (key,)}
    assert doc.inspect(key)["layer"] == doc.active
    rev = doc.version
    assert len(doc.history()) == 2
    assert doc.undo() == base and len(doc.layers()) == 1
    with pytest.raises(ConflictError):
        ws.navigate("a.impasto", "undo", base)
    restored = ws.navigate("a.impasto", "restore", rev, revision=base)
    assert restored["history"] == 3 and restored["revision"] != base
    assert ws.history("a.impasto", limit=1)["history"][0]["restored_from"] == base


def test_all_or_nothing_and_invalid_operations(ws):
    data = ws.root / "a.impasto"
    digest = sha256(data.read_bytes()).digest()
    head = ws.info(data.name)["revision"]
    first = {"op": "layer", "name": "底色", "as": "base"}
    for action in [
        {"op": "delete", "ids": "$missing"},
        {"op": "open", "path": "secret.impasto"},
        {"op": "save", "path": "other.impasto"},
        {"op": "__init__"},
        {"op": "stroke", "path": [[1, 2]], "layer": "$unknown"},
        first,
        {"op": "stroke", "path": [[3, 4]], "brush_file": "../bad.brush"},
        {"op": "configure", "visible": "false"},
        {"op": "fill", "color": "badcolor"},
    ]:
        with pytest.raises(ValueError):
            ws.apply(data.name, head, [first, action])
    with pytest.raises(ConflictError):
        ws.create(data.name, 32, 32)
    with pytest.raises(ValueError):
        ws.create("other.impasto", 32, 32, actions=[first, first])
    assert not (ws.root / "other.impasto").exists()
    assert sha256(data.read_bytes()).digest() == digest


def test_discover_tags_and_edit_by_name(ws):
    f = "a.impasto"
    first = ws.apply(f, ws.info(f)["revision"], reference()["example"]["actions"])
    named = ws.info(f)["tag_ids"]["Highlight"]
    assert named == [first["refs"]["glint"]]
    assert tuple(named) == ws.tags(f, "Highlight")["tags"]["Highlight"]
    ws.apply(f, first["revision"], [reference()["tag_selection"]])
    assert ws.inspect(f, named[0])["points"][0][:2] == [38, 43]
    with pytest.raises(ValueError, match="unknown tag"):
        ws.apply(f, ws.info(f)["revision"], [{"op": "delete", "ids": {"tag": "absent"}}])


def test_frames_sampling_and_stale_writes(ws):
    f = "a.impasto"
    meta, _ = ws.preview(f, size=20, box=[10, 20, 90, 60])
    frame, base = meta["frame"], meta["revision"]
    assert frame["size"] == (20, 10)
    ink = {
        "op": "strokes",
        "paths": [[[5, 4, 1]], [[11, 5, 1]]],
        "frame": frame,
        "colors": "red",
        "sizes": 4,
        "as": "pair",
    }
    r = ws.apply(f, base, [ink, {"op": "tag", "name": "pair", "ids": ["$pair"]}])
    doc = ws.open(f)
    assert doc.sample(30, 36) == doc.sample(54, 40) == (255, 0, 0, 255)
    assert r["refs"]["pair"] == list(doc.tags()["pair"])
    assert doc.inspect(doc.tags()["pair"][0])["size"] == 4
    with pytest.raises(ConflictError):
        ws.apply(f, r["revision"], [ink])
    with pytest.raises(ConflictError):
        ws.sample(f, [[5, 4]], frame=frame)
    assert ws.sample(f, [[5, 4]], frame=frame, revision=base)["rgba"][0][3] == 0
    with pytest.raises(ValueError):
        ws.sample(f, [[20, 2]], frame=frame, revision=base)
    larger, _ = ws.preview(f, size=160, box=[10, 20, 90, 60])
    assert larger["scale"] == (0.5, 0.5)
    values = ws.sample(f, [[40, 32], [88, 40]], frame=larger["frame"])
    assert values["rgba"] == [[255, 0, 0, 255]] * 2
    assert ws.changes(f, before=base, box=[0, 0, 10, 10])["count"] == 0


def test_batch_retry_receipt_and_manual_changes(ws):
    f = "a.impasto"
    base = ws.info(f)["revision"]
    batch = {"request_id": "first"}
    actions = [{"op": "stroke", "path": [[10, 10]], "size": 5}]
    one = ws.apply(f, base, actions, batch=batch)
    again = ws.apply(f, base, actions, batch=batch)
    assert again["batch"]["replayed"]
    assert one["results"] == again["results"] and one["revision"] == again["revision"]
    with pytest.raises(ConflictError, match="different content"):
        ws.apply(f, base, [{**actions[0], "color": "gold"}], batch=batch)
    with pytest.raises(ConflictError):
        ws.apply(f, base, actions)
    mark = one["results"][0]
    mod = ws.apply(f, one["revision"], [{"op": "update", "ids": mark, "size": 9}])
    retry = ws.apply(f, base, actions, batch=batch)
    assert retry["revision"] == mod["revision"] and retry["batch"]["revision"] == one["revision"]
    replace = {"replace": one["batch"]["id"]}
    with pytest.raises(ConflictError):
        ws.apply(f, mod["revision"], actions, batch=replace)
    with pytest.raises(ValueError):
        ws.apply(f, mod["revision"], actions, batch={**replace, "overwrite": "false"})
    ws.apply(f, mod["revision"], actions, batch={**replace, "overwrite": True})
    assert len(ws.operations(f)["operations"]) == 1
    assert ws.open(f).undo() == mod["revision"]


def test_omissions_hidden_and_overlapping_marks(tmp_path):
    c = Canvas(32, 32)
    low = c.fill("navy")
    c.layer("middle")
    red = c.stroke([(10, 10)], "red", 10)
    hidden = c.layer("hidden")
    c.fill("green")
    c.configure(hidden, visible=False)
    head = c.version
    rg = c.probe(10, 10, limit=1)
    assert rg["candidates"] == 3 and rg["next"] == 1
    assert not rg["tested"][0]["changed"]
    tests = c.probe(10, 10, limit=2, offset=1)
    assert [op["id"] for op in tests["tested"]] == [red, low]
    assert [op["changed"] for op in tests["tested"]] == [True, False]
    assert tests["tested"][0]["without_rgba"] == (0, 0, 128, 255)
    assert c.version == head and tests["next"] is None
    assert c.probe(31, 31, layer=hidden)["tested"][0]["changed"] is False
    with pytest.raises(ValueError):
        c.probe(1, 1, limit=0)
    assert c.view(without=[red]).sample(10, 10) == (0, 0, 128, 255)


def test_custom_brush_and_page_limits(ws):
    f = "a.impasto"
    Brush.preset("oil").save(ws.root / "paint.brush")
    marks = {
        "op": "strokes",
        "paths": [[[i, 5], [i + 1, 7]] for i in range(40)],
        "colors": "lime",
        "sizes": 6,
        "brush_file": "paint.brush",
        "as": "marks",
    }
    s = ws.apply(f, ws.info(f)["revision"], [marks])
    assert s["refs"]["marks"]["count"] == 40
    first = ws.operations(f, limit=8)
    assert first["next"] == 8
    last = ws.operations(f, limit=32, offset=first["next"])
    assert last["next"] is None and last["operations"][-1]["id"] == s["refs"]["marks"]["last"]
    mark = ws.inspect(f, s["refs"]["marks"]["first"], limit=1)
    assert mark["point_count"] == 2 and mark["next"] == 1
    assert mark["brush"]["bristles"] == Brush.preset("oil").bristles
    with pytest.raises(ValueError):
        ws.operations(f, limit=4096)
    with pytest.raises(ValueError):
        ws.probe(f, 1, 5, limit=65)


def test_brush_file_reuses_one_validated_tip_only_within_the_action_list(ws, monkeypatch):
    name = "a.impasto"
    base = ws.info(name)["revision"]
    path = ws.root / "test.brush"
    Brush.preset("oil").save(path)
    step = {"op": "stroke", "path": [[8, 9]], "color": "gold", "brush_file": path.name}
    loads = []
    load = Brush.load

    def track(file):
        loads.append(file)
        return load(file)

    monkeypatch.setattr(Brush, "load", track)
    with pytest.raises(ValueError, match=r"actions\[1\].*relative file path"):
        ws.apply(name, base, [step, dict(step, brush_file="../test.brush")])
    assert ws.info(name)["revision"] == base
    loads.clear()
    first = ws.apply(name, base, [step] * 16)
    assert loads == [path]
    Brush.preset("ink").save(path)
    second = ws.apply(name, first["revision"], [step])
    assert loads == [path, path]
    for result, preset in [(first, "oil"), (second, "ink")]:
        mark = ws.inspect(name, result["results"][0])
        assert mark["brush"]["bristles"] == Brush.preset(preset).bristles


@pytest.mark.parametrize(
    "path",
    [
        "../a.impasto",
        "sub/../a.impasto",
        r"..\a.impasto",
        "C:bad.impasto",
        "/a.impasto",
        "a:stream.impasto",
        "nul.impasto",
        "COM1.impasto",
        r"\\server\test.impasto",
        "unsafe.py",
    ],
)
def test_directory_boundary(ws, path):
    with pytest.raises(ValueError):
        ws.path(path)


def test_link_boundary(tmp_path, request):
    root = tmp_path / "inside"
    root.mkdir()
    files = Workspace(root)
    outside = tmp_path / "other.impasto"
    outside.write_bytes(b"untouched")
    hard = root / "hard.impasto"
    hard.hardlink_to(outside)
    with pytest.raises(ValueError):
        files.path(hard.name)
    link = root / "link"
    try:
        link.symlink_to(tmp_path, target_is_directory=True)
    except OSError:
        return  # Windows installations without permission to create symbolic links.
    request.addfinalizer(link.unlink)
    with pytest.raises(ValueError):
        files.path("link/other.impasto")


def test_exclusive_export_publication(tmp_path):
    out = tmp_path / "result.png"

    def interrupted(stream):
        stream.write(b"paint")
        out.write_bytes(b"created concurrently")

    with pytest.raises(FileExistsError):
        publish(out, interrupted, False)
    assert out.read_bytes() == b"created concurrently"
    assert list(tmp_path.iterdir()) == [out]
    canvas = Canvas(5, 5)
    with pytest.raises(FileExistsError):
        canvas.export(out, overwrite=False)
    canvas.export(out, overwrite=True)
    with Image.open(out) as im:
        np.testing.assert_array_equal(im, canvas.read())


def test_cli_uses_utf8_json_and_conflict_exit_codes(tmp_path):
    f = str(tmp_path / "初夏.impasto")

    def cli(*args, data=None, code=0):
        process = subprocess.run(
            [sys.executable, "-m", "impasto", *args],
            check=False,
            capture_output=True,
            timeout=20,
            input=data,
            encoding="utf-8",
        )
        assert process.returncode == code, process.stderr
        assert not (process.stdout if code else process.stderr)
        return json.loads(process.stderr if code else process.stdout)

    base = cli("new", f, "120", "60")["revision"]
    req = json.dumps(
        [{"op": "layer", "name": "水面"}, {"op": "fill", "color": "silver"}], ensure_ascii=False
    )
    saved = cli("apply", f, "--base", base, data=req)
    assert cli("apply", f, "--base", base, data=req, code=3)["error"] == "ConflictError"
    assert cli("info", f)["layers"][-1]["name"] == "水面"
    outline = cli("info", f, "--brief")
    assert outline["revision"] == saved["revision"]
    assert outline["layers"][-1] == {"id": saved["active"], "name": "水面"}
    img = tmp_path / "crop.png"
    meta = cli("preview", f, str(img), "--box", "10", "15", "60", "55", "--size", "100")
    assert meta["frame"]["size"] == [100, 80]
    assert cli("sample", f, "0", "0", "--frame", json.dumps(meta["frame"]))["points"] == [[10, 15]]
    assert cli("undo", f, "--base", saved["revision"])["revision"] == base
    assert cli("redo", f, "--base", base)["revision"] == saved["revision"]
    copy = str(tmp_path / "接手.photomind")
    report = cli("preflight", f, "photomind", "--policy", "compact")
    assert report["project_format"] == 2 and not Path(copy).exists()
    assert cli("export", f, copy, "--policy", "compact")["revision"] == saved["revision"]
    assert cli("info", copy, "--brief") == outline
    assert cli("diff", f, "--before", base)["count"] == 120 * 60
    assert cli("preflight", f, "psd")["ready"]
    assert cli("export", f, str(img), code=1)["error"] == "FileExistsError"
    receipt = cli("export", f, str(img), "--overwrite")
    assert receipt["bytes"] == img.stat().st_size
    assert Path(f).is_file()


def test_bundle_stays_in_workspace_and_never_overwrites(ws):
    with pytest.raises(ValueError):
        ws.export("a.impasto", "../outside", bundle=True)
    for options in ({"layer": "Paint"}, {"overwrite": True}, {"background": "red"}):
        with pytest.raises(ValueError):
            ws.export("a.impasto", "edit", bundle=True, **options)
    saved = ws.export("a.impasto", "edit", bundle=True)
    assert saved["output"] == "edit"
    assert ws.info("edit/edit.photomind")["revision"] == saved["revision"]
    with pytest.raises(FileExistsError):
        ws.export("a.impasto", "edit", bundle=True)


def test_agent_canvas_presets(ws):
    assert reference("canvas")["canvas"]["presets"]["4k"] == (3840, 2160)
    ws.create("wide.impasto", preset="4K")
    assert ws.open("wide.impasto").size == (3840, 2160)
    with pytest.raises(ValueError, match="preset"):
        ws.create("conflict.impasto", 50, 25, preset="hd")
    with pytest.raises(ValueError, match="preset"):
        ws.create("other.impasto", preset="unknown")
