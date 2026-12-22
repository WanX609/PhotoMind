"""Build a portable PhotoMind extension. No SDK, desktop or network needed for views."""

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

# Checkouts can build data and view packages with the standard library alone.
# Use the contract from this checkout even when no SDK is installed.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))
try:
    from impasto._pack_manifest import LIMIT, require_tool_host, validate_data
    from impasto._pack_manifest import unique as _unique
finally:
    sys.path.pop(0)


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


def _manifest(source):
    manifest = json.loads((source / "manifest.json").read_text("utf8"), object_pairs_hook=_unique)
    return validate_manifest(manifest)


def validate_manifest(manifest):
    validate_data(manifest, desktop=True)
    # $schema is an editor hint, never a URL to fetch during installation.
    manifest.pop("$schema", None)
    schema = json.loads(
        (Path(__file__).resolve().parents[1] / "plugins/manifest.schema.json").read_bytes()
    )
    required = set(schema["required"])
    unknown = set(manifest) - schema["properties"].keys()
    if required - manifest.keys() or unknown:
        raise ValueError(f"missing fields {required - manifest.keys()}, unknown fields {unknown}")
    if "languages" in manifest:
        tags = manifest["languages"]
        rule = schema["properties"]["languages"]
        if (
            not manifest["id"].startswith("photomind.")
            or not isinstance(tags, list)
            or not 1 <= len(tags) <= rule["maxItems"]
            or not all(
                isinstance(t, str) and re.fullmatch(rule["items"]["pattern"], t) for t in tags
            )
            or len(set(tags)) != len(tags)
            or manifest.keys() - required - {"languages", "minHost"}
        ):
            raise ValueError(
                "language packs must be data-only publisher packages with unique locales"
            )
    if "view" in manifest or "permissions" in manifest:
        view, grants = manifest.get("view"), manifest.get("permissions")
        slots = json.loads(
            (Path(__file__).resolve().parents[1] / "plugins/slots.json").read_bytes()
        )
        if not isinstance(view, str) or view not in slots or not isinstance(grants, list):
            raise ValueError("a view needs a supported slot and a permissions list")
        rule = slots[view]
        required = rule["required"]
        allowed = {required, *rule.get("optional", [])}
        if manifest["id"].startswith("photomind."):
            allowed.update(rule.get("publisher", []))
        if (
            not all(isinstance(g, str) and g in allowed for g in grants)
            or required not in grants
            or len(set(grants)) != len(grants)
        ):
            raise ValueError("unexpected or missing permission for view")
    return manifest


def check_messages(table, name):
    """Apply the desktop's plain-text contract to built-in and extension catalogs."""
    if not isinstance(table, dict) or not 1 <= len(table) <= 4096:
        raise ValueError("expected a non-empty message catalog")
    for key, value in table.items():
        for text in (key, value):
            if (
                not isinstance(text, str)
                or not text.strip()
                or len(text.encode("utf-16-le")) > 4096
                or re.search(
                    r'[{}<>&"|\x00-\x1f\x7f-\x9f\u061c\u200e\u200f\u2028-\u202e\u2066-\u2069]',
                    re.sub(r"\{[0-9]\}", "", text),
                )
            ):
                raise ValueError(f"invalid message text for {key!r} in {name}")
        if sorted(re.findall(r"\{[0-9]\}", key)) != sorted(re.findall(r"\{[0-9]\}", value)):
            raise ValueError(f"placeholder mismatch for {key!r} in {name}")
    return table


def build(source):
    manifest = _manifest(source)
    package = {"manifest": manifest}
    if manifest.get("view"):
        worker = (source / "worker.js").read_text("utf8")
        if not worker.strip() or len(worker.encode("utf8")) > 96 * 1024:
            raise ValueError("provide a worker of up to 96 KiB")
        package["worker"] = worker
    tools = sorted((source / "techniques").glob("*.json"))
    if "languages" in manifest:
        tags = manifest["languages"]
        files = {p.stem: p for p in (source / "languages").glob("*.json")}
        if tools or (source / "worker.js").exists() or set(tags) != set(files):
            raise ValueError(
                "provide exactly one JSON catalog per declared locale and no executable content"
            )
        package["translations"] = {
            tag: check_messages(
                json.loads(files[tag].read_text("utf8"), object_pairs_hook=_unique), tag
            )
            for tag in tags
        }
    if not tools and not any(
        manifest.get(k) for k in ("view", "commands", "canvases", "swatches", "languages")
    ):
        raise ValueError("empty plugin")
    if tools:
        if (
            len(tools) > 12
            or len({p.stem.casefold() for p in tools}) != len(tools)
            or any(not re.fullmatch(r"[\w-]{1,64}", p.stem) for p in tools)
        ):
            raise ValueError("expected up to 12 uniquely named techniques")
        from impasto import TechniqueBook

        package["techniques"] = {path.stem: TechniqueBook.read_file(path) for path in tools}
        require_tool_host(manifest, package["techniques"])
    raw = encode({"package": package}) + b"\n"
    if len(raw) > LIMIT:
        raise ValueError("package exceeds 256 KiB")
    return raw


