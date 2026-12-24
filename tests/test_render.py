import numpy as np
import pytest
from impasto import PRESETS, Brush, Canvas
from impasto.render import Renderer


def test_layer_budget_matches_full_recount_through_trials_and_evictions():
    c = Canvas(512, 432, tile_size=64, parallel=False)
    with c.edit("sparse and dense layers"):
        c.fill("navy")
        c.layer("glaze")
        c.fill("#cc330044")
        c.layer("dot")
        c.stroke([(30, 30)], "gold", 4)

    def recount(renderer):
        cost = sum(renderer._surface_bytes(s) for _, s in renderer.cache.values())
        if renderer.composite:
            cost += renderer._surface_bytes(renderer.composite.image)
        assert renderer.cached_bytes == cost <= renderer.budget
        return cost

    r = c._renderer
    source = c.read(linear=True)
    cost = recount(r)
    r.store_tiles()
    assert recount(r) == cost
    keys = list(r.cache)
    fork = Renderer(*r.size, parallel=False)
    fork.reuse(r, c._state, c._state)
    assert recount(fork) == cost
    # Playback and background editors can replace an entry directly.
    fork.cache[keys[0]] = fork.cache[keys[-1]]
    assert recount(fork) < cost
    fork.cache.move_to_end(keys[0])
    fork.cache.pop(keys[1])
    fork.cache.pop(keys[1], None)
    del fork.cache[keys[0]]
    fork.cache[(keys[0], "window")] = r.cache[keys[1]]
    recount(fork)
    fork.composite = None
    fork.budget = fork._surface_bytes(fork.cache[keys[-1]][1])
    fork.cache.move_to_end(keys[-1])
    fork._trim()
    assert list(fork.cache) == [keys[-1]] and recount(fork) == fork.budget
    fork.clear()
    assert recount(fork) == 0
    assert list(r.cache) == keys and recount(r) == cost
    np.testing.assert_array_equal(c.read(linear=True), source)


def test_cold_layer_warmup_obeys_cache_budget_and_preserves_order(monkeypatch):
    c = Canvas(160, 120, tile_size=64)
    paths = [[(i % 130, i % 99), (i % 130 + 20, i % 99 + 10)] for i in range(260)]
    with c.edit("冷启动"):
        c.fill("navy")
        group = c.group("glazes", opacity=0.8)
        c.layer("base", parent=group)
        c.strokes(paths, "#e99a35", 11, brush="oil")
        c.layer("lights", parent=group, opacity=0.5, clip=True)
        c.strokes(paths[::-1], "gold", 7)
        c.layer("hidden", visible=False)
        c.fill("white")
    renderer = c._renderer
    baseline = c.read().copy()
    c.clear_cache()
    layers = c._state.nodes.values()
    monkeypatch.setattr("os.cpu_count", lambda: 4)
    for budget, parallel in ((0, True), (1, True), (10**8, False)):
        renderer.budget, renderer.parallel = budget, parallel
        renderer.warm_layers(layers)
        assert not renderer.cache
    # Allow two full layers including the grid and allocation headers.
    renderer.budget = 2 * 3 * 2 * (64**2 * 16 + 6 * np.dtype("uintp").itemsize)
    renderer.parallel = True
    renderer.warm_layers(layers)
    expected = [node.id for node in layers if node.blocks][:2]
    assert len(expected) == 2 and set(renderer.cache) == set(expected)
    assert renderer.cached_bytes <= renderer.budget
    np.testing.assert_array_equal(c.read(), baseline)
    assert renderer.cached_bytes <= renderer.budget


def test_one_layer_budget_overlaps_sparse_corners_but_waits_for_full_layer(monkeypatch):
    doc = Canvas(513, 317, tile_size=64)
    with doc.edit("islands"):
        for i in range(2):
            if i:
                doc.layer("light", opacity=0.7, clip=True)
            for point in [(8, 8), (504, 301), (-200, 30), (900, 300)]:
                doc.strokes([[point]] * 70, "red" if i else "blue", 5)
        doc.layer("wash")
        doc.fill("#fcab3244")
        doc.layer("glint")
        doc.stroke([(6, 6)], "gold", 8)
    first = _check_admission(doc, monkeypatch, 1)
    assert first == set(doc._state.roots[:2])


