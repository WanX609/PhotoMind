import json
import sqlite3
import subprocess
import sys

import numpy as np
import pytest
from impasto import Brush, Canvas, ConflictError, storage
from impasto.brush import preset_names


def test_cold_brush_pages_keep_shared_ink_editable_and_exact(tmp_path, monkeypatch):
    from impasto.render import items

    path = tmp_path / "cold.photomind"
    source = Canvas(192, 96)
    with source.edit():
        ids = [
            source.stroke(
                [(1 + i % 180, 30), (i % 185, 50)],
                "#376ac7cc",
                9,
                brush="wet_oil",
                angle=-0.0 if i % 2 else 0.0,
                opacity=(i + 1) / 402,
                seed=i,
            )
            for i in range(400)
        ]
    source.save(path)
    reads = []
    packed = storage._packed

    def lookup(db, key, kind):
        if kind == "brush":
            reads.append(key)
        return packed(db, key, kind)

    monkeypatch.setattr(storage, "_packed", lookup)
    loaded = Canvas.open(path)
    marks = list(items(loaded._state.nodes[loaded.active].blocks))
    assert len(reads) < storage.PAGE_SIZE
    assert len({id(m.recipe) for m in marks}) == 2
    assert loaded.read(linear=True).tobytes() == source.read(linear=True).tobytes()
    assert all(m.paint._full is None for m in marks)
    for i in (0, 1, 128, 399):
        wanted = source.inspect(ids[i])["brush"]
        assert marks[i].paint == wanted and wanted == marks[i].paint
        assert hash(marks[i].paint) == hash(wanted)
        assert loaded.inspect(ids[i])["brush"].pack() == wanted.pack()
    loaded.update(ids[0], opacity=0.82)
    assert loaded.inspect(ids[0])["brush"].opacity == 0.82
    assert loaded.inspect(ids[2])["brush"].opacity == 3 / 402
    for policy in ("strict", "compact"):
        out = tmp_path / f"{policy}.photomind"
        loaded.export(out, policy=policy)
        doc = Canvas.open(out)
        assert doc.read(linear=True).tobytes() == loaded.read(linear=True).tobytes()
        doc.undo()
        assert doc.read(linear=True).tobytes() == source.read(linear=True).tobytes()


def test_first_publication_reuses_known_recipes_without_probing_empty_tables(tmp_path, monkeypatch):
    c = Canvas(72, 36)
    with c.edit():
        marks = [
            c.stroke([(2, 4), (65, 17)], "#5d92c1", 6, brush="oil", opacity=(i + 1) / 276, seed=i)
            for i in range(260)
        ]
    path = tmp_path / "first.photomind"
    c.save(path)
    opened = Canvas.open(path)
    sql = []
    initialize = storage._initialize

    def trace(db, version):
        initialize(db, version)
        db.set_trace_callback(lambda s: sql.append(s) if s.startswith("SELECT") else None)

    monkeypatch.setattr(storage, "_initialize", trace)
    calls = []
    recipe_key = Brush._recipe_key

    def key(brush):
        calls.append(brush)
        return recipe_key(brush)

    monkeypatch.setattr(Brush, "_recipe_key", key)
    target = tmp_path / "small.photomind"
    opened.export(target, policy="compact")
    assert not [s for s in sql if "FROM objects" in s]
    assert len(calls) <= 1
    d = Canvas.open(target)
    with sqlite3.connect(target) as db:
        assert db.execute("SELECT count(*) FROM objects WHERE kind='brush'").fetchone() == (1,)
    for mark in marks:
        assert d.inspect(mark)["brush"].pack() == c.inspect(mark)["brush"].pack()
    d.update(marks[0], opacity=0.77)
    d.save(target)
    reopened = Canvas.open(target)
    assert reopened.inspect(marks[0])["brush"].opacity == 0.77
    assert reopened.undo() == c.version


