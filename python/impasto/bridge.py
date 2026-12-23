"""Small CLI and MCP adapters. The project on disk is authoritative on every call."""

from __future__ import annotations

import inspect
import io
import json
import re
import secrets
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
from difflib import get_close_matches
from pathlib import Path, PureWindowsPath

import numpy as np
from PIL import Image

from .brush import Brush, preset_groups, preset_names
from .canvas import _FEEDBACK_SIZE, Canvas, _box
from .document import ConflictError
from .files import EXPORT_FORMATS, NATIVE_FORMATS
from .focus import Focus
from .geometry import path as sample_path
from .guide import guide_topics, painting_guide
from .model import point
from .techniques import TechniqueBook

_PREVIEW_SIZE = 768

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
LOCAL_PATHS = {
    "stroke": "path",
    "strokes": "paths",
    "erase": "path",
    "polygon": "path",
    "brush_fill": "path",
    "blend_edge": "path",
    "broken_stroke": "path",
    "ribbon": "path",
    "impasto": "path",
    "relief_stroke": "path",
}
REFERENCE_IMAGES = {"png", "jpg", "jpeg", "tif", "tiff", "bmp", "webp"}
REFERENCE_FIELDS = ("parent", "layer", "ids", "above", "below", "inside", "source")


@contextmanager
def _optional_feedback(receipt):
    """Only a saved edit can survive a missing proof. Read-only calls pass None."""
    try:
        yield
    except (OSError, ValueError, MemoryError) as error:
        if receipt is None:
            raise
        receipt["feedback_error"] = str(error) or type(error).__name__


def _sheet_png(sheet):
    data = io.BytesIO()
    sheet.save(data, "PNG", compress_level=3)
    return data.getvalue()


