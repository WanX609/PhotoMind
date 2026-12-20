"""Audit UI translations without starting a desktop, an Agent or the renderer."""

import argparse
import ast
import json
import re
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


def audit(complete=False):
    english = check_messages(read(STUDIO / "locales/en.json"), "en")
    keys = {key for key in english if not key.endswith("#one")}
    missing = set(messages()) - keys
    if missing:
        raise ValueError(f"missing English UI keys: {sorted(missing)}")
    for key in english:
        if key.endswith("#one") and (key[:-4] not in keys or "{0}" not in key):
            raise ValueError(f"invalid singular form: {key}")
    pack = read(PLUGINS / "photomind.languages.pmpack")["package"]
    tables = pack["translations"]
    if set(pack["manifest"]["languages"]) != set(tables):
        raise ValueError("language pack declaration and content disagree")
    result = {"en": len(keys)}
    for code, table in tables.items():
        check_messages(table, code)
        if complete and keys != table.keys():
            raise ValueError(
                f"{code}: missing {sorted(keys - table.keys())}, extra {sorted(table.keys() - keys)}"
            )
        result[code] = len(keys.intersection(table))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--complete", action="store_true", help="require exact optional-pack parity"
    )
    print(json.dumps(audit(parser.parse_args().complete)))
