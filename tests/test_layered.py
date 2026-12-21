"""Foreign files, reversible exchanges, and agent handoffs through the public interfaces."""

import io
import json
import struct
import zipfile
import zlib

import numpy as np
import pytest
from impasto import Canvas, ConflictError
from impasto.bridge import Workspace
from impasto.cli import main
from impasto.layered import prepare
from impasto.profiles import display_rgba, srgb_profile
from impasto.psd import linear_profile
from PIL import Image
from psd_tools import PSDImage
from psd_tools.api.layers import PixelLayer
from psd_tools.constants import Compression


def native():
    c = Canvas(141, 108, ppi=300)
    with c.edit("paint"):
        c.configure(name="洗色")
        c.gradient((0, 0), (133, 105), "#2b5179", "#e8b761")
        g = c.group("湖面", opacity=0.8)
        c.layer("光 · ✨", parent=g, mode="multiply")
        mark = c.stroke([(6, 56), (121, 58)], "#01b482", 27)
        c.configure(mask=np.tile(np.arange(141, dtype="u1"), (108, 1)))
        c.tag("光", [mark])
        c.layer("隐藏", visible=False, locked=True, parent=g)
        c.layer("继续")
        c.stroke([(64, 10), (110, 87)], "#e3803e93", 16)
    return c


@pytest.mark.parametrize(("ext", "depth"), [("psd", 8), ("psd", 16), ("ora", None)])
def test_round_trip_unchanged_preserves_native_marks_and_file(tmp_path, ext, depth):
    doc = native()
    original = doc.version
    before = doc.read()
    path = tmp_path / ("分层." + ext)
    doc.export(path, psd_depth=depth)
    initial = path.read_bytes()
    result = doc.receive_layers(path)
    assert result["preserved"] == ["洗色", "光 · ✨", "隐藏", "继续"]
    assert not result["changed"] and doc.version == original
    assert doc.tags()["光"]
    child = Canvas.open(path)
    assert child.ppi == 300 and child.size == doc.size
    assert child.import_report["depth"] == (depth or 8)
    assert child.composite_space == ("srgb" if depth == 8 else "linear")
    assert [n["name"] for n in child.layers()] == [n["name"] for n in doc.layers()]
    assert child.layers()[2]["mask"] == (ext == "psd")
    assert child.layers()[3]["locked"] and not child.layers()[3]["visible"]
    if depth == 16:
        np.testing.assert_allclose(child.read(), before, atol=1)
    child.layer("AI")
    child.stroke([(42, 45), (55, 85)], "beige", 19, brush="wet_oil")
    project = tmp_path / "test.photomind"
    child.save(project)
    again = Canvas.open(project)
    assert again.composite_space == child.composite_space
    np.testing.assert_array_equal(again.read(), child.read())
    again.export(tmp_path / ("return." + ext))
    assert path.read_bytes() == initial


@pytest.mark.parametrize("compression", list(Compression))
def test_independent_psd_reader_and_encoded_composition(tmp_path, compression):
    # psd-tools is a test-only independent writer. No PhotoMind metadata.
    f = PSDImage.new("RGB", (31, 19))
    for color in ("black", "white"):
        layer = PixelLayer.frompil(
            Image.new("RGB", f.size, color), f, name=color, compression=compression
        )
        if color == "white":
            layer.opacity = 128
    p = tmp_path / "desk.PSD"
    f.save(p)
    doc = Canvas.open(p)
    assert doc.sample(5, 6) == (128, 128, 128, 255)
    assert doc.read()[6, 5].tolist() == list(doc.sample(5, 6))
    assert [l["name"] for l in doc.layers()] == ["black", "white"]
    out = tmp_path / "saved.psd"
    assert doc.export(out)["depth"] == 8
    np.testing.assert_array_equal(Canvas.open(out).read(), doc.read())
    doc.export(out, psd_depth=16)
    other = Canvas.open(out)
    assert other.composite_space == "srgb" and other.export_info("psd")["depth"] == 16
    np.testing.assert_allclose(other.read(), doc.read(), atol=1)


