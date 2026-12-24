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


@pytest.mark.parametrize("parallel", [False, True])
@pytest.mark.parametrize("carry", [False, True])
def test_diagonal_wet_path_only_transports_actual_pickups(parallel, carry):
    c = Canvas(513, 353, tile_size=32, parallel=parallel)
    with c.batch():
        source = c.stroke([(63, 64)], "red", 18)
        # The diagonal's envelope covers the source, but its dabs miss it.
        c.stroke([(12, 301), (470, 18)], size=23, brush="smudge", pickup=0.03)
        c.strokes([[(420, 159 + i)] for i in range(128)], "gray", 5)
        if carry:
            c.stroke([(63, 64), (172, 64)], size=15, brush="smudge", pickup=0.02)
            c.stroke([(166, 64), (192, 88)], size=12, brush="smudge", pickup=0.02)
    before = c.read(linear=True)
    c.render_stats(reset=True)
    c.update(source, color="blue")
    after, stats = check_history(c, before)
    assert bool(after[84, 189, 2] > before[84, 189, 2]) == carry
    assert stats["incremental"] == 1 and stats["operations"] <= 4


@pytest.mark.parametrize("case", ["long", "repeated", "short"])
def test_wet_damage_abandons_over_budget_masks_without_publishing_partial_tiles(case):
    c = Canvas(384, 384, tile_size=32, parallel=False)
    with c.batch():
        source = c.stroke([(192, 192)], "red", 20)
        if case == "long":
            c.stroke([(192, 192), (12, 192)] * 18, size=10, brush="smudge")
        else:
            # Same small footprint. Only the number of dabs crosses the limit.
            count = 54 if case == "repeated" else 6
            c.stroke([(192, 192), (202, 192)] * count, size=48, spacing=0.04, brush="smudge")
        c.strokes([[(260, 30 + i)] for i in range(128)], "gray", 4)
    before = c.read(linear=True)
    c.render_stats(reset=True)
    c.update(source, color="blue")
    changed, stats = check_history(c, before)
    assert not np.array_equal(changed, before)
    assert stats["full"] == (case != "short")
    assert stats["incremental"] == (case == "short")


@pytest.mark.parametrize("forward", [True, False])
def test_wet_dependency_walks_remain_cancellable_even_if_the_result_is_empty(forward):
    c = Canvas(384, 256, tile_size=16, parallel=False)
    with c.batch():
        source = c.stroke([(48, 48)], "red", 8)
        c.strokes([[(8, 213), (336, 12)]] * 192, "red", 8, brush="smudge", spacing=0.65)
    c.read()
    c.delete(source)
    r = c._renderer
    blocks = c._state.nodes[c.active].blocks

    class Cancelled(Exception):
        pass

    def cancel():
        raise Cancelled

    r.check = cancel
    with pytest.raises(Cancelled):
        if forward:
            r.layer(c._state.nodes[c.active])
        else:
            r._wet_window(blocks, (32, 32, 64, 64), moved=True)
    r.check = None
    assert c.read(linear=True).tobytes() == serial(c)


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


@pytest.mark.parametrize("side", [64, 128])
def test_each_committed_review_becomes_the_next_complete_base(side):
    doc = Canvas(799, 513, tile_size=side)
    doc.fill("#567899")
    doc.layer("glaze", mode="multiply", opacity=0.72)
    origin = doc.snapshot()
    original = serial(doc)
    draft = doc.draft()
    for i in range(3):
        previous = draft.version
        with draft.edit():
            draft.stroke([(50 + i * 7, 36), (90, 52)], "coral", 18, brush="wet_oil")
            draft.stroke([(732, 472), (713 - i, 438)], "navy", 25)
        draft.render_stats(reset=True)
        draft.look(since=previous, size=96)
        cached = draft._renderer.composite
        assert cached.state is draft._state
        assert draft.render_stats()["incremental"] == 1
        assert draft._renderer.cached_bytes <= draft._renderer.budget
        assert draft.read(linear=True).tobytes() == serial(draft)
        assert draft.render_stats()["composite_hits"] >= 2
    assert origin.read(linear=True).tobytes() == original
    assert doc.read(linear=True).tobytes() == original


