"""Sparse repairs must match a cold serial paint, including carried wet pigment."""

from dataclasses import replace

import numpy as np
import pytest
from impasto import Canvas
from impasto.model import Page
from impasto.render import Renderer


def serial(doc):
    renderer = Renderer(*doc._renderer.size, parallel=False, cache_mb=0)
    return renderer.draw(doc._state).read(renderer.full, True, False)


def check_history(doc, before):
    actual = doc.read(linear=True)
    stats = doc.render_stats()
    assert actual.tobytes() == serial(doc)
    doc.undo()
    assert doc.read(linear=True).tobytes() == before.tobytes()
    doc.redo()
    assert doc.read(linear=True).tobytes() == actual.tobytes()
    return actual, stats


@pytest.mark.parametrize("edit", ["color", "delete", "undo_smudge"])
def test_cropped_paper_can_transport_offscreen_color_back_into_view(edit):
    c = Canvas(384, 192, tile_size=32)
    with c.batch("wet edge"):
        source = c.stroke([(70, 73)], "red", 19)
        smear = c.stroke([(70, 73), (184, 73)], size=17, brush="smudge", pickup=0.02)
    c.resize(256, 192, mode="canvas", anchor="right")
    before = c.read(linear=True)
    assert before[73, 20, 0] > 0.9
    if edit == "color":
        c.update(source, color="blue")
    else:
        c.delete(source if edit == "delete" else smear)
    actual, _ = check_history(c, before)
    assert actual[73, 20, 0] == 0
    assert (actual[73, 20, 2] > 0.9) == (edit == "color")


def test_removing_offscreen_separator_can_join_wet_paper_runs():
    c = Canvas(384, 192, tile_size=32)
    with c.batch("old paper"):
        c.stroke([(70, 73)], "red", 19)
        separator = c.stroke([(50, 160)], "lime", 5)
        c.stroke([(70, 73), (184, 73)], size=17, brush="smudge", pickup=0.02)
    c.resize(256, 192, mode="canvas", anchor="right")
    c.transform(separator, translate=(0, 1))
    before = c.read(linear=True)
    assert before[73, 20, 3] == 0
    c.delete(separator)
    after, _ = check_history(c, before)
    assert after[73, 20, 0] > 0.9


@pytest.mark.parametrize("new_size", [(322, 194), (290, 140)])
def test_dry_damage_clips_the_old_paper_in_its_own_coordinates(new_size):
    c = Canvas(320, 192, tile_size=32)
    c.gradient((0, 0), c.size, "navy", "gold")
    c.resize(*new_size, mode="canvas")
    w, h = c.size
    with c.batch("corners"):
        ids = [c.stroke([(x, y)], "red", 4) for x in (4, w - 4) for y in (4, h - 4)]
    before = c.read(linear=True)
    c.update(ids, color="blue")
    after, _ = check_history(c, before)
    assert not np.array_equal(before, after)


def test_clustered_dry_changes_share_one_repair_over_the_paper():
    c = Canvas(320, 192, tile_size=64)
    c.gradient((0, 0), c.size, "navy", "gold")
    ids = c.strokes([[(x, y)] for x in (20, 41) for y in (20, 41)], "red", 4)
    before = c.read(linear=True)
    c.render_stats(reset=True)
    c.update(ids, color="blue")
    _, stats = check_history(c, before)
    assert stats["operations"] == 5  # Four marks and a single gradient replay.


@pytest.mark.parametrize("edit", ["distant", "adjacent", "move", "outside"])
def test_disjoint_changes_skip_unchanged_pages(edit):
    c = Canvas(512, 384, tile_size=32)
    points = np.random.default_rng(41).integers((140, 90), (320, 250), (512, 1, 2))
    points[0, 0], points[-1, 0] = (18, 18), (493, 365)
    if edit == "adjacent":
        points[-1, 0] = (23, 19)
    elif edit == "outside":
        points[0, 0], points[-1, 0] = (-45, 70), (583, 344)
    ids = c.strokes(points, "red", 4)
    before = c.read(linear=True)
    c.render_stats(reset=True)
    if edit == "move":
        c.transform(ids[0], translate=(440, 330))
    else:
        c.update([ids[0], ids[-1]], color="blue")
    actual, stats = check_history(c, before)
    assert not stats["full"]
    assert stats["operations"] == {"outside": 0, "move": 1}.get(edit, 2)
    assert np.array_equal(actual, before) == (edit == "outside")