def test_sparse_retouch_handles_erasure_reordering_rename_and_stale_base(tmp_path):
    c = Canvas(96, 80)
    c.configure(name="纸")
    c.fill("beige")
    layer = c.layer("墨")
    mark = c.stroke([(6, 40), (89, 40)], "red", 12)
    c.tag("line", [mark])
    before = c.read()
    base = c.version
    change = tmp_path / "edit.psd"
    # Same project lineage. The returned PSD includes transparency in a
    # region previously painted, and paint at a second, disconnected site.
    original = tmp_path / "first.photomind"
    c.save(original)
    foreign = Canvas.open(original)
    foreign.configure(name="重新命名")
    foreign.write(Image.new("RGBA", (5, 9)), (10, 35), replace=True)
    foreign.write(Image.new("RGBA", (6, 9), "yellow"), (78, 36))
    foreign.layer("复核", below="纸")
    foreign.export(change)
    reviewed = prepare(c, change, base=base)
    assert c.version == base and reviewed.report["patched"] == ["重新命名"]
    assert reviewed.report["added"] == ["复核"]
    change.unlink()
    accepted = reviewed.apply(c)
    assert accepted["changed"] and not accepted["preview"]
    assert c.layer_id("重新命名") == layer
    np.testing.assert_allclose(c.read(), foreign.read(), atol=1)
    assert c.undo() == base
    np.testing.assert_array_equal(c.read(), before)
    c.redo()
    with pytest.raises(ConflictError):
        reviewed.apply(c)
    with pytest.raises(ConflictError):
        c.receive_layers(change, base=base)
    c.save(original)
    c = Canvas.open(original)
    assert c.tags()["line"] == (mark,)
    c.update([mark], color="blue")
    assert c.sample(40, 40) == (0, 0, 255, 255)
    assert c.sample(80, 40) == (255, 255, 0, 255)
    assert c.sample(11, 40) == (245, 245, 220, 255)
    c.transform_layer(layer, translate=(0, 6))
    assert c.sample(80, 46) == (255, 255, 0, 255)


@pytest.mark.parametrize("ext", ["psd", "ora"])
@pytest.mark.parametrize("parallel", [True, False])
def test_receive_and_compose_in_one_pass_across_reordered_groups(tmp_path, ext, parallel):
    # Only two full layers fit. Verify that the compositor really consumes
    # the compared source instead of regenerating the stack after eviction.
    c = Canvas(128, 128, cache_mb=0.55, parallel=parallel)
    with c.edit():
        c.fill("#cfbd84")
        group = c.group("Fog", opacity=0.6)
        c.layer("Mist", parent=group)
        c.fill("#dab04b")
        c.configure(mask=np.tile(np.arange(128, dtype=np.uint8), (128, 1)))
        c.layer("Erase me")
        gone = c.fill("navy")
        c.layer("Glint")
        c.layer("Hidden", visible=False)
        c.fill("blue")
        c.layer("Ridges")
        c.fill("#ba4054a2")
        c.layer("Blank")
    clean = c.read()
    edited = c.draft()
    with edited.edit():
        edited.activate("Erase me")
        edited.delete([gone])
        edited.activate("Glint")
        edited.fill("#23ef3212")
        edited.move_layer("Ridges", parent=group, index=0)
        edited.activate("Ridges")
        edited.write(Image.new("RGBA", (5, 7), "red"), (3, 4))
        edited.layer("More", parent=group)
        edited.stroke([(1, 12), (65, 23)], "purple", 14)
        edited.layer("Empty after hidden", visible=False)
    file = tmp_path / f"reordered.{ext}"
    edited.export(file)
    draft = c.draft()
    draft.render_stats(reset=True)
    progress = []
    proposal = prepare(draft, file, compose=True, progress=lambda d, n: progress.append(d / n))
    assert progress == sorted(progress)
    proposal.apply(draft)
    assert "Ridges" in proposal.report["patched"]
    stats = draft.render_stats()
    warm = draft.read()
    if parallel:
        assert draft.render_stats()["operations"] == stats["operations"]
        assert draft.render_stats()["composite_hits"] == stats["composite_hits"] + 1
        parent = c.draft()
        parent.accept(draft)
        np.testing.assert_array_equal(parent.read(), warm)
        assert parent.render_stats()["operations"] == 0
        assert parent.render_stats()["composite_hits"] == 1
        parent.configure("Mist", visible=False)
        assert not np.array_equal(parent.read(), warm)
        np.testing.assert_array_equal(draft.read(), warm)
    assert draft.render_stats()["cached_bytes"] <= draft._renderer.budget
    draft.clear_cache()
    np.testing.assert_array_equal(warm, draft.read())
    serial = c.draft()
    prepare(serial, file).apply(serial)
    np.testing.assert_array_equal(warm, serial.read())
    np.testing.assert_array_equal(c.read(), clean)
    assert draft.undo() == c.version
    np.testing.assert_array_equal(draft.read(), clean)


