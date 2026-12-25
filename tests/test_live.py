"""Desktop preview must be independent of saves, retries and the caller's renderer."""

import json
import os
import struct
import threading
from itertools import pairwise
from types import SimpleNamespace

import pytest
from impasto import Canvas, ConflictError, live
from impasto.bridge import Workspace


@pytest.fixture
def frames(monkeypatch):
    captures = []
    sink = SimpleNamespace(put=captures.append)
    monkeypatch.setattr(live, "_ENABLED", True)
    monkeypatch.setattr(live, "_get_sender", lambda: sink)
    return captures


def header(frame):
    data = frame.header()
    assert struct.unpack("<I", data[:4])[0] == len(data) - 4
    assert frame.header() is data
    return json.loads(data[4:])


def rgba(frame):
    size, pixels = live._raster(live._LiveRenderer(*frame.size), frame)
    assert len(pixels) == size[0] * size[1] * 4
    return bytes(pixels)


def test_nonblocking_undo_trial_and_save_metadata(tmp_path, frames):
    c = Canvas(48, 32)
    path = tmp_path / "海风.impasto"
    c.save(path)
    stat = path.stat()
    assert header(frames[-1])["fileStamp"] == f"{stat.st_mtime_ns // 100}-{stat.st_size}"
    version = c.version
    with c.edit("底色"):
        lower = c.active
        upper = c.layer("高光")
        c.fill("orange", layer=lower)
        orange = frames[-1]
        c.fill("teal", layer=upper)
        teal = frames[-1]
        c.configure(upper, visible=False)
        c.fill("white", layer=lower)
        white = frames[-1]
    assert c._live_preview is None
    assert orange.state.nodes[lower] is teal.state.nodes[lower]
    assert teal.state.nodes[upper] is not white.state.nodes[upper]
    assert header(orange)["layer"] == "Paint"
    assert [header(f)["count"] for f in (orange, teal, white)] == [1, 2, 3]
    assert [rgba(f)[:4] for f in (orange, teal, white)] == [
        bytes((255, 165, 0, 255)),
        bytes((0, 128, 128, 255)),
        bytes((255, 255, 255, 255)),
    ]
    assert white.revision == version and frames[-1].revision == c.version
    assert Canvas.open(path).version == version
    assert header(white)["saved"] and white.status == "preview"
    assert "fileStamp" not in header(white) and "fileStamp" not in header(frames[-1])
    assert frames[-1].status == "committed" and frames[-1].path == str(path.resolve())
    copy = c.draft()
    copy.fill("black")
    assert frames[-1].status == "trial" and frames[-1].key != orange.key
    assert not frames[-1].saved
    copy.save(tmp_path / "branch.impasto")
    copy.fill("navy")
    assert frames[-1].status == "committed" and frames[-1].saved
    c.undo()
    assert frames[-1].status == "saved" and frames[-1].revision == version
    c.redo()
    c.save(path)
    assert frames[-1].status == "saved" and frames[-1].revision == c.version
    other = Canvas(9, 7)
    with pytest.raises(ConflictError):
        other.save(path)
    assert frames[-1].status == "unsaved" and not frames[-1].saved


def test_generations_order_saves_even_after_undo_and_stale_writes(tmp_path, frames):
    file = tmp_path / "winter.impasto"
    a = Canvas(32, 40)
    a.fill("orange")
    a.save(file)
    initial = header(frames[-1])
    b = Canvas.open(file)
    b.fill("blue")
    b.save(file)
    second = header(frames[-1])
    a.fill("white")
    with pytest.raises(ConflictError):
        a.save(file)
    assert header(frames[-1])["generation"] == initial["generation"] == 1
    a.undo()
    published = header(frames[-1])
    assert published["fileStamp"] == initial["fileStamp"] != second["fileStamp"]
    b.undo()
    b.save(file)
    undone = header(frames[-1])
    assert undone["revision"] == initial["revision"]
    assert undone["count"] < second["count"]
    assert undone["generation"] == second["generation"] + 1 == 3
    b.save(tmp_path / "copy.impasto")
    assert header(frames[-1])["generation"] == 1
    assert Canvas.open(file)._live_generation == 3


