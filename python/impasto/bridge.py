"""Small CLI and MCP adapters. The project on disk is authoritative on every call."""

from __future__ import annotations

import io
import json
import re
import secrets
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING

from .brush import Brush
from .catalog import (
    ACTIONS,
    CANVAS_PRESETS,
    PAINT,
    PORTABLE,
    REFERENCE_FIELDS,
    compact_reference,
    reference,
)
from .files import EXPORT_FORMATS, WorkspacePaths
from .geometry import path as sample_path
from .model import ConflictError, _box, point
from .techniques import TechniqueBook

if TYPE_CHECKING:
    from .canvas import Canvas

# Preserve the existing bridge imports as discovery moves out of execution.
__all__ = [
    "ACTIONS",
    "CANVAS_PRESETS",
    "LOCAL_PATHS",
    "PAINT",
    "PORTABLE",
    "REFERENCE_FIELDS",
    "REFERENCE_IMAGES",
    "Workspace",
    "compact_reference",
    "file_edit",
    "reference",
]

_PREVIEW_SIZE = 768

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
                from .focus import Focus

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
                import numpy as np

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


class Workspace(WorkspacePaths):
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
        super().__init__(root)

    @property
    def techniques(self):
        return TechniqueBook(self.root or ".")

    def open(self, project):
        return self._open(self.path(project))

    def release_covered(self):
        """End a resident request without carrying redundant paint into idle time."""
        if self._cache is not None:
            self._cache.release_covered()

    def _open(self, path, *, keep_base=False):
        from .canvas import Canvas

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
        from .canvas import Canvas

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
        doc = self.open(project)
        # The wire client releases covered layers after returning this one view.
        # Keep all editable layers for local callers and multi-view requests.
        doc._renderer.stream_covered = self._compact_feedback and self._cache is not None
        return self._preview(doc, box, size, layer, revision, without, only)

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
        doc,
        box,
        size,
        layer=None,
        revision=None,
        without=None,
        only=None,
        *,
        base=None,
        preserve=None,
    ):
        if size is not None and (type(size) is not int or not 1 <= size <= 4096):
            raise ValueError("preview size must be 1..4096")
        canvas = doc._size_at(revision)
        box = _box(box, canvas)
        longest = max(box[2] - box[0], box[3] - box[1])
        size = size or min(_PREVIEW_SIZE, longest)
        if base is not None:
            changes, view = doc._edit_proof(base, box, size=size, preserve=preserve)
        else:
            view = doc._view(box, size, layer, revision, without, only, windowed=True)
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
        if base is not None:
            meta["changes"] = changes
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
        # Translation reads from beyond the crop on the source canvas.
        window = None
        if box is not None and doc._size_at(before or after) == doc._size_at(after):
            window = _box(box, doc._size_at(after))
        a = doc._snapshot(window if translate is None else None, layer, before or after, None, only)
        b = doc._snapshot(window, layer, after, without, only)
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
        # Only retained proposals need to prove their base again at approval.
        retain = keep or file_edit(actions)
        doc = self._open(path, keep_base=retain)
        doc._live_trial = True
        _require_head(doc, base)
        if keep:
            if batch is not None or not isinstance(actions["try"], list) or not actions["try"]:
                raise ValueError("try requires a nonempty action list without batch")
            actions = actions["try"]
        elif not retain and isinstance(actions, dict):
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
        # Receiving a layered file can already compose the resulting stack.
        # Reading its old version afterwards would evict that exact result.
        baseline = doc.snapshot() if file_edit(actions) else base
        receipt = self._apply(doc, base, actions, label, batch)
        preserve = self._cache.preserve_base if keep and self._cache is not None else None
        metadata, png = self._preview(doc, box, size, base=baseline, preserve=preserve)
        # The image depicts a proposal. Its coordinates refer to the persisted base.
        metadata["frame"]["revision"] = base if doc._size_at(base) == doc.size else doc.version
        metadata.update(
            revision=base,
            head=base,
            preview_only=True,
            replayed=receipt.get("batch", {}).get("replayed", False),
        )
        for field in ("interchange", "color_match", "reference_palette"):
            if field in receipt:
                metadata[field] = dict(receipt[field], preview=True)
                retain = doc.version != base
        if retain:
            # Keep the proposed revision and at most one already encoded view.
            # Never pin its renderer, full-size tiles or an enlarged preview.
            doc.clear_cache()
            key = secrets.token_urlsafe(12)
            box = metadata["frame"]["box"]
            frame_size = metadata["frame"]["size"]
            trial = _Proposal(
                key, path, base, doc, receipt, box, metadata["changes"].copy(), frame_size, png
            )
            from .canvas import _FEEDBACK_SIZE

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
                # The write transaction rechecks both the token and the
                # resources behind the trial, after preparing any feedback.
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
        from .canvas import _FEEDBACK_SIZE

        delta = None
        if within is not None:
            if doc._size_at(base) != doc.size:
                raise ConflictError("resizing changes the canvas outside any region guard")
            if trial:
                within = _box(within, doc.size)
            if trial and within == trial.box:
                delta = trial.delta
            elif feedback != "look":
                delta, _ = doc._edit_proof(base, within)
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
                from PIL import Image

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
