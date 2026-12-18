"""Drive the installed MCP entry point while the actual Windows app is editing.

Run with the project's development venv on Windows after desktop/build.py.
The shell and the client exchange only a test PID, phase and temporary file path.
"""

import asyncio
import base64
import io
import json
import os
import subprocess
import time
from pathlib import Path

from impasto import Canvas
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "dist" / "PhotoMind"
CHECK = ROOT / ".artifacts" / "desktop-check"


def launch():
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = subprocess.SW_HIDE
    return subprocess.Popen(
        [str(APP / "PhotoMind.exe"), "--self-test"],
        cwd=APP,
        env={**os.environ, "PHOTOMIND_TEST_HANDOFF": "1"},
        startupinfo=startup,
    )


async def signal(process, phase):
    end = time.monotonic() + 75
    while time.monotonic() < end and process.poll() is None:
        try:
            state = json.loads((CHECK / "handoff.json").read_text(encoding="utf8"))
            if state["pid"] == process.pid and state["phase"] == phase:
                project = Path(state["path"]).resolve(strict=True)
                assert (
                    project.is_relative_to((CHECK / "runs").resolve())
                    and project.name == "舟与海.impasto"
                )
                return project
        except (OSError, json.JSONDecodeError):
            pass
        await asyncio.sleep(0.1)
    raise AssertionError(f"desktop did not reach {phase}, check {CHECK / 'report.json'}")


async def check(process):
    project = await signal(process, "ready")
    params = StdioServerParameters(
        command=str(APP / "runtime" / "python.exe"),
        args=["-I", "-B", "-X", "utf8", "-m", "impasto", "mcp", "--root", str(project.parent)],
    )
    async with stdio_client(params) as pipes, ClientSession(*pipes) as client:
        await client.initialize()
        assert len((await client.list_tools()).tools) == 8

        async def call(tool, **args):
            result = await client.call_tool(tool, args)
            text = result.content[0].text
            assert not result.isError, text[:256]
            images = [base64.b64decode(c.data) for c in result.content if c.type == "image"]
            return json.loads(text), images

        info, _ = await call("info", project=project.name)
        first, images = await call(
            "apply",
            project=project.name,
            base=info["revision"],
            actions=[
                {"op": "layer", "name": "Agent · 海鸥"},
                {
                    "op": "stroke",
                    "path": [[16, 39], [40, 49], [74, 33]],
                    "brush": "loaded_oil",
                    "color": "#024678",
                    "size": 14,
                    "as": "gull",
                },
            ],
            box=[10, 20, 86, 76],
        )
        color = Image.open(io.BytesIO(images[0])).convert("RGBA").getpixel((30, 29))
        orig = {"project": project.name, "id": first["refs"]["gull"], "revision": first["revision"]}
        recipe, _ = await call(
            "create",
            project="techniques/sea-gull.json",
            actions={"from": orig, "description": "薄暮海鸥"},
        )
        found, _ = await call("painting_reference", topics=["techniques:海鸥"])
        assert found["techniques:海鸥"]["found"] == [recipe]
        print("MCP opened, painted and captured a pen", flush=True)
        assert await signal(process, "dirty") == project
        action = [
            {
                "op": "use",
                "name": "sea-gull",
                "revision": recipe["revision"],
                "params": {"path": [[110, 49], [142, 59], [172, 46]]},
            }
        ]
        fragment = {"project": project.name, "actions": action, "box": [96, 20, 186, 82]}
        _, trial = await call("preview", revision=first["revision"], **fragment)
        final, images = await call("apply", base=first["revision"], **fragment)
        assert images == trial and len(images) == 1
        print("Second MCP revision saved during local editing", flush=True)
    code = await asyncio.to_thread(process.wait, timeout=50)
    report = json.loads((CHECK / "report.json").read_text(encoding="utf8"))
    assert code == 0 and report["ok"], report.get("failure")
    assert report["agentRevision"] == first["revision"] and list(color) == report["agentColor"]
    original = Canvas.open(project)
    local = Canvas.open(project.with_name("手工副本.impasto"))
    assert original.version == final["revision"] and original.layers()[-1]["name"] == "Agent · 海鸥"
    assert original.layers()[-1]["count"] == 2
    agent = original.layers()[-1]["id"]
    assert [mark["id"] for mark in local.operations(agent)] == [orig["id"]]
    assert original.operations(agent)[0]["id"] == orig["id"]
    assert len(original.operations(agent)) == 2
    (manual,) = [layer for layer in local.layers() if layer["name"] == "手工修改"]
    assert manual["id"] == local.active and manual["count"] == 1
    assert manual["id"] not in {layer["id"] for layer in original.layers()}
    assert local.operations(manual["id"])[0]["id"] not in {
        m["id"] for m in original.operations(agent)
    }
    print("Confirmed synchronized pixels, conflict protection and independent versions", flush=True)


if __name__ == "__main__":
    asyncio.run(check(launch()))
