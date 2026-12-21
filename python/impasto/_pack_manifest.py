"""Shared API 2 data contract for the source packer and headless reader.

No renderer, desktop imports, plugin code or filesystem access here.
"""

import re

LIMIT = 256 * 1024
REQUIRED = {"api", "id", "version", "name", "description"}
DATA_FIELDS = REQUIRED | {"canvases", "commands", "swatches", "minHost"}


def require_tool_host(manifest, techniques):
    """Set the minimum desktop reader for newly published parameterized tools."""
    from .techniques import _INPUT_FORMAT

    if any(tool.get("format") == _INPUT_FORMAT for tool in techniques.values()):
        version = manifest.get("minHost", "0.0.0")
        if tuple(map(int, version.split("."))) < (0, 20, 0):
            manifest["minHost"] = "0.20.0"


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate field in manifest or package")
    return result


def text(value, limit):
    return (
        isinstance(value, str)
        and value.isprintable()
        and bool(value.strip())
        and len(value.encode("utf-16-le")) <= 2 * limit
    )


def validate_data(manifest, *, desktop=False):
    if (
        not isinstance(manifest, dict)
        or not REQUIRED.issubset(manifest)
        or type(manifest["api"]) is not int
        or manifest["api"] != 2
    ):
        raise ValueError("expected a PhotoMind API 2 manifest")
    key = manifest["id"]
    if (
        not text(key, 72)
        or not re.fullmatch(r"[a-z][a-z0-9-]*(\.[a-z][a-z0-9-]*)+", key)
        or not text(manifest["name"], 44)
        or not text(manifest["description"], 256)
    ):
        raise ValueError("invalid id, name or description")
    if not desktop and (key.startswith("photomind.") or manifest.keys() - DATA_FIELDS):
        raise ValueError("expected a data-only pack with a non-reserved id like artist.fog")
    for field in ("version", "minHost"):
        if field not in manifest:
            continue
        value = manifest[field]
        if (
            not text(value, 26)
            or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", value)
            or any(int(n) > 2147483647 for n in value.split("."))
        ):
            raise ValueError(f"expected a three-part {field} number")

    if "swatches" in manifest:
        colors = manifest["swatches"]
        if (
            not isinstance(colors, list)
            or not 1 <= len(colors) <= 24
            or not all(isinstance(c, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", c) for c in colors)
        ):
            raise ValueError("expected 1..24 #RRGGBB swatches")
    for field in ("canvases", "commands"):
        entries = manifest.get(field, [])
        if not isinstance(entries, list) or len(entries) > 12:
            raise ValueError(f"expected a list of up to twelve {field}")
        for entry in entries:
            if not isinstance(entry, dict) or not text(entry.get("name"), 32):
                raise ValueError(f"invalid {field} name")
            if field == "commands":
                if entry.keys() != {"name", "text"} or not text(entry["text"], 1000):
                    raise ValueError("expected a plain text command template")
                continue
            if entry.keys() != {"name", "width", "height"}:
                raise ValueError("expected a canvas name, width and height")
            width, height = entry["width"], entry["height"]
            if not all(type(n) is int and 1 <= n <= 8192 for n in (width, height)):
                raise ValueError("canvas dimensions must be integers in 1..8192")
            if width * height > 16_000_000:
                raise ValueError("canvas exceeds 16 megapixels")