def test_small_tip_variants_share_only_validated_recipes(tmp_path):
    from impasto.render import items

    path = tmp_path / "tips.photomind"
    doc = Canvas(128, 96)
    tip = np.arange(256, dtype="u1").reshape(16, 16)
    one = Brush.from_tip(tip).with_texture(255 - tip)
    two = Brush.from_tip(255 - tip).with_texture(tip)
    with doc.edit():
        for i in range(64):
            doc.stroke(
                [(13 + i, 21), (112 - i, 72)],
                "orange",
                17,
                brush=one if i % 2 else two,
                opacity=(i + 1) / 66,
            )
    doc.save(path)
    # A small cache that overflows between brushes must still resolve all
    # remaining pages in this read without publishing a partial graph.
    for budget in [0, 1600, 8 * 1024**2]:
        cache = storage.ReadCache(budget=budget)
        loaded = Canvas.open(path, _resident=cache)
        assert bool(cache.objects) == (budget > 1600)
        marks = list(items(loaded._state.nodes[loaded.active].blocks))
        assert len({id(mark.recipe) for mark in marks}) == 2
        assert marks[0].recipe == two and marks[1].recipe == one
        assert loaded.read(linear=True).tobytes() == doc.read(linear=True).tobytes()
        assert all(mark.paint._full is None for mark in marks)


def test_shared_recipe_preserves_underflow_sign_even_after_eviction():
    from impasto.brush import _BrushReader

    read = _BrushReader()
    for i in range(32):
        raw = Brush(angle=0.0, opacity=(i + 1) / 33)._pack_project()
        value = b"-1e-400" if i % 2 else b"0.0"
        raw = raw.replace(b'"opacity":', b'"angle":' + value + b',"opacity":')
        assert read(raw).expand().pack() == Brush.unpack(raw).pack()
    for angle in range(1, 132):
        read(Brush(angle=angle, opacity=0.7)._pack_project())
    assert read(raw).expand().pack() == Brush.unpack(raw).pack()


def test_shared_recipe_does_not_hide_invalid_brush_types():
    from impasto.brush import _BrushReader

    decode = _BrushReader()
    valid = json.loads(Brush(opacity=0.5, follow=True, tips=1).pack())
    decode(json.dumps(valid).encode())
    for key, value in [("follow", 1), ("tips", 1.0), ("tips", True), ("opacity", 1.5)]:
        record = {**valid, "settings": {**valid["settings"], key: value}}
        with pytest.raises((TypeError, ValueError)):
            decode(json.dumps(record).encode())


@pytest.mark.parametrize("sparse", [False, True])
@pytest.mark.parametrize("side", [8, 96])
def test_promoted_brush_decodes_exactly_one_scalar_and_checks_the_whole_envelope(sparse, side):
    from impasto.brush import _BrushReader, _Variant

    read = _BrushReader()
    tip = np.arange(side * side, dtype="u1").reshape(side, side)
    base = Brush.from_tip(tip, angle=-0.0, follow=True).with_texture(255 - tip)
    encode = Brush._pack_project if sparse else Brush.pack
    slow = read.decode
    records = []

    def track(text):
        records.append(text)
        return slow(text)

    read.decode = track

    def check(data):
        brush = read(data)
        if isinstance(brush, _Variant):
            brush = brush.expand()
        assert brush.pack() == Brush.unpack(data).pack()

    for i in range(1, 24):
        check(encode(base.with_settings(opacity=i / 24)))
    assert 0 < len(records) < 20
    records.clear()
    original = encode(base.with_settings(opacity=0.5))

    def replace(number):
        return original.replace(b'"opacity":0.5', b'"opacity":' + number)

    for scalar in (b"0.33", b"1e-15", b" 0.73 ", b"0.5000000000000001"):
        check(replace(scalar))
    assert not records

    # An additional field fits between the same two fragments. Do not
    # silently lose it or reuse the wrong float's sign or mask.
    for data in (
        replace(b'0.4,"angle":1.0'),
        replace(b'0.4,"opacity":0.6'),
        replace(b"-0.0"),
        replace(b"1.0"),
        replace(b"0.5000000000000000000000000000000001"),
        encode(base.with_settings(opacity=0.5, angle=0.0)),
        encode(base.with_settings(opacity=0.5, texture=tip.tobytes())),
        json.dumps(json.loads(original), indent=2).encode(),
    ):
        check(data)
    for bad in (
        replace(b"0.2.3"),
        replace(b'0.2,"unknown":1'),
        replace(b"01.5"),
        replace(b"NaN"),
        replace(b"1.2"),
        replace(b"\xff"),
        original.replace(b'"version":2', b'"version":0'),
        original.replace(b'"tip":"', b'"tip":"!'),
    ):
        with pytest.raises((TypeError, ValueError)):
            read(bad)


