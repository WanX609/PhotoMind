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


@pytest.mark.parametrize("tile", [32, 128])
def test_two_wet_strokes_carry_color_from_outside_the_window(tile):
    doc = Canvas(520, 240, tile_size=tile)
    with doc.edit("two dependent brush paths"):
        doc.stroke([(26, 88)], "orange", 33)
        doc.stroke([(26, 88), (134, 88)], size=22, brush="smudge", pickup=0.03)
        doc.stroke([(125, 88), (244, 88)], size=18, brush="smudge", pickup=0.02)
        for i in range(100):
            doc.stroke([(340, i), (495, i)], "blue", 14, brush="wet_oil")
    box = (205, 74, 239, 105)
    crop = doc.read(box, linear=True)
    assert crop[..., 3].max() > 0
    assert doc.render_stats()["operations"] == 3
    np.testing.assert_array_equal(doc.read(box, linear=True), crop)
    assert doc.render_stats()["cache_hits"] == 1
    # Neither a partial layer nor its clipped bounds can affect a full read.
    full = doc.read(linear=True)
    assert full[:105, 370:, 3].max() > 0
    np.testing.assert_array_equal(crop, full[74:105, 205:239])
    doc.clear_cache()
    np.testing.assert_array_equal(full, doc.read(linear=True))


@pytest.mark.parametrize("parallel", [True, False])
def test_neighbor_windows_keep_center_precision_across_a_wet_edit(parallel):
    doc = Canvas(520, 240, tile_size=32, parallel=parallel)
    first = None
    targets = []
    with doc.edit("wet layers with remote pigment pickup"):
        for i in range(4):
            layer = doc.layer(f"wash {i}", opacity=0.7, visible=i != 3)
            if i != 3:
                targets.append((layer, "window"))
            ink = doc.stroke([(26, 88)], "orange", 33)
            if not i:
                first = ink
            doc.stroke([(26, 88), (134, 88)], size=22, brush="smudge", pickup=0.03)
            doc.stroke([(125, 88), (244, 88)], size=18, brush="smudge", pickup=0.02)
            for y in range(129):
                doc.stroke([(352, y), (495, y)], "blue", 14, brush="wet_oil")
    renderer = doc._renderer
    renderer.budget = 12 * 1024**2
    region = (206, 74, 233, 105)
    first_read = doc.read(region, linear=True)
    assert targets == [key for key in renderer.cache if isinstance(key, tuple)]
    ops = doc.render_stats()["operations"]
    other = (199, 59, 246, 124)
    second = doc.read(other, linear=True)
    if parallel:
        assert ops == doc.render_stats()["operations"] == 9
    cold = doc.fork()
    cold.clear_cache()
    expected = cold.read(linear=True)
    np.testing.assert_array_equal(expected[74:105, 206:233], first_read)
    np.testing.assert_array_equal(expected[59:124, 199:246], second)
    doc.update(first, color="blue")
    changed = doc.read(other, linear=True)
    assert not np.array_equal(changed, second)
    np.testing.assert_array_equal(changed, doc.fork().read(linear=True)[59:124, 199:246])
    assert renderer.cached_bytes <= renderer.budget
    doc.clear_cache()
    renderer.budget = 1024**2
    assert not renderer.cache
    np.testing.assert_array_equal(doc.read(other, linear=True), changed)
    assert renderer.cached_bytes <= renderer.budget