def test_lookahead_uses_spare_tiles_but_leaves_room_for_the_next_full_layer(monkeypatch):
    doc = Canvas(513, 317, tile_size=64)
    with doc.edit("two slots, scattered light and expensive top coat"):
        doc.strokes([[(15, 15)]] * 256, "red", 3)
        doc.layer("reflection", clip=True)
        doc.strokes([[(16, 15)]] * 256, "gold", 3)
        doc.layer("full layer")
        doc.fill("#1871cf44")
        doc.layer("detail")
        doc.stroke([(273, 144)], "blue", 12)
        doc.layer("costly glaze")
        doc.fill("#9044201e")
        doc.fill("#2934731e")
    first = _check_admission(doc, monkeypatch, 2)
    roots = doc._state.roots
    # One worker can finish both small layers while the other paints the
    # glaze. The full layer must wait and keep its place ahead of the detail.
    assert first == {roots[0], roots[1], roots[-1]}


def _check_admission(doc, monkeypatch, capacity):
    import concurrent.futures

    r = doc._renderer
    r.parallel = False
    expected = doc.read(linear=True)
    r.clear()
    r.parallel = True
    budget = r.budget = capacity * (r._index_bytes + r._slots * r._tile_bytes)
    submitted, first_wait = [], []

    class Pool(concurrent.futures.ThreadPoolExecutor):
        def submit(self, function, node, prior):
            submitted.append(node.id)
            job = super().submit(function, node, prior)
            result = job.result

            def wait():
                if not first_wait:
                    first_wait.extend(submitted)
                return result()

            job.result = wait
            return job

    monkeypatch.setattr(concurrent.futures, "ThreadPoolExecutor", Pool)
    monkeypatch.setattr("os.cpu_count", lambda: 4)
    np.testing.assert_array_equal(doc.read(linear=True), expected)
    assert sorted(submitted) == sorted(doc._state.roots)
    assert r.cached_bytes <= r.budget == budget
    return set(first_wait)


def test_cold_stack_skips_clips_without_a_visible_base():
    doc = Canvas(256, 256, tile_size=32)
    with doc.edit("hidden base"):
        doc.configure(doc.active, visible=False)
        doc.layer("orphan", clip=True)
        doc.strokes([[(8, 8)]] * 512, "red", 3)
        doc.layer("visible")
        doc.stroke([(20, 20)], "blue", 4)
    doc.clear_cache()
    r = doc._renderer
    r.budget = r._index_bytes + r._slots * r._tile_bytes
    r.reset_stats()
    assert doc.read()[20, 20, 2] == 255
    assert r.stats["operations"] == 1


def test_no_parallel_admission_keeps_the_small_base_for_the_next_stroke():
    doc = Canvas(256, 256, tile_size=32)
    base = doc.active
    with doc.edit("small real footprint"):
        doc.strokes([[(8, 8)]] * 512, "gold", 3)
        doc.layer("diagonal")
        doc.stroke([(0, 0), (255, 255)], "red", 3)
    r = doc._renderer
    r.budget = r._index_bytes + r._slots * r._tile_bytes
    doc.read()
    r.reset_stats()
    doc.stroke([(20, 20)], "white", 3, layer=base)
    image = doc.read(linear=True)
    assert r.stats["operations"] == 1
    assert r.stats["appends"] == 1
    r.clear()
    np.testing.assert_array_equal(image, doc.read(linear=True))


def test_coverage_uses_unbounded_rows_and_honors_cancellation_before_scheduling():
    doc = Canvas(1600, 128, tile_size=np.int64(16))
    doc.strokes([[(1450, 22)]] * 512, "red", 2)
    r = doc._renderer
    node = doc._state.nodes[doc.active]
    _, charge = r._layer_cost(node, sparse=True)
    _, expected = Renderer(1600, 128, 16)._layer_cost(node, sparse=True)
    assert charge == expected >= r._index_bytes + r._tile_bytes
    checks = 0

    def cancel():
        nonlocal checks
        checks += 1
        if checks == 2:
            raise InterruptedError()

    r.check = cancel
    with pytest.raises(InterruptedError):
        r._layer_cost(node, sparse=True)