def test_batch_tail_sealed_pages_rollbacks_and_idempotent_retries(frames):
    c = Canvas(48, 32)
    lower = c.active
    c.layer("上层")
    with c.batch("waves", layer=lower, request_id="1"):
        for i in range(275):
            c.stroke([(i % 41, 9)], "#314755", 4)
    early, full, late = frames[1], frames[129], frames[-2]
    assert all(f.state is early.state for f in (full, late))
    assert [header(f)["count"] for f in (early, full, late)] == [1, 129, 275]
    assert header(late)["layer"] == "Paint"
    assert [f.snapshot().nodes[lower].count for f in (early, full, late)] == [1, 129, 275]
    assert rgba(late) == c.read().tobytes() and rgba(early) != rgba(full)
    n = len(frames)
    with c.batch("waves", layer=lower, request_id="1") as receipt:
        for i in range(275):
            c.stroke([(i % 41, 9)], "#314755", 4)
    assert receipt.replayed and len(frames) == n
    before = c.version
    with pytest.raises(RuntimeError), c.batch("stop"):
        c.fill("red")
        raise RuntimeError("cancel")
    assert frames[-1].status == "rollback" and frames[-1].revision == before
    assert rgba(frames[-1]) == c.read().tobytes()
    assert rgba(frames[-2]) != rgba(frames[-1])


def test_mcp_trial_accept_and_failed_guard_restore_saved_pixels(frames, tmp_path):
    w = Workspace(tmp_path, source="MCP")
    file = "pier.impasto"
    base = w.create(file, 64, 48)["revision"]
    commands = [{"op": "stroke", "color": "#ffeedd", "size": 10, "path": [[40, 32]]}]
    proposal, _ = w.preview_edit(file, base, {"try": commands})
    trial = frames[-1]
    assert trial.status == "trial" and trial.source == "MCP" and trial.saved
    assert w.info(file)["revision"] == base
    reply = w.apply(file, base, {"accept": proposal["trial"]})
    saved = frames[-1]
    assert saved.status == "saved" and saved.revision == trial.revision == reply["revision"]
    assert saved.key == trial.key and rgba(saved) == rgba(trial)
    commands[0]["color"] = "#123456"
    with pytest.raises(ConflictError, match="outside"):
        w.apply(file, saved.revision, commands, within=[0, 0, 12, 12])
    assert frames[-1].status == "failed" and frames[-1].revision == saved.revision
    assert rgba(frames[-1]) == rgba(saved) == w.open(file).read().tobytes()


def test_receiver_failure_does_not_participate_in_commit_or_autosave(tmp_path, monkeypatch):
    def fail(*args):
        raise OSError("closed")

    monkeypatch.setattr(live, "_ENABLED", True)
    monkeypatch.setattr(live, "_get_sender", fail)
    c = Canvas(25, 25)
    with c.edit():
        c.fill("blue")
        c.stroke([(12, 12)], "red", 5)
    path = tmp_path / "a.impasto"
    c.save(path)
    assert Canvas.open(path).version == c.version
    assert not c._renderer.stats["full"]
    monkeypatch.setattr(live, "_ENABLED", False)
    monkeypatch.setattr(live, "_get_sender", lambda: pytest.fail("live is disabled"))
    c.undo()
    c.save(path)


def test_discovery_ignores_directories_and_foreign_files(tmp_path, monkeypatch):
    monkeypatch.setenv("IMPASTO_LIVE_DIR", str(tmp_path))
    (tmp_path / "other").write_text("anything")
    (tmp_path / (live._PREFIX + "a" * 32)).mkdir()
    (tmp_path / (live._PREFIX + "g" * 32)).touch()
    (tmp_path / (live._PREFIX + "b" * 33)).touch()
    assert live._marker() is None
    valid = tmp_path / (live._PREFIX + "c" * 32)
    valid.touch()
    assert live._marker() == valid.name
    valid.unlink()
    assert live._marker() is None


