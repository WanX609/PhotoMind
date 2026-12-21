"""Reference colour correction must preserve marks, external artwork and project ownership."""

import json

import numpy as np
import pytest
from impasto import Canvas, ConflictError
from impasto.bridge import Workspace, reference
from impasto.cli import main
from impasto.match import _lab
from impasto.profiles import srgb_profile
from impasto.psd import linear_profile
from PIL import Image


def test_d65_primary_values():
    # Black, D65 white and sRGB red
    values = _lab(np.array([[0, 0, 0], [1, 1, 1], [1, 0, 0]], dtype=float))
    np.testing.assert_allclose(
        values, [[0, 0, 0], [100, 0, 0], [53.2408, 80.0925, 67.2032]], atol=0.001
    )


def test_color_is_global_even_if_reference_contains_shapes():
    c = Canvas(72, 36)
    first = c.fill("#707070")
    c.layer("Right")
    other = c.polygon([(36, 0), (72, 0), (72, 36), (36, 36)], "#707070")
    image = Image.new("RGB", c.size, "#7e786f")
    image.paste("#897e72", (18, 10, 38, 32))
    c.tag("pair", [first, other])
    result = c.match_colors(image)
    assert result["changed"] and result["marks"] == 2
    assert c.inspect(first)["args"][2] == c.inspect(other)["args"][1]
    assert len(np.unique(c.read().reshape(-1, 4), axis=0)) == 1
    assert c.tags()["pair"] == (first, other)


def test_non_destructive_measure_preview_and_undo(tmp_path):
    doc = Canvas(365, 210)
    with doc.edit():
        doc.gradient((0, 0), (300, 0), "#6d6150", "#9b8b79")
        doc.layer("Clouds")
        mark = doc.stroke(
            [(5, 70), (351, 90)], "#a39889bd", 42, secondary="#908477", brush="wet_oil"
        )
        doc.erase([(310, 0), (310, 134)], 26)
        doc.layer("Mist", mode="screen", opacity=0.18)
        doc.shade((50, 20), (210, 180), ["#423e38", "#555555", "#806e5e"])
        doc.tag("accent", [mark])
    base = doc.version
    original = doc.read()
    old = doc.inspect(mark)
    target = original.copy()
    target[..., 2] += 13
    ref = Image.fromarray(target)
    before = doc.match_colors(ref, amount=0)
    review = doc.match_colors(ref, base=base, preview=True)
    assert review["before"] == before["before"] and review["preview"]
    assert before["marks"] == 0 and review["marks"] == 3
    assert doc.version == base and doc.inspect(mark) == old
    result = doc.match_colors(ref, base=base)
    assert result["base"] == base and result["revision"] == doc.version != base
    assert result["before"]["mean_de76"] > result["candidate"]["mean_de76"]
    assert result["candidate"] == review["candidate"]
    edited = doc.read()
    np.testing.assert_array_equal(edited[..., 3], original[..., 3])
    assert doc.tags()["accent"] == (mark,)
    ink = doc.inspect(mark)
    np.testing.assert_array_equal(ink["points"], old["points"])
    assert ink["color"] != old["color"] and ink["color"][3] == old["color"][3]
    assert ink["brush"].secondary != old["brush"].secondary
    path = tmp_path / "updated.photomind"
    doc.save(path)
    check = Canvas.open(path)
    np.testing.assert_array_equal(check.read(), edited)
    assert check.undo() == base
    np.testing.assert_array_equal(check.read(), original)
    check.redo()
    check.update(mark, color="#123456")
    assert check.inspect(mark)["color"][:3] == (18, 52, 86)


def test_no_contrast_collapse_or_alpha_paint():
    c = Canvas(80, 60)
    c.fill("#404040")
    c.polygon([(40, 0), (80, 0), (80, 60), (40, 60)], "#cccccc")
    target = Image.new("RGB", c.size, "#645c53")
    target.paste("#bfa47c", (40, 0, 80, 60))

    def contrast():
        left, right = c.sample(15, 10), c.sample(70, 15)
        return (np.array(right[:3]) - left[:3]) @ np.array([0.2126, 0.7152, 0.0722])

    before = contrast()
    assert c.match_colors(target)["changed"]
    assert abs(contrast() - before) < 1


