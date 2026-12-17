"""Optional local painting notes. Never read instructions from an opened project."""

import json
import os
import tempfile
from pathlib import Path

DEFAULT = """新画先定构图和明暗，按改稿需要分层命名。形状打底，笔触顺着体积走。
改稿先看整体比例和位置，再看明暗与细节。要调整位置时，可用 focus 框选跨层路径，在副本试移并对照原稿。尽早保存可回退的版本，写清改动。"""
LIMIT = 2000


def _path():
    root = os.environ.get("IMPASTO_CONFIG_DIR")
    if root:
        return Path(root) / "guide.json"
    return Path.home() / ".impasto" / "guide.json"


def validate(data):
    if not isinstance(data, dict) or type(data.get("enabled")) is not bool:
        raise ValueError("invalid preferences")
    text = data.get("text")
    if not isinstance(text, str) or not text.strip() or len(text) > LIMIT or "\0" in text:
        raise ValueError("invalid text")
    text.encode("utf8")
    return {"enabled": data["enabled"], "text": text}


def settings():
    try:
        return validate(json.loads(_path().read_text("utf8")))
    except FileNotFoundError:
        return {"enabled": False, "text": DEFAULT}


def save_settings(data):
    config = validate(data)
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        temp = Path(tmp.name)
    try:
        temp.write_text(json.dumps(config, ensure_ascii=False), "utf8")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)
    return config


def painting_guide():
    """Return the enabled user guide or an empty string. No implicit model calls."""
    try:
        config = settings()
    except (OSError, ValueError, RecursionError):
        return ""
    return config["text"] if config["enabled"] else ""
