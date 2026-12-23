"""Recover independently from the real save target, including interrupted processes."""

import json
import os
import struct
import subprocess
import sys
import time

import pytest
from impasto import Canvas, ConflictError, storage

from desktop.engine import Studio
from desktop.recovery import Recovery


def paint(app, doc, color="red", key=1):
    return app.request(
        "edit",
        key,
        {
            "title": "晚风",
            "base": doc["revision"],
            "layer": doc["active"],
            "label": "一笔",
            "kind": "stroke",
            "args": {"path": [[2, 2], [17, 25]], "size": 3, "color": color},
        },
    )


def fresh(app, key=1):
    return app.request("new", key, {"width": 32, "height": 32})


def wait_for(fn, timeout=8):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if result := fn():
            return result
        time.sleep(0.02)
    raise AssertionError("recovery writer did not finish")


def test_group_discard_refuses_stale_tab_without_closing_earlier_documents(tmp_path):
    backup = Recovery(tmp_path / "copies", delay=0)
    app = Studio(tmp_path, recovery=backup)
    try:
        tabs = [paint(app, fresh(app, key=i), key=i) for i in (1, 2)]
        wait_for(lambda: all(backup.state(i).get("current") for i in (1, 2)))
        docs = [{"id": i, "revision": meta["revision"]} for i, meta in enumerate(tabs, 1)]
        latest = paint(app, tabs[1], "green", 2)
        with pytest.raises(ConflictError):
            app.request("discardAll", 0, {"documents": docs})
        assert set(app.sessions) == set(backup.records) == {1, 2}
        docs[1]["revision"] = latest["revision"]
        app.request("discardAll", 0, {"documents": docs})
        assert not backup.records
    finally:
        backup.flush()
    assert not list((tmp_path / "copies").glob("*.photomind"))


def test_coalesces_while_preserving_history_and_original(tmp_path):
    root = tmp_path / "copies"
    path = tmp_path / "original.photomind"
    backup = Recovery(root, delay=2)
    app = Studio(tmp_path, recovery=backup)
    try:
        doc = fresh(app)
        app.request("save", 1, {"base": doc["revision"]}, path)
        before = path.read_bytes()
        for i in range(12):
            doc = paint(app, doc)
        assert not root.exists()
    finally:
        backup.flush()
    assert path.read_bytes() == before
    [copy] = root.glob("*.photomind")
    assert Canvas.open(copy).version == doc["revision"]
    assert storage.info(copy) == app.sessions[1].doc.summary()
    assert storage.info(copy)["layers"][0]["count"] == 12
    assert Canvas.open(copy).history() == app.sessions[1].doc.history()
    assert app.sessions[1].doc._live_path == path
    assert app.sessions[1].stamp is not None
    backup = Recovery(root, delay=0)
    app = Studio(tmp_path, recovery=backup)
    try:
        recovered = app.request("recover", 2, {"title": "晚风"}, copy)
        assert recovered["path"] is None and recovered["saved"] is None
        updated = paint(app, recovered, "blue", 2)
        wait_for(lambda: backup.state(2).get("revision") == updated["revision"])
        assert Canvas.open(copy).version == updated["revision"]
        assert Canvas.open(copy)._live_generation == 2
        with pytest.raises(ConflictError, match="target exists"):
            app.request("save", 2, {"base": updated["revision"]}, path)
        assert copy.exists() and path.read_bytes() == before
        app.request("save", 2, {"base": updated["revision"]}, tmp_path / "new.photomind")
    finally:
        backup.flush()
    assert not list(root.iterdir())


