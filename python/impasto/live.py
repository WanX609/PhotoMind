"""Publish an external Windows drawing process to the local desktop app.

The app owns a per-user named pipe and a delete-on-close discovery marker.
A one-byte marker signals that the waiting tab is on screen. A reply byte asks for an advertised frame or skips it. Alternatively an
explicitly paired workspace can receive one temporary frame file. Neither
transport accepts commands, asks for a save or modifies a drawing.
"""

from __future__ import annotations

import atexit
import json
import logging
import os
import secrets
import struct
import sys
import threading
import time
from collections import OrderedDict, deque
from contextvars import ContextVar
from dataclasses import dataclass, replace

from .model import PAGE_SIZE, Block, Page, State
from .playback import _prefix
from .render import StackRenderer as _LiveRenderer

_ENABLED = sys.platform == "win32" and os.getenv("IMPASTO_LIVE", "1") != "0"
_INTERVAL = 0.08
# Live presentation is independent of the recording clock. Budget the time
# spent following a burst, not the number of marks an agent can submit.
_NATURAL_INTERVAL = 0.040
_NATURAL_LAG = 20.0
_PULSE = 0.50
_LIMIT = 8
_MAX_SIDE = 1440
_PREFIX = "PhotoMind-Live-"
_guard = threading.Lock()
_next_check = 0.0
_sender = None
_preparing = ContextVar("photomind_preparing", default=False)


def _marker(*, ready=False):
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
                    stat = entry.stat(follow_symlinks=False)
                    if ready and stat.st_size != 1:
                        continue
                    item = (stat.st_mtime_ns, entry.name)
                    latest = max(item, latest) if latest else item
        return latest[1] if latest else None
    except OSError:
        return None


def _executable(app):
    from pathlib import Path

    exe = Path(app).resolve(strict=True)
    if exe.name.lower() != "photomind.exe" or not exe.is_file():
        raise ValueError("expected PhotoMind.exe")
    return exe


def start_project(create, app):
    """Save before opening the viewer. Don't let an empty save consume a waiting tab."""
    if not _ENABLED or os.environ.get("IMPASTO_LIVE_FILE"):
        raise ValueError("桌面实时观看不可用或已配对，请直接使用 new 建稿")
    exe = _executable(app)
    token = _preparing.set(True)
    try:
        result = create()
    finally:
        _preparing.reset(token)
    try:
        ready = watch(timeout=0) or watch(exe)
    except OSError as exc:
        return {**result, "watch": "failed", "message": str(exc)}
    if not ready:
        return {
            **result,
            "watch": "unavailable",
            "message": "工程已保存。请允许桌面启动并用 PhotoMind.exe --watch 打开观看页，无需重新建稿。",
        }
    return {**result, "watch": "ready"}


def watch(app=None, *, timeout=8.0):
    """Optionally open PhotoMind and wait once for its live tab, before painting.

    Pass the trusted desktop executable explicitly to launch or focus it. Without
    an argument this only waits for a viewer already being opened. A timeout
    never stops a drawing or changes the cadence of subsequent strokes.
    """
    import math

    if not math.isfinite(timeout) or timeout < 0:
        raise ValueError("expected a non-negative finite timeout")
    if not _ENABLED or os.environ.get("IMPASTO_LIVE_FILE"):
        return False
    process = None
    if app is not None:
        import subprocess

        exe = _executable(app)
        process = subprocess.Popen([exe, "--watch"], cwd=exe.parent)
    until = time.monotonic() + timeout
    while True:
        if _marker(ready=True):
            global _next_check
            _next_check = 0
            return True
        remaining = until - time.monotonic()
        if remaining <= 0:
            return False
        # Single-instance forwarding exits successfully before the tab is visible.
        if process is not None and process.poll():
            return False
        time.sleep(min(0.025, remaining))