def test_resident_wet_patch_verifies_all_upstream_edits_and_obeys_budget(tmp_path):
    path = tmp_path / "wet.photomind"
    doc = Canvas(450, 220)
    first = doc.stroke([(27, 64)], "red", 44)
    doc.stroke([(27, 64), (152, 60)], size=26, brush="smudge", pickup=0.03)
    doc.save(path)
    ws = Workspace(tmp_path, resident=True)
    box = (122, 47, 156, 76)
    a = ws.open(path.name)
    first_read = a.read(box, linear=True)
    b = ws.open(path.name)
    np.testing.assert_array_equal(first_read, b.read(box, linear=True))
    assert not b.render_stats()["operations"]
    doc.update(first, color="blue")
    doc.save(path)
    c = ws.open(path.name)
    actual = c.read(box, linear=True)
    assert not np.array_equal(first_read, actual)
    np.testing.assert_array_equal(doc.read(linear=True)[47:76, 122:156], actual)
    ws._cache.budget = ws._cache.shared = 1024 * 1024
    d = ws.open(path.name)
    assert d._renderer.budget < 512 * 1024**2
    assert d._renderer.cached_bytes <= d._renderer.budget
    np.testing.assert_array_equal(d.read(box, linear=True), actual)


def test_clustered_color_queries_preserve_layers_versions_and_region_cost(tmp_path):
    doc = Canvas(672, 400, tile_size=32)
    with doc.edit("distant paint"):
        for y in range(320):
            doc.stroke([(403, y), (591, y)], "blue", 6)
        source = doc.stroke([(21, 42)], "#e52327", 16)
    early = doc.version
    glass = doc.layer("glass", opacity=0.6)
    top = doc.stroke([(21, 42), (38, 56)], "#189ace", 14, brush="wet_oil")
    points = [(21, 42), (29.6, 52.9), (46.5, 57)]
    box = (19, 39, 47, 58)
    path = tmp_path / "sample.photomind"
    doc.save(path)
    ws = Workspace(tmp_path, resident=True)
    empty = Canvas.open(path)
    early_pixels = empty.sample_many(points, revision=early)
    assert empty.render_stats()["operations"] == 1
    assert early_pixels[0].tolist() == [229, 35, 39, 255]
    doc.clear_cache()
    palette = doc.palette(box)
    assert doc.render_stats()["operations"] == 2
    full = doc.read()
    assert palette == doc.palette(box)
    for opts in ({"only": [top]}, {"without": source}, {"layer": glass}, {"revision": early}, {}):
        expected = doc.snapshot(**opts).sample_many(points)
        actual = ws.sample(path.name, points, **opts)["rgba"]
        np.testing.assert_array_equal(expected, actual)
        np.testing.assert_array_equal(
            ws.sample(path.name, points[:1], **opts)["rgba"], expected[:1]
        )
    np.testing.assert_array_equal(doc.read(), full)


def test_dense_wet_layer_reuses_complete_paint_between_distant_regions():
    doc = Canvas(240, 96, tile_size=32)
    with doc.edit():
        for _ in range(130):
            doc.stroke([(24, 49), (186, 52)], "gold", 6, brush="wet_oil", opacity=0.15)
        doc.stroke([(216, 20)], "green", 5)
    patch = doc.read((21, 47, 36, 56), linear=True)
    assert doc.render_stats()["full"] == 1
    assert doc.render_stats()["operations"] == 131
    far = doc.read((208, 10, 223, 31), linear=True)
    assert far[..., 3].max() > 0
    assert doc.render_stats()["cache_hits"] == 1
    doc.clear_cache()
    full = doc.read(linear=True)
    np.testing.assert_array_equal(patch, full[47:56, 21:36])
    np.testing.assert_array_equal(far, full[10:31, 208:223])


