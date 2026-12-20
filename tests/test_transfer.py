"""Sparse preview and interchange must agree with reading the entire original grid."""

import io
import zipfile
from xml.etree import ElementTree as ET

import numpy as np
import pytest
from impasto import Canvas
from impasto.viewer import _Studio
from PIL import Image
from psd_tools import PSDImage


@pytest.mark.parametrize(
    "size", [(781, 557), (543, 907), (605, 403), (512, 128), (271, 17), (7, 405), (901, 1)]
)
def test_sparse_thumbnails_match_full_canvas(size):
    w, h = size
    doc = Canvas(w, h, tile_size=32)
    studio = _Studio(1024)
    for x, y in [(2, 3), (w // 2, h // 2), (w - 3, h - 4)]:
        doc.layer("local")
        doc.stroke([(x - 7, y + 12), (x + 7, y - 12)], "#9d7b48b7", 49, brush="soft")
        surface = doc.snapshot(layer=doc.active)._surface
        small = studio._thumbnail(surface, size)
        ref = studio._image(surface, size, 60)
        np.testing.assert_array_equal(small, ref)
    doc.layer("clear")
    surface = doc.snapshot(layer=doc.active)._surface
    assert surface.tile_bounds() is None
    np.testing.assert_array_equal(
        studio._thumbnail(surface, size), studio._image(surface, size, 60)
    )


@pytest.mark.parametrize("parallel", [False, True])
@pytest.mark.parametrize("tile_size", [16, 64, 256])
def test_read_across_blank_and_partial_tiles(parallel, tile_size):
    w, h = 775, 541
    c = Canvas(w, h, parallel=parallel, tile_size=tile_size)
    a = np.zeros((h, w, 4), dtype="u1")
    patch = np.random.default_rng(497).integers(1, 256, (116, 75, 4), dtype="u1")
    c.write(patch, (101, 69))
    a[69:185, 101:176] = patch
    c.write(patch, (730, 510))
    a[510:, 730:] = patch[:31, :45]
    s = c.snapshot()
    np.testing.assert_array_equal(s.read(), a)
    all_linear = s.read(linear=True)
    assert not np.any(all_linear[220:490])
    for box in [(15, 25, 774, 541), (14, 77, 767, 456), (420, 510, 775, 541), (250, 29, 251, 31)]:
        x, y, r, b = box
        np.testing.assert_array_equal(s.read(box), a[y:b, x:r])
        np.testing.assert_array_equal(s.read(box, linear=True), all_linear[y:b, x:r])


def test_sparse_empty_and_erased_layers_keep_positions(tmp_path):
    c = Canvas(1001, 611, tile_size=64)
    c.configure(name="blank")
    c.layer("erased")
    c.stroke([(41, 91)], "green", 8)
    c.erase([(41, 91)], 100, hardness=1)
    corner = c.layer("corner")
    c.stroke([(989, 597), (1030, 640)], "gold", 30, opacity=0.75)
    raw = c.snapshot(layer=corner)
    area = raw._surface.tile_bounds()
    assert 800 < area[0] <= 980 and 450 < area[1] <= 600
    assert area[2:] == c.size
    expected = raw.image()
    c.export(tmp_path / "corner.psd", psd_depth=8)
    c.export(tmp_path / "corner.ora")
    psd = PSDImage.open(tmp_path / "corner.psd")
    assert not psd[0].has_pixels() and not psd[1].has_pixels()
    assert psd[2].bbox == expected.getbbox()
    np.testing.assert_array_equal(psd[2].topil(apply_icc=False), expected.crop(expected.getbbox()))
    with zipfile.ZipFile(tmp_path / "corner.ora") as archive:
        layers = ET.fromstring(archive.read("stack.xml")).findall(".//layer")
        for n, node in enumerate(layers):
            with Image.open(io.BytesIO(archive.read(node.get("src")))) as img:
                if n > 0:
                    assert img.size == (1, 1) and img.getbbox() is None
                else:
                    canvas = Image.new("RGBA", c.size)
                    canvas.paste(img, (int(node.get("x")), int(node.get("y"))))
                    np.testing.assert_array_equal(canvas, expected)
