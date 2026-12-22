"""Portable named paint recipes. Only explicit invocation expands a recipe."""

from __future__ import annotations

import hashlib
import inspect
import json
import os
import re
import stat
import sys
from functools import lru_cache
from itertools import islice
from pathlib import Path

from .files import publish

_MAX_BYTES = 128 * 1024
_NAME = re.compile(r"[\w-]{1,64}")
_FORMAT = "impasto.technique.1"
_INPUT_FORMAT = "impasto.technique.2"
_FIELDS = {"format", "description", "actions", "defaults"}
_EXTRA = {"controls", "example"}


@lru_cache(maxsize=32)
def _signature(op):
    from .canvas import Canvas

    return inspect.signature(getattr(Canvas, op))


def _encode(value, *, sort_keys=False):
    data = json.dumps(
        value, ensure_ascii=False, allow_nan=False, separators=(",", ":"), sort_keys=sort_keys
    ).encode()
    if len(data) > _MAX_BYTES:
        raise ValueError("technique exceeds 128 KiB")
    return data


def _revision_bytes(spec):
    # Preserve existing v1 pins. Editors can reorder v2 keys without changing a pin.
    if not isinstance(spec, dict) or spec.get("format") not in (_FORMAT, _INPUT_FORMAT):
        raise ValueError("not an Impasto technique")
    return _encode(spec, sort_keys=spec["format"] == _INPUT_FORMAT)