def test_large_recipes_are_bounded_and_never_displace_the_small_working_set():
    from impasto.brush import _BrushReader, _Variant

    read = _BrushReader()
    small = [Brush(angle=i, opacity=0.7)._pack_project() for i in range(128)]
    for _ in range(12):
        for data in small:
            read(data)
    assert read.large is None
    for i in range(9):
        tip = np.full((128, 64), i + 1, dtype="u1")
        brush = Brush.from_tip(tip)
        for j in range(1, 15):
            standalone = brush.with_settings(opacity=j / 15)
            variant = read(standalone._pack_project())
            assert isinstance(variant, _Variant)
            assert variant.expand().pack() == standalone.pack()
    assert len(read.large.templates) == read.large.recipe.cache_info().currsize == 4
    # A valid record beyond both tiers keeps the ordinary decoding path.
    large = Brush.from_tip(np.ones((256, 256), dtype="u1"), opacity=0.3)
    assert read(large._pack_project()).pack() == large.pack()
    read.decode = lambda text: pytest.fail("an ordinary recipe was evicted")
    for data in small:
        assert read(data)._pack_project() == data


def test_cold_prefetch_falls_back_and_validates_first_read(tmp_path):
    path = tmp_path / "scattered.photomind"
    doc = Canvas(64, 48)
    with doc.edit():
        for i in range(300):
            doc.stroke([(i % 64, i % 48)], "red", 2, opacity=(i + 1) / 301)
    doc.save(path)
    # Physical order has no effect on content addressing. Place unreachable
    # records before the graph and reverse all reachable rows.
    with sqlite3.connect(path) as db:
        records = db.execute("SELECT * FROM objects ORDER BY rowid DESC").fetchall()
        db.execute("DELETE FROM objects")
        db.executemany(
            "INSERT INTO objects VALUES (?, 'brush', ?)",
            [(f"{i:064x}", b"unused") for i in range(160)],
        )
        db.executemany("INSERT INTO objects VALUES (?,?,?)", records)
    assert Canvas.open(path).read().tobytes() == doc.read().tobytes()
    with sqlite3.connect(path) as db:
        db.execute("DELETE FROM objects WHERE data=?", (b"unused",))
        db.execute(
            "UPDATE objects SET data=? WHERE digest=(SELECT digest FROM objects WHERE kind='brush' ORDER BY rowid LIMIT 1)",
            (b"damaged",),
        )
    with pytest.raises((ValueError, storage.zlib.error)):
        Canvas.open(path)


def test_v1_brush_defaults_and_portable_encoding():
    # A v1 reader must restore the exact settings even from an empty override.
    assert json.loads(Brush().pack())["settings"] == {
        "shape": "round",
        "mode": "normal",
        "flow": 1,
        "opacity": 1,
        "hardness": 1,
        "spacing": 0.12,
        "aspect": 1,
        "angle": 0,
        "follow": False,
        "pressure_size": 1,
        "pressure_flow": 0,
        "pressure_gamma": 1,
        "velocity": 0,
        "tilt": 0,
        "taper": 0,
        "scatter": 0,
        "jitter": 0,
        "grain": 0,
        "bristles": 32,
        "tips": 1,
        "wet": 0,
        "pickup": 0.3,
        "depletion": 0,
        "variation": 0,
        "tip_width": 0,
        "tip_height": 0,
    }
    assert json.loads(Brush()._pack_project())["settings"] == {}
    for name in preset_names():
        brush = Brush.preset(name, opacity=0.12345678912345678, angle=-0.0)
        assert Brush.unpack(brush._pack_project()).pack() == brush.pack()