def test_hidden_locked_and_foreign_pixels_are_untouched(tmp_path):
    src = Canvas(128, 64)
    src.fill("#a89a72")
    p = tmp_path / "artist.psd"
    src.export(p)
    c = Canvas.open(p)
    image = Image.new("RGB", c.size, "#827a67")
    assert c.match_colors(image)["reason"] == "no_editable_paint"
    original = c.active
    original_pixels = c.read(layer=original)
    group = c.group("source")
    c.layer("Do not touch", parent=group)
    locked = c.fill("#405060")
    c.configure(group, locked=True)
    c.layer("Invisible", visible=False)
    hidden = c.fill("#915f23")
    c.layer("AI")
    paint = c.fill("#77736a")
    result = c.match_colors(image)
    assert result["changed"] and result["marks"] == 1
    assert c.inspect(paint)["args"][2][:3] != (119, 115, 106)
    assert c.inspect(locked)["args"][2][:3] == (64, 80, 96)
    assert c.inspect(hidden)["args"][2][:3] == (145, 95, 35)
    np.testing.assert_array_equal(c.read(layer=original), original_pixels)
    with pytest.raises(PermissionError):
        c.match_colors(image, layer="Do not touch")
    updated = tmp_path / "again.psd"
    c.export(updated)
    np.testing.assert_allclose(Canvas.open(updated).read(), c.read(), atol=1)


def test_invisible_change_never_committed():
    c = Canvas(80, 60)
    a = c.active
    c.fill("red")
    c.layer("Only visible layer")
    c.fill("gray")
    version = c.version
    result = c.match_colors(Image.new("RGB", c.size, "beige"), layer=a)
    assert not result["changed"] and result["reason"] == "no_improvement"
    assert c.version == version
    assert not c.match_colors(c.image())["changed"]


def test_large_native_high_frequency_texture_matches_own_png(tmp_path):
    # An odd canvas over the normal overview threshold used to report
    # a false cast because of linear vs encoded averaging.
    w, h = 2161, 1951
    c = Canvas(w, h)
    c.fill("#67695a")
    c.layer("Fine grain")
    pattern = np.zeros((h, w, 4), dtype=np.uint8)
    pattern[::2, ::2] = pattern[1::2, 1::2] = (252, 235, 195, 255)
    c.write(pattern)
    base = c.version
    proof = tmp_path / "proof.png"
    c.export(proof)
    report = c.match_colors(proof)
    assert report["before"]["mean_de76"] == 0 and not report["changed"]
    assert c.version == base


def test_layer_match_uses_the_selected_footprint():
    c = Canvas(96, 64)
    c.fill("#888888")
    c.layer("Accent")
    c.polygon([(0, 0), (12, 0), (12, 64), (0, 64)], "#888888")
    # The dominant background wants a darker color. The small accent needs a lighter one.
    ref = Image.new("RGB", c.size, "#787878")
    ref.paste("#969696", (0, 0, 12, 64))
    report = c.match_colors(ref, layer="Accent")
    assert report["changed"] and report["marks"] == 1
    assert c.sample(8, 16)[:3] == (150, 150, 150)
    assert c.sample(32, 30)[:3] == (136, 136, 136)


def test_match_shares_unchanged_pages_and_never_builds_a_mark_index(monkeypatch):
    from impasto.model import PAGE_SIZE

    c = Canvas(96, 64)
    with c.batch("Sky"):
        for _ in range(PAGE_SIZE):
            c.stroke([(2, 2)], "#79797900", 1)
        c.fill("#797979")
    original = c._node().blocks[0]

    def no_index(*args):
        pytest.fail("do not rebuild a mark index to walk the entire layer")

    monkeypatch.setattr(Canvas, "_locations", no_index)
    result = c.match_colors(Image.new("RGB", c.size, "#848484"))
    assert result["changed"]
    block = c._node().blocks[0]
    assert block.id == original.id and block.modified
    assert block.pages[0] is original.pages[0]
    assert block.pages[1] is not original.pages[1]
    assert c.sample(34, 30)[:3] == (132, 132, 132)


def test_rounding_to_identity_skips_render_and_keeps_redo(monkeypatch):
    from impasto import match

    doc = Canvas(84, 52)
    doc.fill("#606060")
    doc.fill("#998877")
    redo = doc.version
    base = doc.undo()
    rendering = match._painting

    def original_only(canvas, grid):
        assert canvas is doc
        return rendering(canvas, grid)

    monkeypatch.setattr(match, "_painting", original_only)
    result = doc.match_colors(Image.new("RGB", doc.size, "white"), amount=0.001)
    assert not result["changed"] and result["reason"] == "no_improvement"
    assert result["candidate"] == result["before"]
    assert doc.version == base and doc.redo() == redo


