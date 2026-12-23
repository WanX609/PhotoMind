"""The same action registry and portable tools used by the CLI, exposed on demand."""

from __future__ import annotations

import hashlib
from contextlib import nullcontext
from dataclasses import asdict
from pathlib import Path

from impasto import TechniqueBook
from impasto.bridge import ACTIONS, PORTABLE, _execute
from impasto.brush import preset_names
from impasto.files import publish
from impasto.techniques import pen_controls

# File selection stays in the Windows host. Neither discovery nor importing executes a tool.
LIBRARY = frozenset(
    (
        "readRecipe",
        "saveRecipe",
        "importTool",
        "exportTool",
        "toolCatalog",
        "prepareTool",
        "shareTools",
        "validateAgentData",
    )
)
OBSERVATIONS = ("sample", "palette", "probe", "find", "history", "summary", "try_brushes")


def agent_key(session):
    """A document and its location share a single identity for threads and recipes."""
    if not session or not session.path:
        raise ValueError("请先保存工程")
    path = str(session.path)
    if session.path.drive:
        path = path.upper()
    identity = path + "\0" + session.doc._doc_id
    return hashlib.sha256(identity.encode("utf8")).hexdigest()[:24].upper()


def agent_folder(workspace, session):
    root = workspace / "Agent" / agent_key(session)
    if root.resolve() != root:
        raise ValueError("Agent 工具目录不可使用链接")
    return root


def book_for(workspace, session, scope=None):
    if scope == "agent":
        return TechniqueBook(agent_folder(workspace, session))
    if scope not in (None, "workspace", "project"):
        raise ValueError("未知的工具位置")
    folder = session.path.parent if session and session.path else None
    if scope == "project" and folder is None:
        raise ValueError("请先保存工程")
    if scope == "workspace" or folder is None:
        # Shared techniques keep their original home when the artist changes
        # the projects root. Don't recreate this folder on every engine launch.
        if not workspace.is_dir():
            workspace.mkdir(parents=True, exist_ok=True)
        folder = workspace
    return TechniqueBook(folder)


def library(workspace, session, cmd, body, path):
    scope = body.get("scope")
    if cmd == "validateAgentData":
        # Validate the exact serialized snapshot that another Agent will read.
        # No document, workspace write, view activation or tool execution.
        from impasto.tool_packs import decode

        decode(body["data"].encode("utf8"))
        return {}
    if cmd == "shareTools":
        from impasto.tool_packs import tool_snapshot

        name, data = tool_snapshot(body["id"], body["version"], body["name"], body["tools"])
        folder = agent_folder(workspace, session)
        folder.mkdir(exist_ok=True, parents=True)
        target = folder / name
        try:
            publish(target, lambda out: out.write(data), overwrite=False)
        except FileExistsError:
            # Repeated handoff is idempotent. Don't follow a substituted link,
            # read unbounded data or replace a file edited by the recipient.
            if target.resolve() != target or not target.is_file() or target.stat().st_nlink != 1:
                raise
            with target.open("rb") as stream:
                if stream.read(len(data) + 1) != data:
                    raise
        return {"pack": name, "tools": list(body["tools"])}
    if cmd == "toolCatalog" and "pack" in body:
        # Only an explicit click may inspect an uninstalled, data-only pack.
        book = book_for(workspace, session, scope)
        return {"tools": book.inspect_pack(body["pack"], details=True)["tools"]}
    if cmd == "toolCatalog":
        project = session.path.parent if session and session.path else None
        scopes = ["project", "workspace"] if project and project != workspace else ["workspace"]
        records = []
        packs = []
        ignored = []
        agent = None
        if project:
            try:
                agent = agent_folder(workspace, session)
                if agent.is_dir():
                    scopes.append("agent")
            except (OSError, ValueError, RuntimeError):
                ignored.append("agent")
        for origin in scopes:
            try:
                book = book_for(workspace, session, origin)
                records.extend(
                    {"scope": origin, "name": item["name"], "description": item["description"]}
                    for item in sorted(book.entries(), key=lambda x: x["name"].casefold())
                )
                packs.extend({"scope": origin, "pack": p} for p in book.pack_files())
            except (OSError, ValueError):
                ignored.append(origin)
        return {
            "saved": records,
            "packs": packs,
            "ignored": ignored,
            "workspace": str(workspace),
            "agent": str(agent) if agent else None,
            "project": str(project) if project and project != workspace else None,
            "actions": sorted(ACTIONS - {"use"}),
            "portable": sorted(PORTABLE),
            "observe": OBSERVATIONS,
            "brushes": sorted(preset_names()),
        }
    if cmd in {"prepareTool", "saveRecipe"}:
        fields = {
            k: body[k]
            for k in ("actions", "defaults", "description", "controls", "example")
            if k in body
        }
        if cmd == "prepareTool":
            return TechniqueBook.prepare(**fields)
    if cmd == "importTool":
        source = Path(path)
        if source.suffix.lower() != ".json":
            raise ValueError("请选择 JSON 绘画工具")
        return {"name": source.stem, **TechniqueBook.read_file(source)}
    if cmd == "saveRecipe" and scope == "agent":
        agent_folder(workspace, session).mkdir(exist_ok=True, parents=True)
    book = book_for(workspace, session, scope)
    if cmd == "readRecipe":
        return book.interface(body["name"], pack=body.get("pack"), source=True)
    if cmd == "exportTool":
        target = Path(path)
        if target.suffix.lower() != ".json":
            raise ValueError("工具扩展名应为 .json")
        data = book.dump(body["name"], revision=body["revision"], pack=body.get("pack"))
        publish(target, lambda out: out.write(data), overwrite=False)
        return {"name": target.name}
    if cmd == "saveRecipe":
        return book.save(body["name"], **fields)
    raise ValueError("无法识别的工具操作")


