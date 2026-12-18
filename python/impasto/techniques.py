"""Portable named paint recipes. Only explicit invocation expands a recipe."""

from __future__ import annotations

import hashlib
import json
import re

from .exporting import publish

_MAX_BYTES = 128 * 1024
_NAME = re.compile(r"[\w-]{1,64}")
_FORMAT = "impasto.technique.1"


def _encode(value):
    data = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    if len(data) > _MAX_BYTES:
        raise ValueError("technique exceeds 128 KiB")
    return data


def _walk(value, slot, depth=0):
    if depth > 24:
        raise ValueError("technique nesting exceeds 24")
    if isinstance(value, dict):
        return {k: _walk(v, slot, depth + 1) for k, v in value.items()}
    if isinstance(value, list):
        return [_walk(v, slot, depth + 1) for v in value]
    if isinstance(value, str) and value.startswith("@"):
        name = value[1:]
        if not name.isidentifier() or len(name) > 48:
            raise ValueError("use @parameter as a complete value")
        return slot(name)
    return value


def _check(spec):
    from .bridge import PAINT

    if (
        not isinstance(spec, dict)
        or set(spec) != {"format", "description", "actions", "defaults"}
        or spec["format"] != _FORMAT
    ):
        raise ValueError("not an Impasto technique")
    desc, steps = spec["description"], spec["actions"]
    if not isinstance(desc, str) or len(desc) > 160 or len(desc.splitlines()) > 1:
        raise ValueError("description must fit on one line (160 characters)")
    if not isinstance(steps, list) or not 1 <= len(steps) <= 64:
        raise ValueError("expected 1..64 paint actions")
    names = set()
    for step in steps:
        if not isinstance(step, dict) or step.get("op") not in PAINT | {"overpaint"}:
            raise ValueError("techniques accept only paint actions and overpaint")
        if "brush_file" in step or "frame" in step:
            raise ValueError("a technique cannot depend on a brush file or preview frame")
        if "as" in step and (not isinstance(step["as"], str) or not step["as"].isidentifier()):
            raise ValueError("expected a fixed alias")
        _walk(step, names.add)
    if not isinstance(spec["defaults"], dict) or not spec["defaults"].keys() <= names:
        raise ValueError("defaults must match @parameters")
    return names


class TechniqueBook:
    """Data-only recipes stored in <workspace>/techniques. No imports or nested recipes."""

    def __init__(self, root="."):
        from .bridge import Workspace

        self._files = Workspace(root)
        self._directory = self._files.root / "techniques"

    def _path(self, name):
        if not isinstance(name, str) or not _NAME.fullmatch(name):
            raise ValueError("use a technique name of 1..64 letters, digits, _ or -")
        path = self._files.path(f"techniques/{name}.json", {"json"})
        if path != self._directory / f"{name}.json":
            raise ValueError("technique links are not allowed")
        return path

    def _read(self, name):
        path = self._path(name)
        if not path.is_file():
            raise ValueError(f"unknown technique {name!r}")
        with path.open("rb") as f:
            data = f.read(_MAX_BYTES + 1)
        if len(data) > _MAX_BYTES:
            raise ValueError("technique exceeds 128 KiB")
        spec = json.loads(data)
        names = _check(spec)
        return spec, names, hashlib.sha256(_encode(spec)).hexdigest()[:16]

    def save(self, name, actions, *, description="", defaults=None, overwrite=False):
        """Publish a JSON recipe. Only trusted SDK callers may opt in to replacement."""
        path = self._path(name)
        spec = {
            "format": _FORMAT,
            "actions": actions,
            "description": description,
            "defaults": {} if defaults is None else defaults,
        }
        data = _encode(spec)
        _check(json.loads(data))
        path.parent.mkdir(exist_ok=True)
        publish(path, lambda out: out.write(data), overwrite=overwrite)
        return self.describe(name)

    def capture(self, name, canvas, mark, *, description=""):
        """Save the procedural brush of one mark. Positions and selections stay private."""
        stroke = canvas.inspect(mark)
        if stroke["kind"] != "stroke":
            raise ValueError("select an actual brush stroke")
        tip = stroke["brush"]
        if tip.tip or tip.texture:
            raise ValueError("use Brush.save to keep a bitmap tip or texture")
        action = {
            "op": "stroke",
            "path": "@path",
            "size": "@size",
            "color": "@color",
            "seed": "@seed",
            **json.loads(tip.settings()),
        }
        defaults = {
            "color": "#" + bytes(stroke["color"]).hex(),
            "size": stroke["size"],
            "seed": stroke["seed"],
        }
        return self.save(name, [action], description=description, defaults=defaults)

    def describe(self, name, *, source=False):
        """List parameters without expanding large paths or actions by default."""
        spec, names, digest = self._read(name)
        result = {
            "name": name,
            "description": spec["description"],
            "required": sorted(names - spec["defaults"].keys()),
            "defaults": spec["defaults"] if source else sorted(spec["defaults"]),
            "revision": digest,
        }
        if source:
            result["actions"] = spec["actions"]
        return result

    def catalog(self, query="", *, limit=12, offset=0):
        """Search names and descriptions. Ignore unrelated or invalid files."""
        if type(limit) is not int or not 1 <= limit <= 100 or type(offset) is not int or offset < 0:
            raise ValueError("use limit 1..100 and offset >= 0")
        if not isinstance(query, str):
            raise TypeError("query must be text")
        words = set(query.casefold().split())
        ranked = []
        if self._directory.resolve() != self._directory:
            raise ValueError("technique directory links are not allowed")
        for path in self._directory.glob("*.json"):
            try:
                item = self.describe(path.stem)
            except (ValueError, TypeError, OSError, RecursionError):
                continue
            name = item["name"].casefold()
            desc = item["description"].casefold()
            score = sum(2 if w in name else int(w in desc) for w in words)
            if score or not words:
                ranked.append((-score, name, item))
        ranked.sort(key=lambda row: row[:2])
        return [item for _, _, item in ranked[offset : offset + limit]]

    def expand(self, name, params=None, *, revision=None):
        """Resolve whole values once, with no evaluation or interpolation."""
        spec, names, digest = self._read(name)
        if revision is not None and revision != digest:
            raise ValueError(f"technique {name!r} has changed")
        if params is None:
            params = {}
        if not isinstance(params, dict) or params.keys() - names:
            raise ValueError(f"expected parameters {sorted(names)}")
        values = spec["defaults"] | json.loads(_encode(params))
        missing = names - values.keys()
        if missing:
            raise ValueError(f"missing parameters {sorted(missing)}")
        return _walk(spec["actions"], values.__getitem__)

    def use(self, canvas, name, params=None, *, revision=None):
        """Paint in one undo step. Keep ordinary mark IDs, independent of this file."""
        from .bridge import _execute

        actions = self.expand(name, params, revision=revision)
        ids = []
        with canvas._change(name):
            _execute(canvas, actions, self._files, canvas.version, capture=ids)
        return ids
