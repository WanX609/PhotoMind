"""Publish an external Windows drawing process to the local desktop app.

The app owns a per-user named pipe and a delete-on-close discovery marker.
A one-byte marker signals that the waiting tab is on screen. A reply byte asks for an advertised frame or skips it. Alternatively an
explicitly paired workspace can receive one temporary frame file. Neither
transport accepts commands or paths. A negotiated stop revokes this producer's
write permission, keeping the last saved project available for takeover.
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

from .files import project_stamp
from .model import PAGE_SIZE, Block, Page, State
from .playback import _prefix
from .render import StackRenderer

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


def _session_marker(ready):
    # Windows releases the mapping when the viewer exits, even after a crash.
    if sys.platform != "win32":
        return None
    from multiprocessing.shared_memory import SharedMemory

    try:
        view = SharedMemory(name=r"Local\PhotoMind-Live-v1")
        try:
            data = bytes(view.buf[:33])
        finally:
            view.close()
    except OSError:
        return None
    if len(data) != 33 or data[0] not in (1, 2) or ready and data[0] != 2:
        return None
    if all(c in b"0123456789abcdef" for c in data[1:]):
        return _PREFIX + data[1:].decode("ascii")
    return None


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
        if latest:
            return latest[1]
    except OSError:
        pass
    if not os.environ.get("IMPASTO_LIVE_DIR"):
        return _session_marker(ready)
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
    # The viewer might already have an active tab. Bind the intent to this
    # project without starting a second process or replacing the previous art
    # with a blank frame. An older viewer can only acknowledge readiness.
    path = os.path.abspath(result["project"])
    marker = _marker()
    registered = _register_target(marker, path)
    try:
        ready = registered or watch(timeout=0) or watch(exe)
    except OSError as exc:
        return {**result, "watch": "failed", "message": str(exc)}
    if not ready:
        return {
            **result,
            "watch": "unavailable",
            "message": "工程已保存。请先检查 PhotoMind 启动状态。若窗口仍在加载，请等待，无需重复启动或建稿。",
        }
    if not registered:
        registered = _register_target(_marker(ready=True), path)
    return {
        **result,
        "watch": "ready",
        "watchTarget": "registered" if registered else "unconfirmed",
    }


def _register_target(marker, path):
    """Ask a *local* viewer to match a future first mark. No project I/O."""
    if not marker or sys.platform != "win32":
        return False
    raw = json.dumps(path, ensure_ascii=False).encode("utf-8")
    if len(raw) > 32768:
        return False
    # Negative lengths are reserved for control requests. A legacy host
    # closes that connection before parsing a frame. No regular SDK paint
    # needs to perform this handshake or wait for a viewer.
    packet = struct.pack("<i", -len(raw)) + raw
    accepted = threading.Event()

    def exchange():
        try:
            fd = _connect(marker)
            try:
                if os.write(fd, packet) == len(packet) and os.read(fd, 1) == b"W":
                    accepted.set()
            finally:
                os.close(fd)
        except OSError:
            pass

    # Even a stale discovery file or an unresponsive pipe cannot block the CLI.
    task = threading.Thread(target=exchange, daemon=True, name="PhotoMind watch")
    task.start()
    task.join(0.4)
    return accepted.is_set()


def watch(app=None, *, timeout=None):
    """Optionally open PhotoMind and wait once for its live tab, before painting.

    Pass the trusted desktop executable explicitly to launch or focus it. Without
    an argument this only waits for a viewer already being opened. A timeout
    never stops a drawing or changes the cadence of subsequent strokes.
    """
    import math

    if timeout is None:
        timeout = 20.0 if app is not None else 8.0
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


class DrawingStopped(RuntimeError):
    """The desktop requested a handover of this writer's last saved version."""