def init_source(source, key, template):
    """Create a self-contained starter without touching an existing directory."""
    sdk = Path(__file__).resolve().parents[1] / "plugins"
    manifest = {
        "api": 2,
        "id": key,
        "version": "1.0.0",
        "name": key[:44],
        "description": "My PhotoMind plugin",
    }
    validate_data(manifest)
    manifest = {"$schema": "./manifest.schema.json", **manifest}
    if template == "data":
        manifest.update(
            swatches=["#183D48", "#C7D1C9", "#F3C693"],
            canvases=[{"name": "Landscape", "width": 1800, "height": 1200}],
        )
    else:
        samples = {
            "live.status": "live-count",
            "editor.status": "print-size",
            "editor.panel": "project-info",
        }
        sample = sdk / samples[template]
        info = _manifest(sample)
        manifest.update(view=info["view"], permissions=info["permissions"])
        worker = (
            (sample / "worker.js").read_text("utf8").replace("import('../api')", "import('./api')")
        )
    source.mkdir(parents=True, exist_ok=False)
    for name in ("manifest.schema.json", "api.d.ts"):
        shutil.copyfile(sdk / name, source / name)
    shutil.copyfile(sdk / "LICENSE", source / "PhotoMind-SDK-LICENSE")
    if template != "data":
        (source / "worker.js").write_text(worker, encoding="utf8", newline="\n")
    (source / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf8", newline="\n"
    )


def inspect_source(raw):
    """Machine-readable build report. No code execution, template text or paths."""
    package = json.loads(raw)["package"]
    manifest = package["manifest"]
    shareable = ["techniques"] if package.get("techniques") else []
    shareable.extend(k for k in ("swatches", "canvases") if manifest.get(k))
    return {
        "id": manifest["id"],
        "version": manifest["version"],
        "api": manifest["api"],
        "bytes": len(raw),
        "minHost": manifest.get("minHost"),
        "view": manifest.get("view"),
        "permissions": manifest.get("permissions", []),
        "languages": manifest.get("languages", []),
        "techniques": list(package.get("techniques", {})),
        "swatches": len(manifest.get("swatches", [])),
        "canvases": len(manifest.get("canvases", [])),
        "commands": len(manifest.get("commands", [])),
        "headless": not (manifest.get("view") or manifest["id"].startswith("photomind.")),
        "shareableTechniques": bool(package.get("techniques")),
        "agentData": shareable,
    }


def read_release(path):
    """Read a bounded reference for comparison only. This never verifies signatures."""
    with path.open("rb") as stream:
        data = stream.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError("package exceeds 256 KiB")
    envelope = json.loads(data, object_pairs_hook=_unique)
    if (
        not isinstance(envelope, dict)
        or envelope.keys() - {"package", "signature"}
        or not isinstance(envelope.get("package"), dict)
    ):
        raise ValueError("expected a PhotoMind API 2 package")
    return envelope["package"]


def _revisions(package):
    tools = package.get("techniques", {})
    if not isinstance(tools, dict):
        raise TypeError("expected a dictionary of techniques")
    if not tools:
        return {}
    from impasto.techniques import _revision_bytes

    return {name: _revision_bytes(spec) for name, spec in tools.items()}


def _source_content(package):
    # The first tool is the Agent's suggested call. Preserve its position and
    # compare all pinned bytes, independently of the outer JSON formatting.
    revisions = _revisions(package)
    metadata = dict(package)
    if "techniques" in metadata:
        metadata["techniques"] = list(revisions)
    return json.dumps(metadata, sort_keys=True, allow_nan=False), revisions


