"""Explicitly published data only. Never open the desktop installer or run views."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

from ._pack_manifest import LIMIT, text, unique, version_text
from .techniques import _MAX_BYTES, _NAME, _regular

_ID = re.compile(r"[a-z][a-z0-9-]*(?:\.[a-z][a-z0-9-]*)+")
_HEADER = 16 * 1024


def _directory():
    # Opt out per process with an empty value. Never infer this from a project.
    location = os.environ.get("PHOTOMIND_AGENT_LIBRARY")
    if location is None and os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        location = Path(os.environ["LOCALAPPDATA"]) / "PhotoMind" / "AgentLibrary"
    if not location:
        return None
    path = Path(location)
    if not path.is_absolute() or path.resolve() != path:
        raise ValueError("expected a local Agent library without links")
    return path


def _entry(folder, key, *, load):
    # The header and body are two records in one atomically published file.
    if not isinstance(key, str) or len(key) > 72 or not _ID.fullmatch(key):
        raise ValueError("invalid shared plugin id")
    path = folder / ("shared-" + key + ".jsonl")
    info = path.lstat()
    if not _regular(info) or info.st_size > LIMIT + _HEADER:
        raise ValueError("invalid shared entry")
    with path.open("rb") as stream:
        line = stream.readline(_HEADER)
        if not line.endswith(b"\n") or info.st_size <= len(line):
            raise ValueError("invalid shared entry header")
        row = json.loads(line.decode("utf8"), object_pairs_hook=unique)
        if (
            not isinstance(row, dict)
            or type(row.get("api")) is not int
            or row["api"] != 1
            or row.get("id") != key
            or not text(row.get("name"), 44)
            or not version_text(row.get("version"))
            or not isinstance(row.get("tools"), list)
            or len(row["tools"]) > 12
            or not all(text(k, 64) and _NAME.fullmatch(k) for k in row["tools"])
            or len({k.casefold() for k in row["tools"]}) != len(row["tools"])
            or any(
                type(row.get(k)) is not int or not 0 <= row[k] <= n
                for k, n in (("colors", 24), ("canvases", 12))
            )
            or not (row["tools"] or row["colors"] or row["canvases"])
        ):
            raise ValueError("invalid shared capability metadata")
        if not load:
            return row
        from .tool_packs import decode

        manifest, recipes = decode(stream.read(LIMIT + 1), decoded=True)
        if (
            manifest.get("commands")
            or manifest["description"] != key
            or manifest["version"] != row["version"]
            or manifest["name"] != row["name"]
            or list(recipes) != row["tools"]
            or len(manifest.get("swatches", ())) != row["colors"]
            or len(manifest.get("canvases", ())) != row["canvases"]
        ):
            raise ValueError("shared capability has changed")
        return manifest, recipes


def read_shared(key):
    folder = _directory()
    if folder is None:
        raise ValueError("no Agent library is connected")
    return _entry(folder, key, load=True)


def _shared(term):
    try:
        folder = _directory()
        if folder is None or not folder.is_dir():
            return
        entries = sorted(folder.glob("shared-*.jsonl"))
    except (ValueError, OSError, RuntimeError):
        # An unavailable optional library should not hide tools in the project.
        # A direct lookup still reports the error and never follows a link.
        return
    for path in entries:
        key = path.stem.removeprefix("shared-")
        try:
            row = _entry(folder, key, load=False)
        except (ValueError, OSError, RecursionError, TypeError):
            continue
        if term and not any(term in s.casefold() for s in (key, row["name"], *row["tools"])):
            continue
        yield {
            "name": row["name"],
            "inspect": "pack:shared:" + key,
            "tools": len(row["tools"]),
            "colors": row["colors"],
            "canvases": row["canvases"],
        }


def discover(book, query, offset, limit):
    """Bounded Agent response. Only read package contents on explicit inspection."""
    from itertools import islice

    term = query.casefold()

    def rows():
        yield from _shared(term)
        for path in sorted(book._paths()):
            if term not in path.stem.casefold():
                continue
            try:
                info = path.lstat()
                if _regular(info) and 0 < info.st_size <= _MAX_BYTES:
                    yield {"name": path.stem, "inspect": "tool:" + path.stem}
            except OSError:
                continue
        for pack in book.pack_files():
            if term in pack.casefold():
                yield {"name": pack, "inspect": "pack:" + pack}

    matches = list(islice(rows(), offset, offset + limit + 1))
    page = {"found": matches[:limit]}
    if len(matches) > limit:
        suffix = ":" + query if query else ""
        page["next"] = f"capabilities@{offset + limit}{suffix}"
    return page