def test_recovery_and_handoff_do_not_rekey_the_open_compact_project(tmp_path, monkeypatch):
    source = tmp_path / "working.photomind"
    original = Canvas(64, 48)
    mark = original.stroke([(8, 7), (26, 25)], "teal", 6, opacity=0.45)
    original.export(source, policy="compact")
    untouched = source.read_bytes()
    backup = Recovery(tmp_path / "copies", delay=0)
    app = Studio(tmp_path, recovery=backup)
    try:
        tab = app.request("open", 1, path=source)
        live = app.sessions[1].doc
        page = live._state.nodes[live.active].blocks[0].pages[0]
        keys = page.digest, page.packed_hash, page.resources
        encoded = []
        encode = storage._Writer.encode_page

        def trace(writer, value):
            if value is page:
                encoded.append(value)
            return encode(writer, value)

        monkeypatch.setattr(storage._Writer, "encode_page", trace)
        for color in ("red", "yellow"):
            tab = paint(app, tab, color)
            wait_for(lambda revision=tab["revision"]: backup.state(1).get("revision") == revision)
        assert encoded == [page]
        assert (page.digest, page.packed_hash, page.resources) == keys
        recovered = backup.records[1].file
        copy = tmp_path / "handoff.photomind"
        app.request("projectCopy", 1, {"source": str(source)}, copy)
        live.deliver(tmp_path / "bundle")
        assert (page.digest, page.packed_hash, page.resources) == keys
        assert source.read_bytes() == untouched
        for saved in (recovered, copy, tmp_path / "bundle" / "bundle.photomind"):
            reopened = Canvas.open(saved)
            assert reopened.version == tab["revision"]
            assert reopened.inspect(mark)["brush"].opacity == 0.45
            assert reopened.image().tobytes() == live.image().tobytes()
        app.request("save", 1, {"base": tab["revision"]}, source)
        assert Canvas.open(source).history() == live.history()
    finally:
        backup.flush()


def test_recovery_retry_rechecks_pages_after_a_rolled_back_checkpoint(tmp_path, monkeypatch):
    backup = Recovery(tmp_path / "copies", delay=0)
    app = Studio(tmp_path, recovery=backup)

    def fail(*_):
        raise OSError("checkpoint interrupted")

    try:
        first = paint(app, fresh(app))
        wait_for(lambda: backup.state(1).get("current"))
        path = backup.records[1].file
        with monkeypatch.context() as patch:
            patch.setattr(storage, "_publish", fail)
            second = paint(app, first, "blue")
            wait_for(lambda: backup.state(1).get("error") == "checkpoint interrupted")
            assert Canvas.open(path).version == first["revision"]
        last = paint(app, second, "green")
        wait_for(lambda: backup.state(1).get("current"))
        restored = Canvas.open(path)
        assert restored.version == last["revision"]
        assert restored.undo() == second["revision"]
        assert restored.summary()["layers"][0]["count"] == 2
    finally:
        backup.flush()


def test_discard_and_undo_never_remove_another_draft(tmp_path):
    root = tmp_path / "copies"
    backup = Recovery(root, delay=0.01)
    app = Studio(tmp_path, recovery=backup)
    try:
        for i in range(1, 4):
            paint(app, fresh(app, i), key=i)
        wait_for(lambda: all(backup.state(i).get("time") for i in range(1, 4)))
        app.request("close", 2)
        s = app.sessions[1]
        app.request("navigate", 1, {"base": s.doc.version, "revision": s.saved})
    finally:
        backup.flush()
    [remaining] = root.glob("*.photomind")
    assert Canvas.open(remaining).version == app.sessions[3].doc.version


def test_io_error_reported_without_rejecting_edits(tmp_path):
    root = tmp_path / "not_a_directory"
    root.touch()
    backup = Recovery(root, delay=0)
    app = Studio(tmp_path, recovery=backup)
    try:
        edited = paint(app, fresh(app))
        wait_for(lambda: backup.state(1)["error"])
        assert app.sessions[1].doc.version == edited["revision"]
        root.unlink()
        latest = paint(app, edited)
        wait_for(lambda: backup.state(1).get("revision") == latest["revision"])
        assert not backup.state(1)["error"]
    finally:
        backup.flush()


