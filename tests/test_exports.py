"""Verify the public delivery contract using independent format readers."""

import io
import zipfile
from xml.etree import ElementTree as ET

import numpy as np
import pytest
from impasto import Canvas, ConflictError, ExportError
from PIL import Image, ImageCms
from psd_tools import PSDImage
from psd_tools.constants import BlendMode, Resource


def assert_same(actual, expected):
    np.testing.assert_array_equal(np.asarray(actual.convert("RGBA")), expected)


@pytest.mark.parametrize("fmt", ["png", "tiff", "tif", "webp"])
def test_lossless_flat_formats_are_atomic_at_a_revision(tmp_path, fmt):
    c = Canvas(91, 73)
    c.gradient((40, 20), (81, 21), "#8441d300", "#904423")
    c.layer("light")
    c.stroke([(4, 7), (65, 33)], "gold", 7, brush="ink")
    earlier = c.version
    expected = c.read()
    c.fill("white")
    after = c.summary()
    out = tmp_path / f"样图.{fmt}"
    info = c.export(out, revision=earlier)
    assert info["ready"] and info["revision"] == earlier and info["flattened"]
    with Image.open(out) as im:
        assert_same(im, expected)
    assert c.summary() == after
    assert c.undo() == earlier


def test_jpeg_requires_intentional_matte_if_transparent(tmp_path):
    c = Canvas(100, 100)
    c.stroke([(50, 50)], "red", 21)
    out = tmp_path / "picture.jpg"
    assert not c.export_info("JPEG")["ready"]
    with pytest.raises(ExportError, match="background"):
        c.export(out)
    assert not out.exists()
    c.export(out, background="#ffff00", quality=100)
    with Image.open(out) as im:
        assert im.mode == "RGB" and im.getpixel((0, 0))[2] < 4 and im.getpixel((0, 0))[1] > 250
    c.fill("teal")
    assert c.export(out)["ready"]
    with pytest.raises(ValueError):
        c.export(out, background=(0, 0, 0, 0))


def test_psd_tree_mask_hidden_empty_and_unicode(tmp_path):
    c = Canvas(179, 125)
    c.fill("#352246")
    base = c.active
    c.configure(name="纸 · 和纸", locked=True)
    group = c.group("夜灯", opacity=0.63)
    subgroup = c.group("灯组", parent=group)
    mask = np.tile(np.arange(179, dtype="u1"), (125, 1))
    lamp = c.layer("街灯 🌿", parent=subgroup)
    c.stroke([(60, 67)], "#e2346abc", 51)
    raw = c.read(layer=lamp)
    c.configure(lamp, mask=mask, opacity=0.5, mode="screen", alpha_lock=True)
    c.layer("反光", parent=subgroup, clip=True)
    c.fill("white")
    c.layer("空层", visible=False)
    before = c.summary()
    dest = tmp_path / "灯火.psd"
    assert c.export_info("psd")["ready"]
    report = c.export(dest, psd_depth=8)
    assert report["depth"] == 8 and report["layer_count"] == 6
    assert not report["flattened"] and "history" in report["omitted"]
    psd = PSDImage.open(dest)
    assert psd.size == c.size and psd.depth == 8
    assert [layer.name for layer in psd] == ["纸 · 和纸", "夜灯", "空层"]
    assert psd[1].is_group() and psd[1].opacity == round(0.63 * 255)
    assert not psd[2].visible
    assert [layer.name for layer in psd[1][0]] == ["街灯 🌿", "反光"]
    assert psd[1][0][1].clipping
    light = psd[1][0][0]
    assert light.opacity == 128 and light.blend_mode == BlendMode.SCREEN
    np.testing.assert_array_equal(np.asarray(light.mask.topil()), mask)
    l, t, r, b = light.bbox
    assert_same(light.topil(apply_icc=False), raw[t:b, l:r])
    assert_same(psd.topil(apply_icc=False), c.read())
    assert c.summary() == before and c.layers()[0]["id"] == base