def test_adopting_an_incremental_review_rebinds_to_the_verified_clone():
    doc = Canvas(448, 336, tile_size=64)
    doc.fill("teal")
    doc.layer("ink")
    old = doc.snapshot()
    draft = doc.draft()
    draft.stroke([(32, 46)], "coral", 12)
    draft.look(since=doc.version)
    doc.accept(draft)
    assert doc._renderer.composite.state is doc._state
    assert doc._state is not draft._state
    check_history(doc, old.read(linear=True))


def test_cancelled_second_patch_never_publishes_the_first(monkeypatch):
    doc = Canvas(513, 391, tile_size=64)
    doc.fill("navy")
    doc.layer("ink")
    before = doc.snapshot()
    expected = before.read(linear=True).tobytes()
    renderer = doc._renderer
    base = renderer.composite
    with doc.edit():
        doc.stroke([(30, 31)], "red", 8)
        doc.stroke([(470, 365)], "gold", 9)
    calls = 0
    paint = renderer.draw

    def cancel(*args, **kwargs):
        nonlocal calls
        if kwargs.get("window"):
            calls += 1
            if calls == 2:
                raise InterruptedError
        return paint(*args, **kwargs)

    monkeypatch.setattr(renderer, "draw", cancel)
    with pytest.raises(InterruptedError):
        doc._updated_snapshot(before)
    assert renderer.composite is base
    assert before.read(linear=True).tobytes() == expected
    assert doc.snapshot(revision=before.version).read(linear=True).tobytes() == expected
    assert doc._updated_snapshot(before).read(linear=True).tobytes() == serial(doc)


def test_expanding_a_sparse_review_respects_the_existing_tile_budget():
    doc = Canvas(640, 384, tile_size=64)
    doc.stroke([(30, 30)], "orange", 5)
    doc.layer("ink")
    doc.stroke([(34, 32)], "blue", 6)
    before = doc.snapshot()
    renderer = doc._renderer
    base = renderer.composite
    renderer.cache.clear()
    renderer.budget = renderer.cached_bytes
    doc.stroke([(415, 211)], "purple", 7)
    changed = doc._updated_snapshot(before)
    assert changed._surface.tile_count() > before._surface.tile_count()
    assert changed.read(linear=True).tobytes() == serial(doc)
    assert renderer.composite is base
    assert renderer.cached_bytes <= renderer.budget


@pytest.mark.parametrize("prefix", [False, True])
def test_review_cannot_overwrite_a_compressed_or_lower_stack_checkpoint(prefix):
    from impasto._native import StoredSurface

    doc = Canvas(769, 683, tile_size=128)
    with doc.edit():
        doc.fill("navy")
        doc.layer("wash")
        doc.fill("#30527644")
        doc.layer("light")
        doc.stroke([(262, 116), (312, 264)], "#eea151", 33, brush="wet_oil")
    renderer = doc._renderer
    if prefix:
        renderer.budget = 2 * (renderer._slots * renderer._tile_bytes + renderer._index_bytes)
    for i in range(3):
        prior = doc.version
        doc.snapshot()
        if not prefix:
            renderer.store_tiles()
        base = renderer.composite
        if prefix:
            assert base.state.roots == doc._state.roots[:-1]
        else:
            assert base.state is doc._state
            assert isinstance(base.image, StoredSurface)
        doc.stroke([(127 + i * 7, 172), (205, 155)], "white", 18, brush="wet_oil")
        doc.render_stats(reset=True)
        doc.look(since=prior, size=128)
        assert renderer.composite is base
        assert doc.render_stats()["incremental"] == 1
        assert doc.read(linear=True).tobytes() == serial(doc)
        assert renderer.cached_bytes <= renderer.budget