@pytest.mark.parametrize("amount", [True, 1.01, -0.1, float("nan"), "0.9"])
def test_invalid_inputs_fail_without_commit(amount):
    c = Canvas(44, 30)
    c.fill("#836451")
    rev = c.version
    image = c.image()
    with pytest.raises(ValueError, match="amount"):
        c.match_colors(image, amount=amount)
    with pytest.raises(ValueError, match="aspect"):
        c.match_colors(Image.new("RGB", (30, 44)))
    with pytest.raises(ValueError, match="overlap"):
        c.match_colors(Image.new("RGBA", c.size))
    with pytest.raises(ConflictError):
        c.match_colors("missing.png", base="stale")
    assert c.version == rev


def test_reference_exif_and_icc(tmp_path):
    c = Canvas(45, 30)
    c.fill((188, 137, 0))
    ref = Image.new("RGB", (30, 45), (128, 64, 0))
    exif = Image.Exif()
    exif[274] = 6
    path = tmp_path / "rotated.png"
    ref.save(path, exif=exif, icc_profile=linear_profile(srgb_profile()))
    report = c.match_colors(path, amount=0)
    assert report["before"]["mean_de76"] < 0.1
    ref = Image.new("RGB", c.size, "white")
    ref.info["icc_profile"] = b"broken"
    with pytest.raises(ValueError, match="ICC"):
        c.match_colors(ref)


def test_workspace_candidate_guard_and_noop_feedback(tmp_path):
    ws = Workspace(tmp_path)
    c = Canvas(92, 64)
    c.fill("#7c7f86")
    path = tmp_path / "draft.photomind"
    c.save(path)
    base = c.version
    image = tmp_path / "ref.png"
    Image.new("RGB", c.size, "#838085").save(image)
    ops = {"match_colors": image.name}
    assert reference("match_colors")["match_colors"]["actions"]["amount"] < 1
    initial = path.read_bytes()
    for args in ({"feedback": "changes"}, {"box": (0, 0, 60, 60)}, {}):
        ret = ws.apply(path.name, base, dict(ops, amount=0), **args)
        assert ret["revision"] == base and not ret["color_match"]["changed"]
        assert path.read_bytes() == initial
    with pytest.raises(ValueError):
        ws.preview_edit(path.name, base, {"match_colors": "../ref.png"})
    with pytest.raises(ValueError):
        ws.preview_edit(path.name, base, dict(ops, unknown="x"))
    meta, png = ws.preview_edit(path.name, base, ops)
    assert png.startswith(b"\x89PNG") and meta["color_match"]["preview"] and meta["trial"]
    assert path.read_bytes() == initial
    image.unlink()
    ws.apply(path.name, base, {"accept": meta["trial"]})
    assert Canvas.open(path).sample(8, 8)[:3] == (131, 128, 133)
    with pytest.raises(ConflictError):
        ws.apply(path.name, base, {"accept": meta["trial"]})


def test_cli_can_stage_reference_and_returned_stack(tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    c = Canvas(60, 40)
    c.fill("#806a90")
    path = "original.photomind"
    c.save(path)
    Image.new("RGB", c.size, "#8a7291").save("ref.png")
    base = c.version
    for name, action in [
        ("match", {"match_colors": "ref.png"}),
        ("layers", {"from_layers": "edit.ora"}),
    ]:
        if name == "layers":
            revised = c.draft()
            revised.layer("more")
            revised.fill("blue")
            revised.export("edit.ora")
        candidate = name + ".photomind"
        cmd = [
            "stage-edit",
            path,
            candidate,
            name + ".png",
            "--base",
            base,
            "--json",
            json.dumps({"actions": action}),
        ]
        assert main(cmd) == 0
        meta = json.loads(capsys.readouterr().out)
        assert meta["candidate"] == candidate and meta["revision"] == base
        assert Canvas.open(path).version == base
        assert main(["accept", path, candidate, "--base", base]) == 0
        base = json.loads(capsys.readouterr().out)["revision"]
        c = Canvas.open(path)
        assert c.version == base


def test_choice_names_do_not_reserve_file_actions(tmp_path):
    ws = Workspace(tmp_path)
    c = Canvas(50, 50)
    path = "source.photomind"
    c.save(tmp_path / path)
    variants = {
        "from_layers": [{"op": "fill", "color": "gold"}],
        "match_colors": [{"op": "fill", "color": "red"}],
    }
    meta, _ = ws.stage_edit(path, "variants.photomind", c.version, variants)
    assert "choices" in meta and Canvas.open(tmp_path / path).version == c.version