def test_psd_external_recomposition_and_toggle(tmp_path):
    c = Canvas(110, 72)
    c.fill("#233853")
    lower = c.read()
    c.layer("canopy")
    c.write(np.full((11, 21, 4), [215, 40, 30, 255], dtype="u1"), (9, 30))
    c.layer("hidden", visible=False)
    c.fill("white")
    f = tmp_path / "tree.psd"
    c.export(f, psd_depth=8)
    p = PSDImage.open(f)
    assert_same(p.composite(force=True, apply_icc=False), c.read())
    p[1].visible = False
    assert_same(p.composite(force=True, apply_icc=False), lower)
    p[1].visible = True
    p[1].offset = (42, 23)
    moved = p.composite(force=True, apply_icc=False)
    assert moved.getpixel((43, 24))[:3] == (215, 40, 30)
    assert moved.getpixel((10, 31))[:3] == tuple(lower[31, 10, :3])
    p[1].visible = False
    assert_same(p.composite(force=True, apply_icc=False), lower)


def test_psd_partial_alpha_and_saved_version(tmp_path):
    c = Canvas(123, 103)
    key = c.stroke([(40, 46)], "#23afde80", 60)
    rev = c.version
    c.update(key, color="yellow")
    out = tmp_path / "a.psd"
    c.export(out, revision=rev, psd_depth=8)
    p = PSDImage.open(out)
    assert p.topil().getpixel((0, 0))[3] == 0
    assert p[0].topil().getpixel((30, 30)) == (35, 175, 222, 128)
    assert tuple(p.topil().getpixel((40, 46)))[3] == 128
    assert c.sample(40, 46) == (255, 255, 0, 255)


@pytest.mark.parametrize("fmt", ["psd", "ora"])
def test_lossy_stack_must_be_approved_and_is_scoped(tmp_path, fmt):
    c = Canvas(81, 67)
    c.fill("ivory")
    g = c.group("Cloud")
    lower = c.layer("Glaze", parent=g)
    c.fill("blue")
    eraser = c.layer("Holes", parent=g, mode="erase")
    c.stroke([(40, 30)], "black", 24)
    c.layer("Birds", parent=g)
    c.stroke([(24, 18)], "gold", 3)
    c.layer("Sky")
    c.stroke([(6, 5)], "navy", 4)
    before = c.summary()
    out = tmp_path / ("study." + fmt)
    out.write_bytes(b"keep previous")
    with pytest.raises(ExportError) as exc:
        c.export(out)
    assert exc.value.report["issues"][0]["id"] == eraser
    assert [a["id"] for a in exc.value.report["merged_layers"][0]["affected"]] == [lower, eraser]
    assert out.read_bytes() == b"keep previous" and c.summary() == before
    assert c.export(out, policy="merge")["layer_count"] == 5
    if fmt == "psd":
        p = PSDImage.open(out)
        assert [n.name for n in p] == ["Paint", "Cloud", "Sky"]
        assert [n.name for n in p[1]] == ["Merged · Holes", "Birds"]
        assert_linear(p, c.read(linear=True))
    else:
        with zipfile.ZipFile(out) as z:
            assert_same(Image.open(io.BytesIO(z.read("mergedimage.png"))), c.read())
    assert c.summary() == before


