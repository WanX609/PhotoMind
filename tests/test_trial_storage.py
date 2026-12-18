"""Content reuse for saved choices must still detect corruption in the other file."""

import sqlite3
import zlib
from contextlib import closing

import numpy as np
import pytest
from impasto import Canvas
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
def test_reuse_verifies_linked_data_before_adoption(tmp_path, target, damage, reopen):
    c, path, pigment, _ = candidate(tmp_path, reopen=reopen)
    original, v = c.read(), c.version
    source = c._state.nodes[pigment].blocks[0].pages[0]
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
