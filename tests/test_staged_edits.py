import json

import numpy as np
import pytest
from impasto import Canvas, ConflictError
from impasto.cli import main


def test_staged_roundtrip(tmp_path):
    p = tmp_path / "main.impasto"
    alt = tmp_path / "a.impasto"
    c = Canvas(90, 70)
    c.fill("white")
    c.save(p)
    before = c.version

    def paint(d):
        d.layer("foreground")
        stroke = d.stroke([(10, 30), (70, 30)], "red", 18, brush="oil")
        d.tag("leaf", [stroke])

    with c.selection((0, 0, 40, 70)):
        sheet = c.try_edit(paint, keep=alt)
    assert sheet.width > 0 and c.version == before and not c.tags()
    c = Canvas.open(p)
    c.accept(alt)
    expected = Canvas.open(alt)
    c.save(p)
    c = Canvas.open(p)
    assert c.tags() == expected.tags()
    np.testing.assert_array_equal(c.read(), expected.read())
    assert c.sample(55, 30) == (255, 255, 255, 255)
    with pytest.raises(ConflictError):
        c.accept(alt)
    assert c.undo() == before
    with pytest.raises(ConflictError):
        c.try_edit(paint, keep=alt)
    with pytest.raises(ValueError):
        c.try_edit(lambda d: d.stroke([], "red"), keep=tmp_path / "bad.impasto")
    assert not (tmp_path / "bad.impasto").exists()


def test_cli_stage(tmp_path):
    p = tmp_path / "main.impasto"
    a = tmp_path / "a.impasto"
    c = Canvas(90, 70)
    c.save(p)
    assert main(["look", str(p), str(tmp_path / "full.png"), "--box", "0", "0", "60", "60"]) == 0
    assert (
        main(
            [
                "stage-edit",
                str(p),
                str(a),
                str(tmp_path / "pair.png"),
                "--base",
                c.version,
                "--json",
                json.dumps([{"op": "fill", "color": "red"}]),
            ]
        )
        == 0
    )
    assert Canvas.open(p).version == c.version
    assert main(["accept", str(p), str(a), "--base", c.version]) == 0
    assert Canvas.open(p).sample(4, 5) == (255, 0, 0, 255)