def test_layer_opacity_and_mask_in_linear_light():
    c = Canvas(64, 64)
    c.fill("black")
    group = c.group("G", opacity=0.5)
    m = np.zeros((64, 64), "u1")
    m[:, 32:] = 255
    c.layer("L", mask=m, parent=group, opacity=0.5)
    c.fill("white")
    assert c.sample(0, 0) == (0, 0, 0, 255)
    assert c.sample(43, 43) == (137, 137, 137, 255)
    assert c.read(linear=True)[43, 43, 0] == pytest.approx(0.25)
    c.configure(group, mode="multiply")
    assert c.sample(43, 43) == (0, 0, 0, 255)
    c.configure(group, mode="screen")
    assert c.sample(43, 43) == (137, 137, 137, 255)


def test_partial_coverage_and_explicit_alpha_lock():
    c = Canvas(48, 48)
    c.stroke([(20.5, 20.5)], "red", 16)
    assert 0 < c.sample(28, 20)[3] < 255
    c.configure(alpha_lock=True)
    original = c.read()[:, :, 3]
    c.fill("lime")
    np.testing.assert_array_equal(c.read()[:, :, 3], original)
    assert c.sample(0, 0) == (0, 0, 0, 0)
    assert c.sample(20, 20) == (0, 255, 0, 255)
    c.configure(alpha_lock=False)
    c.erase([(20, 20)], 20)
    assert c.sample(20, 20)[3] == 0


def test_opacity_does_not_build_up_at_intersection():
    c = Canvas(80, 80)
    c.stroke([(8, 8), (72, 72), (8, 72), (72, 8)], "red", 10, opacity=0.4, flow=0.7)
    assert c.read()[..., 3].max() == 102
    assert c.sample(40, 40)[3] == 102
    c.stroke([(8, 8), (72, 72)], "red", 10, opacity=0.4)
    assert c.sample(40, 40)[3] > 102


@pytest.mark.parametrize("textured", [False, True])
def test_large_translucent_stroke_matches_clipped_reference(textured):
    # The same geometry uses sparse coverage on the large canvas and a compact
    # buffer on the smaller one. Cross the stroke over itself near a tile edge.
    path = [(140, 116), (1300, 1120), (140, 1120), (1300, 116)]
    brush = Brush.preset("round", flow=0.7, opacity=0.63, spacing=0.14)
    if textured:
        brush = brush.with_texture(np.array([[0, 255], [70, 200]], dtype="u1"), strength=1)
    a = Canvas(1453, 1221, tile_size=128)
    b = Canvas(816, 774, tile_size=64)
    for canvas in (a, b):
        canvas.stroke(path, "coral", 63, brush=brush)
    crop = a.read((0, 0, *b.size), linear=True)
    np.testing.assert_array_equal(crop, b.read(linear=True))
    assert crop[590:650, 690:740, 3].max() == pytest.approx(0.63)
    assert crop[..., 3].max() <= 0.630001
    if textured:
        assert not crop[::2, ::2, 3].any()


@pytest.mark.parametrize("preset", list(PRESETS))
def test_split_tile_invariance(preset):
    def render(tile, parallel):
        c = Canvas(329, 210, tile_size=tile, parallel=parallel)
        c.gradient((0, 0), (320, 210), "#a06552", "#48a4be")
        c.stroke(
            [(32, 80, 0.5), (135, 128, 1), (290, 44, 0.4)],
            "#beacc9",
            48,
            brush=preset,
            opacity=0.7,
            seed=31,
            tilt=(0.2, 0.4),
            rotation=20,
        )
        c.layer("shapes", opacity=0.44)
        c.polygon([(30, 25), (301, 98), (196, 152), (33, 119)], "white")
        return c.read(linear=True)

    np.testing.assert_array_equal(render(512, False), render(64, True))


def test_selection_clipping_and_raster():
    c = Canvas(60, 50)
    with c.selection((10, 10, 30, 30)):
        c.fill("red")
    c.layer("shine", clip=True)
    c.fill("white")
    assert c.sample(10, 10) == (255, 255, 255, 255)
    assert c.sample(30, 30) == (0, 0, 0, 0)
    a = c.copy((10, 10, 20, 20))
    c.layer("copy")
    c.paste(a, (40, 40))
    assert c.sample(41, 41) == (255, 255, 255, 255)


