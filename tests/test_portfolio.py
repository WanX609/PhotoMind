"""A stale layer can be invisible in both the flattened image and the saved preview."""

import hashlib
import json
import runpy
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pytest
from impasto import Canvas

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "portfolio.py"


@pytest.fixture
def study(tmp_path):
    gallery = tmp_path / "gallery"
    gallery.mkdir()
    doc = Canvas(97, 76)
    doc.fill("#303847")
    group = doc.group("群星")
    mask = np.zeros((76, 97), dtype="u1")
    mask[:, :52] = 255
    sky = doc.layer("光点", parent=group, opacity=0.76, mask=mask)
    doc.stroke([(20, 33)], "gold", 10)
    hidden = doc.stroke([(76, 33)], "orange", 10)
    doc.configure(sky, locked=True)
    doc.configure(group, locked=True)
    doc.layer("底稿", visible=False)
    doc.stroke([(49, 45)], "green", 10)
    doc.layer("空层")
    doc.export(gallery / "stars.png")
    doc.save(gallery / "stars.impasto")
    bundle = runpy.run_path(str(SCRIPT))["bundle"]
    bundle.__globals__.update(ROOT=tmp_path, WORKS=[("stars", "星光", "示例", "验收")])
    return doc, bundle, hidden


def test_offline_gallery_verifies_all_formats_and_does_not_clobber(study, tmp_path):
    doc, bundle, _ = study
    output = tmp_path / "画册"
    bundle(output)
    package = tmp_path / "画册.zip"
    original = package.read_bytes()
    with ZipFile(package) as z:
        manifest = json.loads(z.read("manifest.json"))
        hashes = manifest["sha256"]
        assert manifest["works"][0]["strokes"] == 3
        assert manifest["works"][0]["history"] == len(doc.history())
        assert set(z.namelist()) == {"manifest.json", *hashes}
        for name, digest in hashes.items():
            assert z.read(name) == (output / name).read_bytes()
            assert hashlib.sha256(z.read(name)).hexdigest() == digest
        page = z.read("index.html").decode("utf-8")
        assert "星光" in page and "__CATALOG__" not in page
    with pytest.raises(FileExistsError):
        bundle(output)
    assert package.read_bytes() == original


def test_stale_masked_paint_prevents_publication_even_if_composite_matches(study, tmp_path):
    doc, bundle, hidden = study
    ids = [n["id"] for n in doc.layers() if n["locked"]]
    expected = doc.read()
    for layer in ids:
        doc.configure(layer, locked=False)
    doc.update(hidden, color="blue")
    for layer in reversed(ids):
        doc.configure(layer, locked=True)
    np.testing.assert_array_equal(doc.read(), expected)
    doc.export(tmp_path / "stars.psd", psd_depth=8)
    doc.export(tmp_path / "stars.ora")
    with pytest.raises(AssertionError, match="Arrays are not equal"):
        bundle(tmp_path / "wrong", layers=tmp_path)
    assert not (tmp_path / "wrong").exists()
    assert not (tmp_path / "wrong.zip").exists()
    assert not list(tmp_path.glob(".impasto-gallery-*"))
