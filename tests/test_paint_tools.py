import json

import numpy as np
import pytest
from impasto import Canvas
from impasto.cli import main
from PIL import Image


def test_shade_intersects_box_and_inside():
    c = Canvas(90, 60)
    mark = c.polygon([(0, 0), (60, 0), (60, 60), (0, 60)], "red")
    with c.selection((10, 0, 90, 60)):
        c.shade((10, 0), (10, 60), [(0, "blue"), (1, "blue")], inside=mark, box=[0, 30, 90, 60])
    expected = np.zeros((60, 90), dtype="u1")
    expected[30:, 10:60] = 255
    np.testing.assert_array_equal(c.read()[:, :, 2], expected)


def test_follow_clips_by_length_and_is_independent():
    c = Canvas(120, 80)
    source = c.stroke([(0, 10), (0, 10), (10, 10), (100, 10)], "red", 3)
    other = c.follow_stroke(source, "blue", offset=5, span=(0.2, 0.8))
    c.delete(source)
    np.testing.assert_allclose(c.inspect(other)["points"][:, :2], [[20, 15], [80, 15]])
    poly = c.polygon([(10, 10), (50, 10), (50, 50), (10, 50)], "red")
    k = c.follow_stroke(poly, "white", span=(0.75, 1))
    np.testing.assert_allclose(c.inspect(k)["points"][:, :2], [[10, 50], [10, 10]])
    with pytest.raises(ValueError):
        c.follow_stroke(poly, "white", span=(1, 0))


def test_try_brushes_keeps_selection_and_version(tmp_path, capsys):
    c = Canvas(140, 90)
    c.fill("navy")
    path = [(10, 40), (120, 40)]
    first = c.version
    with c.selection((0, 0, 75, 90)):
        sheet = c.try_brushes(
            path, "yellow", 25, ["fan", {"brush": "impasto", "ridges": 2}, "relief_stroke"]
        )
        assert c.version == first
        c.stroke(path, "yellow", 25, brush="fan")
        assert sheet.crop((144, 20, 284, 110)) == c.image()
    with pytest.raises(ValueError):
        c.try_brushes(path, "yellow", 25, ["ink"] * 7)
    project = tmp_path / "sea.impasto"
    c.save(project)
    output = tmp_path / "sample.png"
    assert (
        main(
            [
                "try-brushes",
                str(project),
                str(output),
                "--recipe",
                json.dumps(
                    {
                        "path": "M20 40 L100 40",
                        "size": 15,
                        "color": "green",
                        "brushes": ["wet_push", "palette_knife"],
                    }
                ),
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["revision"] == c.version
    assert Image.open(output).width == 428
    assert Canvas.open(project).version == c.version
