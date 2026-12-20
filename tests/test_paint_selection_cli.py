import json

from impasto import Canvas
from impasto.cli import main
from PIL import Image


def test_gradient_box_with_selection(tmp_path):
    c = Canvas(80, 60)
    with c.selection((20, 0, 80, 60)):
        c.gradient((0, 35), (0, 49), "red", "blue", box=[0, 30, 60, 60])
        c.stroke([(70, 10)], "green", 4)
    c.save(tmp_path / "water.impasto")
    a = Canvas.open(tmp_path / "water.impasto").read()
    assert not a[:30, :60, 3].any() and not a[:, :20, 3].any()
    assert (a[30:, 20:60, 3] == 255).all() and not a[30:, 60:, 3].any()
    assert a[10, 70, 3] == 255


def test_paint_and_preview(tmp_path, capsys):
    project = tmp_path / "study.impasto"
    out = tmp_path / "variants.png"
    actions = [
        {
            "op": "impasto",
            "path": "M16 22 L80 30",
            "color": "#b45624",
            "secondary": "#ffd675",
            "size": 24,
            "ridges": 3,
            "as": "paint",
        },
        {"op": "transform", "ids": "$paint", "translate": [1, 2]},
    ]
    assert (
        main(
            [
                "new",
                str(project),
                "120",
                "100",
                "--json",
                json.dumps(actions),
            ]
        )
        == 0
    )
    capsys.readouterr()
    c = Canvas.open(project)
    assert len(c.find().ids) == 7
    args = [
        "preview-selection",
        str(project),
        str(out),
        "--query",
        json.dumps({"box": [0, 0, 100, 100]}),
        "--indices",
        "0",
        "--variants",
        '[{"translate":[2,0]}]',
        "--base",
        c.version,
    ]
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["ids"] == list(c.find().ids)
    with Image.open(out) as sheet:
        assert sheet.width > sheet.height
    assert Canvas.open(project).version == c.version
    assert main(args) == 1
    assert main(args[:-1] + ["stale"]) == 3