def test_new_watch_reuses_waiting_tab_without_empty_frame(tmp_path, monkeypatch, frames):
    from impasto.cli import invoke, parser

    monkeypatch.delenv("IMPASTO_LIVE_FILE", raising=False)
    monkeypatch.setenv("IMPASTO_LIVE_DIR", str(tmp_path))
    exe = tmp_path / "PhotoMind.exe"
    exe.touch()
    (tmp_path / (live._PREFIX + "a" * 32)).write_bytes(b"0")
    path = tmp_path / "新画.photomind"
    args = vars(parser().parse_args(["new", str(path), "80", "60", "--watch", str(exe)]))
    result = invoke(args.pop("command"), args)
    assert result["watch"] == "ready" and result["watchTarget"] == "unconfirmed" and not frames
    doc = Canvas.open(result["project"])
    assert doc.version == result["revision"]
    doc.fill("red")
    assert frames


def test_registered_new_project_does_not_launch_or_send_the_blank(tmp_path, monkeypatch, frames):
    monkeypatch.delenv("IMPASTO_LIVE_FILE", raising=False)
    monkeypatch.setenv("IMPASTO_LIVE_DIR", str(tmp_path))
    marker = tmp_path / (live._PREFIX + "c" * 32)
    marker.touch()  # existing viewer with a selected canvas, no waiting bit
    exe = tmp_path / "PhotoMind.exe"
    exe.touch()
    path = tmp_path / "画布.photomind"
    registered = []

    def reserve(name, project):
        assert path.exists()
        registered.append((name, project))
        return True

    def create():
        Canvas(32, 32).save(path)
        return {"project": str(path)}

    monkeypatch.setattr(live, "_register_target", reserve)
    result = live.start_project(create, exe)
    assert result["watch"] == "ready" and result["watchTarget"] == "registered"
    assert registered == [(marker.name, str(path))] and not frames


