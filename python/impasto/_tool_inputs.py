"""Optional, data-only input constraints. Loaded only by tools that declare them."""

from __future__ import annotations

import math
import re

# A deliberately small subset of JSON Schema. The engine checks every declared
# constraint, including those on defaults, before any paint action can run.
_TYPES = ("number", "integer", "boolean", "string")
_SAFE_INT = 2**53 - 1


def _text(value, limit):
    return (
        isinstance(value, str)
        and 0 < len(value) <= limit
        and value == value.strip()
        and value.isprintable()
    )


def _number(value, kind):
    if type(value) is int:
        return abs(value) <= _SAFE_INT
    return (
        type(value) is float
        and math.isfinite(value)
        and (kind == "number" or (value.is_integer() and abs(value) <= _SAFE_INT))
    )


def check_controls(controls, names):
    if not isinstance(controls, dict) or not controls.keys() <= names or len(controls) > 64:
        raise ValueError("controls must name up to 64 @parameters")
    for key, rule in controls.items():
        if not isinstance(rule, dict) or not rule:
            raise ValueError(f"expected an input definition for {key}")
        allowed = {"title", "type"}
        if "title" in rule and not _text(rule["title"], 64):
            raise ValueError(f"invalid control title for {key}")
        kind = rule.get("type")
        if "type" in rule and kind not in _TYPES:
            raise ValueError(f"invalid control type for {key}")
        if kind in ("number", "integer"):
            allowed.update(("minimum", "maximum"))
            for limit in ("minimum", "maximum"):
                if limit in rule and not _number(rule[limit], kind):
                    raise ValueError(f"invalid {limit} for {key}")
            if rule.get("minimum", -math.inf) > rule.get("maximum", math.inf):
                raise ValueError(f"inverted range for {key}")
        if kind == "string":
            allowed.update(("enum", "format"))
            if "format" in rule and rule["format"] != "color":
                raise ValueError(f"unknown string format for {key}")
            if "enum" in rule:
                options = rule["enum"]
                if (
                    not isinstance(options, list)
                    or not 1 <= len(options) <= 64
                    or not all(_text(option, 96) for option in options)
                    or len(set(options)) != len(options)
                    or "format" in rule
                ):
                    raise ValueError(f"expected distinct string choices for {key}")
        if rule.keys() - allowed:
            raise ValueError(f"unknown control fields for {key}")


def check_values(controls, values):
    for key, rule in controls.items():
        if key not in values:
            continue
        value, kind = values[key], rule.get("type")
        if kind in ("number", "integer"):
            if not _number(value, kind):
                raise ValueError(f"{key} requires a finite {kind}")
            if "minimum" in rule and value < rule["minimum"]:
                raise ValueError(f"{key} must be at least {rule['minimum']}")
            if "maximum" in rule and value > rule["maximum"]:
                raise ValueError(f"{key} must be at most {rule['maximum']}")
        elif kind == "boolean" and not isinstance(value, bool):
            raise ValueError(f"{key} requires a boolean")
        elif kind == "string":
            if not isinstance(value, str):
                raise ValueError(f"{key} requires a string")
            if "enum" in rule and value not in rule["enum"]:
                raise ValueError(f"{key} must be one of {rule['enum']}")
            if "format" in rule and not re.fullmatch(r"#[0-9a-fA-F]{6}(?:[0-9a-fA-F]{2})?", value):
                raise ValueError(f"{key} requires #RRGGBB or #RRGGBBAA")


def authoring():
    """Generate examples only on the explicit reference topic."""
    return {
        "create": {
            "project": "techniques/ink.json",
            "actions": {
                "description": "A variable-width ink line",
                "actions": [
                    {
                        "op": "stroke",
                        "path": "@path",
                        "size": "@width",
                        "color": "@ink",
                        "brush": "ink",
                    }
                ],
                "defaults": {"width": 9, "ink": "#326675"},
                "controls": {
                    "width": {"type": "number", "minimum": 1, "maximum": 90},
                    "ink": {"type": "string", "format": "color"},
                },
                "example": {"path": [[5, 20], [40, 10], [80, 28]]},
            },
        },
        "controls": "Optional @parameter constraints: title, type (boolean, integer/number with minimum/maximum, string with enum or format=color). example supplies required arguments for a trial.",
        "inspect": "tool:ink or tool:ink:file.pmpack returns use for preview. Replace params as needed. technique:ink also shows the source.",
        "compose": {
            "project": "techniques/fine.json",
            "actions": {
                "compose": [
                    {
                        "op": "use",
                        "name": "ink",
                        "revision": "REV",
                        "params": {"ink": "@tone"},
                    }
                ],
                "defaults": {"width": 3},
            },
        },
        "reuse": "Mix paint actions and pinned use steps. Omit params to inherit inputs, bind constants or rename with @. Saved tools are self-contained. No scripts, files or nested calls at run time.",
    }