def _regular(info):
    return (
        stat.S_ISREG(info.st_mode)
        and info.st_nlink == 1
        and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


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
    from .bridge import PORTABLE

    if not isinstance(spec, dict) or not _FIELDS <= spec.keys():
        raise ValueError("not an Impasto technique")
    extra = spec.keys() - _FIELDS
    if extra - _EXTRA or spec["format"] != (_INPUT_FORMAT if extra else _FORMAT):
        raise ValueError("not an Impasto technique")
    desc, steps = spec["description"], spec["actions"]
    if not isinstance(desc, str) or len(desc) > 160 or len(desc.splitlines()) > 1:
        raise ValueError("description must fit on one line (160 characters)")
    if not isinstance(steps, list) or not 1 <= len(steps) <= 64:
        raise ValueError("expected 1..64 paint actions")
    names, aliases = set(), set()
    for index, step in enumerate(steps):
        if (
            not isinstance(step, dict)
            or not isinstance(step.get("op"), str)
            or step["op"] not in PORTABLE
        ):
            raise ValueError("techniques accept only paint actions and overpaint")
        if "brush_file" in step or "frame" in step:
            raise ValueError("a technique cannot depend on a brush file or preview frame")
        if "as" in step:
            alias = step["as"]
            if not isinstance(alias, str) or not alias.isidentifier() or alias in aliases:
                raise ValueError("expected a unique fixed alias")
            aliases.add(alias)
        try:
            _signature(step["op"]).bind(
                None, **{k: v for k, v in step.items() if k not in ("op", "as")}
            )
        except TypeError as error:
            raise ValueError(f"actions[{index}] {step['op']}: {error}") from error
        _walk(step, names.add)
    if not isinstance(spec["defaults"], dict) or not spec["defaults"].keys() <= names:
        raise ValueError("defaults must match @parameters")
    if extra:
        from ._tool_inputs import check_controls, check_values

        controls = spec.get("controls", {})
        check_controls(controls, names)
        check_values(controls, spec["defaults"])
        if "example" in spec:
            example = spec["example"]
            if (
                not isinstance(example, dict)
                or not names - spec["defaults"].keys() <= example.keys() <= names
                or len(_encode(example)) > 8192
            ):
                raise ValueError("example must supply all required parameters and fit in 8 KiB")
            check_values(controls, example)
    return names


def pen_controls(actions):
    """Find the three bindings needed for a freehand gesture on a single layer."""
    first = actions[0]
    slots = {}
    for field in ("path", "color", "size"):
        value = first.get(field)
        if not isinstance(value, str) or not value.startswith("@"):
            return None
        slots[field] = value[1:]
    if len(set(slots.values())) != len(slots):
        return None
    aliases = set()
    for step in actions:
        if "layer" in step or "inside" in step:
            return None
        kind = step["op"]
        if kind == "follow_stroke":
            if not isinstance(step.get("source"), str) or step["source"] not in aliases:
                return None
        elif kind in ("stroke", "impasto", "broken_stroke", "relief_stroke"):
            if step.get("path") != first["path"]:
                return None
        else:
            return None
        if "as" in step and kind in ("stroke", "follow_stroke"):
            aliases.add("$" + step["as"])
    return slots


class TechniqueBook:
    """Data-only recipes stored in <workspace>/techniques. No imports or nested recipes."""

    def __init__(self, root=".", *, _batch=False):
        from .bridge import Workspace

        self._files = Workspace(root)
        self._directory = self._files.root / "techniques"
        self._batch = _batch
        self._last_path = None
        self._last_name = None

    @property
    def root(self):
        return self._files.root

    def _path(self, name):
        if not isinstance(name, str) or not _NAME.fullmatch(name):
            raise ValueError("use a technique name of 1..64 letters, digits, _ or -")
        path = self._files.path(f"techniques/{name}.json", {"json"})
        if path != self._directory / f"{name}.json":
            raise ValueError("technique links are not allowed")
        return path

    @staticmethod
    def _decode(data):
        from ._pack_manifest import unique

        if isinstance(data, str):
            data = data.encode("utf8")
        if not isinstance(data, bytes) or len(data) > _MAX_BYTES:
            raise ValueError("expected a JSON technique up to 128 KiB")
        spec = json.loads(data, object_pairs_hook=unique)
        names = _check(spec)
        return spec, names, hashlib.sha256(_revision_bytes(spec)).hexdigest()[:16]

    @staticmethod
    def _bytes(path):
        with Path(path).open("rb") as f:
            return f.read(_MAX_BYTES + 1)

    @classmethod
    def read_file(cls, path):
        """Check one explicitly selected file without installing or invoking it."""
        return cls._decode(cls._bytes(path))[0]

    def _read(self, name, *, pack=None):
        if pack is not None:
            _, recipes = self._pack(pack)
            if not isinstance(name, str) or name not in recipes:
                raise ValueError("unknown technique in package")
            return recipes[name]
        if self._batch and isinstance(name, str) and self._last_name == name:
            return self._last_recipe
        path = self._path(name)
        if not path.is_file():
            raise ValueError(f"unknown technique {name!r}")
        recipe = self._decode(self._bytes(path))
        if self._batch:
            self._last_name, self._last_recipe = name, recipe
        return recipe

    def dump(self, name, *, revision=None, pack=None):
        """Return the portable JSON, excluding filesystem paths and unrelated project data."""
        spec, _, digest = self._read(name, pack=pack)
        if revision is not None and revision != digest:
            raise ValueError(f"technique {name!r} has changed")
        return _encode(spec)

    def _store(self, name, data, overwrite):
        path = self._path(name)
        spec, names, digest = self._decode(data)
        encoded = _encode(spec)
        path.parent.mkdir(exist_ok=True)
        publish(path, lambda out: out.write(encoded), overwrite=overwrite)
        return self._describe(name, spec, names, digest)

    def pack(
        self,
        path,
        techniques=(),
        *,
        name=None,
        description=None,
        version="1.0.0",
        swatches=None,
        canvases=None,
        commands=None,
    ):
        """Publish a data pack in the workspace. Never run a template or overwrite a file."""
        from .tool_packs import write

        return write(
            self,
            self._files.path(path, {"pmpack"}),
            techniques,
            name=name,
            description=description,
            version=version,
            swatches=swatches,
            canvases=canvases,
            commands=commands,
        )

    def _pack(self, path):
        from .tool_packs import read

        if not isinstance(path, (str, Path)):
            raise TypeError("expected a workspace-relative .pmpack path")
        # A single action batch can reuse a validated package for many strokes.
        # Never retain it across requests or in a caller's long-lived book.
        if self._batch and self._last_path == path:
            return self._last_pack
        if str(path).startswith("shared:"):
            from ._capabilities import read_shared

            data = read_shared(str(path).partition(":")[2])
        else:
            data = read(self._files.path(path, {"pmpack"}), decoded=True)
        if self._batch:
            self._last_pack, self._last_path = data, path
        return data

    def capabilities(self, query="", *, offset=0, limit=5):
        """Search explicitly shared desktop data and local tools without opening recipes."""
        from ._capabilities import discover

        if not isinstance(query, str) or len(query) > 128:
            raise ValueError("use a search term up to 128 characters")
        if (
            type(limit) is not int
            or not 1 <= limit <= 100
            or type(offset) is not int
            or not 0 <= offset <= 10**10
        ):
            raise ValueError("use limit 1..100 and a nonnegative offset")
        return discover(self, query, offset, limit)

    def packs(self, *, offset=0, limit=12):
        """List candidate filenames at the workspace root only, without opening packages."""
        if type(limit) is not int or not 1 <= limit <= 100 or type(offset) is not int or offset < 0:
            raise ValueError("use limit 1..100 and offset >= 0")
        return self.pack_files()[offset : offset + limit]

    def pack_files(self):
        """Candidate leaf names for an explicitly opened library. No pack parsing."""
        from ._pack_manifest import LIMIT
        from .bridge import _DEVICE

        candidates = []
        with os.scandir(self.root) as entries:
            for entry in entries:
                name = entry.name
                if (
                    not name.lower().endswith(".pmpack")
                    or not name[: -len(".pmpack")].strip(".")
                    or ":" in name
                    or "\\" in name
                    or _DEVICE.match(name)
                ):
                    continue
                try:
                    # DirEntry.stat may not supply st_nlink on Windows. Use one
                    # no-follow stat here. Opening still checks the entire path.
                    info = os.stat(entry.path, follow_symlinks=False)
                    if _regular(info) and 0 < info.st_size <= LIMIT:
                        candidates.append(name)
                except OSError:
                    continue
        return sorted(candidates, key=lambda s: (s.casefold(), s))

    def inspect_pack(self, path, *, details=False):
        """Inspect an explicit data pack without executing or installing a view."""
        manifest, recipes = self._pack(path)
        result = {**manifest, "techniques": list(recipes)}
        # Template bodies are third-party text. Listing a pack must not put
        # those instructions into an Agent's context, even in detailed mode.
        if "commands" in result:
            result["templates"] = [
                {"name": entry["name"], "topic": f"template:{i}:{path}"}
                for i, entry in enumerate(result.pop("commands"), 1)
            ]
        if details:
            result["tools"] = [self._describe(k, *recipe) for k, recipe in recipes.items()]
            if recipes:
                first = next(iter(recipes))
                result["inspect"] = f"tool:{first}:{path}"
                spec, _, digest = recipes[first]
                call = self._call(first, spec, digest, path)
                # A discovery response must not inline a whole saved path.
                if len(_encode(call["params"])) > 512:
                    call["params"] = {}
                    result["exampleAt"] = result["inspect"]
                result["use"] = call
            result["pens"] = [
                {"technique": k, "pack": str(path), "revision": digest}
                for k, (spec, names, digest) in recipes.items()
                if (slots := pen_controls(spec["actions"]))
                and not names - spec["defaults"].keys() - set(slots.values())
            ]
        return result

    def pack_template(self, path, number):
        """Read one untrusted text template by its 1-based index. No substitution or execution."""
        manifest, _ = self._pack(path)
        entries = manifest.get("commands", [])
        if type(number) is not int or not 1 <= number <= len(entries):
            raise ValueError("choose a template listed by inspect_pack")
        entry = entries[number - 1]
        return {"name": entry["name"], "untrusted_text": entry["text"]}

    def install_from_pack(self, path, name, *, as_name=None):
        """Copy one validated technique into this book under a free name."""
        if path is None:
            raise ValueError("expected a package path")
        spec, _, _ = self._read(name, pack=path)
        return self.install(name if as_name is None else as_name, _encode(spec))

    def install(self, name, data):
        """Install a shared UTF-8 tool under a chosen name, without replacement."""
        return self._store(name, data, False)

    @staticmethod
    def _data(actions, description, defaults, controls=None, example=None):
        # Keep the original field order and format for unannotated tools. Existing
        # pins (including those in brush sheets) refer to precisely these bytes.
        spec = {
            "format": _FORMAT,
            "actions": actions,
            "description": description,
            "defaults": {} if defaults is None else defaults,
        }
        for key, value in (("controls", controls), ("example", example)):
            if value is not None:
                spec["format"] = _INPUT_FORMAT
                spec[key] = value
        return _encode(spec)

    def save(
        self,
        name,
        actions,
        *,
        description="",
        defaults=None,
        controls=None,
        example=None,
        overwrite=False,
    ):
        """Publish a JSON recipe. Only trusted SDK callers may opt in to replacement."""
        return self._store(
            name, self._data(actions, description, defaults, controls, example), overwrite
        )

    def compose(self, name, parts, *, description=None, defaults=None, controls=None, example=None):
        """Save a stand-alone variation or combination. A pinned use is expanded once."""
        from ._tool_composition import combine

        actions, values, rules, inherited = combine(
            self, parts, {} if defaults is None else defaults, {} if controls is None else controls
        )
        return self.save(
            name,
            actions,
            description=inherited if description is None else description,
            defaults=values,
            controls=rules,
            example=example,
        )

    @staticmethod
    def brush_spec(canvas, mark):
        """Extract a reusable brush without disclosing positions or selections."""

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
        return {"actions": [action], "defaults": defaults}

    def capture(self, name, canvas, mark, *, description=""):
        """Save the procedural brush of one mark."""
        return self.save(name, description=description, **self.brush_spec(canvas, mark))

    @classmethod
    def prepare(cls, actions, *, defaults=None, description="", controls=None, example=None):
        """Show an unsaved tool's controls, without installing or running it."""
        data = cls._data(actions, description, defaults, controls, example)
        return cls._interface("", *cls._decode(data), source=True)

    def describe(self, name, *, source=False, pack=None):
        """List parameters without expanding large paths or actions by default."""
        return self._describe(name, *self._read(name, pack=pack), source=source)

    def interface(self, name, *, pack=None, source=False):
        """Inspect one named tool, its gesture bindings and a pinned use action."""
        return self._interface(name, *self._read(name, pack=pack), pack=pack, source=source)

    @classmethod
    def _interface(cls, name, spec, names, digest, *, pack=None, source=False):
        info = cls._describe(name, spec, names, digest, source=True)
        actions = spec["actions"]
        # Use the actual field bound to @curve / @ink / @... on the first
        # contributing action. Display names are never execution instructions.
        bindings = {}
        for step in actions:
            for field, value in step.items():
                if isinstance(value, str) and value.startswith("@"):
                    bindings.setdefault(value[1:], field)
        info["bindings"] = bindings
        info["penControls"] = pen_controls(actions)
        if not source:
            info.pop("actions")
            info.pop("example", None)
        if name:
            info["use"] = cls._call(name, spec, digest, pack)
        return info

    @staticmethod
    def _call(name, spec, digest, pack):
        call = {"op": "use", "name": name, "revision": digest}
        if pack is not None:
            call["pack"] = str(pack)
        call["params"] = spec.get("example", {})
        return call

    @staticmethod
    def _describe(name, spec, names, digest, *, source=False):
        result = {
            "name": name,
            "description": spec["description"],
            "required": sorted(names - spec["defaults"].keys()),
            "defaults": spec["defaults"] if source else sorted(spec["defaults"]),
            "revision": digest,
        }
        if source:
            result["actions"] = spec["actions"]
            for key in ("controls", "example"):
                if key in spec:
                    result[key] = spec[key]
        return result

    def _paths(self):
        # Only consider direct children with legal leaf names. Resolve the common
        # parent once, not for every file. Named reads/writes still use _path.
        from .bridge import _DEVICE

        if self._directory.resolve() != self._directory:
            raise ValueError("technique directory links are not allowed")
        for path in self._directory.glob("*.json"):
            if _NAME.fullmatch(path.stem) and not _DEVICE.match(path.name):
                yield path

    def _summary(self, path, pens):
        try:
            info = path.lstat()
            if not _regular(info) or info.st_size > _MAX_BYTES:
                return None
            spec, names, digest = self._decode(self._bytes(path))
            if pens:
                slots = pen_controls(spec["actions"])
                if not slots or names - spec["defaults"].keys() - set(slots.values()):
                    return None
                return {
                    "technique": path.stem,
                    "revision": digest,
                    "description": spec["description"],
                }
            return self._describe(path.stem, spec, names, digest)
        except (ValueError, TypeError, OSError, RecursionError):
            return None

    def entries(self):
        """Stream validated summaries in one scan, without retaining action payloads."""
        for path in self._paths():
            if item := self._summary(path, False):
                yield item

    def catalog(self, query="", *, limit=12, offset=0, pens=False):
        """Search names and descriptions. pens=True returns distinct pinned trial inputs."""
        if type(limit) is not int or not 1 <= limit <= 100 or type(offset) is not int or offset < 0:
            raise ValueError("use limit 1..100 and offset >= 0")
        if type(pens) is not bool:
            raise TypeError("pens must be a boolean")
        if not isinstance(query, str):
            raise TypeError("query must be text")
        query = query.strip()
        folded = query.casefold()
        words = set(folded.split())

        def rank(path):
            raw = path.stem
            name = raw.casefold()
            hits = sum(word in name for word in words)
            return raw != query, name != folded, -hits, name, raw

        def matches():
            # Files are ordered by their best possible rank. As soon as a page
            # fills with complete matches, no later description can improve it.
            # Retain only the requested prefix of each lower coverage tier.
            partial = {}
            for path in sorted(self._paths(), key=rank):
                item = self._summary(path, pens)
                if item is None:
                    continue
                name, desc = path.stem.casefold(), item["description"].casefold()
                covered = sum(w in name or w in desc for w in words)
                if covered == len(words):
                    yield item
                elif covered:
                    tier = partial.setdefault(covered, {})
                    if len(tier) < offset + limit:
                        key = item["revision"] if pens else path.stem
                        tier.setdefault(key, item)
            for coverage in sorted(partial, reverse=True):
                yield from partial[coverage].values()

        def unique_pens(items):
            # Identical aliases must not fill a comparison sheet. An exact
            # name still wins, and ordinary catalog queries expose all aliases.
            seen = set()
            for item in items:
                if item["revision"] not in seen:
                    seen.add(item["revision"])
                    yield item

        items = unique_pens(matches()) if pens else matches()
        if offset > sys.maxsize - limit:
            return []
        return list(islice(items, offset, offset + limit))

    def _try_pen(self, doc, entry, path, color, size, layer):
        """Run a pinned pen only on a disposable brush-sheet draft."""
        from .bridge import _execute

        name = entry["technique"]
        if entry.keys() - {"technique", "revision", "description", "pack"} or not entry.get(
            "revision"
        ):
            raise ValueError("supply a technique and revision from pens:word")
        spec, names, digest = self._read(name, pack=entry.get("pack"))
        if digest != entry["revision"]:
            raise ValueError(f"technique {name!r} has changed")
        slots = pen_controls(spec["actions"])
        if not slots:
            raise ValueError(f"{name!r} is not a pen; use preview with op=use")
        params = {slots["path"]: path, slots["color"]: color, slots["size"]: size}
        steps = self._resolve(spec, names, params)
        if layer is not None:
            for step in steps:
                step["layer"] = layer
        with doc._change(name):
            _execute(doc, steps, self._files, doc.version)
        return slots

    def expand(self, name, params=None, *, revision=None, pack=None):
        """Resolve whole values once, with no evaluation or interpolation."""
        spec, names, digest = self._read(name, pack=pack)
        if revision is not None and revision != digest:
            raise ValueError(f"technique {name!r} has changed")
        return self._resolve(spec, names, params)

    @classmethod
    def resolve(
        cls, actions, *, defaults=None, params=None, controls=None, example=None, description=""
    ):
        """Validate and expand a draft with the same restrictions as an installed tool."""
        spec, names, _ = cls._decode(cls._data(actions, description, defaults, controls, example))
        return cls._resolve(spec, names, params)

    @staticmethod
    def _resolve(spec, names, params):
        if params is None:
            params = {}
        if not isinstance(params, dict) or params.keys() - names:
            raise ValueError(f"expected parameters {sorted(names)}")
        values = spec["defaults"] | json.loads(_encode(params))
        missing = names - values.keys()
        if missing:
            raise ValueError(f"missing parameters {sorted(missing)}")
        if "controls" in spec:
            from ._tool_inputs import check_values

            check_values(spec["controls"], values)
        return _walk(spec["actions"], values.__getitem__)

    def use(self, canvas, name, params=None, *, revision=None, pack=None):
        """Paint in one undo step. Keep ordinary mark IDs, independent of this file."""
        from .bridge import _execute

        actions = self.expand(name, params, revision=revision, pack=pack)
        ids = []
        with canvas._change(name):
            _execute(canvas, actions, self._files, canvas.version, capture=ids)
        return ids
