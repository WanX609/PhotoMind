import asyncio
import json

import pytest
from impasto import Canvas
from impasto.mcp_server import CORE, build


def test_save_feedback(tmp_path):
    c = Canvas(80, 50)
    path = tmp_path / "edit.impasto"
    assert c.save(path) is None
    start = c.version
    c.stroke([(25, 32)], "red", 5)
    c.stroke([(52, 33)], "blue", 4)
    pair = c.save(path, feedback="changes", since=start)
    assert pair == c.review_changes(start)[1]
    assert c.save(path, feedback="preview", size=40).size == (40, 25)
    with pytest.raises(ValueError):
        c.save(path, feedback="invalid")
    assert Canvas.open(path).version == c.version


def test_cli_feedback(tmp_path):
    from impasto.cli import main

    p = tmp_path / "painting.impasto"
    img = tmp_path / "changes.png"
    c = Canvas(64, 64)
    c.save(p)
    args = [
        "apply",
        str(p),
        "--base",
        c.version,
        "--changes",
        str(img),
        "--json",
        '[{"op":"fill","color":"blue"}]',
    ]
    assert main(args) == 0
    assert img.read_bytes().startswith(b"\x89PNG")
    args[3] = Canvas.open(p).version
    assert main(args) == 1 and Canvas.open(p).version == args[3]


def test_core_mcp(tmp_path):
    pytest.importorskip("mcp")

    async def check():
        app = build(tmp_path)
        full = build(tmp_path, full=True)
        schemas = await app.list_tools()
        assert {t.name for t in schemas} == CORE
        assert len(await full.list_tools()) > len(CORE)
        ref = await app.call_tool("painting_reference", {})
        assert "actions" in ref[1] and "example" not in ref[1]
        p = "x.impasto"
        c = Canvas(40, 40)
        c.save(tmp_path / p)
        result = await app.call_tool(
            "apply",
            {
                "project": p,
                "base": c.version,
                "actions": [{"op": "fill", "color": "red"}],
                "feedback": "changes",
            },
        )
        assert result.content[1].mimeType == "image/png"
        assert json.loads(result.content[0].text)["revision"] == Canvas.open(tmp_path / p).version

    asyncio.run(check())
