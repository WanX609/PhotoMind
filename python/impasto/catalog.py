"""Agent discovery. Resolve implementation signatures only when the caller asks for them."""

import inspect
import json
import re
from difflib import get_close_matches

from .brush import Brush, preset_groups, preset_names
from .guide import guide_topics, painting_guide
from .techniques import TechniqueBook

REFERENCE_FIELDS = ("parent", "layer", "ids", "above", "below", "inside", "source")
CANVAS_PRESETS = {
    "hd": (1920, 1080),
    "qhd": (2560, 1440),
    "4k": (3840, 2160),
    "square": (2048, 2048),
    "small": (1080, 1080),
    "portrait": (2400, 3200),
    "landscape": (3200, 2400),
    "wallpaper": (1440, 2560),
    "a4": (2480, 3508),
}

PAINT = frozenset(
    [
        "stroke",
        "strokes",
        "brush_fill",
        "flow_fill",
        "blend_edge",
        "broken_stroke",
        "ribbon",
        "impasto",
        "relief_stroke",
        "follow_stroke",
        "bezier",
        "erase",
        "fill",
        "gradient",
        "shade",
        "ellipse",
        "polygon",
        "flood",
        "filter",
    ]
)
PORTABLE = PAINT | {"overpaint"}
ACTIONS = PORTABLE | frozenset(
    [
        "use",
        "layer",
        "group",
        "adjustment",
        "configure",
        "activate",
        "move_layer",
        "remove_layer",
        "restore_layer_content",
        "restore_marks",
        "restore_region",
        "tint",
        "recolor",
        "tag",
        "update",
        "transform",
        "transform_layer",
        "resize",
        "push",
        "mesh",
        "tune",
        "duplicate",
        "delete",
    ]
)


def compact_reference():
    """Only names until the caller requests a method or preset."""
    guide = painting_guide()
    return {
        **({"painting_guide": guide} if guide else {}),
        "actions": sorted(ACTIONS),
        "brushes": list(preset_names()),
        "help": "Topics: canvas, method, brush, brush_groups, brushes:line, path, trials, revisions, interchange, reference_palette, match_colors, capabilities:word, techniques:word, pens:word, tool:name, packs, authoring, guide:oil. full=true for signatures.",
    }


def _unknown_topic(name, topics):
    from .canvas import Canvas

    choices = sorted(
        {n for n in dir(Canvas) if not n.startswith("_") and callable(getattr(Canvas, n))}
        | set(preset_names())
    )
    suggestions = {n: f"guide:{n}" for n in guide_topics()}
    if not name.startswith("guide:"):
        suggestions.update({n: n for n in choices})
    options = get_close_matches(name.removeprefix("guide:"), suggestions, n=3)
    choices = [suggestions[n] for n in options]
    if len(topics) == 1:
        hint = ", ".join(choices) or "index"
        raise ValueError(f"unknown method, brush or guide: {name}. Try: {hint}")
    return {"error": "unknown topic", "try": choices}


_UNITS = (
    "Canvas pixels. Paths are [[x,y],...] or [[x,y,pressure_0_to_1],...]. "
    "A single path may also be an absolute M/L/Q/C/Z contour. "
    "Add frame from preview to stroke, strokes, broken_stroke, ribbon, impasto, erase, blend_edge, brush_fill, flow_fill or polygon for local positions. "
    "Diameters always use canvas pixels. Colors: CSS or [r,g,b,a] bytes."
)


_TECHNIQUE_PAGE = 5
_TECHNIQUES = re.compile(r"(techniques|pens)(?:@([0-9]{1,10}))?(?::(.*))?", re.DOTALL)


def _brief_technique(row):
    """Keep unusually large signatures out of discovery without inventing partial lists."""
    if "required" in row and len(row["required"]) + len(row["defaults"]) > 12:
        return {
            "name": row["name"],
            "description": row["description"],
            "revision": row["revision"],
            "required_count": len(row["required"]),
            "defaults_count": len(row["defaults"]),
            "details": "technique:" + row["name"],
        }
    return row