def test_openraster_layout_and_isolated_output(tmp_path):
    c = Canvas(88, 46)
    c.fill("red")
    group = c.group("组 <&>")
    mask = np.zeros((46, 88), dtype="u1")
    mask[6:15, 18:25] = 255
    name = "A & B"
    layer = c.layer(name, parent=group, mask=mask, visible=False, opacity=0.4)
    c.fill("gold")
    out = tmp_path / "export.ora"
    report = c.export(out)
    assert report["baked_masks"] == [{"id": layer, "name": name}]
    with zipfile.ZipFile(out) as z:
        assert z.namelist()[0] == "mimetype"
        assert z.getinfo("mimetype").compress_type == zipfile.ZIP_STORED
        assert z.read("mimetype") == b"image/openraster"
        stack = ET.fromstring(z.read("stack.xml")).find("stack")
        assert [el.attrib["name"] for el in stack] == ["组 <&>", "Paint"]
        paint = stack[0][0]
        assert paint.attrib["name"] == name and paint.attrib["visibility"] == "hidden"
        assert (paint.attrib["x"], paint.attrib["y"]) == ("18", "6")
        assert Image.open(io.BytesIO(z.read(paint.attrib["src"]))).size == (7, 9)
        assert_same(Image.open(io.BytesIO(z.read("mergedimage.png"))), c.read())
        assert "Thumbnails/thumbnail.png" in z.namelist()
    c.export(out, layer=layer)
    with zipfile.ZipFile(out) as z:
        assert_same(Image.open(io.BytesIO(z.read("mergedimage.png"))), c.read(layer=layer))


def test_preflight_guards_and_interrupted_encoding(tmp_path, monkeypatch):
    from impasto import psd

    c = Canvas(64, 48)
    dest = tmp_path / "existing.psd"
    dest.write_bytes(b"prior")
    with c.edit(), pytest.raises(RuntimeError):
        c.export(dest)

    def fail(*args):
        args[-1].write(b"partial data")
        raise OSError("simulated storage failure")

    monkeypatch.setattr(psd, "write_psd", fail)
    with pytest.raises(OSError):
        c.export(dest)
    assert dest.read_bytes() == b"prior"
    assert list(tmp_path.iterdir()) == [dest]
    assert not Canvas(30001, 1).export_info("psd")["ready"]
    assert not Canvas(16384, 1).export_info("webp")["ready"]


def test_delivery_stays_on_one_head_and_never_reassigns_the_project(tmp_path, monkeypatch):
    from impasto.exporting import Plan

    c = Canvas(94, 80)
    c.fill("white")
    c.layer("灯")
    mark = c.stroke([(20, 40), (33, 51)], "gold", 19)
    owner = tmp_path / "source.impasto"
    c.autosave(owner)
    future = c.fill("red")
    latest = c.version
    c.undo()
    revision = c.version
    owners = c._file_versions.copy()
    folder = tmp_path / "样稿 1"
    with pytest.raises(ConflictError):
        c.deliver(folder, revision=latest)
    assert not folder.exists()
    reads = []
    read = Plan._read

    def count(plan, surface):
        reads.append(surface)
        return read(plan, surface)

    monkeypatch.setattr(Plan, "_read", count)
    receipt = c.deliver(folder, revision=revision)
    assert len(reads) == 1
    assert receipt["revision"] == receipt["psd"]["revision"] == revision
    assert c._file_versions == owners and c._live_path == owner
    assert set(receipt["files"].values()) == {p.name for p in folder.iterdir()}
    project = Canvas.open(folder / "样稿 1.photomind")
    assert project.version == revision and project.history() == c.history()
    assert project.inspect(mark) == c.inspect(mark)
    psd = PSDImage.open(folder / "样稿 1.psd")
    assert [n.name for n in psd] == ["Paint", "灯"]
    assert_linear(psd, c.read(linear=True))
    with Image.open(folder / "样稿 1.png") as im:
        assert_same(im, c.read())
    assert project.redo() == latest and project.inspect(future)
    with pytest.raises(FileExistsError):
        c.deliver(folder)
    c.fill("blue")
    assert Canvas.open(owner).version == c.version
    assert Canvas.open(folder / "样稿 1.photomind").version == revision


