"""Compare masked native replay with the independent full-surface restriction path."""

import numpy as np
import pytest
from impasto import Brush, Canvas, _native
from impasto._native import Surface
from impasto.model import stroke_op
from impasto.render import Renderer


@pytest.mark.parametrize("preset", ["pencil", "loaded_oil", "wash", "wet_push", "eraser"])
@pytest.mark.parametrize("tile,mask", [(32, True), (128, False)])
@pytest.mark.parametrize("paths", [32, 120])
def test_parallel_batches_match_serial_and_count_crossings_once(preset, tile, mask, paths):
    w, h = 353, 308
    box = (0, 0, w, h)
    rng = np.random.default_rng(512)
    selection = rng.integers(0, 256, (h, w), dtype="u1").tobytes() if mask else None
    brush = Brush.preset(preset)
    records = b"".join(
        stroke_op(
            [(x, y), (x + 18, y - 9), (x + 45, y + 33)] if i % 19 else [(-8, -4), (380, 330)],
            brush=brush,
            size=6 + i % 12,
            color_value=(i, 101, 190, 80 + i),
            seed=i,
        ).data
        for i, (x, y) in enumerate(rng.integers((-60, -30), (w, h), (paths, 2)))
    )
    source = Surface(w, h, tile)
    source.ramp((0, 0), (w, h), (91, 17, 24, 199), (42, 77, 32, 121), False, False)
    source.set_clip((17, 15, 323, 298))

    def render(parallel):
        dest = source.fork()
        count = dest.paint(
            brush.settings(), records, brush.tip, True, brush.texture, selection, parallel
        )
        return count, dest.read(box, True, False)

    assert len(records) >= 1024 and (len(records) < 8192) == (paths == 32)
    assert render(True) == render(False)


@pytest.mark.parametrize("trace,paths", [(False, 16), (True, 1), (True, 16)])
def test_truncated_tail_preserves_the_same_complete_strokes_and_replay(trace, paths):
    # The streaming parser cannot withdraw a prefix already submitted in
    # an earlier batch. A different parallel threshold must not change it.
    size = (191, 131)
    brush = Brush.preset("round", wet=0)
    records = b"".join(
        stroke_op(
            [(10, 10 + i), (135, 93 - i)],
            brush=brush,
            size=12,
            color_value=(205, 53, i, 150),
            seed=i,
        ).data
        for i in range(paths)
    )

    def render(parallel):
        layer = Surface(*size, 32)
        track = _native.ViewTrack(size, (64, 40)) if trace else None
        with pytest.raises(ValueError, match="short stroke header"):
            layer.paint(
                brush.settings(),
                records + b"!",
                brush.tip,
                False,
                brush.texture,
                None,
                parallel,
                track,
            )
        assert layer.tile_count()
        return layer.read((0, 0, *size), True, False), track.store() if trace else None

    assert render(False) == render(True)


@pytest.mark.parametrize("size", [1.75, 23.0])
def test_band_boundaries_keep_phase_and_order_past_a_single_long_stroke(size):
    w, h = 347, 256
    brush = Brush.preset(
        "flat", wet=0, taper=0.11, pressure_size=0.9, jitter=0.3, scatter=1.2, tips=2
    )
    strokes = []
    for i in range(35):
        # One outlier between two splittable groups. The long segment
        # starts outside the page, but the tip can still paint this band.
        start = -7000 if i == 17 else -50
        points = [(i * 8, start, 0.3), (108, 112, 1), (330 - i, 318, 0.7)]
        strokes.append(
            stroke_op(
                points, brush=brush, size=size, color_value=(125, 4 * i, 100, 145), seed=i
            ).data
        )
    actual = Surface(w, h, 32)
    target = actual.fork()
    args = (brush.tip, False, brush.texture, None)
    serial = sum(target.paint(brush.settings(), op, *args, False) for op in strokes)
    count = actual.paint(brush.settings(), b"".join(strokes), *args, True)
    assert count == serial
    full = (0, 0, w, h)
    assert actual.read(full, True, False) == target.read(full, True, False)


@pytest.mark.parametrize("wet", [False, True])
@pytest.mark.parametrize("clip", [None, (6, 70, 349, 269)])
def test_variable_brush_packets_agree_with_one_path_at_a_time(wet, clip):
    w, h = 353, 308
    box = (0, 0, w, h)
    source = Surface(w, h, 32)
    source.ramp((0, 0), (w, h), (91, 17, 24, 199), (42, 77, 32, 121), False, False)
    if clip:
        source.set_clip(clip)
    serial = source.fork()
    packets = []
    count = 0
    for i in range(64):
        brush = Brush.preset(
            "wet_push" if wet and i == 19 else ("loaded_oil", "wash", "eraser")[i % 3],
            wet=0.6 if wet and i == 19 else 0.0,
            opacity=i / 64,
        )
        data = stroke_op(
            [(i * 7, -5), (275, 205), (40 + i, 320)],
            brush=brush,
            size=6 + i % 13,
            color_value=(i, 101, 190, 80 + i),
            seed=i,
        ).data
        packet = (brush.settings(), data, brush.tip, i % 5 == 0, brush.texture)
        count += serial.paint(*packet, None, False)
        packets.append(packet)
    assert source.paint_series(packets) == count
    assert source.read(box, True, False) == serial.read(box, True, False)


