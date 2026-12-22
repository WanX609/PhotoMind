import json
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest
from impasto import Canvas, ConflictError, guide, painting_guide
from impasto.bridge import reference
from impasto.cli import invoke
from PIL import Image


def post(view, data, origin=None, mime="application/json"):
    r = Request(
        view.url + "guide",
        data=json.dumps(data).encode(),
        headers={"Origin": origin or view.origin, "Content-Type": mime},
    )
    with urlopen(r, timeout=5) as response:
        return json.load(response)


@pytest.mark.parametrize("length,consumed", [(18, 18), (50000, 0), (-1, 0), ("invalid", 0)])
def test_viewer_replies_before_discarding_a_rejected_body(length, consumed):
    import io
    from email.message import Message
    from unittest.mock import Mock

    from impasto.viewer import _Handler

    handler = _Handler.__new__(_Handler)
    handler.server = Mock()
    handler.server.viewer._prefix = "/view/"
    handler.server.viewer.host = "localhost"
    handler.connection = Mock()
    handler.path = "/view/guide"
    handler.headers = Message()
    handler.headers["Content-Length"] = str(length)
    handler.rfile = io.BytesIO(b"X" * 100)
    calls = []
    handler.reply = lambda code, payload: calls.append((code, handler.rfile.tell()))
    handler.do_POST()
    assert calls == [(403, 0)]
    assert handler.close_connection and handler.rfile.tell() == consumed


def test_guide_session_and_transport(tmp_path, monkeypatch):
    monkeypatch.setenv("IMPASTO_CONFIG_DIR", str(tmp_path))
    c = Canvas(40, 40)
    start = c.version

    with c.viewer() as v:
        assert painting_guide() == "" and "painting_guide" not in reference()
        with urlopen(v.url + "guide", timeout=5) as response:
            assert json.load(response)["text"] == guide.DEFAULT
        custom = {"text": "分层，先看小稿。", "enabled": True}
        for extra in [{"origin": "http://example.org"}, {"mime": "text/plain"}]:
            with pytest.raises(HTTPError) as err:
                post(v, custom, **extra)
            assert err.value.code == 403
        for bad in [{"text": " "}, {"enabled": 1}, {"text": "x" * 2001}, {"text": "\0"}]:
            with pytest.raises(HTTPError) as err:
                post(v, custom | bad)
            assert err.value.code == 400
        assert not (tmp_path / "guide.json").exists()
        assert post(v, custom) == custom
    with c.viewer() as v:
        assert (
            reference()["painting_guide"] == custom["text"] == invoke("guide", {})["painting_guide"]
        )
        post(v, custom | {"enabled": False})
        assert not painting_guide()
        assert guide.settings()["text"] == custom["text"]
    assert c.version == start


def test_topic_transport_is_scoped_and_validated(tmp_path, monkeypatch):
    monkeypatch.setenv("IMPASTO_CONFIG_DIR", str(tmp_path))
    canvas = Canvas(40, 40)
    start = canvas.version
    custom = {"title": "彩铅", "text": "从浅色画起", "enabled": False}
    data = {"topic": "my-pencil", "note": custom}
    with canvas.viewer() as v:
        with pytest.raises(HTTPError) as err:
            post(v, data, origin="https://example.org")
        assert err.value.code == 403
        assert post(v, data) == {"topic": "my-pencil"}
        with urlopen(v.url + "guide", timeout=5) as response:
            topics = json.load(response)["topics"]
        assert topics["my-pencil"] == custom
        assert topics["oil"]["default"] == painting_guide("oil")
        for invalid in [
            {"topic": []},
            {"topic": "__proto__"},
            {"topic": "../guide"},
            {"topic": "oil", "note": None},
            {"note": custom | {"title": "  "}},
            {"note": custom | {"text": "x" * 2001}},
            {"note": custom | {"enabled": 1}},
        ]:
            with pytest.raises(HTTPError) as err:
                post(v, data | invalid)
            assert err.value.code == 400
        assert guide.settings()["topics"] == {"my-pencil": custom}
        post(v, data | {"note": custom | {"enabled": True}})
        assert painting_guide("my-pencil") == custom["text"]
        post(v, data | {"note": None})
        assert "topics" not in guide.settings()
    assert canvas.version == start


def test_checkpoint_does_not_publish_uncommitted_or_stale_images(tmp_path):
    p = tmp_path / "test.impasto"
    c = Canvas(160, 80)
    with c.edit("rough"):
        c.fill("blue")
        with pytest.raises(RuntimeError):
            c.checkpoint(p)
    assert not p.exists()
    info = c.checkpoint(p, max_side=80)
    preview = p.with_suffix(".preview.png")
    assert info["size"] == (80, 40) and info["revision"] == c.version
    stale = Canvas.open(p)
    c.fill("red")
    c.checkpoint(p, box=(4, 4, 24, 14))
    assert Canvas.open(p).sample(5, 5) == (255, 0, 0, 255)
    with pytest.raises(ConflictError):
        stale.checkpoint(p)
    with Image.open(preview) as im:
        assert im.size == (20, 10) and im.getpixel((0, 0)) == (255, 0, 0, 255)
    with pytest.raises(ValueError):
        c.checkpoint(p, p)
    with pytest.raises(ValueError):
        c.checkpoint(p, max_side=0)
    assert c.undo() == info["revision"]
