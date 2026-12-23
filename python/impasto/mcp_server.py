"""Optional local MCP server. No network transport, persistent model or script execution."""

from __future__ import annotations

import argparse
import io
import json
import sys
from pathlib import Path
from typing import Any, Literal

from .bridge import Workspace, _optional_feedback, compact_reference, file_edit, reference

CORE = frozenset(
    ("painting_reference", "create", "info", "preview", "find", "apply", "navigate", "export")
)


def _json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _compact_schema(value):
    """Remove generated titles and simplify nullable types without changing accepted data."""
    if isinstance(value, list):
        return [_compact_schema(item) for item in value]
    if not isinstance(value, dict):
        return value
    result = {}
    for k, v in value.items():
        if (
            k == "title"
            or (k == "additionalProperties" and v is True)
            or (k == "default" and v is None)
        ):
            continue
        if k == "properties":
            result[k] = {name: _compact_schema(schema) for name, schema in v.items()}
        elif (
            k == "anyOf"
            and all(
                part.get("type")
                in {"array", "object", "string", "null", "integer", "number", "boolean"}
                and set(_compact_schema(part)) <= {"type", "items"}
                for part in v
            )
            and len({part["type"] for part in v}) == len(v)
        ):
            # JSON Schema's items applies only to arrays, so object/array/null
            # alternatives can share it without changing the accepted values.
            result["type"] = [part["type"] for part in v]
            for part in v:
                if "items" in part:
                    result["items"] = _compact_schema(part["items"])
        else:
            result[k] = _compact_schema(v)
    return result


