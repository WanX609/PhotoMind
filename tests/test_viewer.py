"""Exercise the real HTTP transport, including preview rollback and disconnected clients."""

import io
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import numpy as np
import pytest
from impasto import Canvas, Viewer
from PIL import Image


def read(view, endpoint="state", **headers):
    with urlopen(Request(view.url + endpoint, headers=headers), timeout=10) as response:
        return response.read()


def state(view, query=""):
    return json.loads(read(view, "state" + query))


def pixels(view, query=""):
    with Image.open(io.BytesIO(read(view, "frame.png" + query))) as png:
        return np.asarray(png)


def test_older_parent_available_for_comparison_after_branching():
    c = Canvas(32, 18)
    c.fill("navy")
    ancestor = c.version
    for n in range(260):
        c.configure(name=f"Step {n}")
    for _ in range(260):
        c.undo()
    assert c.version == ancestor
    with c.viewer() as v:
        old = [row["id"] for row in state(v)["history"]]
        assert len(old) == len(set(old)) == 258
        assert old[1] == ancestor
        c.fill("white")
        live = state(v)
        ids = [r["id"] for r in live["history"]]
        assert live["history"][-1]["parent"] == ancestor
        assert len(ids) == len(set(ids)) == 257
        assert ids[0] == ancestor
        assert pixels(v, "?rev=" + ancestor)[0, 0].tolist() == [0, 0, 128, 255]
        assert pixels(v)[0, 0].tolist() == [255, 255, 255, 255]


def test_preview_rollback_reconnect_and_history():
    c = Canvas(96, 64)
    c.fill("#12405f")
    original = c.read()
    rev = c.version
    with c.viewer(title="孤岛 <&>", fps=60) as v:
        initial = state(v)
        assert initial["title"] == "孤岛 <&>" and initial["status"] == "committed"
        assert initial["version"] == rev
        with pytest.raises(ArithmeticError), c.batch("Light"):
            c.stroke([(21, 23)], "gold", 12)
            first = state(v)
            assert first["status"] == "preview" and first["version"] == rev
            assert first["label"] == "Light"
            np.testing.assert_array_equal(pixels(v), c.read())
            raise ArithmeticError("interrupted")
        rollback = state(v)
        assert rollback["status"] == "rollback" and rollback["seq"] > first["seq"]
        np.testing.assert_array_equal(pixels(v), original)
        with c.batch("Leaves"):
            c.strokes(np.random.default_rng(0).uniform((0, 0), (96, 64), (3000, 1, 2)), "teal")
            c.stroke([(42, 39)], "white", 18)
        # No connected browser during the successful transaction.
        latest = state(v)
        assert latest["status"] == "committed" and latest["version"] == c.version
        assert latest["operations"] == 3002
        np.testing.assert_array_equal(pixels(v), c.read())
        np.testing.assert_array_equal(pixels(v, "?rev=" + rev), original)
        assert state(v, "?rev=" + rev)["operations"] == 1
        c.undo()
        assert state(v)["version"] == rev
        c.redo()
        assert state(v)["version"] == latest["version"]
    c.fill("tomato")
    assert not c._viewers
    with pytest.raises(URLError):
        state(v)


def test_nonblocking_stale_frames_and_local_layer_overrides():
    c = Canvas(70, 70)
    c.fill("blue")
    bottom = c.active
    group = c.group("parent")
    top = c.layer("top", parent=group)
    c.fill("red")
    with c.viewer() as v, ThreadPoolExecutor(max_workers=3) as pool:
        old = state(v)
        assert old["layers"][1]["parent"] == group
        assert pixels(v, "?toggle=" + group)[0, 0].tolist() == [0, 0, 255, 255]
        assert pixels(v, "?layer=" + bottom)[0, 0].tolist() == [0, 0, 255, 255]
        assert json.loads(read(v, "sample?x=3&y=5"))["rgba"] == [255, 0, 0, 255]
        assert c.active == top and c.version == old["version"]
        assert pixels(v)[0, 0].tolist() == [255, 0, 0, 255]
        stream = pool.submit(state, v, "?since=" + str(old["seq"]))
        # Even when a slow renderer is occupied, the writer is free to commit.
        with v._studio.lock:
            for i in range(6):
                c.stroke([(10 + i, 2)], "#abc")
            update = stream.result(timeout=3)
            assert update["seq"] > old["seq"]
        with pytest.raises(HTTPError) as err:
            pixels(v, "?seq=" + str(old["seq"]))
        assert err.value.code == 409
        np.testing.assert_array_equal(pixels(v), c.read())
        assert c.render_stats()["operations"] == 8


