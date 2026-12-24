"""Read windows may skip unrelated tiles but never change native color or history."""

import gc
import weakref

import numpy as np
import pytest
from impasto import Canvas
from impasto._native import Surface


@pytest.mark.parametrize("parallel", [False, True])
def test_exact_wet_pickups_across_sparse_windows_and_feathered_selections(parallel):
    from impasto import Brush

    # Tiny cache forces the window path even for long overlapping strokes.
    doc = Canvas(513, 289, tile_size=32, parallel=parallel, cache_mb=1)
    rng = np.random.default_rng(8105)
    with doc.edit("Mixed wet primitives"):
        doc.gradient((0, 0), (400, 100), "#ddbbaacd", "#14647865")
        doc.strokes(rng.uniform((0, 0), doc.size, (110, 2, 2)), "#bf467a", 5)
        tip = Brush.from_tip(rng.integers(0, 256, (13, 21), "u1"), wet=0.84)
        for i, brush in enumerate(("wet_oil", "round", tip, "flat")):
            with doc.selection(rng.integers(0, 256, doc.size[::-1], "u1")):
                doc.strokes(
                    rng.uniform((-20, -20), doc.size, (17, 3, 2)),
                    "#3284c178",
                    8 + i,
                    brush=brush,
                    seed=i,
                    wet=0.8,
                    taper=0.19,
                    pickup=0.37,
                    scatter=0.32,
                    jitter=0.21,
                    tips=2,
                    follow=True,
                    pooling=0.13,
                )
        # A long incoming path samples pixels well beyond any display window.
        doc.stroke([(0, 4), (451, 222), (395, 207)], "teal", 35, brush="wet_oil")
    full = doc.read(linear=True)
    for x, y, r, b in (
        (0, 0, 1, 11),
        (63, 32, 129, 60),
        (478, 268, 513, 289),
        (383, 199, 430, 213),
    ):
        doc.clear_cache()
        doc.render_stats(reset=True)
        patch = doc.read((x, y, r, b), linear=True)
        np.testing.assert_array_equal(patch, full[y:b, x:r])
        assert doc.render_stats()["windows"] == 1


@pytest.mark.parametrize("parallel", [True, False])
def test_dense_dry_window_can_serve_a_detail_but_not_a_wet_pickup_outside_it(parallel):
    doc = Canvas(512, 384, parallel=parallel, tile_size=32, cache_mb=3)
    key = doc.active
    with doc.edit("Dry brushwork"):
        doc.strokes([[(76, 84), (139, 115)]] * 80, "#419ac123", 7)
        doc.stroke([(43, 80), (53, 116)], "orange", 39)
    rect = (73, 70, 149, 125)
    ref = doc.read(rect, linear=True)
    renderer = doc._renderer
    slot = key, "window"
    assert slot in renderer.cache and key not in renderer.cache
    renderer.reset_stats()
    doc.read((290, 87, 331, 156))
    detail = doc.read((82, 81, 98, 107), linear=True)
    assert renderer.stats["cache_hits"] == 1 and renderer.stats["operations"] == 0
    np.testing.assert_array_equal(detail, ref[11:37, 9:25])

    doc.stroke([(100, 93)], "black", 4)
    dot = doc.read(rect, linear=True)
    assert renderer.stats["appends"] == 1
    assert not np.array_equal(dot, ref)
    # The orange paper outside the previous crop feeds the smudge.
    doc.stroke([(51, 95), (124, 94)], size=21, brush="smudge", pickup=0.85)
    smear = doc.read(rect, linear=True)
    assert not np.array_equal(smear, dot)
    doc.undo()
    np.testing.assert_array_equal(doc.read(rect, linear=True), dot)
    doc.redo()
    full = doc.read(linear=True)
    np.testing.assert_array_equal(smear, full[70:125, 73:149])
    doc.clear_cache()
    np.testing.assert_array_equal(full, doc.read(linear=True))


def test_dry_crop_only_uses_spare_capacity_for_work_inside_the_window():
    doc = Canvas(512, 512, parallel=False, tile_size=32)
    base = doc.active
    with doc.edit("Dense corner"):
        doc.fill("navy")
        key = doc.layer("ink")
        doc.strokes([[(42, 65)]] * 200, "white", 4)
        doc.stroke([(310, 321)], "white", 4)
    renderer = doc._renderer
    doc.image(layer=base)
    renderer.budget = renderer.cached_bytes
    assert renderer.budget and base in renderer.cache
    doc.read((0, 0, 96, 96))
    assert list(renderer.cache) == [base]
    renderer.budget *= 2
    doc.read((294, 282, 332, 344))
    doc.read((0, 0, 256, 256))
    assert list(renderer.cache) == [base]
    doc.read((0, 0, 96, 96))
    assert (key, "window") in renderer.cache and base in renderer.cache
    assert renderer.cached_bytes <= renderer.budget