@pytest.mark.parametrize("tile", [32, 128])
def test_wet_runs_rejoin_in_order_across_schedule_boundaries(tile):
    """Independent corners merge, disperse and cross the internal work queue."""
    w, h = 421, 295
    box = (0, 0, w, h)
    source = Surface(w, h, tile)
    source.ramp((0, 0), (w, h), (9, 184, 49, 201), (57, 19, 40, 112), False, False)
    serial = source.fork()
    corners = [(7, 12), (398, 17), (404, 273), (8, 289)]
    rng = np.random.default_rng(361)
    ops = []
    total = 0
    # Several paths per packet, with long runs of dry paint on both sides
    # of a wet batch. Some strokes have no visible footprint.
    for i in range(192):
        wet = 32 <= i < 160
        brush = Brush.preset(
            "wet_push" if i % 5 == 1 else "loaded_oil",
            wet=0.74 if wet else 0,
            scatter=0.4,
            opacity=(i % 9 + 1) / 10,
        )
        for j in range(4):
            k = i * 4 + j
            x, y = corners[(k // 3) % 4]
            if k % 47 == 0:
                points = [(-52, -46), (-43, -44)]
            elif k % 31 == 0 or k in (255, 256, 257):
                points = [(x, y), (207, 155), (w - x, h - y)]
            else:
                points = rng.integers(-14, 26, size=(3, 2)) + (x, y)
            op = stroke_op(
                points,
                brush=brush,
                size=4 + k % 13,
                color_value=(k % 255, 91, 254 - k % 214, 192),
                seed=k,
                lock=i % 7 == 0,
            )
            total += serial.paint(
                brush.settings(), op.data, brush.tip, op.lock, brush.texture, None, False
            )
            ops.append(op)
    # Exercise the SDK's native boundary too. These 192 packets fit a new
    # engine in one call. Older modules can take at most 64 packets per call.
    renderer = Renderer(w, h, tile)
    renderer._paint_run(source, ops, box)
    limit = getattr(_native, "SERIES_LIMIT", 64)
    assert renderer.stats["paint_calls"] == (192 + limit - 1) // limit
    assert renderer.stats["dabs"] == total
    assert source.read(box, True, False) == serial.read(box, True, False)


@pytest.mark.parametrize("tile", [32, 128])
@pytest.mark.parametrize("preset", ["loaded_oil", "wash", "pencil", "wet_push", "eraser"])
def test_repeated_feather_per_mark_matches_fork_and_restrict(preset, tile):
    size = (466, 395)
    box = (0, 0, *size)
    rng = np.random.default_rng(4)
    mask = rng.integers(0, 256, size[::-1], dtype="u1").tobytes()
    brush = Brush.preset(preset)
    paths = [
        [(84, 50), (128, 124), (129, 132)],
        [(148, 148), (117, 116)],
        [(-48, -123), (476, 424)],
        [(130, 130), (110, 101)],
        [(0, 0), (0, 15)],
    ]
    data = [
        stroke_op(path, brush=brush, color_value=(130, 67, 232, 230), size=35, seed=i).data
        for i, path in enumerate(paths)
    ]
    expected = Surface(*size, tile)
    expected.ramp((0, 0), size, (132, 200, 82, 255), (77, 150, 255, 100), False, False)
    expected.set_clip((2, 3, 416, 289))
    actual = expected.fork()
    kwargs = {
        "settings": brush.settings(),
        "tip": brush.tip,
        "lock": False,
        "texture": brush.texture,
    }
    for chunk in data:
        old = expected.fork()
        expected.paint(records=chunk, **kwargs)
        expected.restrict(old, mask, False)
    actual.paint(records=b"".join(data), selection=mask, **kwargs)
    assert actual.read(box, True, False) == expected.read(box, True, False)
    with pytest.raises(ValueError, match="selection"):
        actual.paint(records=data[0], selection=b"x", **kwargs)


def test_mask_identity_grouping_and_reload(tmp_path):
    c = Canvas(180, 120)
    paths = np.array([[(50, 50), (151, 81)]] * 12)
    for x in (0, 90):
        with c.selection((x, 0, x + 90, 120)):
            c.strokes(paths, "navy" if x == 0 else "salmon", 18, brush="wash")
    original = c.read(linear=True)
    assert c.render_stats()["paint_calls"] == 2
    c.save(tmp_path / "doc.impasto")
    loaded = Canvas.open(tmp_path / "doc.impasto")
    np.testing.assert_array_equal(loaded.read(linear=True), original)
    assert loaded.render_stats()["paint_calls"] == 2


@pytest.mark.parametrize("preset", ["round", "wash"])
@pytest.mark.parametrize("path,diameter", [([(32, 32), (216, 216)], 10), ([(113, 113, 0)], 90)])
def test_selection_does_not_allocate_empty_tiles(preset, path, diameter):
    brush = Brush.preset(preset)
    record = stroke_op(
        path, brush=brush, color_value=(140, 82, 31, 255), size=diameter, seed=0
    ).data

    def draw(mask):
        s = Surface(512, 512, 32)
        s.paint(brush.settings(), record, brush.tip, False, brush.texture, mask)
        return s.tile_count()

    tiles = draw(None)
    assert draw(bytes([128]) * (512 * 512)) == tiles
    assert tiles == 0 if diameter == 90 else 0 < tiles < 32
