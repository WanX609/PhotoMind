"""Read windows may skip unrelated tiles but never change native color or history."""

import gc
import weakref

import numpy as np
import pytest
from impasto import Canvas
from impasto._native import Surface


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