def build(root, *, full=False):
    if root is None:
        raise ValueError("a workspace root is required")
    files = Workspace(root, source="MCP", resident=True, _compact_feedback=True)
    try:
        from mcp.server.fastmcp import FastMCP, Image
        from mcp.types import CallToolResult, TextContent, ToolAnnotations
    except ImportError as error:
        raise RuntimeError('install the MCP extra with python -m pip install ".[mcp]"') from error

    class PaintingMCP(FastMCP):
        async def run_stdio_async(self) -> None:
            if sys.platform == "win32":
                # Loading NumPy while another thread blocks on the stdin pipe can
                # deadlock (numpy/numpy#24290). Initialize before starting that reader.
                import numpy  # noqa: F401

            await super().run_stdio_async()

        async def list_tools(self):
            tools = await super().list_tools()
            for tool in tools:
                tool.inputSchema = _compact_schema(tool.inputSchema)
                if tool.outputSchema is not None:
                    tool.outputSchema = _compact_schema(tool.outputSchema)
                    if not full and tool.outputSchema == {"type": "object"}:
                        tool.outputSchema = None
            return tools

        async def call_tool(self, name, arguments):
            try:
                result = await super().call_tool(name, arguments)
            finally:
                files.release_covered()
            # FastMCP emits a pretty-printed copy beside each structured response.
            if isinstance(result, tuple) and len(result) == 2 and isinstance(result[1], dict):
                return [TextContent(type="text", text=_json(result[1]))], result[1]
            return result

    app = PaintingMCP(
        "Impasto",
        instructions=(
            "Relative .photomind or .impasto files. apply base = info/preview revision. "
            "Paths: canvas points or one absolute M/L/Q/C/Z contour per mark. "
            "Use frame for local points. box on writes returns a PNG crop."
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

    def with_image(receipt, *, structured=True):
        png = receipt.pop("png", None)
        image = receipt.pop("image", None)
        if image is not None or png is not None:
            # Convert here so FastMCP cannot lose a saved edit during image transfer.
            with _optional_feedback(receipt):
                if image is not None:
                    output = io.BytesIO()
                    image.save(output, "PNG")
                    png = output.getvalue()
                content = Image(data=png, format="png").to_image_content()
                if not structured:
                    return [_json(receipt), content]
                return CallToolResult(
                    content=[TextContent(type="text", text=_json(receipt)), content],
                    structuredContent=receipt,
                )
        return receipt if structured else [_json(receipt)]

    @expose(annotations=read)
    def painting_reference(topics: list[str] | None = None, full: bool = False) -> dict[str, Any]:
        """Op/brush, brush_groups, brushes:line, actions, trials, revisions, capabilities:word, techniques:word, pens:word, tool:name, packs, authoring, guides, guide:oil."""
        return (
            reference(*(topics or []), root=files.root) if topics or full else compact_reference()
        )

    @expose(annotations=new)
    def create(
        project: str,
        width: int | None = None,
        height: int | None = None,
        actions: list[dict[str, Any]] | dict[str, Any] | None = None,
        box: list[int] | None = None,
        preset: str | None = None,
        ppi: int | None = None,
        agent: str | None = None,
    ) -> dict[str, Any]:
        """Title auto-files or use .photomind, .impasto or techniques/name.json. PSD/ORA: actions={"from_layers":"art.psd"}, see interchange. No overwrite."""
        return with_image(
            files.create(
                project, width, height, actions, box=box, preset=preset, ppi=ppi, agent=agent
            )
        )

    @expose(annotations=read)
    def info(
        project: str,
        tags: bool = False,
        recent: int = 0,
        brushes: bool = False,
        brief: bool = False,
    ) -> dict[str, Any]:
        """brief: fast revision + layer outline. tags: IDs. recent: 0..32 revisions. brushes: top six."""
        return files.info(project, tags=tags, recent=recent, brushes=brushes, brief=brief)

    @expose(annotations=read, structured_output=False)
    def preview(
        project: str,
        box: list[int] | None = None,
        size: int | None = None,
        layer: str | None = None,
        revision: str | None = None,
        without: list[str] | None = None,
        only: list[str] | None = None,
        actions: list[dict[str, Any]] | dict[str, Any] | None = None,
        since: str | None = None,
        mode: str | None = None,
    ):
        """PNG [l,t,r,b). At revision try actions, {choices:{a:[...],b:[...]}} or find/try_brushes. {try:[...]} → trial for apply {accept:trial}. since skips unchanged. gray/values/mirror."""
        if since is not None or mode is not None:
            if any(x is not None for x in (revision, layer, only, without, actions)):
                raise ValueError(
                    "a sheet compares the current canvas, omit filters, revision and actions"
                )
            metadata, png = files.look(
                project,
                boxes=[box] if box is not None else [],
                size=size if size is not None else 384,
                since=since,
                mode=mode if mode is not None else "color",
                skip_unchanged=mode is None and box is None,
            )
            if png is None:
                return [_json(metadata)]
        elif actions is not None:
            if not revision or any(x is not None for x in (layer, without, only)):
                raise ValueError("trial actions need current revision, without layer/only/without")
            op = actions[0].get("op") if isinstance(actions, list) and len(actions) == 1 else None
            if op in ("find", "try_brushes"):
                # Read-only recipes reuse the normal preview box and panel size.
                fields = dict(actions[0])
                del fields["op"]
                if "box" in fields or "max_side" in fields:
                    raise ValueError("pass preview box and size outside the recipe")
                if op == "find":
                    metadata, png = files.preview_selection(
                        project,
                        {**fields, "box": box},
                        base=revision,
                        max_side=384 if size is None else size,
                        allow_empty=True,
                    )
                    if png is None:
                        return [_json(metadata)]
                else:
                    fields["box"] = box
                    if size is not None:
                        fields["max_side"] = size
                    metadata, png = files.try_brushes(project, fields, base=revision)
            else:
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
        return [_json(metadata), Image(data=png, format="png")]

    @expose(annotations=read, structured_output=False)
    def try_brushes(project: str, recipe: dict[str, Any], base: str | None = None):
        """Compare on independent drafts. recipe takes path, color, size, brushes (1..6
        names, brush settings or pens:word results), optional box, max_side, layer, seed."""
        metadata, png = files.try_brushes(project, recipe, base=base)
        return [_json(metadata), Image(data=png, format="png")]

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
        return [_json(metadata), Image(data=png, format="png")]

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
        return [_json(metadata), Image(data=png, format="png")]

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
        return [_json(metadata), Image(data=png, format="png")]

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
        hue: str | None = None,
        tolerance: int | None = None,
        size: list[float] | None = None,
        opacity: list[float] | None = None,
        shape: str | None = None,
        brush: str | None = None,
        visible: bool = False,
        limit: int = 12,
        offset: int = 0,
        since: str | None = None,
    ) -> dict[str, Any]:
        """Pair ids[i] with rows[i]. RGB or hue (±15°). since: new/changed. Follow next even if empty."""
        return files.find(
            project,
            box=box,
            layers=layers,
            kind=kind,
            color=color,
            hue=hue,
            tolerance=tolerance,
            size=size,
            opacity=opacity,
            shape=shape,
            brush=brush,
            visible=visible,
            limit=limit,
            offset=offset,
            since=since,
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
        return [_json(metadata), Image(data=png, format="png")]

    @expose(annotations=read, structured_output=False)
    def look(
        project: str,
        boxes: list[list[int]] | None = None,
        size: int = 384,
        grid: int = 0,
        since: str | None = None,
        mode: str = "color",
    ):
        """Overview plus up to four crops. Optional tick spacing in canvas pixels."""
        metadata, png = files.look(
            project, boxes=boxes or [], size=size, grid=grid, since=since, mode=mode
        )
        return [_json(metadata), Image(data=png, format="png")]

    @expose(annotations=new, structured_output=False)
    def stage_edit(
        project: str,
        candidate: str,
        base: str,
        actions: list[dict[str, Any]] | dict[str, Any],
        label: str = "Trial",
        box: list[int] | None = None,
        size: int = 384,
    ):
        """Stage actions, a file edit or 2..4 named action lists in a new project. Box only crops view."""
        metadata, png = files.stage_edit(
            project, candidate, base, actions, label=label, box=box, size=size
        )
        return with_image({**metadata, "png": png}, structured=False)

    @expose(annotations=write)
    def accept(
        project: str,
        candidate: str,
        base: str,
        choice: str | None = None,
        replace: str | None = None,
    ) -> dict[str, Any]:
        """Adopt a staged trial in one edit. Supply choice by name for multiple trials."""
        return files.accept(project, candidate, base, choice=choice, replace=replace)

    @expose(annotations=write)
    def apply(
        project: str,
        base: str,
        actions: list[dict[str, Any]] | dict[str, Any],
        label: str = "Edit",
        batch: dict[str, Any] | None = None,
        within: list[int] | None = None,
        feedback: Literal["preview", "changes", "look"] | None = None,
        box: list[int] | None = None,
    ) -> dict[str, Any]:
        """Atomic [{"op":"stroke","path":[[5,2]],"color":"red","size":8}]. update ids by ID or {"find":{"hue":"red"},"expect":1}. as → $name. within guards pixels."""
        if isinstance(actions, dict) and set(actions) != {"accept"} and not file_edit(actions):
            if any(x is not None for x in (within, batch, feedback, box)):
                raise ValueError("stage/accept does not take within, batch, feedback or box")
            if set(actions) in ({"accept", "choice"}, {"accept", "choice", "replace"}):
                if label != "Edit":
                    raise ValueError("name trials when staging choices")
                return files.accept(
                    project,
                    actions["accept"],
                    base,
                    choice=actions["choice"],
                    replace=actions.get("replace"),
                )
            if set(actions) in ({"stage", "choices"}, {"stage", "choices", "box"}) and isinstance(
                actions["choices"], dict
            ):
                metadata, png = files.stage_edit(
                    project,
                    actions["stage"],
                    base,
                    actions["choices"],
                    box=actions.get("box"),
                    label="Trial" if label == "Edit" else label,
                )
                return with_image({**metadata, "png": png})
            raise ValueError("pass an action list or see painting_reference topic trials")
        result = files.apply(
            project,
            base,
            actions,
            label=label,
            batch=batch,
            within=within,
            feedback=feedback,
            box=box,
        )
        return with_image(result)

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
        box: list[int] | None = None,
    ) -> dict[str, Any]:
        """Undo/redo. Restore a revision as new head."""
        return with_image(files.navigate(project, action, base, revision=revision, box=box))

    @expose(annotations=read)
    def preflight(
        project: str,
        format: str,
        revision: str | None = None,
        layer: str | None = None,
        policy: Literal["strict", "merge", "compact"] = "strict",
        background: str | None = None,
        proof: bool = False,
        psd_depth: Literal[8, 16] | None = None,
        speed: float | None = None,
        duration: int | None = None,
        resolution: int | None = None,
        output_size: tuple[int, int] | None = None,
    ) -> dict[str, Any]:
        """Check export support and any affected layers or lost features without writing files."""
        return files.preflight(
            project,
            format,
            revision=revision,
            layer=layer,
            policy=policy,
            background=background,
            proof=proof,
            psd_depth=psd_depth,
            speed=speed,
            duration=duration,
            resolution=resolution,
            output_size=output_size,
        )

    @expose(annotations=write)
    def export(
        project: str,
        output: str | None = None,
        revision: str | None = None,
        layer: str | None = None,
        policy: Literal["strict", "merge", "compact"] = "strict",
        background: str | None = None,
        quality: int = 95,
        overwrite: bool = False,
        bundle: bool = False,
        proof: bool = False,
        psd_depth: Literal[8, 16] | None = None,
        format: str | None = None,
        speed: float | None = None,
        duration: int | None = None,
        resolution: int | None = None,
        output_size: tuple[int, int] | None = None,
        check_only: bool = False,
    ) -> dict[str, Any]:
        """PNG/WebP/JPEG/TIFF (output_size [w,h]), PSD/ORA/MP4, .photomind copy (policy compact for v2). Omit output for auto path. check_only for preflight. Bundle: PSD + PNG + project. MP4: speed (0.25–64× elapsed) or duration (seconds, 0=all steps), resolution 0/720/1080/2160."""
        options = {
            "revision": revision,
            "layer": layer,
            "policy": policy,
            "background": background,
            "proof": proof,
            "psd_depth": psd_depth,
            "speed": speed,
            "duration": duration,
            "resolution": resolution,
            "output_size": output_size,
        }
        if check_only:
            if bundle:
                raise ValueError("check a single format, e.g. psd, before exporting a bundle")
            if output is not None and format is not None:
                raise ValueError("specify an output file or format, not both")
            kind = Path(output).suffix if output is not None else format or "png"
            return files.preflight(project, kind, **options)
        return files.export(
            project,
            output,
            format=format,
            quality=quality,
            overwrite=overwrite,
            bundle=bundle,
            **options,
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