class _WritePermit:
    """One-way stop for one producer only. Never mutates a document from the reader."""

    def __init__(self, doc):
        from .projects import agent_folder

        self.token = secrets.token_hex(16)
        self.lock = threading.Lock()
        self.stopped = False
        self.saved = None
        self.agent = agent_folder(getattr(doc, "_live_agent", None))
        if doc._live_path and doc._live_saved and not doc._live_saved_at:
            try:
                doc._live_saved_at = doc._live_path.stat().st_mtime_ns // 1_000_000
            except OSError:
                pass
        self.remember(doc)

    def remember(self, doc):
        # Immutable revision, independent of a currently open batch or trial.
        if doc._live_saved and doc._live_path in doc._file_versions:
            frame = _capture(doc, "saved", stable=doc._live_saved)
            if not frame.saved:
                return
            self.saved = frame

    def check(self):
        if self.stopped:
            raise DrawingStopped("本轮绘画已由用户停止。请等待交接，重新打开最新工程后再继续。")

    def revoke(self):
        # A save already inside the transaction finishes first. Never wait
        # inside the sender's condition lock or for a synchronous preview.
        with self.lock:
            if self.saved is None or self.stopped:
                return None
            self.stopped = True
            return replace(self.saved, permit=self, stopped=True, reset=True)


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
    permit: _WritePermit | None = None
    stopped: bool = False
    saved_at: int = 0
    file_stamp: str = ""
    retired: tuple[str, ...] = ()

    def inventory(self):
        """Only requested by an active collaboration view. Match this exact frame."""
        layers = []
        stack = [(key, 0) for key in self.state.roots]
        active = self.layer or self.state.active
        added = 0
        if self.pending:
            _, _, pages, tail = self.pending
            added = len(pages) * PAGE_SIZE + len(tail)
        while stack and len(layers) < 256:
            key, depth = stack.pop()
            row = self.state.nodes[key]
            layers.append(
                {
                    "name": str(row.name)[:96],
                    "count": row.count + (added if key == self.layer else 0),
                    "visible": row.visible,
                    "locked": row.locked,
                    "group": row.children is not None,
                    "active": key == active,
                    "depth": depth,
                }
            )
            if row.children:
                stack.extend((child, depth + 1) for child in row.children)
        body = json.dumps(layers, ensure_ascii=False, separators=(",", ":")).encode(
            "utf8", "replace"
        )
        return struct.pack("<I", len(body)) + body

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
            file_stamp="",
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
                "canInspect": True,
                **({"retired": self.retired} if self.retired else {}),
                "writer": self.permit.token if self.permit and self.saved else "",
                "agent": self.permit.agent if self.permit else "",
                "stopped": self.stopped,
                "savedAt": self.saved_at,
                **({"fileStamp": self.file_stamp} if self.file_stamp else {}),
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


def _capture(doc, status, *, failed_base=None, appended=0, stable=None):
    revision = stable or failed_base or doc.version
    record = doc._history[revision]
    label = record.label
    pending = layer = None
    if stable:
        state = record.state
    elif failed_base:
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
    if path and status == "saved" and doc._live_file_stamp is None:
        # Bind to the writer's own save, never to a later file observed on undo.
        try:
            stat = path.stat()
            doc._live_file_stamp = project_stamp(stat.st_mtime_ns, stat.st_size)
        except OSError:
            doc._live_file_stamp = ""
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
        saved_at=doc._live_saved_at,
        file_stamp=(doc._live_file_stamp or "") if status == "saved" else "",
    )


