"""Human-friendly commands with compact JSON results for shell-equipped agents."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .files import EXPORT_FORMATS, publish


def parser():
    root = argparse.ArgumentParser(
        prog="impasto",
        description="Layered, editable painting. All commands except view and mcp return JSON.",
    )
    root.add_argument("--version", action="version", version=f"Impasto {__version__}")
    menus = root.add_subparsers(dest="command", required=True)

    def command(name, desc, *, extra=None):
        p = menus.add_parser(name, help=desc, description=desc, epilog=extra)
        if name == "new":
            p.add_argument(
                "project",
                nargs="?",
                default="未命名",
                help="title for automatic filing, or an explicit .photomind path (legacy .impasto supported)",
            )
            p.add_argument("--agent", help="client name for automatic filing, e.g. Codex or DSH")
        else:
            p.add_argument("project", help="editable .photomind or .impasto file")
        return p

    def box(p):
        p.add_argument(
            "--box",
            type=int,
            nargs=4,
            metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"),
            help="canvas pixel bounds, right and bottom exclusive",
        )

    def observation(p):
        p.add_argument("--layer", help="isolate a layer or group ID")
        p.add_argument("--revision", help="inspect a saved revision")
        p.add_argument("--without", nargs="+", help="temporarily omit operation IDs")
        p.add_argument("--only", nargs="+", help="render only these operation IDs")

    def page(p, limit=32):
        p.add_argument("--limit", type=int, default=limit)
        p.add_argument("--offset", type=int, default=0)

    def payload(p):
        group = p.add_mutually_exclusive_group()
        group.add_argument("--input", metavar="FILE", help="UTF-8 actions JSON, '-' reads stdin")
        group.add_argument("--json", metavar="JSON", help="inline JSON array or object")

    menus.add_parser(
        "reference", help="reference index for names, or look up a method or brush"
    ).add_argument(
        "topics",
        nargs="*",
        help="index for names, e.g. stroke for details, omit for full reference",
    )
    technique = menus.add_parser("technique", help="save reusable paint actions under techniques/")
    technique.add_argument("name")
    payload(technique)
    mode = technique.add_mutually_exclusive_group()
    mode.add_argument("--pack", metavar="ARTIST.TOOL.pmpack", help="publish this saved technique")
    mode.add_argument("--from-pack", metavar="PACK", help="import this named technique")
    technique.add_argument("--pack-version", help="three-part version for --pack")
    technique.add_argument("--swatches", nargs="+", help="optional #RRGGBB colors for --pack")
    guide = menus.add_parser("guide", help="show the general guide or one style or technique")
    topic = guide.add_mutually_exclusive_group()
    topic.add_argument("topic", nargs="?", help="one topic, e.g. oil")
    topic.add_argument("--list", action="store_true", help="list available guide topics")
    create = command("new", "create a transparent project and optionally draw initial actions")
    create.add_argument(
        "--watch",
        metavar="PhotoMind.exe",
        help="save blank project and arm the desktop before drawing",
    )
    create.add_argument("width", type=int, nargs="?")
    create.add_argument("height", type=int, nargs="?")
    create.add_argument("--ppi", type=int, help="print resolution in pixels per inch")
    create.add_argument(
        "--preset", help="instead of width height, e.g. 4k or a4. See reference canvas"
    )
    payload(create)
    layers = menus.add_parser(
        "import-layers", help="open layered PSD/ORA, or receive external edits at --base"
    )
    layers.add_argument("source", help="RGB PSD or OpenRaster file")
    layers.add_argument("project", help="new .photomind path, or original project with --base")
    layers.add_argument("--base", help="required revision to update an existing project")
    layers.add_argument("--preview", action="store_true", help="report changes without writing")
    layers.add_argument(
        "--blend",
        choices=("project", "file"),
        default="project",
        help="when receiving edits, preserve project blending or match the external editor",
    )
    info = command(
        "info", "show revision, layer IDs, counts and tag IDs (use --tags for full lists)"
    )
    info.add_argument(
        "--brief", action="store_true", help="revision and layer outline without loading strokes"
    )
    info.add_argument(
        "--brushes", action="store_true", help="top six brush settings in this revision"
    )
    info.add_argument("--tags", action="store_true", help="include all referenced operation IDs")
    info.add_argument(
        "--recent", type=int, default=0, help="show up to 32 recent painting revisions"
    )
    tags = command("tags", "look up operation IDs by tag, or list all tags and their members")
    tags.add_argument("name", nargs="?", help="optional exact tag name")
    history = command("history", "list recent saved revisions, including redo targets")
    history.add_argument("--limit", type=int, default=32)
    ops = command("ops", "page through candidate marks on a layer in paint order")
    ops.add_argument("--layer", help="paint layer ID, defaults to active layer")
    ops.add_argument("--batch", help="filter by batch ID")
    ops.add_argument(
        "--details",
        action="store_true",
        help="include endpoints, path length in points, selection flag and paint",
    )
    box(ops)
    page(ops)
    find = command("find", "filter editable strokes and polygons across layers, topmost first")
    box(find)
    page(find, 12)
    find.add_argument("--layers", nargs="+")
    find.add_argument(
        "--kind",
        choices=("stroke", "polygon", "shade", "gradient"),
        help="shade/gradient match start point and first color",
    )
    find.add_argument("--color", help="match original RGB, ignoring alpha")
    find.add_argument("--hue", help="match source hue across shades, e.g. red or #cc5033")
    find.add_argument("--tolerance", type=int, help="RGB difference (0) or hue degrees (15)")
    find.add_argument("--size", nargs=2, type=float, metavar=("MIN", "MAX"))
    find.add_argument("--opacity", nargs=2, type=float, metavar=("MIN", "MAX"))
    find.add_argument("--shape")
    find.add_argument("--brush")
    find.add_argument("--since", help="only new or modified paths since a revision")
    find.add_argument(
        "--visible",
        action="store_true",
        help="test omitting each candidate on this page, at most 32",
    )
    detail = command("inspect", "inspect one operation and its path")
    detail.add_argument("id")
    page(detail, 64)
    preview = command("preview", "write a PNG crop and return its reusable coordinate frame")
    preview.add_argument("output", type=Path)
    preview.add_argument("--size", type=int, help="longest output side in px, up to 4096")
    preview.add_argument("--overwrite", action="store_true")
    box(preview)
    observation(preview)
    trial = command("try-brushes", "compare brush recipes on the current canvas")
    trial.add_argument("output", type=Path)
    trial.add_argument(
        "--recipe", type=json.loads, required=True, help="try_brushes arguments as JSON"
    )
    trial.add_argument("--base")
    trial.add_argument("--overwrite", action="store_true")
    selection = command("preview-selection", "number find results and compare transform variants")
    selection.add_argument("output", type=Path)
    selection.add_argument("--query", type=json.loads, required=True, help="find arguments as JSON")
    selection.add_argument("--indices", type=int, nargs="+")
    selection.add_argument(
        "--variants", type=json.loads, default=[], help="JSON array of transforms"
    )
    selection.add_argument("--base")
    selection.add_argument("--max-side", type=int, default=384)
    selection.add_argument("--overwrite", action="store_true")
    focus = command("focus", "overview, detail, and removal preview of enclosed paths")
    focus.add_argument("output", type=Path)
    focus.add_argument("--size", type=int, default=256)
    focus.add_argument("--layers", nargs="+")
    focus.add_argument(
        "--shading", action="store_true", help="include gradients with both handles in the box"
    )
    focus.add_argument("--overwrite", action="store_true")
    focus.add_argument("--box", type=int, nargs=4, required=True)
    page(focus)
    review = command("review", "compare 2 to 6 revisions in a PNG, HEAD means current")
    review.add_argument("output", type=Path)
    review.add_argument("revisions", nargs="*", help="default: latest edits on the active branch")
    review.add_argument("--size", type=int, default=320, help="longest side per panel, up to 2048")
    review.add_argument("--overwrite", action="store_true")
    box(review)
    sample = command("sample", "read original RGBA bytes at x y [x y ...]")
    sample.add_argument("points", type=float, nargs="+", metavar="COORD")
    sample.add_argument("--frame", type=json.loads, help="JSON frame from preview")
    observation(sample)
    probe = command("probe", "test the final color after omitting each candidate at one pixel")
    probe.add_argument("x", type=float)
    probe.add_argument("y", type=float)
    probe.add_argument("--layer", help="restrict candidates to this layer")
    page(probe)
    diff = command("diff", "measure changed pixels and bounds between revisions or after omissions")
    diff.add_argument("--before", help="original revision")
    diff.add_argument("--after", help="target revision, defaults to current")
    diff.add_argument("--layer")
    diff.add_argument("--without", nargs="+", help="temporarily omit IDs in the target")
    diff.add_argument("--only", nargs="+", help="isolate IDs in both revisions")
    diff.add_argument("--translate", type=int, nargs=2, help="expected pixel movement dx dy")
    diff.add_argument(
        "--tolerance", type=int, default=0, help="ignore channel differences up to this value"
    )
    diff.add_argument(
        "--within", type=int, nargs=4, help="count changes inside and outside this rectangle"
    )
    box(diff)
    edit = command(
        "apply",
        "commit one group of actions atomically, defaults to stdin",
        extra='Use impasto reference index for action names. Input can be {"base":"REV","actions":[{"op":"stroke","path":[[1,2]]}]} or an array with --base REV.',
    )
    edit.add_argument("--preview", type=Path, help="save a thumbnail PNG with this edit")
    edit.add_argument("--look", type=Path, help="save overview with changed details")
    edit.add_argument(
        "--changes", type=Path, help="save a before/after/difference PNG with this edit"
    )
    edit.add_argument(
        "--within",
        type=int,
        nargs=4,
        metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"),
        help="reject changes to composite pixels outside this crop",
    )
    trial = command(
        "preview-edit", "try apply in memory, save a PNG and count changes outside --box"
    )
    trial.add_argument("output", type=Path)
    trial.add_argument("--size", type=int, help="longest output side in pixels")
    trial.add_argument("--overwrite", action="store_true")
    box(trial)
    look = command("look", "overview and up to four crops with coordinate ticks")
    look.add_argument("output", type=Path)
    look.add_argument("--box", dest="boxes", type=int, nargs=4, action="append", default=[])
    look.add_argument("--size", type=int, default=384)
    look.add_argument("--grid", type=int, default=0)
    look.add_argument("--since", help="compare visible pixels with this revision")
    look.add_argument("--mode", choices=("color", "gray", "values", "mirror"), default="color")
    look.add_argument("--overwrite", action="store_true")
    handoff = command("handoff", "create, review or accept an independent working copy")
    operation = handoff.add_mutually_exclusive_group(required=True)
    operation.add_argument("--issue", metavar="BRIEF.json", help="task and optional review scope")
    operation.add_argument("--inspect", metavar="WORK.photomind")
    operation.add_argument("--accept", metavar="WORK.photomind")
    handoff.add_argument("--base", help="required original revision for --issue")
    handoff.add_argument("--preview", help="optional new comparison PNG for --inspect")
    handoff.add_argument("--ticket", help="exact --inspect receipt required for --accept")
    accept = command("accept", "commit an exact staged result as one edit")
    accept.add_argument("candidate")
    accept.add_argument("--base", required=True)
    accept.add_argument("--choice", help="name from a staged set of trials")
    accept.add_argument("--replace", help="previous choice to switch out, retaining new top layers")
    stage = command("stage-edit", "save a new candidate and before/after/difference PNG")
    stage.add_argument("candidate")
    stage.add_argument("output", type=Path)
    stage.add_argument("--size", type=int, default=384)
    stage.add_argument("--overwrite", action="store_true")
    box(stage)
    for action in (edit, trial, stage):
        action.add_argument("--base", help="required revision unless included in JSON")
        action.add_argument("--label", help="history or batch name")
        payload(action)
    naming = command("name-version", "name a historical revision without adding a painting step")
    naming.add_argument("revision")
    naming.add_argument("name", help="display name, or an empty string to remove it")
    naming.add_argument("--base", required=True)
    for name in ("undo", "redo", "restore"):
        nav = command(name, f"{name} the saved project using an expected head revision")
        nav.add_argument("--base", required=True)
        if name == "restore":
            nav.add_argument("revision", help="historical ID to restore as a new edit")
    for name in ("preflight", "export"):
        out = command(
            name,
            "check format compatibility"
            if name == "preflight"
            else "write a project copy, image, layered PSD/ORA, or MP4 painting time-lapse",
        )
        if name == "preflight":
            out.add_argument("format", choices=sorted(EXPORT_FORMATS))
        else:
            out.add_argument("output", nargs="?", help="explicit output path or bundle folder")
            out.add_argument(
                "--format",
                choices=EXPORT_FORMATS,
                help="omit output to use the PhotoMind export location (default: png)",
            )
            out.add_argument(
                "--bundle",
                action="store_true",
                help="output a new folder with PSD, PNG and project",
            )
            out.add_argument("--overwrite", action="store_true")
            out.add_argument("--quality", type=int, default=95, help="JPEG quality")
        timing = out.add_mutually_exclusive_group()
        timing.add_argument(
            "--duration",
            type=int,
            help="MP4 seconds, default elapsed drawing time (fallback 30). 0 = one frame per step",
        )
        timing.add_argument(
            "--speed",
            type=float,
            help="MP4 multiplier (0.25–64) for evenly spaced strokes over the drawing time",
        )
        out.add_argument(
            "--resolution",
            type=int,
            choices=(0, 720, 1080, 2160),
            help="MP4 resolution, default 1080. 0 = original up to 4K",
        )
        out.add_argument(
            "--output-size",
            type=int,
            nargs=2,
            metavar=("WIDTH", "HEIGHT"),
            help="size in pixels for PNG, JPEG, WebP or TIFF, without resizing the project",
        )
        out.add_argument(
            "--proof",
            action="store_true",
            help=argparse.SUPPRESS,
        )
        out.add_argument(
            "--psd-depth",
            type=int,
            choices=(8, 16),
            help="linear RGB (16, default) or sRGB (8)",
        )
        out.add_argument("--revision")
        out.add_argument("--layer")
        out.add_argument(
            "--policy",
            choices=["strict", "merge", "compact"],
            default="strict",
            help="strict by default. merge for layered exports. compact for a v2 .photomind copy",
        )
        out.add_argument("--background", help="matte for transparent JPEG or MP4")
    view = command("view", "watch saved edits in a local read-only studio until Ctrl+C")
    view.add_argument("--no-browser", dest="open_browser", action="store_false")
    view.add_argument("--port", type=int, default=0)
    view.add_argument("--max-side", type=int, default=2048)
    mcp = menus.add_parser("mcp", help="serve local tools over stdio (install the mcp extra)")
    mcp.add_argument("--full", action="store_true", help="also expose specialist MCP tools")
    mcp.add_argument(
        "--root", required=True, type=Path, help="project directory, no network listener"
    )
    return root


def _read_actions(args, *, technique=False):
    filename, raw = args.pop("input"), args.pop("json")
    if raw is None:
        if filename == "-" or filename is None:
            if sys.stdin.isatty():
                raise ValueError("pipe an action array or pass --input FILE or --json JSON")
            raw = sys.stdin.buffer.read()
        else:
            raw = Path(filename).read_bytes()
    if technique:
        # A tool can also be defined by composition or by capturing a mark.
        # Use the same validation as MCP and the SDK, before any field is lost.
        from ._pack_manifest import unique

        return json.loads(raw, object_pairs_hook=unique)
    data = json.loads(raw)
    if isinstance(data, list):
        return {"actions": data}
    if not isinstance(data, dict) or "actions" not in data:
        raise ValueError("expected an actions array or an object with actions")
    return data


def _check_feedback_output(output, overwrite=False):
    # publish still enforces exclusive creation if another writer wins the race.
    if not overwrite and (output.exists() or output.is_symlink()):
        raise FileExistsError(output)
    if overwrite and output.is_dir():
        raise IsADirectoryError(output)
    if not output.parent.is_dir():
        raise FileNotFoundError(output.parent)


def invoke(command, args):
    if command == "guide":
        from .guide import guide_topics, painting_guide

        if args.get("list"):
            return {"topics": guide_topics()}
        return {"painting_guide": painting_guide(args.get("topic"))}
    if command == "mcp":
        from .mcp_server import serve

        serve(args["root"], full=args["full"])
        return None
    if command == "reference":
        from .catalog import reference

        return reference(*args["topics"])
    from .bridge import Workspace, _optional_feedback

    ws = Workspace(source="CLI")
    if command == "handoff":
        from . import review

        source = ws.path(args["project"])
        if args["issue"] and args["base"] and not (args["ticket"] or args["preview"]):
            from ._pack_manifest import unique

            request = json.loads(Path(args["issue"]).read_bytes(), object_pairs_hook=unique)
            return review.issue(source, args["base"], **request)
        if args["inspect"] and not (args["base"] or args["ticket"]):
            return review.inspect(source, args["inspect"], preview=args["preview"])
        if args["accept"] and args["ticket"] and not (args["base"] or args["preview"]):
            return review.accept(source, args["accept"], args["ticket"])
        raise ValueError("use --issue with --base, --inspect [--preview] or --accept with --ticket")
    if command == "import-layers":
        return ws.import_layers(**args)
    if command == "technique":
        if args.get("swatches") and not args.get("pack"):
            raise ValueError("--swatches requires --pack")
        if args.get("pack") or args.get("from_pack"):
            if args.get("input") is not None or args.get("json") is not None:
                raise ValueError("pack a saved technique or import it without inline actions")
            if args.get("pack"):
                return ws.techniques.pack(
                    args["pack"],
                    args["name"],
                    version=args.get("pack_version") or "1.0.0",
                    swatches=args.get("swatches"),
                )
            if args.get("pack_version") is None:
                return ws.techniques.install_from_pack(args["from_pack"], args["name"])
        if args.get("pack_version") is not None:
            raise ValueError("--pack-version requires --pack")
        return ws.create(
            f"techniques/{args['name']}.json", actions=_read_actions(args, technique=True)
        )
    if command == "view":
        from .viewer import Viewer

        with Viewer.watch(ws.path(args.pop("project")), **args) as viewer:
            print(viewer.url, flush=True)
            viewer.wait()
        return None
    if command == "new":
        app = args.pop("watch", None)
        if args["project"].isdecimal() and args["width"] is not None and args["height"] is None:
            args.update(project="未命名", width=int(args["project"]), height=args["width"])
        if args["input"] is not None or args["json"] is not None:
            data = _read_actions(args)
            if data.keys() != {"actions"}:
                raise ValueError("new accepts only an actions array")
            args.update(data)
        else:
            del args["input"], args["json"]
        if app is not None:
            from . import live

            if "actions" in args or args["project"].endswith(".json"):
                raise ValueError("--watch requires a blank canvas. Draw after watch=ready.")

            def create_blank():
                result = ws.create(**args)
                result.setdefault("project", str(Path(args["project"]).resolve()))
                return result

            return live.start_project(create_blank, app)
        return ws.create(**args)
    if command in ("apply", "preview-edit", "stage-edit"):
        data = _read_actions(args)
        if data.keys() - {"base", "label", "batch", "actions"}:
            raise ValueError("apply accepts only base, label, batch and actions")
        for field in ("label", "base"):
            existing = args.pop(field)
            if existing is not None:
                if data.get(field, existing) != existing:
                    raise ValueError(f"ambiguous {field} in JSON and flag")
                data[field] = existing
        if "base" not in data:
            raise ValueError("provide --base REV or include base in the request")
        if command == "apply":
            options = {key: args.pop(key, None) for key in ("preview", "changes", "look")}
            outputs = [(key, path) for key, path in options.items() if path is not None]
            if not outputs:
                return ws.apply(**args, **data)
            if len(outputs) > 1:
                raise ValueError("choose one of --preview, --changes, --look")
            feedback, destination = outputs[0]
            output = ws.path(destination, {"png"})
            _check_feedback_output(output)
            result = ws.apply(**args, **data, feedback=feedback)
            image = result.pop("image", None)
            if image is not None:
                with _optional_feedback(result):
                    publish(output, lambda f: image.save(f, "PNG"), False)
                    result["output"] = str(output)
            return result
        args.update(data)
    if command in (
        "preview",
        "preview-edit",
        "stage-edit",
        "look",
        "review",
        "focus",
        "preview-selection",
        "try-brushes",
    ):
        if command == "review" and not args["revisions"]:
            args["revisions"] = None
        output = ws.path(args.pop("output"), {"png"})
        overwrite = args.pop("overwrite")
        make = {
            "preview": ws.preview,
            "preview-edit": ws.preview_edit,
            "stage-edit": ws.stage_edit,
            "look": ws.look,
            "review": ws.review,
            "focus": ws.focus,
            "preview-selection": ws.preview_selection,
            "try-brushes": ws.try_brushes,
        }[command]
        staged = command == "stage-edit"
        if staged:
            _check_feedback_output(output, overwrite)
        meta, png = make(**args)
        if staged and png is None:
            return meta
        with _optional_feedback(meta if staged else None):
            publish(output, lambda stream: stream.write(png), overwrite)
            meta["output"] = str(output)
        return meta
    if command == "sample":
        coords = args["points"]
        if len(coords) % 2:
            raise ValueError("supply coordinates in x y pairs")
        args["points"] = list(zip(coords[::2], coords[1::2], strict=True))
    if command in ("undo", "redo", "restore"):
        return ws.navigate(action=command, **args)
    methods = {
        "accept": ws.accept,
        "info": ws.info,
        "tags": ws.tags,
        "ops": ws.operations,
        "find": ws.find,
        "inspect": ws.inspect,
        "history": ws.history,
        "name-version": ws.name_version,
        "sample": ws.sample,
        "diff": ws.changes,
        "probe": ws.probe,
        "preflight": ws.preflight,
        "export": ws.export,
    }
    return methods[command](**args)


def _emit(result, stream):
    # Stable UTF-8 on redirected Windows pipes, including layer names and history.
    text = json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8")
    print(text, file=stream, flush=True)


def main(argv=None):
    args = vars(parser().parse_args(argv))
    try:
        output = invoke(args.pop("command"), args)
        if output is not None:
            _emit(output, sys.stdout)
        return 0
    except KeyboardInterrupt:
        return 130
    except Exception as exc:  # noqa: BLE001 - serialize SDK and IO failures at the CLI boundary
        from . import ConflictError, ExportError

        error = {"error": type(exc).__name__, "message": str(exc)}
        if isinstance(exc, ExportError):
            error["report"] = exc.report
        _emit(error, sys.stderr)
        return 3 if isinstance(exc, ConflictError) else 1