def test_removed_or_replaced_tags_remain_in_undo_history(tmp_path):
    c = Canvas(41, 27)
    first = c.fill("red")
    c.layer("Delete")
    second = c.fill("blue")
    c.tag("pair", [first, second])
    original = c.version
    other = Canvas(*c.size)
    other.fill("yellow")
    p = tmp_path / "revised.psd"
    other.export(p)
    changed = c.receive_layers(p)
    assert changed["removed"] == ["Delete"] and changed["replaced"] == ["Paint"]
    assert c.tags() == {} and changed["warnings"]
    assert c.undo() == original and c.tags()["pair"] == (first, second)
    assert c.sample(1, 2) == (0, 0, 255, 255)


@pytest.mark.parametrize("depth", [8, 16])
def test_all_interchange_modes_and_ora_preflight(tmp_path, depth):
    from impasto.brush import LAYER_MODES
    from impasto.psd import _MODES

    assert set(_MODES) == set(LAYER_MODES) - {"erase"}
    d = Canvas(49, len(_MODES) * 2)
    d.gradient((0, 0), (49, 0), "#384e88", "#cc8070")
    for i, mode in enumerate(_MODES):
        d.layer(mode, mode=mode)
        d.write(Image.new("RGB", (49, 2), (53, 119, 188)), (0, i * 2))
    out = tmp_path / "blend.psd"
    d.export(out, psd_depth=depth)
    other = Canvas.open(out)
    assert [n["mode"] for n in other.layers()[1:]] == list(_MODES)
    pix = other.read()
    assert np.isfinite(other.read(linear=True)).all()
    if depth == 16:
        np.testing.assert_allclose(pix, d.read(), atol=1)
    assert not other.export_info("ora")["ready"]
    other.export(tmp_path / "blend.ora", policy="merge")
    assert Canvas.open(tmp_path / "blend.ora").layers()[-1]["mode"] == "luminosity"
    other.save(tmp_path / "blend.photomind")
    np.testing.assert_array_equal(pix, Canvas.open(tmp_path / "blend.photomind").read())


def test_merge_respects_user_blend_choice_and_undo(tmp_path):
    doc = Canvas(5, 3)
    doc.fill("black")
    doc.layer("overlay", opacity=128 / 255)
    doc.fill("white")
    path = tmp_path / "edited.psd"
    doc.export(path, psd_depth=8)
    assert doc.sample(1, 1)[0] == 188
    assert not doc.receive_layers(path)["changed"]
    r = doc.receive_layers(path, blend="file")
    assert r["changed"] and r["composite_space"] == "srgb" and doc.sample(1, 1)[0] == 128
    doc.undo()
    assert doc.composite_space == "linear" and doc.sample(1, 1)[0] == 188
    doc.redo()
    assert doc.export_info("psd")["depth"] == 8
    doc.resize(12, 8)
    assert doc.composite_space == "srgb"
    with pytest.raises(ValueError, match="size"):
        doc.receive_layers(path)


