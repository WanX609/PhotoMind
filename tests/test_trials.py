"""Detached and guarded edits must not leak into the live canvas or its save file."""

import io
import json
from hashlib import sha256

import numpy as np
import pytest
from impasto import Canvas, ConflictError
from impasto.bridge import Workspace
from impasto.cli import main
from PIL import Image


def test_draft_separates_history_autosave_cache_and_viewers(tmp_path):
    c = Canvas(317, 211, tile_size=64, parallel=False)
    c.fill("#14233e")
    c.layer("lights")
    with c.batch("stars", request_id="unique") as old:
        c.stroke([(55, 77), (85, 90)], "skyblue", 5)
    beam = c.stroke([(69, 12), (70, 193)], "gold", 4)
    initial = c.version
    c.undo()
    old_img = c.snapshot()
    path = tmp_path / "live.impasto"
    c.autosave(path)
    before = path.read_bytes()
    with c.viewer() as live:
        sequence = live._read(0, -1).seq
        a, b = c.draft(), c.draft()
        assert a.version == b.version == c.version
        assert a.redo() == initial
        assert old_img.changes(a.snapshot())["count"] > 0
        assert a.render_stats()["full"] == 0
        a.update(beam, size=10)
        with b.batch("stars", request_id="unique") as repeated:
            b.stroke([(55, 77), (85, 90)], "skyblue", 5)
        assert repeated.replayed and repeated.id == old.id
        b.layer("Trial only")
        b.fill("crimson")
        assert live._read(0, -1).seq == sequence
        with pytest.raises(ConflictError):
            b.save(path)
        assert path.read_bytes() == before
        b.save(tmp_path / "alternative.impasto")
        alt = Canvas.open(tmp_path / "alternative.impasto")
        assert alt.sample(3, 4) == (220, 20, 60, 255)
        assert old_img.changes(c.snapshot())["count"] == 0
        assert c.redo() == initial and Canvas.open(path).version == initial
        assert c.inspect(beam)["size"] == 4 and a.inspect(beam)["size"] == 10
        assert len(b.layers()) == 3 and len(c.layers()) == 2
    with c.edit("committed only"), pytest.raises(RuntimeError):
        c.draft()


def test_changed_pixel_counts_respect_independent_observation_and_intent():
    c = Canvas(326, 521)
    before = c.snapshot()
    c.stroke([(49, 31), (230, 430)], "red", 28)
    c.stroke([(10, 110), (309, 94)], "blue", 54)
    after = c.snapshot()
    changed = np.any(before.read() != after.read(), axis=-1)
    for box in [(0, 0, 326, 521), (12, 77, 303, 411), (14, 241, 15, 242)]:
        left, top, right, bottom = box
        for intent in [(9, 48, 260, 517), (70, 82, 319, 148), (296, 77, 319, 78)]:
            x, y, r, b = intent
            selected = np.zeros_like(changed)
            selected[y:b, x:r] = True
            actual = before.changes(after, box, within=intent)
            cropped = changed[top:bottom, left:right]
            assert actual["count"] == cropped.sum()
            assert actual["inside"] == (cropped & selected[top:bottom, left:right]).sum()
            assert actual["outside"] == actual["count"] - actual["inside"]


def test_trial_and_masked_commit_match_pixels_including_effects(tmp_path):
    f = "lumen.impasto"
    ws = Workspace(tmp_path)
    init = ws.create(
        f,
        200,
        200,
        [
            {"op": "fill", "color": "navy"},
            {"op": "layer", "name": "star"},
            {"op": "stroke", "path": [[99, 100]], "color": "white", "size": 9, "as": "point"},
            {"op": "filter", "kind": "blur", "amount": 5},
            {"op": "tag", "name": "lamp", "ids": "$point"},
        ],
    )
    base = init["revision"]
    src = tmp_path / f
    digest = sha256(src.read_bytes()).digest()
    actions = [{"op": "update", "ids": {"tag": "lamp"}, "color": "orange"}]
    crop = (93, 94, 105, 106)
    report, _ = ws.preview_edit(f, base, actions, box=crop)
    assert report["preview_only"] and report["revision"] == base
    assert report["changes"]["outside"] > 0
    assert "refs" not in report
    with pytest.raises(ConflictError, match="outside"):
        ws.apply(f, base, actions, within=crop)
    assert sha256(src.read_bytes()).digest() == digest
    wide = (65, 65, 135, 135)
    report, png = ws.preview_edit(f, base, actions, box=wide)
    assert report["changes"]["outside"] == 0
    accepted = ws.apply(f, base, actions, within=wide)
    assert accepted["changes"] == report["changes"]
    with Image.open(io.BytesIO(png)) as preview:
        np.testing.assert_array_equal(ws.open(f).read(wide), preview)
    with pytest.raises(ConflictError):
        ws.preview_edit(f, base, actions)


def test_preview_edit_does_not_consume_request_id(tmp_path):
    ws = Workspace(tmp_path)
    base = ws.create("study.impasto", 31, 33)["revision"]
    payload = {
        "project": "study.impasto",
        "base": base,
        "batch": {"request_id": "batch1"},
        "actions": [{"op": "stroke", "path": [[9, 9]], "size": 5}],
    }
    first, _ = ws.preview_edit(**payload)
    assert first["changes"]["count"] > 0
    assert not ws.apply(**payload)["batch"]["replayed"]
    assert ws.apply(**payload)["batch"]["replayed"]


def test_cli_preview_edit_does_not_write_project(tmp_path, capsys):
    file = tmp_path / "test.impasto"
    meta = Workspace().create(file, 50, 70)
    old = file.read_bytes()
    actions = [{"op": "fill", "color": "#fab006"}]
    args = [str(file), "--base", meta["revision"], "--json", json.dumps(actions)]
    png = str(tmp_path / "preview.png")
    assert main(["preview-edit", args[0], png, *args[1:], "--box", "3", "4", "13", "14"]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["changes"]["outside"] == 3400
    with Image.open(png) as im:
        assert im.size == (10, 10) and im.getpixel((1, 1)) == (250, 176, 6, 255)
    assert main(["apply", *args, "--within", "3", "4", "13", "14"]) == 3
    assert "outside" in json.loads(capsys.readouterr().err)["message"]
    assert file.read_bytes() == old


def test_cli_review_named_panels(tmp_path, capsys):
    path = tmp_path / "panel.impasto"
    ws = Workspace()
    first = ws.create(path, 80, 120)["revision"]
    last = ws.apply(path, first, [{"op": "fill", "color": "red"}])["revision"]
    png = tmp_path / "compare.png"
    assert main(["review", str(path), str(png), first, "HEAD", "--size", "60"]) == 0
    meta = json.loads(capsys.readouterr().out)
    with Image.open(png) as im:
        assert im.size == (84, 60)
        assert im.getpixel((64, 30)) == (255, 0, 0, 255)
    frame = meta["panels"][1]["frame"]
    assert frame["revision"] == last
    assert ws.sample(path, [(20, 30)], frame=frame)["rgba"][0] == (255, 0, 0, 255)
