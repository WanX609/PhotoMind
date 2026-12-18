"""Opt-in desktop receiver for an external Windows drawing process.

The app owns a per-user named pipe and an empty, delete-on-close discovery
marker. Producers do no networking, write no preview files and never receive
commands. The only response byte asks for the advertised frame or skips it.
"""

from __future__ import annotations

import atexit
import json
import logging
import os
import struct
import sys
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass

from .render import Renderer

_ENABLED = sys.platform == "win32" and os.getenv("IMPASTO_LIVE", "1") != "0"
_INTERVAL = 0.08
_PULSE = 0.50
_LIMIT = 8
_MAX_SIDE = 1440
_PREFIX = "PhotoMind-Live-"
_guard = threading.Lock()
_next_check = 0.0
_sender = None


def _marker():
    folder = os.environ.get("IMPASTO_LIVE_DIR")
    if not folder:
        local = os.getenv("LOCALAPPDATA")
        if not local:
            return None
        folder = os.path.join(local, "PhotoMind", "live")
    try:
        latest = None
        with os.scandir(folder) as entries:
            for entry in entries:
                nonce = entry.name.removeprefix(_PREFIX)
                if (
                    entry.name.startswith(_PREFIX)
                    and len(nonce) == 32
                    and all(c in "0123456789abcdef" for c in nonce)
                    and entry.is_file(follow_symlinks=False)
                ):
                    item = (entry.stat(follow_symlinks=False).st_mtime_ns, entry.name)
                    latest = max(item, latest) if latest else item
        return latest[1] if latest else None
    except OSError:
        return None


def _connect(name):
    import ctypes
    import msvcrt
    from ctypes import wintypes as wt

    # Fixed local pipe prefix. Allow the host to identify this client, not impersonate it.
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, wt.LPVOID, wt.DWORD, wt.DWORD, wt.HANDLE]
    create.restype = wt.HANDLE
    handle = create("\\\\.\\pipe\\" + name, 0xC0000000, 0, None, 3, 0x00110000, None)
    if handle == wt.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return msvcrt.open_osfhandle(handle, os.O_BINARY | os.O_RDWR)
    except BaseException:
        kernel.CloseHandle(wt.HANDLE(handle))
        raise


def _write(fd, data):
    view = memoryview(data)
    while view:
        n = os.write(fd, view)
        if not n:
            raise BrokenPipeError()
        view = view[n:]