def file_edit(actions):
    """File actions use paths. Named trial choices with the same keys use lists."""
    return isinstance(actions, dict) and any(
        isinstance(actions.get(key), str)
        for key in ("from_layers", "match_colors", "reference_palette")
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


def _page(limit, offset=0):
    if type(limit) is not int or not 1 <= limit <= 512 or type(offset) is not int or offset < 0:
        raise ValueError("limit must be 1..512 and offset nonnegative")


def _revision(base):
    if not isinstance(base, str) or not base:
        raise ValueError("base must be the revision returned by info or preview")


def _require_head(doc, base):
    _revision(base)
    if base != doc.version:
        raise ConflictError("stale base revision. Read info or preview again.")


def _mapper(doc, frame, revision):
    """Map coordinates without materializing a second preview or drawing on a snapshot."""
    if not isinstance(frame, dict) or set(frame) != {"revision", "box", "size"}:
        raise ValueError("use the frame object returned by preview")
    if frame["revision"] != revision:
        raise ConflictError("preview belongs to a different revision")
    x, y, right, bottom = _box(frame["box"], doc.size)
    w, h = frame["size"]
    if any(type(v) is not int or v < 1 for v in (w, h)):
        raise ValueError("invalid frame size")
    scale_x, scale_y = (right - x) / w, (bottom - y) / h

    def convert(p):
        a, b = point(p[:2])
        return [x + a * scale_x, y + b * scale_y, *p[2:]]

    return convert


def _reference(value, names):
    if isinstance(value, str) and value.startswith("$"):
        if value[1:] not in names:
            raise ValueError(f"unknown reference {value!r}")
        return names[value[1:]]
    return value


def _matched_ids(doc, selector):
    """Select an exact set within this transaction, never a truncated page."""
    query = selector["find"]
    expected = selector.get("expect", 1)
    if not isinstance(query, dict) or not query or selector.keys() - {"find", "expect"}:
        raise ValueError("ids.find requires a nonempty query and optional expect")
    if type(expected) is not int or not 1 <= expected <= 512:
        raise ValueError("expect must be 1..512")
    if {"visible", "limit", "offset"} & query.keys():
        raise ValueError("ids.find does not take visible, limit or offset; use find to page")
    matches = doc.find(**query, limit=expected)
    if matches.next is not None or len(matches.ids) != expected:
        found = f"more than {expected}" if matches.next is not None else len(matches.ids)
        raise ValueError(
            f"expected {expected} marks, found {found}; narrow ids.find or inspect with find"
        )
    return list(matches.ids)


def _resolve(fields, names, doc):
    for field in REFERENCE_FIELDS:
        if field not in fields:
            continue
        value = fields[field]
        if field == "ids" and isinstance(value, dict):
            if "find" in value:
                fields[field] = _matched_ids(doc, value)
                continue
            if value.get("box") is not None and set(value) <= {"box", "layers", "shading"}:
                chosen, _ = Focus.select(
                    doc,
                    _box(value["box"], doc.size),
                    value.get("layers"),
                    value.get("shading", False),
                )
                if not chosen:
                    raise ValueError("box contains no complete editable paths")
                fields[field] = list(chosen)
                continue
            if set(value) != {"tag"} or not isinstance(value["tag"], str):
                raise ValueError('select tagged operations with ids={"tag":"name"}')
            tags = doc.tags()
            if value["tag"] not in tags:
                raise ValueError(f"unknown tag {value['tag']!r}")
            fields[field] = tags[value["tag"]]
        elif field == "ids" and isinstance(value, list):
            ids = []
            for item in value:
                ref = _reference(item, names)
                ids.extend(ref if isinstance(ref, list) else [ref])
            fields[field] = ids
        else:
            fields[field] = _reference(value, names)


def _compact(result):
    if isinstance(result, list) and len(result) > 32:
        return {"count": len(result), "first": result[0], "last": result[-1]}
    return result


def _execute(doc, actions, files, base, *, batch=False, capture=None):
    if isinstance(actions, dict) and "reference_palette" in actions:
        if actions.keys() - {"reference_palette", "paint", "amount"}:
            raise ValueError("reference_palette accepts paint and optional amount")
        path = files.path(actions["reference_palette"], REFERENCE_IMAGES)
        amount = actions.get("amount", 1)
        with doc.reference_palette(path, amount=amount):
            result = _run_actions(doc, actions.get("paint"), files, base, batch, capture)
        result["reference_palette"] = {"amount": amount}
        return result
    return _run_actions(doc, actions, files, base, batch, capture)


def _run_actions(doc, actions, files, base, batch, capture):
    if not isinstance(actions, list) or not actions:
        raise ValueError("actions must be a nonempty list")
    refs, results = {}, []
    book = None
    brush_path = brush = None
    for index, raw in enumerate(actions):
        if not isinstance(raw, dict):
            raise TypeError(f"actions[{index}] must be an object with op")
        fields = raw.copy()
        op = fields.pop("op", None)
        if op not in (PAINT if batch else ACTIONS):
            raise ValueError(f"actions[{index}] unsupported op {op!r}")
        name = fields.pop("as", None)
        if name is not None and (
            not isinstance(name, str) or not name.isidentifier() or name in refs
        ):
            raise ValueError(f"actions[{index}] invalid or duplicate alias")
        try:
            _resolve(fields, refs, doc)
            if LOCAL_PATHS.get(op) == "path" and isinstance(fields.get("path"), str):
                fields["path"] = sample_path(fields["path"])
            if "frame" in fields:
                if op not in LOCAL_PATHS and op != "flow_fill":
                    raise ValueError("frame requires a drawing action with a path")
                convert = _mapper(doc, fields.pop("frame"), base)
                arg = LOCAL_PATHS.get(op)
                if op == "flow_fill":
                    for edge in ("start", "end"):
                        pts = fields[edge]
                        if isinstance(pts, str):
                            pts = sample_path(pts)
                        fields[edge] = [convert(p) for p in pts]
                elif op == "strokes":
                    fields[arg] = [[convert(p) for p in path] for path in fields[arg]]
                else:
                    fields[arg] = [convert(p) for p in fields[arg]]
            if "brush_file" in fields:
                if "brush" in fields or op not in {
                    "overpaint",
                    "stroke",
                    "strokes",
                    "bezier",
                    "brush_fill",
                    "flow_fill",
                    "broken_stroke",
                    "ribbon",
                    "erase",
                    "update",
                }:
                    raise ValueError("use a brush_file instead of a preset on a stroke")
                path = files.path(fields.pop("brush_file"), {"brush"})
                if path != brush_path:
                    brush = Brush.load(path)
                    brush_path = path
                fields["brush"] = brush
            if (
                op in {"configure", "layer", "group", "adjustment"}
                and fields.get("mask") is not None
            ):
                values = np.asarray(fields["mask"])
                if values.dtype.kind in "iu" and (values >= 0).all() and (values <= 255).all():
                    fields["mask"] = values.astype("u1")
            # The allowlist excludes file IO, Python execution, nested transactions and history.
            if op == "use":
                if book is None:
                    book = TechniqueBook(files.root or ".", _batch=True)
                result = book.use(doc, **fields)
            else:
                result = getattr(doc, op)(**fields)
            if capture is not None:
                capture.extend(result if isinstance(result, list) else [result])
            if name is not None:
                if result is None:
                    raise ValueError(f"{op} has no ID to name")
                refs[name] = result
            results.append(_compact(result))
        except (ValueError, TypeError, KeyError, IndexError, OverflowError) as error:
            raise ValueError(f"actions[{index}] {op}: {error}") from error
    return {
        "results": results if len(results) <= 32 else {"count": len(results)},
        "refs": {k: _compact(v) for k, v in refs.items()},
    }


@dataclass
class _Proposal:
    key: str
    path: Path
    base: str
    doc: Canvas
    receipt: dict
    box: tuple
    delta: dict
    size: tuple
    png: bytes | None

    def matches(self, box, limit):
        # The requested long side uniquely determines both view dimensions.
        x, y, r, b = box
        return (
            self.png is not None
            and self.receipt["revision"] == self.doc.version
            and box == self.box
            and max(self.size) == min(limit, max(r - x, b - y))
        )


_DEVICE = re.compile(r"(?i)^(?:con|prn|aux|nul|conin\$|conout\$|(?:com|lpt)[1-9¹²³]) *(?:\.|$)")


class Workspace:
    """Only the local CLI may omit the root. The MCP server always binds a directory."""

    def __init__(self, root=None, *, source="Python", resident=False, _compact_feedback=False):
        self._source = source
        # Wire clients can omit empty sheets and reuse an already encoded proof.
        # Local callers still receive the requested PIL image, including unchanged sheets.
        self._compact_feedback = _compact_feedback
        self._proposal = None
        self._cache = None
        if resident:
            from .storage import ReadCache

            self._cache = ReadCache(budget=192 * 1024**2, shared=96 * 1024**2)
        self.root = None if root is None else Path(root).resolve(strict=True)
        if self.root is not None and not self.root.is_dir():
            raise NotADirectoryError(str(root))

    @property
    def techniques(self):
        return TechniqueBook(self.root or ".")

    def path(self, value, extensions=NATIVE_FORMATS):
        path = Path(value)
        if self.root is not None:
            # Check raw components before resolving. Exclude drives, UNC, ADS and DOS devices.
            win = PureWindowsPath(value)
            if (
                win.anchor
                or path.anchor
                or ":" in str(value)
                or ".." in win.parts
                or any(p.endswith((" ", ".")) or _DEVICE.match(p) for p in win.parts)
            ):
                raise ValueError("use a relative file path under the workspace")
            path = (self.root / path).resolve()
            if not path.is_relative_to(self.root) or (path.exists() and path.stat().st_nlink > 1):
                raise ValueError("path leaves the workspace or has multiple hard links")
        if extensions is not None and path.suffix[1:].lower() not in extensions:
            raise ValueError(f"expected a file of type {', '.join(sorted(extensions))}")
        return path

    def open(self, project):
        return self._open(self.path(project))

    def release_covered(self):
        """End a resident request without carrying redundant paint into idle time."""
        if self._cache is not None:
            self._cache.release_covered()

    def _open(self, path, *, keep_base=False):
        doc = Canvas.open(path, _resident=self._cache, _keep_base=keep_base)
        doc._live_source = self._source
        return doc

    @staticmethod
    def _save_crop(doc, path, box, receipt, trial=None):
        # Validate and render before publishing. A bad crop must not commit an edit.
        if trial and trial.matches(_box(box, doc.size), _PREVIEW_SIZE):
            frame = {"revision": doc.version, "box": trial.box, "size": trial.size}
            png = trial.png
        else:
            meta, png = Workspace._preview(doc, box, None)
            frame = meta["frame"]
        result = {"revision": doc.version, "frame": frame, "png": png}
        for field in (
            "refs",
            "batch",
            "changes",
            "size",
            "ppi",
            "interchange",
            "color_match",
            "reference_palette",
        ):
            if receipt.get(field):
                result[field] = receipt[field]
        if path is not None:
            doc.save(path)
        return result

    def import_layers(self, source, project, *, base=None, preview=False, blend="project"):
        """Always use the same workspace, native file guards and live events as normal edits."""
        from .layered import read, summary

        path = self.path(project)
        if base is not None:
            if preview:
                doc = self._open(path)
                result = doc.receive_layers(
                    self.path(source, {"psd", "ora"}), base=base, preview=True, blend=blend
                )
                return {"revision": base, "interchange": summary(result)}
            return self.apply(project, base, {"from_layers": source, "blend": blend})
        if path.exists():
            raise FileExistsError("Use --base with the current revision to receive edits")
        if preview:
            return dict(read(self.path(source, {"psd", "ora"})).report(), preview=True)
        return self.create(project, actions={"from_layers": source})

    def create(
        self,
        project,
        width=None,
        height=None,
        actions=None,
        *,
        box=None,
        preset=None,
        ppi=None,
        agent=None,
    ):
        if preset is not None:
            if width is not None or height is not None:
                raise ValueError("choose preset or explicit dimensions, not both")
            if not isinstance(preset, str) or preset.lower() not in CANVAS_PRESETS:
                raise ValueError("unknown preset, see reference canvas")
            width, height = CANVAS_PRESETS[preset.lower()]
            if preset.lower() == "a4" and ppi is None:
                ppi = 300
        if isinstance(project, str) and project.endswith(".pmpack"):
            if any(x is not None for x in (width, height, box, ppi, agent)):
                raise ValueError("omit canvas options for a data pack")
            if not isinstance(actions, dict) or actions.keys() - {
                "techniques",
                "version",
                "name",
                "description",
                "swatches",
                "canvases",
                "commands",
            }:
                raise ValueError(
                    "expected techniques, swatches, canvases or commands in a data pack"
                )
            return self.techniques.pack(project, **actions)
        if (
            isinstance(project, str)
            and project.startswith("techniques/")
            and project.endswith(".json")
        ):
            if width is not None or height is not None or box is not None or ppi is not None:
                raise ValueError("omit canvas dimensions and box for a technique")
            name = project[len("techniques/") : -5]
            if isinstance(actions, dict) and "from" in actions:
                source = actions["from"]
                if (
                    isinstance(source, dict)
                    and set(source) == {"pack", "name"}
                    and len(actions) == 1
                ):
                    return self.techniques.install_from_pack(
                        source["pack"], source["name"], as_name=name
                    )
                if (
                    actions.keys() - {"from", "description"}
                    or not isinstance(source, dict)
                    or set(source) != {"project", "id", "revision"}
                ):
                    raise ValueError("capture requires from={project, revision, id}")
                doc = self.open(source["project"])
                _require_head(doc, source["revision"])
                return self.techniques.capture(
                    name, doc, source["id"], description=actions.get("description", "")
                )
            spec = {"actions": actions} if isinstance(actions, list) else actions
            if isinstance(spec, dict) and "format" in spec:
                return self.techniques.install(name, json.dumps(spec, ensure_ascii=False))
            if (
                not isinstance(spec, dict)
                or len({"actions", "compose"} & spec.keys()) != 1
                or spec.keys()
                - {"actions", "compose", "description", "defaults", "controls", "example"}
            ):
                raise ValueError("expected technique actions or compose; see authoring")
            if "compose" in spec:
                return self.techniques.compose(
                    name, spec["compose"], **{k: v for k, v in spec.items() if k != "compose"}
                )
            return self.techniques.save(name, **spec)
        if (
            isinstance(project, str)
            and re.fullmatch(r'[^/\\:*?"<>|\x00-\x1f]+', project)
            and "." not in project
        ):
            from .projects import new_project

            with new_project(project, agent, root=self.root) as dest:
                assigned = str(dest.relative_to(self.root)) if self.root else str(dest)
                result = self.create(assigned, width, height, actions, box=box, ppi=ppi)
                return {**result, "project": assigned}
        path = self.path(project)
        if isinstance(actions, dict) and "from_layers" in actions:
            if actions.keys() != {"from_layers"} or any(
                v is not None for v in (width, height, ppi)
            ):
                raise ValueError("from_layers supplies canvas dimensions, PPI and layers")
            if path.exists():
                raise FileExistsError(path)
            doc = Canvas.from_layered(self.path(actions["from_layers"], {"psd", "ora"}))
            doc._live_source = self._source
            receipt = {"interchange": doc.import_report}
            if box is not None:
                return self._save_crop(doc, path, box, receipt)
            doc.save(path)
            return {**doc.summary(brief=True), **receipt}
        if type(width) is not int or type(height) is not int:
            raise ValueError("width and height must be integer pixels")
        doc = Canvas(width, height, ppi=72 if ppi is None else ppi)
        doc._live_path = path
        doc._live_source = self._source
        receipt = {}
        if actions is not None:
            with doc.edit("First marks"):
                receipt = _execute(doc, actions, self, doc.version)
        if box is not None:
            return self._save_crop(doc, path, box, receipt)
        doc.save(path)
        return {**doc.summary(), **receipt}

    def info(self, project, *, tags=False, recent=0, brushes=False, brief=False):
        if type(recent) is not int or not 0 <= recent <= 32:
            raise ValueError("recent must be in 0..32")
        if not brushes:
            from . import storage

            result = storage.info(
                self.path(project),
                brief=brief,
                recent=recent,
                tags=tags or not brief,
                resident=self._cache,
            )
        else:
            doc = self.open(project)
            result = doc.summary(brief=brief)
            result["brushes"] = doc.brush_usage()
            if recent:
                result["recent"] = [
                    {"revision": key, "label": doc.version_title(key)}
                    for key in doc.recent_versions(recent)
                ]
            if tags or not brief:
                result["tags"] = doc.tags()
        if not brief and not tags:
            refs = result["tags"]
            result["tags"] = list(refs)
            if refs:
                result["tag_ids"] = {k: _compact(list(v)) for k, v in refs.items()}
        return result

    def tags(self, project, name=None):
        info = self.info(project, brief=True, tags=True)
        tags = info["tags"]
        if name is not None:
            if name not in tags:
                raise ValueError(f"unknown tag {name!r}")
            tags = {name: tags[name]}
        return {"revision": info["revision"], "tags": tags}

    def find(self, project, **query):
        return asdict(self.open(project).find(**query))

    def try_brushes(self, project, recipe, *, base=None):
        doc = self.open(project)
        if base is not None:
            _require_head(doc, base)
        if "book" in recipe:
            raise ValueError("try_brushes uses the current workspace")
        sheet = doc.try_brushes(book=TechniqueBook(self.root or ".", _batch=True), **recipe)
        data = io.BytesIO()
        sheet.save(data, "PNG", compress_level=3)
        meta = {"revision": doc.version, "brushes": recipe["brushes"]}
        if "controls" in sheet.info:
            meta["controls"] = sheet.info["controls"]
        return meta, data.getvalue()

    def preview_selection(
        self,
        project,
        query,
        *,
        indices=None,
        variants=(),
        max_side=384,
        base=None,
        allow_empty=False,
    ):
        doc = self.open(project)
        if base is not None:
            _require_head(doc, base)
        matches = doc.find(**query)
        if allow_empty and not matches.ids:
            return asdict(matches), None
        sheet = doc.preview_selection(
            matches, box=query.get("box"), indices=indices, variants=variants, max_side=max_side
        )
        data = io.BytesIO()
        sheet.save(data, "PNG", compress_level=3)
        return asdict(matches), data.getvalue()

    def operations(
        self, project, *, layer=None, box=None, batch=None, limit=32, offset=0, details=False
    ):
        _page(limit, offset)
        doc = self.open(project)
        ops = doc.operations(
            layer, box=box, batch=batch, limit=limit + 1, offset=offset, details=details
        )
        return {
            "revision": doc.version,
            "layer": layer or doc.active,
            "batches": doc.batches(layer),
            "operations": ops[:limit],
            "next": offset + limit if len(ops) > limit else None,
        }

    def inspect(self, project, id, *, limit=64, offset=0):
        _page(limit, offset)
        doc = self.open(project)
        item = doc.inspect(id)
        if "brush" in item:
            item["brush"] = json.loads(item["brush"].settings())
        if item["kind"] == "polygon":
            item.pop("args")
        points = item["points"]
        item["points"] = points[offset : offset + limit].tolist()
        item["next"] = offset + limit if len(points) > offset + limit else None
        return {"revision": doc.version, **item}

    def preview(
        self, project, *, box=None, size=None, layer=None, revision=None, without=None, only=None
    ):
        return self._preview(self.open(project), box, size, layer, revision, without, only)

    def focus(self, project, box, *, layers=None, shading=False, size=256, limit=32, offset=0):
        """Overview, detail and knockout. Use selector as ids without copying every ID."""
        _page(limit, offset)
        doc = self.open(project)
        f = doc.focus(box, layers=layers, shading=shading)
        data = io.BytesIO()
        f.image(size=size).save(data, "PNG", compress_level=3)
        end = offset + limit
        return {
            "revision": f.version,
            "selector": {
                "box": f.box,
                **({"layers": layers} if layers is not None else {}),
                **({"shading": True} if shading else {}),
            },
            "center": f.center,
            "count": len(f.ids),
            "groups": f.groups,
            "nearby": f.nearby,
            "ids": list(f.ids[offset:end]),
            "next": end if end < len(f.ids) else None,
        }, data.getvalue()

    def review(self, project, revisions=None, *, box=None, size=320):
        """Return one strip with a reusable local coordinate frame per panel."""
        doc = self.open(project)
        if revisions is None:
            revisions = doc._review_order()
        if not isinstance(revisions, list) or not 2 <= len(revisions) <= 6:
            raise ValueError("choose 2 to 6 revisions")
        versions = [doc.version if v == "HEAD" else v for v in revisions]
        for v in versions:
            _revision(v)
        strip = doc.review_versions(versions, box=box, max_side=size)
        panels = strip.info["panels"]
        return {"head": doc.version, "panels": panels}, _sheet_png(strip)

    @staticmethod
    def _preview(
        doc, box, size, layer=None, revision=None, without=None, only=None, *, before=None
    ):
        if size is not None and (type(size) is not int or not 1 <= size <= 4096):
            raise ValueError("preview size must be 1..4096")
        canvas = doc._size_at(revision)
        box = _box(box, canvas)
        # A guard compares the entire canvas, even when the preview is cropped.
        # Make the proof and the guard share that one rendered snapshot.
        compare = before is not None and before.size == canvas
        longest = max(box[2] - box[0], box[3] - box[1])
        view = doc._view(
            box,
            size=size or min(_PREVIEW_SIZE, longest),
            layer=layer,
            revision=revision,
            without=without,
            only=only,
            windowed=not compare,
            before=before if compare else None,
        )
        frame = {"revision": view.version, "box": view.box, "size": view.size}
        data = io.BytesIO()
        view.image().save(data, "PNG", compress_level=3)
        meta = {
            "revision": view.version,
            "head": doc.version,
            "frame": frame,
            "layer": layer,
            "canvas": canvas,
            "scale": view.scale,
            **({"only": only} if only is not None else {}),
            "without": without or [],
        }
        if before is not None:
            meta["changes"] = (
                before.changes(view.snapshot, within=box)
                if compare
                else {"resized": [before.size, canvas], "count": None}
            )
        return meta, data.getvalue()

    def sample(
        self, project, points, *, layer=None, revision=None, without=None, frame=None, only=None
    ):
        if not 1 <= len(points) <= 4096:
            raise ValueError("sample between 1 and 4096 points")
        doc = self.open(project)
        if frame is not None:
            convert = _mapper(doc, frame, revision or doc.version)
            w, h = frame["size"]
            if any(not (0 <= p[0] < w and 0 <= p[1] < h) for p in points):
                raise ValueError("sample outside frame")
            points = [convert(p) for p in points]
        opts = {"layer": layer, "revision": revision, "without": without, "only": only}
        colors = doc.sample_many(points, **opts).tolist()
        if len(colors) == 1:
            # Python callers historically receive one Canvas.sample RGBA tuple.
            colors[0] = tuple(colors[0])
        return {"revision": revision or doc.version, "points": points, "rgba": colors}

    def probe(self, project, x, y, *, layer=None, limit=32, offset=0):
        _page(limit, offset)
        if limit > 64:
            raise ValueError("probe at most 64 candidates per call")
        return self.open(project).probe(x, y, layer=layer, limit=limit, offset=offset)

    def changes(
        self,
        project,
        *,
        before=None,
        after=None,
        without=None,
        layer=None,
        box=None,
        only=None,
        translate=None,
        tolerance=0,
        within=None,
    ):
        if before is None and not without:
            raise ValueError("provide a before revision or IDs to omit")
        doc = self.open(project)
        a = doc.snapshot(layer=layer, revision=before or after, only=only)
        b = doc.snapshot(layer=layer, revision=after, without=without, only=only)
        return {
            "revision": doc.version,
            "before": a.version,
            "after": b.version,
            "without": without or [],
            **a.changes(b, box, translate=translate, tolerance=tolerance, within=within),
        }

    def look(
        self, project, *, boxes=(), size=384, grid=0, since=None, mode="color", skip_unchanged=False
    ):
        from .look import _look, validate_view

        # A version poll requests no pixels. Check the published head in one
        # fresh transaction, never a cached filename, timestamp or live draft.
        if skip_unchanged and since is not None and not boxes:
            validate_view(size, grid, mode)
            head = self.info(project, brief=True)["revision"]
            if head == since:
                return {
                    "revision": head,
                    "boxes": [],
                    "mode": mode,
                    "since": since,
                    "changes": {"count": 0, "bounds": None, "max_delta": 0},
                    "unchanged": True,
                }, None
        doc = self.open(project)
        report, sheet = _look(
            doc,
            tuple(boxes),
            size=size,
            grid=grid,
            since=since,
            mode=mode,
            skip_unchanged=skip_unchanged,
        )
        meta = {"revision": doc.version, "boxes": report["boxes"], "mode": mode}
        if since is not None:
            meta.update(since=since, changes=report["changes"])
            if sheet is None:
                meta["unchanged"] = True
                return meta, None
        return meta, _sheet_png(sheet)

    def stage_edit(
        self, project, candidate, base, actions, *, label="Trial", box=None, size=384, batch=None
    ):
        if batch is not None:
            raise ValueError("stage ordinary actions without a batch")
        doc = self.open(project)
        _require_head(doc, base)
        path = self.path(candidate)
        if file_edit(actions):
            if path.exists():
                raise FileExistsError(path)
            trial = doc.draft()
            receipt = self._apply(trial, base, actions, label, None)
            if trial.version == base:
                raise ValueError("no changes to stage, use preview-edit to inspect the result")
            _, sheet = trial.review_changes(base, box=box, max_side=size)
            png = _sheet_png(sheet)
            trial.save(path)
            return {**receipt, "revision": base, "candidate": str(candidate)}, png
        meta, png = self._trials(doc, base, actions, label, box, size, path)
        meta["candidate"] = str(candidate)
        return meta, png

    def _trials(self, doc, base, actions, label, box, size, path=None):
        def recipe(steps):
            return lambda d: _execute(d, steps, self, base)

        edits = (
            {key: recipe(steps) for key, steps in actions.items()}
            if isinstance(actions, dict)
            else recipe(actions)
        )
        image = doc.try_edit(edits, keep=path, box=box, size=size, label=label)
        meta = {"revision": base}
        if path is None:
            meta["preview_only"] = True
        if "choices" in image.info:
            meta["choices"] = image.info["choices"]
        # try_edit has already saved the exact draft(s) when keep was supplied.
        with _optional_feedback(meta if path is not None else None):
            return meta, _sheet_png(image)
        return meta, None

    def accept(self, project, candidate, base, *, choice=None, replace=None):
        doc = self.open(project)
        _require_head(doc, base)
        doc.accept(self.path(candidate), choice=choice, replace=replace)
        doc.save(self.path(project))
        return doc.summary()

    def preview_edit(
        self, project, base, actions, *, label="Edit", batch=None, box=None, size=None
    ):
        """Leave disk untouched. An explicit try keeps one proposal in this workspace."""
        path = self.path(project)
        keep = isinstance(actions, dict) and actions.keys() == {"try"}
        # A one-off preview never pays to index a second proposal.
        prior = self._proposal
        repeated = keep and prior is not None and prior.path == path and prior.base == base
        doc = self._open(path, keep_base=repeated)
        doc._live_trial = True
        _require_head(doc, base)
        if keep:
            if batch is not None or not isinstance(actions["try"], list) or not actions["try"]:
                raise ValueError("try requires a nonempty action list without batch")
            actions = actions["try"]
        elif file_edit(actions):
            keep = True
        elif isinstance(actions, dict):
            if (
                set(actions) != {"choices"}
                or not isinstance(actions["choices"], dict)
                or batch is not None
            ):
                raise ValueError(
                    "to compare without saving, pass only choices with 2..4 named action lists"
                )
            return self._trials(
                doc, base, actions["choices"], label, box, 384 if size is None else size
            )
        before = doc.snapshot()
        if keep and self._cache is not None:
            self._cache.preserve_base(doc)
        receipt = self._apply(doc, base, actions, label, batch)
        metadata, png = self._preview(doc, box, size, before=before)
        # The image depicts a proposal. Its coordinates refer to the persisted base.
        metadata["frame"]["revision"] = base if before.size == doc.size else doc.version
        metadata.update(
            revision=base,
            head=base,
            preview_only=True,
            replayed=receipt.get("batch", {}).get("replayed", False),
        )
        for field in ("interchange", "color_match", "reference_palette"):
            if field in receipt:
                metadata[field] = dict(receipt[field], preview=True)
                keep = doc.version != base
        if keep:
            # Keep the proposed revision and at most one already encoded view.
            # Never pin its renderer, full-size tiles or an enlarged preview.
            doc.clear_cache()
            key = secrets.token_urlsafe(12)
            box = metadata["frame"]["box"]
            frame_size = metadata["frame"]["size"]
            trial = _Proposal(
                key, path, base, doc, receipt, box, metadata["changes"].copy(), frame_size, png
            )
            if not (
                trial.matches(box, _PREVIEW_SIZE)
                or trial.matches((0, 0, *doc.size), _FEEDBACK_SIZE)
            ):
                trial.png = None
            self._proposal = trial
            metadata["trial"] = key
        return metadata, png

    def apply(
        self,
        project,
        base,
        actions,
        *,
        label="Edit",
        batch=None,
        within=None,
        feedback=None,
        box=None,
    ):
        path = self.path(project)
        if box is not None and feedback is not None:
            raise ValueError("choose box or feedback")
        if isinstance(actions, dict) and actions.keys() == {"accept"}:
            trial = self._proposal
            if not trial or actions["accept"] != trial.key or path != trial.path:
                raise ConflictError("unknown trial, preview again in the same session")
            if base != trial.base or not path.is_file():
                raise ConflictError("trial requires the original project and base")
            if batch is not None or not isinstance(label, str) or not label:
                raise ValueError("accept requires a label and no batch")
            doc = trial.doc
            doc._check_owner()
            if self._cache is not None:
                self._cache.reuse_base(doc, path)
            revision = doc.version
            old = doc._history[revision]
            if label != "Edit":
                doc._history[revision] = replace(old, label=label)
            try:
                # Canvas.save also verifies the original SQLite token in the
                # write transaction, including a concurrent edit followed by undo.
                result = self._publish_edit(
                    doc, path, base, trial.receipt.copy(), within, feedback, box, trial
                )
            except BaseException:
                doc._history[revision] = old
                doc.clear_cache()
                raise
            self._proposal = None
            return result
        doc = self._open(path)
        # Reject a bad guard or crop before running a potentially large paint pass.
        if within is not None:
            within = _box(within, doc.size)
        # A resize can explicitly request a preview of newly exposed pixels.
        # _save_crop always checks the final dimensions before touching disk.
        steps = actions.get("paint") if isinstance(actions, dict) else actions
        if box is not None and not (
            isinstance(steps, list)
            and any(isinstance(a, dict) and a.get("op") == "resize" for a in steps)
        ):
            box = _box(box, doc.size)
        result = self._apply(doc, base, actions, label, batch)
        if result.get("batch", {}).get("replayed"):
            return result
        try:
            return self._publish_edit(doc, path, base, result, within, feedback, box)
        except Exception:
            from .live import publish

            publish(doc, "failed", failed_base=base)
            raise

    def _publish_edit(self, doc, path, base, result, within, feedback, box, trial=None):
        delta = None
        if within is not None:
            if doc._size_at(base) != doc.size:
                raise ConflictError("resizing changes the canvas outside any region guard")
            if trial:
                within = _box(within, doc.size)
            if trial and within == trial.box:
                delta = trial.delta
            elif feedback != "look":
                before = doc.snapshot(revision=base)
                delta = before.changes(doc._updated_snapshot(before), within=within)
        if feedback == "look" and not (delta and delta["outside"]):
            from .look import _look

            report, sheet = _look(
                doc,
                (),
                size=_FEEDBACK_SIZE,
                since=base,
                within=within,
                skip_unchanged=self._compact_feedback,
            )
            delta = report["changes"]
            result["boxes"] = report["boxes"]
            if sheet is not None:
                result["image"] = sheet
            feedback = None
        if delta is not None:
            if delta.get("outside"):
                raise ConflictError(f"{delta['outside']} pixels changed outside the requested box")
            result["changes"] = delta
        unchanged = doc.version == base and ("interchange" in result or "color_match" in result)
        if box is not None:
            return self._save_crop(doc, None if unchanged else path, box, result, trial)
        if trial and feedback == "preview" and trial.matches((0, 0, *doc.size), _FEEDBACK_SIZE):
            # Only reuse the proof. The normal write transaction still checks
            # the persisted base, even when the image was shown a moment ago.
            if self._compact_feedback:
                result["png"] = trial.png
            else:
                with Image.open(io.BytesIO(trial.png)) as image:
                    result["image"] = image.copy()
            feedback = None
        since = base if feedback == "changes" else None
        image = (
            doc._feedback(feedback, since)
            if unchanged
            else doc.save(path, feedback=feedback, since=since)
        )
        if image is not None:
            result["image"] = image
        return result

    def _apply(self, doc, base, actions, label, batch):
        _revision(base)
        if not isinstance(label, str) or not label:
            raise ValueError("label must be a nonempty string")
        if isinstance(actions, dict) and "match_colors" in actions:
            if batch is not None or actions.keys() - {"match_colors", "layer", "amount"}:
                raise ValueError("match_colors accepts optional amount and layer, without a batch")
            path = self.path(actions["match_colors"], REFERENCE_IMAGES)
            result = {
                "color_match": doc.match_colors(
                    path, base=base, amount=actions.get("amount", 1), layer=actions.get("layer")
                )
            }
        elif isinstance(actions, dict) and "from_layers" in actions:
            from .layered import summary

            if batch is not None or actions.keys() - {"from_layers", "blend"}:
                raise ValueError("from_layers accepts optional blend and no batch")
            source = self.path(actions["from_layers"], {"psd", "ora"})
            result = {
                "interchange": summary(
                    doc.receive_layers(source, base=base, blend=actions.get("blend", "project"))
                )
            }
        elif batch is None:
            with doc.edit(label, base=base):
                result = _execute(doc, actions, self, base)
        else:
            keys = {"layer", "replace", "overwrite", "request_id"}
            if not isinstance(batch, dict) or batch.keys() - keys:
                raise ValueError(f"batch takes only {sorted(keys)}")
            if type(batch.get("overwrite", False)) is not bool:
                raise ValueError("overwrite must be bool")
            with doc.batch(label, base=base, **batch) as handle:
                result = _execute(doc, actions, self, base, batch=True)
            result["batch"] = {
                "id": handle.id,
                "layer": handle.layer,
                "revision": handle.revision,
                "replayed": handle.replayed,
            }
        if doc._size_at(base) != doc.size or doc._history[base].state.ppi != doc.ppi:
            result.update(size=doc.size, ppi=doc.ppi)
        return {"revision": doc.version, "active": doc.active, **result}

    def history(self, project, *, limit=32):
        from . import storage

        _page(limit)
        return storage.history(self.path(project), limit)

    def name_version(self, project, revision, name, base):
        path = self.path(project)
        doc = self._open(path)
        _require_head(doc, base)
        doc.name_version(revision, name)
        doc.save(path)
        return {"revision": doc.version, "named": revision, "title": doc.version_title(revision)}

    def navigate(self, project, action, base, *, revision=None, box=None):
        path = self.path(project)
        doc = self._open(path)
        _require_head(doc, base)
        if action == "restore" and revision:
            doc.restore(revision)
        elif action in ("undo", "redo") and revision is None:
            getattr(doc, action)()
        else:
            raise ValueError("use undo, redo, or restore with a revision")
        if box is not None:
            return self._save_crop(doc, path, box, {})
        doc.save(path)
        return doc.summary()

    def preflight(self, project, format, **options):
        return self.open(project).export_info(format, **options)

    def export(
        self, project, output=None, *, format=None, overwrite=False, bundle=False, **options
    ):
        if output is None:
            from .projects import export_path

            source = self.path(project)
            if not source.is_file():
                raise FileNotFoundError(source)
            dest = export_path(source, format, bundle=bundle, confined=self.root is not None)
            output = str(dest.relative_to(self.root) if self.root else dest)
            overwrite = False
        elif format is not None:
            raise ValueError("specify an output file or format, not both")
        if bundle:
            if (
                overwrite
                or options.get("layer") is not None
                or options.get("background") is not None
                or options.get("quality", 95) != 95
                or options.get("duration") is not None
                or options.get("speed") is not None
                or options.get("output_size") is not None
                or options.get("resolution") is not None
            ):
                raise ValueError("a bundle needs a new folder, full project and no JPEG options")
            folder = self.path(output, extensions=None)
            result = self.open(project).deliver(
                folder,
                revision=options.get("revision"),
                policy=options.get("policy", "strict"),
                proof=options.get("proof", False),
                psd_depth=options.get("psd_depth"),
            )
            return {**result, "output": str(output)}
        path = self.path(output, EXPORT_FORMATS)
        info = self.open(project).export(path, overwrite=overwrite, **options)
        return {**info, "output": str(output), "bytes": path.stat().st_size}
