"""Agent can find and edit an exact number of marks without an ID round trip."""

import asyncio
import base64
import json
from io import BytesIO

import pytest
from impasto import Canvas
from impasto.bridge import Workspace
from PIL import Image


def seed(path):
    c = Canvas(128, 64)
    with c.edit("ropes"):
        c.layer("rope")
        for y in (16, 32, 48):
            c.stroke([(20, y), (90, y)], "red", 6)
    c.save(path)
    return c


def test_exact_edit_and_invalid_view_are_atomic(tmp_path):
    ws = Workspace(tmp_path)
    p = "deck.impasto"
    c = seed(tmp_path / p)
    before = (tmp_path / p).read_bytes()
    q = {"layers": ["rope"], "hue": "red"}
    update = {"op": "update", "color": "blue", "ids": {"find": q, "expect": 3}}
    for invalid in [
        {"find": q},
        {"find": q, "expect": 4},
        {"find": q, "expect": True},
        {"find": q | {"limit": 1}},
        {"find": {}},
        {"find": q, "all": True},
        {"find": q | {"visible": True}},
        {"find": q | {"offset": 1}},
    ]:
        with pytest.raises(ValueError):
            ws.apply(
                p, c.version, [{"op": "layer", "name": "transient"}, update | {"ids": invalid}]
            )
        assert (tmp_path / p).read_bytes() == before
    with pytest.raises(ValueError):
        ws.apply(p, c.version, [update], box=[2, 3, 2, 5])
    assert (tmp_path / p).read_bytes() == before
    box = [0, 0, 100, 64]
    meta, proposal = ws.preview_edit(p, c.version, [update], box=box)
    assert meta["preview_only"] and (tmp_path / p).read_bytes() == before
    changed = ws.apply(p, c.version, [update], box=box, within=box)
    assert changed["png"] == proposal and changed["changes"]["outside"] == 0
    assert Canvas.open(tmp_path / p).find(color="blue").ids == c.find(color="red").ids
    with pytest.raises(ValueError):
        ws.navigate(p, "undo", changed["revision"], box=[7, 7, 0, 0])
    assert Canvas.open(tmp_path / p).version == changed["revision"]


def test_one_step_mcp_crop_round_trip(tmp_path):
    pytest.importorskip("mcp")
    from impasto.mcp_server import build

    async def run():
        app = build(tmp_path)
        box = [10, 10, 45, 32]

        async def view(name, **kwargs):
            r = await app.call_tool(name, dict(project="one.impasto", box=box, **kwargs))
            text, image = r.content
            receipt = json.loads(text.text)
            assert receipt["frame"]["revision"] == receipt["revision"]
            assert receipt["frame"]["box"] == box
            with Image.open(BytesIO(base64.b64decode(image.data))) as im:
                assert im.size == (35, 22)
                return receipt, im.getpixel((10, 10))

        a, pix = await view(
            "create",
            width=64,
            height=64,
            actions=[
                {"op": "stroke", "as": "ball", "path": [[20, 20]], "size": 10, "color": "red"}
            ],
        )
        assert a["refs"]["ball"] and pix[:3] == (255, 0, 0)
        b, new = await view(
            "apply",
            base=a["revision"],
            actions=[{"op": "update", "ids": {"find": {"box": box}}, "color": "blue"}],
        )
        assert new[:3] == (0, 0, 255)
        c, back = await view("navigate", action="undo", base=b["revision"])
        assert back == pix
        _, again = await view("navigate", action="redo", base=c["revision"])
        assert again == new

    asyncio.run(run())
