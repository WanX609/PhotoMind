"""The viewport may accelerate history. It must never become a source of paint."""

import numpy as np
import pytest
from impasto import Canvas, _native

from desktop import playback
from desktop.engine import Session, Studio


def scene(width=341, height=259, *, space="linear", **props):
    doc = Canvas(width, height)
    rng = np.random.default_rng(74)
    with doc.edit("首层"):
        doc._state.composite_space = space
        doc.fill("#dcb46d")
        doc.strokes(
            rng.integers([-20, -20], [width + 20, height + 20], (540, 2, 2)),
            "red",
            3,
            brush="wet_oil",
        )
    with doc.edit("交错"):
        first = doc.layer("青", **props)
        second = doc.layer("黄", opacity=0.6)
        for i in range(6):
            doc.strokes(
                rng.integers([0, 0], [width, height], (96, 2, 2)),
                "#3588bb",
                4,
                brush="oil",
                layer=second if i % 2 else first,
            )
    return doc


def test_every_view_step_matches_same_native_layer_even_backwards_with_odd_dimensions():
    s = _native.Surface(301, 209, 64)
    track = _native.ViewTrack((301, 209), (111, 85))
    snapshots = []
    for x in range(0, 310, 7):
        s.write((x, x // 2), (14, 17), bytes([x % 256, 40, 120, 117]) * 238, False, False)
        track.append(s, (x, x // 2, x + 14, x // 2 + 17))
        snapshots.append(s.overview((0, 0, 301, 209), (111, 85), False))
    raw = track.store()
    track.finish()
    track.restore(raw, len(snapshots))
    for i in (3, 28, 29, 28, len(snapshots), 1, 32, 2):
        seen = track.frame(i, 64).read((0, 0, 111, 85), False, False)
        assert seen == snapshots[i - 1]
    with pytest.raises(ValueError):
        track.restore(raw[:-1], len(snapshots))
    with pytest.raises(ValueError):
        track.frame(len(snapshots) + 1, 64)


@pytest.mark.parametrize("tile", [16, 64, 256])
def test_large_sparse_frames_preserve_partial_tile_rows_after_seek_and_release(tile):
    size = (521, 259)
    full = (0, 0, *size)
    surface = _native.Surface(*size, tile)
    track = _native.ViewTrack(size, size)
    frames = [bytes(4 * size[0] * size[1])]
    for x, y in [(0, 0), (508, 246), (58, 62), (127, 248), (0, 0)]:
        surface.write((x, y), (13, 13), bytes([53, y, x % 256, 198]) * 169, False, False)
        track.append(surface, (x, y, x + 13, y + 13))
        frames.append(surface.read(full, False, False))
    track.finish()
    for step in (5, 4, 1, 2, 0, 3, 5):
        if step == 2:
            track.release()
        assert track.frame(step, tile).read(full, False, False) == frames[step]


@pytest.mark.parametrize(
    "tile,view,wet,lock,mask,variable",
    [
        (16, (173, 83), 0.67, False, False, False),
        (32, (301, 173), 0.0, True, False, False),
        (64, (73, 45), 0.12, True, False, False),
        (128, (17, 11), 1, False, False, False),
        (32, (87, 51), 0.5, False, True, False),
        (16, (139, 37), 0.89, False, False, True),
    ],
)
def test_disjoint_packets_keep_pickup_and_never_show_a_future_mark(
    tile, view, wet, lock, mask, variable
):
    from impasto import PRESETS
    from impasto.render import items

    w, h = (321, 257) if mask else (301, 173)
    full = (0, 0, w, h)
    brush = PRESETS["wet_oil"].with_settings(
        relief=0.65, bristles=512, scatter=0.24, pooling=0.31, wet=wet
    )
    if variable:
        brush = brush.with_settings(
            pressure_size=1, pressure_gamma=2.2, tilt=0.9, taper=0.48, jitter=0.85, tips=4
        )
    doc = Canvas(w, h, tile_size=tile)
    rng = np.random.default_rng(842)
    # Alternate corners, cross tile boundaries and revisit exactly the same
    # pixels. Include off-paper and zero-alpha paths to check the step count.
    with doc.edit("足迹"):
        for i in range(80):
            x = [-1000, 250, 40, 133, 22, 127, 277, 296, 133, 450][i % 10]
            y = [85, 155, 10, 70, 110, 65, 0, 43, 70, 450][i % 10]
            delta = rng.integers(-16, 17, (3, 2))
            points = delta + (x, y)
            if mask and i == 31:
                # Span > 65,536 pixels of feathered selection to exercise
                # copy-on-write as well as the small selection buffer.
                points = [(0, 0), (w, h)]
            if variable:
                # Many stamps are tiny, shifted or skipped. The recording
                # still needs one step for each original path.
                pressure = [0, 0 if i % 3 == 0 else 1, 0.2]
                points = np.column_stack(
                    (points, pressure, [0, 0.04, 0.12], rng.uniform(-1, 1, (3, 2)))
                )
            doc.stroke(
                points,
                "#ca412600" if i % 13 == 0 else "#ca4126be",
                [0.4, 6.2, 13.1, 18.0][i % 4],
                seed=17184 + i,
                brush=brush,
            )
    paths = list(items(doc._state.nodes[doc.active].blocks))
    assert len(paths) == 80
    base = rng.integers(0, 256, (h, w, 4), dtype="u1").tobytes()
    selection = rng.integers(0, 256, (h, w), dtype="u1").tobytes() if mask else None
    expected = _native.Surface(w, h, tile)
    expected.write((0, 0), (w, h), base, True, False)
    plain, actual = expected.fork(), expected.fork()
    index = _native.ViewTrack((w, h), view)
    index.append(actual, full)
    params = (brush.tip, lock, brush.texture, selection)
    records = b"".join(op.data for op in paths)
    dabs = actual.paint(brush.settings(), records, *params, True, trace=index)
    assert plain.paint(brush.settings(), records, *params, True) == dabs
    assert index.footprint == len(index.store()) + 8 * (1 + len(paths))
    index.finish()
    sequential = 0
    reference = _native.ViewTrack((w, h), view)
    reference.append(expected, full)
    for step, op in enumerate(paths, 2):
        sequential += expected.paint(brush.settings(), op.data, *params, False)
        reference.append(expected, full)
        assert index.frame(step, 32).read((0, 0, *view), False, False) == expected.overview(
            full, view, False
        )
    assert index.store() == reference.store()
    assert dabs == sequential
    exact = expected.read(full, True, False)
    assert actual.read(full, True, False) == plain.read(full, True, False) == exact


def test_short_runs_with_different_brushes_keep_every_ordered_imprint():
    from dataclasses import replace

    from impasto import PRESETS
    from impasto.render import Renderer, items

    rng = np.random.default_rng(610)
    w, h = 741, 353
    full = (0, 0, w, h)
    view = (223, 172)
    doc = Canvas(w, h)
    texture = rng.integers(0, 256, (13, 17), dtype="u1")
    palette = [
        PRESETS["wet_oil"],
        PRESETS["round"],
        PRESETS["satin"],
        PRESETS["flat"],
        PRESETS["dry"],
        PRESETS["pencil"].with_texture(texture),
    ]
    with doc.edit("多支笔"):
        for i in range(195):
            loc = rng.integers((-10, -10), (w + 10, h + 10)) if i % 7 else (122, 33)
            doc.stroke(
                rng.integers(-12, 13, (4, 2)) + loc,
                "#c6e5b9cf" if i % 2 else "#e95b49f0",
                [1.9, 12.5, 34.0][i % 3],
                brush=palette[i % len(palette)].with_settings(flow=0.2 + i / 300),
                seed=i + 1,
            )
    ops = [
        replace(op, lock=i % 5 == 3)
        for i, op in enumerate(items(doc._state.nodes[doc.active].blocks))
    ]
    base = _native.Surface(w, h, 64)
    base.write((0, 0), (w, h), rng.integers(0, 256, (h, w, 4), "u1").tobytes(), True, False)
    plain, recorded = base.fork(), base.fork()
    slow, fast = Renderer(w, h, 64, parallel=False), Renderer(w, h, 64)
    index, reference = (_native.ViewTrack((w, h), view) for _ in range(2))
    for track in index, reference:
        track.append(base, full)
    fast._paint_run(recorded, ops, full, trace=index)
    assert fast.stats["paint_calls"] == 4
    fast._paint_run(plain, ops, full)
    for op in ops:
        slow._paint_run(base, [op], full)
        reference.append(base, op.bbox)
    assert index.store() == reference.store()
    assert fast.stats["dabs"] == slow.stats["dabs"] * 2
    assert (
        plain.read(full, True, False)
        == recorded.read(full, True, False)
        == base.read(full, True, False)
    )
    with pytest.raises(ValueError, match="length"):
        plain.paint_series([])


def test_recorded_dry_wash_returns_every_band_before_wet_pickup():
    from impasto import PRESETS
    from impasto.render import Renderer, items

    w, h, tile = 707, 275, 32
    full = (0, 0, w, h)
    view = (161, 137)
    doc = Canvas(w, h, tile_size=tile)
    wash = PRESETS["wet_oil"].with_settings(
        wet=0, tips=2, pooling=0.4, scatter=0.1, aspect=0.85, spacing=0.1
    )
    # Even zero pickup carries the *first* sample across tile rows.
    drag = wash.with_settings(wet=1, pickup=0, tips=1, scatter=0)
    with doc.edit("分带与拾色"):
        for i in range(4):
            doc.stroke(
                [(27, 19), (125, 158), (170, 248)], "#d8604466", 138, brush=wash, seed=11 + i
            )
            doc.stroke([(40, 9), (60, 134), (68, 261)], "#43271288", 43, brush=drag)
            # Independent path in the same wave, then empty recorded steps.
            doc.stroke([(603, 7), (665, 104)], "blue", 11, brush=wash)
            doc.stroke([(25, 30), (65, 180)], "#71582900", 117, brush=wash)
            doc.stroke([(10, 30, 0), (55, 231, 0)], "brown", 95, brush=wash)
    ops = list(items(doc._state.nodes[doc.active].blocks))
    assert len(ops) == 20 and sum(len(op.data) for op in ops) >= 1024
    expected = _native.Surface(w, h, tile)
    rng = np.random.default_rng(945)
    expected.write((0, 0), (w, h), rng.integers(0, 256, (h, w, 4), "u1").tobytes(), True, False)
    recorded = expected.fork()
    fast, slow = Renderer(w, h, tile), Renderer(w, h, tile, parallel=False)
    index, reference = (_native.ViewTrack((w, h), view) for _ in range(2))
    for track in index, reference:
        track.append(expected, full)
    fast._paint_run(recorded, ops, full, trace=index)
    assert fast.stats["paint_calls"] == 1
    index.finish()
    for n, op in enumerate(ops, 2):
        slow._paint_run(expected, [op], full)
        reference.append(expected, full)
        assert index.frame(n, tile).read((0, 0, *view), False, False) == expected.overview(
            full, view, False
        )
    assert index.store() == reference.store()
    assert fast.stats["dabs"] == slow.stats["dabs"]
    assert recorded.read(full, True, False) == expected.read(full, True, False)


def test_rapid_seek_uses_native_order_and_never_repaints_completed_layers(tmp_path):
    path = tmp_path / "pond.photomind"
    doc = scene()
    expected = doc.read()
    doc.save(path)
    app = Studio(tmp_path)
    meta = app.request("open", 1, path=path)
    assert np.array_equal(np.asarray(meta["image"]), expected)
    session = app.sessions[1]
    assert session.views and len(session.views.tracks) == 3
    base = {"base": doc.version}
    total = app.request("timeline", 1, base)["count"]
    for step in (97, 1005, 883, 612, 644, 645, 644, 503, total, 0):
        args = {**base, "index": step}
        fast = app.request("frame", 1, args | {"viewport": True})
        exact = app.request("frame", 1, args)
        assert fast["label"] == exact["label"] and fast["focus"] == exact["focus"]
        delta = np.abs(np.asarray(fast["image"]).astype("i2") - np.asarray(exact["image"]))
        assert delta.mean() < 0.2 and (step != total or not delta.any())
    app.request("endReplay", 1)
    assert session.views.viewport is None
    assert np.array_equal(session.doc.read(), expected)
    np.testing.assert_array_equal(
        np.asarray(app.request("historyFrame", 1, base | {"revision": doc.version})["image"]),
        expected,
    )


@pytest.mark.parametrize("space", ["linear", "srgb"])
def test_read_ahead_reconstructs_exact_viewport_without_crossing_layers_or_final(tmp_path, space):
    import io
    import json
    import struct

    from desktop.engine import write_reply

    mask = np.tile(np.arange(159, dtype="u1"), (111, 1))
    doc = scene(159, 111, mask=mask, opacity=0.77, mode="multiply", space=space)
    path = tmp_path / "pond.photomind"
    doc.save(path)
    app = Studio(tmp_path)
    app.request("open", 1, path=path)
    base = {"base": doc.version}
    timeline = app.request("timeline", 1, base)
    assert timeline["ahead"]
    total = timeline["count"]
    assert total == 541 + 6 * 96

    def frame(index, **options):
        return app.request("frame", 1, base | {"index": index, "viewport": True} | options)

    # Alternate a masked layer under an existing overlay and a translucent top
    # layer. Seek backwards and across runs to exercise stale cursor rejection.
    for first, steps in [(739, 90), (530, 11), (731, 2), (639, 94), (total - 4, 3), (87, 96)]:
        stream = io.BytesIO()
        write_reply(stream, {"data": frame(first, ahead=96)})
        stream.seek(0)
        header, size = struct.unpack("<II", stream.read(8))
        data = json.loads(stream.read(header))["data"]
        assert len(data["steps"]) == steps
        payload = np.frombuffer(stream.read(), dtype="<u4")
        assert payload.nbytes == size
        pos = int(np.prod(data["image"]))
        pixels = payload[:pos].copy()
        assert pixels.tobytes() == frame(first)["image"].tobytes()
        for i, (label, focus) in enumerate(data["steps"], first + 1):
            end = pos + 1 + int(payload[pos])
            pos += 1
            while pos < end:
                start, n = map(int, payload[pos : pos + 2])
                pixels[start : start + n] = payload[pos + 2 : pos + 2 + n]
                pos += 2 + n
            assert pos == end
            if i == first + steps or i % 11 == 0:
                exact = frame(i)
                assert exact["label"] == label and list(exact["focus"]) == focus
                assert pixels.tobytes() == exact["image"].tobytes()
        assert pos == len(payload)
    for index, n in [(0, 24), (541, 24), (total - 1, 24), (total, 24), (10, 2049), (10, True)]:
        assert "replay_packet" not in frame(index, ahead=n)["image"].info
    assert frame(total, ahead=200, displayed=True)["displayed"]
    assert frame(total)["image"].tobytes() == doc.read().tobytes()


def test_forward_view_budget_keeps_whole_steps_and_checks_stack():
    size = 45, 31
    layer = _native.Surface(*size, 32)
    track = _native.ViewTrack(size, size)
    for x in range(3):
        layer.write((x, 1), (1, 1), bytes([128, 240, 255, 127]), False, False)
        track.append(layer, (x, 1, x + 1, 2))
    track.finish()
    below = _native.Surface(*size, 32)
    props = "normal", 1.0, b""
    assert track.forward((0, 3), 1, below, props, []) == (0, b"")
    n, data = track.forward((0, 3), 31, below, props, [])
    assert n == 1 and len(data) == 16
    assert track.forward((1, 1), 0, below, props, []) == (0, b"")
    for span in [(3, 2), (0, 4)]:
        with pytest.raises(ValueError):
            track.forward(span, 32, below, props, [])
    with pytest.raises(ValueError):
        track.forward((1, 3), 64, below, ("normal", 1.0, b"x"), [])
    with pytest.raises(ValueError):
        track.forward((1, 3), 64, below, props, [(_native.Surface(1, 1, 32), "normal")])


def test_recolored_layer_chooses_its_actual_history_even_at_equal_counts():
    doc = scene()
    before = doc._state
    original = doc.read()
    layer = before.nodes[before.roots[1]]
    doc.update([op.id for op in layer.blocks[0].pages[0].ops], color="green")
    doc.clear_cache()
    session = Session(doc)
    final = np.asarray(session.display()["image"])
    assert not np.array_equal(original, final)
    views = session.views
    views.terminal = None  # force both directions to exercise layer selection
    for state, pixels in ((before, original), (doc._state, final), (before, original)):
        seen = np.asarray(views.render(state))
        assert np.abs(seen.astype("i2") - pixels).mean() < 0.2
        assert (views.viewport.tracks[layer.id] is views.tracks[layer.id]) == (state is doc._state)
    assert views.used <= playback.MAX_TRACK_BYTES
    views.release()
    assert views.viewport is None
    assert not views.checked
    assert views.used == sum(views.costs.values())


def test_masked_document_preview_uses_each_versions_mask():
    mask = np.zeros((259, 341), dtype=np.uint8)
    mask[:, :167] = 155
    doc = scene(mask=mask)
    old = doc._state
    original = doc.read()
    doc.configure(old.roots[1], mask=255 - mask)
    doc.clear_cache()
    session = Session(doc)
    final = np.asarray(session.display()["image"])
    assert not np.array_equal(original, final)
    views = session.views
    views.terminal = None
    for state, pixels in ((old, original), (doc._state, final), (old, original)):
        seen = np.asarray(views.render(state))
        assert np.abs(seen.astype("i2") - pixels).mean() < 0.2


def test_terminal_after_edit_composes_complementary_masks_before_scaling(tmp_path):
    w, h = 2304, 128
    doc = Canvas(w, h)
    stripes = np.zeros((h, w, 4), np.uint8)
    stripes[:, ::2] = (255, 0, 0, 255)
    doc.write(stripes)
    doc.configure(doc.active, mask=255 - stripes[..., 3])
    layer = doc.layer("ink")
    doc.strokes([[(22, 23), (24, 25)]] * 1024, "#00000000", 1)
    app = Studio(tmp_path)
    app.sessions[1] = session = Session(doc)
    session.display()
    assert session.views and session.views.size[0] < w
    session.edit(
        {
            "kind": "stroke",
            "layer": layer,
            "label": "新笔触",
            "base": doc.version,
            "args": {"path": [(36, 21)], "color": "blue", "size": 20},
        }
    )
    base = {"base": doc.version}
    last = app.request("timeline", 1, base)["count"]
    for cmd, extra in (("frame", {"index": last}), ("historyFrame", {"revision": doc.version})):
        req = base | extra
        actual = app.request(cmd, 1, req | {"viewport": True})
        native = app.request(cmd, 1, req)
        assert actual["image"].getpixel((181, 17)) == (0, 0, 0, 0)
        np.testing.assert_array_equal(np.asarray(actual["image"]), np.asarray(native["image"]))
        reused = app.request(cmd, 1, req | {"viewport": True, "displayed": True})
        assert reused["displayed"] and "image" not in reused
        assert reused.get("focus") == native.get("focus")


def test_scaled_nested_masks_are_disposable_and_preserve_original():
    w, h = 1600, 640
    doc = Canvas(w, h)
    mask = np.zeros((h, w), np.uint8)
    mask[:, :800] = 255
    with doc.edit("剪影"):
        doc.fill("black")
        parent = doc.group("左", mask=mask)
        mask[:320] = 0
        leaf = doc.layer("左下", parent=parent, mask=mask)
        doc.fill("red")
        doc.layer("右")
        doc.strokes([[(1400, 5), (1410, 5)]] * 1024, "blue", 2)
    initial = doc._state.nodes[leaf].mask
    session = Session(doc)
    session.display()
    views = session.views
    assert views.size[0] < w
    timeline = playback.Timeline(doc)
    _, image = views.frame(timeline, timeline.count - 1)
    assert image.size == views.size
    assert image.getpixel((10, 10)) == (0, 0, 0, 255)
    assert image.getpixel((10, image.height - 10)) == (255, 0, 0, 255)
    assert image.getpixel((image.width - 10, image.height - 10)) == (0, 0, 0, 255)
    assert len(views.viewport.masks) == 2
    assert doc._state.nodes[leaf].mask is initial and initial == mask.tobytes()


@pytest.mark.parametrize("new_layer", [False, True])
def test_desktop_updates_reuse_one_layer_trace_through_tab_switches(monkeypatch, new_layer):
    monkeypatch.setattr(playback, "SIDE", 187)
    doc = scene()
    session = Session(doc)
    session.display()
    views = session.views
    key = doc.layer("新画层") if new_layer else doc._state.roots[0]
    original = views.tracks.get(key)
    earlier = original.store() if original is not None else None
    records = []
    for i, action in enumerate(("stroke", "erase", "stroke", "stroke", "erase")):
        args = {"path": [(121 + i, 82), (150, 103 - i)], "size": 14.3}
        if action == "stroke":
            args.update(brush="wet_oil", color="#833041cc", seed=12 + i)
        session.edit(
            {"kind": action, "label": "修改", "layer": key, "base": doc.version, "args": args}
        )
        node = doc._state.nodes[key]
        surface = doc._renderer.cache[key][1]
        data = surface.overview((0, 0, *doc.size), views.size, True)
        records.append((doc._state, node.count, data))
    assert 0 < views.edit_bytes < 64000 and views.used <= playback.MAX_TRACK_BYTES
    assert len(views.edits[key].patches) == 5
    if original is not None:
        assert original.store() == earlier
    session.release_display()
    for i in (3, 1, 4, 0, 2):
        state, count, expected = records[i]
        views.render(state, head=doc._state)
        track = views.viewport.tracks[key]
        assert track is views.edits[key]
        assert track.frame(count, 64).read((0, 0, *views.size), False, False) == expected
    assert not views.variants and views.viewport.fallback is None
    assert views.used == sum(views.costs.values()) + views.edit_bytes
    # Undo and branch. Equal length must not reuse the abandoned brush mark.
    doc.undo()
    session.edit(
        {
            "kind": "stroke",
            "label": "分歧",
            "layer": key,
            "base": doc.version,
            "args": {"path": [(180, 65)], "size": 28, "color": "red"},
        }
    )
    branch = doc._state
    views.render(branch)
    assert views.viewport.tracks[key] is not views.edits[key]
    views.render(records[-1][0])
    assert views.viewport.tracks[key] is views.edits[key]


def test_append_history_builds_one_variant_for_longest_matching_run():
    doc = scene()
    session = Session(doc)
    session.display()
    views = session.views
    key = doc._state.roots[0]
    for i in range(12):
        doc.stroke([(94 + 2 * i, 35)], "#da4736", 18, layer=key)
    timeline = playback.Timeline(doc)
    for offset in (11, 4, 8, 1):
        _, partial = views.frame(timeline, timeline.count - offset)
        _, exact = timeline.frame(timeline.count - offset)
        assert np.abs(np.asarray(partial).astype("i2") - np.asarray(exact)).mean() < 0.2
    assert len(views.variants[key]) == 1
    assert views.viewport.fallback.stats["operations"] == doc._state.nodes[key].count
    views.release()
    assert views.used == sum(views.costs.values())


def test_patch_refuses_incompatible_dimensions_or_excess_bytes():
    view = _native.ViewTrack((401, 308), (277, 101))
    full = (0, 0, 401, 308)
    with pytest.raises(ValueError, match="dimensions"):
        view.patch(_native.Surface(402, 308, 64), full, 10000)
    raw = _native.Surface(401, 308, 64)
    assert view.patch(raw, full, 10000) is None
    assert view.patch(raw, (7, 11, 2, 1), 10000) is None


def test_cold_scaled_seek_uses_view_coordinates_for_far_edge_strokes():
    doc = Canvas(2304, 128)
    doc.fill("red")
    doc.layer("right")
    doc.strokes([[(2, 2), (4, 2)]] * 1024, "red", 1)
    doc.stroke([(2176, 64)], "blue", 48)
    doc.stroke([(2176, 64)], "red", 48)
    session = Session(doc)
    session.display()
    views = session.views
    assert views.size == (1152, 64)
    timeline = playback.Timeline(doc)
    for offset, color in ((1, (0, 0, 255)), (2, (255, 0, 0)), (1, (0, 0, 255))):
        _, image = views.frame(timeline, timeline.count - offset)
        assert image.size == views.size
        assert image.getpixel((1088, 32))[:3] == color
    assert views.viewport.used is not None


def test_overflow_uses_native_layer_only_and_keeps_other_tracks(monkeypatch):
    doc = scene()
    old = doc._state.roots[0]
    session = Session(doc)
    session.display()
    views = session.views
    # Force one missing trace as if a single heavy layer exceeded the byte cap.
    views.used -= views.costs.pop(old)
    del views.tracks[old]
    monkeypatch.setattr(playback, "MAX_TRACK_BYTES", views.used)
    timeline = playback.Timeline(doc)
    for step in (890, 1011, 676):
        _, seen = views.frame(timeline, step)
        _, correct = timeline.frame(step)
        diff = np.abs(np.asarray(seen).astype("i2") - np.asarray(correct))
        assert diff.mean() < 0.2
    assert views.viewport.fallback.stats["operations"] == doc._state.nodes[old].count
    assert views.viewport.fallback.stats["full"] == 1


def test_trace_budget_exhausted_during_a_layer_preserves_native_pixels(monkeypatch):
    doc = scene()
    exact = doc.read()
    doc.clear_cache()
    monkeypatch.setattr(playback, "MAX_TRACK_BYTES", 16)
    session = Session(doc)
    np.testing.assert_array_equal(np.asarray(session.display()["image"]), exact)
    assert session.views is None