def _open_existing(path, share, flags):
    import ctypes
    import msvcrt
    from ctypes import wintypes as wt

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, wt.LPVOID, wt.DWORD, wt.DWORD, wt.HANDLE]
    create.restype = wt.HANDLE
    handle = create(path, 0xC0000000, share, None, 3, flags, None)
    if handle == wt.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return msvcrt.open_osfhandle(handle, os.O_BINARY | os.O_RDWR)
    except BaseException:
        kernel.CloseHandle(wt.HANDLE(handle))
        raise


def _connect(name):
    # Fixed local pipe prefix. Allow the host to identify this client, not impersonate it.
    return _open_existing("\\\\.\\pipe\\" + name, 0, 0x00110000)


def _pair_signature(path):
    """A pairing target must be a pre-created file, never a device or network share."""
    drive, tail = os.path.splitdrive(path)
    name = os.path.basename(path)
    if (
        len(drive) != 2
        or not drive[0].isascii()
        or not drive[0].isalpha()
        or not tail.startswith("\\")
        or ":" in tail
        or not name.startswith(".photomind-")
        or not name.endswith(".pmlive")
    ):
        raise ValueError("Invalid live workspace target")
    key = name[len(".photomind-") : -len(".pmlive")]
    if len(key) != 32 or any(c not in "0123456789abcdef" for c in key):
        raise ValueError("Invalid live workspace pairing")
    return b"PMLIVE01" + key.encode("ascii")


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
    state: State
    size: tuple
    revision: str
    status: str
    label: str
    path: str
    saved: bool
    source: str
    layer: str | None
    pending: tuple | None
    packet: bytes | None = None
    sent: threading.Event | None = None
    focus: tuple | None = None
    generation: int = 0
    added: int = 0
    reset: bool = False
    implicit: bool = False

    def before(self, remaining):
        """Return a real intermediate state of an append, on the preview worker."""
        if not remaining:
            return self
        state, pending = self.state, self.pending
        if pending:
            index, key, pages, tail = pending
            length = len(pages) * PAGE_SIZE + len(tail) - remaining
            full, rest = divmod(length, PAGE_SIZE)
            if full < len(pages):
                tail = pages[full].ops
            pages, tail = pages[:full], tail[:rest]
            pending = index, key, pages, tail
            mark = (tail or pages[-1].ops)[-1]
        else:
            node = state.nodes[self.layer]
            blocks = _prefix(node.blocks, node.count - remaining)
            state = replace(state, nodes=state.nodes | {self.layer: replace(node, blocks=blocks)})
            mark = blocks[-1].pages[-1].ops[-1]
        return replace(
            self,
            serial=self.serial - remaining,
            state=state,
            pending=pending,
            focus=mark.bbox,
            packet=None,
            sent=None,
            added=0,
        )

    def header(self):
        if self.packet is not None:
            return self.packet
        active = self.state.nodes.get(self.layer or self.state.active)
        total = sum(layer.count for layer in self.state.nodes.values())
        if self.pending:
            _, _, pages, tail = self.pending
            total += len(pages) * PAGE_SIZE + len(tail)
        raw = json.dumps(
            {
                "key": self.key,
                "canStep": True,
                "canPace": True,
                "seq": self.serial,
                "generation": self.generation,
                "size": self.size[:2],
                "revision": self.revision,
                "status": self.status,
                "label": self.label,
                "path": self.path,
                "saved": self.saved,
                "source": self.source,
                "layer": active.name[:100] if active else "",
                "count": total,
                "focus": self.focus,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf8", "replace")
        self.packet = struct.pack("<I", len(raw)) + raw
        return self.packet

    def snapshot(self):
        if not self.pending:
            return self.state
        index, key, pages, tail = self.pending
        if tail:
            pages += (Page(tail),)
        state = self.state.clone()
        state.nodes[self.layer].blocks.insert(index, Block(pages, key, self.label))
        return state


def _capture(doc, status, *, failed_base=None, appended=0):
    revision = failed_base or doc.version
    record = doc._history[revision]
    label = record.label
    pending = layer = None
    if failed_base:
        state, status = record.state, "failed"
    elif status == "preview":
        if doc._pending:
            # Batch edits only append to a recording. Freeze the mutable tail
            # now, but build its page index only for frames actually displayed.
            batch, index, recording = doc._pending
            if not hasattr(recording, "preview_base"):
                recording.preview_base = doc._state.clone()
            state, label, layer = recording.preview_base, batch.name, batch.layer
            pending = (index, batch.id, tuple(recording.sealed), tuple(recording.tail))
        else:
            label = doc._edit_label
            previous = doc._live_preview
            if appended:
                layer = doc._runs[-1][0]
            if previous is not None and layer:
                # Only _add takes this path. A structural edit, mask or property
                # change always captures a fresh baseline before the next stroke.
                nodes = previous.nodes | {layer: doc._state.nodes[layer].clone()}
                state = replace(previous, nodes=nodes)
            else:
                state = doc._state.clone()
            doc._live_preview = state
    else:
        state = record.state
    # Locate a mark in this exact snapshot, never in a later mutable document.
    # No pixel transfer or additional rendering is needed for the loupe.
    focus = None
    if pending:
        _, _, pages, tail = pending
        if tail or pages:
            focus = (tail or pages[-1].ops)[-1].bbox
    elif status == "preview" and layer:
        focus = state.nodes[layer].blocks[-1].pages[-1].ops[-1].bbox
    elif status in ("committed", "saved") and record.timing and record.parent:
        prior = doc._history[record.parent].state.nodes
        key = (
            record.runs[-1][0]
            if record.runs
            else next(
                (
                    k
                    for k, node in state.nodes.items()
                    if node.count > (prior[k].count if k in prior else 0)
                ),
                None,
            )
        )
        node = state.nodes.get(key)
        if node and node.blocks and node.blocks[-1].pages:
            focus = node.blocks[-1].pages[-1].ops[-1].bbox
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
        (*state.size, doc._renderer.size[2]),
        revision,
        status,
        str(label)[:120],
        str(path) if path and len(str(path)) < 4096 else "",
        bool(path and path in doc._file_versions),
        doc._live_source,
        layer,
        pending,
        focus=focus,
        generation=doc._live_generation,
        added=appended if layer else 0,
    )


def _raster(renderer, frame):
    w, h, _ = frame.size
    surface = renderer.compose(frame.snapshot(), frame.layer)
    bounds = (0, 0, w, h)
    if max(w, h) > _MAX_SIDE:
        scale = _MAX_SIDE / max(w, h)
        size = max(1, round(w * scale)), max(1, round(h * scale))
        return size, surface.overview(bounds, size, renderer.parallel)
    return (w, h), surface.read(bounds, False, renderer.parallel)


class _Preview:
    """One active composition. Saving or accepting a trial can reuse its pixels."""

    def __init__(self):
        self.clear()

    def clear(self):
        self.renderer = self.source = self.previous = self.result = None
        self.used = 0

    def expire(self, watching=False):
        # Keep one active canvas warm across planning pauses, release idle viewers early.
        if self.renderer is not None and time.monotonic() - self.used > (75 if watching else 6):
            self.clear()

    def pixels(self, frame):
        try:
            source = frame.key, frame.size
            if self.source != source:
                self.clear()
                # Keep both the flattened lower layers and the growing top layer.
                # Evicting the latter forces a full repaint on every visible stroke.
                w, h, tile = frame.size
                tiles = ((w + tile - 1) // tile) * ((h + tile - 1) // tile)
                budget = (tiles * tile * tile * 32 + (1 << 20) - 1) >> 20
                self.renderer = _LiveRenderer(*frame.size, cache_mb=min(256, max(96, budget)))
                self.source = source
            # A pending batch shares its base state across *different* tails.
            # Only compare complete states. Block equality requires object identity.
            if frame.pending or self.previous != frame.state:
                self.result = _raster(self.renderer, frame)
                self.previous = None if frame.pending else frame.state
            self.used = time.monotonic()
            return self.result
        except Exception:
            logging.getLogger(__name__).debug("Live preview unavailable", exc_info=True)
            self.clear()
            return (0, 0), b""


@dataclass(slots=True)
class _Burst:
    """The last immutable snapshot contains all preceding marks in this run."""

    start: float
    frame: _Frame
    left: int
    shown: int = 0


class _Sender:
    """Coalesce append runs. Only the worker materializes visible prefixes."""

    def __init__(self, name):
        self.name = name
        self.paired = name.endswith(".pmlive")
        self.sync = os.getenv("IMPASTO_LIVE_SYNC") == "1" and name.startswith(_PREFIX)
        self.stepping = None
        # An explicitly armed tab can see a burst before the first pipe reply.
        self.prime = not self.paired and _marker(ready=True) == name
        mode = os.getenv("IMPASTO_LIVE_MODE") if self.paired else None
        self.pair_steps = self.paired and mode != "fast"
        self.natural = mode not in ("fast", "follow")
        self.samples = deque(maxlen=12)
        self.changed = threading.Condition()
        self.frames = OrderedDict()
        self.serial = 0
        self.closed = False
        self.dirty = False
        self.painting = False
        self.thread = threading.Thread(target=self._run, name="PhotoMind live", daemon=True)
        self.thread.start()

    def watching(self, key):
        return not self.sync and (self.stepping == key or self.prime or self.pair_steps)

    def _queue(self, frame, now):
        if frame.reset or frame.status in ("rollback", "failed", "unsaved"):
            self.samples.clear()
            return
        if not frame.added:
            return
        last = self.samples[-1] if self.samples else None
        previous = self.frames.get(frame.key)
        if (
            self.natural
            and last
            and now - last.start < 1.0
            and last.frame.layer == frame.layer
            and last.frame.status == frame.status
            and (
                previous is last.frame
                or (
                    frame.implicit
                    and last.frame.implicit
                    and previous is not None
                    and previous.revision == frame.revision
                    and previous.state == last.frame.state
                )
            )
        ):
            last.frame = frame
            last.left += frame.added
        else:
            self.samples.append(_Burst(now, frame, frame.added))

    def _take(self, now):
        """Return the next snapshot and how many of its final marks to omit."""
        lag = _NATURAL_LAG if self.natural else 0.45
        while self.samples:
            burst = self.samples[0]
            age = now - burst.start
            if self.closed or burst.frame.key != self.stepping or age >= lag:
                self.samples.popleft()
                continue
            if not self.natural:
                # Compatibility with the original short, near-real-time preview.
                take = (burst.frame.added + 7) // 8
            elif burst.shown < 12 and age < 1.0:
                take = 1
            else:
                # Spread a burst across the artist's next planning pause. Keep
                # single strokes until the remaining display slots run short.
                slots = max(1, int((lag - age) / self._interval()))
                total = sum(item.left for item in self.samples)
                take = (total + slots - 1) // slots
            burst.left = max(0, burst.left - take)
            burst.shown += 1
            if not burst.left:
                self.samples.popleft()
                if not self.samples:
                    # A subsequent save or commit can carry these same pixels.
                    return None
            return burst.frame, burst.left
        return None

    def _interval(self):
        if self.paired or not self.stepping:
            return _INTERVAL
        return _NATURAL_INTERVAL if self.natural else 0.04

    def put(self, frame):
        with self.changed:
            if self.closed:
                return
            if self.pair_steps and self.stepping != frame.key:
                self.samples.clear()
                self.stepping = frame.key
            elif self.prime:
                self.prime = False
                self.stepping = frame.key
            # Reserve ordered sequence numbers, not a queue of RGBA images.
            self.serial += max(1, frame.added)
            frame.serial = self.serial
            if self.stepping == frame.key and not self.sync:
                self._queue(frame, time.monotonic())
            self.frames[frame.key] = frame
            self.frames.move_to_end(frame.key)
            while len(self.frames) > _LIMIT:
                self.frames.popitem(last=False)
            if not self.dirty:
                self.dirty = True
                self.changed.notify()

    def close(self):
        with self.changed:
            self.closed = True
            self.changed.notify_all()

    def _run(self):
        fd = None
        try:
            if not self.name.startswith(_PREFIX):
                self._file(_pair_signature(self.name))
                return
            for i in range(5):
                try:
                    fd = _connect(self.name)
                    break
                except OSError as exc:
                    # A short-lived client can close the last server instance
                    # just before its replacement opens. Keep the pending frame
                    # on this worker through both missing and busy pipe states.
                    if getattr(exc, "winerror", None) not in (2, 231) or i == 4:
                        raise
                    time.sleep(0.015)
            self._serve(fd)
        except (OSError, ValueError):
            logging.getLogger(__name__).debug("Live receiver unavailable", exc_info=True)
        finally:
            with self.changed:
                self.closed = True
                self.frames.clear()
                self.samples.clear()
            if fd is not None:
                os.close(fd)

    def _updates(self):
        sent = {}
        last_poll = next_tick = 0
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
                step = self._take(now) if self.samples else None
                next_tick = now + self._interval()
                sent = {k: sent.get(k) for k in self.frames}
                self.dirty = False
            if step:
                frame, remaining = step
                # Slicing a very long drawing must not hold the writer's lock.
                try:
                    sample = frame.before(remaining)
                    frames = [sample if f.key == sample.key else f for f in frames]
                except Exception:
                    logging.getLogger(__name__).debug("Live step unavailable", exc_info=True)
                    with self.changed:
                        self.samples.clear()
            sent.update((f.key, f.serial) for f in frames)
            yield frames
            if self.closed:
                with self.changed:
                    if all(sent.get(f.key) == f.serial for f in self.frames.values()):
                        return

    def _serve(self, fd):
        preview = _Preview()
        for frames in self._updates():
            for frame in frames:
                _write(fd, frame.header())
                reply = os.read(fd, 1)
                if not reply or reply[0] > 5:
                    raise BrokenPipeError()
                # Only opt-in senders receive 4/5. Old readers still request 2/3.
                if reply[0] >= 2 or getattr(self, "stepping", None) == frame.key:
                    with self.changed:
                        target = frame.key if reply[0] >= 2 else None
                        natural = reply[0] >= 4
                        if self.stepping != target or self.natural != natural:
                            self.samples.clear()
                            self.stepping, self.natural = target, natural
                if reply in (b"\x00", b"\x03", b"\x05"):
                    if frame.sent:
                        frame.sent.set()
                    continue
                self.painting = True
                size, rgba = preview.pixels(frame)
                self.painting = False
                _write(fd, struct.pack("<II", *size))
                _write(fd, rgba)
                if frame.sent:
                    frame.sent.set()
                del rgba
            preview.expire(watching=bool(self.stepping))

    @staticmethod
    def _newer_packet(fd, info, frame):
        # Under the workspace lock, check only the small header. A superseded
        # publisher may finish a slow render after the next process has saved.
        if len(info) != 28 or info[8:16] == bytes(8):
            return False
        length = struct.unpack_from("<I", info, 24)[0]
        if not 0 < length <= 32768:
            return False
        try:
            prior = json.loads(os.read(fd, length))
            return (
                isinstance(prior, dict)
                and prior.get("key") == frame.key
                and isinstance(prior.get("path"), str)
                and os.path.normcase(prior["path"]) == os.path.normcase(frame.path)
                and type(prior.get("generation")) is int
                and prior["generation"] > frame.generation
            )
        except (ValueError, RecursionError):
            return False

    def _file(self, signature):
        # One user-paired producer per tab, including successive short CLI jobs.
        # Lock byte zero only during transfer. The OS drops the lock on close.
        import msvcrt

        def write(packet, *, end=False):
            nonlocal pulse
            for _ in range(4):
                # FILE_SHARE_READ | WRITE | DELETE, FILE_FLAG_OPEN_REPARSE_POINT.
                # No file creation, parent directory traversal or recursive scan.
                fd = _open_existing(self.name, 7, 0x00200000)
                try:
                    try:
                        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                    except OSError:
                        time.sleep(0.005)
                        continue
                    if os.read(fd, 40) != signature:
                        raise ValueError("The workspace is no longer paired")
                    info = os.read(fd, 28)
                    if packet:
                        if _Sender._newer_packet(fd, info, frame):
                            return None
                    elif info[:8] != pulse:
                        return None  # Do not revive or disconnect a different writer.
                    os.lseek(fd, 40, os.SEEK_SET)
                    # Invalidate the old generation before writing potentially
                    # long pixel data so a killed writer cannot leave a torn frame.
                    if packet:
                        _write(fd, bytes(16))
                        for part in packet:
                            _write(fd, part)
                        os.ftruncate(fd, os.lseek(fd, 0, os.SEEK_CUR))
                        os.lseek(fd, 40, os.SEEK_SET)
                    pulse = bytes(8) if end else secrets.token_bytes(8)
                    _write(fd, pulse)
                    if packet:
                        _write(fd, secrets.token_bytes(8))
                    return True
                finally:
                    os.close(fd)
            return False

        last = 0
        pulse = b""
        preview = _Preview()
        for frames in self._updates():
            frame = frames[-1]
            if frame.serial > last:
                # Announce a cold canvas before the first render. Skip an old
                # process that has already been superseded by a later save.
                if not last and write((bytes(8), frame.header())) is None:
                    last = frame.serial
                    continue
                self.painting = True
                size, rgba = preview.pixels(frame)
                self.painting = False
                dimensions = struct.pack("<II", *size) if rgba else b"\xff" * 8
                if write((dimensions, frame.header(), rgba)) is not False:
                    last = frame.serial
                del rgba
            else:
                write(None)
            preview.expire()
        if pulse:
            write(None, end=True)


def _get_sender():
    global _sender, _next_check
    now = time.monotonic()
    if now < _next_check:
        return _sender if _sender and not _sender.closed else None
    with _guard:
        if now >= _next_check:
            _next_check = now + 0.75
            # An explicitly paired session never falls back to another desktop.
            target = os.environ.get("IMPASTO_LIVE_FILE")
            if target:
                try:
                    _pair_signature(target)
                    name = target if os.path.isfile(target) else None
                except ValueError:
                    name = None
            else:
                name = _marker()
            if _sender and (_sender.closed or name != _sender.name):
                _sender.close()
                _sender = None
            if name and _sender is None:
                _sender = _Sender(name)
    return _sender


def publish(doc, status, *, failed_base=None, appended=0, reset=False, selected_only=False):
    """Nonblocking unless the producer explicitly requests synchronous demonstration."""
    if not _ENABLED or _preparing.get() or (doc._pending and doc._pending[0].replayed):
        return
    try:
        sender = _get_sender()
        if selected_only and not (isinstance(sender, _Sender) and sender.watching(doc._doc_id)):
            return
        if sender:
            frame = _capture(doc, status, failed_base=failed_base, appended=appended)
            frame.reset = reset
            frame.implicit = selected_only
            if getattr(sender, "sync", False):
                frame.sent = threading.Event()
            sender.put(frame)
            if frame.sent and not frame.sent.wait(
                15 if sender.painting or frame.serial <= 2 else 3
            ):
                sender.sync = False
        else:
            doc._live_preview = None
    except Exception:
        doc._live_preview = None
        logging.getLogger(__name__).debug("Live notification unavailable", exc_info=True)


def _finish():
    if _sender:
        _sender.close()
        _sender.thread.join(timeout=1.5)
        if _sender.painting:
            # A short script can exit before even the first complex composition
            # is available. Only allow extra drain time for a requested render,
            # never for a stalled receiver or ordinary, unobserved work.
            _sender.thread.join(timeout=10.5)


if _ENABLED:
    atexit.register(_finish)
