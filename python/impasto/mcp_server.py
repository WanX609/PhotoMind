"""Optional local MCP server. No network transport, persistent model or script execution."""

from __future__ import annotations

import argparse
import io
import json
from pathlib import Path
from typing import Any, Literal

from .bridge import Workspace, compact_reference, reference

CORE = frozenset(
    ("painting_reference", "create", "info", "preview", "find", "apply", "navigate", "export")
)


def build(root, *, full=False):
    if root is None:
        raise ValueError("a workspace root is required")
    files = Workspace(root)
    try:
        from mcp.server.fastmcp import FastMCP, Image
        from mcp.types import CallToolResult, TextContent, ToolAnnotations
    except ImportError as error:
        raise RuntimeError('install the MCP extra with python -m pip install ".[mcp]"') from error

    app = FastMCP(
        "Impasto",
        instructions=(
            "Work in relative .impasto files under the configured directory. Call info or preview "
            "for a revision, then pass it as base to apply. Use reference for action syntax. "
            "Stroke positions are canvas pixels unless you include the preview frame. "
            "Use the Python SDK for high-volume procedural painting."
        ),
        log_level="WARNING",
    )
    read = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
    write = ToolAnnotations(readOnlyHint=False, destructiveHint=True, openWorldHint=False)
    new = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)

    def expose(**options):
        def register(fn):
            if full or fn.__name__ in CORE:
                return app.tool(**options)(fn)
            return fn

        return register

    @expose(annotations=read)
    def painting_reference(topics: list[str] | None = None, full: bool = False) -> dict[str, Any]:
        """Look up methods, brushes, guides (index), or guide:oil (one note).
        Only action=true methods work in apply."""
        return reference(*(topics or [])) if topics or full else compact_reference()

    @expose(annotations=new)
    def create(
        project: str, width: int, height: int, actions: list[dict[str, Any]] | None = None
    ) -> dict[str, Any]:
        """Create a transparent .impasto, optionally with initial actions. Never replaces a file."""
        return files.create(project, width, height, actions)

    @expose(annotations=read)
    def info(project: str, tags: bool = False) -> dict[str, Any]:
        """Get revision, canvas size, layers and tag_ids. tags=true returns full ID lists in tags."""
        return files.info(project, tags=tags)

    @expose(annotations=read, structured_output=False)
    def preview(
        project: str,
        box: list[int] | None = None,
        size: int | None = None,
        layer: str | None = None,
        revision: str | None = None,
        without: list[str] | None = None,
        only: list[str] | None = None,
        actions: list[dict[str, Any]] | None = None,
    ):
        """PNG + frame. Crop [left,top,right,bottom), set longest side (1..4096), layer, revision,
        only/without IDs. Or pass actions with current revision to try an edit without saving."""
        if actions is not None:
            if not revision or any(x is not None for x in (layer, without, only)):
                raise ValueError("trial actions need current revision, without layer/only/without")
            metadata, png = files.preview_edit(project, revision, actions, box=box, size=size)
        else:
            metadata, png = files.preview(
                project,
                box=box,
                size=size,
                layer=layer,
                revision=revision,
                without=without,
                only=only,
            )
        return [json.dumps(metadata, ensure_ascii=False), Image(data=png, format="png")]

    @expose(annotations=read, structured_output=False)
    def try_brushes(project: str, recipe: dict[str, Any], base: str | None = None):
        """Compare on independent drafts. recipe takes path, color, size, brushes (1..6
        names or objects with brush and settings), optional box, max_side, layer, seed."""
        metadata, png = files.try_brushes(project, recipe, base=base)
        return [json.dumps(metadata, ensure_ascii=False), Image(data=png, format="png")]

    @expose(annotations=read, structured_output=False)
    def preview_selection(
        project: str,
        query: dict[str, Any],
        indices: list[int] | None = None,
        variants: list[dict[str, Any]] | None = None,
        max_side: int = 384,
        base: str | None = None,
    ):
        """Find and number up to 16 marks in a PNG. query takes find arguments except project.
        Optional zero-based indices select rows. Compare up to 4 independent transform dictionaries.
        Pass the previous revision as base when reusing indices."""
        metadata, png = files.preview_selection(
            project,
            query,
            indices=indices,
            variants=variants if variants is not None else (),
            max_side=max_side,
            base=base,
        )
        return [json.dumps(metadata, ensure_ascii=False), Image(data=png, format="png")]

    @expose(annotations=read, structured_output=False)
    def focus(
        project: str,
        box: list[int],
        layers: list[str] | None = None,
        shading: bool = False,
        size: int = 256,
        limit: int = 32,
        offset: int = 0,
    ):
        """Overview, detail, then detail without fully enclosed stroke paths and polygons.
        shading also selects gradients with both handles inside, even if paint extends outside.
        Pass selector as ids in the first apply action at this revision to use the full set.
        Only the returned ID list is paginated. The preview always omits the full set."""
        metadata, png = files.focus(
            project, box, layers=layers, shading=shading, size=size, limit=limit, offset=offset
        )
        return [json.dumps(metadata, ensure_ascii=False), Image(data=png, format="png")]

    @expose(annotations=read, structured_output=False)
    def review(
        project: str,
        revisions: list[str] | None = None,
        box: list[int] | None = None,
        size: int = 320,
    ):
        """Compare recent edits or 2 to 6 explicit revisions left-to-right. HEAD means current.
        Subtract panel.left from image x to use that panel's frame with sample or apply."""
        metadata, png = files.review(project, revisions, box=box, size=size)
        return [json.dumps(metadata, ensure_ascii=False), Image(data=png, format="png")]

    @expose(annotations=read)
    def sample(
        project: str,
        points: list[list[float]],
        layer: str | None = None,
        revision: str | None = None,
        without: list[str] | None = None,
        frame: dict[str, Any] | None = None,
        only: list[str] | None = None,
    ) -> dict[str, Any]:
        """Sample 1..4096 [x,y] points as original RGBA8. A preview frame maps local coordinates."""
        return files.sample(
            project, points, layer=layer, revision=revision, without=without, frame=frame, only=only
        )

    @expose(annotations=read)
    def find(
        project: str,
        box: list[int] | None = None,
        layers: list[str] | None = None,
        kind: Literal["stroke", "polygon", "shade", "gradient"] | None = None,
        color: str | None = None,
        tolerance: int = 0,
        size: list[float] | None = None,
        opacity: list[float] | None = None,
        shape: str | None = None,
        brush: str | None = None,
        visible: bool = False,
        limit: int = 12,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Compact editable paths, topmost first. IDs align with rows. Size and opacity use [min,max].
        For kind shade or gradient, box and color match the start point and first color.
        Match original RGB, brush preset except opacity, or tip shape. Visible tests omission on this
        candidate page only (limit <=32). Follow next even on empty results."""
        return files.find(
            project,
            box=box,
            layers=layers,
            kind=kind,
            color=color,
            tolerance=tolerance,
            size=size,
            opacity=opacity,
            shape=shape,
            brush=brush,
            visible=visible,
            limit=limit,
            offset=offset,
        )

    @expose(annotations=read)
    def operations(
        project: str,
        layer: str | None = None,
        box: list[int] | None = None,
        batch: str | None = None,
        limit: int = 32,
        offset: int = 0,
        details: bool = False,
    ) -> dict[str, Any]:
        """Page through marks in paint order. details adds endpoints, count, selection and paint."""
        return files.operations(
            project, layer=layer, box=box, batch=batch, limit=limit, offset=offset, details=details
        )

    @expose(annotations=read)
    def inspect_mark(project: str, id: str, limit: int = 64, offset: int = 0) -> dict[str, Any]:
        """Inspect a single operation ID, parameters and a page of up to 512 path points."""
        return files.inspect(project, id, limit=limit, offset=offset)

    @expose(annotations=read)
    def probe(
        project: str, x: float, y: float, layer: str | None = None, limit: int = 32, offset: int = 0
    ) -> dict[str, Any]:
        """Omit one local candidate at a time and report actual composite color changes. Up to 64.
        Indirect effects from outside the queried pixel may require changes instead."""
        return files.probe(project, x, y, layer=layer, limit=limit, offset=offset)

    @expose(annotations=read)
    def changes(
        project: str,
        before: str | None = None,
        after: str | None = None,
        without: list[str] | None = None,
        layer: str | None = None,
        box: list[int] | None = None,
        only: list[str] | None = None,
        translate: list[int] | None = None,
        tolerance: int = 0,
        within: list[int] | None = None,
    ) -> dict[str, Any]:
        """Compare revisions. Use only with translate=[dx,dy] to check isolated marks after moving."""
        return files.changes(
            project,
            before=before,
            after=after,
            without=without,
            layer=layer,
            box=box,
            only=only,
            translate=translate,
            tolerance=tolerance,
            within=within,
        )

    @expose(annotations=read, structured_output=False)
    def preview_edit(
        project: str,
        base: str,
        actions: list[dict[str, Any]],
        label: str = "Edit",
        batch: dict[str, Any] | None = None,
        box: list[int] | None = None,
        size: int | None = None,
    ):
        """Try apply in memory. Return a PNG of the edited crop, full-image change bounds
        and counts inside/outside box. The saved project and its undo history stay unchanged."""
        metadata, png = files.preview_edit(
            project,
            base,
            actions,
            label=label,
            batch=batch,
            box=box,
            size=size,
        )
        return [json.dumps(metadata, ensure_ascii=False), Image(data=png, format="png")]

    @expose(annotations=read, structured_output=False)
    def look(project: str, boxes: list[list[int]] | None = None, size: int = 384, grid: int = 0):
        """Overview plus up to four crops. Optional tick spacing in canvas pixels."""
        metadata, png = files.look(project, boxes=boxes or [], size=size, grid=grid)
        return [json.dumps(metadata, ensure_ascii=False), Image(data=png, format="png")]

    @expose(annotations=new, structured_output=False)
    def stage_edit(
        project: str,
        candidate: str,
        base: str,
        actions: list[dict[str, Any]] | dict[str, list[dict[str, Any]]],
        label: str = "Trial",
        box: list[int] | None = None,
        size: int = 384,
    ):
        """Stage actions or 2..4 named action lists in one new project. Box only crops view."""
        metadata, png = files.stage_edit(
            project, candidate, base, actions, label=label, box=box, size=size
        )
        return [json.dumps(metadata, ensure_ascii=False), Image(data=png, format="png")]

    @expose(annotations=write)
    def accept(
        project: str, candidate: str, base: str, choice: str | None = None
    ) -> dict[str, Any]:
        """Adopt a staged trial in one edit. Supply choice by name for multiple trials."""
        return files.accept(project, candidate, base, choice=choice)

    @expose(annotations=write)
    def apply(
        project: str,
        base: str,
        actions: list[dict[str, Any]],
        label: str = "Edit",
        batch: dict[str, Any] | None = None,
        within: list[int] | None = None,
        feedback: Literal["preview", "changes"] | None = None,
    ) -> dict[str, Any]:
        """Optional feedback returns a thumbnail or before/after/difference with this commit.
        Commit an atomic edit from a known revision. Example actions:
        [{"op":"layer","name":"Sky"},{"op":"stroke","path":[[5,2],[80,9]],"color":"blue","size":8}].
        Use "as":"name" then "$name" in ids/layer/parent. Include frame on a stroke to draw locally.
        To target a whole tag use "ids":{"tag":"name"} on transform, update or duplicate.
        Optional within=[left,top,right,bottom] refuses changes to visible pixels outside that box.
        Set batch={} for a replaceable paint-only batch. Optional keys: layer, replace (batch ID),
        request_id (safe retry), overwrite (explicitly discard manual batch changes)."""
        result = files.apply(
            project, base, actions, label=label, batch=batch, within=within, feedback=feedback
        )
        image = result.pop("image", None)
        if image is None:
            return result
        output = io.BytesIO()
        image.save(output, "PNG")
        return CallToolResult(
            content=[
                TextContent(type="text", text=json.dumps(result, ensure_ascii=False)),
                Image(data=output.getvalue(), format="png").to_image_content(),
            ],
            structuredContent=result,
        )

    @expose(annotations=read)
    def history(project: str, limit: int = 32) -> dict[str, Any]:
        """Read recent revisions with parent IDs and the current revision."""
        return files.history(project, limit=limit)

    @expose(annotations=write)
    def navigate(
        project: str,
        action: Literal["undo", "redo", "restore"],
        base: str,
        revision: str | None = None,
    ) -> dict[str, Any]:
        """Undo or redo from base. Restore needs a historical revision and creates a new head."""
        return files.navigate(project, action, base, revision=revision)

    @expose(annotations=read)
    def preflight(
        project: str,
        format: str,
        revision: str | None = None,
        layer: str | None = None,
        policy: Literal["strict", "merge"] = "strict",
        background: str | None = None,
    ) -> dict[str, Any]:
        """Check export support and any affected layers or lost features without writing files."""
        return files.preflight(
            project, format, revision=revision, layer=layer, policy=policy, background=background
        )

    @expose(annotations=write)
    def export(
        project: str,
        output: str,
        revision: str | None = None,
        layer: str | None = None,
        policy: Literal["strict", "merge"] = "strict",
        background: str | None = None,
        quality: int = 95,
        overwrite: bool = False,
    ) -> dict[str, Any]:
        """Write PNG, WebP, JPEG, TIFF, PSD or ORA by extension. No overwrite by default.
        Preflight before explicitly merging unsupported effects. For transparent JPEGs set background."""
        return files.export(
            project,
            output,
            revision=revision,
            layer=layer,
            policy=policy,
            background=background,
            quality=quality,
            overwrite=overwrite,
        )

    return app


def serve(root, *, full=False):
    build(root, full=full).run(transport="stdio")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="impasto-mcp", description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    try:
        parser.add_argument("--full", action="store_true")
        args = parser.parse_args(argv)
        serve(args.root, full=args.full)
    except (OSError, ValueError, RuntimeError) as error:
        parser.error(str(error))
