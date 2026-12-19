"""Allocate a private folder for each new painting, without relocating existing work."""

import os
import re
from contextlib import contextmanager, suppress
from itertools import count
from pathlib import Path

from .files import EXPORT_FORMATS, PROJECT_SUFFIX

_CLIENTS = {
    "Codex": ("codex",),
    "Claude Code": ("claude", "claude code"),
    "Google Antigravity": ("antigravity", "agy", "google antigravity"),
    "Cursor": ("cursor",),
    "Gemini CLI": ("gemini", "gemini cli"),
    "GitHub Copilot": ("copilot", "github copilot"),
    "DeepSeek Harness": ("dsh", "deepseek harness", "deepseek"),
    "OpenCode": ("opencode",),
}
_MARKERS = {
    "CODEX_THREAD_ID": "Codex",
    "CLAUDECODE": "Claude Code",
    "CURSOR_AGENT": "Cursor",
    "GEMINI_CLI": "Gemini CLI",
    "OPENCODE": "OpenCode",
}


def agent_folder(agent=None):
    """Group by client, never infer a model from the appearance of an image."""
    if agent is None:
        agent = os.getenv("PHOTOMIND_AGENT")
        if not agent:
            hints = {
                name for key, name in _MARKERS.items() if os.getenv(key) not in (None, "", "0")
            }
            if len(hints) == 1:
                return hints.pop()
    name = (agent or "").strip().casefold()
    for client, aliases in _CLIENTS.items():
        if name in aliases:
            return client
    return "其他 Agent"


def projects_root():
    if os.name == "nt":
        import ctypes

        path = ctypes.create_unicode_buffer(260)
        # CSIDL_PERSONAL follows Windows Documents redirection, as does the desktop.
        if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, path) != 0 or not path.value:
            raise OSError("无法定位系统文档目录，请指定工程路径")
        return Path(path.value) / "PhotoMind"
    return Path.home() / "Documents" / "PhotoMind"


@contextmanager
def new_project(title=None, agent=None, *, root=None):
    """Reserve a folder atomically. Remove only our own empty reservation on failure."""
    base = projects_root() if root is None else Path(root)
    name = (
        re.sub(r'[\x00-\x1f<>:"/\\|?*]', "_", title or "").strip(" .")[:64].rstrip(" .") or "未命名"
    )
    if re.match(r"(?i)^(?:con|prn|aux|nul|conin\$|conout\$|(?:com|lpt)[1-9¹²³]) *(?:\.|$)", name):
        name = "_" + name
    group = base / agent_folder(agent)
    if group.is_symlink() or group.resolve().parent != base.resolve():
        raise ValueError("工程目录不能指向其他位置")
    group.mkdir(parents=True, exist_ok=True)
    for n in count(1):
        stem = name if n == 1 else f"{name} ({n})"
        folder = group / stem
        try:
            folder.mkdir()
        except FileExistsError:
            continue
        try:
            yield folder / (stem + PROJECT_SUFFIX)
        finally:
            with suppress(OSError):
                folder.rmdir()
        return


def export_path(project=None, format=None, *, bundle=False):
    """Choose a free name near the project. Callers still use exclusive publication."""
    if bundle:
        if format is not None:
            raise ValueError("omit format when exporting a bundle")
        suffix = ""
    else:
        ext = "png" if format is None else str(format).removeprefix(".").lower()
        if ext not in EXPORT_FORMATS:
            raise ValueError("unsupported export format")
        suffix = "." + ext
    if project is None:
        base, name = projects_root(), "未命名"
        base.mkdir(parents=True, exist_ok=True)
    else:
        path = Path(project).resolve()
        base, name = path.parent, path.stem
    folder = base / "导出"
    if folder.is_symlink() or folder.resolve() != folder:
        raise ValueError("导出目录不能指向其他位置")
    folder.mkdir(exist_ok=True)
    for n in count(1):
        target = folder / ((name if n == 1 else f"{name} ({n})") + suffix)
        if not os.path.lexists(target):
            return target
