"""A reference palette is a temporary choice of pigments, never a hidden edit."""

import json

import numpy as np
import pytest
from impasto import Canvas, ConflictError
from impasto.bridge import Workspace, reference
from impasto.cli import main
from impasto.match import reference_palette
from impasto.playback import Timeline
from PIL import Image

GRAY = (116, 116, 116, 255)
WARM = (130, 116, 104)
COOL = (107, 122, 135)


def warm():
    return Image.new("RGB", (18, 57), WARM)


def test_scoped_palette_never_reads_existing_paint_and_keeps_history(monkeypatch, tmp_path):
    c = Canvas(200, 85)
    master = c.fill(GRAY)
    original = c.version
    path = tmp_path / "ref.png"
    warm().save(path)

    def forbidden(*args, **kwargs):
        pytest.fail("applying a palette must not render or inspect existing paint")

    with monkeypatch.context() as patch:
        for name in ("read", "snapshot", "image", "match_colors", "draft"):
            patch.setattr(Canvas, name, forbidden)
        with c.reference_palette(path), c.edit("Warm highlights"):
            path.unlink()
            c.layer("Ink")
            mark = c.stroke([(0, 12), (193, 16)], GRAY, 8, brush="wet_oil", secondary=GRAY[:3])
            stamps = c.strokes([[[24, 30]], [[120, 72]]], [GRAY, GRAY[:3] + (76,)], 8)
            solid = c.polygon([(1, 5), (10, 5), (2, 40)], GRAY)
            ramp = c.gradient((0, 0), (120, 0), GRAY, GRAY)
            shade = c.shade((0, 0), (15, 75), [GRAY, GRAY])
            copy = c.duplicate([master])[0]
            c.tag("highlight", [mark, *stamps])
    ink = c.inspect(mark)
    tint = ink["color"]
    assert tint[0] > tint[1] > tint[2] and tint[3] == 255
    assert ink["brush"].secondary == tint[:3]
    assert c.inspect(stamps[0])["color"] == c.inspect(solid)["color"] == tint
    assert c.inspect(stamps[1])["color"] == tint[:3] + (76,)
    assert c.inspect(ramp)["args"][2:4] == (tint, tint)
    assert [v for _, v in c.inspect(shade)["stops"]] == [tint, tint]
    assert c.inspect(copy)["args"] == c.inspect(master)["args"]
    assert c.inspect(master)["args"][2] == GRAY
    assert len(c.history()) == 3 and Timeline(c).marks == 8
    result = c.read()
    target = tmp_path / "handoff.photomind"
    c.save(target)
    reopened = Canvas.open(target)
    np.testing.assert_array_equal(result, reopened.read())
    assert reopened.tags()["highlight"] == (mark, *stamps)
    assert reopened.undo() == original
    assert reopened.redo() == c.version
    reopened.update(mark, color=GRAY)
    assert reopened.inspect(mark)["color"] == GRAY


def test_artist_can_protect_accents_and_identical_colors_have_one_answer():
    reference = warm()
    reference.paste(COOL, (0, 0, 18, 20))
    a = reference_palette(reference, 1)
    b = reference_palette(reference.transpose(Image.Transpose.FLIP_TOP_BOTTOM), 1)
    half = reference_palette(reference, 0.5)
    for rgb in (GRAY, WARM, COOL, (110, 112, 105, 0), (255, 0, 0), (2, 80, 252, 234)):
        assert a(rgb) == b(rgb)
        assert a(rgb)[3:] == rgb[3:]
        for start, mid, end in zip(rgb, half(rgb), a(rgb), strict=True):
            assert abs(mid - start) <= abs(end - start) <= 12
            assert 0 <= end <= 255
    assert a((255, 0, 0)) == (255, 0, 0)
    assert a(GRAY[:3] + (0,)) == GRAY[:3] + (0,)
    assert reference_palette(warm(), 1)(WARM) == WARM


def test_restore_after_nested_scopes_errors_and_drafts():
    c = Canvas(70, 52)
    with c.reference_palette(warm()):
        first = c.fill(GRAY)
        with c.reference_palette(Image.new("RGB", (7, 1), COOL)):
            assert c.inspect(c.fill(GRAY))["args"][2][2] > GRAY[2]
        with c.reference_palette("missing.jpg", amount=0):
            assert c.inspect(c.fill(GRAY))["args"][2] == GRAY
        draft = c.draft()
        assert draft.inspect(draft.fill(GRAY))["args"][2] == GRAY
        with pytest.raises(ValueError), c.reference_palette(warm()), c.edit():
            c.stroke([], GRAY)
        second = c.fill(GRAY)
    assert c.inspect(first)["args"] == c.inspect(second)["args"]
    assert c.inspect(c.fill(GRAY))["args"][2] == GRAY