def test_old_and_new_brush_records_share_masks_but_keep_exact_variants(tmp_path, monkeypatch):
    path = tmp_path / "mixed.photomind"
    doc = Canvas(48, 36)
    tip = np.arange(256, dtype="u1").reshape(16, 16)
    ink = Brush.from_tip(tip, secondary="#334455").with_texture(255 - tip)
    with monkeypatch.context() as legacy:
        legacy.setattr(Brush, "_pack_project", Brush.pack)
        a = doc.stroke([(2, 5), (22, 20)], "coral", 6, brush=ink)
        doc.save(path)
    b = doc.stroke([(20, 30)], "cyan", 9, brush=ink, opacity=0.4567890123456789)
    doc.save(path)
    with sqlite3.connect(path) as db:
        records = [
            storage._read_blob(db, key, "brush")
            for (key,) in db.execute("SELECT digest FROM objects WHERE kind='brush'")
        ]
    assert ink.pack() in records
    assert doc.inspect(b)["brush"]._pack_project() in records
    loaded = Canvas.open(path)
    first, second = [loaded.inspect(key)["brush"] for key in (a, b)]
    assert first.tip is second.tip and first.texture is second.texture
    assert first.tip != first.texture
    assert first == ink and second.pack() == doc.inspect(b)["brush"].pack()
    np.testing.assert_array_equal(doc.read(linear=True), loaded.read(linear=True))
    other = tmp_path / "copy.photomind"
    loaded.save(other)
    copy = Canvas.open(other)
    assert copy.undo() == doc.undo()
    np.testing.assert_array_equal(doc.read(), copy.read())
    assert copy.redo() == doc.redo()
    assert copy.inspect(a) == doc.inspect(a) and copy.inspect(b) == doc.inspect(b)


def test_compact_copy_deduplicates_recipes_and_preserves_editable_history(tmp_path):
    from impasto.bridge import Workspace
    from impasto.render import pages

    original, copy, back = (tmp_path / f"{name}.photomind" for name in ("old", "compact", "back"))
    doc = Canvas(176, 90)
    tip = np.random.default_rng(27).integers(0, 256, (32, 64), dtype="u1")
    brush = Brush.from_tip(tip, secondary="#963b33").with_texture(255 - tip, strength=0.2)
    with doc.edit("wash"):
        marks = [
            doc.stroke(
                [(i * 2, 42), (130, i)],
                "#cca768d1",
                9,
                brush=brush.with_settings(opacity=i / 81, angle=-0.0 if i % 2 else 0.0),
            )
            for i in range(1, 81)
        ]
    doc.name_version(doc.version, "base")
    doc.tag("ink", marks[:6])
    doc.update(marks[3], color="blue")
    newer = doc.version
    doc.undo()
    doc.save(original)
    source = original.read_bytes()
    old_keys = [
        (p.digest, p.packed_hash, p.resources) for p in pages(doc._state.nodes[doc.active].blocks)
    ]
    generation = doc._live_generation
    assert doc.export(copy, policy="compact")["project_format"] == 2
    assert (doc._live_path, doc._live_generation) == (original, generation)
    assert doc._file_versions.keys() == {original}
    assert old_keys == [
        (p.digest, p.packed_hash, p.resources) for p in pages(doc._state.nodes[doc.active].blocks)
    ]
    assert copy.stat().st_size < original.stat().st_size // 2
    with sqlite3.connect(copy) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (2,)
        assert db.execute("SELECT COUNT(*) FROM objects WHERE kind='brush'").fetchone() == (2,)
    ws = Workspace(tmp_path, resident=True)
    assert ws.info(copy.name, recent=8, tags=True) == ws.info(original.name, recent=8, tags=True)
    for _ in range(2):
        loaded = ws.open(copy.name)
        assert loaded.summary() == doc.summary()
        assert loaded.history() == doc.history()
        for key in marks:
            assert loaded.inspect(key)["brush"].pack() == doc.inspect(key)["brush"].pack()
        for revision in doc._history:
            assert list(loaded.stroke_times(revision)) == list(doc.stroke_times(revision))
            np.testing.assert_array_equal(
                loaded.read(revision=revision, linear=True),
                doc.read(revision=revision, linear=True),
            )
    assert loaded.redo() == newer
    loaded.update(marks[-1], color="cyan")
    loaded.save()
    edited = Canvas.open(copy)
    assert edited.export(back)["project_format"] == 1
    assert edited.history() == Canvas.open(back).history()
    np.testing.assert_array_equal(loaded.read(linear=True), Canvas.open(back).read(linear=True))
    with sqlite3.connect(copy) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (2,)
        db.execute("DELETE FROM objects WHERE kind='brush'")
    with pytest.raises(ValueError, match="missing brush"):
        ws.open(copy.name)
    assert original.read_bytes() == source
    doc.update(marks[0], color="black")
    doc.save()
    assert Canvas.open(original).version == doc.version