def test_preserve_16_bit_samples_and_transform(tmp_path):
    path = tmp_path / "fine.psd"
    src = Canvas(257, 19)
    src.gradient((0, 0), (257, 0), "#010203", "#415469")
    src.export(path)
    d = Canvas.open(path)
    assert len(np.unique(d.read(linear=True)[0, :, 1])) > 220
    d.save(tmp_path / "a.photomind")
    reloaded = Canvas.open(tmp_path / "a.photomind")
    np.testing.assert_array_equal(reloaded.read(linear=True), d.read(linear=True))
    reloaded.transform_layer(reloaded.active, translate=(1, 0))
    np.testing.assert_array_equal(reloaded.read()[:, 1:], d.read()[:, :-1])
    reloaded.resize(350, 25)
    assert reloaded.sample(125, 3)[3] == 255


def test_pass_through_preserves_backdrop_mask_and_group_visibility(tmp_path):
    c = Canvas(43, 19)
    c.fill("#46d3ab")
    mask = np.zeros((19, 43), "u1")
    mask[:, 5:] = 255
    g = c.group("透过", mode="pass_through", mask=mask, opacity=0.6)
    c.layer("darken", parent=g, mode="multiply")
    c.fill("red")
    c.layer("影子", clip=True, parent=g)
    c.fill("#f8020251")
    c.export(tmp_path / "groups.psd")
    d = Canvas.open(tmp_path / "groups.psd")
    assert d.layers()[1]["mode"] == "pass_through" and d.layers()[-1]["clip"]
    assert d.sample(2, 5) == (70, 211, 171, 255)
    assert d.sample(20, 5)[1] < 180
    np.testing.assert_allclose(c.read(), d.read(), atol=1)
    d.configure("透过", visible=False)
    assert d.sample(20, 5) == d.sample(2, 5)


def ora(path, xml, members=None):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as out:
        out.writestr("mimetype", "image/openraster")
        out.writestr("stack.xml", xml)
        for key, data in (members or {}).items():
            out.writestr(key, data)
    return path


def png(color):
    b = io.BytesIO()
    Image.new("RGBA", (6, 7), color).save(b, "PNG")
    return b.getvalue()


def test_ora_third_party_stack_offsets_and_no_ids(tmp_path):
    path = ora(
        tmp_path / "sample.ora",
        """<image w="13" h="9"><stack>
    <layer name="Paint" src="a.png" x="-2" y="3" opacity="0.5" selected="true"/>
    <stack name="Back"><layer name="Base" src="b.png"/></stack>
    </stack></image>""",
        {"a.png": png("red"), "b.png": png("black")},
    )
    d = Canvas.open(path)
    assert d.layers()[0]["group"] and d.active == d.layer_id("Paint")
    assert d.sample(3, 4) == (128, 0, 0, 255)
    assert d.sample(4, 4) == (0, 0, 0, 255)
    assert d.sample(9, 0) == (0, 0, 0, 0)
    for suffix in ("ora", "psd"):
        out = tmp_path / f"edited.{suffix}"
        d.export(out)
        again = Canvas.open(out)
        again.transform_layer("Paint", translate=(2, 0))
        assert again.sample(5, 5)[0] in (127, 128)
    d.transform_layer("Paint", translate=(2, 0))
    assert d.sample(5, 5)[0] == 128


@pytest.mark.parametrize(
    "xml",
    [
        '<!DOCTYPE image [<!ENTITY foo "bar">]><image/>',
        '<image w="1" h="1"><stack><layer src="../file.png"/></stack></image>',
        '<image w="80000" h="80000"><stack/></image>',
        '<image w="1" h="1"><stack><layer src="bad"/></stack></image>',
        '<image w="1" h="1"><stack><layer opacity="nan"/></stack></image>',
        '<image w="1" h="1"><stack><layer composite-op="xyz"/></stack></image>',
        '<image w="1" h="1"><stack>' + ("<stack>" * 65) + ("</stack>" * 65) + "</stack></image>",
    ],
)
def test_invalid_archives_never_commit(tmp_path, xml):
    c = native()
    base = c.version
    with pytest.raises(ValueError):
        c.receive_layers(ora(tmp_path / "bad.ora", xml, {"bad": b"bad png"}))
    assert base == c.version


