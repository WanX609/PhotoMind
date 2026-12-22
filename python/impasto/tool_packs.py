"""Opt-in data-only interchange. Never discover or activate desktop extensions."""

from __future__ import annotations

import hashlib
import json
import re

from ._pack_manifest import LIMIT as _LIMIT
from ._pack_manifest import require_tool_host, text, unique, validate_data
from .files import publish
from .techniques import TechniqueBook, _encode


def _check(manifest, tools):
    validate_data(manifest)
    if not isinstance(tools, dict) or len(tools) > 12:
        raise ValueError("expected up to 12 techniques")
    if not tools and not any(manifest.get(k) for k in ("swatches", "commands", "canvases")):
        raise ValueError("a pack needs a technique, palette, canvas or command template")
    if len({k.casefold() for k in tools}) != len(tools):
        raise ValueError("technique names must be unique")
    recipes = {}
    for key, spec in tools.items():
        if not text(key, 64) or not re.fullmatch(r"[\w-]+", key):
            raise ValueError("invalid technique name")
        recipes[key] = TechniqueBook._decode(_encode(spec))
    return recipes


def read(path, *, decoded=False):
    with path.open("rb") as stream:
        data = stream.read(_LIMIT + 1)
    return decode(data, decoded=decoded)


def decode(data, *, decoded=False):
    """Apply exactly the same validation to workspace and published data."""
    if len(data) > _LIMIT:
        raise ValueError("package exceeds 256 KiB")
    try:
        outer = json.loads(data.decode("utf8"), object_pairs_hook=unique)
    except RecursionError as error:
        raise ValueError("package nesting too deep") from error
    body = outer.get("package") if isinstance(outer, dict) else None
    if not isinstance(body, dict) or len(outer) != 1 or set(body) - {"techniques"} != {"manifest"}:
        raise ValueError("expected a data-only technique pack, without scripts or permissions")
    recipes = _check(body["manifest"], body.get("techniques", {}))
    return (body["manifest"], recipes) if decoded else body


def _json_bytes(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


def _encode_pack(manifest, tools):
    _check(manifest, tools)
    require_tool_host(manifest, tools)
    body = {"manifest": manifest}
    if tools:
        body["techniques"] = tools
    output = _json_bytes({"package": body})
    if len(output) > _LIMIT:
        raise ValueError("package exceeds 256 KiB")
    return output


def tool_snapshot(plugin_id, version, name, tools, *, swatches=None, canvases=None):
    """One immutable, unsigned companion for desktop handoff and author builds.

    Recipe-only remains the default. An explicit Agent export may include the
    palette and canvas presets, never prompts, publisher grants or view code.
    """
    manifest = {
        "api": 2,
        "id": plugin_id,
        "version": version,
        "name": name,
        "description": plugin_id,
    }
    if swatches:
        manifest["swatches"] = swatches
    if canvases:
        manifest["canvases"] = canvases
    validate_data(manifest, desktop=True)
    # Keep the original order: v1 pins and the first suggested tool depend on it.
    fingerprint = hashlib.sha256(_json_bytes([manifest, tools])).hexdigest()[:16]
    manifest["id"] = f"shared.{plugin_id.split('.')[-1][:32]}-{fingerprint}"
    return manifest["id"] + ".pmpack", _encode_pack(manifest, tools)


def write(
    book,
    path,
    techniques,
    *,
    name=None,
    description=None,
    version="1.0.0",
    swatches=None,
    canvases=None,
    commands=None,
):
    if isinstance(techniques, str):
        techniques = [techniques]
    if not isinstance(techniques, (list, tuple)) or len(techniques) > 12:
        raise ValueError("specify up to 12 saved techniques")
    tools = {key: json.loads(book.dump(key)) for key in techniques}
    if len(tools) != len(techniques):
        raise ValueError("duplicate technique")
    first = next(iter(tools), None)
    title = name if name is not None else (first or path.stem)[:44]
    fallback = (tools[first]["description"] or ", ".join(tools)[:256]) if first else title
    manifest = {
        "api": 2,
        "id": path.stem,
        "version": version,
        "name": title,
        "description": description if description is not None else fallback,
    }
    for key, value in (("swatches", swatches), ("canvases", canvases), ("commands", commands)):
        if value is not None:
            manifest[key] = value
    output = _encode_pack(manifest, tools)
    publish(path, lambda stream: stream.write(output), overwrite=False)
    return {"id": path.stem, "version": version, "techniques": list(tools)}
