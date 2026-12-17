import json

import pytest
from impasto import Canvas
from impasto.cli import main


def test_find_order_and_filters(tmp_path):
    c = Canvas(80, 80)
    c.layer("ink")
    a = c.stroke([(12, 15), (35, 30)], "#302010", 4, brush="silk", opacity=0.75)
    b = c.ellipse(30, 20, 5, 8, "#31201080")
    c.layer("bright")
    d = c.stroke([(28, 22)], "#302010", 8, brush="silk", wet=0.24)
    c.stroke([(71, 71)], "red", 4)
    c.layer("locked")
    c.stroke([(18, 18)], "red", 6)
    c.configure("locked", locked=True)
    file = tmp_path / "search.impasto"
    c.save(file)
    reopened = Canvas.open(file)
    box = (10, 10, 37, 33)
    for doc in (c, reopened):
        q = doc.find(box)
        assert q.ids == (d, b, a) and q.next is None
        assert q.revision == doc.version and q.checked == 3
        assert a not in repr(q) and "#302010" in repr(q)
        assert doc.find(box, shape="fiber").ids == (d, a)
        assert doc.find(box, shape=q.rows[1][-1]).ids == (b,)
        assert doc.find(box, shape="polygon", kind="stroke").ids == ()
        assert doc.find(box, brush="silk").ids == (a,)
        assert doc.find(box, color="#302010", size=(4, 5), opacity=(0.7, 0.8)).ids == (a,)
        assert doc.find(box, kind="polygon", color="#302010", tolerance=1).ids == (b,)
        assert doc.find(box, layers="ink", limit=1).ids == (b,)
        assert doc.find(box, layers=["ink"], limit=1, offset=1).ids == (a,)
        assert doc.find(box, layers=[]).ids == ()


def test_visible_uses_composite_and_keeps_cursor(tmp_path, capsys):
    c = Canvas(80, 80)
    c.layer("ink")
    seen = c.stroke([(12, 12)], "red", 6)
    c.stroke([(34, 34)], "blue", 6)
    c.layer("other")
    c.ellipse(34, 34, 15, 15, "black")
    q = c.find(layers="ink", visible=True, limit=1)
    assert q.ids == () and q.checked == 1 and q.next == 1
    q = c.find(layers="ink", visible=True, limit=1, offset=q.next)
    assert q.ids == (seen,) and q.next is None
    assert q.rows[0][-1] == 255
    p = tmp_path / "s.impasto"
    c.save(p)
    assert (
        main(
            [
                "find",
                str(p),
                "--layers",
                "ink",
                "--color",
                "red",
                "--visible",
                "--box",
                "12",
                "12",
                "13",
                "13",
            ]
        )
        == 0
    )
    result = json.loads(capsys.readouterr().out)
    assert result["rows"][0][-2:] == [1, 255] and result["ids"] == [seen]
    assert Canvas.open(p).version == c.version


@pytest.mark.parametrize(
    "query",
    [
        {"visible": 1},
        {"visible": True, "limit": 33},
        {"offset": -1},
        {"shape": "bogus"},
        {"kind": "missing"},
        {"tolerance": 1},
        {"size": [2, 1]},
        {"opacity": [0, 1.1]},
        {"size": [0, float("nan")]},
        {"brush": "missing"},
    ],
)
def test_find_invalid(query):
    with pytest.raises(ValueError):
        Canvas(20, 20).find(**query)


def test_find_lighting_by_first_handle(tmp_path):
    c = Canvas(80, 80)
    g = c.gradient((30, 31), (70, 70), "red", "green")
    c.layer("glow")
    s = c.shade((30, 31), (52, 36), ["#ffcc3380", "#ffaa0000"], radial=True)
    c.save(tmp_path / "lit.impasto")
    for doc in (c, Canvas.open(tmp_path / "lit.impasto")):
        box = (30, 31, 31, 32)
        assert not doc.find(box).ids
        assert not doc.find((0, 0, 30, 31), kind="shade").ids
        assert doc.find(box, kind="gradient", color="red").ids == (g,)
        q = doc.find(box, kind="shade", color="#ffcc33", visible=True)
        assert q.ids == (s,)
        assert q.rows[0][6:8] == ((30, 31), (52, 36))
