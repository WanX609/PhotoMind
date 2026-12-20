"""Inspect, then submit one response from an unprivileged, disposable test environment.

This is a review aid, not a sandbox. Never run untrusted code on a privileged host.
"""

from __future__ import annotations

import argparse
import ast
import json
import subprocess
from pathlib import Path


def submit(work, run=False):
    stage = len(list(work.glob("stage[1-4].json"))) + 1
    call = max(work.glob("call-*"))
    if (call / "accepted").exists() or (call / "feedback.txt").exists():
        raise SystemExit("Already evaluated")
    answer = json.loads((call / "answer.json").read_text(encoding="utf-8"))
    text = answer["source"]
    shared = answer["shared"] if stage == 1 else (work / "shared.py").read_text(encoding="utf-8")
    if text.strip() == "LOOKUP":
        print("Requested lookup", answer["note"][:80])
        return
    code = shared + "\n" + text
    try:
        tree = ast.parse(code)
        names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
        calls = {ast.unparse(node.func) for node in ast.walk(tree) if isinstance(node, ast.Call)}
        imports = [
            ast.unparse(node)
            for node in ast.walk(tree)
            if isinstance(node, (ast.Import, ast.ImportFrom))
        ]
        print(f"Stage {stage}, {len(code.encode())} bytes", imports)
        print("Calls", sorted(calls))
        print(
            "Other API calls",
            [
                ast.unparse(node)[:240]
                for node in ast.walk(tree)
                if isinstance(node, ast.Call) and ast.unparse(node.func) in ("arc", "klad")
            ][:18],
        )
        print("Special names", sorted(name for name in names if "__" in name))
        print(
            "Paths",
            [
                s.value[:140]
                for s in ast.walk(tree)
                if isinstance(s, ast.Constant)
                and isinstance(s.value, str)
                and ("\\" in s.value or "/" in s.value)
            ][:6],
        )
        print("Start", text[:200], "\nEnd", text[-200:])
    except SyntaxError as err:
        print(err)
        if run:
            (call / "feedback.txt").write_text(str(err), encoding="utf-8")
        return
    if not run:
        return
    if stage == 1:
        (work / "shared.py").write_text(shared, encoding="utf-8", newline="\n")
    (work / f"s{stage}.py").write_text(text, encoding="utf-8", newline="\n")
    (call / "stage.txt").write_text(str(stage), encoding="utf-8")
    engine = json.loads((work / "runtime.json").read_text(encoding="utf-8"))["engine"]
    python = work.parents[1] / ("pm-env" if engine == "pm" else "driver-env") / "Scripts/python.exe"
    finished = subprocess.run(
        [python, "-I", "-X", "utf8", "run.py", str(stage)],
        check=False,
        cwd=work,
        encoding="utf-8",
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    status = finished.stdout.replace(str(work), "<trial>").replace(str(work.parents[1]), "<lab>")
    print(status[-1200:])
    filename = "accepted" if finished.returncode == 0 else "feedback.txt"
    (call / filename).write_text(status, encoding="utf-8")
    raise SystemExit(finished.returncode)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("work", type=Path)
    parser.add_argument("--execute-reviewed", action="store_true")
    a = parser.parse_args()
    submit(a.work.resolve(), a.execute_reviewed)