def test_project_copy_requires_new_file_and_explicit_format(tmp_path):
    source = tmp_path / "a.photomind"
    target = tmp_path / "b.photomind"
    doc = Canvas(18, 15)
    doc.stroke([(5, 4)], "red", 4, opacity=0.42)
    doc.save(source)
    for options in (
        {"layer": doc.active},
        {"output_size": (42, 10)},
        {"policy": "merge"},
        {"revision": "stale"},
        {"duration": 3},
        {"quality": 32},
    ):
        with pytest.raises(ValueError):
            doc.export(target, **options)
    assert not target.exists()
    with pytest.raises(ValueError, match="replace"):
        doc.export(source, policy="compact")
    doc.export(target, policy="compact")
    with pytest.raises(FileExistsError):
        doc.export(target, overwrite=True)
    with sqlite3.connect(target) as db:
        db.execute("PRAGMA user_version=1")
    with pytest.raises(ValueError, match="inconsistent project format"):
        Canvas.open(target)


@pytest.mark.parametrize("key", [[], ["key", 0], ["key", 1.1], ["key", True], [3, 0.1]])
def test_invalid_brush_variants_are_rejected(key):
    with pytest.raises(ValueError, match="invalid brush variant"):
        storage._Reader(None, (1, 1), compact=True).read_brush(key)
    with pytest.raises(ValueError, match="invalid brush variant"):
        storage._Reader(None, (1, 1)).read_brush(["key", 0.1])


@pytest.mark.parametrize("marks", [1, 540])
def test_resident_reopen_after_save_as_rebinds_only_changed_page_dependencies(tmp_path, marks):
    source, normal = tmp_path / "compact.photomind", tmp_path / "copy.photomind"
    doc = Canvas(48, 32)
    with doc.edit():
        ids = [
            doc.stroke([(i % 48, i % 32)], "#397ac4", 4, opacity=0.42, angle=i / 1000, seed=i)
            for i in range(marks)
        ]
    before = doc.version
    doc.update(ids[-1], color="red")
    doc.export(source, policy="compact")
    cache = storage.ReadCache()
    loaded = Canvas.open(source, _resident=cache)
    original = source.read_bytes()
    # Ordinary Save As re-encodes variant references as independent v1 brushes.
    loaded.save(normal)
    assert source.read_bytes() == original
    assert cache.objects
    for path, resident in ((source, cache), (source, cache), (normal, None)):
        copy = Canvas.open(path, _resident=resident)
        assert copy.inspect(ids[0])["brush"].pack() == doc.inspect(ids[0])["brush"].pack()
        np.testing.assert_array_equal(copy.read(linear=True), doc.read(linear=True))
        assert copy.undo() == before
        np.testing.assert_array_equal(
            copy.read(linear=True), doc.read(revision=before, linear=True)
        )
        assert copy.redo() == doc.version
        copy.update(ids[0], opacity=0.5)
        assert copy.inspect(ids[0])["brush"].opacity == 0.5


def test_resident_reopen_after_compact_project_adopts_a_v1_trial(tmp_path):
    path, branch = tmp_path / "compact.photomind", tmp_path / "trial.photomind"
    original = Canvas(32, 16)
    key = original.stroke([(8, 8)], "red", 6, opacity=0.4)
    original.export(path, policy="compact")
    original.update(key, opacity=0.7)
    original.save(branch)
    target = Canvas.open(path)
    cache = storage.ReadCache()
    target.accept(Canvas.open(branch, _resident=cache))
    target.save(path)
    for result in (Canvas.open(path), Canvas.open(branch, _resident=cache)):
        np.testing.assert_array_equal(result.read(linear=True), original.read(linear=True))
        assert result.inspect(key)["brush"].opacity == 0.7


def test_resident_reopen_repairs_legacy_mask_for_each_paper_shape(tmp_path):
    path = tmp_path / "legacy.photomind"
    c = Canvas(24, 16)
    with c.selection((0, 0, 24, 16)):
        c.gradient((0, 0), (12, 8), "blue", "red")
    layer, before = c.active, c.version
    c.resize(16, 24)
    # Model an old project sharing a mask without an explicit paper frame.
    c._state.nodes[layer].blocks = c._history[before].state.nodes[layer].blocks.copy()
    c.save(path)
    cold = Canvas.open(path)
    assert cold.read((20, 3, 23, 7), revision=before).any()
    cache = storage.ReadCache()
    for _ in range(3):
        copy = Canvas.open(path, _resident=cache)
        np.testing.assert_array_equal(copy.read(linear=True), cold.read(linear=True))
        assert copy.undo() == before
        np.testing.assert_array_equal(
            copy.read((20, 3, 23, 7)), cold.read((20, 3, 23, 7), revision=before)
        )