def test_incremental_equivalence_after_move_and_delete():
    c = Canvas(800, 512)
    c.gradient((0, 0), (800, 512), "red", "blue")
    mark = c.stroke([(14, 20), (62, 65)], "#aaa", 20, brush="dry", opacity=0.7)
    c.stroke([(3, 25), (431, 362)], "black", 12, brush="ink")
    c.snapshot()
    c.transform(mark, translate=(110, 180))
    result = c.read(linear=True)
    assert c.render_stats()["incremental"] == 1
    c.clear_cache()
    np.testing.assert_array_equal(result, c.read(linear=True))
    c.delete(mark)
    result = c.read(linear=True)
    c.clear_cache()
    np.testing.assert_array_equal(result, c.read(linear=True))


def test_wet_dependency_and_filter_force_ordered_replay():
    c = Canvas(128, 64)
    c.fill("blue")
    key = c.stroke([(16, 32)], "red", 23)
    c.stroke([(16, 32), (120, 32)], size=16, brush="smudge")
    assert c.sample(40, 32)[0] > 0
    c.update(key, color="lime")
    assert c.sample(40, 32)[0] == 0 and c.sample(40, 32)[1] > 0
    assert c.render_stats()["full"] == 2
    f = c.filter("blur", 1)
    result = c.read()
    c.clear_cache()
    np.testing.assert_array_equal(c.read(), result)
    c.delete(f)


@pytest.mark.parametrize("parallel", [True, False])
@pytest.mark.parametrize("delete", [True, False])
def test_wet_repair_follows_colour_across_pages_and_undo(tmp_path, parallel, delete):
    c = Canvas(768, 384, tile_size=32, parallel=parallel)
    # The new colour travels far beyond the edited dot, including across
    # a page break. Distant wet marks are independent of all three pickups.
    with c.edit():
        anchor = c.stroke([(23, 82)], "orange", 36)
        c.stroke([(23, 82), (100, 82)], size=21, brush="smudge", pickup=0.02)
        dot = c.stroke([(100, 82)], "red", 32)
        c.stroke([(100, 82), (180, 82)], size=22, brush="smudge", pickup=0.03)
        c.strokes([[(420, i), (540, i)] for i in range(145)], "green", 5, brush="wet_oil")
    c.stroke([(174, 82), (260, 82)], size=18, brush="smudge", pickup=0.02)
    c.save(tmp_path / "wet.photomind")
    before = c.read(linear=True)
    c.render_stats(reset=True)
    if delete:
        c.delete(dot)
    else:
        c.update(dot, color="cyan")
    after = c.read(linear=True)
    stats = c.render_stats()
    assert stats["incremental"] == 1 and stats["full"] == 0 and stats["operations"] <= 5
    assert not np.array_equal(after[82, 231], before[82, 231])
    c.undo()
    np.testing.assert_array_equal(before, c.read(linear=True))
    c.redo()
    c.save()
    fresh = Canvas.open(tmp_path / "wet.photomind", parallel=False)
    np.testing.assert_array_equal(after, fresh.read(linear=True))
    c.filter("blur", 1.5)
    c.read()
    c.render_stats(reset=True)
    c.update(anchor, color="black")
    filtered = c.read(linear=True)
    assert c.render_stats()["full"] == 1
    c.clear_cache()
    np.testing.assert_array_equal(filtered, c.read(linear=True))


def test_pressure_rotation_seed_and_array():
    c = Canvas(270, 150)
    c.stroke([(42, 30, 0.2), (201, 30, 1)], "black", 45)
    a = c.read()[..., 3]
    assert np.count_nonzero(a[:, 50]) < np.count_nonzero(a[:, 188])
    p = np.array([[[21, 98], [230, 85]], [[32, 88], [175, 107]]])
    brush = Brush.preset("scatter")
    before = c.snapshot()
    ids = c.strokes(p, colors=["red", "blue"], sizes=[17, 13], brush=brush, seed=5)
    a = c.read()
    c.undo()
    assert not c.snapshot().diff(before).any()
    for i, key in enumerate(ids):
        c.stroke(p[i], ["red", "blue"][i], [17, 13][i], brush=brush, seed=5 + i)
    np.testing.assert_array_equal(a, c.read())