def test_generated_relief_uses_adjusted_body_while_original_pixels_and_erasers_survive():
    guided, manual = Canvas(100, 61), Canvas(100, 61)
    path = [(8, 20), (88, 25)]
    tint = reference_palette(warm(), 1)
    for doc in (guided, manual):
        doc.write(Image.new("RGB", (100, 61), GRAY[:3]))
    with guided.reference_palette(warm()):
        guided.impasto(path, GRAY, 10, secondary=GRAY[:3])
        guided.relief_stroke(path, GRAY, 9, secondary=GRAY[:3])
        erase = guided.stroke(path, GRAY, 5, mode="erase")
        assert guided.inspect(erase)["color"] == GRAY
        guided.write(Image.new("RGB", (7, 6), GRAY[:3]))
    manual.impasto(path, tint(GRAY), 10, secondary=tint(GRAY[:3]))
    manual.relief_stroke(path, tint(GRAY), 9, secondary=tint(GRAY[:3]))
    manual.stroke(path, GRAY, 5, mode="erase")
    np.testing.assert_array_equal(guided.read(), manual.read())
    with guided.reference_palette(warm()):
        guided.layer("Cut", mode="erase")
        assert guided.inspect(guided.fill(GRAY))["args"][2] == GRAY


def test_overpaint_samples_existing_paint_exactly_once():
    guided = Canvas(80, 62)
    guided.fill(GRAY)
    manual = guided.draft()
    with guided.reference_palette(warm()):
        ids = guided.overpaint(sizes=[10], budget=24, variation=0, seed=9)
    other = manual.overpaint(sizes=[10], budget=24, variation=0, seed=9)
    assert ids
    for a, b in zip(ids, other, strict=True):
        assert guided.inspect(a)["color"] == manual.inspect(b)["color"]
    np.testing.assert_array_equal(guided.read(), manual.read())


def test_workspace_guards_retry_and_cross_session_acceptance(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    warm().save("color.png")
    ws = Workspace(tmp_path)
    file = "work.photomind"
    base = ws.create(file, 130, 100)["revision"]
    assert "paint" in reference("reference_palette")["reference_palette"]["actions"]
    action = {
        "reference_palette": "color.png",
        "paint": [{"op": "stroke", "path": [[50, 45]], "color": GRAY, "size": 15, "as": "a"}],
    }
    initial = (tmp_path / file).read_bytes()
    for bad in (
        dict(action, reference_palette="../color.png"),
        dict(action, reference_palette=file),
        dict(action, amount=True),
        dict(action, paint=action),
        dict(action, unknown=1),
        dict(action, paint=[*action["paint"], {"op": "missing"}]),
    ):
        with pytest.raises(ValueError):
            ws.apply(file, base, bad)
    assert (tmp_path / file).read_bytes() == initial
    with pytest.raises(ConflictError):
        ws.apply(file, "wrong", dict(action, reference_palette="absent.png"))
    receipt = ws.apply(file, base, action, batch={"request_id": "generate-1"})
    retry = ws.apply(file, base, action, batch={"request_id": "generate-1"})
    assert retry["batch"]["replayed"] and retry["revision"] == receipt["revision"]
    rev = receipt["revision"]
    assert Canvas.open(file).inspect(receipt["refs"]["a"])["color"] != GRAY
    cmd = [
        "stage-edit",
        file,
        "alt.photomind",
        "review.png",
        "--base",
        rev,
        "--json",
        json.dumps({"actions": action}),
    ]
    assert main(cmd) == 0
    assert json.loads(capsys.readouterr().out)["reference_palette"] == {"amount": 1}
    (tmp_path / "color.png").unlink()
    assert Canvas.open(file).version == rev
    Workspace(tmp_path).accept(file, "alt.photomind", rev)
    assert Timeline(Canvas.open(file)).marks == 2


def test_reference_validation_and_empty_input_do_not_mutate():
    c = Canvas(85, 62)
    base = c.version
    for image, amount in [(Image.new("RGBA", (9, 8)), 1), (warm(), -1), (warm(), float("nan"))]:
        with pytest.raises(ValueError), c.reference_palette(image, amount=amount):
            pytest.fail("invalid palette accepted")
    assert c.version == base