def test_failed_display_does_not_claim_or_remove_recovery(tmp_path):
    root = tmp_path / "Recovery"
    root.mkdir()
    source = root / "recover.photomind"
    canvas = Canvas(32, 32)
    canvas.fill("peru")
    canvas.save(source)
    original = source.read_bytes()
    backup = Recovery(root, delay=0)
    app = Studio(tmp_path, recovery=backup)
    try:
        app.request("recover", 1, {"stage": True}, source)
        assert not backup.state(1)
        with pytest.raises(ValueError, match="正在打开"):
            app.request("save", 1, {"base": canvas.version}, tmp_path / "new.photomind")
        app.request("close", 1, {"failedOpen": True})
        assert source.read_bytes() == original
        app.request("recover", 2, {"stage": True}, source)
        app.request("recoveryReady", 2)
        assert backup.state(2)["current"]
        app.request("close", 2, {"failedOpen": True})
    finally:
        backup.flush()
    assert source.read_bytes() == original


def test_save_as_never_removes_an_external_revision_on_rescue_path(tmp_path):
    root = tmp_path / "Recovery"
    root.mkdir()
    source = root / "recover.photomind"
    original = Canvas(32, 32)
    original.fill("peru")
    original.save(source)
    backup = Recovery(root, delay=0)
    app = Studio(tmp_path, recovery=backup)
    try:
        resumed = app.request("recover", 1, {}, source)
        external = Canvas.open(source)
        external.fill("blue")
        external.save(source)
        revision = paint(app, resumed)["revision"]
        wait_for(lambda: backup.state(1)["error"])
        target = tmp_path / "separate.photomind"
        app.request("save", 1, {"base": revision}, target)
    finally:
        backup.flush()
    assert Canvas.open(source).version == external.version
    assert Canvas.open(target).version == revision


def test_renaming_previous_backup_is_not_a_completed_write(tmp_path):
    backup = Recovery(tmp_path / "Recovery", delay=0.2)
    app = Studio(tmp_path, recovery=backup)
    try:
        head = fresh(app)["revision"]
        req = {"base": head, "revision": head, "mode": "name"}
        app.request("navigate", 1, {**req, "name": "一稿"})
        wait_for(lambda: backup.state(1)["current"])
        app.request("navigate", 1, {**req, "name": "二稿"})
        assert backup.state(1)["revision"] == head
        assert not backup.state(1)["current"]
        wait_for(lambda: backup.state(1)["current"])
        assert Canvas.open(backup.records[1].file).version_title(head) == "二稿"
    finally:
        backup.flush()


def test_actual_worker_crash_after_checkpoint(tmp_path):
    root = tmp_path / "Recovery"
    (tmp_path / "samples.json").write_text("{}")
    with subprocess.Popen(
        [
            sys.executable,
            "-u",
            "-m",
            "desktop.engine",
            "--workspace",
            str(tmp_path),
            "--gallery",
            str(tmp_path),
            "--recovery",
            str(root),
        ],
        env={**os.environ, "IMPASTO_LIVE": "0", "PYTHONUTF8": "1"},
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as child:

        def request(cmd, **body):
            packet = {"cmd": cmd, "doc": 1, "body": body}
            child.stdin.write(json.dumps(packet).encode() + b"\n")
            child.stdin.flush()
            n, count = struct.unpack("<II", child.stdout.read(8))
            result = json.loads(child.stdout.read(n))
            child.stdout.read(count)
            assert result["ok"], result
            return result["data"]

        try:
            doc = request("new", width=64, height=64)
            doc = request(
                "edit",
                base=doc["revision"],
                kind="add",
                layer=doc["active"],
                args={"name": "事故前"},
                label="加层",
                title="未保存",
            )
            wait_for(lambda: request("recoveryState").get("time"))
        finally:
            child.kill()
    [copy] = root.glob("*.photomind")
    restored = Canvas.open(copy)
    assert restored.version == doc["revision"]
    assert restored.layers()[-1]["name"] == "事故前"
    assert json.loads(copy.with_suffix(".json").read_bytes())["title"] == "未保存"
