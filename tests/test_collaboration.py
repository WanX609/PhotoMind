"""Tests for opt-in desktop control, using the real SDK protocol without a window."""

import json
import os
import struct
import threading

import pytest
from impasto import Canvas, DrawingStopped, live


@pytest.fixture
def producer(monkeypatch):
    monkeypatch.setattr(live, "_ENABLED", True)
    monkeypatch.setattr(threading.Thread, "start", lambda self: None)
    sender = live._Sender(live._PREFIX + "test")
    monkeypatch.setattr(live, "_get_sender", lambda: sender)
    return sender


def unpack(data):
    assert struct.unpack_from("<I", data)[0] == len(data) - 4
    return json.loads(data[4:])


def test_stop_cancels_batch_and_releases_only_this_writer(producer, tmp_path, monkeypatch):
    doc = Canvas(64, 48)
    path = tmp_path / "shore.photomind"
    doc.layer("滩涂")
    doc.save(path)
    committed = doc.version
    token = doc._live_permit.token
    key = doc._doc_id
    with pytest.raises(DrawingStopped), doc.batch("not committed"):
        doc.stroke([[20, 10]], "blue", 10)
        frame = producer.frames[key]
        assert unpack(frame.header())["writer"] == token
        rows = unpack(frame.inventory())
        assert rows[0]["active"] and rows[0]["name"] == "滩涂" and rows[0]["count"] == 1
        sent = []
        monkeypatch.setattr(producer, "_updates", lambda: [[frame]])
        monkeypatch.setattr(live, "_write", lambda fd, data: sent.append(data))
        with monkeypatch.context() as transport:
            transport.setattr(os, "read", lambda fd, n: b"\x06")
            producer._serve(0)
        assert sent == [frame.header()]
        doc.stroke([[10, 10]], "red", 5)
    final = producer.frames[key]
    assert final.stopped and final.revision == committed
    assert unpack(final.header())["stopped"] and not producer.samples
    assert unpack(final.inventory())[0]["count"] == 0
    assert doc.version == Canvas.open(path).version == committed
    for op in (doc.save, doc.undo, lambda: doc.fill("blue")):
        with pytest.raises(DrawingStopped):
            op()
    fresh = Canvas.open(path)
    fresh.fill("blue")
    fresh.save()
    assert fresh._live_permit.token != token and fresh.version != committed
    assert not producer.frames[key].stopped


def test_stopping_does_not_turn_an_uncommitted_preview_into_a_save(producer, tmp_path):
    d = Canvas(36, 36)
    d.stroke([[2, 2]], "red")
    assert not unpack(producer.frames[d._doc_id].header())["writer"]
    assert d._live_permit.revoke() is None
    d.save(tmp_path / "base.photomind")
    d.fill("teal")
    d.save()
    saved = d.version
    d.fill("red")
    end = d._live_permit.revoke()
    assert end.revision == saved and d.version != saved
    assert Canvas.open(d._live_path).version == saved
    assert d._live_permit.revoke() is None
    with pytest.raises(DrawingStopped):
        d.save()
    # Reading the detached content remains possible.
    assert d.image().size == d.size


def test_layer_inventory_only_on_requested_protocol_extension(producer, tmp_path, monkeypatch):
    doc = Canvas(20, 20)
    doc.save(tmp_path / "one.photomind")
    doc.fill("red")
    frame = producer.frames[doc._doc_id]
    written = []
    monkeypatch.setattr(producer, "_updates", lambda: [[frame]])
    monkeypatch.setattr(live, "_write", lambda fd, data: written.append(data))
    with monkeypatch.context() as transport:
        transport.setattr(os, "read", lambda fd, n: b"\x09")
        producer._serve(0)
    assert unpack(written[0])["canInspect"]
    assert unpack(written[1])[0]["count"] == 1
    assert struct.unpack("<II", written[2]) == doc.size
    assert len(written[3]) == 20 * 20 * 4


def test_no_control_when_headless(monkeypatch):
    monkeypatch.setattr(live, "_ENABLED", False)
    monkeypatch.setattr(live, "_get_sender", lambda: pytest.fail("tried desktop discovery"))
    d = Canvas(20, 20)
    with d.batch("marks"):
        d.stroke([[5, 5]], "red")
    assert d._live_permit is None