@pytest.mark.parametrize("position", ["same-page", "same-tile", "later-page", "later-block"])
def test_intervening_and_following_wet_strokes_carry_the_earlier_edit(position):
    c = Canvas(640, 384, tile_size=32)
    dots = np.random.default_rng(12).integers((295, 125), (420, 240), (256, 1, 2))
    with c.batch("pigment"):
        first = c.stroke([(33, 73)], "red", 19)
        c.stroke([(33, 73), (122, 73)], size=17, brush="smudge", pickup=0.02)
        if position == "later-page":
            c.strokes(dots, "purple", 5)
        if position != "later-block":
            point = (40, 92) if position == "same-tile" else (588, 321)
            last = c.stroke([point], "orange", 19)
    if position == "later-block":
        last = c.stroke([(588, 321)], "orange", 19)
    c.stroke([(122, 73), (202, 73)], size=17, brush="smudge", pickup=0.02)
    if position != "later-page":
        c.strokes(dots, "purple", 5)
    before = c.read(linear=True)
    c.render_stats(reset=True)
    c.update([first, last], color="cyan")
    actual, stats = check_history(c, before)
    assert actual[73, 170, 1] > before[73, 170, 1]
    assert stats["operations"] == 4
    assert stats["windows"] == (1 if position == "same-tile" else 2)


def test_reordered_strokes_keep_the_original_paint_order_of_the_new_revision():
    c = Canvas(256, 192, tile_size=32)
    with c.batch():
        c.stroke([(26, 44)], "red", 20)
        c.stroke([(26, 44), (99, 44)], size=17, brush="smudge", pickup=0.04)
        c.stroke([(26, 44)], "blue", 20)
    before = c.read(linear=True)
    node = c._state.nodes[c.active]
    block = node.blocks[0]
    page = Page(reversed(block.pages[0].ops))
    blocks = (replace(block, pages=(page,)),)
    updated = c._renderer._redraw(c._renderer.cache[node.id], blocks)
    reference = Renderer(256, 192, 32, parallel=False)._redraw(None, blocks)
    expected = reference.read(c._renderer.full, True, False)
    assert updated.read(c._renderer.full, True, False) == expected != before.tobytes()


@pytest.mark.parametrize("case", ["separate", "adjacent", "outside", "overlap", "too-many"])
def test_snapshot_patches_only_disjoint_tiles_and_preserves_its_source(case):
    c = Canvas(512, 384, tile_size=64)
    c.gradient((0, 0), c.size, "navy", "gold")
    c.layer("wash", opacity=0.7)
    before = c.snapshot()
    saved = before.read(linear=True).tobytes()
    points = [(15, 15), (493, 367)]
    if case == "adjacent":
        points[1] = (24, 18)
    elif case == "outside":
        points[0] = (-77, -52)
    elif case == "overlap":
        points.append((47, 47))  # distinct boxes, same complete tile as (15, 15)
    elif case == "too-many":
        points.extend([(15, 365), (492, 14), (171, 173)])
    with c.edit():
        for xy in points:
            c.stroke([xy], "red", 6, brush="wet_oil")
    candidate = c._renderer.update_snapshot(
        before._surface, c._history[before.version].state, c._state
    )
    assert (candidate is None) == (case in ("overlap", "too-many"))
    if candidate is None:
        candidate = c.snapshot()._surface
    assert candidate.read(c._renderer.full, True, False) == serial(c) != saved
    assert before.read(linear=True).tobytes() == saved


def test_single_sample_restores_only_its_stored_layer_tile(monkeypatch):
    c = Canvas(321, 201, tile_size=64)
    c.fill("coral")
    c.configure(opacity=0.7)
    image = c.snapshot()
    r = c._renderer
    blocks, surface = r.cache[c.active]
    stored = surface.store_tiles()
    r.cache[c.active] = blocks, stored
    layer = r.layer
    restored = []

    def observe(node, window=None):
        raw = layer(node, window)
        restored.append(raw.tile_count())
        return raw

    monkeypatch.setattr(r, "layer", observe)
    for point in ((63, 63), (64, 64), (320, 200)):
        assert c.sample(*point) == image.sample(*point)
    assert restored == [1, 1, 1]
    assert r.cache[c.active][1] is stored
    assert c.read(linear=True).tobytes() == image.read(linear=True).tobytes()
