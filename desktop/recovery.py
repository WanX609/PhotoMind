"""Coalesced native recovery. Never change the open file's save token or renderer."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from threading import Condition, Thread
from time import monotonic, time
from types import SimpleNamespace
from uuid import uuid4

from impasto import storage


def frozen(doc):
    """Snapshot on the owner thread. Committed revisions share immutable pages."""
    doc._idle()
    return SimpleNamespace(
        _doc_id=doc._doc_id,
        _history=doc._history.copy(),
        _choices=doc._choices.copy(),
        _version_names=doc._version_names.copy(),
        _redo=doc._redo.copy(),
        _renderer=SimpleNamespace(size=doc._renderer.size),
        _file_versions={},
        version=doc.version,
        width=doc.width,
        height=doc.height,
        size=doc.size,
    )


@dataclass
class Record:
    file: Path
    title: str
    versions: dict = field(default_factory=dict)
    written: str | None = None
    saved_at: int = 0
    error: str = ""


class Recovery:
    """One lazily started writer. At most one pending snapshot per canvas."""

    def __init__(self, root, delay=1.2, maximum=8):
        self.root = Path(root).resolve()
        self.delay, self.maximum = delay, maximum
        self.records = {}
        self.pending = {}
        self.active = None
        self.thread = None
        self.stopping = False
        self.cv = Condition()

    def _schedule(self, record, snapshot):
        now = monotonic()
        with self.cv:
            deadline = self.pending.get(record.file, (now + self.maximum,))[0]
            due = min(deadline, now + self.delay) if snapshot is not None else now
            self.pending[record.file] = deadline, due, record, snapshot
            if self.thread is None:
                self.thread = Thread(target=self._writer, name="PhotoMind recovery")
                self.thread.start()
            self.cv.notify_all()

    def changed(self, key, session, title):
        if session.saved == session.doc.version:
            self.release(key)
            return
        if key not in self.records:
            name = session.path.stem if session.path else str(title or "未命名工程")[:150]
            self.records[key] = Record(self.root / (uuid4().hex + ".photomind"), name)
        self._schedule(self.records[key], frozen(session.doc))

    def resume(self, key, doc, path, title):
        path = Path(path).resolve()
        if path.parent != self.root or path not in doc._file_versions:
            raise ValueError("恢复记录无效")
        self.records[key] = Record(
            path,
            title,
            {path: doc._file_versions[path]},
            doc.version,
            int(path.stat().st_mtime * 1000),
        )

    def release(self, key):
        record = self.records.pop(key, None)
        if record:
            self._schedule(record, None)

    def state(self, key):
        with self.cv:
            r = self.records.get(key)
            if r is None:
                return {}
            return {
                "revision": r.written,
                "time": r.saved_at,
                "error": r.error,
                "pending": r.file in self.pending or self.active == r.file,
            }

    def flush(self):
        with self.cv:
            self.stopping = True
            self.cv.notify_all()
        if self.thread:
            self.thread.join()

    def _writer(self):
        while True:
            with self.cv:
                self.active = None
                self.cv.notify_all()
                if not self.pending:
                    if self.stopping:
                        return
                    self.cv.wait()
                    continue
                _, due, record, snap = min(self.pending.values(), key=lambda item: item[1])
                remaining = due - monotonic()
                if remaining > 0 and not self.stopping:
                    self.cv.wait(remaining)
                    continue
                self.active = record.file
                del self.pending[record.file]
            path = record.file
            meta = path.with_suffix(".json")
            try:
                if snap is None:
                    path.unlink(missing_ok=True)
                    meta.unlink(missing_ok=True)
                    continue
                self.root.mkdir(parents=True, exist_ok=True)
                if not record.versions:
                    # The small sidecar is only a display title, never a path to write to.
                    with meta.open("w", encoding="utf8") as out:
                        json.dump({"title": record.title}, out, ensure_ascii=False)
                snap._file_versions = record.versions
                storage.save(snap, path)
                with self.cv:
                    record.written = snap.version
                    record.saved_at = int(time() * 1000)
                    record.error = ""
            except Exception as exc:  # noqa: BLE001 - surface errors and retry without losing other work
                with self.cv:
                    record.error = str(exc)[:360]
                    if snap is not None and not self.stopping and path not in self.pending:
                        retry = monotonic() + 15
                        self.pending[path] = retry, retry, record, snap