@pytest.mark.parametrize("reply", [b"W", b"", b"\x01"])
def test_target_control_packet_is_distinct_from_paint(monkeypatch, reply):
    packets, closed = [], []
    path = r"C:\art\入夜.photomind"
    monkeypatch.setattr(live, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(live, "_connect", lambda name: 7)

    def send(fd, data):
        packets.append(data)
        return len(data)

    pipe = SimpleNamespace(write=send, read=lambda fd, size: reply, close=closed.append)
    monkeypatch.setattr(live, "os", pipe)
    assert live._register_target("pipe", path) == (reply == b"W")
    assert len(packets) == 1 and closed == [7]
    packet = packets[0]
    assert struct.unpack("<i", packet[:4])[0] == -len(packet[4:])
    assert json.loads(packet[4:]) == path


def test_start_checks_save_first_and_keeps_project_on_launch_failure(tmp_path, monkeypatch):
    import subprocess

    monkeypatch.setattr(live, "_ENABLED", True)
    monkeypatch.delenv("IMPASTO_LIVE_FILE", raising=False)
    monkeypatch.setenv("IMPASTO_LIVE_DIR", str(tmp_path))
    exe = tmp_path / "PhotoMind.exe"
    exe.touch()
    launches = []

    def launch(*args, **kwargs):
        launches.append(args)
        return SimpleNamespace(poll=lambda: 1)

    monkeypatch.setattr(subprocess, "Popen", launch)

    def denied():
        raise PermissionError("denied")

    with pytest.raises(PermissionError):
        live.start_project(denied, exe)
    assert not launches and not live._preparing.get()
    result = live.start_project(lambda: {"project": "saved.photomind"}, exe)
    assert result["watch"] == "unavailable" and result["project"] == "saved.photomind"
    assert len(launches) == 1


def test_watch_only_waits_for_an_armed_visible_tab(tmp_path, monkeypatch):
    monkeypatch.setenv("IMPASTO_LIVE_DIR", str(tmp_path))
    monkeypatch.delenv("IMPASTO_LIVE_FILE", raising=False)
    monkeypatch.setattr(live, "_ENABLED", True)
    marker = tmp_path / (live._PREFIX + "d" * 32)
    marker.touch()
    assert not live.watch(timeout=0)
    marker.write_bytes(b"\0")
    assert live.watch(timeout=0)
    monkeypatch.setenv("IMPASTO_LIVE_FILE", "paired")
    assert not live.watch(timeout=0)
    with pytest.raises(ValueError):
        live.watch(timeout=float("nan"))


def test_session_marker_only_fills_missing_default_discovery(tmp_path, monkeypatch):
    from multiprocessing import shared_memory

    signal = bytearray(b"\x01" + b"a" * 32)
    closed = []

    def attach(*, name):
        assert name == r"Local\PhotoMind-Live-v1"
        return SimpleNamespace(buf=signal, close=lambda: closed.append(True))

    monkeypatch.setattr(shared_memory, "SharedMemory", attach)
    monkeypatch.setattr(live, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.delenv("IMPASTO_LIVE_DIR", raising=False)
    assert live._marker() == live._PREFIX + "a" * 32
    assert live._marker(ready=True) is None
    signal[0] = 2
    assert live._marker(ready=True) == live._PREFIX + "a" * 32
    signal[0] = 0
    assert live._marker() is None
    signal[0] = 2
    signal[1] = ord("/")
    assert live._marker() is None
    signal[1] = ord("a")
    folder = tmp_path / "PhotoMind" / "live"
    folder.mkdir(parents=True)
    marker = folder / (live._PREFIX + "b" * 32)
    marker.write_bytes(b"1")
    assert live._marker(ready=True) == marker.name
    monkeypatch.setenv("IMPASTO_LIVE_DIR", str(tmp_path))
    assert live._marker() is None
    assert len(closed) == 5


def test_watch_allows_slow_portable_start_without_relaunch(tmp_path, monkeypatch):
    import subprocess

    exe = tmp_path / "PhotoMind.exe"
    exe.touch()
    monkeypatch.setattr(live, "_ENABLED", True)
    monkeypatch.delenv("IMPASTO_LIVE_FILE", raising=False)
    clock = SimpleNamespace(now=0.0)
    clock.monotonic = lambda: clock.now
    clock.sleep = lambda delay: setattr(clock, "now", clock.now + delay)
    monkeypatch.setattr(live, "time", clock)
    monkeypatch.setattr(live, "_marker", lambda *, ready: ready and clock.now >= 12)
    launches = []

    def launch(command, *, cwd):
        launches.append(command)
        return SimpleNamespace(poll=lambda: 0)  # Portable stub already exited.

    monkeypatch.setattr(subprocess, "Popen", launch)
    assert not live.watch()
    assert clock.now == 8
    clock.now = 0
    assert live.watch(exe)
    assert launches == [[exe, "--watch"]]
    clock.now = 0
    assert not live.watch(exe, timeout=1)
    assert clock.now == 1


def test_watch_arms_the_requested_desktop_before_the_first_stroke(tmp_path, monkeypatch):
    import subprocess

    monkeypatch.setenv("IMPASTO_LIVE_DIR", str(tmp_path))
    monkeypatch.delenv("IMPASTO_LIVE_FILE", raising=False)
    monkeypatch.setattr(live, "_ENABLED", True)
    exe = tmp_path / "安装 目录" / "PhotoMind.exe"
    exe.parent.mkdir()
    exe.touch()
    launched = []

    def launch(command, *, cwd):
        launched.append((command, cwd))
        (tmp_path / (live._PREFIX + "a" * 32)).write_bytes(b"\0")

    monkeypatch.setattr(subprocess, "Popen", launch)
    assert live.watch(exe, timeout=0)
    assert launched == [([exe, "--watch"], exe.parent)]
    other = tmp_path / "other.exe"
    other.touch()
    with pytest.raises(ValueError):
        live.watch(other, timeout=0)
    assert len(launched) == 1


@pytest.mark.parametrize(
    ("errors", "delivered"),
    [([231, 2], True), ([2] * 5, False), ([5], False)],
)
def test_live_handoff_retries_only_transient_pipe_failures(monkeypatch, errors, delivered):
    monkeypatch.setattr(threading.Thread, "start", lambda _: None)
    sender = live._Sender(live._PREFIX + "retry")
    frame = live._capture(Canvas(8, 8), "saved")
    sender.put(frame)
    seen = []
    monkeypatch.setattr(live.time, "sleep", lambda _: None)

    def connect(name):
        assert name == sender.name
        if errors:
            exc = OSError()
            exc.winerror = errors.pop(0)
            raise exc
        return os.open(os.devnull, os.O_RDONLY)

    monkeypatch.setattr(live, "_connect", connect)
    monkeypatch.setattr(sender, "_serve", lambda _: seen.extend(sender.frames.values()))
    sender._run()
    assert not errors and seen == ([frame] if delivered else [])


def test_short_edit_coalesces_initial_commit_before_cold_render(tmp_path, frames, monkeypatch):
    doc = Canvas(32, 24)
    doc.fill("orange")
    doc.save(tmp_path / "coalesce.photomind")
    doc.fill("blue")
    commit = frames[-1]
    doc.save()
    saved = frames[-1]
    assert commit.saved and commit.status == "committed" and saved.status == "saved"
    monkeypatch.setattr(threading.Thread, "start", lambda _: None)
    sender = live._Sender("test")
    sender.put(commit)
    waits = []

    def before_first_frame(timeout):
        waits.append(timeout)
        sender.put(saved)
        sender.close()

    monkeypatch.setattr(sender.changed, "wait", before_first_frame)
    assert list(sender._updates()) == [[saved]]
    assert waits == pytest.approx([live._NATURAL_INTERVAL])


@pytest.mark.parametrize(
    "active,duration,progress,expected",
    [(True, 29, True, 29), (False, 200, False, 1.5), (True, 200, False, 12), (True, 200, True, 90)],
)
def test_exit_waits_only_for_active_composition(monkeypatch, active, duration, progress, expected):
    # Model a slow last composite, a blocked reader, a stalled render and an
    # endless stream. No actual wall-clock delay or worker thread.
    elapsed = 0.0
    monkeypatch.setattr(live, "time", SimpleNamespace(monotonic=lambda: 100 + elapsed))
    monkeypatch.setattr(threading.Thread, "start", lambda _: None)
    sender = live._Sender("test")
    monkeypatch.setattr(live, "_sender", sender)
    sender.painting = active
    if active:
        sender._progress()

    def advance(timeout):
        nonlocal elapsed
        assert 0 < timeout <= 1.5
        elapsed = min(duration, elapsed + timeout)
        if progress:
            sender._progress()

    sender.thread = SimpleNamespace(is_alive=lambda: elapsed < duration, join=advance)
    live._finish()
    assert sender.closed and elapsed == pytest.approx(expected)


def test_writer_only_serves_selected_frames(monkeypatch):
    c = Canvas(32, 25)
    c.fill("blue")
    frame = live._capture(c, "committed")
    sent = []
    monkeypatch.setattr(live, "_write", lambda _, buf: sent.append(buf))
    reply = iter([b"\0", b"\1"])
    monkeypatch.setattr(os, "read", lambda *_: next(reply))

    def updates():
        frame.sent = threading.Event()
        yield [frame]
        assert frame.sent.is_set()
        assert sent == [frame.header()]
        frame.sent.clear()
        yield [frame]
        assert frame.sent.is_set()

    fake = SimpleNamespace(_updates=updates, stepping=None, _progress=lambda: None)
    live._Sender._serve(fake, 0)
    assert sent == [frame.header(), frame.header(), struct.pack("<II", 32, 25), c.read().tobytes()]


def test_latest_wins_bounded_work_and_inactive_renderers(monkeypatch):
    monkeypatch.setattr(threading.Thread, "start", lambda _: None)
    sender = live._Sender("test")
    for _ in range(live._LIMIT + 1):
        c = Canvas(16, 16)
        sender.put(live._capture(c, "committed"))
    c.fill("white")
    sender.put(live._capture(c, "committed"))
    assert len(sender.frames) == live._LIMIT
    assert sender.frames[c._doc_id].revision == c.version
    assert sender.frames[c._doc_id].serial == live._LIMIT + 2
    assert c._renderer.cached_bytes == 0
    sender.close()
    assert len(list(sender._updates())) == 1


@pytest.mark.skipif(os.name != "nt", reason="Windows file pairing")
def test_pairing_refuses_other_paths_and_invalid_signature(tmp_path, monkeypatch):
    marker = tmp_path / (".photomind-" + "c" * 32 + ".pmlive")
    assert live._pair_signature(str(marker)) == b"PMLIVE01" + b"c" * 32
    for path in (
        tmp_path / "project.impasto",
        str(marker) + ":stream",
        r"\\server\share\\" + marker.name,
        marker.name,
    ):
        with pytest.raises(ValueError):
            live._pair_signature(str(path))
    marker.write_bytes(bytes(68))
    c = Canvas(32, 32)
    frame = live._capture(c, "saved")
    frame.serial = 1
    fake = SimpleNamespace(
        name=str(marker), _progress=lambda: None, _updates=lambda: iter([[frame]])
    )
    with pytest.raises(ValueError):
        live._Sender._file(fake, live._pair_signature(str(marker)))
    assert marker.read_bytes() == bytes(68)


@pytest.mark.skipif(os.name != "nt", reason="Windows file pairing")
def test_workspace_rejects_late_previous_save(tmp_path, frames):
    marker = tmp_path / (".photomind-" + "e" * 32 + ".pmlive")
    signature = live._pair_signature(str(marker))
    marker.write_bytes(signature + bytes(28))
    c = Canvas(24, 20)
    c.fill("orange")
    c.save(tmp_path / "shared.impasto")
    first = frames[-1]
    c.fill("blue")
    c.save(tmp_path / "shared.impasto")
    second = frames[-1]
    for frame in [second, first]:
        frame.serial = 1
        fake = SimpleNamespace(
            name=str(marker), _progress=lambda: None, _updates=lambda f=frame: iter([[f]])
        )
        live._Sender._file(fake, signature)
        assert marker.read_bytes()[64:] == second.header() + rgba(second)


def test_raster_reuse_for_save_and_trial_but_not_for_batch_tails(tmp_path, frames, monkeypatch):
    preview = live._Preview()
    calls = []
    raster = live._raster

    def counted(renderer, frame):
        calls.append(frame.status)
        return raster(renderer, frame)

    monkeypatch.setattr(live, "_raster", counted)
    with pytest.raises(ValueError):
        c = Canvas(48, 32)
        with c.edit():
            c.fill("red")
            raise ValueError("recover")
    c.fill("blue")
    blue = preview.pixels(frames[-1])
    c.save(tmp_path / "tidal.impasto")
    assert preview.pixels(frames[-1]) is blue and len(calls) == 1
    with c.batch("tide"):
        c.fill("teal")
        teal = preview.pixels(frames[-1])
        c.fill("orange")
        orange = preview.pixels(frames[-1])
    assert orange != teal != blue and len(calls) == 3
    assert preview.pixels(frames[-1]) == orange and len(calls) == 4
    preview.used -= 7
    preview.expire(watching=True)
    assert preview.renderer is not None
    preview.expire()
    assert preview.renderer is preview.previous is preview.result is None
    assert preview.pixels(frames[-1]) == orange and len(calls) == 5


@pytest.mark.parametrize("shutting_down", [False, True])
def test_cold_live_stack_reuses_editor_pass_and_survives_pool_shutdown(monkeypatch, shutting_down):
    from concurrent.futures import ThreadPoolExecutor

    import numpy as np

    doc = Canvas(128, 72)
    doc.fill("#f1ece5")
    doc.layer("hidden", visible=False)
    doc.fill("#e04a17")
    paint = doc.layer("shore")
    paths = [[(3 + i % 111, 4 + i % 62), (8 + i % 111, 4 + i % 62)] for i in range(540)]
    doc.strokes(paths, "#254a8a", 4)
    doc.configure(paint, opacity=0.77, mask=np.full((72, 128), 184, dtype="u1"))
    doc.layer("light", clip=True)
    doc.stroke([(48, 11), (53, 43)], "white", 12)
    doc.layer("wake")
    doc.stroke([(33, 60), (80, 68)], "#ecc999", 4)
    expected = doc.read().tobytes()
    jobs = []
    submit = ThreadPoolExecutor.submit

    def run(pool, *args):
        jobs.append(1)
        if shutting_down:
            raise RuntimeError("cannot schedule new futures after interpreter shutdown")
        return submit(pool, *args)

    monkeypatch.setattr(ThreadPoolExecutor, "submit", run)
    renderer = live._LiveRenderer(*doc._renderer.size)
    frame = live._capture(doc, "saved")
    assert live._raster(renderer, frame)[1] == expected
    assert jobs and renderer.backdrop is not None
    assert renderer.composite is None and renderer.cached_bytes <= renderer.budget
    count = len(jobs)
    assert live._raster(renderer, frame)[1] == expected
    assert len(jobs) == count


def test_new_layer_promotes_live_backdrop(frames):
    c = Canvas(160, 112)
    renderer = live._LiveRenderer(*c._renderer.size)
    c.fill("#abc0ef")
    c.layer("山")
    c.stroke([(18, 35), (140, 20)], "black", 8)
    assert live._raster(renderer, frames[-1])[1] == c.read().tobytes()
    renderer.cache.pop(c._state.roots[0], None)
    renderer.reset_stats()
    c.layer("雾")
    c.stroke([(20, 30), (140, 37)], "white", 18)
    assert live._raster(renderer, frames[-1])[1] == c.read().tobytes()
    assert renderer.stats["operations"] == 1


@pytest.mark.parametrize("budget", [0, 1, 2, 96])
def test_live_lower_cache_matches_full_composition_across_changes(frames, budget, tmp_path):
    import numpy as np

    c = Canvas(160, 112)
    renderer = live._LiveRenderer(*c._renderer.size, cache_mb=budget)

    def compare():
        f = frames[-1]
        assert live._raster(renderer, f)[1] == c.read().tobytes()
        assert renderer.cached_bytes <= renderer.budget <= renderer.limit

    bottom = c.active
    c.fill("#abc0ef")
    c.layer("丘陵")
    c.stroke([(15, 25), (132, 33)], "#b49954", 27)
    c.adjustment("去色", "saturation", 0.25)
    top = c.layer("云")
    c.stroke([(14, 28), (145, 35)], "#658b51", 15, brush="loaded_oil")
    compare()
    backdrop = renderer.backdrop
    renderer.reset_stats()
    c.stroke([(100, 45), (132, 76)], "#e76e0a", 8)
    compare()
    if budget:
        assert backdrop is not None and backdrop is renderer.backdrop
        # Four 128px RGBAf tiles alone use 1 MiB. Their grid and Arc headers
        # leave room for only the backdrop at this exact budget.
        assert renderer.stats["operations"] == (2 if budget == 1 else 1)
    c.configure(top, mask=np.full((112, 160), 155, dtype="u1"), opacity=0.7, mode="screen")
    compare()
    c.configure(top, visible=False)
    compare()
    c.configure(top, visible=True)
    c.configure(bottom, opacity=0.5)
    compare()
    assert backdrop is None or renderer.backdrop is not backdrop
    c.stroke([(10, 10)], "white", 14, layer=bottom)
    compare()
    path = tmp_path / "view.impasto"
    c.save(path)
    compare()
    lower = renderer.backdrop
    c = Canvas.open(path)
    c.stroke([(40, 94), (154, 101)], "#173456", 18)
    compare()
    if budget:
        assert renderer.backdrop is lower
    c.configure(top, clip=True)
    compare()
    assert renderer.backdrop is None
    c.adjustment("对比度", "contrast", 0.75)
    compare()
    c.undo()
    compare()


def test_demo_opt_in_and_timeout(monkeypatch):
    monkeypatch.setattr(threading.Thread, "start", lambda _: None)
    monkeypatch.setenv("IMPASTO_LIVE_SYNC", "1")
    assert not live._Sender("paired").sync
    sender = live._Sender(live._PREFIX + "demo")
    assert sender.sync
    c = Canvas(8, 8)
    monkeypatch.setattr(live, "_get_sender", lambda: sender)
    monkeypatch.setattr(live, "_ENABLED", True)
    waits = []
    monkeypatch.setattr(threading.Event, "wait", lambda self, timeout: waits.append(timeout))
    live.publish(c, "committed")
    live.publish(c, "committed")
    assert waits == [15] and not sender.sync
    assert sender.frames[c._doc_id].sent is None


def collect_steps(sender, doc):
    """Read a burst at display cadence without sleeping or running a viewer."""
    frames = []
    now = sender.samples[0].start
    while sender.samples:
        step = sender._take(now)
        if step:
            frame, remaining = step
            frames.append(frame.before(remaining))
        else:
            frames.append(sender.frames[doc._doc_id])
        now += sender._interval()
    return frames


@pytest.mark.parametrize("natural", [False, True])
def test_follow_strokes_never_waits_for_viewer(monkeypatch, natural):
    monkeypatch.setattr(threading.Thread, "start", lambda _: None)
    sender = live._Sender("test")
    monkeypatch.setattr(live, "_sender", sender)
    monkeypatch.setattr(live, "_get_sender", lambda: sender)
    monkeypatch.setattr(live, "_ENABLED", True)
    monkeypatch.setattr(live, "_INTERVAL", 0)
    c = Canvas(56, 32)
    sender.stepping = c._doc_id
    sender.natural = natural
    paths = [[(x, 3), (x, 28)] for x in range(4, 52, 6)]
    before = c.version
    with c.batch("ink"):
        c.stroke([(2, 2)], "black", 2)
        sender.samples.clear()
        c.strokes(paths, "gold", 3)
        frames = collect_steps(sender, c)
        assert [header(frame)["count"] for frame in frames] == list(range(2, 10))
        assert len({rgba(frame) for frame in frames}) == 8
        for frame, path in zip(frames, paths, strict=True):
            left, top, right, bottom = header(frame)["focus"]
            assert (left + right) / 2 == path[0][0] and top <= 3 and bottom >= 28
    assert header(sender.frames[c._doc_id])["focus"] == header(frames[-1])["focus"]
    assert rgba(frames[-1]) == rgba(sender.frames[c._doc_id])
    c.undo()
    assert c.version == before
    sender.stepping = None
    with c.edit("fast"):
        sender.samples.clear()
        c.strokes(paths, "gold", 3)
        assert not sender.samples
    sender.close()


@pytest.mark.parametrize("batch", [False, True])
def test_natural_burst_spans_sealed_pages_and_edits_without_stale_marks(monkeypatch, batch):
    monkeypatch.setattr(threading.Thread, "start", lambda _: None)
    sender = live._Sender("test")
    monkeypatch.setattr(live, "_get_sender", lambda: sender)
    monkeypatch.setattr(live, "_ENABLED", True)
    doc = Canvas(560, 40)
    sender.stepping = doc._doc_id
    paths = [[(x, 8), (x, 32)] for x in range(6, 548)]
    with doc.batch("marks") if batch else doc.edit("marks"):
        if batch:
            doc.strokes(paths, "gold", 2)
        else:
            for path in paths:
                doc.stroke(path, "gold", 2)
    assert 1 <= len(sender.samples) <= sender.samples.maxlen
    frames = collect_steps(sender, doc)
    counts = [header(frame)["count"] for frame in frames]
    assert counts[:12] == list(range(1, 13)) and counts[-1] == len(paths)
    assert max(b - a for a, b in pairwise(counts)) <= 2
    assert counts == sorted(set(counts)) and any(180 <= n <= 360 for n in counts)
    assert len(frames) <= 1 + live._NATURAL_LAG / sender._interval()
    assert all(a.serial < b.serial for a, b in pairwise(frames))
    for frame, count in zip(frames, counts, strict=True):
        left, _, right, _ = header(frame)["focus"]
        assert (left + right) / 2 == paths[count - 1][0][0]
    assert rgba(frames[-1]) == doc.read().tobytes()
    with doc.edit("more"):
        doc.strokes(paths[:24], "blue", 4)
    assert sender.samples
    doc.undo()
    assert not sender.samples and rgba(sender.frames[doc._doc_id]) == rgba(frames[-1])
    with pytest.raises(RuntimeError), doc.edit("discard"):
        doc.strokes(paths[:24], "red", 5)
        raise RuntimeError("discard experiment")
    assert not sender.samples
    sender.close()