def test_cold_canvas_preview_skips_hidden_layers_and_matches_serial():
    doc = Canvas(368, 192, tile_size=32)
    with doc.edit():
        for i in range(3):
            layer = doc.layer(str(i))
            for y in range(280):
                doc.stroke([(50, y // 2), (250, 136 - y // 3)], "red", 2, opacity=0.52)
        doc.configure(layer, visible=False)
    preview = Workspace._preview(doc, None, 228)[1]
    assert doc.render_stats()["operations"] == 560
    doc.clear_cache()
    doc._renderer.parallel = False
    assert Workspace._preview(doc, None, 228)[1] == preview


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


def test_warm_scan_verifies_bytes_without_one_query_per_brush(tmp_path, monkeypatch):
    from impasto import storage

    path = tmp_path / "warm.photomind"
    doc = Canvas(48, 32)
    with doc.edit():
        for i in range(600):
            doc.stroke([(i % 48, i % 32)], "blue", 3, opacity=(i + 1) / 601)
    doc.save(path)
    ws = Workspace(tmp_path, resident=True)
    first = ws.open(path.name)
    stored = ws._cache.objects
    assert sum(kind == "brush" for kind, _ in stored) == 600
    calls = []
    packed = storage._packed

    def read(db, key, kind):
        if kind in ("brush", "page", "block"):
            calls.append((kind, key))
        return packed(db, key, kind)

    monkeypatch.setattr(storage, "_packed", read)
    second = ws.open(path.name)
    assert not calls
    assert all(ws._cache.objects[tag] is entry for tag, entry in stored.items())
    assert first.image().tobytes() == second.image().tobytes()

    # The transient scan buffer must still authenticate each referenced block.
    with closing(sqlite3.connect(path)) as db, db:
        block, original = db.execute(
            "SELECT digest, data FROM objects WHERE kind='block'"
        ).fetchone()
        db.execute("UPDATE objects SET data=? WHERE digest=?", (zlib.compress(b"bad"), block))
    with pytest.raises(ValueError, match="corrupt block"):
        ws.open(path.name)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE objects SET data=? WHERE digest=?", (original, block))
    calls.clear()

    # A different valid encoding must pass the original digest check once.
    with closing(sqlite3.connect(path)) as db, db:
        digest, data = db.execute("SELECT digest, data FROM objects WHERE kind='brush'").fetchone()
        alternate = zlib.compress(zlib.decompress(data), 0)
        assert alternate != data
        db.execute("UPDATE objects SET data=? WHERE digest=?", (alternate, digest))
    assert ws.open(path.name).image().tobytes() == second.image().tobytes()
    assert calls == [("brush", digest)]
    calls.clear()
    ws.open(path.name)
    assert not calls

    # Cancellation and a broken dependency cannot publish a partial graph.
    stored = ws._cache.objects
    checks = []

    def cancel():
        checks.append(1)
        if len(checks) == 2:
            raise InterruptedError

    ws._cache.check = cancel
    with pytest.raises(InterruptedError):
        ws.open(path.name)
    ws._cache.check = None
    assert ws._cache.objects is stored
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE objects SET data=zeroblob(20) WHERE digest=?", (digest,))
    with pytest.raises((ValueError, zlib.error)):
        ws.open(path.name)
    assert ws._cache.objects is stored
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("DELETE FROM objects WHERE digest=?", (digest,))
    with pytest.raises(ValueError, match="missing brush"):
        ws.open(path.name)
    assert ws._cache.objects is stored


@pytest.mark.parametrize("compact", [False, True])
def test_verified_brush_promotion_charges_once_and_abandons_oversize_graph(tmp_path, compact):
    from impasto import storage

    path = tmp_path / "repeated.photomind"
    source = Canvas(48, 32)
    with source.edit():
        for i in range(1200):
            j = i % 600
            source.stroke([(i % 48, i % 32)], "navy", 2, opacity=0.56, flow=(j + 1) / 601)
    if compact:
        source.export(path, policy="compact")
    else:
        source.save(path)
    cache = storage.ReadCache()
    original = storage.load(Canvas, path, resident=cache)
    expected = original.read(linear=True)
    assert sum(kind == "brush" for kind, _ in cache.objects) == 600
    cost = sum(entry[2] for entry in cache.objects.values())
    # Multiple pages use each brush. An exact fit must retain all of them.
    cache.budget = cost
    previous = cache.objects
    warm = storage.load(Canvas, path, resident=cache)
    assert cache.objects.keys() == previous.keys()
    assert all(entry is previous[tag] for tag, entry in cache.objects.items())
    np.testing.assert_array_equal(warm.read(linear=True), expected)
    # Exhaust the budget while promoting brushes. Never publish a partial
    # cache or make the rest of the read depend on a retained renderer.
    cache.budget = cost // 3
    limited = storage.load(Canvas, path, resident=cache)
    assert not cache.objects and not cache.layers
    np.testing.assert_array_equal(limited.read(linear=True), expected)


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


@pytest.mark.parametrize("parallel", [False, True])
@pytest.mark.parametrize("upper", [False, True])
def test_overflow_keeps_unchanged_underpainting_in_one_pass(parallel, upper):
    doc = Canvas(192, 128, tile_size=64, parallel=parallel)
    with doc.edit():
        for i in range(5):
            if i:
                doc.layer(str(i))
            doc.fill((i * 50, 78, 139, 116))
            doc.strokes([[(i, y), (182, y + 8)] for y in range(110)], "teal", 2)
        layer = doc.layer("edit", opacity=0.7, mode="screen")
        mark = doc.stroke([(44, 21), (70, 52)], "red", 12, brush="wet_oil")
        if upper:
            doc.layer("veil", opacity=0.6)
            doc.stroke([(22, 29), (99, 40)], "gold", 15)
            doc.activate(layer)
    renderer = doc._renderer
    renderer.budget = 3 * (renderer._index_bytes + renderer._slots * renderer._tile_bytes)
    before = doc.read(linear=True)
    assert renderer.stats["operations"] == sum(n["count"] for n in doc.layers())
    assert renderer.cached_bytes <= renderer.budget
    doc.update(mark, color="blue")
    renderer.reset_stats()
    region = doc.read((31, 25, 62, 48), linear=True)
    after = doc.read(linear=True)
    assert renderer.stats["operations"] <= 2
    assert not np.array_equal(before, after)
    np.testing.assert_array_equal(region, after[25:48, 31:62])
    assert renderer.cached_bytes <= renderer.budget
    doc.undo()
    np.testing.assert_array_equal(doc.read(linear=True), before)
    doc.redo()
    doc.clear_cache()
    np.testing.assert_array_equal(doc.read(linear=True), after)


def test_reopened_stack_revalidates_nested_dependencies_and_ignores_failed_trials(tmp_path):
    path = tmp_path / "group.photomind"
    c = Canvas(96, 68, tile_size=32)
    c.fill("black")
    group = c.group("masked", opacity=0.7)
    c.layer("source", parent=group)
    key = c.stroke([(20, 10)], "red", 14)
    c.save(path)
    ws = Workspace(tmp_path, resident=True)
    ws.preview(path.name)
    c.layer("above", parent=None)
    c.stroke([(67, 50)], "white", 7)
    c.save()
    doc = ws.open(path.name)
    np.testing.assert_array_equal(doc.read(), c.read())
    doc.update(key, color="blue")
    alternate = doc.read()
    assert not np.array_equal(alternate, c.read())
    np.testing.assert_array_equal(ws.open(path.name).read(), c.read())
    c.configure(group, visible=False)
    c.save()
    np.testing.assert_array_equal(ws.open(path.name).read(), c.read())


def test_small_resident_stack_keeps_editable_layers_without_a_second_full_canvas(tmp_path):
    path = tmp_path / "small.photomind"
    doc = Canvas(148, 100, tile_size=32)
    bottom = doc.active
    doc.fill("#102030")
    top = doc.layer("light")
    doc.stroke([(64, 19), (41, 48)], "white", 8)
    doc.save(path)
    ws = Workspace(tmp_path, resident=True)
    active = ws.open(path.name)
    before = active.read(linear=True)
    r = active._renderer
    assert r.composite is not None
    full = r._surface_bytes(r.composite.image)
    used = r.cached_bytes
    ws.release_covered()
    assert r.cached_bytes == used - full
    assert set(r.cache) == {top, bottom}
    latest = ws.open(path.name)
    np.testing.assert_array_equal(latest.read(linear=True), before)
    assert latest.render_stats()["operations"] == 0
    # If a layer was evicted, keep the only complete cached representation.
    last = latest._renderer
    del last.cache[bottom]
    ws.release_covered()
    assert last.composite is not None
    np.testing.assert_array_equal(latest.read(linear=True), before)
    assert latest.render_stats()["operations"] == 0


def test_reopening_stored_layers_does_not_pin_a_redundant_composite(tmp_path):
    path = tmp_path / "reopen.photomind"
    doc = Canvas(896, 640)
    doc.fill("navy")
    doc.layer("water")
    mark = doc.stroke([(21, 90), (489, 170)], "gold", 37, brush="wet_oil")
    doc.save(path)
    expected = doc.read(linear=True).tobytes()
    ws = Workspace(tmp_path, resident=True)
    for i in range(3):
        view = ws.open(path.name)
        assert view.read(linear=True).tobytes() == expected
        if i:
            assert view.render_stats()["operations"] == 0
        r = view._renderer
        ws.release_covered()
        assert set(r.cache) == set(view._state.roots)
        assert r.composite is None
        if not i:
            charged = r.cached_bytes
        assert r.cached_bytes == charged
    # A real change on disk, with the same layer and operation IDs, must
    # invalidate that coverage even if all other pages are still shared.
    other = Canvas.open(path)
    other.update([mark], color="red")
    other.save()
    changed = ws.open(path.name)
    assert not changed._renderer._has_layers(changed._state)
    actual = changed.read(linear=True).tobytes()
    assert actual != expected and actual == other.read(linear=True).tobytes()
    ws.release_covered()
    assert changed._renderer.composite is None


def test_single_wire_view_streams_below_the_active_layer_and_preserves_edits(tmp_path, monkeypatch):
    monkeypatch.setattr(os, "cpu_count", lambda: 4)
    path = tmp_path / "paper.photomind"
    c = Canvas(192, 128, tile_size=32)
    with c.edit():
        c.fill("navy")
        for i in range(6):
            c.layer(str(i))
            c.strokes([[(19, 17), (22, 23)]] * 90, "orange", 4)
        active = c.layer("working")
        c.stroke([(52, 42), (40, 61)], "red", 17, brush="wet_oil")
        top = c.layer("light")
        c.stroke([(30, 48)], "ivory", 6)
        c.activate(active)
    c.save(path)
    expected = c.read(linear=True)

    for compact in (False, True):
        ws = Workspace(tmp_path, resident=True, _compact_feedback=compact)
        open_project = ws.open

        def limited(name, open_project=open_project):
            doc = open_project(name)
            doc._renderer.budget = 4 * doc._renderer._dense_bytes
            return doc

        monkeypatch.setattr(ws, "open", limited)
        _, png = ws.preview(path.name)
        r = ws._cache._renderer
        assert Image.open(io.BytesIO(png)).tobytes() == c.image().tobytes()
        assert r.stats["operations"] == 543
        assert r.composite and r.composite.release_pending
        assert {active, top} <= r.cache.keys()
        assert (len(r.cache) == 2) is compact
        ws.release_covered()
        assert set(r.cache) == {active, top}
        reopened = ws.open(path.name)
        np.testing.assert_array_equal(reopened.read(linear=True), expected)
        assert reopened.render_stats()["operations"] == 0
        reopened.stroke([(53, 50)], "gold", 7)
        edited = reopened.read(linear=True)
        assert reopened.render_stats()["operations"] == 1
        reopened.clear_cache()
        np.testing.assert_array_equal(reopened.read(linear=True), edited)
        reopened.undo()
        np.testing.assert_array_equal(reopened.read(linear=True), expected)


@pytest.mark.parametrize("far", [False, True])
def test_streaming_does_not_trade_all_sparse_layers_for_a_backdrop(monkeypatch, far):
    monkeypatch.setattr(os, "cpu_count", lambda: 4)
    c = Canvas(512, 384, tile_size=64)
    base = c.active
    with c.edit():
        c.fill("navy")
        c.strokes([[(21, 8)]] * 512, "gold", 4)
        for i in range(2 if far else 16):
            c.layer(str(i))
            if far:
                c.strokes([[(15 + i, 16)], [(492 - i, 368)]], "red", 4)
            else:
                c.stroke([(14, 14)], "red", 4)
    r = c._renderer
    r.stream_covered = True
    r.budget = 2 * r._dense_bytes
    c.read()
    # The full base and all dabs fit. A second paper-size allocation would
    # displace the base, forcing the next edit to replay 513 operations.
    assert r.composite is None and len(r.cache) == len(c._state.roots)
    r.reset_stats()
    c.stroke([(45, 90)], "teal", 5, layer=base)
    actual = c.read(linear=True)
    assert r.stats["operations"] == 1
    c.clear_cache()
    np.testing.assert_array_equal(c.read(linear=True), actual)


@pytest.mark.parametrize("boundary", ["hidden", "clip", "clipped", "effect", "group", "nested"])
def test_streaming_never_splits_an_ineligible_stack(monkeypatch, boundary):
    monkeypatch.setattr(os, "cpu_count", lambda: 4)
    c = Canvas(128, 96, tile_size=32)
    base = c.active
    with c.edit():
        c.fill("black")
        c.strokes([[(11, 10)]] * 512, "orange", 8)
        c.layer("shadow")
        c.stroke([(45, 74)], "blue", 12)
        if boundary == "effect":
            c.adjustment("haze", "saturation", 0.5)
            c.activate(base)
        elif boundary == "group":
            c.group("empty", mode="pass_through")
            c.activate(base)
        else:
            parent = c.group("nested") if boundary == "nested" else None
            target = c.layer("working", parent=parent, clip=boundary == "clip")
            c.stroke([(45, 74)], "red", 8)
            if boundary == "hidden":
                c.configure(target, visible=False)
            if boundary == "clipped":
                c.layer("clip", clip=True)
                c.stroke([(45, 74)], "white", 4)
                c.activate(target)
    expected = c.read(linear=True)
    c.clear_cache()
    r = c._renderer
    r.stream_covered = True
    r.budget = 2 * r._dense_bytes
    assert not r._checkpoint_cut(c._state)
    np.testing.assert_array_equal(c.read(linear=True), expected)
    assert not r.composite or not r.composite.release_pending


def test_resident_idle_releases_only_covered_layers_and_keeps_the_real_trial_base(tmp_path):
    path = tmp_path / "working.photomind"
    original = Canvas(176, 126, tile_size=32)
    with original.edit():
        original.fill("teal")
        for i in range(8):
            original.layer(str(i))
            original.fill((i * 14, 102, 93, 47))
            original.stroke([(i, 115), (112, 21)], "salmon", 5)
        top = original.layer("active")
        original.stroke([(50, 20), (70, 50)], "blue", 6, brush="wet_oil")
    original.save(path)
    ws = Workspace(tmp_path, resident=True)
    doc = ws.open(path.name)
    r = doc._renderer
    r.budget = 5 * (r._index_bytes + r._slots * r._tile_bytes)
    before = doc.image().tobytes()
    assert r.composite and len(r.cache) > 1
    full = r.cached_bytes
    ws.release_covered()
    assert r.cached_bytes < full and list(r.cache) == [top]
    # Don't throw away a lower layer the user explicitly asked to inspect.
    key = doc._state.roots[1]
    doc.image(layer=key)
    ws.release_covered()
    assert key in r.cache
    meta, png = ws.preview_edit(
        path.name,
        doc.version,
        {"try": [{"op": "stroke", "path": [[44, 32], [111, 77]], "color": "gold", "size": 9}]},
    )
    trial = ws._proposal.doc
    assert not trial.render_stats()["cached_bytes"]
    ws.release_covered()
    reloaded = ws.open(path.name)
    assert reloaded.image().tobytes() == before
    assert reloaded.render_stats()["operations"] == 0
    trial.render_stats(reset=True)
    result = ws.apply(path.name, doc.version, {"accept": meta["trial"]}, feedback="preview")
    assert result["image"].tobytes() == Image.open(io.BytesIO(png)).tobytes() != before
    assert trial.render_stats()["operations"] == 0
    assert result["image"].tobytes() == Canvas.open(path).image().tobytes()

    # A background change must invalidate the prefix, even after an adopted
    # trial and after crossing the boundary between two resident requests.
    latest = ws.open(path.name)
    approved = latest.read(linear=True)
    ws.release_covered()
    latest.configure(key, visible=False)
    changed = latest.read(linear=True)
    assert not np.array_equal(approved, changed)
    latest.save()
    ws.release_covered()
    np.testing.assert_array_equal(Canvas.open(path).read(linear=True), changed)
    latest = ws.open(path.name)
    latest.undo()
    np.testing.assert_array_equal(latest.read(linear=True), approved)
    latest.redo()
    np.testing.assert_array_equal(latest.read(linear=True), changed)


@pytest.mark.parametrize("tile", [32, 128])
@pytest.mark.parametrize("packed", [False, True])
def test_local_snapshot_reuses_only_unaffected_tiles(tile, packed):
    doc = Canvas(781, 687, tile_size=tile)
    with doc.edit():
        paper = doc.active
        doc.gradient((0, 0), doc.size, "navy", "gold")
        group = doc.group("tints", opacity=0.8)
        wash = doc.layer("wash", parent=group, mode="multiply")
        doc.fill("#cf135c99")
        doc.stroke([(242, 255), (257, 268)], "teal", 47)
        doc.layer("light", parent=group, clip=True, mode="screen")
        doc.fill("#fa552266")
    before = doc.snapshot()
    original = before.read(linear=True).tobytes()
    if packed:
        doc._renderer.store_tiles()
    doc.render_stats(reset=True)
    with doc.edit(), doc.selection((213, 206, 319, 308)):
        doc.stroke([(238, 247), (269, 272)], "white", 18, brush="wet_oil", layer=wash)
        doc.stroke([(259, 242), (273, 282)], "red", 22, brush="smudge", layer=wash)
        doc.stroke([(225, 255)], "orange", 17, layer=paper)
    after = doc._updated_snapshot(before)
    assert doc.render_stats()["incremental"] == 1
    assert before.changes(after, within=(250, 250, 270, 270))["outside"] > 0
    assert before.read(linear=True).tobytes() == original
    # Neither a patch nor a borrowed layer may become a cached full canvas.
    current = after.read(linear=True).tobytes()
    assert doc.read(linear=True).tobytes() == current
    doc.clear_cache()
    assert doc.read(linear=True).tobytes() == current


@pytest.mark.parametrize("edit", ["recolor", "opacity", "layer", "adjustment", "filter", "wide"])
def test_local_snapshot_rejects_unproven_bounds(edit):
    doc = Canvas(511, 321, tile_size=32)
    layer = doc.active
    mark = doc.stroke([(400, 260)], "gold", 50)
    if edit == "adjustment":
        doc.adjustment("soften", "blur", 8)
    old = doc.snapshot()
    with doc.edit():
        if edit == "recolor":
            doc.update(mark, color="red")
        elif edit == "opacity":
            doc.configure(layer, opacity=0.5)
        elif edit == "layer":
            doc.layer("new")
        elif edit == "filter":
            doc.filter("blur", 3)
        elif edit == "wide":
            doc.stroke([(0, 0), (510, 320)], "navy", 16)
        doc.stroke([(20, 17)], "purple", 10, layer=layer)
    assert (
        doc._renderer.update_snapshot(old._surface, doc._history[old.version].state, doc._state)
        is None
    )
    updated = doc._updated_snapshot(old)
    doc.clear_cache()
    np.testing.assert_array_equal(updated.read(linear=True), doc.read(linear=True))


def test_stored_prefix_is_lossless_across_crop_trial_and_accept(tmp_path):
    from impasto._native import StoredSurface

    path = tmp_path / "idle.photomind"
    doc = Canvas(769, 683, tile_size=128)
    with doc.edit():
        doc.gradient((50, 33), (731, 621), "#883218", "#245695")
        doc.layer("wash")
        # The lower layers together fill the two-layer budget, so one is
        # evicted and the composite prefix is the reusable source of truth.
        doc.fill("#30527644")
        doc.stroke([(131, 32), (456, 272)], "#486124", 64, opacity=0.52, brush="loaded_oil")
        top = doc.layer("foreground")
        doc.stroke([(233, 285), (412, 232)], "#eea151", 33, brush="wet_oil")
    doc.save(path)
    expected = doc.read(linear=True).tobytes()
    point = doc.sample(252, 271)
    crop = (231, 249, 304, 278)
    region = doc.read(crop, linear=True).tobytes()
    ws = Workspace(tmp_path, resident=True)
    opened = ws.open(path.name)
    r = opened._renderer
    r.budget = 2 * (r._slots * r._tile_bytes + r._index_bytes)
    assert opened.read(linear=True).tobytes() == expected
    ws.release_covered()
    backing = r.composite.image
    assert isinstance(backing, StoredSurface)
    assert backing.restore(crop).tile_count() == 4
    assert backing.restore().tile_count() == backing.tile_count() == r._slots
    assert list(r.cache) == [top] and isinstance(r.cache[top][1], StoredSurface)
    assert r.cached_bytes <= r.budget

    current = ws.open(path.name)
    assert current.read(crop, linear=True).tobytes() == region
    assert current.sample(252, 271) == point
    assert current.read(linear=True).tobytes() == expected
    assert current._renderer.composite.image is backing
    assert current.render_stats()["operations"] == 0
    ws.release_covered()

    for i in range(3):
        action = {
            "op": "stroke",
            "layer": top,
            "path": [[264, 253], [312, 330]],
            "size": 31,
            "brush": "wet_oil",
            "color": "coral",
            "seed": i,
        }
        metadata, trial = ws.preview_edit(path.name, doc.version, {"try": [action]}, size=384)
        assert not ws._proposal.doc.render_stats()["cached_bytes"]
        ws.release_covered()
        assert ws._cache._renderer.composite.image is backing
    assert Canvas.open(path).read(linear=True).tobytes() == expected
    result = ws.apply(path.name, doc.version, {"accept": metadata["trial"]}, feedback="preview")
    assert result["image"].tobytes() == Image.open(io.BytesIO(trial)).tobytes()
    saved = Canvas.open(path)
    assert saved.image(max_side=384).tobytes() == result["image"].tobytes()
    saved.undo()
    assert saved.read(linear=True).tobytes() == expected


def test_idle_storage_is_opt_in_and_follows_layer_edits(tmp_path):
    from impasto._native import StoredSurface, Surface

    path = tmp_path / "layer.photomind"
    doc = Canvas(801, 673)
    doc.fill("navy")
    key = doc.stroke([(31, 90), (589, 130)], "orange", 14, brush="wet_oil")
    doc.save(path)
    original = doc.read(linear=True)
    assert isinstance(doc._renderer.cache[doc.active][1], Surface)
    ws = Workspace(tmp_path, resident=True)
    loaded = ws.open(path.name)
    loaded.read()
    cache = loaded._renderer
    charged = cache.cached_bytes
    ws.release_covered()
    assert isinstance(cache.cache[loaded.active][1], StoredSurface)
    assert cache.cached_bytes == charged
    np.testing.assert_array_equal(
        loaded.read((6, 90, 38, 132), linear=True), original[90:132, 6:38]
    )
    assert isinstance(cache.cache[loaded.active][1], StoredSurface)
    loaded.update([key], color="green")
    changed = loaded.read(linear=True)
    assert not np.array_equal(changed, original)
    loaded.clear_cache()
    np.testing.assert_array_equal(loaded.read(linear=True), changed)