def test_truncated_and_unsupported_psd_rejected(tmp_path):
    d = native()
    p = tmp_path / "bad.psd"
    d.export(p)
    image = p.read_bytes()
    version = d.version
    for data in (
        image[:10],
        image[:70],
        image[:22] + b"\0\x20" + image[24:],
        image.replace(b"8BIMlyid", b"8BIMcurv", 1),
        image.replace(b"8BIMnorm", b"8BIMxxxx", 1),
    ):
        p.write_bytes(data)
        with pytest.raises(ValueError):
            d.receive_layers(p)
        assert d.version == version


def test_flat_and_bad_compression(tmp_path):
    p = tmp_path / "flat.psd"
    head = struct.pack(">4sH6xHIIHHIII", b"8BPS", 1, 3, 2, 1, 8, 3, 0, 0, 0)
    p.write_bytes(head + bytes(2) + bytes((1, 2, 3, 4, 5, 6)))
    d = Canvas.open(p)
    assert d.sample(0, 0) == (1, 3, 5, 255) and d.import_report["warnings"]
    for mode in (2, 3):
        p.write_bytes(head + bytes((0, mode)) + zlib.compress(bytes((1, 2, 3, 4, 5, 6))))
        np.testing.assert_array_equal(Canvas.open(p).read(), d.read())
    p.write_bytes(head + b"\0\1" + b"\0\2" * 6 + b"\xff\0" * 6)
    with pytest.raises(ValueError, match="PackBits"):
        Canvas.open(p)
    from impasto.psd_reader import Section, _plane

    payload = zlib.compress(bytes(1_000_000))
    with pytest.raises(ValueError):
        _plane(Section(io.BytesIO(payload), 0, len(payload)), (1, 1), 8, encoding=2)


def test_profiles_preserve_alpha_and_linear_midtones():
    image = Image.new("RGBA", (3, 4), (128, 64, 0, 126))
    image.info["icc_profile"] = linear_profile(srgb_profile())
    assert display_rgba(image).getpixel((1, 2)) == (188, 137, 0, 126)
    c = Canvas(*image.size)
    c.write(image)
    assert c.sample(0, 0) == (188, 137, 0, 126)
    c.write(display_rgba(image), replace=True)
    assert c.sample(0, 0) == (188, 137, 0, 126)
    image.info["icc_profile"] = b"incorrect"
    with pytest.raises(ValueError, match="ICC"):
        display_rgba(image)


def test_cli_preview_update_and_scope(tmp_path, capsys):
    src = native()
    p = tmp_path / "original.psd"
    src.export(p)
    dest = tmp_path / "draft.photomind"

    def cli(*other, code=0):
        assert main(["import-layers", str(p), str(dest), *other]) == code
        out = capsys.readouterr()
        return json.loads(out.err if code else out.out)

    assert cli("--preview")["preview"] and not dest.exists()
    base = cli()["revision"]
    cli(code=1)
    cli("--base", "wrong", code=3)
    src.layer("外部")
    src.fill("#345678")
    src.export(p)
    assert cli("--base", base, "--preview")["interchange"]["added"] == ["外部"]
    assert Canvas.open(dest).version == base
    assert cli("--base", base)["revision"] != base
    assert Canvas.open(dest).sample(2, 5) == (52, 86, 120, 255)
    ws = Workspace(tmp_path)
    with pytest.raises(ValueError):
        ws.create("forbidden.photomind", actions={"from_layers": "../original.psd"})
    result = ws.create("copy.photomind", actions={"from_layers": p.name})
    base = result["revision"]
    src.layer("received")
    src.export(p)
    review, _ = ws.preview_edit("copy.photomind", base, {"from_layers": p.name})
    assert review["interchange"]["added"] == ["received"]
    p.unlink()
    accepted = ws.apply("copy.photomind", base, {"accept": review["trial"]})
    assert accepted["revision"] != base
    assert Canvas.open(tmp_path / "copy.photomind").layers()[-1]["name"] == "received"