def test_clipped_layers_preserve_fractional_coverage_with_transparent_backdrop():
    c = Canvas(151, 65, tile_size=32)
    parent = c.group("Isolated", opacity=0.8)
    base = c.layer("silhouette", parent=parent)
    c.stroke([(29.5, 40.5), (117.1, 30.5)], "red", 24, opacity=0.5)
    alpha = c.read(linear=True)[..., 3]
    c.layer("blue", parent=parent, clip=True)
    c.fill("blue")
    c.layer("shine", parent=parent, clip=True, opacity=0.5, mode="screen")
    c.fill("lime")
    painted = c.read(linear=True)
    np.testing.assert_array_equal(painted[..., 3], alpha)
    np.testing.assert_allclose(painted[40, 33], [0, 0.5, 1, 0.4], rtol=2e-6)
    assert c.sample(33, 40) == (0, 188, 255, 102)
    assert c.sample(33, 40, layer=base) == (255, 0, 0, 128)
    c.configure(base, visible=False)
    assert not c.read().any()
    c.undo()
    np.testing.assert_array_equal(c.read(linear=True), painted)


def test_clip_eraser_does_not_punch_through_siblings_or_backdrop():
    c = Canvas(50, 50)
    c.fill("lime")
    c.layer("base", opacity=0.5)
    c.fill("red")
    c.layer("tinted", clip=True)
    c.fill("blue")
    c.layer("hole", clip=True, mode="erase")
    c.stroke([(20, 20)], "black", 17)
    assert c.sample(20, 20) == (0, 255, 0, 255)
    assert c.sample(48, 48) == (0, 188, 188, 255)


def test_dual_load_rotates_with_nib_and_preserves_pressure_metadata():
    c = Canvas(128, 128)
    key = c.stroke([(64.5, 64.5)], "red", 80, secondary="#0000ff")
    a = c.read(linear=True)
    assert a[36, 64, 0] > 0.8 and a[92, 64, 2] > 0.8
    np.testing.assert_allclose(a[64, 64], [0.5, 0, 0.5, 1], atol=1e-6)
    c.update(key, rotation=90, tilt=(0.1, 0.4), time=0.4, pressure=0.8)
    b = c.read(linear=True)
    assert b[64, 90, 0] > 0.85 and b[64, 37, 2] > 0.85
    np.testing.assert_allclose(c.inspect(key)["points"][0, 2:], [0.8, 0.4, 0.1, 0.4, 90], atol=1e-6)
    assert b[25, 64, 3] == 0


def test_custom_texture_acceptance_replay_and_tile_seams(tmp_path):
    tex = np.array([[0, 96, 255], [255, 0, 149]], dtype="u1")
    b = Brush.from_tip(np.full((18, 17), 255, "u1"), spacing=0.08, secondary="navy").with_texture(
        tex
    )
    assert Brush.unpack(b.pack()) == b and b.secondary == (0, 0, 128)
    assert Brush.unpack(Brush().pack()) == Brush()
    tex[:] = 116
    from_file = tmp_path / "bristle.impasto"
    for tile in (16, 128, 256):
        c = Canvas(353, 92, tile_size=tile)
        c.stroke([(24, 42), (320, 42), (80, 42)], "coral", 38, brush=b)
        data = c.read()
        assert data[42, 126:129, 3].tolist() == [0, 96, 255]
        assert data[43, 126:129, 3].tolist() == [255, 0, 149]
        if tile == 16:
            c.save(from_file)
            expected = Canvas.open(from_file).read()
        np.testing.assert_array_equal(data, expected)


def test_smudge_does_not_turn_a_whisper_of_color_fully_opaque():
    c = Canvas(100, 45)
    c.stroke([(15, 23)], "#ff000002", 33)
    c.stroke([(15, 23), (88, 23)], size=18, brush="smudge", pickup=0.05)
    assert 0 < c.read()[..., 3].max() < 40


