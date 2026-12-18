"""Full precision crop checks and cross-request integrity for resident painting clients."""

import io
import os
import sqlite3
import zlib
from contextlib import closing

import numpy as np
import pytest
from impasto import PRESETS, Canvas, ConflictError
from impasto.bridge import Workspace
from PIL import Image


@pytest.mark.parametrize("brush", list(PRESETS))
def test_window_replay_is_pixel_exact_and_does_not_poison_snapshots(brush):
    c = Canvas(340, 230, tile_size=32)
    c.gradient((0, 60), (230, 80), "#d85321", "#1719da")
    layer = c.layer("glass", opacity=0.8)
    with c.selection((56, 70, 200, 153)):
        c.stroke(
            [(5, 45, 0.5), (158, 134, 1), (298, 52, 0.6)],
            "#8fc28a",
            63,
            opacity=0.64,
            seed=99,
            brush=brush,
        )
    c.layer("glow", clip=True, mode="screen")
    c.fill("#ac4d20")
    box = (99, 72, 162, 129)
    actual = c.read(box, linear=True)
    partial = c.read(box, layer=layer, linear=True)
    assert c.render_stats()["windows"] >= 2
    full = c.read(linear=True)
    c.clear_cache()
    np.testing.assert_array_equal(full, c.read(linear=True))
    np.testing.assert_array_equal(actual, full[72:129, 99:162])
    np.testing.assert_array_equal(partial, c.read(layer=layer, linear=True)[72:129, 99:162])
    # A public View keeps a stable snapshot that still covers the entire image.
    c.clear_cache()
    view = c.view(box)
    c.fill("red")
    np.testing.assert_array_equal(view.snapshot.read(linear=True), full)


def test_preview_skips_distant_marks_and_keeps_transform():
    c = Canvas(800, 400)
    with c.edit():
        for y in range(320):
            c.stroke([(400, y), (740, y)], "red", 2)
        c.stroke([(20, 40), (40, 20)], "green", 6)
    box = (9, 12, 75, 81)
    meta, png = Workspace._preview(c, box, 140)
    stats = c.render_stats()
    assert stats["operations"] == 1 and not stats["cached_bytes"]
    v = c.view(box, size=140)
    assert meta["scale"] == v.scale and meta["frame"]["box"] == v.box
    np.testing.assert_array_equal(Image.open(io.BytesIO(png)), v.image())


@pytest.mark.parametrize("adjustment", [True, False])
def test_distant_filter_dependencies_are_not_cropped(adjustment):
    c = Canvas(172, 72, tile_size=32)
    c.fill("white")
    c.stroke([(67, 36)], "navy", 32)
    if adjustment:
        c.adjustment("soft", "blur", 9)
    else:
        c.filter("blur", 9)
    actual = c.read((85, 28, 96, 44))
    assert c.render_stats()["windows"] == 0
    c.clear_cache()
    np.testing.assert_array_equal(actual, c.read()[28:44, 85:96])
    assert (actual[..., 0] < 255).any()


def project(path):
    c = Canvas(160, 92)
    with c.selection((0, 0, 130, 80)):
        mark = c.stroke([(11, 23), (80, 37)], "red", 10)
    c.save(path)
    return mark, c.version


@pytest.mark.parametrize("kind", ["page", "brush", "asset", "block", "layer", "state"])
def test_cached_content_still_requires_valid_storage(tmp_path, kind):
    path = tmp_path / "image.impasto"
    project(path)
    ws = Workspace(tmp_path, resident=True)
    ws.preview(path.name)
    assert ws._cache.objects
    stamp = path.stat()
    with closing(sqlite3.connect(path)) as db, db:
        assert db.execute(
            "UPDATE objects SET data=zeroblob(length(data)) WHERE kind=?", (kind,)
        ).rowcount
    os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    with pytest.raises((ValueError, zlib.error)):
        ws.preview(path.name)


def test_new_cursor_external_edits_rollback_and_file_switch(tmp_path):
    path = tmp_path / "scene.impasto"
    mark, base = project(path)
    ws = Workspace(tmp_path, resident=True)
    first = ws.open(path.name)
    before = first.read()
    second = ws.open(path.name)
    assert second is not first
    assert first._node(None).blocks[0].pages[0] is second._node(None).blocks[0].pages[0]
    np.testing.assert_array_equal(before, second.read())
    assert second.render_stats()["operations"] == 0
    # Unsaved changes must never leak out of a preview, even after a failed apply.
    change = [{"op": "update", "ids": [mark], "color": "blue"}]
    ws.preview_edit(path.name, base, change)
    with pytest.raises(ConflictError):
        ws.apply(path.name, base, change, within=(0, 0, 1, 1))
    np.testing.assert_array_equal(before, ws.open(path.name).read())
    outsider = Canvas.open(path)
    outsider.update(mark, color="green")
    outsider.save(path)
    with pytest.raises(ConflictError):
        ws.apply(path.name, base, change)
    np.testing.assert_array_equal(outsider.read(), ws.open(path.name).read())
    ws.navigate(path.name, "undo", outsider.version)
    np.testing.assert_array_equal(before, ws.open(path.name).read())
    other = tmp_path / "other.impasto"
    Canvas(37, 38).save(other)
    # The file can be replaced while the server is alive.
    other.replace(path)
    assert ws.open(path.name).size == (37, 38)
    assert not ws._cache.layers and not ws._cache.objects


def test_residency_budget_and_regular_workspace(tmp_path):
    path = tmp_path / "test.impasto"
    project(path)
    assert Workspace(tmp_path)._cache is None
    ws = Workspace(tmp_path, resident=True)
    ws._cache.budget = 8
    ws.preview(path.name)
    assert not ws._cache.objects and not ws._cache.layers
    np.testing.assert_array_equal(ws.open(path.name).read(), Canvas.open(path).read())