class _LiveRenderer(StackRenderer):
    def _stack(self, state):
        # A viewer can join tens of thousands of strokes into an existing
        # painting. Use the same bounded cold pass as the editor for flat stacks.
        try:
            image = self._cold_stack(state)
            if image is not None:
                return image
        except RuntimeError:
            # A short Python producer may already be shutting down its
            # thread pool. Retry synchronously, retaining no partial work.
            self.clear()
        finally:
            # The backdrop has its own budget and is kept by compose().
            self.composite = None
        return self.draw(state)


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

    def __init__(self, sender=None):
        self.sender = sender
        self.clear()

    def clear(self):
        self.renderer = self.source = self.previous = self.result = None
        self.used = 0

    def expire(self, watching=False):
        # Keep one active canvas warm across planning pauses, release idle viewers early.
        if self.renderer is not None and time.monotonic() - self.used > (75 if watching else 6):
            self.clear()

    def pixels(self, frame):
        if self.sender:
            self.sender.painting = True
            self.sender._progress()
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
                if self.sender:
                    self.renderer.check = self.sender._progress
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
        finally:
            if self.sender:
                self.sender._progress()
                self.sender.painting = False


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
        self.progress = 0.0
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
            current = self.frames.get(frame.key)
            superseded = frame.stopped and current and current.permit is not frame.permit
            if (
                self.closed
                or superseded
                or (frame.permit and frame.permit.stopped and not frame.stopped)
            ):
                if frame.sent:
                    frame.sent.set()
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

    def _progress(self):
        # Called by the renderer between layers and batches, never by a reader.
        self.progress = time.monotonic()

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
                    # A command editing an existing file often commits several
                    # revisions and saves them in one turn. Coalesce just that
                    # initial commit, not an armed first stroke or a saved frame.
                    if (
                        not next_tick
                        and frames
                        and not self.sync
                        and not self.samples
                        and frames[0].saved
                        and frames[0].status == "committed"
                    ):
                        next_tick = now + _NATURAL_INTERVAL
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
                # A process may outlive a canvas. Retire evicted keys exactly once.
                retired = tuple(sent.keys() - self.frames.keys())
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
            if retired:
                frames[0] = replace(frames[0], packet=None, retired=retired)
            sent.update((f.key, f.serial) for f in frames)
            yield frames
            if self.closed:
                with self.changed:
                    if all(sent.get(f.key) == f.serial for f in self.frames.values()):
                        return

    def _serve(self, fd):
        preview = _Preview(self)
        for frames in self._updates():
            for frame in frames:
                _write(fd, frame.header())
                reply = os.read(fd, 1)
                if reply == b"\x06" and frame.permit and frame.saved:
                    settled = frame.permit.revoke()
                    if settled:
                        self.put(settled)
                    if frame.sent:
                        frame.sent.set()
                    continue
                if reply in (b"\x09", b"\x0a", b"\x0c"):
                    _write(fd, frame.inventory())
                    reply = bytes([reply[0] & 7])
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
                size, rgba = preview.pixels(frame)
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
        preview = _Preview(self)
        for frames in self._updates():
            frame = frames[-1]
            if frame.serial > last:
                # Announce a cold canvas before the first render. Skip an old
                # process that has already been superseded by a later save.
                if not last and write((bytes(8), frame.header())) is None:
                    last = frame.serial
                    continue
                size, rgba = preview.pixels(frame)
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
            if isinstance(sender, _Sender) and not sender.paired and not doc._live_trial:
                if doc._live_permit is None:
                    doc._live_permit = _WritePermit(doc)
                frame.permit = doc._live_permit
                frame.saved_at = doc._live_saved_at
                if getattr(doc, "_live_agent", None) and frame.permit.agent == "其他 Agent":
                    from .projects import agent_folder

                    frame.permit.agent = agent_folder(doc._live_agent)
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
    sender = _sender
    if not sender:
        return
    sender.close()
    # A watched large painting may take longer than 12 seconds even on a
    # healthy machine. Only active native work can extend the exit deadline.
    # A hung reader, absent viewer or stalled renderer cannot keep the CLI alive.
    deadline = time.monotonic() + 90
    sender.thread.join(timeout=1.5)
    while sender.thread.is_alive():
        now = time.monotonic()
        remaining = min(deadline, sender.progress + (12 if sender.painting else 1.5)) - now
        if remaining <= 0:
            break
        sender.thread.join(timeout=min(remaining, 1.5))


if _ENABLED:
    atexit.register(_finish)