@dataclass(slots=True)
class _Frame:
    key: str
    serial: int
    state: object
    size: tuple
    revision: str
    status: str
    label: str
    path: str
    saved: bool
    source: str

    def header(self):
        active = self.state.nodes.get(self.state.active)
        raw = json.dumps(
            {
                "key": self.key,
                "seq": self.serial,
                "size": self.size[:2],
                "revision": self.revision,
                "status": self.status,
                "label": self.label,
                "path": self.path,
                "saved": self.saved,
                "source": self.source,
                "layer": active.name[:100] if active else "",
                "count": sum(layer.count for layer in self.state.nodes.values()),
            },
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf8", "replace")
        return struct.pack("<I", len(raw)) + raw


def _capture(doc, status, *, failed_base=None):
    revision = failed_base or doc.version
    record = doc._history[revision]
    label = record.label
    if failed_base:
        state, status = record.state, "failed"
    elif status == "preview":
        if doc._pending:
            state, label = doc._display_state(), doc._pending[0].name
        else:
            state, label = doc._state.clone(), doc._edit_label
    else:
        state = record.state
    path = doc._live_path
    if doc._live_trial and status not in ("saved", "rollback", "failed"):
        status = "trial"
    elif status == "committed" and doc._live_saved == revision:
        status = "saved"
    if status == "save_failed":
        status = "unsaved"
    return _Frame(
        doc._doc_id,
        0,
        state,
        doc._renderer.size,
        revision,
        status,
        str(label)[:120],
        str(path) if path and len(str(path)) < 4096 else "",
        bool(path and path in doc._file_versions),
        doc._live_source,
    )


def _raster(renderer, frame):
    w, h, _ = frame.size
    surface = renderer.draw(frame.state)
    bounds = (0, 0, w, h)
    if max(w, h) > _MAX_SIDE:
        scale = _MAX_SIDE / max(w, h)
        size = max(1, round(w * scale)), max(1, round(h * scale))
        return size, surface.overview(bounds, size, renderer.parallel)
    return (w, h), surface.read(bounds, False, renderer.parallel)


class _Sender:
    """One worker per active process. Keep only the newest update for each drawing."""

    def __init__(self, name):
        self.name = name
        self.changed = threading.Condition()
        self.frames = OrderedDict()
        self.serial = 0
        self.closed = False
        self.thread = threading.Thread(target=self._run, name="PhotoMind live", daemon=True)
        self.thread.start()

    def put(self, frame):
        with self.changed:
            if self.closed:
                return
            self.serial += 1
            frame.serial = self.serial
            self.frames[frame.key] = frame
            self.frames.move_to_end(frame.key)
            while len(self.frames) > _LIMIT:
                self.frames.popitem(last=False)
            self.changed.notify()

    def close(self):
        with self.changed:
            self.closed = True
            self.changed.notify_all()

    def _run(self):
        fd = None
        try:
            for i in range(5):
                try:
                    fd = _connect(self.name)
                    break
                except OSError as exc:
                    if getattr(exc, "winerror", None) != 231 or i == 4:
                        raise
                    time.sleep(0.015)
            self._serve(fd)
        except OSError:
            pass  # Receiver not available. A later change can discover a new one.
        finally:
            with self.changed:
                self.closed = True
                self.frames.clear()
            if fd is not None:
                os.close(fd)

    def _serve(self, fd):
        renderer = None
        source = None
        sent = {}
        last_poll = next_tick = last_image = 0
        while True:
            with self.changed:
                while True:
                    now = time.monotonic()
                    refresh = now - last_poll >= _PULSE
                    frames = [
                        f for f in self.frames.values() if refresh or sent.get(f.key) != f.serial
                    ]
                    if self.closed or (frames and now >= next_tick):
                        break
                    wait = next_tick - now if frames else _PULSE
                    self.changed.wait(max(0.005, wait))
                if self.closed and not frames:
                    return
                if refresh:
                    last_poll = now
                next_tick = now + _INTERVAL
                sent = {f.key: f.serial for f in self.frames.values()}
            for frame in frames:
                _write(fd, frame.header())
                reply = os.read(fd, 1)
                if reply == b"\x00":
                    continue
                if reply != b"\x01":
                    raise BrokenPipeError()
                try:
                    if source != (frame.key, frame.size) or renderer is None:
                        renderer = Renderer(*frame.size, cache_mb=96)
                        source = frame.key, frame.size
                    size, rgba = _raster(renderer, frame)
                except Exception:
                    logging.getLogger(__name__).debug("Live preview unavailable", exc_info=True)
                    renderer = None
                    _write(fd, struct.pack("<II", 0, 0))
                    continue
                _write(fd, struct.pack("<II", *size))
                _write(fd, rgba)
                del rgba
                last_image = time.monotonic()
            if renderer is not None and time.monotonic() - last_image > 6:
                renderer = None
            if self.closed:
                with self.changed:
                    if all(sent.get(f.key) == f.serial for f in self.frames.values()):
                        return


def _get_sender():
    global _sender, _next_check
    now = time.monotonic()
    if now < _next_check:
        return _sender
    with _guard:
        if now >= _next_check:
            _next_check = now + 0.75
            name = _marker()
            if _sender and (_sender.closed or name != _sender.name):
                _sender.close()
                _sender = None
            if name and _sender is None:
                _sender = _Sender(name)
    return _sender


def publish(doc, status, *, failed_base=None):
    """The writer never waits for a renderer, the UI, a pipe read or a pipe write."""
    if not _ENABLED or doc._live_muted or (doc._pending and doc._pending[0].replayed):
        return
    try:
        sender = _get_sender()
        if sender:
            sender.put(_capture(doc, status, failed_base=failed_base))
    except Exception:
        logging.getLogger(__name__).debug("Live notification unavailable", exc_info=True)


def _finish():
    if _sender:
        _sender.close()
        _sender.thread.join(timeout=1.5)


if _ENABLED:
    atexit.register(_finish)
