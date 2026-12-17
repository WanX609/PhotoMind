"""Optional local painting notes. Never read instructions from an opened project."""

import json
import os
import re
import tempfile
import threading
from pathlib import Path

from .styles import NOTES

DEFAULT = """新画先定构图和明暗，按改稿需要分层命名。形状打底，笔触顺着体积走。
改稿先看整体比例和位置，再看明暗与细节。要调整位置时，可用 focus 框选跨层路径，在副本试移并对照原稿。尽早保存可回退的版本，写清改动。"""
LIMIT = 2000
_LOCK = threading.Lock()


def _path():
    root = os.environ.get("IMPASTO_CONFIG_DIR")
    if root:
        return Path(root) / "guide.json"
    return Path.home() / ".impasto" / "guide.json"


def _note(data):
    if not isinstance(data, dict) or type(data.get("enabled")) is not bool:
        raise ValueError("invalid preferences")
    text = data.get("text")
    if not isinstance(text, str) or not text.strip() or len(text) > LIMIT or "\0" in text:
        raise ValueError("invalid text")
    text.encode("utf8")
    return {"enabled": data["enabled"], "text": text}


def _valid_key(key):
    return isinstance(key, str) and re.fullmatch("[a-z][a-z0-9-]{0,31}", key)


def _topic(key, data):
    note = _note(data)
    if key not in NOTES:
        title = data.get("title")
        if (
            not isinstance(title, str)
            or not title.strip()
            or len(title) > 40
            or re.search(r"[\0\r\n]", title)
        ):
            raise ValueError("invalid title")
        title.encode("utf8")
        note["title"] = title.strip()
    return note


def validate(data):
    config = _note(data)
    topics = data.get("topics", {})
    if not isinstance(topics, dict) or not all(map(_valid_key, topics)):
        raise ValueError("invalid topics")
    if topics:
        config["topics"] = {k: _topic(k, v) for k, v in topics.items()}
    return config


def settings():
    try:
        return validate(json.loads(_path().read_text("utf8")))
    except FileNotFoundError:
        return {"enabled": False, "text": DEFAULT}


def _write(config):
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        temp = Path(tmp.name)
    try:
        temp.write_text(json.dumps(config, ensure_ascii=False), "utf8")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def save_settings(data):
    config = validate(data)
    with _LOCK:
        # A legacy client only edits the general guide.
        if "topics" not in data and (topics := settings().get("topics")):
            _write({**config, "topics": topics})
        else:
            _write(config)
    return config


def save_topic(key, note):
    """Update one entry without publishing other drafts. Null deletes a custom note."""
    if not _valid_key(key):
        raise ValueError("invalid topic name")
    with _LOCK:
        config = settings()
        topics = config.setdefault("topics", {})
        if note is None:
            if key in NOTES or key not in topics:
                raise ValueError("cannot delete this topic")
            del topics[key]
        else:
            value = _topic(key, note)
            if key in NOTES and value == {"enabled": True, "text": NOTES[key][1]}:
                topics.pop(key, None)
            else:
                topics[key] = value
        if not topics:
            del config["topics"]
        _write(config)


def _entries(config):
    entries = {
        k: {"title": title, "enabled": True, "text": text, "default": text}
        for k, (title, text) in NOTES.items()
    }
    for key, note in config.get("topics", {}).items():
        entries.setdefault(key, {}).update(note)
    return entries


def editor_settings():
    config = settings()
    return {**config, "default": DEFAULT, "limit": LIMIT, "topics": _entries(config)}


def guide_topics():
    """List names and titles available for explicit lookup, without the note bodies."""
    try:
        entries = _entries(settings())
    except (OSError, ValueError, RecursionError):
        return {}
    return {k: note["title"] for k, note in entries.items() if note["enabled"]}


def painting_guide(topic=None):
    """Read the general guide, or explicitly request one independent style or technique."""
    try:
        config = settings()
    except (OSError, ValueError, RecursionError):
        return ""
    if topic is not None:
        entries = _entries(config)
        if not isinstance(topic, str) or topic not in entries:
            raise ValueError("unknown guide topic")
        config = entries[topic]
    return config["text"] if config["enabled"] else ""
