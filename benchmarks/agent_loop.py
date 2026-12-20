"""An offline edit/undo/handoff probe through unmodified stdio MCP servers and the SDK."""

import argparse
import asyncio
import base64
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from impasto import Canvas
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / ".artifacts/studies/native-loop"
BOX = (12, 25, 127, 58)
REGION = [12, 25, 115, 33]
RED, BLUE = "#e03438", "#4060ed"


def marks(klad=False):
    for i in range(33):
        y = 38 if not i else 66 + i
        if klad:
            args = {"layer": "l1", "path": f"M24 {y} L115 {y}", "brush": "ink"}
        else:
            args = {"path": [[24, y], [115, y]]}
        yield dict(op="stroke", color=RED, size=1 if i else 8, **args)


def digest(im):
    return hashlib.sha256(im.convert("RGBA").tobytes()).hexdigest()


def load_image(binary):
    with Image.open(io.BytesIO(binary)) as image:
        return image.convert("RGBA")


def compact(x):
    return len(json.dumps(x, separators=(",", ":"), ensure_ascii=False))


def klad_cli(exe, command, art, *args):
    proc = subprocess.run(
        [exe, command, art, *args], capture_output=True, timeout=45, encoding="utf8", check=False
    )
    if proc.returncode:
        raise RuntimeError(command, proc.stderr[:300])
    return proc.stdout


async def protocol(root, name, exe):
    root.mkdir()
    klad = name == "klad"
    cmd = [str(exe), "mcp"] if klad else [sys.executable, "-m", "impasto", "mcp"]
    if name == "full":
        cmd.append("--full")
    params = StdioServerParameters(
        command=cmd[0],
        args=cmd[1:] + ["--root", str(root)],
        env={
            "IMPASTO_CONFIG_DIR": str(root / "preferences"),
            "PYTHONUTF8": "1",
            "PYTHONPATH": os.environ.get("PYTHONPATH", ""),
        },
    )
    calls = []
    async with stdio_client(params) as pipes, ClientSession(*pipes) as s:
        hello = await s.initialize()
        tools = (await s.list_tools()).tools
        row = {
            "tool_names": [t.name for t in tools],
            "tool_chars": compact([t.model_dump(mode="json", exclude_none=True) for t in tools]),
            "instruction_chars": len(hello.instructions or ""),
            "calls": calls,
        }

        async def call(tool, **args):
            res = await s.call_tool(tool, args)
            txt = "".join(c.text for c in res.content if c.type == "text")
            if res.isError:
                raise ValueError(tool, txt[:300])
            images = [
                load_image(base64.b64decode(c.data)) for c in res.content if c.type == "image"
            ]
            calls.append(
                {
                    "tool": tool,
                    "request_chars": compact(args),
                    "text_chars": len(txt),
                    "image_sizes": [im.size for im in images],
                }
            )
            if images:
                if name == "inline":
                    return json.loads(txt), images[0]
                return images[0]
            if res.structuredContent is not None:
                return res.structuredContent
            try:
                return json.loads(txt)
            except json.JSONDecodeError:
                return txt

        if klad:
            art = root / "lamp.klad"
            p = str(art)
            await call("new", drawing=p, width=192, height=128)
            await call("edit", drawing=p, ops=list(marks(True)))
            initial = await call("look", drawing=p, region=REGION, scale=1)
            hit = await call(
                "run", command="lasso", drawing=p, args=["l1", "--box", "12,25,115,33", "--json"]
            )
            if isinstance(hit, str):
                hit = json.loads(hit[hit.index("{") : hit.rindex("}") + 1])
            (address,) = hit["inside"]
            await call("run", command="set", drawing=p, args=[address, "color=" + BLUE])
            edited = await call("look", drawing=p, region=REGION, scale=1)
            await call("run", command="undo", drawing=p)
            back = await call("look", drawing=p, region=REGION, scale=1)
            await call("run", command="redo", drawing=p)
            forward = await call("look", drawing=p, region=REGION, scale=1)
        elif name == "inline":
            art = root / "lamp.impasto"
            view = {"project": art.name, "box": BOX}
            receipt, initial = await call(
                "create", **view, width=192, height=128, actions=list(marks())
            )
            change = [{"op": "update", "ids": {"find": {"box": BOX}}, "color": BLUE}]
            frozen = art.read_bytes()
            base = receipt["revision"]
            _, proposal = await call("preview", **view, revision=base, actions=change)
            assert frozen == art.read_bytes()
            receipt, edited = await call("apply", **view, base=base, actions=change, within=BOX)
            assert digest(edited) == digest(proposal)
            row["temporary_preview_matches"] = True
            rev, back = await call("navigate", **view, action="undo", base=receipt["revision"])
            _, forward = await call("navigate", **view, action="redo", base=rev["revision"])
            # Separate from the matched five-call edit above. Test reusing a
            # longer proposal instead of transmitting the same 33 strokes twice.
            row["proposal"] = {}
            for variant in ("repeat", "ticket"):
                calls = []
                file = root / (variant + ".impasto")
                doc = Canvas(192, 128)
                doc.save(file)
                actions = list(marks())
                args = {"project": file.name, "box": [0, 0, 192, 128]}
                meta, trial = await call(
                    "preview",
                    **args,
                    revision=doc.version,
                    actions=actions if variant == "repeat" else {"try": actions},
                )
                assert Canvas.open(file).version == doc.version
                saved, after = await call(
                    "apply",
                    **args,
                    base=doc.version,
                    actions=actions if variant == "repeat" else {"accept": meta["trial"]},
                    within=args["box"],
                )
                reopened = Canvas.open(file)
                assert saved["revision"] == reopened.version
                assert digest(trial) == digest(after) == digest(reopened.image())
                reopened.undo()
                assert reopened.version == doc.version
                row["proposal"][variant] = {"calls": calls, "pixels": digest(after)}
            assert row["proposal"]["ticket"]["pixels"] == row["proposal"]["repeat"]["pixels"]
        else:
            art = root / "lamp.impasto"
            p = art.name
            await call("create", project=p, width=192, height=128, actions=list(marks()))
            initial = await call("preview", project=p, box=BOX)
            hit = await call("find", project=p, box=BOX)
            (address,) = hit["ids"]
            change = [{"op": "update", "ids": [address], "color": BLUE}]
            base = hit["revision"]
            frozen = art.read_bytes()
            proposal = await call("preview", project=p, revision=base, actions=change, box=BOX)
            assert frozen == art.read_bytes()
            receipt = await call("apply", project=p, base=base, actions=change, within=BOX)
            edited = await call("preview", project=p, box=BOX)
            assert digest(edited) == digest(proposal)
            row["temporary_preview_matches"] = True
            rev = await call("navigate", project=p, action="undo", base=receipt["revision"])
            back = await call("preview", project=p, box=BOX)
            await call("navigate", project=p, action="redo", base=rev["revision"])
            forward = await call("preview", project=p, box=BOX)
    assert initial.size == edited.size == (115, 33), (name, initial.size, edited.size)
    assert digest(initial) == digest(back) != digest(edited) == digest(forward)
    row.update(undo_redo_identical=True, found=1, initial=digest(initial), edited=digest(edited))
    if klad:
        clone = root / "clone.klad"
        transfer = root / "transfer.klad"
        official = root / "alternate.klad"
        shutil.copytree(art, clone)
        shutil.copytree(art, transfer, ignore=shutil.ignore_patterns(".cache"))
        klad_cli(exe, "save-as", art, official)
        row["history"] = {}
        out = root / "rgb.png"
        for mode, path in [
            ("original", art),
            ("whole_copy", clone),
            ("without_cache", transfer),
            ("save_as", official),
        ]:
            data = json.loads(klad_cli(exe, "log", path, "--json"))
            klad_cli(exe, "render", path, "-o", out)
            with Image.open(out) as im:
                pixels = digest(im)
            row["history"][mode] = {
                "undo": len(data["undo"]),
                "redo": len(data["redo"]),
                "pixels": pixels,
            }
            if data["undo"]:
                klad_cli(exe, "undo", path)
                klad_cli(exe, "render", path, "-o", out, "--region", "12,25,115,33")
                with Image.open(out) as im:
                    assert digest(im) == digest(initial)
                row["history"][mode]["undo_matches"] = True
                klad_cli(exe, "redo", path)
        assert len({v["pixels"] for v in row["history"].values()}) == 1
    else:
        c = Canvas.open(art)
        saved = root / "alternate.impasto"
        c.save(saved)
        clone = root / "clone.impasto"
        shutil.copyfile(art, clone)
        row["history"] = {}
        for mode, path in [("original", art), ("whole_copy", clone), ("save_as", saved)]:
            obj = Canvas.open(path)
            assert digest(obj.image(BOX)) == digest(edited)
            pixels = digest(obj.image())
            obj.undo()
            assert digest(obj.image(BOX)) == digest(initial)
            depth = 1
            while obj.history() and obj.summary()["undo"]:
                obj.undo()
                depth += 1
            row["history"][mode] = {
                "revisions": len(obj.history()),
                "undo": depth,
                "undo_matches": True,
                "pixels": pixels,
            }
    return row


