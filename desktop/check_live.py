"""End-to-end live tab with a separate SDK writer and the installed MCP server.

The hidden WebView and both producers rendezvous only in the per-test directory.
Run on Windows after desktop/build.py using the project's venv.
"""

import argparse
import asyncio
import hashlib
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from check_runtime import APP, CHECK, isolated_run, start
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

STARTED = time.time_ns()


def before_viewer(root):
    # Make the first mark before the desktop even exists. Never point at the
    # user's real viewer, including when the parent shell has a paired session.
    os.environ.pop("IMPASTO_LIVE_FILE", None)
    os.environ.pop("IMPASTO_LIVE", None)
    os.environ["IMPASTO_LIVE_DIR"] = str(root / "live")
    from impasto import Canvas

    doc = Canvas(320, 256)
    doc.fill("#fafafa")
    doc.save(root / "中途加入.photomind")
    return doc


async def check_pixels(process, root):
    import numpy as np
    from impasto import Canvas
    from PIL import Image

    source = Path(__file__).resolve().parents[1] / "experiments/finals/quiet-whale/whale.png"
    with Image.open(source) as file:
        original = file.convert("RGB")
    doc = Canvas(*original.size)
    doc.fill("white")
    doc.write(original)
    path = root / "像素鲸.photomind"
    doc.save(path)
    digest = hashlib.sha256(path.read_bytes()).digest()
    result = await asyncio.to_thread(process.wait, 65)
    data = json.loads((CHECK / "report.json").read_bytes())
    assert result == 0 and data["ok"], data
    assert hashlib.sha256(path.read_bytes()).digest() == digest
    assert Canvas.open(path).image().convert("RGB").tobytes() == original.tobytes()
    # Measure actual WebView output, not only the backing store or CSS values.
    assert len(data["samples"]) == 9
    for name, (x, y, right, bottom) in data["samples"].items():
        with Image.open(CHECK / ("live-" + name + ".png")) as screenshot:
            screen = np.asarray(screenshot.convert("RGB"))

        # Chromium snaps the composited layer and its parent separately. At
        # fractional DPI find the actual white paper edge within a device pixel
        # of the CSS prediction. Keep every border pixel in the comparison.
        def edge(strip, predicted, last=False):
            white = np.all(strip[predicted - 1 : predicted + 2] == 255, axis=1)
            return predicted - 1 + int(np.flatnonzero(white)[-1 if last else 0])

        row, column = screen[(y + bottom) // 2], screen[:, (x + right) // 2]
        pixels = screen[
            edge(column, y) : edge(column, bottom - 1, True) + 1,
            edge(row, x) : edge(row, right - 1, True) + 1,
        ]
        gray = int(np.count_nonzero(~(np.all(pixels == 0, axis=2) | np.all(pixels == 255, axis=2))))
        print(name, pixels.shape, "interpolated:", gray)
        if name.endswith("-smooth"):
            assert gray, name
        else:
            assert not gray, name
            if name.endswith("-16"):
                assert pixels.shape[1] == round(512 * data["dpr"])
                expected = original.resize(pixels.shape[1::-1], Image.Resampling.NEAREST)
                assert np.array_equal(pixels, np.asarray(expected)), name


async def check_targets(process, root, phase):
    from impasto import live

    # Refuse to launch a non-test instance if an active viewer isn't reused.
    launcher = root / "PhotoMind.exe"
    launcher.touch()
    interpreter = str(APP / "runtime/python.exe")
    writer = """
from impasto import Canvas
import sys
path, color, x, hold = sys.argv[1:]
c = Canvas.open(path)
with c.edit('改稿'):
    c.fill(color)
    c.stroke([(int(x), 12), (int(x)+1, 12)], 'white', 2)
    if hold == 'preview':
        sys.stdin.readline()
c.save()
if hold == 'saved':
    sys.stdin.readline()
"""

    async def new(title):
        project = root / (title + ".photomind")
        cmd = [
            interpreter,
            "-m",
            "impasto",
            "new",
            str(project),
            "32",
            "32",
            "--watch",
            str(launcher),
        ]
        response = json.loads(await asyncio.to_thread(subprocess.check_output, cmd, timeout=15))
        assert response["watch"] == "ready" and response["watchTarget"] == "registered", response
        return response["project"]

    async def paint(path, color, x, hold="", wait=""):
        agent = await asyncio.create_subprocess_exec(
            interpreter, "-c", writer, str(path), color, str(x), hold, stdin=asyncio.subprocess.PIPE
        )
        try:
            if wait:
                await phase(wait)
        finally:
            agent.stdin.close()
            assert await asyncio.wait_for(agent.wait(), 15) == 0

    assert live.watch(timeout=4)
    a = await new("第一幅")
    # A new, unrelated writer cannot claim a reserved waiting tab.
    await asyncio.to_thread(
        subprocess.check_call,
        [
            interpreter,
            "-c",
            "from impasto import Canvas; c=Canvas(24,24); c.fill('orange'); c.save('else.photomind')",
        ],
        cwd=root,
        timeout=15,
    )
    await phase("reserved")
    await paint(a, "#102030", 5)
    await phase("finished")
    second = await new("第二幅")
    await phase("registered")
    await paint(second, "#324050", 20, "preview", "preview")
    await phase("reopen")
    await paint(second, "#426080", 24)
    await phase("again")
    await paint(second, "#527090", 28)
    await phase("pinned")
    third = await new("第三幅")
    # Keep this writer alive across the fourth request.
    running = asyncio.create_task(paint(third, "#638090", 10, "saved", "parallel"))
    try:
        await phase("other")
        await paint(await new("第四幅"), "#749090", 12)
        await running
    finally:
        if not running.done():
            running.cancel()
            await asyncio.gather(running, return_exceptions=True)
    result = await asyncio.to_thread(process.wait, 40)
    data = json.loads((CHECK / "report.json").read_bytes())
    assert result == 0 and data["ok"], data
    print(
        "OK. Targeted waiting, sequential edits, first unsaved mark, pins and concurrent writers."
    )


async def check(process, fixture, collaboration, scene, drawing):
    async def phase(name):
        clock = time.monotonic()
        signal = CHECK / f"live-{name}-{process.pid}.json"
        while time.monotonic() - clock < 60 and process.poll() is None:
            if signal.exists() and signal.stat().st_mtime_ns >= STARTED:
                try:
                    item = json.loads(signal.read_bytes())
                except PermissionError:
                    # A scanner can briefly hold even an atomically renamed file.
                    await asyncio.sleep(0.025)
                    continue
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
    if drawing is not None:
        # This separate installed producer must save, but never advertise.
        await asyncio.to_thread(
            subprocess.run,
            [
                str(APP / "runtime/python.exe"),
                "-c",
                "from impasto import Canvas; c=Canvas(32,32); c.fill('red'); c.save('offline.photomind')",
            ],
            cwd=root,
            env={**os.environ, "IMPASTO_LIVE": "0"},
            check=True,
            timeout=15,
        )
        assert (root / "offline.photomind").exists()
        drawing.stroke([(60, 190), (260, 190)], "#ea7147", 50)
        drawing.save()
        await phase("joined")
        with drawing.edit("继续绘画"):
            drawing.stroke([(60, 190), (260, 190)], "#235ea2", 32)
            await phase("later")
        drawing.save()
        result = await asyncio.to_thread(process.wait, 40)
        data = json.loads((CHECK / "report.json").read_bytes())
        assert result == 0 and data["ok"], data
        print("OK. Default mid-drawing join, subsequent unsaved marks and explicit offline mode.")
        return
    rendezvous = root / "live"
    os.environ.pop("IMPASTO_LIVE_FILE", None)
    env = {"IMPASTO_LIVE": "1", "IMPASTO_LIVE_DIR": str(rendezvous)}
    os.environ.update(env)
    if scene == "pixels":
        await check_pixels(process, root)
        return
    if scene == "targets":
        await check_targets(process, root, phase)
        return
    from impasto import Canvas, ConflictError, live

    assert live.watch(timeout=4), "viewer never became ready"
    if collaboration:
        from impasto import DrawingStopped

        # Nested live save without an exported PNG must retain its in-memory preview.
        project = root / "另存" / "客户端" / "作品" / "潮汐.photomind"
        project.parent.mkdir(parents=True)
        doc = Canvas(640, 400)
        doc.fill("#2c4651")
        doc.layer("近景")
        doc.save(project)
        await phase("older")
        doc.stroke([(100, 120), (300, 250)], "#ea7147", 22)
        doc.save(project)
        saved = doc.version
        try:
            with doc.edit("模拟绘画中的未保存笔触"):
                doc.stroke([(40, 20), (480, 180)], "#abcdef", 18)
                await phase("guest")
                assert live.watch(timeout=2), "second writer cannot rendezvous"
                extra = Canvas(110, 75)
                extra.fill("teal")
                extra.save(root / "另一幅.photomind")
                await phase("forked")
                copies = list(root.glob("*副本*.photomind"))
                assert len(copies) == 1 and Canvas.open(copies[0]).version != saved
                assert Canvas.open(project).version == saved, "editing the fork changed the source"
                await phase("stopped")
                doc.stroke([(21, 51)], "#2244cc", 10)
        except DrawingStopped:
            pass
        else:
            raise AssertionError("revoked producer could still write")
        assert doc.version == saved
        await phase("taken")
        assert Canvas.open(project).version != saved
        # Keep this producer alive while more than eight projects publish frames.
        parked = []
        for i in range(live._LIMIT):
            other = Canvas(16, 16)
            parked.append(other)
            other.fill("teal")
            other.save(
                root / ("第九幅.photomind" if i == live._LIMIT - 1 else f"other{i}.photomind")
            )
        try:
            doc.save()
        except DrawingStopped:
            pass
        else:
            raise AssertionError("writer overwrote the human edit")
        await phase("four-tabs")
        # Count actual producer renders, not how many WebView repaints occur.
        calls = []
        original = live._Preview.pixels

        def record(sink, frame):
            calls.append(Path(frame.path).stem)
            return original(sink, frame)

        live._Preview.pixels = record
        try:
            await asyncio.sleep(live._PULSE * 3.5)
            idle = calls.copy()
            print("Four open watches, idle pixel requests", len(idle), flush=True)
            parked[1].fill("purple")
            parked[1].save()
            await phase("caught-up")
            assert "other1" in calls[len(idle) :]
        finally:
            live._Preview.pixels = original
        await phase("return-ready")
        resumed = Canvas.open(project)
        resumed.layer("续画")
        resumed.stroke([(25, 192), (340, 230)], "#697e71", 11)
        resumed.save()
        await phase("confirming")
        resumed.stroke([(22, 158), (267, 210)], "#9aa993", 6)
        resumed.save()
        await phase("returned")
        assert Canvas.open(project).version == resumed.version
        await phase("review-issued")
        (work,) = project.parent.glob("review-*.photomind")
        # A separate installed SDK opens the working file and exits before review.
        await asyncio.to_thread(
            subprocess.run,
            [
                str(APP / "runtime/python.exe"),
                "-X",
                "utf8",
                "-c",
                (
                    "import sys; from impasto import Canvas; d=Canvas.open(sys.argv[1]);"
                    "d.stroke([(50,55)],'orange',18,layer='续画');d.save();"
                    "d.stroke([(72,64)],'gold',18,layer='续画');d.save()"
                ),
                str(work),
            ],
            env={**os.environ, "IMPASTO_LIVE": "0"},
            check=True,
            timeout=15,
        )
        ready = Canvas(16, 16)
        ready.save(root / "交回标记.photomind")
        await phase("review-saved")
        final_doc = Canvas.open(project)
        assert final_doc.image().tobytes() == Canvas.open(work).image().tobytes()
        assert final_doc.undo() == resumed.version
        result = await asyncio.to_thread(process.wait, 35)
        assert not idle, f"Unchanged background canvases were repainted: {idle}"
        data = json.loads((CHECK / "report.json").read_bytes())
        assert result == 0 and data["ok"], data
        print(
            "OK. Plugin reload, edit lock, saved fork, stop, human undo/redo and return to Agent."
        )
        return
    if fixture:
        # Exercise the real saved project on a disposable branch. Do not replay
        # any of the scripts that originally created it or write to the original.
        source = Canvas.open(fixture)
        moves = len(source.recent_versions(5)) - 1
        assert moves > 0, "use a multi-revision painting"
        final_id = source.version
        live._ENABLED = False
        try:
            for _ in range(moves):
                source.undo()
        finally:
            live._ENABLED = True
        copy = root / fixture.name
        source.save(copy)
        await phase("prior")
        await asyncio.to_thread(
            subprocess.run,
            [
                str(APP / "runtime/python.exe"),
                "-I",
                "-B",
                "-X",
                "utf8",
                "-c",
                (
                    "import sys;from impasto import Canvas;c=Canvas.open(sys.argv[1]);"
                    "[c.redo() for _ in range(int(sys.argv[2]))];c.save(sys.argv[1])"
                ),
                str(copy),
                str(moves),
            ],
            timeout=60,
            check=True,
        )
        await phase("delivered")
        assert await asyncio.to_thread(process.wait, 60) == 0
        data = json.loads((CHECK / "report.json").read_bytes())
        assert data["ok"] and data["final"]["revision"] == final_id
        # Derive both expected images directly from the saved revision. For
        # transparency the browser's premultiplied pixels can round differently.
        snapshot = Canvas.open(copy).snapshot()
        assert data["editorSize"] == list(snapshot.size)
        pixels = snapshot.read()
        if pixels[..., 3].min() == 255:
            assert hashlib.sha256(pixels.tobytes()).hexdigest() == data["editorHash"]
        scale = min(1, live._MAX_SIDE / max(snapshot.size))
        size = tuple(max(1, round(n * scale)) for n in snapshot.size)
        assert data["watchSize"] == list(size)
        if size == snapshot.size:
            assert data["watchHash"] == data["editorHash"]
        else:
            preview = snapshot._surface.overview((0, 0, *snapshot.size), size, snapshot.parallel)
            if min(preview[3::4]) == 255:
                assert hashlib.sha256(preview).hexdigest() == data["watchHash"]
        print(
            f"{data['final']['count']} actions, open {data['openMs']} ms, "
            f"settings {data['settingsMs']} ms, RGBA {data['watchHash'][:16]}"
        )
        return
    initial_marker = live._marker()
    assert live._ENABLED and initial_marker
    # A malformed local client must not block the real drawing process.
    bad = live._connect(initial_marker)
    try:
        os.write(bad, b"\xff\xff\xff\xff")
    finally:
        os.close(bad)
    project = root / "码头.photomind"
    # Simulate projects filed by external writers, never opened by the desktop.
    previous = live._ENABLED
    try:
        live._ENABLED = False
        blank = Canvas(64, 48)
        blank.fill("#395273")
        for i in range(48):
            folder = root / "Codex" / f"岸线{i}"
            folder.mkdir(parents=True)
            saved = folder / f"岸线{i}.photomind"
            blank.save(saved)
            blank.image().save(saved.with_suffix(".png"))
            os.utime(saved, (1700000000 + i, 1700000000 + i))
    finally:
        live._ENABLED = previous
    started = time.monotonic()
    receipt = json.loads(
        await asyncio.to_thread(
            subprocess.check_output,
            [
                str(APP / "runtime/python.exe"),
                "-m",
                "impasto",
                "new",
                str(project),
                "640",
                "400",
                "--watch",
                str(APP / "PhotoMind.exe"),
            ],
            timeout=15,
        )
    )
    assert receipt["watch"] == "ready" and Path(receipt["project"]) == project
    doc = Canvas.open(project)
    print(
        f"CLI to writable canvas (armed): {round((time.monotonic() - started) * 1000)} ms",
        flush=True,
    )
    original = doc.version
    with doc.edit("起稿"):
        doc.fill("white")
        doc.layer("灯火")
        doc.stroke([(70, 190), (355, 190)], "#ea7147", 64)
        await phase("first")
        assert not live.watch(timeout=0)
        assert Canvas.open(project).version == doc.version == original
        doc.stroke([(70, 190), (355, 190)], "#235ea2", 42)
        await phase("second")
        assert Canvas.open(project).version == doc.version == original
    committed = doc.version
    try:
        with doc.edit("逐笔验证"):
            doc.strokes([[(x, 80), (x, 120)] for x in range(50, 450, 50)], "gold", 12)
            await phase("strokes")
            # A single 40 ms refresh used to swallow almost an entire rush of
            # individual calls. Wait only after submitting all marks.
            for x in range(542):
                doc.stroke([(40 + x, 250), (40 + x, 300)], "#614796", 1)
            await phase("burst")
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
    # Keep the original locked even without plugins. Release this SDK session
    # before editing by hand, then check that other writers don't steal focus.
    await phase("editor-held")
    live._finish()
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
        # A scanner can retain a shared handle after the owner closes the marker.
        # Disabling discovery must still hide the old name before the next scan.
        reader = os.fdopen(live._open_existing(str(rendezvous / initial_marker), 7, 0), "r+b")
    with reader:
        await phase("disabled")
        assert not (rendezvous / initial_marker).exists()
    await phase("restart")
    assert live._marker() and live._marker() != initial_marker
    assert not list(rendezvous.glob(".*.closed")), "retired marker leaked after reader exited"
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
    second = command("apply", "--base", initial["revision"], color="#235ea2")
    await phase("cli-last")
    # A long-lived SDK writer keeps advertising the previous save while a
    # different process picks up the same file. Its pulses must not steal it back.
    shared = Canvas.open(cli_file)
    shared.stroke([(160, 190)], "#d45022", 36)
    shared.save(cli_file)
    await phase("overlap")
    next_save = command("apply", "--base", shared.version, color="#14283c")
    await phase("handover")
    shared.stroke([(160, 190)], "#ffffff", 32)
    try:
        shared.save(cli_file)
    except ConflictError:
        pass
    else:
        raise AssertionError("stale writer unexpectedly saved")
    await asyncio.sleep(0.6)
    current = Canvas.open(cli_file)
    current.undo()
    current.save(cli_file)
    await phase("undo")
    current.save(root / "副本.impasto")
    await phase("copy")
    # Lose the pipe after the next save announcement but before any pixels.
    latest = Canvas.open(cli_file)
    assert latest.version == shared._live_saved
    live._ENABLED = False
    try:
        latest.fill("#663399")
        latest.save(cli_file)
    finally:
        live._ENABLED = True
    dropped = live._capture(latest, "saved")
    dropped.serial = 1
    fd = live._connect(live._marker())
    try:
        live._write(fd, dropped.header())
        assert os.read(fd, 1) in (b"\x01", b"\x02", b"\x04")
    finally:
        os.close(fd)
    await phase("interrupted")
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
    assert data["cli"]["revision"] == second["revision"]
    assert data["handover"]["revision"] == next_save["revision"]
    assert data["undo"]["revision"] == shared._live_saved
    assert data["recovered"] == latest.version == Canvas.open(cli_file).version
    assert data["cold"]["revision"] == Canvas.open(scene).version
    assert Canvas.open(project).version == committed
    assert not live._marker()
    print(
        "OK. Unsaved pixels, pause, rollback, MCP trial, final frame, dirty tab and reconnect verified.",
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    scenario = parser.add_mutually_exclusive_group()
    scenario.add_argument("--project", type=Path)
    scenario.add_argument("--collaboration", action="store_true")
    scenario.add_argument("--discovery", dest="scene", action="store_const", const="discovery")
    scenario.add_argument("--pixels", dest="scene", action="store_const", const="pixels")
    scenario.add_argument("--targets", dest="scene", action="store_const", const="targets")
    options = parser.parse_args()
    fixture = options.project
    with isolated_run(plugins=options.collaboration) as root:
        drawing = before_viewer(root) if options.scene == "discovery" else None
        app = start(
            *(["--watch"] if fixture else []),
            LIVE=1,
            PERF=int(bool(fixture)),
            COLLABORATION=int(options.collaboration),
            SCENE=options.scene or "",
        )
        try:
            asyncio.run(check(app, fixture, options.collaboration, options.scene, drawing))
        finally:
            if app.poll() is None:
                app.terminate()
                app.wait(timeout=10)
