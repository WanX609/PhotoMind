"""Content reuse for saved choices must still detect corruption in the other file."""

import sqlite3
import zlib
from contextlib import closing

import numpy as np
import pytest
from impasto import Canvas, storage
from impasto.storage import load


def candidate(root, *, reopen=False):
    c = Canvas(64, 40)
    pigment = c.layer("Pigment")
    with c.selection((5, 4, 26, 23)):
        c.stroke([(4, 10), (55, 15)], "red", 6, brush="ridged_oil")
    c.paste(np.full((9, 13, 4), 189, dtype=np.uint8), (15, 23))
    c.layer("Light")
    mark = c.stroke([(38, 28), (57, 18)], "white", 8)
    base, path = root / "base.impasto", root / "options.impasto"
    c.save(base)
    c.try_edit(
        {
            "warm": lambda d: d.update(mark, color="orange"),
            "cold": lambda d: d.update(mark, color="cyan"),
        },
        keep=path,
    )
    return (Canvas.open(base) if reopen else c), path, pigment, mark


@pytest.mark.parametrize("reopen", [False, True])
def test_reuse_only_unchanged_pages_and_persist_independent_copy(tmp_path, reopen):
    c, path, pigment, mark = candidate(tmp_path, reopen=reopen)
    source = c._state.nodes[pigment].blocks[0].pages[0]
    loaded = load(Canvas, path, reuse=c)
    assert loaded._state.nodes[pigment].blocks[0].pages[0] is source
    assert len(source.resources) == 3
    assert c.inspect(mark) != loaded.inspect(mark)
    assert loaded.inspect(mark)["color"] == (0, 255, 255, 255)
    v = c.version
    c.accept(path, choice="cold")
    assert np.array_equal(c.read(), loaded.read())
    c.accept(path, choice="warm", replace="cold")
    assert c.inspect(mark)["color"] == (255, 165, 0, 255)
    c.save(tmp_path / "solo.impasto")
    independent = Canvas.open(tmp_path / "solo.impasto")
    assert not independent.edit_report(c)["layers"]
    independent.undo()
    assert independent.undo() == v


@pytest.mark.parametrize("reopen", [False, True])
@pytest.mark.parametrize("target", ["page", "brush", "raster", "selection"])
@pytest.mark.parametrize("damage", ["missing", "corrupt"])
@pytest.mark.parametrize("warm", [False, True])
def test_reuse_verifies_linked_data_before_adoption(tmp_path, target, damage, reopen, warm):
    c, path, pigment, _ = candidate(tmp_path, reopen=reopen)
    original, v = c.read(), c.version
    source = c._state.nodes[pigment].blocks[0].pages[0]
    if warm:
        load(Canvas, path, reuse=c)
        assert source.packed_hash is not None
    else:
        source.packed_hash = None
    key = source.digest
    kind = target
    with closing(sqlite3.connect(path)) as db, db:
        if target in ("raster", "selection"):
            kind = "asset"
            length = 9 * 13 * 4 if target == "raster" else 64 * 40
            (key,) = [
                k
                for k, raw in db.execute("SELECT digest, data FROM objects WHERE kind='asset'")
                if len(zlib.decompress(raw)) == length
            ]
        elif target == "brush":
            (key,) = [k for t, k in source.resources if t == "brush"]
        if damage == "missing":
            db.execute("DELETE FROM objects WHERE digest=?", (key,))
        else:
            db.execute("UPDATE objects SET data=? WHERE digest=?", (zlib.compress(b"changed"), key))
    with pytest.raises(ValueError, match=f"{damage} {kind}"):
        c.accept(path, choice="cold")
    assert c.version == v and np.array_equal(c.read(), original)


@pytest.mark.parametrize("reopen", [False, True])
def test_switch_revalidates_new_encodings_only_once(tmp_path, monkeypatch, reopen):
    c, path, pigment, _ = candidate(tmp_path, reopen=reopen)
    page = c._state.nodes[pigment].blocks[0].pages[0]
    unpack = storage._unpack
    decoded = []

    def trace(data, key, kind):
        if key == page.digest:
            decoded.append(key)
        return unpack(data, key, kind)

    monkeypatch.setattr(storage, "_unpack", trace)
    c.accept(path, choice="cold")
    assert not decoded
    c.accept(path, choice="warm", replace="cold")
    assert not decoded
    with closing(sqlite3.connect(path)) as db, db:
        (raw,) = db.execute("SELECT data FROM objects WHERE digest=?", (page.digest,)).fetchone()
        encoded = zlib.compress(zlib.decompress(raw), 0)
        assert encoded != raw
        db.execute("UPDATE objects SET data=? WHERE digest=?", (encoded, page.digest))
    c.accept(path, choice="cold", replace="warm")
    assert decoded == [page.digest]
    c.accept(path, choice="warm", replace="cold")
    assert decoded == [page.digest]
    assert c._state.nodes[pigment].blocks[0].pages[0] is page


