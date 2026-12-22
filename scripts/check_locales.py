"""Audit UI translations without starting a desktop, an Agent or the renderer."""

import argparse
import ast
import json
import re
import sys
from pathlib import Path

if __package__:
    from .pack_plugin import _unique, check_messages
else:
    from pack_plugin import _unique, check_messages

ROOT = Path(__file__).resolve().parents[1]
STUDIO = ROOT / "prototypes/studio"
DESKTOP = ROOT / "desktop"
PLUGINS = ROOT / "plugins"


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=_unique)


def messages():
    """Extract literal UI keys, including native errors returned over the desktop bridge."""
    for folder in (STUDIO, DESKTOP):
        for file in sorted(folder.glob("*.js")):
            if "smoke" in file.stem:
                continue
            source = file.read_text("utf8")
            fn = "(?:tr|text)" if file.name == "i18n.js" else "tr"
            yield from re.findall(rf"""\b{fn}\(\s*['"]([^'"\n]+)['"]""", source)
            for scope, key in re.findall(r"tr\.context\('([^']+)'\s*,\s*'([^']+)'\)", source):
                yield f"{scope}:{key}"
    for file in sorted(DESKTOP.glob("*.cs")):
        yield from re.findall(r'\bT\(\s*"([^"\n]+)"', file.read_text("utf8"))
    for file in sorted(DESKTOP.glob("*.py")):
        if file.stem.startswith("check"):
            continue
        for node in ast.walk(ast.parse(file.read_bytes())):
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and re.search(r"[\u3400-\u9fff]", node.value)
            ):
                yield node.value
    for entry in read(PLUGINS / "catalog.json"):
        yield entry["name"]
        yield entry["description"]
    for file in sorted(PLUGINS.glob("photomind.*.pmpack")):
        manifest = read(file)["package"]["manifest"]
        yield manifest["name"]
        yield manifest["description"]
    yield from read(ROOT / "macos/strings.json").values()
    yield from read(DESKTOP / "layer-notices.json").values()


def host_messages():
    english = check_messages(read(STUDIO / "locales/en.json"), "en")
    base = {key: value for key, value in english.items() if not key.endswith("#one")}
    missing = set(messages()) - base.keys()
    if missing:
        raise ValueError(f"missing English UI keys: {sorted(missing)}")
    for key in english:
        if key.endswith("#one") and (key[:-4] not in base or "{0}" not in key):
            raise ValueError(f"invalid singular form: {key}")
    return base


def catalog_changes(path):
    """Return a translation queue with English context, leaving the source untouched."""
    english = host_messages()
    table = read(path)
    if table != {}:  # An empty object is useful for starting a new translation.
        check_messages(table, path.stem)
    return {
        "translated": len(english.keys() & table.keys()),
        "missing": {key: value for key, value in english.items() if key not in table},
        "obsolete": sorted(table.keys() - english.keys()),
    }


def audit(complete=False):
    keys = host_messages().keys()
    result = {"en": len(keys)}
    for item in read(PLUGINS / "catalog.json"):
        identity = item["id"]
        if not identity.startswith("photomind.languages."):
            continue
        code = identity.removeprefix("photomind.languages.")
        if not re.fullmatch("[a-z]{2,3}(?:-[A-Za-z0-9]+)*", code) or code in result:
            raise ValueError(f"invalid or duplicate language: {code}")
        pack = read(PLUGINS / f"{identity}.pmpack")["package"]
        manifest = pack["manifest"]
        if (
            manifest["id"] != identity
            or manifest["languages"] != [code]
            or set(pack["translations"]) != {code}
        ):
            raise ValueError(f"{identity}: language declaration and content disagree")
        table = pack["translations"][code]
        check_messages(table, code)
        if complete and keys != table.keys():
            raise ValueError(
                f"{code}: missing {sorted(keys - table.keys())}, extra {sorted(table.keys() - keys)}"
            )
        result[code] = len(keys & table.keys())
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, help="report changes for a translator's JSON file")
    parser.add_argument(
        "--complete", action="store_true", help="require exact parity with the host"
    )
    args = parser.parse_args()
    if args.catalog:
        diff = catalog_changes(args.catalog)
        sys.stdout.reconfigure(encoding="utf-8")
        print(json.dumps(diff, indent=2, ensure_ascii=False))
        if args.complete and (diff["missing"] or diff["obsolete"]):
            sys.exit(1)
    else:
        print(json.dumps(audit(args.complete)))
