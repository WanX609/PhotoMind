"""Estimate preset usage offline. Pass --study FINAL_PROJECT SCRIPT_FOLDER once per painting.

Only compare recorded stroke values. Ignore opacity, count ambiguous or modified
values as unmatched, and never import or run a study's Python files.
"""

import argparse
import ast
from collections import Counter
from dataclasses import fields
from operator import attrgetter
from pathlib import Path

from impasto import PRESETS, Brush, Canvas

_key = attrgetter(*(f.name for f in fields(Brush) if f.name != "opacity"))


def variants(folder):
    yield from PRESETS.items()
    for path in folder.glob("*.py"):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        except (SyntaxError, UnicodeError):
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or len(node.args) != 1:
                continue
            if not (
                isinstance(node.func, ast.Attribute)
                and node.func.attr == "preset"
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "Brush"
            ):
                continue
            try:
                name = ast.literal_eval(node.args[0])
                settings = {arg.arg: ast.literal_eval(arg.value) for arg in node.keywords}
                yield name, Brush.preset(name, **settings)
            except (ValueError, TypeError, OverflowError):
                continue


def count(project, folder):
    candidates = {}
    for name, brush in variants(folder):
        key = _key(brush)
        candidates[key] = name if candidates.get(key, name) == name else None
    canvas = Canvas.open(project)
    return Counter(
        candidates.get(_key(op.brush))
        for layer in canvas.layers()
        if layer["count"] and not layer["group"]
        for block in canvas._node(layer["id"]).blocks
        for op in block
        if op.kind == "stroke" and op.brush
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", nargs=2, type=Path, action="append", required=True)
    studies = parser.parse_args().study
    totals, shares, coverage = Counter(), Counter(), Counter()
    for project, folder in studies:
        if not folder.is_dir():
            parser.error(f"missing study folder: {folder}")
        row = count(project, folder)
        total = row.total()
        totals.update(row)
        coverage.update(row.keys())
        shares.update({name: n / total for name, n in row.items()})
    print("preset", "strokes", "paintings", "mean share")
    for name, share in shares.most_common():
        print(name or "unmatched", totals[name], coverage[name], f"{share / len(studies):.2%}")


if __name__ == "__main__":
    main()