@pytest.mark.parametrize("packed", [False, True])
@pytest.mark.parametrize("capacity", [1, 2])
def test_editing_below_an_eviction_recovers_only_marked_pixels(capacity, packed):
    from impasto._native import StoredSurface

    doc = Canvas(769, 683, tile_size=128)
    with doc.edit():
        doc.gradient((0, 0), doc.size, "navy", "gold")
        middle = doc.layer("underglaze", opacity=0.65, mode="multiply")
        doc.fill("#ba775982")
        doc.strokes([[(450, y), (655, y)] for y in range(125, 453)], "white", 2)
        doc.layer("light")
        doc.stroke([(62, 100), (512, 512)], "#ffffb849", 16)
    # One budget can retain only the finished image. The other has room
    # for a lower stack plus the working layer. Drop the raw underpainting.
    renderer = doc._renderer
    renderer.budget = capacity * (renderer._slots * renderer._tile_bytes + renderer._index_bytes)
    original = doc.snapshot()
    before = original.read(linear=True).tobytes()
    full = renderer.composite
    assert len(full.state.roots) == (3 if capacity == 1 else 2)
    renderer.release_covered()
    if packed:
        renderer.store_tiles()
        assert isinstance(renderer.composite.image, StoredSurface)
    assert middle not in renderer.cache
    doc.stroke([(119, 121), (144, 148)], "coral", 17, brush="wet_oil", layer=middle)
    renderer.reset_stats()
    after, stats = check_history(doc, original.read(linear=True))
    assert stats["incremental"] and stats["operations"] < 10
    assert after.tobytes() != before == original.read(linear=True).tobytes()
    assert renderer.cached_bytes <= renderer.budget
    # A later mark well outside the repaired region must not be clipped.
    doc.stroke([(476, 202)], "lime", 18)
    assert doc.read(linear=True).tobytes() == serial(doc)


def test_repair_cannot_cut_through_a_new_clip_chain():
    doc = Canvas(449, 321, cache_mb=7, tile_size=64)
    with doc.edit():
        doc.fill("#244155")
        wash = doc.layer("wash")
        doc.fill("#ad276743")
        doc.stroke([(20, 20), (60, 91)], "#aa2248", 11)
        top = doc.layer("gold")
        doc.fill("#eea14383")
    before = doc.read(linear=True)
    renderer = doc._renderer
    assert renderer.composite.state.roots == doc._state.roots[:-1]
    renderer.release_covered()
    with doc.edit():
        doc.stroke([(61, 90)], "pink", 8, layer=wash)
        doc.configure(top, clip=True)
    after, _ = check_history(doc, before)
    assert not np.array_equal(after, before)


def test_cancelled_prefix_repair_discards_every_patch(monkeypatch):
    doc = Canvas(449, 321, cache_mb=7, tile_size=64)
    with doc.edit():
        doc.fill("#402010")
        wash = doc.layer("wash")
        doc.fill("#eea88455")
        doc.layer("light")
        doc.fill("#f2de7519")
        doc.stroke([(42, 20)], "white", 18)
    original = doc.read(linear=True)
    r = doc._renderer
    r.release_covered()
    cached = r.composite
    assert wash not in r.cache and len(cached.state.roots) == 2
    with doc.edit():
        doc.stroke([(28, 29)], "red", 6, layer=wash)
        doc.stroke([(416, 279)], "gold", 7, layer=wash)
    draw = r.draw
    windows = []

    def stop_at_second(*args, **kwargs):
        if box := kwargs.get("window"):
            windows.append(box)
            if len(windows) == 2:
                raise InterruptedError
        return draw(*args, **kwargs)

    with monkeypatch.context() as m:
        m.setattr(r, "draw", stop_at_second)
        with pytest.raises(InterruptedError):
            doc.read(linear=True)
    assert r.composite is cached
    assert r.cached_bytes <= r.budget
    check_history(doc, original)