@pytest.mark.parametrize("as_file", [False, True])
def test_adoption_keeps_legacy_gradient_bounds_on_different_paper(tmp_path, as_file):
    base = tmp_path / "base.photomind"
    target = tmp_path / "resized.photomind"
    c = Canvas(24, 16)
    with c.selection((0, 0, 24, 16)):
        c.gradient((0, 0), (12, 8), "blue", "red")
    c.save(base)
    branch = Canvas.open(base)
    before, layer = branch.version, branch.active
    branch.resize(16, 24)
    # A legacy file can reuse an unframed mask across equal-area revisions.
    branch._state.nodes[layer].blocks = branch._history[before].state.nodes[layer].blocks.copy()
    branch.save(target)
    expected = Canvas.open(target)
    current = Canvas.open(base)
    current.accept(target if as_file else expected)
    box = (3, 20, 7, 23)
    assert expected.read(box).any()
    np.testing.assert_array_equal(current.read(box), expected.read(box))
    assert current.undo() == before
    assert current.read((20, 3, 23, 7)).any()
    current.redo()
    np.testing.assert_array_equal(current.read(box), expected.read(box))


@pytest.mark.parametrize("pages", [4, 5])
def test_borrowed_brush_graph_verified_once_in_repacked_file(tmp_path, monkeypatch, pages):
    src, dst = (tmp_path / name for name in ("before.photomind", "trial.photomind"))
    c = Canvas(48, 36)
    count = pages * storage.PAGE_SIZE + 28
    with c.edit():
        for i in range(count):
            c.stroke(
                [(8, 9), (34, 21)], "red", 4, brush="oil", opacity=(i + 1) / (count + 2), seed=i
            )
    c.save(src)
    branch = Canvas.open(src)
    mark = branch.stroke(
        [(0, 7), (23, 18)], "red", 4, brush="oil", opacity=1 / (count + 2), seed=6543
    )
    branch.save(dst)
    with closing(sqlite3.connect(dst)) as db, db:
        db.execute("CREATE TEMP TABLE sorted AS SELECT * FROM objects ORDER BY digest")
        db.execute("DELETE FROM objects")
        db.execute("INSERT INTO objects SELECT * FROM sorted")
        # Unreachable rows left by an external writer must not affect this graph.
        db.execute("INSERT INTO objects VALUES ('unused','brush',x'ff')")
        keys = [
            row[0]
            for row in db.execute(
                "SELECT digest FROM objects WHERE kind='brush' AND digest != 'unused'"
            )
        ]
    assert len(keys) == count
    decoded, looked_up = [], []
    read, packed = storage._BrushReader.__call__, storage._packed

    def trace(self, data):
        decoded.append(data)
        return read(self, data)

    def lookup(db, key, kind):
        if kind == "brush":
            looked_up.append(key)
        return packed(db, key, kind)

    monkeypatch.setattr(storage._BrushReader, "__call__", trace)
    monkeypatch.setattr(storage, "_packed", lookup)
    trial = load(Canvas, dst, reuse=c)
    assert trial.inspect(mark)["brush"].pack() == branch.inspect(mark)["brush"].pack()
    np.testing.assert_array_equal(trial.read(linear=True), branch.read(linear=True))
    # The changed page includes at most one page of previously used brushes.
    assert 1 <= len(decoded) <= storage.PAGE_SIZE
    if pages == 5:
        assert len(looked_up) <= storage.PAGE_SIZE
    borrowed = c._state.nodes[c.active].blocks[0].pages[0].resources
    key = next(k for kind, k in borrowed if kind == "brush" and (pages == 4 or k not in looked_up))
    with closing(sqlite3.connect(dst)) as db, db:
        db.execute("UPDATE objects SET data=? WHERE digest=?", (zlib.compress(b"wrong"), key))
    with pytest.raises(ValueError, match="corrupt brush"):
        load(Canvas, dst, reuse=c)
    with closing(sqlite3.connect(dst)) as db, db:
        db.execute("DELETE FROM objects WHERE digest=?", (key,))
    with pytest.raises(ValueError, match="missing brush"):
        load(Canvas, dst, reuse=c)


def test_shared_brush_run_resets_at_shapes_and_other_brushes(tmp_path):
    c = Canvas(128, 90)
    with c.edit("ink and oil"):
        first = c.stroke([(8, 20), (110, 25)], "red", 10, brush="ink")
        c.stroke([(8, 35), (110, 35)], "red", 10, brush="ink")
        shape = c.ellipse(50, 50, 15, 18, "blue")
        oil = c.stroke([(8, 53), (110, 53)], "green", 10, brush="ridged_oil")
        last = c.stroke([(8, 68), (110, 68)], "red", 10, brush="ink")
    path = tmp_path / "mixed.impasto"
    c.save(path)
    reopened = Canvas.open(path)
    for key in (first, shape, oil, last):
        assert reopened.inspect(key) == c.inspect(key)
    np.testing.assert_array_equal(reopened.read(linear=True), c.read(linear=True))
