"""Exercise the short default interface with the actual client and disk boundaries."""

import asyncio
import json
import sys

import pytest
from impasto import Canvas
from impasto.cli import main


def test_default_session_chooses_and_restores(tmp_path):
    pytest.importorskip("mcp")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def run():
        params = StdioServerParameters(
            command=sys.executable, args=["-m", "impasto", "mcp", "--root", str(tmp_path)]
        )
        p = "one.impasto"
        async with stdio_client(params) as pipe, ClientSession(*pipe) as client:
            await client.initialize()
            tools = (await client.list_tools()).tools
            assert len(tools) == 8 and all("title" not in t.inputSchema for t in tools)

            async def call(name, fail=False, images=0, **args):
                result = await client.call_tool(
                    name, {"project": p, **args} if name != "painting_reference" else args
                )
                assert bool(result.isError) == fail, str(result.content)[:200]
                if fail:
                    return result.content[0].text
                assert sum(item.type == "image" for item in result.content) == images
                metadata = json.loads(result.content[0].text)
                if result.structuredContent is not None:
                    assert metadata == result.structuredContent
                return metadata

            topics = await call("painting_reference", topics=["trials", "revisions"])
            assert "actions" in topics["trials"]
            discover = await call("painting_reference", topics=["actions", "brushes"])
            assert "update" in discover["actions"]["ops"] and "ink" in discover["brushes"]
            assert discover["actions"]["example"][0]["op"] == "update"
            doc = await call(
                "create",
                width=90,
                height=80,
                actions=[
                    {
                        "op": "stroke",
                        "path": [[4, 8], [42, 18]],
                        "color": "red",
                        "size": 6,
                        "as": "main",
                    }
                ],
            )
            base = doc["revision"]
            key = doc["refs"]["main"]
            frozen = (tmp_path / p).read_bytes()
            marked = await call(
                "preview",
                revision=base,
                box=[0, 0, 80, 68],
                images=1,
                actions=[{"op": "find", "hue": "red"}],
            )
            assert marked["ids"] == [key]
            assert (await call("preview", revision=base, actions=[{"op": "find", "hue": "blue"}]))[
                "ids"
            ] == []
            recipe = topics["trials"]["swatches"]
            proof = await call("preview", revision=base, actions=recipe, size=128, images=1)
            assert proof["brushes"] == recipe[0]["brushes"]
            await call("preview", revision="obsolete", actions=recipe, fail=True)
            await call(
                "preview", revision=base, actions=[{"op": "find", "box": [0, 0, 1, 1]}], fail=True
            )
            await call("apply", base=base, actions=recipe, fail=True)
            for path, hint in (
                ("M10 3 L15 12 M7 6 L18 9", "second M"),
                ("M1 2 C3 4 5 6 7 8 S10 4 14 2", "unsupported command 'S'"),
            ):
                error = await call(
                    "apply",
                    base=base,
                    actions=[
                        {"op": "layer", "name": "Kite"},
                        {"op": "stroke", "path": path},
                    ],
                    fail=True,
                )
                assert "actions[1]" in error and hint in error
            assert (tmp_path / p).read_bytes() == frozen
            choices = {
                "stage": "lights.impasto",
                "choices": {
                    name: [{"op": "update", "ids": [key], "color": name}]
                    for name in ("green", "blue")
                },
            }
            unsaved = {"choices": choices["choices"]}
            pair = await call("preview", revision=base, actions=unsaved, images=1)
            assert pair == {"revision": base, "choices": ["green", "blue"], "preview_only": True}
            await call("preview", revision="stale", actions=unsaved, fail=True)
            await call("preview", revision=base, actions=choices, fail=True)
            await call("preview", revision=base, actions={"choices": {"one": []}}, fail=True)
            await call("apply", base=base, actions=unsaved, fail=True)
            assert not (tmp_path / "lights.impasto").exists()
            staged = await call("apply", base=base, actions=choices, label="Lake", images=1)
            assert staged["choices"] == ["green", "blue"] and (tmp_path / p).read_bytes() == frozen
            select = {"accept": "lights.impasto", "choice": "blue"}
            await call("apply", base=base, actions=select, within=[1, 2, 3, 4], fail=True)
            accepted = await call("apply", base=base, actions=select)
            await call("apply", base=base, actions=select, fail=True)
            assert Canvas.open(tmp_path / p).sample(10, 9)[2] == 255
            assert Canvas.open(tmp_path / p).history()[-1]["label"] == "Lake · blue"
            swap = {"accept": "lights.impasto", "choice": "green", "replace": "blue"}
            await call("apply", base=base, actions=swap, fail=True)
            green = await call("apply", base=accepted["revision"], actions=swap)
            assert Canvas.open(tmp_path / p).sample(10, 9)[1] == 128
            accepted = await call(
                "apply",
                base=green["revision"],
                actions={**swap, "choice": "blue", "replace": "green"},
            )
            same = await call("preview", since=accepted["revision"])
            assert same["unchanged"] and same["changes"]["count"] == 0
            report = await call("preview", since=base, images=1)
            assert report["changes"]["count"] > 0 and "frame" not in report
            flipped = await call("preview", mode="mirror", images=1)
            assert flipped["mode"] == "mirror" and "frame" not in flipped
            hit = await call("find", since=base, hue="blue")
            assert hit["ids"] == [key]
            assert (await call("find", hue="red"))["ids"] == []
            recent = await call("info", recent=2)
            assert [r["revision"] for r in recent["recent"]] == [
                green["revision"],
                accepted["revision"],
            ]
            restored = await call(
                "apply",
                base=accepted["revision"],
                feedback="look",
                actions=[{"op": "restore_marks", "ids": [key], "revision": base}],
                images=1,
            )
            assert restored["changes"] == report["changes"]
            silent = await call(
                "apply",
                base=restored["revision"],
                feedback="look",
                actions=[{"op": "tag", "name": "lamp", "ids": [key]}],
            )
            assert silent["changes"]["count"] == 0 and not silent["boxes"]
            assert Canvas.open(tmp_path / p).sample(10, 9)[0] == 255

    asyncio.run(asyncio.wait_for(run(), timeout=60))


def test_cli_observe_and_search(tmp_path, capsys):
    p = tmp_path / "sample.impasto"
    c = Canvas(60, 48)
    c.save(p)
    v = c.version
    out = tmp_path / "result.png"
    assert (
        main(
            [
                "apply",
                str(p),
                "--base",
                v,
                "--json",
                '[{"op":"stroke","path":[[23,21]],"color":"red","size":3}]',
                "--look",
                str(out),
            ]
        )
        == 0
    )
    assert out.is_file() and json.loads(capsys.readouterr().out)["changes"]["count"] > 0
    assert main(["find", str(p), "--since", v]) == 0
    assert len(json.loads(capsys.readouterr().out)["ids"]) == 1
    assert main(["look", str(p), str(tmp_path / "gray.png"), "--mode", "gray", "--since", v]) == 0
    assert json.loads(capsys.readouterr().out)["mode"] == "gray"
    assert main(["info", str(p), "--recent", "2"]) == 0
    assert json.loads(capsys.readouterr().out)["recent"][0]["revision"] == v
