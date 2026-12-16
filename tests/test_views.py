import runpy
from pathlib import Path

import numpy as np
import pytest
from impasto import Canvas, ConflictError
from PIL import Image


def test_documented_example():
    code = runpy.run_path(str(Path(__file__).parents[1] / "examples/observe.py"))
    assert code["run"]().sample(1000, 500) == (255, 0, 0, 255)


def test_views_stale_and_cropped():
    c = Canvas(400, 300)
    a = c.view((100, 100, 300, 200), size=(100, 50))
    b = a.crop((10, 0, 60, 50), size=200)
    b.stroke([(100, 80)], color="red", size=12)
    assert c.sample(170, 140) == (255, 0, 0, 255)
    assert b.sample(100, 80) == (0, 0, 0, 0)
    with pytest.raises(ConflictError):
        a.stroke([(30, 30)])
    assert a.image().size == (100, 50)
    b.stroke([(101, 80)], color="blue")
    assert c.sample(170, 140) == (0, 0, 255, 255)


def test_numpy_readback_and_selection():
    c = Canvas(50, 50)
    a = np.full((18, 18, 4), [70, 202, 2, 128], dtype="u1")
    c.write(a, (5, 5))
    a[:] = 0
    snap = c.snapshot()
    pts = np.array([[5, 6], [16, 17], [39, 40]])
    assert snap.sample_many(pts).tolist() == [list(c.sample(x, y)) for x, y in pts]
    with pytest.raises(ValueError):
        c.sample_many([(-0.01, 0)])
    with pytest.raises(ValueError):
        c.read((0, 3, 80, 80))
    c.write(a, (5, 5), replace=True)
    assert not c.read().any()
    assert snap.sample(6, 6) == (70, 202, 2, 128)


def test_export_does_not_modify_or_flatten_project(tmp_path):
    c = Canvas(80, 80)
    c.fill("navy")
    c.configure(visible=False)
    c.layer("Dot")
    k = c.stroke([(40, 40)], "red", 16)
    before = c.summary()
    assert "history" in c.export_info()["omitted"]
    assert c.export(tmp_path / "a.png")["flattened"]
    with Image.open(tmp_path / "a.png") as image:
        assert image.size == c.size
        np.testing.assert_array_equal(np.array(image), c.read())
        assert np.array(image)[::79, ::79, 3].max() == 0
    with pytest.raises(ValueError):
        c.export(tmp_path / "a.psd")
    assert not (tmp_path / "a.psd").exists()
    assert c.summary() == before
    c.update(k, color="blue")
    assert c.sample(40, 40) == (0, 0, 255, 255)
