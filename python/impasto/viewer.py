"""Read-only loopback viewer. The drawing thread publishes state, never pixels or sockets."""

from __future__ import annotations

import io
import json
import logging
import math
import secrets
import threading
import time
from collections import OrderedDict, deque
from dataclasses import dataclass, replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from itertools import islice
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from PIL import Image

from . import guide
from .model import Revision, State
from .render import Renderer, pixels

_ASSETS = {
    "": ("index.html", "text/html"),
    "studio.css": ("studio.css", "text/css"),
    "studio.js": ("studio.js", "text/javascript"),
}


@dataclass(frozen=True)
class _Frame:
    seq: int
    status: str
    version: str
    label: str
    state: State
    recent: tuple[Revision, ...]
    size: tuple[int, int, int]

    def select(self, rev):
        if not rev:
            return self.state
        for row in self.recent:
            if row.id == rev:
                return row.state
        raise KeyError("revision not in live window")

    def describe(self, title, rev):
        state = self.select(rev)
        layers = []

        def visit(keys, parent=None):
            for key in reversed(keys):
                n = state.nodes[key]
                layers.append(
                    {
                        "id": n.id,
                        "name": n.name,
                        "parent": parent,
                        "visible": n.visible,
                        "opacity": n.opacity,
                        "group": n.children is not None,
                        **({"adjustment": n.adjustment} if n.adjustment else {}),
                        "mode": n.mode,
                        "locked": n.locked,
                        "clip": n.clip,
                        "mask": n.mask is not None,
                        "count": n.count,
                    }
                )
                if n.children:
                    visit(n.children, key)

        visit(state.roots)
        return {
            "seq": self.seq,
            "title": title,
            "version": self.version,
            "status": self.status,
            "revision": rev,
            "label": self.label,
            "width": self.size[0],
            "height": self.size[1],
            "active": state.active,
            "layers": layers,
            "operations": sum(n["count"] for n in layers),
            "history": [
                {"id": r.id, "label": r.label, "parent": r.parent, "time": r.created}
                for r in self.recent
            ],
        }


def _png(image):
    out = io.BytesIO()
    image.save(out, "PNG", compress_level=2)
    return out.getvalue()


