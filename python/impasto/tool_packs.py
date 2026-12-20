"""Opt-in data-only interchange. Never discover or activate desktop extensions."""

from __future__ import annotations

import json
import re

from .files import publish
from .techniques import TechniqueBook, _encode

_LIMIT = 256 * 1024
_FIELDS = {"api", "id", "name", "description", "version"}


def _text(value, limit):
    return (
        isinstance(value, str)
        and 0 < len(value.encode("utf-16-le")) <= limit * 2
        and value.strip()
        and all(c.isprintable() for c in value)
    )


def _check(manifest, tools):
    if (
        not isinstance(manifest, dict)
        or set(manifest) - {"swatches"} != _FIELDS
        or type(manifest["api"]) is not int
        or manifest["api"] != 2
    ):
        raise ValueError("expected a data-only PhotoMind API 2 manifest")
    key, version = manifest["id"], manifest["version"]
    if (
        not _text(key, 72)
        or key.startswith("photomind.")
        or not re.fullmatch(r"[a-z][a-z0-9-]*(\.[a-z][a-z0-9-]*)+", key)
        or not _text(manifest["name"], 44)
        or not _text(manifest["description"], 256)
        or not _text(version, 26)
        or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version)
        or any(int(n) > 2147483647 for n in version.split("."))
    ):
        raise ValueError("use a non-reserved id like artist.fog and a three-part version")
    colors = manifest.get("swatches", [])
    if "swatches" in manifest and (
        not isinstance(colors, list)
        or not 1 <= len(colors) <= 24
        or not all(isinstance(c, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", c) for c in colors)
    ):
        raise ValueError("expected 1..24 #RRGGBB swatches")
    if not isinstance(tools, dict) or len(tools) > 12 or not (tools or colors):
        raise ValueError("a pack needs 1..12 techniques")
    if len({k.casefold() for k in tools}) != len(tools):
        raise ValueError("technique names must be unique")
    recipes = {}
    for key, spec in tools.items():
        if not _text(key, 64) or not re.fullmatch(r"[\w-]+", key):
            raise ValueError("invalid technique name")
        recipes[key] = TechniqueBook._decode(_encode(spec))
    return recipes


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate package field")
    return obj


def read(path, *, decoded=False):
    with path.open("rb") as stream:
        data = stream.read(_LIMIT + 1)
    if len(data) > _LIMIT:
        raise ValueError("package exceeds 256 KiB")
    try:
        outer = json.loads(data.decode("utf8"), object_pairs_hook=_unique)
    except RecursionError as error:
        raise ValueError("package nesting too deep") from error
    body = outer.get("package") if isinstance(outer, dict) else None
    if not isinstance(body, dict) or len(outer) != 1 or set(body) - {"techniques"} != {"manifest"}:
        raise ValueError("expected a data-only technique pack, without scripts or permissions")
    recipes = _check(body["manifest"], body.get("techniques", {}))
    return (body["manifest"], recipes) if decoded else body


def write(book, path, techniques, *, name=None, description=None, version="1.0.0", swatches=None):
    if isinstance(techniques, str):
        techniques = [techniques]
    if not isinstance(techniques, (list, tuple)) or not 1 <= len(techniques) <= 12:
        raise ValueError("specify 1..12 saved techniques")
    tools = {key: json.loads(book.dump(key)) for key in techniques}
    if len(tools) != len(techniques):
        raise ValueError("duplicate technique")
    first = next(iter(tools))
    manifest = {
        "api": 2,
        "id": path.stem,
        "version": version,
        "name": name if name is not None else first[:44],
        "description": description
        if description is not None
        else (tools[first]["description"] or ", ".join(tools)[:256]),
    }
    if swatches is not None:
        manifest["swatches"] = swatches
    _check(manifest, tools)
    output = json.dumps(
        {"package": {"manifest": manifest, "techniques": tools}},
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    ).encode("utf8")
    if len(output) > _LIMIT:
        raise ValueError("package exceeds 256 KiB")
    publish(path, lambda stream: stream.write(output), overwrite=False)
    return {"id": path.stem, "version": version, "techniques": list(tools)}