def compare_release(raw, previous):
    """Predict same-source changes without running either plugin or disclosing its content."""
    old = read_release(previous)
    before = validate_manifest(old.get("manifest"))
    new = json.loads(raw)["package"]
    after = new["manifest"]
    if after["id"] != before["id"]:
        raise ValueError("different plugin id")
    if tuple(map(int, after["version"].split("."))) <= tuple(
        map(int, before["version"].split("."))
    ):
        raise ValueError("increase the plugin version before publishing an update")
    old_tools, new_tools = _revisions(old), _revisions(new)
    more = sorted(set(after.get("permissions", ())) - set(before.get("permissions", ())))
    locales = sorted(set(after.get("languages", ())) - set(before.get("languages", ())))
    return {
        "fromVersion": before["version"],
        "previousMinHost": before.get("minHost"),
        "previousView": before.get("view"),
        "addedPermissions": more,
        "removedPermissions": sorted(
            set(before.get("permissions", ())) - set(after.get("permissions", ()))
        ),
        "addedLanguages": locales,
        "removedLanguages": sorted(
            set(before.get("languages", ())) - set(after.get("languages", ()))
        ),
        "requiresReenable": bool(more or locales or before.get("view") != after.get("view")),
        "firstTechniqueChanged": next(iter(old_tools), None) != next(iter(new_tools), None),
        "addedTechniques": sorted(new_tools.keys() - old_tools.keys()),
        "removedTechniques": sorted(old_tools.keys() - new_tools.keys()),
        "changedTechniques": sorted(
            name
            for name in old_tools.keys() & new_tools.keys()
            if old_tools[name] != new_tools[name]
        ),
    }


def companion(raw, *, agent_data=False):
    """Create a portable snapshot without running the plugin or exporting prompts."""
    from impasto.tool_packs import tool_snapshot

    package = json.loads(raw)["package"]
    manifest = package["manifest"]
    tools = package.get("techniques", {})
    presets = {
        key: manifest[key] for key in ("swatches", "canvases") if agent_data and manifest.get(key)
    }
    if not tools and not presets:
        raise ValueError(
            "no techniques, swatches or canvases to share"
            if agent_data
            else "no techniques to share"
        )
    return tool_snapshot(manifest["id"], manifest["version"], manifest["name"], tools, **presets)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="plugin directory with manifest.json")
    parser.add_argument("output", type=Path, nargs="?", help="destination .pmpack")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--init", metavar="ID", help="create a new source folder, e.g. --init atelier.ink"
    )
    parser.add_argument(
        "--template",
        choices=["data", "live.status", "editor.status", "editor.panel"],
        help="starter for --init",
    )
    mode.add_argument(
        "--inspect", action="store_true", help="validate and print JSON, no output file"
    )
    parser.add_argument(
        "--against",
        type=Path,
        metavar="PREVIOUS.pmpack",
        help="with --inspect, compare a new version against a previous API 2 package",
    )
    mode.add_argument(
        "--check", action="store_true", help="check source parity, ignoring signature"
    )
    mode.add_argument(
        "--tools-only",
        action="store_true",
        help="export only techniques, preserving their revisions",
    )
    mode.add_argument(
        "--agent-data",
        action="store_true",
        help="export techniques, swatches and canvas presets without prompts or scripts",
    )
    args = parser.parse_args()
    if args.against and not args.inspect:
        parser.error("--against requires --inspect")
    if args.template and args.init is None:
        parser.error("--template requires --init")
    if args.init is not None or args.inspect:
        if args.output:
            parser.error("omit the output file for --init or --inspect")
    elif not args.output or args.output.suffix != ".pmpack":
        parser.error("output must be a .pmpack file")
    try:
        if args.init is not None:
            init_source(args.source, args.init, args.template or "data")
            print(args.source)
            return
        raw = build(args.source)
        if args.tools_only or args.agent_data:
            from impasto.files import publish

            _, snapshot = companion(raw, agent_data=args.agent_data)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            publish(args.output, lambda out: out.write(snapshot), overwrite=False)
            print(args.output)
            return
        if args.inspect:
            report = inspect_source(raw)
            if args.against:
                report["update"] = compare_release(raw, args.against)
            print(json.dumps(report, sort_keys=True))
            return
        if args.check:
            packaged = read_release(args.output)
            if _source_content(packaged) != _source_content(json.loads(raw)["package"]):
                parser.error("package differs from source")
    except (OSError, ValueError, TypeError, RecursionError) as error:
        parser.error(str(error))
    if not args.check:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(raw)
    print(args.output)


if __name__ == "__main__":
    main()
