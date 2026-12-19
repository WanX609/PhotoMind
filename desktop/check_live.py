"""End-to-end live tab with a separate SDK writer and the installed MCP server.

The hidden WebView and both producers rendezvous only in the per-test directory.
Run on Windows after desktop/build.py using the project's venv.
"""

import asyncio
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]
APP = (
    ROOT
    / "dist"
    / ("PhotoMind-0.11" if os.getenv("PHOTOMIND_SIDE_BY_SIDE") == "1" else "PhotoMind")
)
CHECK = ROOT / ".artifacts" / "desktop-check"


def launch():
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = subprocess.SW_HIDE
    return subprocess.Popen(
        [str(APP / "PhotoMind.exe"), "--self-test"],
        cwd=APP,
        env={**os.environ, "PHOTOMIND_TEST_LIVE": "1"},
        startupinfo=startup,
    )


async def check(process):
    async def phase(name):
        clock = time.monotonic()
        signal = CHECK / f"live-{name}-{process.pid}.json"
        while time.monotonic() - clock < 60 and process.poll() is None:
            if signal.exists():
                item = json.loads(signal.read_bytes())
                root = Path(item["workspace"]).resolve(strict=True)
                assert root.parent == (CHECK / "runs").resolve() and item["pid"] == process.pid
                assert item["phase"] == "live-" + name
                print(f"{name}: {round((time.monotonic() - clock) * 1000)} ms", flush=True)
                return root
            await asyncio.sleep(0.025)
        report = CHECK / "report.json"
        if report.exists():
            print(report.read_text(encoding="utf8")[:2400], flush=True)
        raise AssertionError("Desktop did not reach " + name)

    root = await phase("ready")
    rendezvous = root / "live"
    os.environ.pop("IMPASTO_LIVE_FILE", None)
    env = {"IMPASTO_LIVE": "1", "IMPASTO_LIVE_DIR": str(rendezvous)}
    os.environ.update(env)
    from impasto import Canvas, live

    initial_marker = live._marker()
    assert live._ENABLED and initial_marker
    # A malformed local client must not block the real drawing process.
    bad = live._connect(initial_marker)
    try:
        os.write(bad, b"\xff\xff\xff\xff")
    finally:
        os.close(bad)
    project = root / "码头.impasto"
    doc = Canvas(640, 400)
    doc.save(project)
    original = doc.version
    with doc.edit("起稿"):
        doc.fill("white")
        doc.layer("灯火")
        doc.stroke([(70, 190), (355, 190)], "#ea7147", 64)
        await phase("first")
        assert Canvas.open(project).version == doc.version == original
        doc.stroke([(70, 190), (355, 190)], "#235ea2", 42)
        await phase("second")
        assert Canvas.open(project).version == doc.version == original
    committed = doc.version
    try:
        with doc.edit("逐笔验证"):
            doc.strokes([[(x, 80), (x, 120)] for x in range(50, 450, 50)], "gold", 12)
            await phase("strokes")
            raise ValueError("Discard demo")
    except ValueError as e:
        assert str(e) == "Discard demo"
    try:
        with doc.batch("试一笔"):
            doc.stroke([(70, 190), (355, 190)], "#1e293b", 30)
            await phase("batch")
            raise ValueError("Abandon preview")
    except ValueError as e:
        assert str(e) == "Abandon preview"
    await phase("rollback")
    assert Canvas.open(project).version == original and doc.version == committed
    doc.save(project)
    await phase("editor")
    assert Canvas.open(project).version == committed

    scene = root / "海岬灯塔.impasto"
    shutil.copyfile(APP / "gallery" / "headland.impasto", scene)
    params = StdioServerParameters(
        command=str(APP / "runtime" / "python.exe"),
        args=["-I", "-B", "-X", "utf8", "-m", "impasto", "mcp", "--root", str(root)],
        env=env,
    )
    async with stdio_client(params) as pipes, ClientSession(*pipes) as client:
        await client.initialize()
        assert len((await client.list_tools()).tools) == 8

        async def call(tool, **opts):
            result = await client.call_tool(tool, {"project": scene.name, **opts})
            assert not result.isError, result.content[0].text[:300]
            return json.loads(result.content[0].text)

        base = (await call("info"))["revision"]
        actions = [
            {"op": "layer", "name": "海鸥"},
            {
                "op": "stroke",
                "path": [
                    [1251, 180, 0.3],
                    [1269, 184, 1],
                    [1276, 190, 0.7],
                    [1285, 183, 1],
                    [1301, 178, 0.25],
                ],
                "color": "#314755",
                "size": 4,
            },
        ]
        trial = await call("preview", revision=base, actions={"try": actions})
        await phase("trial")
        assert Canvas.open(scene).version == base
        final = await call("apply", base=base, actions={"accept": trial["trial"]})
        await phase("accepted")
        assert Canvas.open(scene).version == final["revision"] != base
    await phase("disabled")
    await phase("restart")
    assert live._marker() and live._marker() != initial_marker
    await asyncio.sleep(0.86)
    doc.stroke([(36, 20)], "#773322", 10)
    await phase("cli")
    cli_file = root / "航标.impasto"

    def command(action, *args, color, target=cli_file):
        marks = [
            {
                "op": "stroke",
                "path": [[106, 100], [160, 190], [221, 244]],
                "size": 30,
                "color": color,
            }
        ]
        out = subprocess.run(
            [
                str(APP / "runtime" / "python.exe"),
                "-I",
                "-B",
                "-X",
                "utf8",
                "-m",
                "impasto",
                action,
                str(target),
                *args,
                "--json",
                json.dumps(marks),
            ],
            capture_output=True,
            check=True,
            timeout=32,
        )
        return json.loads(out.stdout)

    initial = command("new", "640", "400", color="#ea7147")
    await phase("cli-first")
    command("apply", "--base", initial["revision"], color="#235ea2")
    await phase("cli-last")
    # The saved file may be ready several seconds before its first preview.
    # No delays or extra calls in the CLI producer to keep it alive.
    await phase("cold")
    command("apply", "--base", final["revision"], color="#133959", target=scene)
    await phase("cold-final")
    result = await asyncio.to_thread(process.wait, 60)
    data = json.loads((CHECK / "report.json").read_bytes())
    assert result == 0 and data["ok"], data
    assert data["early"]["revision"] == original and data["early"]["count"] == 2
    assert data["trial"]["revision"] == data["saved"]["revision"] == final["revision"]
    assert data["cli"]["revision"] == Canvas.open(cli_file).version
    assert data["cold"]["revision"] == Canvas.open(scene).version
    assert Canvas.open(project).version == committed
    assert not live._marker()
    print(
        "OK. Unsaved pixels, pause, rollback, MCP trial, final frame, dirty tab and reconnect verified.",
        flush=True,
    )


if __name__ == "__main__":
    app = launch()
    try:
        asyncio.run(check(app))
    finally:
        if app.poll() is None:
            app.terminate()
            app.wait(timeout=10)