def test_bundle_never_publishes_partial_output_and_preserves_unmerged_history(
    tmp_path, monkeypatch
):
    from impasto import storage

    c = Canvas(84, 52)
    c.fill("teal")
    c.layer("擦去", mode="erase")
    c.stroke([(5, 6), (24, 44)], "black", 20)
    c.layer("金色")
    c.stroke([(40, 30)], "gold", 7)
    folder = tmp_path / "ship"
    with pytest.raises(ExportError) as exc:
        c.deliver(folder)
    assert exc.value.report["merged_layers"][0]["affected"][1]["name"] == "擦去"

    def fail(snapshot, path, *, copy_format):
        assert copy_format == storage.FORMAT
        raise OSError("disk full")

    with monkeypatch.context() as m:
        m.setattr(storage, "save", fail)
        with pytest.raises(OSError, match="disk full"):
            c.deliver(folder, policy="merge")
    assert not list(tmp_path.iterdir())
    result = c.deliver(folder, policy="merge")
    assert result["psd"]["layer_count"] == 2
    assert len(PSDImage.open(folder / "ship.psd")) == 2
    native = Canvas.open(folder / "ship.photomind")
    assert native.layers() == c.layers() and native.version == c.version
    assert len(native.layers()) == 3


def assert_linear(psd, expected):
    # Use 16-bit samples directly. The PIL preview path can quantize to 8 bits
    # *before* the ICC transform, discarding much of the dark tones.
    assert psd.depth == 16
    icc = psd.image_resources.get_data(Resource.ICC_PROFILE)
    assert (
        ImageCms.getProfileName(ImageCms.ImageCmsProfile(io.BytesIO(icc))).strip()
        == "PhotoMind Linear sRGB"
    )
    np.testing.assert_allclose(psd.numpy("color"), expected[..., :3], atol=1 / 65535)
    np.testing.assert_allclose(psd.numpy("shape"), expected[..., 3:], atol=1 / 65535)


@pytest.mark.parametrize("proof", [False, True])
def test_linear_psd_recomposes_after_layer_edit_without_color_layer(tmp_path, proof):
    c = Canvas(16, 16)
    c.fill("#050203")
    c.layer("light")
    c.fill("#ffffff80")
    original = c.version
    path = tmp_path / "linear.psd"
    report = c.export(path, proof=proof)
    psd = PSDImage.open(path)
    assert len(psd) == report["layer_count"] == 2 and report["depth"] == 16
    assert all(layer.blend_mode == BlendMode.NORMAL for layer in psd)
    assert_linear(psd, c.read(linear=True))
    lower, upper = psd
    # Recompose two independent layer planes, including a change in opacity.
    for opacity in (1, 0.4, 0):
        alpha = upper.numpy("shape") * opacity
        expected = lower.numpy("color") * (1 - alpha) + upper.numpy("color") * alpha
        c.configure(opacity=opacity)
        np.testing.assert_allclose(expected, c.read(linear=True)[..., :3], atol=2 / 65535)
    assert [n.name for n in psd] == ["Paint", "light"] and report["revision"] == original
    assert not c.export_info("png", proof=True)["ready"]
    with pytest.raises(ValueError):
        c.export(tmp_path / "bad.psd", psd_depth=32)


def test_linear_psd_half_alpha_mask_and_nested_groups_at_old_revision(tmp_path):
    c = Canvas(121, 83)
    group = c.group("夜灯")
    light = c.layer("藏色", parent=group)
    c.stroke([(40, 46)], "#23afde80", 60)
    raw = c.read(linear=True)
    mask = np.tile(np.arange(c.width, dtype="u1"), (c.height, 1))
    c.configure(light, mask=mask)
    revision = c.version
    c.configure(light, visible=False)
    path = tmp_path / "group.psd"
    c.export(path, revision=revision)
    psd = PSDImage.open(path)
    lamp = psd[1][0]
    assert psd.depth == 16 and lamp.visible and lamp.name == "藏色" and lamp.has_mask()
    x, y, r, b = lamp.bbox
    np.testing.assert_allclose(lamp.numpy("shape"), raw[y:b, x:r, 3:], atol=1 / 65535)
    np.testing.assert_allclose(lamp.numpy("color"), raw[y:b, x:r, :3], atol=1 / 65535)
    np.testing.assert_array_equal(lamp.mask.topil(), mask)
    np.testing.assert_allclose(
        psd.numpy("shape"), c.read(linear=True, revision=revision)[..., 3:], atol=1 / 65535
    )
