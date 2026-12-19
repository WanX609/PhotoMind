"""Background jobs must never share mutable edit state or overwrite quick exports."""

from threading import Event

import numpy as np
import pytest
from impasto import Canvas
from impasto.exporting import Plan
from PIL import Image

from desktop.engine import Studio


def test_background_uses_requested_revision_and_never_blocks_following_edits(tmp_path, monkeypatch):
    app = Studio(tmp_path)
    data = app.request("new", 1, {"width": 96, "height": 48, "background": "white"})
    original = Plan.write
    started, release = Event(), Event()

    def slow(self, *args, **kwargs):
        started.set()
        assert release.wait(8)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Plan, "write", slow)
    path = tmp_path / "file.png"
    body = {"base": data["revision"], "quick": True, "output_size": [32, 16]}
    try:
        app.request("exportStart", 1, body, path)
        assert started.wait(4)
        assert app.request("exportStatus", 1)["status"] == "running"
        data2 = app.request(
            "edit",
            1,
            {
                "base": data["revision"],
                "layer": data["active"],
                "kind": "stroke",
                "label": "新一笔",
                "args": {"path": [[12, 12]], "size": 14, "color": "blue"},
            },
        )
        assert data2["revision"] != data["revision"]
        assert data2["size"] == (96, 48)
    finally:
        release.set()
    app.exporting.worker.join(5)
    result = app.request("exportStatus", 1)
    assert result["revision"] == data["revision"]
    with Image.open(path) as im:
        assert im.size == (32, 16) and np.array(im).min() == 255
    app.request("exportStart", 1, {**body, "base": data2["revision"]}, path)
    app.exporting.worker.join(5)
    assert app.request("exportStatus", 1)["status"] == "error"
    with Image.open(path) as im:
        assert np.array(im).min() == 255
    assert not list(tmp_path.glob("*.tmp"))


def test_cancel_before_publication_and_export_series(tmp_path, monkeypatch):
    app = Studio(tmp_path)
    doc = Canvas(96, 48)
    doc.fill("orange")
    source = tmp_path / "source.photomind"
    doc.save(source)
    target = tmp_path / "file.png"
    original = Plan.write
    started, release = Event(), Event()

    def hold(self, *args, **kwargs):
        started.set()
        assert release.wait(8)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Plan, "write", hold)
    body = {"source": str(source), "quick": True}
    try:
        app.request("exportFile", 0, body, target)
        assert started.wait(4)
        app.request("exportCancel", 0)
    finally:
        release.set()
    app.exporting.worker.join(5)
    assert app.request("exportStatus", 0)["status"] == "cancelled"
    assert not target.exists() and not list(tmp_path.glob("*.tmp"))
    app.request("exportFile", 0, body, target)
    app.exporting.worker.join(5)
    assert app.request("exportStatus", 0)["status"] == "done"
    with Image.open(target) as im:
        assert np.array_equal(np.asarray(im), doc.read())


def test_custom_resolution_headless_preserves_history(tmp_path):
    doc = Canvas(96, 48)
    doc.fill("pink")
    version = doc.version
    pixels = doc.read()
    for fmt in ("jpg", "png", "webp", "tiff"):
        target = tmp_path / ("image." + fmt)
        result = doc.export(target, output_size=(36, 18))
        assert result["size"] == (36, 18)
        with Image.open(target) as im:
            assert im.size == (36, 18)
    for fmt in ("mp4", "psd", "ora"):
        with pytest.raises(ValueError):
            doc.export(tmp_path / ("image." + fmt), output_size=(36, 18))
    assert doc.version == version and np.array_equal(pixels, doc.read())
