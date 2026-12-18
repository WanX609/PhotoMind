"""The same action registry and portable tools used by the CLI, exposed on demand."""

from __future__ import annotations

from contextlib import nullcontext
from dataclasses import asdict
from pathlib import Path

from impasto import TechniqueBook
from impasto.bridge import ACTIONS, PORTABLE, _execute
from impasto.brush import preset_names
from impasto.files import publish

# File selection stays in the Windows host. Neither discovery nor importing executes a tool.
LIBRARY = frozenset(
    (
        "listRecipes",
        "readRecipe",
        "saveRecipe",
        "importTool",
        "exportTool",
        "toolCatalog",
        "prepareTool",
    )
)
OBSERVATIONS = ("sample", "palette", "probe", "find", "history", "summary", "try_brushes")


def book_for(workspace, session, scope=None):
    if scope not in (None, "workspace", "project"):
        raise ValueError("未知的工具位置")
    folder = session.path.parent if session and session.path else None
    if scope == "project" and folder is None:
        raise ValueError("请先保存工程")
    return TechniqueBook(workspace if scope == "workspace" or folder is None else folder)


def library(workspace, session, cmd, body, path):
    scope = body.get("scope")
    if cmd == "toolCatalog":
        project = session.path.parent if session and session.path else None
        scopes = ["project", "workspace"] if project and project != workspace else ["workspace"]
        records = []
        ignored = []
        for origin in scopes:
            try:
                book = book_for(workspace, session, origin)
                records.extend(
                    {"scope": origin, "name": item["name"], "description": item["description"]}
                    for item in sorted(book.entries(), key=lambda x: x["name"].casefold())
                )
            except (OSError, ValueError):
                ignored.append(origin)
        return {
            "saved": records,
            "ignored": ignored,
            "workspace": str(workspace),
            "project": str(project) if project and project != workspace else None,
            "actions": sorted(ACTIONS - {"use"}),
            "portable": sorted(PORTABLE),
            "observe": OBSERVATIONS,
            "brushes": sorted(preset_names()),
        }
    if cmd == "prepareTool":
        return TechniqueBook.prepare(
            body["actions"], defaults=body.get("defaults"), description=body.get("description", "")
        )
    if cmd == "importTool":
        source = Path(path)
        if source.suffix.lower() != ".json":
            raise ValueError("请选择 JSON 绘画工具")
        return {"name": source.stem, **TechniqueBook.read_file(source)}
    book = book_for(workspace, session, scope)
    if cmd == "listRecipes":
        return {
            "list": book.catalog(
                body.get("query", ""), limit=body.get("limit", 32), offset=body.get("offset", 0)
            ),
            "root": str(book.root),
        }
    if cmd == "readRecipe":
        return book.describe(body["name"], source=True)
    if cmd == "exportTool":
        target = Path(path)
        if target.suffix.lower() != ".json":
            raise ValueError("工具扩展名应为 .json")
        data = book.dump(body["name"], revision=body["revision"])
        publish(target, lambda out: out.write(data), overwrite=False)
        return {"name": target.name}
    if cmd == "saveRecipe":
        return book.save(
            body["name"],
            body["actions"],
            description=body.get("description", ""),
            defaults=body.get("defaults"),
        )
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


def paint_tool(draft, body, book):
    """Run a single built-in or a portable tool on a disposable draft."""
    if "action" in body:
        step = body["action"]
        if (
            not isinstance(step, dict)
            or step.get("op") not in ACTIONS - {"use"}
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
            return len(
                book.use(draft, recipe["name"], recipe.get("params"), revision=recipe["revision"])
            )
        if "spec" in body:
            spec = body["spec"]
            if not isinstance(spec, dict) or spec.keys() - {"actions", "defaults", "description"}:
                raise ValueError("请检查工具格式")
            actions = book.resolve(
                spec.get("actions"), defaults=spec.get("defaults"), params=body.get("params")
            )
        else:
            actions = [step]
        ids = []
        _execute(draft, actions, None, draft.version, capture=ids)
        return len(ids)
