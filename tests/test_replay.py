"""Metamorphic tests for the page cache, clipping, revision graph and cold playback."""

import numpy as np
import pytest
from impasto import Canvas


@pytest.mark.parametrize("seed,parallel", [(911, False), (2087, True), (5719, True)])
def test_incremental_playback_matches_full_after_every_action(seed, parallel, tmp_path):
    rng = np.random.default_rng(seed)
    c = Canvas(191, 145, tile_size=32, parallel=parallel, cache_mb=16)
    c.gradient((0, 0), (191, 145), "#407092", "#ffd582")
    base = c.active
    layer = c.layer("marks", opacity=0.93)
    with c.batch("initial") as fields:
        c.strokes(
            rng.uniform((-8, -5), (201, 150), (282, 2, 2)), sizes=3, colors="teal", opacity=0.61
        )
    c.stroke([(32, 68), (144, 113)], "coral", 14, brush="dry")
    clip = c.layer("wash", mode="screen", clip=True)
    c.fill("#284353bf")
    c.activate(layer)
    mask = rng.integers(0, 256, (145, 191), dtype="u1")

    def check():
        hot = c.read(linear=True)
        x, y = map(int, rng.integers((191, 145)))
        sampled = c.sample(x, y)
        c.clear_cache()
        cold = c.read(linear=True)
        np.testing.assert_array_equal(hot, cold)
        assert c.sample(x, y) == sampled

    check()
    for step in range(64):
        action = step % 11
        ids = [o["id"] for o in c.operations(layer) if o["kind"] == "stroke"]
        selected = [ids[i] for i in rng.integers(len(ids), size=3)]
        if action == 0:
            c.transform(selected[0], translate=rng.uniform(-50, 50, 2))
        elif action == 1:
            c.update(selected, color="#e8475088", size=6.2, brush="scatter", seed=3)
        elif action == 2:
            with c.selection(mask):
                c.stroke(rng.uniform(10, 100, (3, 2)), "gold", 8, brush="ink")
        elif action == 3:
            c.delete(selected[0])
        elif action == 4:
            c.configure(clip, mask=mask if step % 2 else None, visible=step % 3 != 0)
        elif action == 5:
            c.undo()
            check()
            c.redo()
        elif action == 6:
            with c.batch("reload", replace=fields.id, overwrite=True, base=c.version):
                c.strokes(rng.uniform((0, 0), (191, 145), (139, 1, 2)), colors="tan", sizes=6)
                c.snapshot()
                c.stroke([(90, 33)], "pink", 23)
        elif action == 7:
            s = c.summary()
            with pytest.raises(RuntimeError), c.edit():
                c.fill("gray")
                c.read()
                raise RuntimeError("abort")
            assert s == c.summary()
        elif action == 8:
            c.snapshot(without=selected)
        elif action == 9:
            c.configure(base, visible=step % 2 == 0)
        else:
            file = tmp_path / "replay.impasto"
            c.save(file)
            c = Canvas.open(file, parallel=parallel)
        check()
    c.save(tmp_path / "replay.impasto")
    d = Canvas.open(tmp_path / "replay.impasto", cache_mb=0)
    np.testing.assert_array_equal(c.read(linear=True), d.read(linear=True))
    assert d.render_stats()["cached_bytes"] == 0


def test_no_composite_reuse_after_uncommitted_edits_or_exception():
    c = Canvas(32, 32)
    c.fill("red")
    c.layer("sky")
    committed = c.snapshot()
    c.snapshot()
    assert c.render_stats()["composite_hits"] == 1
    with pytest.raises(ArithmeticError), c.edit():
        c.fill("lime")
        assert c.sample(4, 4) == (0, 255, 0, 255)
        c.snapshot()
        c.fill("blue")
        assert c.sample(4, 4) == (0, 0, 255, 255)
        raise ArithmeticError
    assert c.sample(4, 4) == committed.sample(4, 4)
