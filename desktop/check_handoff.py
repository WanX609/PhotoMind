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
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np
from impasto import Canvas
from impasto.video import encoder
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from PIL import Image
from psd_tools import PSDImage

ROOT = Path(__file__).resolve().parents[1]
APP = (
    ROOT
    / "dist"
    / ("PhotoMind-0.11" if os.getenv("PHOTOMIND_SIDE_BY_SIDE") == "1" else "PhotoMind")
)
CHECK = ROOT / ".artifacts" / "desktop-check"
STARTED = time.time_ns()


def launch():
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = subprocess.SW_HIDE
    return subprocess.Popen(
        [str(APP / "PhotoMind.exe"), "--self-test"],
        cwd=APP,
        env={
            **os.environ,
            "PHOTOMIND_TEST_HANDOFF": "1",
            "PHOTOMIND_TEST_VIDEO": str(int(bool(encoder()))),
        },
        startupinfo=startup,
    )


async def signal(process, phase):
    end = time.monotonic() + 75
    while time.monotonic() < end and process.poll() is None:
        try:
            marker = CHECK / f"handoff-{process.pid}-{phase}.json"
            state = json.loads(marker.read_text(encoding="utf8"))
            if (
                marker.stat().st_mtime_ns >= STARTED
                and state["pid"] == process.pid
                and state["phase"] == phase
            ):
                project = Path(state["path"]).resolve(strict=True)
                assert (
                    project.is_relative_to((CHECK / "runs").resolve())
                    and project.name == "舟与海.photomind"
                )
                return project
        except (OSError, json.JSONDecodeError):
            pass
        await asyncio.sleep(0.1)
    raise AssertionError(f"desktop did not reach {phase}, check {CHECK / 'report.json'}")


def check_exports(project):
    """Read actual Windows save-dialog outputs independently before the external edit."""
    doc = Canvas.open(project)
    expected = doc.read()
    project = project.parent / "导出" / project.name
    if encoder():
        (movie,) = project.parent.glob("*.mp4")
        assert not list(project.parent.glob("*.tmp"))
        subprocess.run(
            [encoder(), "-v", "error", "-xerror", "-i", movie, "-f", "null", "-"],
            check=True,
            timeout=30,
        )
        print("MP4 completed, decoded and cancel left no temporary frames", flush=True)
    labels = [layer["name"] for layer in doc.layers()]
    assert len(labels) == 3

    def compare(image):
        np.testing.assert_array_equal(np.asarray(image.convert("RGBA")), expected)

    for ext in (".png", ".webp", ".tiff"):
        with Image.open(project.with_suffix(ext)) as image:
            compare(image)
    psd = PSDImage.open(project.with_suffix(".psd"))
    assert [layer.name for layer in psd] == labels

    def check_psd(reader):
        assert reader.depth == 16
        linear = doc.read(linear=True)
        np.testing.assert_allclose(reader.numpy("color"), linear[..., :3], atol=1 / 65535)
        np.testing.assert_allclose(reader.numpy("shape"), linear[..., 3:], atol=1 / 65535)

    check_psd(psd)
    compat = PSDImage.open(project.with_name(project.stem + "-8bit.psd"))
    assert compat.depth == 8
    compare(compat.topil())
    with zipfile.ZipFile(project.with_suffix(".ora")) as archive:
        tree = ET.fromstring(archive.read("stack.xml"))
        assert [n.attrib["name"] for n in tree.iter("layer")] == labels[::-1]
        with Image.open(io.BytesIO(archive.read("mergedimage.png"))) as merged:
            compare(merged)
    with Image.open(project.with_suffix(".jpg")) as image:
        assert image.mode == "RGB" and image.format == "JPEG"
        difference = np.asarray(image, dtype=np.int16) - expected[:, :, :3]
        assert np.abs(difference).mean() < 3.0
    bundle = project.with_suffix("") / project.name
    native = Canvas.open(bundle)
    assert native.version == doc.version and native.history() == doc.history()
    np.testing.assert_array_equal(native.read(), expected)
    with Image.open(bundle.with_suffix(".png")) as image:
        compare(image)
    layered = PSDImage.open(bundle.with_suffix(".psd"))
    check_psd(layered)
    assert [layer.name for layer in layered] == labels
    merged = project.parent / "合并预检" / "合并预检"
    assert len(PSDImage.open(merged.with_suffix(".psd"))) == 1
    native_layers = Canvas.open(merged.with_suffix(".photomind")).layers()
    assert len(native_layers) == 2 and native_layers[-1]["mode"] == "erase"
    print("Six exports, Photoshop delivery, approved merge and native history verified", flush=True)