def test_repeated_compact_variants_share_only_within_a_verified_read(tmp_path):
    from impasto.render import items

    path = tmp_path / "opacity.photomind"
    doc = Canvas(48, 32)
    brushes = [Brush(opacity=alpha, angle=angle) for angle in (-0.0, 0.0) for alpha in (0.2, 0.5)]
    with doc.edit():
        for i in range(520):
            doc.stroke([(i % 48, i % 32)], "#385075", 3, brush=brushes[i % 4])
    doc.export(path, policy="compact")
    cache = storage.ReadCache()
    loaded = Canvas.open(path, _resident=cache)
    actual = [op.brush for op in items(loaded._state.nodes[loaded.active].blocks)]
    assert len({id(b) for b in actual}) == 4
    assert [b.pack() for b in actual] == [b.pack() for b in brushes] * 130
    assert loaded.image().tobytes() == doc.image().tobytes()

    # Even when every page is cached, a v1 container cannot reference v2 variants.
    with sqlite3.connect(path) as db:
        _, manifest = storage._metadata(db)
        del manifest["format"]
        data = storage._json(manifest)
        db.execute("PRAGMA user_version=1")
        db.execute(
            "UPDATE current SET manifest=?,digest=?", (data, storage._hash("manifest", data))
        )
    for resident in (cache, None):
        with pytest.raises(ValueError, match="invalid brush variant"):
            Canvas.open(path, _resident=resident)


def test_real_reopen_at_undo_and_restore(tmp_path):
    p = tmp_path / "樹冠.impasto"
    c = Canvas(180, 136)
    c.fill("#b7ccd1")
    g = c.group("Tree")
    layer = c.layer("Leaves", parent=g)
    rng = np.random.default_rng(882)
    path = rng.uniform((0, 0), (160, 132), (3000, 1, 2))
    with c.batch("Crown") as old:
        c.strokes(path, colors="green", sizes=6, brush="scatter", seed=31)
    high = c.stroke([(28, 20)], "yellow", 22)
    c.stroke([(52, 40)], "white", 7)
    a = c.read(linear=True)
    v1 = c.version
    with c.batch("Crown", replace=old.id, request_id="replace") as new:
        c.strokes(path[:2000], colors="#c75a2e", sizes=8)
    b = c.read(linear=True)
    v2 = c.version
    c.undo()
    c.save(p)
    del c
    d = Canvas.open(p)
    assert d.version == v1 and len(d.operations()) == 3002
    assert d.inspect(high)["layer"] == layer
    np.testing.assert_array_equal(a, d.read(linear=True))
    assert d.redo() == v2 and len(d.operations()) == 2002
    np.testing.assert_array_equal(b, d.read(linear=True))
    with d.batch("Crown", replace=old.id, request_id="replace") as retry:
        d.strokes(path[:2000], colors="#c75a2e", sizes=8)
    assert retry.replayed and retry.id == new.id
    d.restore(v1)
    d.save(p)
    e = Canvas.open(p)
    np.testing.assert_array_equal(e.read(linear=True), a)
    np.testing.assert_array_equal(e.read(revision=v2, linear=True), b)
    assert e.undo() == v2
    e.update(high, color="blue")
    assert e.inspect(high)["color"] == (0, 0, 255, 255)


