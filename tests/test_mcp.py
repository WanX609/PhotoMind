"""Real subprocess, initialization, JSON tool calls and PNG delivery through the MCP client."""

import asyncio
import base64
import io
import json
import sys
from pathlib import Path

import numpy as np
import pytest
from impasto import Canvas
from PIL import Image

pytest.importorskip("mcp")


def test_stdio_round_trip(tmp_path):
    asyncio.run(asyncio.wait_for(session_round_trip(tmp_path), timeout=60))


async def session_round_trip(folder: Path):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(
        command=sys.executable, args=["-m", "impasto", "mcp", "--full", "--root", str(folder)]
    )
    project = "微光.impasto"
    async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as client:
        welcome = await client.initialize()
        assert welcome.serverInfo.name == "Impasto"
        tools = {item.name: item for item in (await client.list_tools()).tools}
        assert tools["preview"].annotations.readOnlyHint
        assert tools["apply"].annotations.destructiveHint
        assert not tools["create"].annotations.destructiveHint
        assert all(not item.annotations.openWorldHint for item in tools.values())
        used = set()

        async def call(name, *, failure=False, **args):
            used.add(name)
            result = await client.call_tool(name, args)
            assert bool(result.isError) == failure, str(result.content)[:256]
            if failure:
                assert result.content[0].text
                return result.content[0].text
            if name in {
                "preview",
                "preview_edit",
                "review",
                "focus",
                "preview_selection",
                "try_brushes",
                "look",
                "stage_edit",
            }:
                meta, image = result.content
                assert image.type == "image" and image.mimeType == "image/png"
                png = Image.open(io.BytesIO(base64.b64decode(image.data, validate=True)))
                png.load()
                return json.loads(meta.text), png
            return result.structuredContent or json.loads(result.content[0].text)

        ref = await call("painting_reference")
        selected = await call("painting_reference", topics=["ribbon", "silk"])
        assert set(selected) == {"ribbon", "silk"} and selected["ribbon"]["action"]
        assert "stroke" in ref["actions"] and "ink" in ref["brushes"]
        target = "study.impasto"
        base = (await call("create", project=target, width=64, height=64))["revision"]
        meta, _ = await call("look", project=target, boxes=[[10, 10, 30, 30]], grid=5)
        assert meta["revision"] == base
        attempt = {"project": target, "candidate": "proof.impasto", "base": base}
        await call("stage_edit", **attempt, actions=[{"op": "fill", "color": "red"}])
        assert (await call("accept", **attempt))["revision"] != base
        await call("accept", **attempt, failure=True)
        await call("create", failure=True, project="../outside.impasto", width=5, height=5)
        init = await call(
            "create",
            project=project,
            width=120,
            height=80,
            actions=[{"op": "fill", "color": "navy"}],
        )
        initial = init["revision"]
        assert (await call("info", project=project))["revision"] == initial
        outline = await call("info", project=project, brief=True)
        assert outline["revision"] == initial
        assert outline["layers"] == [{"id": init["active"], "name": "Paint"}]
        meta, preview = await call("preview", project=project, box=[20, 10, 100, 50], size=40)
        assert preview.size == (40, 20) and preview.getpixel((10, 5)) == (0, 0, 128, 255)
        frame = meta["frame"]
        result = await call(
            "apply",
            project=project,
            base=initial,
            actions=[
                {"op": "layer", "name": "萤火"},
                {
                    "op": "stroke",
                    "path": [[10, 5]],
                    "size": 9,
                    "color": "yellow",
                    "frame": frame,
                    "as": "glow",
                },
                {"op": "tag", "name": "灯", "ids": ["$glow"]},
            ],
        )
        rev = result["revision"]
        mark = result["refs"]["glow"]
        assert initial != rev
        shift = [{"op": "transform", "ids": {"tag": "灯"}, "translate": [50, 10]}]
        crop = [30, 10, 50, 30]
        area, panels = await call("focus", project=project, box=crop, layers=["萤火"], size=32)
        assert area["ids"] == [mark] and panels.width == 104
        assert area["revision"] == rev
        selection, sheet = await call(
            "preview_selection",
            project=project,
            query={"box": crop},
            indices=[0],
            variants=[{"translate": [2, 0]}],
            base=rev,
        )
        assert selection["ids"] == [mark] and sheet.width > 20
        tips, grid = await call(
            "try_brushes",
            project=project,
            base=rev,
            recipe={
                "path": [[35, 20], [45, 20]],
                "color": "blue",
                "size": 5,
                "brushes": ["fan", "relief_stroke"],
                "box": crop,
            },
        )
        assert tips["revision"] == rev and grid.width > 40
        await call(
            "preview_selection", project=project, query={"box": crop}, base=initial, failure=True
        )
        comparison, strip = await call(
            "review", project=project, revisions=[initial, "HEAD"], box=crop
        )
        assert strip.size == (44, 20) and comparison["panels"][1]["left"] == 24
        assert strip.getpixel((10, 10)) != strip.getpixel((34, 10))
        assert comparison["panels"][1]["frame"]["revision"] == rev
        trial, image = await call(
            "preview_edit", project=project, base=rev, actions=shift, box=crop
        )
        assert image.getpixel((10, 10)) == (0, 0, 128, 255)
        assert trial["changes"]["outside"] > 0 and trial["revision"] == rev
        await call("apply", project=project, base=rev, actions=shift, within=crop, failure=True)
        assert (await call("info", project=project))["revision"] == rev
        stale = await call(
            "apply",
            failure=True,
            project=project,
            base=initial,
            actions=[{"op": "delete", "ids": [mark]}],
        )
        assert "stale" in stale
        bad = await call(
            "apply",
            failure=True,
            project=project,
            base=rev,
            actions=[{"op": "save", "path": "copy.impasto"}],
        )
        assert "unsupported" in bad and not (folder / "copy.impasto").exists()
        pixel = await call("sample", project=project, points=[[40, 20]])
        assert pixel["rgba"] == [[255, 255, 0, 255]]
        ops = await call("operations", project=project, box=[40, 20, 41, 21])
        assert ops["operations"][0]["id"] == mark
        found = await call(
            "find", project=project, box=[40, 20, 41, 21], color="yellow", visible=True
        )
        assert found["ids"] == [mark] and found["rows"][0][-2:] == [1, 255]
        detail = await call("inspect_mark", project=project, id=mark)
        assert detail["points"][0][:2] == [40, 20]
        probed = await call("probe", project=project, x=40, y=20)
        assert [t["id"] for t in probed["tested"] if t["changed"]] == [mark]
        _, hidden = await call("preview", project=project, without=[mark])
        assert hidden.getpixel((40, 20)) == (0, 0, 128, 255)
        omission = await call("changes", project=project, without=[mark])
        delta = await call("changes", project=project, before=initial)
        assert omission["count"] == delta["count"] > 0
        history = await call("history", project=project)
        assert history["history"][-1]["parent"] == initial
        undone = await call("navigate", project=project, base=rev, action="undo")
        assert undone["revision"] == initial
        redone = await call("navigate", project=project, base=initial, action="redo")
        assert redone["revision"] == rev
        report = await call("preflight", project=project, format="psd")
        assert report["ready"]
        await call("export", project=project, output="final.psd", revision=rev)
        assert (folder / "final.psd").read_bytes()[:4] == b"8BPS"
        await call("export", project=project, output="final.psd", failure=True)
        await call("export", project=project, output="unsafe.py", failure=True)
        await call("export", project=project, output="final.png")
        compact = {
            "project": project,
            "output": "copy.photomind",
            "policy": "compact",
            "revision": rev,
        }
        check = await call("export", **compact, check_only=True)
        assert check["project_format"] == 2 and not (folder / "copy.photomind").exists()
        assert (await call("export", **compact))["revision"] == rev
        assert (await call("info", project="copy.photomind"))["revision"] == rev
        await call("export", **compact, overwrite=True, failure=True)
        handoff = {"from_layers": "final.psd"}
        created = await call("create", project="conversion.photomind", actions=handoff)
        assert created["interchange"]["format"] == "PSD"
        await call(
            "create",
            project="outside.photomind",
            actions={"from_layers": "../file.psd"},
            failure=True,
        )
        external = Canvas.open(folder / "final.psd")
        external.layer("returned")
        external.fill("purple")
        external.export(folder / "edited.ora", policy="merge")
        preview, _ = await call(
            "preview",
            project="conversion.photomind",
            revision=created["revision"],
            actions={"from_layers": "edited.ora"},
        )
        assert "returned" in preview["interchange"]["added"]
        accepted = await call(
            "apply",
            project="conversion.photomind",
            base=created["revision"],
            actions={"accept": preview["trial"]},
        )
        assert accepted["revision"] != created["revision"]
        grade = "grade.photomind"
        made = await call(
            "create",
            project=grade,
            width=120,
            height=80,
            actions=[{"op": "fill", "color": "#7d6a62"}],
        )
        ref_path = folder / "ref.png"
        Image.new("RGB", (120, 80), "#827187").save(ref_path)
        palette = {
            "reference_palette": ref_path.name,
            "paint": [{"op": "fill", "color": "#777777"}],
        }
        palette_project = "palette.photomind"
        keyed = await call("create", project=palette_project, width=78, height=61, actions=palette)
        assert keyed["reference_palette"]["amount"] == 1
        guided = Canvas.open(folder / palette_project)
        assert guided.sample(12, 8) != (119, 119, 119, 255)
        assert len(guided.history()) == 2
        check, _ = await call(
            "preview", project=palette_project, revision=keyed["revision"], actions=palette
        )
        assert check["reference_palette"]["preview"] and check["trial"]
        await call(
            "apply",
            project=palette_project,
            base=keyed["revision"],
            actions=dict(palette, reference_palette="../ref.png"),
            failure=True,
        )
        assert Canvas.open(folder / palette_project).version == keyed["revision"]
        measured = await call(
            "apply",
            project=grade,
            base=made["revision"],
            actions={"match_colors": ref_path.name, "amount": 0},
        )
        assert measured["revision"] == made["revision"]
        candidate = "grade-copy.photomind"
        staged, _ = await call(
            "stage_edit",
            project=grade,
            base=made["revision"],
            candidate=candidate,
            actions={"match_colors": ref_path.name},
        )
        assert staged["color_match"]["changed"]
        assert Canvas.open(folder / grade).version == made["revision"]
        meta, image = await call(
            "preview",
            project=grade,
            revision=made["revision"],
            actions={"match_colors": ref_path.name},
        )
        assert meta["color_match"]["changed"]
        ref_path.unlink()
        updated = await call(
            "apply", project=grade, base=made["revision"], actions={"accept": meta["trial"]}
        )
        assert updated["revision"] != made["revision"]
        assert Canvas.open(folder / grade).sample(40, 30) == image.getpixel((40, 30))
        assert Canvas.open(folder / candidate).sample(40, 30) == image.getpixel((40, 30))
        assert set(tools) == used
    doc = Canvas.open(folder / project)
    assert doc.tags()["灯"] == (mark,) and doc.version == rev
    with Image.open(folder / "final.png") as composite:
        np.testing.assert_array_equal(doc.read(), composite)