def sdk(root):
    """Repeat the locating and editing task within a single model-written Python program."""
    root.mkdir()
    c = Canvas(192, 128)
    with c.edit("draw"):
        for op in marks():
            op.pop("op")
            c.stroke(**op)
    art = root / "lamp.impasto"
    c.save(art)
    initial = digest(c.image(BOX))
    (key,) = c.find(BOX).ids
    before = c.snapshot()
    d = c.draft()
    d.update(key, color=BLUE)
    proposal = digest(d.image(BOX))
    assert d.version != c.version
    c.accept(d)
    assert before.changes(c.snapshot(), within=BOX)["outside"] == 0
    edited = digest(c.image(BOX))
    c.save(art)
    c = Canvas.open(art)
    c.undo()
    assert digest(c.image(BOX)) == initial != edited == proposal
    c.redo()
    assert digest(c.image(BOX)) == edited
    return {
        "initial": initial,
        "edited": edited,
        "found": 1,
        "temporary_preview_matches": True,
        "undo_redo_identical": True,
        "marks": len(c.operations()),
    }


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--klad", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=RUN / "mcp.json")
    args = parser.parse_args()
    exe = args.klad.resolve(strict=True)
    RUN.mkdir(parents=True, exist_ok=True)
    result = {}
    with TemporaryDirectory(dir=RUN) as tmp:
        for name in ("core", "inline", "full", "klad"):
            r = await protocol(Path(tmp) / name, name, exe)
            result[name] = r
            print(
                name,
                len(r["tool_names"]),
                r["tool_chars"],
                len(r["calls"]),
                [(d, v.get("undo", v.get("revisions"))) for d, v in r["history"].items()],
                flush=True,
            )
        result["sdk"] = sdk(Path(tmp) / "sdk")
        for field in ("initial", "edited"):
            assert (
                result["sdk"][field]
                == result["core"][field]
                == result["full"][field]
                == result["inline"][field]
            )
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", "utf8")


if __name__ == "__main__":
    asyncio.run(main())