def test_one_long_vectorized_batch_exposes_an_immutable_partial_frame():
    c = Canvas(300, 200)
    paths = np.random.default_rng(44).uniform((0, 0), (300, 200), (10000, 1, 2))
    with c.viewer(fps=1) as v:
        with c.batch("Autumn"):
            ids = c.strokes(paths, "coral", 4)
            partial = state(v)
            assert partial["status"] == "preview" and partial["operations"] == 1024
            reference = Canvas(300, 200)
            reference.strokes(paths[:1024], "coral", 4)
            np.testing.assert_array_equal(pixels(v), reference.read())
        assert state(v)["operations"] == 10000
        assert [m["id"] for m in c.operations()] == ids
        np.testing.assert_array_equal(pixels(v), c.read())


def test_edit_is_frozen_and_retry_never_publishes_old_base():
    c = Canvas(60, 60)
    with c.viewer(fps=60) as v:
        with c.edit("Steps"):
            c.fill("blue")
            preview = state(v)
            assert preview["label"] == "Steps" and preview["status"] == "preview"
            c.fill("green")
            assert pixels(v, "?seq=" + str(preview["seq"]))[0, 0].tolist() == [0, 0, 255, 255]
        with c.batch(request_id="first"):
            c.fill("tomato")
        c.fill("gold")
        saved = state(v)
        with c.batch(request_id="first") as receipt:
            c.fill("tomato")
            assert state(v) == saved
        assert receipt.replayed and state(v) == saved


def test_autosave_failure_rolls_back_bad_monitor_is_isolated(tmp_path, monkeypatch):
    from impasto import storage

    c = Canvas(40, 40)
    c.fill("blue")
    dest = tmp_path / "studio.impasto"
    c.autosave(dest)
    with c.viewer() as v:

        def fail(*_):
            raise OSError("simulated unavailable output")

        with monkeypatch.context() as m:
            m.setattr(storage, "_publish", fail)
            with pytest.raises(OSError), c.batch("never saved"):
                c.fill("red")
                assert state(v)["status"] == "preview"
        assert state(v)["status"] == "rollback"
        np.testing.assert_array_equal(pixels(v), Canvas.open(dest).read())
        monkeypatch.setattr(v, "_publish", fail)
        c.fill("teal")
        assert Canvas.open(dest).version == c.version


def test_watch_separately_saved_document(tmp_path):
    path = tmp_path / "海岬.impasto"
    c = Canvas(42, 65)
    c.fill("red")
    c.save(path)
    with Viewer.watch(path) as v:
        first = state(v)
        assert first["title"] == "海岬"
        c.fill("tomato")
        c.save(path)
        assert state(v, "?since=" + str(first["seq"]))["version"] == c.version
        np.testing.assert_array_equal(pixels(v), c.read())
        last = state(v)["seq"]
        path.rename(tmp_path / "moved.impasto")
        gone = state(v, "?since=" + str(last))
        assert gone["notice"]
        np.testing.assert_array_equal(pixels(v), c.read())


def test_no_network_by_default_and_private_route_checks():
    c = Canvas(40, 40)
    assert not c._viewers
    with c.viewer() as v:
        assert v.host.startswith("127.0.0.1:")
        for name in ("", "studio.js", "studio.css"):
            content = read(v, name)
            assert len(content) > 1000
            assert b"https://" not in content and b"http://" not in content
        for url, headers in [
            (v.origin, {}),
            (v.url + "state", {"Host": "example.org"}),
            (v.url + "state", {"Origin": "https://example.org"}),
            (v.url + "../README.md", {}),
            (v.url + "sample?x=-1&y=56", {}),
        ]:
            with pytest.raises(HTTPError) as e, urlopen(Request(url, headers=headers), timeout=2):
                pass
            assert e.value.code in (400, 404)
        send = Request(v.url + "state", method="POST", data=b"{}")
        with pytest.raises(HTTPError) as err, urlopen(send, timeout=3):
            pass
        assert err.value.code in (405, 501)
        assert threading.current_thread().ident == c._owner
    v.close()
    with pytest.raises(ValueError):
        c.viewer(fps=0)
