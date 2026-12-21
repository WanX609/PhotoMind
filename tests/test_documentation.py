"""Exercise the published examples in temporary locations, just as an SDK user would."""

import re
import runpy
import shutil
from pathlib import Path

import numpy as np
import pytest
from impasto import Brush, Canvas
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    "relative", ["README.md", "README_zh.md", "docs/START.md", "docs/SDK.md", "docs/EXPORT.md"]
)
def test_python_fences(relative, tmp_path, monkeypatch):
    blocks = re.findall(r"```python\n(.*?)```", (ROOT / relative).read_text("utf-8"), re.DOTALL)
    assert blocks
    gallery = tmp_path / "gallery"
    gallery.mkdir()
    shutil.copyfile(ROOT / "gallery/summer.impasto", gallery / "summer.impasto")
    if relative == "docs/EXPORT.md":
        shutil.copyfile(ROOT / "gallery/canopy.impasto", gallery / "canopy.impasto")
    monkeypatch.chdir(tmp_path)
    for i, block in enumerate(blocks):
        script = tmp_path / f"example-{i}.py"
        script.write_text(block, encoding="utf-8")
        runpy.run_path(str(script))
    if relative in ("README.md", "README_zh.md"):
        edited = Canvas.open("retouched.photomind")
        original = Canvas.open("gallery/summer.impasto")
        assert edited.version != original.version
        assert edited.undo() == original.version
    elif relative == "docs/START.md":
        assert Canvas.open("breeze.photomind").tags()["高光"]
        with Image.open("eye.png") as patch:
            assert patch.size == (295, 229)
    elif relative == "docs/SDK.md":
        assert Brush.load("linen.brush").texture
        assert Path("ribbon.png").exists()
    else:
        assert Path("delivery.psd").read_bytes().startswith(b"8BPS")
        with Image.open("delivery.png") as png:
            np.testing.assert_array_equal(png, Canvas.open("gallery/canopy.impasto").read())


def test_canopy_tutorial(tmp_path):
    tutorial = runpy.run_path(str(ROOT / "examples/canopy.py"))
    c = tutorial["run"](tmp_path)
    assert len(c.operations()) == 2002
    with Image.open(tmp_path / "thin.png") as thin:
        np.testing.assert_array_equal(thin, c.read())
    c.undo()
    with Image.open(tmp_path / "dense.png") as dense:
        np.testing.assert_array_equal(dense, c.read())
    assert len(c.operations()) == 3002