@pytest.mark.parametrize("partial", [False, True])
def test_retarget_or_lock_layers_reuses_pixels_but_next_command_obeys_lock(partial):
    doc = Canvas(769, 683, tile_size=128)
    with doc.edit():
        doc.fill("navy")
        layer = doc.layer("wash")
        doc.stroke([(114, 141)], "coral", 30)
        doc.layer("light")
        doc.fill("#d2af5128")
    renderer = doc._renderer
    renderer.budget = (1 + partial) * (
        renderer._slots * renderer._tile_bytes + renderer._index_bytes
    )
    original = doc.snapshot()
    renderer.release_covered()
    renderer.store_tiles()
    assert layer not in renderer.cache
    assert len(renderer.composite.state.roots) == 3 - partial
    renderer.reset_stats()
    doc.activate(layer)
    with doc.edit():
        doc.configure(layer, name="renamed", alpha_lock=True)
        doc.configure(layer, locked=True)
    with pytest.raises(PermissionError):
        doc.stroke([(140, 141)], "gold", 2)
    assert doc.sample(114, 141) == original.sample(114, 141)
    box = (84, 90, 154, 161)
    assert np.array_equal(doc.read(box), original.read(box))
    doc.configure(layer, locked=False)
    before = doc.read(linear=True)
    assert np.array_equal(before, original.read(linear=True))
    assert renderer.stats["composite_hits"] == 3
    assert renderer.stats["operations"] == 0
    doc.stroke([(110, 141), (186, 141)], "lime", 10)
    after, stats = check_history(doc, before)
    assert stats["incremental"]
    assert not np.array_equal(after[141, 114], before[141, 114])
    assert np.array_equal(after[141, 180], before[141, 180])
    with doc.edit():
        doc.configure(layer, name="fade", opacity=0.4)
        doc.stroke([(114, 141)], "red", 2)
    renderer.reset_stats()
    assert doc.read(linear=True).tobytes() == serial(doc)
    assert not renderer.stats["composite_hits"]


@pytest.mark.parametrize("masked", [False, True])
def test_srgb_pass_through_cannot_tint_a_neighbour_when_tiles_split(masked):
    doc = Canvas(332, 245, tile_size=64)
    with doc.edit():
        doc._state.composite_space = "srgb"
        doc.gradient((3, 6), doc.size, "#a6752312", "#327a5bcc")
        group = doc.group("mist", mode="pass_through", opacity=1 if masked else 0.7)
        if masked:
            doc.configure(group, mask=np.full((245, 332), 151, dtype="u1"))
        layer = doc.layer("mark", parent=group)
    first = doc.read(linear=True)
    doc.stroke([(97, 96)], "#d53965", 5, layer=layer)
    got = doc.read(linear=True)
    cold = np.frombuffer(serial(doc), dtype="<f4").reshape(first.shape)
    box = (64, 64, 73, 73)
    sub = np.s_[64:73, 64:73]
    assert cold[sub].tobytes() == first[sub].tobytes()
    assert got.tobytes() == cold.tobytes()
    doc._renderer.clear()
    assert doc.read(box, linear=True).tobytes() == cold[sub].tobytes()


def test_undo_does_not_retain_empty_composite_tiles():
    doc = Canvas(512, 384, tile_size=64)
    with doc.edit():
        doc.stroke([(8, 8)], "gold", 5)
        doc.layer("top")
    original = doc.snapshot()
    expected = original._surface.tile_count()
    for x in range(120, 480, 64):
        doc.stroke([(x, 145)], "white", 7)
        assert doc.snapshot()._surface.tile_count() == expected + 1
        doc.undo()
        doc._renderer.reset_stats()
        clear = doc.snapshot()
        assert np.array_equal(clear.read(linear=True), original.read(linear=True))
        assert doc.render_stats()["incremental"]
        assert clear._surface.tile_count() == expected
        assert doc._renderer.composite.image.tile_count() == expected