def test_round_trip_assets_and_fresh_process(tmp_path):
    file = tmp_path / "sample.impasto"
    tip = np.arange(64, dtype="u1").reshape(8, 8) * 4
    c = Canvas(192, 100)
    c.gradient((0, 5), (168, 63), "#efdcc7", "#565559")
    c.layer("Sample", mask=np.full((100, 192), 210, "u1"))
    with c.selection((5, 5, 158, 95)):
        k = c.stroke(
            [(10, 10), (80, 30), (150, 70)], "coral", 37, brush=Brush.from_tip(tip), seed=35
        )
        c.stroke([(5, 6), (170, 22)], "brown", 13, brush="oil")
    c.tag("stroke", [k])
    c.write(np.full((3, 8, 4), 153, "u1"), (10, 80))
    c.polygon([(83, 15), (125, 23), (57, 58)], "teal")
    c.filter("saturation", 0.9)
    c.save(file)
    py = "from impasto import Canvas; import sys,hashlib; c=Canvas.open(sys.argv[1]); print(hashlib.sha256(c.read().tobytes()).hexdigest())"
    import hashlib

    assert (
        subprocess.check_output([sys.executable, "-c", py, str(file)], text=True).strip()
        == hashlib.sha256(c.read().tobytes()).hexdigest()
    )
    d = Canvas.open(file)
    assert d.tags() == {"stroke": (k,)}
    assert d.inspect(k)["brush"].tip == tip.tobytes()
    with sqlite3.connect(file) as db:
        assert db.execute("select count(*) from objects where kind='asset'").fetchone() == (3,)
        db.execute("DELETE FROM objects WHERE kind='brush'")
    with pytest.raises(ValueError, match="missing brush"):
        Canvas.open(file)


def test_atomic_failure_rolls_back_autosave(tmp_path, monkeypatch):
    file = tmp_path / "safe.impasto"
    c = Canvas(96, 64)
    c.fill("red")
    c.autosave(file)
    old = c.summary()

    def fail(*_):
        raise sqlite3.OperationalError("injected full disk")

    monkeypatch.setattr(storage, "_publish", fail)
    with pytest.raises(sqlite3.OperationalError):
        c.fill("blue")
    assert c.summary() == old
    assert Canvas.open(file).summary() == old
    with pytest.raises(sqlite3.OperationalError):
        c.undo()
    assert c.summary() == old


def test_crash_during_real_sqlite_transaction(tmp_path):
    file = tmp_path / "crash.impasto"
    c = Canvas(740, 740)
    c.fill("#f59547")
    c.save(file)
    script = """
import sys, os
from impasto import Canvas, storage
import numpy as np
c=Canvas.open(sys.argv[1])
c.write(np.random.default_rng(30).integers(0,256,(740,740,4),dtype='u1'))
old=storage._publish
def stop(*args):
    old(*args)
    os._exit(71)
storage._publish=stop
c.save(sys.argv[1])
"""
    result = subprocess.run([sys.executable, "-c", script, str(file)], timeout=30, check=False)
    assert result.returncode == 71
    d = Canvas.open(file)
    assert d.version == c.version
    np.testing.assert_array_equal(d.read(), c.read())
    d.fill("white")
    d.save(file)
    assert Canvas.open(file).sample(20, 30) == (255, 255, 255, 255)


def test_stale_writer_and_foreign_file(tmp_path):
    p = tmp_path / "canvas.impasto"
    c = Canvas(64, 64)
    p.write_bytes(b"not a project")
    with pytest.raises(ConflictError):
        c.save(p)
    assert p.read_bytes() == b"not a project"
    path = tmp_path / "original.impasto"
    c.save(path)
    d = Canvas.open(path)
    c.fill("blue")
    c.save(path)
    d.fill("green")
    with pytest.raises(ConflictError):
        d.save(path)
    assert Canvas.open(path).sample(0, 0) == (0, 0, 255, 255)


def test_content_addressed_page_reuse(tmp_path):
    p = tmp_path / "pages.impasto"
    c = Canvas(80, 80)
    with c.batch():
        ids = c.strokes(np.zeros((1024, 1, 2)))
    c.save(p)
    c.update(ids[420], color="yellow")
    c.save(p)
    with sqlite3.connect(p) as db:
        assert db.execute("select count(*) from objects where kind='page'").fetchone() == (9,)
        assert db.execute("pragma integrity_check").fetchone() == ("ok",)
    assert Canvas.open(p).inspect(ids[420])["color"] == (255, 255, 0, 255)


def test_new_file_inherits_from_destination_and_cleans_staging(tmp_path, monkeypatch):
    c = Canvas(40, 32)
    c.fill("teal")
    target = tmp_path / "测试画稿.impasto"
    original = storage._persist
    writes = []

    def record(doc, path, token, *, created, **options):
        writes.append((path, created))
        return original(doc, path, token, created=created, **options)

    monkeypatch.setattr(storage, "_persist", record)
    c.save(target)
    c.fill("white")
    c.save(target)
    (temp, first), (direct, second) = writes
    assert first and not second
    assert temp.parent == target.parent and temp != target
    assert direct == target and list(tmp_path.iterdir()) == [target]
    copy = tmp_path / "copy.photomind"
    c.export(copy, policy="compact")
    temp, first = writes[-1]
    assert first and temp.parent == copy.parent and temp != copy
    assert set(tmp_path.iterdir()) == {target, copy}