async def check(process):
    project = await signal(process, "ready")
    check_exports(project)
    params = StdioServerParameters(
        command=str(APP / "runtime" / "python.exe"),
        args=["-I", "-B", "-X", "utf8", "-m", "impasto", "mcp", "--root", str(project.parent)],
        env={"IMPASTO_LIVE": "0"},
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
        fragment = {"project": project.name, "box": [96, 20, 186, 82]}
        _, crop = await call("preview", revision=info["revision"], **fragment)
        with Image.open(io.BytesIO(crop[0])) as region:
            np.testing.assert_array_equal(
                np.asarray(region.convert("RGBA")),
                Canvas.open(project).read(tuple(fragment["box"])),
            )
        shared = ROOT / "examples" / "techniques" / "鎏金勾线.json"
        custom, _ = await call(
            "create", project="techniques/鎏金勾线.json", actions=json.loads(shared.read_bytes())
        )
        assert custom["required"] == ["path"]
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
        proposal, trial = await call(
            "preview", revision=first["revision"], actions={"try": action}, **fragment
        )
        final, images = await call(
            "apply", base=first["revision"], actions={"accept": proposal["trial"]}, **fragment
        )
        assert images == trial and len(images) == 1
        print("Second MCP revision saved during local editing", flush=True)
    code = await asyncio.to_thread(process.wait, timeout=50)
    report = json.loads((CHECK / "report.json").read_text(encoding="utf8"))
    assert code == 0 and report["ok"], report.get("failure")
    # Inspect real files independently of the location text shown by the UI.
    custom = project.parent / "作品位置/Codex/云海"
    fixed = project.parent / "固定导出"
    assert Path(report["locations"]["here"]) == custom
    assert (custom / "云海.photomind").is_file()
    assert (fixed / "云海/云海.psd").is_file()
    png = (fixed / "云海.png").read_bytes()
    assert png == (fixed / "云海 (2).png").read_bytes() == (custom / "导出/云海.png").read_bytes()
    assert json.loads((project.parent / "locations.json").read_bytes()) == {
        "projects": None,
        "exports": None,
    }
    if report["agy"]:
        agy = json.loads((CHECK / "launch-agy-cli.json").read_bytes())
        assert Path(agy["exe"]).name == "agy.exe" and not agy["args"]
        assert Path(agy["folder"]) == project.parent
        print("Antigravity CLI uses the project folder without prompt arguments", flush=True)
    if report["canLaunchCodex"]:
        cli = json.loads((CHECK / "launch-codex-cli.json").read_bytes())
        assert cli["args"] == ["-C", str(project.parent)]
        start = json.loads((CHECK / "launch.json").read_bytes())
        argv = start["args"]
        assert start["name"] == "codex" and Path(start["folder"]) == project.parent
        assert len(argv) == 4 and argv[:3] == ["-C", start["folder"], "-c"]
        assert "SHOULD_NOT_APPEAR_IN_ARGV" not in str(start)
        import tomllib

        mcp = tomllib.loads(argv[3])["mcp_servers"]["photomind"]
        assert mcp == {"command": params.command, "args": params.args}
        print("Codex launch scoped to this project, prompt omitted", flush=True)
    assert report["view"] == {
        "project": project.name,
        "revision": info["revision"],
        "size": [640, 400],
        "version": "海风",
        "box": fragment["box"],
    }
    assert report["agentRevision"] == first["revision"] and list(color) == report["agentColor"]
    original = Canvas.open(project)
    local = Canvas.open(project.with_name("手工副本.photomind"))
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