class _Studio:
    """Rendering is serialized independently of publishing and socket writes."""

    def __init__(self, max_side):
        self.max_side = max_side
        self.lock = threading.Lock()
        self.renderer = None
        self.cache = OrderedDict()

    def _image(self, surface, size, side):
        im = Image.fromarray(pixels(surface, (0, 0, *size[:2])))
        if max(im.size) > side:
            im.thumbnail((side, side), Image.Resampling.LANCZOS)
        return im

    def _thumbnail(self, surface, size, side=60):
        """Reduce the occupied part of a sparse layer on the full canvas sampling grid."""
        w, h = size[:2]
        span = max(w, h)
        if span < side * 4:
            return self._image(surface, size, side)
        occupied = surface.tile_bounds()
        if occupied == (0, 0, w, h):
            return self._image(surface, size, side)
        # Fit the integer dimensions to the aspect ratio of the complete artwork.
        target = min(
            (
                (max(1, fn(w * side / span)), max(1, fn(h * side / span)))
                for fn in (math.floor, math.ceil)
            ),
            key=lambda dims: abs(w / h - dims[0] / dims[1]),
        )
        if occupied is None:
            return Image.new("RGBA", target)
        # Thumbnail uses a 2x intermediate before Lanczos. Align every source
        # rectangle to that grid, including the partial last row and column.
        fx, fy = max(1, w // (2 * target[0])), max(1, h // (2 * target[1]))
        x, y, right, bottom = occupied
        rect = (
            x - x % fx,
            y - y % fy,
            min(w, math.ceil(right / fx) * fx),
            min(h, math.ceil(bottom / fy) * fy),
        )
        tile = Image.fromarray(pixels(surface, rect)).convert("RGBa").reduce((fx, fy))
        reduced = Image.new("RGBa", (math.ceil(w / fx), math.ceil(h / fy)))
        reduced.paste(tile, (x // fx, y // fy))
        return reduced.resize(target, Image.Resampling.LANCZOS, box=(0, 0, w / fx, h / fy)).convert(
            "RGBA"
        )

    def request(self, frame, route, args):
        rev, layer = args.get("rev"), args.get("layer")
        state = frame.select(rev)
        toggles = sorted(set(filter(None, args.get("toggle", "").split(","))))
        if toggles:
            state = state.clone()
            for key in toggles:
                n = state.nodes[key]
                n.visible = not n.visible
        key = frame.seq, route, rev, layer, tuple(toggles)
        with self.lock:
            if key in self.cache:
                self.cache.move_to_end(key)
                return self.cache[key]
            if self.renderer is None or self.renderer.size != frame.size:
                self.renderer = Renderer(*frame.size, cache_mb=256)
                self.cache.clear()
            renderer = self.renderer
            if route == "sample":
                x, y = int(args["x"]), int(args["y"])
                if not (0 <= x < frame.size[0] and 0 <= y < frame.size[1]):
                    raise ValueError("point outside canvas")
                pixel = renderer.draw(state, layer, point=(x, y), committed=True)
                return {"rgba": list(pixel.sample(0, 0)), "x": x, "y": y, "seq": frame.seq}
            if route == "thumbs.png":
                # Use the same layer IDs and top-to-bottom order as the inspector.
                rows = frame.describe("", rev)["layers"][:96]
                sheet = Image.new("RGBA", (64, len(rows) * 46))
                for i, row in enumerate(rows):
                    if row["group"] or not row["count"]:
                        continue
                    surface = renderer.draw(state, row["id"])
                    thumb = self._thumbnail(surface, frame.size)
                    thumb.thumbnail((60, 42))
                    sheet.paste(thumb, ((64 - thumb.width) // 2, i * 46 + (46 - thumb.height) // 2))
                data = _png(sheet)
            else:
                surface = renderer.draw(state, layer, committed=True)
                data = _png(self._image(surface, frame.size, self.max_side))
            # Bound history in both frames and encoded bytes, including any local visibility mix.
            self.cache[key] = data
            while len(self.cache) > 8 or sum(map(len, self.cache.values())) > 32 * 1024**2:
                self.cache.popitem(last=False)
            return data


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False
    request_queue_size = 32

    def handle_error(self, request, client_address):
        # Disconnects while a browser is navigating do not affect the writer.
        import sys

        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            super().handle_error(request, client_address)


class _Handler(BaseHTTPRequestHandler):
    _POST_LIMIT = 32768

    def setup(self):
        super().setup()
        self.connection.settimeout(15)

    def log_message(self, *args):
        # Request paths contain a session capability. Do not log them.
        pass

    def reply(self, code, payload, mime="application/json"):
        if not isinstance(payload, bytes):
            payload = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", mime if mime == "image/png" else mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; "
            "base-uri 'none'; frame-ancestors 'none'; object-src 'none'; form-action 'none'",
        )
        self.end_headers()
        self.wfile.write(payload)

    def do_POST(self):
        view = self.server.viewer
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if self.path != view._prefix + "guide":
            return self._reject_post(405, "read only", length)
        if (
            self.headers.get("Host") != view.host
            or self.headers.get("Origin") != view.origin
            or self.headers.get_content_type() != "application/json"
        ):
            return self._reject_post(403, "invalid session", length)
        if not 0 < length <= self._POST_LIMIT:
            return self.reply(400, {"error": "invalid guide"})
        try:
            body = self.rfile.read(length)
            if len(body) != length:
                raise ValueError("truncated request")
            data = json.loads(body.decode("utf8"))
            if isinstance(data, dict) and "topic" in data:
                if "note" not in data:
                    raise ValueError("missing note")
                guide.save_topic(data["topic"], data["note"])
                return self.reply(200, {"topic": data["topic"]})
            return self.reply(200, guide.save_settings(data))
        except (ValueError, RecursionError):
            return self.reply(400, {"error": "invalid guide"})
        except OSError:
            return self.reply(500, {"error": "cannot save guide"})

    def _reject_post(self, code, reason, length):
        # Headers and body can arrive separately. Closing with unread bytes
        # can reset a Windows loopback connection before the error is read.
        # Reply first, then discard only a bounded body, without decoding it.
        self.close_connection = True
        self.reply(code, {"error": reason})
        if 0 < length <= self._POST_LIMIT:
            self.connection.settimeout(1)
            self.rfile.read(length)

    def do_GET(self):
        view = self.server.viewer
        url = urlsplit(self.path)
        if (
            self.headers.get("Host") != view.host
            or not url.path.startswith(view._prefix)
            or self.headers.get("Origin", view.origin) != view.origin
        ):
            return self.reply(404, {"error": "unknown session"})
        route = url.path[len(view._prefix) :]
        if route == "guide":
            try:
                return self.reply(200, guide.editor_settings())
            except (ValueError, OSError, RecursionError):
                return self.reply(500, {"error": "cannot read guide"})
        if route in _ASSETS:
            file, mime = _ASSETS[route]
            return self.reply(200, (Path(__file__).with_name("studio") / file).read_bytes(), mime)
        if route not in ("state", "frame.png", "thumbs.png", "sample"):
            return self.reply(404, {"error": "unknown resource"})
        try:
            args = {k: v[0] for k, v in parse_qs(url.query, max_num_fields=12).items()}
            frame = view._read(int(args.get("seq", 0)), int(args.get("since", -1)))
            if frame is None:
                return self.reply(409, {"error": "refresh to the newest frame"})
            if route == "state":
                data = frame.describe(view.title, args.get("rev"))
                data["notice"] = view.notice
                return self.reply(200, data)
            data = view._studio.request(frame, route, args)
            return self.reply(
                200, data, "image/png" if route.endswith(".png") else "application/json"
            )
        except (KeyError, ValueError, OverflowError, TypeError):
            return self.reply(400, {"error": "invalid revision, layer or point"})
        except Exception:
            logging.getLogger(__name__).debug("Frame cannot be rendered", exc_info=True)
            return self.reply(500, {"error": "preview failed"})


class Viewer:
    """Local read-only viewer. Start with canvas.viewer() or Viewer.watch(path)."""

    def __init__(
        self, canvas, *, title="PhotoMind", port=0, fps=8, max_side=2048, open_browser=False
    ):
        canvas._idle()
        if not (0 < fps <= 60 and type(max_side) is int and 16 <= max_side <= 8192):
            raise ValueError("fps must be in (0,60] and max_side in [16,8192]")
        self.title = str(title)
        self.notice = ""
        self._interval = 1 / fps
        self._next = 0.0
        self._frames = deque(maxlen=4)
        self._condition = threading.Condition()
        self._stopped = threading.Event()
        self._studio = _Studio(max_side)
        self._canvas = canvas
        self._watcher = None
        self._prefix = "/" + secrets.token_urlsafe(24) + "/"
        self._publish(canvas, "committed")
        self._server = _Server(("127.0.0.1", port), _Handler)
        self._server.viewer = self
        self.host = "127.0.0.1:" + str(self._server.server_port)
        self.origin = "http://" + self.host
        self.url = self.origin + self._prefix
        self._thread = threading.Thread(
            target=self._server.serve_forever, args=(0.05,), name="Impasto viewer", daemon=True
        )
        self._thread.start()
        canvas._viewers.add(self)
        if open_browser:
            self.open()

    def _publish(self, doc, status):
        """Publish a small immutable descriptor. Never acquire the renderer lock here."""
        if self._stopped.is_set():
            return
        current = doc._history[doc.version]
        if status == "preview":
            now = time.monotonic()
            if now < self._next:
                return
            self._next = now + self._interval
            if doc._pending:
                state, label = doc._display_state(), doc._pending[0].name
            else:
                state, label = doc._state.clone(), doc._edit_label
        else:
            state, label = current.state, current.label
        recent = list(islice(reversed(doc._history.values()), 256))
        if not any(r is current for r in recent):
            recent.append(current)
        # A new drawing after a long undo can be recent while its parent is not.
        if current.parent and not any(r.id == current.parent for r in recent):
            recent.append(doc._history[current.parent])
        with self._condition:
            seq = self._frames[-1].seq + 1 if self._frames else 1
            self._frames.append(
                _Frame(
                    seq,
                    status,
                    current.id,
                    label,
                    state,
                    tuple(reversed(recent)),
                    doc._renderer.size,
                )
            )
            self._condition.notify_all()

    def _read(self, seq, since):
        with self._condition:
            if not seq and since == self._frames[-1].seq:
                self._condition.wait_for(
                    lambda: since != self._frames[-1].seq or self._stopped.is_set(), timeout=6
                )
            if not seq:
                return self._frames[-1]
            return next((frame for frame in self._frames if frame.seq == seq), None)

    @classmethod
    def watch(cls, path, **options):
        """Follow changes saved by another process, without keeping a database open."""
        from .canvas import Canvas

        path = Path(path).resolve(strict=True)

        def signature():
            stat = path.stat()
            return stat.st_ino, stat.st_mtime_ns, stat.st_size

        init = signature()
        options.setdefault("title", path.stem)
        viewer = cls(Canvas.open(path), **options)
        viewer._canvas._viewers.discard(viewer)
        viewer._canvas = None

        def follow():
            last = init
            while not viewer._stopped.wait(0.35):
                try:
                    now = signature()
                    if now != last or viewer.notice:
                        c = Canvas.open(path)
                        viewer.notice = ""
                        viewer._publish(c, "committed")
                        last = now
                except Exception:
                    logging.getLogger(__name__).debug("File reload failed", exc_info=True)
                    if not viewer.notice:
                        viewer.notice = "暂时无法重新读取工程，保留上一次预览"
                        with viewer._condition:
                            prior = viewer._frames[-1]
                            viewer._frames.append(replace(prior, seq=prior.seq + 1))
                            viewer._condition.notify_all()

        viewer._watcher = threading.Thread(
            target=follow, name="Impasto project watcher", daemon=True
        )
        viewer._watcher.start()
        return viewer

    def open(self):
        """Explicitly open the session in the default browser."""
        import webbrowser

        return webbrowser.open(self.url, new=2)

    def wait(self):
        """Keep a standalone session available until interrupted or closed."""
        try:
            while not self._stopped.wait(0.5):
                pass
        except KeyboardInterrupt:
            self.close()

    def close(self):
        if self._stopped.is_set():
            return
        self._stopped.set()
        if self._canvas is not None:
            self._canvas._viewers.discard(self)
            self._canvas = None
        with self._condition:
            self._condition.notify_all()
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=2)
        if self._watcher is not None:
            self._watcher.join(timeout=2)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