def test_initial_publish_is_atomic_and_respects_other_creators(tmp_path, monkeypatch):
    c = Canvas(81, 126)
    c.fill("orange")
    path = tmp_path / "race.impasto"
    publish = storage._publish

    def race(db, doc, token, orders):
        publish(db, doc, token, orders)
        assert not path.exists()
        path.write_bytes(b"reserved by another creator")

    monkeypatch.setattr(storage, "_publish", race)
    with pytest.raises(ConflictError):
        c.save(path)
    assert path.read_bytes() == b"reserved by another creator"
    assert list(tmp_path.iterdir()) == [path]


def test_process_exit_during_first_save_leaves_no_empty_target(tmp_path):
    path = tmp_path / "new.impasto"
    script = """
import sys, os
from impasto import Canvas, storage
c=Canvas(160,100)
c.fill("orange")
storage._publish=lambda *a: os._exit(72)
c.save(sys.argv[1])
"""
    result = subprocess.run([sys.executable, "-c", script, str(path)], timeout=30, check=False)
    assert result.returncode == 72 and not path.exists()
    c = Canvas(80, 80)
    c.fill("red")
    c.save(path)
    assert Canvas.open(path).sample(1, 1) == (255, 0, 0, 255)


def test_cross_file_page_reuse_and_partial_failure(tmp_path, monkeypatch):
    c = Canvas(320, 120)
    c.fill("coral")
    with c.batch("scatter"):
        ids = c.strokes(np.random.default_rng(32).uniform(0, 100, (1025, 1, 2)), brush="pencil")
    first, second = tmp_path / "first.impasto", tmp_path / "second.impasto"
    c.save(first)
    version = c.version
    c = Canvas.open(first)
    old = c.read()
    c.update(ids[-2:], color="orange", size=18)
    with monkeypatch.context() as patch:

        def fail(*_):
            raise sqlite3.OperationalError("failed publication")

        patch.setattr(storage, "_publish", fail)
        with pytest.raises(sqlite3.OperationalError):
            c.save(second)
    assert not second.exists()
    c.save(second)
    d = Canvas.open(second)
    np.testing.assert_array_equal(d.read(), c.read())
    np.testing.assert_array_equal(d.read(revision=version), old)
    assert Canvas.open(first).version == version
    c.save(first)
    np.testing.assert_array_equal(Canvas.open(first).read(), c.read())


def test_action_clock_round_trip_branch_trial_and_batch(tmp_path, monkeypatch):
    from impasto import document

    doc = Canvas(120, 80)
    dest = tmp_path / "times.impasto"
    stamps = iter([1000, 1200, 7200, 8000, 9000, 9100, 9300])
    monkeypatch.setattr(
        document, "time", type("Clock", (), {"time_ns": lambda: next(stamps) * 1000})
    )
    with doc.edit():
        doc.stroke([(2, 5)], "red")
        doc.layer("points")
        doc.strokes([[(8, 2)], [(9, 15)]], "green")
        doc.stroke([(4, 7)], "blue")
    first = doc.version
    assert list(doc.stroke_times()) == [1000, 1200, 1200, 7200]
    with pytest.raises(RuntimeError), doc.edit():
        doc.fill("blue")
        raise RuntimeError()
    draft = doc.draft()
    draft.fill("blue")
    doc.accept(draft)
    assert list(doc.stroke_times()) == [9000]
    doc.save(dest)
    with doc.batch("rain", request_id="same"):
        doc.stroke([(8, 10)])
    with doc.batch("rain", request_id="same"):
        doc.stroke([(8, 10)])
    doc.save(dest)
    c = Canvas.open(dest)
    assert list(c.stroke_times()) == [9100]
    assert list(c.stroke_times(first)) == [1000, 1200, 1200, 7200]
    c.undo()
    assert list(c.stroke_times()) == [9000]
    c.redo()
    assert list(c.stroke_times()) == [9100]
    with sqlite3.connect(dest) as db:
        db.execute("UPDATE objects SET data=zeroblob(1) WHERE kind='clock'")
    with pytest.raises(ValueError, match="corrupt clock"):
        Canvas.open(dest)
