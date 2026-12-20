"""Build a portable PhotoMind extension. No SDK, desktop or network needed for views."""

import argparse
import json
import re
from pathlib import Path

LIMIT = 256 * 1024


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate field in manifest or package")
    return result


def _manifest(source):
    manifest = json.loads((source / "manifest.json").read_text("utf8"), object_pairs_hook=_unique)
    if (
        not isinstance(manifest, dict)
        or type(manifest.get("api")) is not int
        or manifest["api"] != 2
    ):
        raise ValueError("expected a PhotoMind API 2 manifest")
    # $schema is an editor hint, never a URL to fetch during installation.
    manifest.pop("$schema", None)
    schema = json.loads(
        (Path(__file__).resolve().parents[1] / "plugins/manifest.schema.json").read_bytes()
    )
    required = set(schema["required"])
    unknown = set(manifest) - schema["properties"].keys()
    if required - manifest.keys() or unknown:
        raise ValueError(f"missing fields {required - manifest.keys()}, unknown fields {unknown}")
    for field in ("id", "version", "name", "description"):
        spec, value = schema["properties"][field], manifest[field]
        if (
            not isinstance(value, str)
            or not value.strip()
            or not value.isprintable()
            or len(value.encode("utf-16-le")) > 2 * spec["maxLength"]
            or ("pattern" in spec and not re.fullmatch(spec["pattern"], value))
        ):
            raise ValueError(f"invalid {field}")
    if any(int(part) > 2147483647 for part in manifest["version"].split(".")):
        raise ValueError("version number out of range")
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
            or manifest.keys() - required - {"languages"}
        ):
            raise ValueError(
                "language packs must be data-only publisher packages with unique locales"
            )
    if "view" in manifest or "permissions" in manifest:
        view, grants = manifest.get("view"), manifest.get("permissions")
        if view not in schema["properties"]["view"]["enum"] or not isinstance(grants, list):
            raise ValueError("a view needs a supported slot and a permissions list")
        required = "shortcuts.configure" if view == "settings.shortcuts" else "live.read"
        allowed = {required}
        if view == "live.workspace":
            allowed.add("live.layers")
            if manifest["id"].startswith("photomind."):
                allowed.update(("project.copy", "project.open", "live.stop"))
        if (
            not all(isinstance(g, str) and g in allowed for g in grants)
            or required not in grants
            or len(set(grants)) != len(grants)
        ):
            raise ValueError("unexpected or missing permission for view")
    if "swatches" in manifest:
        colors = manifest["swatches"]
        rule = schema["properties"]["swatches"]
        if (
            not isinstance(colors, list)
            or not rule["minItems"] <= len(colors) <= rule["maxItems"]
            or not all(
                isinstance(c, str) and re.fullmatch(rule["items"]["pattern"], c) for c in colors
            )
        ):
            raise ValueError("expected 1..24 #RRGGBB swatches")
    for field in ("canvases", "commands"):
        entries = manifest.get(field, [])
        if not isinstance(entries, list) or len(entries) > 12:
            raise ValueError(f"expected a list of up to twelve {field}")
        for entry in entries:
            spec = schema["properties"][field]["items"]["properties"]
            if not isinstance(entry, dict) or entry.keys() != spec.keys():
                raise ValueError(f"invalid entry in {field}")
            for key, rule in spec.items():
                value = entry[key]
                if "maxLength" in rule:
                    if (
                        not isinstance(value, str)
                        or not value.strip()
                        or not value.isprintable()
                        or len(value.encode("utf-16-le")) > 2 * rule["maxLength"]
                    ):
                        raise ValueError(f"invalid {field} {key}")
                elif type(value) is not int or not 1 <= value <= 8192:
                    raise ValueError(f"invalid {field} {key}")
            if field == "canvases" and entry["width"] * entry["height"] > 16_000_000:
                raise ValueError("canvas exceeds 16 megapixels")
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
    raw = encode({"package": package}) + b"\n"
    if len(raw) > LIMIT:
        raise ValueError("package exceeds 256 KiB")
    return raw


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="plugin directory with manifest.json")
    parser.add_argument("output", type=Path, help="destination .pmpack")
    parser.add_argument(
        "--check", action="store_true", help="check source parity, ignoring signature"
    )
    args = parser.parse_args()
    if args.output.suffix != ".pmpack":
        parser.error("output must be a .pmpack file")
    try:
        raw = build(args.source)
        if args.check:
            packaged = args.output.read_bytes()
            if len(packaged) > LIMIT:
                parser.error("package exceeds 256 KiB")
            envelope = json.loads(packaged, object_pairs_hook=_unique)
            if (
                not isinstance(envelope, dict)
                or envelope.keys() - {"package", "signature"}
                or envelope.get("package") != json.loads(raw)["package"]
            ):
                parser.error("package differs from source")
    except (OSError, ValueError, TypeError) as error:
        parser.error(str(error))
    if not args.check:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(raw)
    print(args.output)


if __name__ == "__main__":
    main()
