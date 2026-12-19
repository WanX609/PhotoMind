"""Short forms used or attempted by independent artists during the handoff studies."""

import re
import runpy
from pathlib import Path

import numpy as np
import pytest
from impasto import Canvas
from impasto.geometry import path
from PIL import Image


def test_painting_quick_start_works_in_an_empty_folder(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[1]
    guide = (root / "docs/QUICK_PAINT.md").read_text("utf8")
    sample = re.findall(r"```python\n(.*?)```", guide, flags=re.DOTALL)[0]
    monkeypatch.chdir(tmp_path)
    script = tmp_path / "painting.py"
    script.write_text(sample, encoding="utf8")
    runpy.run_path(str(script))
    with Image.open("final.png") as image:
        np.testing.assert_array_equal(Canvas.open("art.photomind").read(), image.convert("RGBA"))


@pytest.mark.parametrize("ext", ("png", "JpG", "jpeg", "WebP", "PSD", "ora", "tiff", "tif"))
def test_save_explains_export_before_creating_a_fake_image(tmp_path, ext):
    d = Canvas(16, 16)
    p = tmp_path / ("drawing." + ext)
    with pytest.raises(ValueError, match="export"):
        d.save(p)
    assert not p.exists()
    original = tmp_path / "v08.impasto"
    d.save(original)
    original.rename(p)  # A legacy project written under an image extension remains editable.
    old = Canvas.open(p)
    old.stroke([(1, 2)])
    old.save(p)
    assert Canvas.open(p).version == old.version
    with pytest.raises(ValueError, match="cannot replace"):
        old.export(p, background="white" if ext.lower() in ("jpeg", "jpg") else None)


@pytest.mark.parametrize("local", (False, True))
def test_absolute_paths_equal_their_sampled_points(local):
    curve = "M3 3 L7 8 Q15 0 22 10 C26 10 26 30 15 24"
    contour = curve + " L2 20 Z"

    def draw(resolve):
        c = Canvas(64, 64)
        view = c.view((6, 6, 60, 60), size=(32, 32)) if local else c
        view.polygon(resolve(contour), "red")
        view.brush_fill(resolve(contour), "orange", 2, seed=9)
        view.stroke(resolve(curve), "black", 2)
        c.erase(resolve("M8 8 L15 20"), 2)
        return c.read(), c.lasso(resolve(contour))

    for actual, expected in zip(draw(str), draw(path), strict=True):
        assert actual.any()
        np.testing.assert_array_equal(actual, expected)


def test_invalid_contour_does_not_partially_commit():
    c = Canvas(32, 32)
    v = c.version
    with pytest.raises(ValueError, match="coordinate pair"), c.edit("Contour"):
        c.polygon("M2 2 L2 22 22 22 Z", "red")
        c.stroke("M3 4 L3")
    assert c.version == v and not c.operations()
