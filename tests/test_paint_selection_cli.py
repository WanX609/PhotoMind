import json

from impasto import Canvas
from impasto.cli import main
from PIL import Image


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