@pytest.mark.parametrize("capacity", [0, 1, 2, 4])
def test_streaming_large_stack_visits_each_leaf_once_without_changing_pixels(capacity):
    from desktop import engine

    doc = Canvas(200, 170, tile_size=64)
    with doc.edit("多层合成"):
        doc.fill("black")
        folder = doc.group("组", opacity=0.65)
        for i in range(7):
            doc.layer(str(i), parent=folder, opacity=0.55, visible=i != 3)
            doc.fill("#488091")
            doc.layer("夹层" + str(i), clip=True, parent=folder)
            doc.strokes([[(0, 10 * i), (55, 78)]] * 80, "red", 3)
        doc.layer("空层")
        doc.layer("末层", visible=False)
        doc.fill("white")
    leaves = [row for row in doc.layers() if not row["group"]]
    expected = doc.read()
    thumbs = {row["id"]: engine._png(engine._thumbnail(doc, row["id"])) for row in leaves}
    doc.clear_cache()
    renderer = doc._renderer
    renderer.reset_stats()
    budget = renderer.budget = capacity * 4 * 3 * (64**2 * 16 + 6 * np.dtype("uintp").itemsize)
    session = engine.Session(doc)
    data = session.display()
    np.testing.assert_array_equal(data["image"], expected)
    assert {r["id"]: r["thumb"] for r in data["layers"] if "thumb" in r} == thumbs
    assert renderer.budget == budget
    assert renderer.cached_bytes <= budget
    assert renderer.stats["operations"] == sum(r["count"] for r in leaves)


def test_sparse_layers_do_not_evict_a_heavy_base_after_opening():
    c = Canvas(512, 384, tile_size=64)
    base = c.active
    with c.edit("底色"):
        c.fill("navy")
        c.strokes([[(0, 0), (206, 217)]] * 64, "#d53d2f", 8, brush="wet_oil")
        for i in range(16):
            c.layer(str(i))
            c.stroke([(10, 10)], "red", 4)
    renderer = c._renderer
    renderer.budget = 2 * (renderer._index_bytes + renderer._slots * renderer._tile_bytes)
    renderer.warm_layers(c._state.nodes.values(), compose=c._state)
    assert renderer.cached_bytes <= renderer.budget
    assert base in renderer.cache and len(renderer.cache) == 17
    renderer.reset_stats()
    c.stroke([(33, 30)], "white", 15, layer=base)
    screen = c.read()
    assert renderer.stats["full"] == 0
    assert renderer.cached_bytes <= renderer.budget
    c.clear_cache()
    np.testing.assert_array_equal(screen, c.read())


@pytest.mark.parametrize("two_dots", [True, False])
def test_speculative_prefetch_does_not_evict_expensive_underpainting(monkeypatch, two_dots):
    monkeypatch.setattr("os.cpu_count", lambda: 4)
    c = Canvas(512, 512, tile_size=16)
    base = c.active
    with c.edit("glints over an expensive base"):
        c.polygon([(1, 1), (446, 1), (446, 510), (1, 510)], "navy")
        c.strokes([[(22, 23)]] * 512, "blue", 3)
        for i in range(3):
            c.layer(str(i))
            c.stroke([(8, 16), (472, 16)], "green", 2)
        c.layer("wide bounds, few tiles")
        if two_dots:
            c.strokes([[(8, 8)], [(488, 504)]], "red", 2)
        else:
            c.stroke([(8, 8), (488, 504)], "red", 2)
    r = c._renderer
    r.budget = 2 * (r._index_bytes + r._slots * r._tile_bytes)
    c.read(linear=True)
    assert base in r.cache and r.cached_bytes <= r.budget
    r.reset_stats()
    c.stroke([(27, 27)], "red", 3, layer=base)
    result = c.read(linear=True)
    assert r.stats["appends"] == 1 and r.stats["operations"] < 512
    c.clear_cache()
    r.parallel = False
    np.testing.assert_array_equal(result, c.read(linear=True))


@pytest.mark.parametrize("capacity", [1, 2, 8])
def test_aborted_stream_restores_ordinary_renderer_budget(capacity):
    c = Canvas(160, 120)
    with c.edit("冷启动"):
        for index in range(5):
            c.layer(str(index))
            c.strokes([[(0, 1), (50, 15)]] * 120, "red", 3)
    renderer = c._renderer
    renderer.budget = capacity * (renderer._index_bytes + renderer._slots * renderer._tile_bytes)
    before = renderer.budget

    def cancel(layer, raw):
        raise InterruptedError()

    with pytest.raises(InterruptedError):
        renderer.warm_layers(c._state.nodes.values(), compose=c._state, visit=cancel)
    assert renderer.budget == before
    assert c.read()[4, 10, 0] == 255