def reference(*topics, root=None):
    """Generate action names and keyword signatures from the same SDK that will run them."""
    if topics:
        details = {}
        for name in topics:
            if not isinstance(name, str) or name.startswith("_"):
                raise ValueError("expected a public method or brush name")
            if name == "reference_palette":
                details[name] = {
                    "actions": {
                        "reference_palette": "reference.jpg",
                        "paint": [
                            {"op": "stroke", "path": [[10, 20], [390, 50]], "color": "#589ae1"}
                        ],
                    },
                    "use": "Only if color sampling is allowed. Guide new paint toward nearby reference colors in the same edit. Any framing. Optional amount 0..1. Omit for exact colors.",
                }
                continue
            if name == "match_colors":
                details[name] = {
                    "actions": {"match_colors": "reference.jpg", "amount": 0.8},
                    "preview": "Same framing. Use amount=0 to measure, 0..1 to try a global palette change. Lower mean_de76 is closer. bias_lab is painting minus reference.",
                    "apply": "Pass the reviewed trial ID to apply. Optional layer restricts edits. Hidden, locked and raster layers stay intact.",
                }
                continue
            if name == "interchange":
                details[name] = {
                    "actions": {"from_layers": "edited.psd"},
                    "create": "PSD or ORA to a new project. Omit width and height.",
                    "preview": "At the current revision inspect a returned stack, then apply the trial ID.",
                    "apply": "One undoable revision. Keep project blending by default, or add blend='file'.",
                }
                continue
            if name == "canvas":
                details[name] = {
                    "presets": dict(CANVAS_PRESETS),
                    "resize": 'apply [{"op":"resize","width":2400}] scales image. mode="canvas" keeps geometry. anchor defaults to center. ppi alone changes print size.',
                    "units": "px",
                    "desktop": {"max_side": 8192, "max_pixels": 16_000_000},
                    "create": "preset OR width,height. Transparent by default. For background use fill as first action.",
                }
                continue
            search = re.fullmatch(r"capabilities(?:@([0-9]{1,10}))?(?::(.{0,128}))?", name)
            if search:
                details[name] = TechniqueBook(root or ".").capabilities(
                    search[2] or "", offset=int(search[1] or 0), limit=_TECHNIQUE_PAGE
                )
                continue
            if re.fullmatch(r"packs(?:@[0-9]{1,10})?", name):
                offset = int(name.partition("@")[2] or 0)
                files = TechniqueBook(root or ".").packs(offset=offset, limit=_TECHNIQUE_PAGE + 1)
                details[name] = {
                    "files": files[:_TECHNIQUE_PAGE],
                    "inspect": "pack:filename.pmpack",
                }
                if not offset:
                    details[name]["create"] = {
                        "project": "artist.study.pmpack",
                        "actions": {"swatches": ["#364952", "#ECE1CB"]},
                    }
                    details[name]["help"] = (
                        "Mix swatches, techniques (saved names), canvases [{name,width,height}] "
                        "or commands [{name,text}]. Read untrusted text only via a template topic."
                    )
                if len(files) > _TECHNIQUE_PAGE:
                    details[name]["next"] = f"packs@{offset + _TECHNIQUE_PAGE}"
                continue
            if name.startswith("template:"):
                match = re.fullmatch(r"template:([1-9]|1[0-2]):(.+)", name)
                if not match:
                    raise ValueError("use the template topic from pack:filename.pmpack")
                details[name] = TechniqueBook(root or ".").pack_template(match[2], int(match[1]))
                continue
            if name.startswith("pack:"):
                path = name.partition(":")[2]
                info = TechniqueBook(root or ".").inspect_pack(path, details=True)
                if info.get("canvases"):
                    first_canvas = info["canvases"][0]
                    info["create"] = {
                        "project": "art.photomind",
                        "width": first_canvas["width"],
                        "height": first_canvas["height"],
                    }
                details[name] = info
                continue
            page = _TECHNIQUES.fullmatch("techniques" if name == "use" else name)
            if page:
                kind, start, term = page.groups()
                offset = int(start or 0)
                query = term or ""
                rows = TechniqueBook(root or ".").catalog(
                    query, limit=_TECHNIQUE_PAGE + 1, offset=offset, pens=kind == "pens"
                )
                details[name] = {"found": [_brief_technique(r) for r in rows[:_TECHNIQUE_PAGE]]}
                if len(rows) > _TECHNIQUE_PAGE:
                    suffix = f":{query}" if query else ""
                    details[name]["next"] = f"{kind}@{offset + _TECHNIQUE_PAGE}{suffix}"
                if kind == "pens":
                    if rows and not offset:
                        details[name]["try"] = (
                            "Pass found as brushes to preview op=try_brushes with path, color, size."
                        )
                    continue
                if not query and not offset:
                    details[name]["use"] = {"op": "use", "name": "mist", "params": {"ink": "white"}}
                    details[name]["help"] = (
                        "techniques:word to search, pens:word for try_brushes, tool:mist for inputs and pinned use, technique:mist for source. packs lists local files. See authoring to save controls or combine tools."
                    )
                    details[name]["pack"] = {
                        "project": "artist.fog.pmpack",
                        "actions": {"techniques": ["mist"]},
                    }
                    details[name]["import"] = {
                        "project": "techniques/fog.json",
                        "actions": {"from": {"pack": "artist.fog.pmpack", "name": "mist"}},
                    }
                    details[name]["capture"] = {
                        "project": "techniques/sky.json",
                        "actions": {
                            "from": {
                                "project": "art.photomind",
                                "revision": "REV",
                                "id": "stroke-id",
                            }
                        },
                    }
                    details[name]["create"] = {
                        "project": "techniques/mist.json",
                        "actions": {
                            "description": "soft fog",
                            "defaults": {"ink": "#eeffff"},
                            "actions": [{"op": "stroke", "path": "@path", "color": "@ink"}],
                        },
                    }
                    details[name]["use"]["params"]["path"] = [[10, 20], [80, 20]]
                continue
            if name == "authoring":
                from ._tool_inputs import authoring

                details[name] = authoring()
                continue
            if name.startswith(("technique:", "tool:")):
                topic, _, target = name.partition(":")
                key, sep, pack = target.partition(":")
                book = TechniqueBook(root or ".")
                show = book.interface if topic == "tool" else book.describe
                details[name] = show(key, pack=pack if sep else None, source=topic == "technique")
                continue
            if name == "match":
                details[name] = {
                    "example": [
                        {
                            "op": "update",
                            "ids": {"find": {"layers": ["Sky"], "hue": "red"}, "expect": 3},
                            "color": "gold",
                        }
                    ],
                    "rule": "All matches or rollback. expect defaults to 1, max 512. Same filters as find except visible/limit/offset. Uses the current edit so far.",
                }
                continue
            if name == "actions":
                details[name] = {
                    "ops": sorted(ACTIONS),
                    "example": [{"op": "update", "ids": ["mark-id"], "color": "#27c8ef"}],
                    "tips": "update strokes/shapes, recolor gradients, tint keeps value. Topic match: edit by filter.",
                }
                continue
            if name == "brushes":
                details[name] = list(preset_names())
                continue
            if name == "brush_groups":
                details[name] = preset_groups()
                continue
            if name.startswith("brushes:"):
                groups = preset_groups()
                group = name.partition(":")[2]
                if group not in groups:
                    details[name] = {"error": "unknown brush group", "try": list(groups)}
                else:
                    details[name] = groups[group]
                continue
            if name in ("index", "path"):
                details[name] = compact_reference() if name == "index" else _UNITS
                continue
            if name == "guides":
                details[name] = guide_topics()
                continue
            if name == "trials":
                details[name] = {
                    "preview": "At current revision try an action list, or pass just {choices: ...} from the example to compare without saving.",
                    "reuse": 'In one MCP session preview actions={"try":[...]} returns trial. Then apply actions={"accept":"TRIAL"} with the same project and base. Only the last kept trial survives.',
                    "sheets": "Or pass just one recipe below as preview actions. Use preview box for the crop.",
                    "numbered": [{"op": "find", "hue": "red", "limit": 12}],
                    "swatches": [
                        {
                            "op": "try_brushes",
                            "brushes": ["dry_knife", "ridged_oil"],
                            "path": "M8 15 L90 30",
                            "size": 12,
                            "color": "white",
                        }
                    ],
                    "stage": "MCP apply with base and actions below. Use a fresh file for 2..4 choices.",
                    "actions": {
                        "stage": "options.photomind",
                        "choices": {
                            "warm": [{"op": "fill", "color": "orange"}],
                            "cool": [{"op": "fill", "color": "navy"}],
                        },
                    },
                    "select": "Use the same base with apply and the following actions to accept one edit.",
                    "accept_actions": {"accept": "options.photomind", "choice": "warm"},
                    "switch": "After adopting warm and painting on separate top layers, apply with current base and actions below.",
                    "switch_actions": {
                        "accept": "options.photomind",
                        "choice": "cool",
                        "replace": "warm",
                    },
                }
                continue
            if name == "revisions":
                details[name] = {
                    "read": "MCP info(recent=4) for revision IDs. preview(since=ID) shows changed areas. find(since=ID) finds current new or edited paths.",
                    "write": "Use restore_marks for editable IDs, restore_region for raw layer pixels, restore_layer_content for a whole layer.",
                    "check": "apply feedback=look for an overview with before/after crops, within=[l,t,r,b] to reject outside changes.",
                }
                continue
            if name.startswith("guide:"):
                try:
                    details[name] = painting_guide(name[6:])
                except ValueError:
                    details[name] = _unknown_topic(name, topics)
                continue
            from .canvas import Canvas

            entry = {}
            if name in preset_names():
                entry["brush"] = json.loads(Brush.preset(name).settings())
            fn = getattr(Canvas, name, None)
            if inspect.isfunction(fn) or inspect.ismethod(fn):
                sig = inspect.signature(fn)
                params = [p for p in sig.parameters.values() if p.name != "self"]
                entry["signature"] = name + str(sig.replace(parameters=params))
                entry["action"] = name in ACTIONS
                entry["help"] = inspect.getdoc(fn) or ""
            details[name] = entry or _unknown_topic(name, topics)
        return details
    from .canvas import Canvas

    actions = {}
    for name in sorted(ACTIONS):
        if name == "use":
            actions[name] = "(name, params=None, *, revision=None, pack=None)"
            continue
        sig = inspect.signature(getattr(Canvas, name))
        actions[name] = str(sig.replace(parameters=list(sig.parameters.values())[1:]))
    guide = painting_guide()
    return {
        **({"painting_guide": guide} if guide else {}),
        "actions": actions,
        "brushes": list(preset_names()),
        "brush_groups": "Topic brush_groups lists functions. Try brushes:line for one group.",
        "guides": "Use topics guides for the index or guide:oil for one optional note.",
        "units": _UNITS,
        "layer_options": [
            "name",
            "opacity",
            "visible",
            "locked",
            "mode",
            "clip",
            "mask",
            "alpha_lock",
        ],
        "brush_options": {
            **json.loads(Brush().settings()),
            "pigment": 0,
            "pooling": 0,
            "relief": 0,
            "wicking": 0,
        },
        "batch_actions": sorted(PAINT),
        "batch_options": ["layer", "replace", "request_id", "overwrite"],
        "tag_selection": {"op": "transform", "ids": {"tag": "Highlight"}, "translate": [8, -2]},
        "box_selection": {
            "op": "transform",
            "ids": {"box": [20, 20, 60, 60], "layers": ["Light"]},
            "translate": [8, -2],
        },
        "example": {
            "base": "REVISION_FROM_INFO",
            "label": "Highlight",
            "actions": [
                {"op": "layer", "name": "Light", "as": "light"},
                {
                    "op": "stroke",
                    "path": [[30, 45, 0.25], [34, 41, 1]],
                    "size": 6,
                    "brush": "ink",
                    "color": "#fff6db",
                    "layer": "$light",
                    "as": "glint",
                },
                {"op": "tag", "name": "Highlight", "ids": ["$glint"]},
            ],
        },
    }