@pytest.mark.parametrize("extend", [False, True])
@pytest.mark.parametrize("parallel", [False, True])
def test_growing_or_replacing_a_detail_does_not_evict_a_full_base(parallel, extend):
    doc = Canvas(256, 256, tile_size=16, parallel=parallel)
    with doc.edit("Dense base, sparse details"):
        if not extend:
            doc.stroke([(200, 200)], "blue", 2)
            doc.layer("lower")
        base = doc.active
        doc.fill("navy")
        doc.strokes([[(190, 190)]] * 512, "white", 2)
        ink = doc.layer("ink")
        doc.strokes([[(8, 8)]] * 128, "orange", 2)
    renderer = doc._renderer
    doc.read(layer=base)
    renderer.budget = renderer.cached_bytes + renderer._index_bytes + renderer._tile_bytes
    crop = (0, 0, 96, 96)
    doc.read(crop, layer=ink if extend else None)
    assert (ink, "window") in renderer.cache
    if extend:
        doc.stroke([(72, 72)], "red", 2)
        assert doc.read(crop, layer=ink)[72, 72, 0] == 255
    assert base in renderer.cache and renderer.cached_bytes <= renderer.budget
    renderer.reset_stats()
    image = doc.read(linear=True)
    assert renderer.stats["operations"] == 129
    assert renderer.cached_bytes <= renderer.budget
    doc.clear_cache()
    np.testing.assert_array_equal(image, doc.read(linear=True))


def test_sequential_wet_layers_keep_the_same_margin_as_parallel_workers():
    doc = Canvas(512, 320, parallel=False, tile_size=32, cache_mb=2)
    rng = np.random.default_rng(191)
    with doc.edit("Dense layered strokes"):
        for index in range(3):
            if index:
                doc.layer(str(index))
            doc.strokes(rng.uniform((50, 50), (180, 180), (132, 2, 2)), "teal", 5, brush="wet_oil")
    doc.read((102, 87, 121, 113))
    doc.render_stats(reset=True)
    moved = doc.read((110, 87, 129, 113), linear=True)
    assert doc.render_stats()["operations"] == 0
    doc.clear_cache()
    np.testing.assert_array_equal(moved, doc.read(linear=True)[87:113, 110:129])


def test_window_shares_whole_tiles_and_keeps_writes_isolated():
    src = Surface(99, 81, 32)
    src.write((0, 0), (99, 81), bytes([201, 80, 11, 255]) * (99 * 81), True, False)
    assert src.tile_count() == 12
    small = src.window_tiles((63, 32, 65, 64))
    assert small.tile_count() == 2
    assert small.tile_bounds() == (32, 32, 96, 64)
    assert small.sample(32, 48) == src.sample(32, 48)
    assert small.sample(0, 0)[3] == 0
    small.clear()
    assert src.sample(35, 35)[3] == 255
    assert src.window_tiles((97, 80, 99, 81)).tile_count() == 1
    for area in [(0, 0, 100, 81), (1, 2, 1, 4), (9, 7, 2, 8)]:
        with pytest.raises(ValueError):
            src.window_tiles(area)