def tool_targets(doc, op):
    """Collect only eligible choices on demand, never on the per-stroke path."""
    if op not in ("transform_layer", "tune"):
        raise ValueError("未知的目标类型")
    options = []
    for layer in reversed(doc.layers()):
        if layer["group"]:
            continue
        try:
            node = doc._node(layer["id"], write=True)
        except PermissionError:
            continue
        if op == "transform_layer":
            if node.count and all(
                step.kind in ("polygon", "gradient", "shade", "raster") or step.brush
                for block in node.blocks
                for step in block
            ):
                options.append([node.id, node.name])
        elif node.adjustment:
            options.append([node.id, node.name, node.adjustment[0]])
        else:
            index = 0
            for block in node.blocks:
                for step in block:
                    if step.kind == "filter":
                        index += 1
                        options.append([step.id, f"{node.name} · {index}", step.args[0]])
    return {"options": options}


def inspect_tool(doc, body):
    op = body["op"]
    if op not in OBSERVATIONS:
        raise ValueError("未知的观察工具")
    options = body.get("params", {})
    if op == "find":
        matches = doc.find(**(options | {"limit": 12}))
        packet = {"value": asdict(matches)}
        if matches.ids and options.get("kind") not in ("gradient", "shade"):
            packet["image"] = doc.preview_selection(matches, box=options.get("box"), max_side=278)
        return packet
    if op == "try_brushes":
        return {"image": doc.try_brushes(**(options | {"max_side": 190}))}
    elif op == "probe":
        result = doc.probe(**(options | {"limit": 8}))
    elif op == "history":
        result = doc.history(32)
    else:
        result = getattr(doc, op)(**options)
    return {"value": result}


def draw_pen(doc, layer, args):
    """Replay a selected tool's frozen data, even if its file has since moved."""
    spec, params = args["spec"], args["params"]
    steps = TechniqueBook.resolve(**spec, params=params)
    if not pen_controls(spec["actions"]):
        raise ValueError("此工具需要在工具库中试画")
    for step in steps:
        step["layer"] = layer
        step["opacity"] = args["opacity"] * (step.get("opacity", 1) if len(steps) > 1 else 1)
        if step["op"] in ("impasto", "broken_stroke", "relief_stroke"):
            step["path"] = [point[:2] for point in step["path"]]
        if step["op"] != "stroke" and len(steps[0]["path"]) < 2:
            raise ValueError("请拖动笔尖画出路径")
    marks = []
    _execute(doc, steps, None, doc.version, capture=marks)
    if not marks:
        raise ValueError("这条路径太短，请画长一点")
    return len(marks)


def paint_tool(draft, body, book):
    """Run a single built-in or a portable tool on a disposable draft."""
    if "action" in body:
        step = body["action"]
        if (
            not isinstance(step, dict)
            or step.get("op") not in ACTIONS - {"use", "resize"}
            or {"brush_file", "frame", "as"} & step.keys()
        ):
            raise ValueError("不支持此工具操作")
        portable = step["op"] in PORTABLE
    else:
        portable = True
    if portable and body.get("layer") is not None:
        draft.activate(body["layer"])
    clip = body.get("selection") if portable else None
    with draft.selection(clip) if clip else nullcontext():
        if "recipe" in body:
            recipe = body["recipe"]
            if recipe.get("op", "use") != "use" or not recipe.get("revision"):
                raise ValueError("请检查工具格式")
            return len(
                book.use(
                    draft,
                    recipe["name"],
                    recipe.get("params"),
                    revision=recipe["revision"],
                    pack=recipe.get("pack"),
                )
            )
        if "spec" in body:
            spec = body["spec"]
            if not isinstance(spec, dict) or spec.keys() - {
                "actions",
                "defaults",
                "description",
                "controls",
                "example",
            }:
                raise ValueError("请检查工具格式")
            actions = book.resolve(**spec, params=body.get("params"))
        else:
            actions = [step]
        ids = []
        _execute(draft, actions, None, draft.version, capture=ids)
        return len(ids)
