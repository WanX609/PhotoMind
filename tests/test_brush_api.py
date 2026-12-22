"""Tests for portable brush definitions and MyPaint JSON conversion."""

import json
import tempfile
from pathlib import Path

import numpy as np
import pytest
from impasto.brush import Brush, import_myb
from PIL import Image


@pytest.fixture
def workdir():
    with tempfile.TemporaryDirectory() as directory:
        yield Path(directory)


def test_settings_preserve_the_portable_brush_and_skip_pixel_payloads():
    base = Brush.preset("wet_oil", flow=1, angle=np.float32(0.5))
    assert type(base.flow) is float and type(base.angle) is float
    assert "texture_height" not in json.loads(base.settings())
    for fill in [24, 241]:
        ink = base.with_texture(np.full((12, 8), fill, dtype="u1"))
        fields = json.loads(ink.settings())
        assert fields["texture_width"] == 8 and "texture" not in fields
        assert json.loads(ink.pack())["settings"] == fields
        assert Brush.unpack(ink.pack()) == ink


@pytest.mark.parametrize("parallel", [False, True])
def test_opacity_variants_match_portable_paint_and_do_not_cache_masks(monkeypatch, parallel):
    from impasto import Canvas, _native, render

    doc = Canvas(128, 96, parallel=parallel, tile_size=32)
    tip = np.arange(128, dtype="u1").reshape(16, 8)
    palette = [Brush.from_tip(a, wet=0.3) for a in (tip, 255 - tip)]
    palette.append(Brush.preset("wet_oil").with_texture(tip))
    render._template.cache_clear()
    with doc.edit():
        doc.fill("#565476")
        for i in range(131):
            b = palette[i % 3].with_settings(opacity=i / 130)
            doc.stroke([(i % 125, 5), (93, i % 90)], "#ca8547d3", 9, brush=b, seed=i)
    pixels = doc.read(linear=True)
    # The two different tip masks have one shared shape, but are validated
    # separately and must deposit different amounts of paint.
    assert render._template.cache_info().currsize == 2
    template, _ = render._paint_settings(palette[0])
    surface = _native.Surface(128, 96, 32)
    with pytest.raises(ValueError, match="tip"):
        surface.paint((template, "1"), b"", b"", False, b"")
    with pytest.raises(ValueError, match="parameters"):
        surface.paint((template, "-0.1"), b"", palette[0].tip, False, b"")
    monkeypatch.delattr(_native, "BrushTemplate")
    doc.clear_cache()
    np.testing.assert_array_equal(doc.read(linear=True), pixels)


def test_native_template_preserves_json_rounding_at_opacity_midpoints():
    from impasto import Canvas, _native, render

    doc = Canvas(5, 5)
    doc.stroke([(2.5, 2.5)], "white", 5)
    record = next(render.items(doc._state.nodes[doc.active].blocks)).data

    def stamp(settings):
        surface = _native.Surface(5, 5, 32)
        surface.paint(settings, record, b"", False, b"")
        return surface.read((0, 0, 5, 5), True, False)

    for opacity in (0.9491899311542511, 0.36816956102848053, 0.9812872111797333):
        ink = Brush(opacity=opacity)
        assert stamp(render._paint_settings(ink)) == stamp(ink.settings())


def test_presets_are_valid_and_with_settings_returns_a_copy():
    assert Brush.preset("round") == Brush()
    assert Brush.preset("eraser").mode == "erase"
    original = Brush.preset("ink")
    changed = Brush.preset("ink", spacing=0.2)
    assert (changed.spacing, changed.taper, original.spacing) == (0.2, original.taper, 0.07)
    assert original.with_settings() is original
    with pytest.raises(ValueError, match="Unknown preset"):
        Brush.preset("missing")


def test_from_tip_import_invert_and_save_reload_round_trip(workdir):
    path = workdir / "gray.png"
    Image.fromarray(np.array([[0, 255], [128, 64]], dtype=np.uint8)).save(path)
    brush = Brush.from_tip(path)
    assert (brush.shape, brush.tip_width, brush.tip_height) == ("tip", 2, 2)
    assert brush.tip == bytes([0, 255, 128, 64])
    assert Brush.from_tip(path, invert=True).tip == bytes([255, 0, 127, 191])
    rgba = np.array([[[1, 2, 3, 10], [4, 5, 6, 200]]], dtype=np.uint8)
    assert Brush.from_tip(rgba).tip == bytes([10, 200])
    assert Brush.from_tip(rgba, invert=True).tip == bytes([245, 55])
    saved = workdir / "brush.impasto"
    brush.save(saved)
    loaded = Brush.load(saved)
    assert loaded == brush and loaded.settings() == brush.settings()
    assert loaded.tip == bytes([0, 255, 128, 64])


@pytest.mark.parametrize(
    "kwargs,error",
    [
        ({"shape": "star"}, ValueError),
        ({"mode": "glow"}, ValueError),
        ({"follow": 1}, TypeError),
        ({"tip": b"x"}, ValueError),
        ({"spacing": 0}, ValueError),
        ({"aspect": 1.1}, ValueError),
        ({"tips": True}, TypeError),
        ({"bristles": 0}, ValueError),
        ({"flow": float("nan")}, ValueError),
    ],
)
def test_brush_rejects_invalid_settings(kwargs, error):
    with pytest.raises(error):
        Brush(**kwargs)


def test_import_myb_maps_values_and_reports_ignored_settings(workdir):
    path = workdir / "brush.myb"
    path.write_text(
        json.dumps(
            {
                "settings": {
                    "opaque": {"base_value": 0.75, "inputs": {"pressure": 1}},
                    "hardness": {"base_value": 0.4, "inputs": {"speed": 1}},
                    "dabs_per_actual_radius": {"base_value": 2},
                    "radius_logarithmic": {"base_value": 0},
                    "smudge": {"base_value": 0.2},
                    "elliptical_dab_ratio": {"base_value": 4},
                    "elliptical_dab_angle": {"base_value": 30},
                    "eraser": {"base_value": 0.5},
                    "custom": {"base_value": 1},
                }
            }
        ),
        encoding="utf-8",
    )
    conversion = import_myb(path)
    brush = conversion.brush
    assert (conversion.fidelity, brush.mode) == ("approximate", "erase")
    assert conversion.diameter == pytest.approx(2.0)
    assert (brush.flow, brush.hardness, brush.spacing) == pytest.approx((0.75, 0.4, 0.25))
    assert (brush.aspect, brush.angle, brush.wet) == pytest.approx((0.25, 30, 0.2))
    assert conversion.unmapped == (
        "custom",
        "fractional eraser",
        "hardness.inputs",
        "opaque.inputs",
    )


def test_invalid_tip_packed_and_mypaint_data_are_rejected(workdir):
    with pytest.raises(ValueError, match="uint8"):
        Brush.from_tip(np.array([[0]], dtype=np.int16))
    with pytest.raises(ValueError, match="dimensions"):
        Brush.from_tip(np.zeros((1, 4097), dtype=np.uint8))
    packed = json.dumps({"version": 99, "settings": {}, "tip": ""}).encode()
    with pytest.raises(ValueError, match="unsupported"):
        Brush.unpack(packed)
    for settings, match in [
        ({"opaque": {"base_value": float("inf")}}, "nonfinite"),
        ({"radius_logarithmic": {"base_value": 8}}, "radius"),
        ({"hardness": {"base_value": 2}}, "hardness"),
    ]:
        path = workdir / "brush.myb"
        path.write_text(json.dumps({"settings": settings}), encoding="utf-8")
        with pytest.raises(ValueError, match=match):
            import_myb(path)