def test_sparse_wet_crops_pay_for_full_surface_indices():
    c = Canvas(4096, 3840, tile_size=16, cache_mb=1)
    with c.edit("多层试色"):
        for i in range(16):
            c.layer(f"湿层 {i}")
            c.stroke([(444, 777), (828, 780)], "#337799", 3, brush="wet_oil")
    c.clear_cache()
    c.sample_many([(444, 777)])
    renderer = c._renderer
    slots = (4096 // 16) * (3840 // 16)
    assert 0 < len(renderer.cache) <= renderer.budget // (slots * np.dtype("uintp").itemsize)
    assert slots * np.dtype("uintp").itemsize * len(renderer.cache) <= renderer.cached_bytes
    assert renderer.cached_bytes <= renderer.budget
    c.clear_cache()
    assert renderer.cached_bytes == 0


@pytest.mark.parametrize("adjust", [None, "blur", "contrast"])
@pytest.mark.parametrize("parallel", [False, True])
def test_window_matches_full_across_masks_wet_paint_clips_and_adjustments(adjust, parallel):
    c = Canvas(325, 197, tile_size=32, parallel=parallel)
    c.gradient((0, 0), (325, 197), "#eaf6ce", "#942c30")
    group = c.group("rock", opacity=0.61)
    layer = c.layer("base", parent=group, opacity=0.9)
    c.configure(layer, mask=np.random.default_rng(4).integers(0, 256, (197, 325), dtype="u1"))
    c.fill("#643355ad")
    stroke = c.stroke([(4, 12), (65, 90), (263, 97)], "lime", 37, brush="wet_oil")
    past = c.version
    c.layer("light", parent=group, clip=True, mode="screen")
    c.stroke([(128, 16), (91, 72), (215, 185)], "teal", 63)
    if adjust:
        c.adjustment("haze", adjust, 2)
    for opts in [{}, {"revision": past}, {"layer": group}, {"without": stroke}, {"only": [stroke]}]:
        c.clear_cache()
        area = (64, 53, 147, 115)
        patch = c.read(area, linear=True, **opts)
        if not adjust and not opts:
            assert c._renderer.composite is None
        raw = np.asarray(c.image(area, **opts))
        whole = c.snapshot(**opts)
        np.testing.assert_array_equal(patch, whole.read(linear=True)[53:115, 64:147])
        np.testing.assert_array_equal(raw, whole.read()[53:115, 64:147])
        # A cropped public View still exposes a complete, stable Snapshot.
        assert c.view(area, **opts).snapshot.sample(8, 8) == whole.sample(8, 8)


def test_draw_does_not_hold_cache_until_cyclic_gc():
    from impasto.model import State
    from impasto.render import Renderer

    gc_was_enabled = gc.isenabled()
    gc.disable()
    try:
        renderer = Renderer(43, 41, 32)
        ref = weakref.ref(renderer)
        renderer.draw(State([], {}, ""))
        del renderer
        assert ref() is None
    finally:
        if gc_was_enabled:
            gc.enable()


def test_listing_layers_does_not_pin_the_canvas_or_its_cache():
    doc = Canvas(130, 90)
    group = doc.group("far shore")
    child = doc.layer("mist", parent=group)
    doc.fill("#eef1ef")
    doc.image()
    ref = weakref.ref(doc._renderer)
    enabled = gc.isenabled()
    gc.disable()
    try:
        layers = doc.layers()
        assert [(x["id"], x["parent"]) for x in layers[-2:]] == [(group, None), (child, group)]
        del doc
        assert ref() is None
    finally:
        if enabled:
            gc.enable()


@pytest.mark.parametrize("parallel", [False, True])
def test_dense_stack_preserves_backdrop_for_agent_trial_and_undo(parallel):
    doc = Canvas(128, 128, tile_size=32, cache_mb=1, parallel=parallel)
    with doc.edit("underpainting"):
        for i in range(6):
            doc.layer(str(i), opacity=0.64)
            doc.fill("#667889")
            doc.strokes([[(i, y), (120, y)] for y in range(100)], "white", 1)
    original = doc.read(linear=True)
    renderer = doc._renderer
    assert renderer.composite and renderer.cached_bytes <= renderer.budget
    doc.render_stats(reset=True)
    doc.layer("highlights", mode="screen", opacity=0.6)
    doc.stroke([(12, 14), (64, 77)], "#bcab65", 12, brush="wet_oil")
    box = (10, 10, 31, 37)
    crop = doc.read(box, linear=True)
    assert doc.render_stats(reset=True)["operations"] == 1
    assert not np.array_equal(crop, original[10:37, 10:31])
    doc.undo()
    doc.undo()
    np.testing.assert_array_equal(doc.read(linear=True), original)
    assert doc.render_stats(reset=True)["operations"] == 0
    doc.redo()
    doc.redo()
    full = doc.read(linear=True)
    assert doc.render_stats()["operations"] == 1
    np.testing.assert_array_equal(crop, full[10:37, 10:31])
    assert renderer.cached_bytes <= renderer.budget
    doc.clear_cache()
    np.testing.assert_array_equal(full, doc.read(linear=True))


@pytest.mark.parametrize("change", ["clip", "mask", "nested", "filter", "trial", "hidden"])
def test_new_layer_does_not_hide_changes_to_the_cached_stack(change):
    doc = Canvas(90, 70, tile_size=32)
    doc.fill("navy")
    group = doc.group("reflection")
    shore = doc.layer("stone", parent=group)
    doc.stroke([(12, 20), (33, 44)], "#c38266", 17)
    doc.snapshot()
    if change == "trial":
        doc = doc.draft()
    if change == "mask":
        doc.configure(group, mask=np.zeros((70, 90), "u1"))
    if change == "nested":
        doc.fill("#7abcab", layer=shore)
    if change == "hidden":
        doc.configure(shore, visible=False)
    doc.layer("light", clip=change == "clip", mode="screen", opacity=0.7)
    doc.stroke([(1, 2), (89, 60)], "#eea877", 21)
    if change == "filter":
        doc.adjustment("soften", "blur", 3)
    box = (5, 8, 29, 32)
    local = doc.read(box, linear=True)
    pixel = doc._renderer.draw(doc._state, point=(9, 13), committed=True).sample(0, 0)
    current = doc.read(linear=True)
    doc.clear_cache()
    reference = doc.read(linear=True)
    np.testing.assert_array_equal(local, reference[8:32, 5:29])
    np.testing.assert_array_equal(current, reference)
    assert tuple(pixel) == doc.snapshot().sample(9, 13)


def test_cold_stack_after_eyedropper_and_individual_layer_read():
    doc = Canvas(128, 96, tile_size=32, cache_mb=2)
    with doc.edit("cold stack"):
        doc.fill("#333333")
        for i in range(6):
            doc.layer(str(i))
            doc.strokes([[(12, 12 + y % 40), (91, 70)] for y in range(110)], "yellow", 1)
        doc.layer("hidden", visible=False)
        doc.fill("white")
    expected = doc.read(linear=True)
    doc.clear_cache()
    doc.image(layer="hidden")
    doc.image(layer="0")
    doc.sample(43, 21)
    doc.render_stats(reset=True)
    np.testing.assert_array_equal(doc.read(linear=True), expected)
    stats = doc.render_stats()
    assert stats["cache_hits"] >= 1
    assert stats["operations"] <= 551
    assert stats["cached_bytes"] <= doc._renderer.budget


def test_exact_repair_clones_only_inside_the_window_and_can_release_empty_edges():
    source = Surface(175, 105, 32)
    empty = Surface(175, 105, 32)
    extent = 0, 0, 175, 105
    source.write((0, 0), (175, 105), bytes([220, 71, 5, 235]) * (175 * 105), True, False)
    original = source.read(extent, True, False)
    for rect in [(31, 6, 78, 98), (32, 64, 175, 105), (174, 104, 175, 105), extent]:
        l, t, r, b = rect
        target = empty.fork()
        target.set_clip(rect)
        target.blit(source, 0, 0)
        copy = target.fork()
        target.blit(empty, 0, 0)
        assert not target.tile_count()
        expected = np.zeros((105, 175, 4), dtype="<f4")
        expected[t:b, l:r] = np.frombuffer(original, dtype="<f4").reshape(expected.shape)[t:b, l:r]
        assert copy.read(extent, True, False) == expected.tobytes()
        copy.set_clip(rect)
        copy.clear()
        assert not copy.tile_count()
    assert source.read(extent, True, False) == original
    empty.set_clip((5, 3, 134, 100))
    empty.clear()
    assert not empty.tile_count()


def test_whole_tile_does_not_keep_all_zero_raster_buffers_after_replacement():
    rect = (0, 0, 64, 64)
    source = Surface(128, 128, 64)
    target = Surface(128, 128, 64)
    source.write((0, 0), (64, 64), bytes(64 * 64 * 4), True, False)
    target.write((0, 0), (1, 1), bytes([200, 7, 5, 255]), True, False)
    assert target.tile_count() == 1
    saved = target.fork()
    target.set_clip(rect)
    target.blit(source, 0, 0)
    assert not target.tile_count()
    assert saved.sample(0, 0)[3] == 255
    # One faint pixel at the far corner still matters, including its bits.
    source.write((63, 63), (1, 1), bytes([3, 129, 51, 2]), True, False)
    target.blit(source, 0, 0)
    expected = source.read(rect, True, False)
    assert target.tile_count() == 1
    assert target.read(rect, True, False) == expected
    target.clear()
    assert source.read(rect, True, False) == expected
