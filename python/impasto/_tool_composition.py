"""Freeze explicitly chosen, revision-pinned tools into ordinary paint actions."""

from __future__ import annotations

import json

from .techniques import _MAX_BYTES, _encode, _walk


def _inherit(result, overrides, key, value):
    if key in overrides:
        return
    if key in result and (type(result[key]) is not type(value) or result[key] != value):
        raise ValueError(f"conflicting definitions for @{key}; rename or override it")
    result[key] = value


def combine(book, parts, defaults, controls):
    """Only an authoring request can read other tools. Never called by a loader."""
    from ._tool_inputs import check_values
    from .catalog import REFERENCE_FIELDS

    parts = json.loads(_encode(parts))
    if not isinstance(parts, list) or not 1 <= len(parts) <= 64:
        raise ValueError("compose expects 1..64 steps")
    if not isinstance(defaults, dict) or not isinstance(controls, dict):
        raise TypeError("expected parameter maps")
    actions, inherited, rules = [], {}, {}
    reserved = {
        part["as"] for part in parts if isinstance(part, dict) and isinstance(part.get("as"), str)
    }
    first, used = "", False
    remaining = _MAX_BYTES
    for i, part in enumerate(parts):
        if not isinstance(part, dict) or part.get("op") != "use":
            actions.append(part)
            continue
        name, pin, params = part.get("name"), part.get("revision"), part.get("params", {})
        if not pin or part.keys() - {"op", "name", "revision", "pack", "params"}:
            raise ValueError(f"compose[{i}] requires a pinned use step")
        spec, names, digest = book._read(name, pack=part.get("pack"))
        if pin != digest:
            raise ValueError(f"technique {name!r} has changed")
        if not isinstance(params, dict) or params.keys() - names:
            raise ValueError(f"expected parameters {sorted(names)}")
        if not used:
            first, used = spec["description"], True
        mapping, costs = {}, {}
        for key in sorted(names):
            value = params.get(key, "@" + key)
            mapping[key] = value
            costs[key] = len(_encode(value))
            if isinstance(value, str) and value.startswith("@"):
                target = value[1:]
                if key in spec["defaults"]:
                    _inherit(inherited, defaults, target, spec["defaults"][key])
                if key in spec.get("controls", {}):
                    _inherit(rules, controls, target, spec["controls"][key])
            else:
                # Bound literals must remain literal after the second validation
                # pass, even when they are lists or objects.
                _walk(value, _reject_slot)
                check_values(spec.get("controls", {}), {key: value})

        def bind(key, costs=costs, mapping=mapping):
            nonlocal remaining
            remaining -= costs[key]
            if remaining < 0:
                raise ValueError("technique exceeds 128 KiB")
            return mapping[key]

        # Alias IDs are local to this use. Repeating the same brush must not
        # make a second highlight refer to the first stroke.
        aliases = {}
        for raw in spec["actions"]:
            step = dict(raw)
            for field in REFERENCE_FIELDS:
                value = step.get(field)
                if isinstance(value, str) and value.startswith("$"):
                    if value not in aliases:
                        raise ValueError(f"unknown local reference {value!r}")
                    step[field] = aliases[value]
            if "as" in step:
                alias = f"part{i}_m{len(aliases)}"
                while alias in reserved:
                    alias += "_"
                aliases["$" + step["as"]] = "$" + alias
                step["as"] = alias
            actions.append(_walk(step, bind))
        if len(actions) > 64:
            raise ValueError("expected 1..64 paint actions")
    if not used:
        raise ValueError("compose requires at least one pinned use step")
    return (
        actions,
        inherited | defaults,
        (rules | controls) or None,
        first if len(parts) == 1 else "",
    )


def _reject_slot(key):
    raise ValueError(f"bind @{key} as a whole value")
