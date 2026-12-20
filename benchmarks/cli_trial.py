"""Validate a fresh agent's three delivered files independently of its self-report."""

import argparse
import hashlib
import json
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

import numpy as np
from impasto import Canvas
from PIL import Image
from psd_tools import PSDImage


def state_hashes(path):
    # Each record points to a hash of the entire layer tree, all marks and all assets.
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        return {
            key: json.loads(data)[4]
            for key, data in db.execute("SELECT id,record FROM revisions ORDER BY rowid")
        }


def audit(folder):
    project = folder / "tree.impasto"
    src = Path("gallery/canopy.impasto")
    target = Canvas.open(src)
    initial = target.version
    ids = target.tags()["高光"]
    assert len(ids) == 2
    target.transform(ids, translate=(16, -9))
    with tempfile.TemporaryDirectory() as tmp:
        oracle = Path(tmp) / "expected.impasto"
        target.save(oracle)
        expected = state_hashes(oracle)[target.version]
    result = Canvas.open(project)
    seen = state_hashes(project)
    original = state_hashes(src)
    assert len(seen) == len(original) + 1
    assert all(seen[k] == v for k, v in original.items())
    assert seen[result.version] == expected
    assert result.tags()["高光"] == ids and result.layers() == target.layers()
    image = result.read()
    np.testing.assert_array_equal(image, target.read())
    with Image.open(project.with_suffix(".png")) as png:
        np.testing.assert_array_equal(image, png)
    psd = PSDImage.open(project.with_suffix(".psd"))
    if psd.depth == 16:
        linear = result.read(linear=True)
        np.testing.assert_allclose(psd.numpy("color"), linear[..., :3], atol=1 / 65535)
        np.testing.assert_allclose(psd.numpy("shape"), linear[..., 3:], atol=1 / 65535)
    else:
        np.testing.assert_array_equal(image, psd.topil(apply_icc=False))
    assert [node.name for node in psd] == [n["name"] for n in target.layers()]
    for node, layer in zip(psd, result.layers(), strict=True):
        if psd.depth == 16:
            goal = result.read(linear=True, layer=layer["id"])
            actual = np.zeros_like(goal)
            if node.has_pixels():
                l, t, r, b = node.bbox
                actual[t:b, l:r, :3] = node.numpy("color")
                actual[t:b, l:r, 3:] = node.numpy("shape")
            np.testing.assert_allclose(actual[..., 3], goal[..., 3], atol=1 / 65535)
            keep = goal[..., 3] > 1 / 65535
            np.testing.assert_allclose(actual[keep], goal[keep], atol=1 / 65535)
            continue
        actual = Image.new("RGBA", image.shape[1::-1])
        actual.paste(node.topil(apply_icc=False), (node.left, node.top))
        goal = result.read(layer=layer["id"])
        np.testing.assert_array_equal(np.asarray(actual)[:, :, 3], goal[:, :, 3])
        np.testing.assert_array_equal(np.asarray(actual)[goal[..., 3] > 0], goal[goal[..., 3] > 0])
    after = result.snapshot()
    assert result.undo() == initial
    delta = after.changes(result.snapshot())
    np.testing.assert_array_equal(result.read(), target.read(revision=initial))
    assert result.redo() == after.version
    return {
        "trial": folder.name,
        "new_revisions": 1,
        "unchanged_revisions": len(original),
        "marks_in_layers": [n["count"] for n in result.layers()],
        "matched_expected_tree_hash": expected,
        "changed_identifiers": list(ids),
        "changed_pixels": delta,
        "rgba_sha256": hashlib.sha256(image).hexdigest(),
        "png_and_psd_merged_match": True,
        "individual_psd_layers_match": True,
        "undo_redo_matches": True,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("folders", type=Path, nargs="+")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    data = json.dumps([audit(f) for f in args.folders], indent=2) + "\n"
    if args.output:
        args.output.write_text(data, encoding="utf-8")
    print(data)


if __name__ == "__main__":
    main()
