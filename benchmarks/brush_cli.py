"""Like-for-like CLI timings on the same flattened bases, including cold command startup."""

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from brush_lab import ROOT, SOURCES
from impasto import Canvas
from sail_compare import read, run_cli


def measure(engine, src, exe, budget=None):
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        png = root / "paint.png"
        if engine == "klad":
            path = root / "base.klad"
            run_cli(exe, "import", src, "--painting", "-o", path)
            edit = [
                exe,
                "paintover",
                path,
                "l1",
                "--sizes",
                "32,14,6",
                "--threshold",
                "10",
                "--brush",
                "oil-load",
                "--seed",
                "29",
            ]
            export = [exe, "export", path, "-o", png]
        else:
            path = root / "base.impasto"
            c = Canvas(864, 576)
            c.paste(read(src))
            c.save(path)
            cmd = [sys.executable, "-m", "impasto"]
            actions = [{"op": "overpaint", "sizes": [32, 14, 6], "budget": budget, "seed": 29}]
            edit = [*cmd, "apply", path, "--base", c.version, "--json", json.dumps(actions)]
            export = [*cmd, "export", path, png]
        start = perf_counter()
        p = subprocess.run(edit, capture_output=True, check=True)
        saved = perf_counter()
        subprocess.run(export, capture_output=True, check=True)
        end = perf_counter()
        if engine == "klad":
            count = len(json.loads(run_cli(exe, "strokes", path, "l1", "--json"))["strokes"])
        else:
            count = json.loads(p.stdout)["results"][0]["count"]
        return {
            "strokes": count,
            "stdout_bytes": len(p.stdout),
            "save_s": round(saved - start, 4),
            "total_s": round(end - start, 4),
            "sha256": hashlib.sha256(read(png).tobytes()).hexdigest(),
        }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--klad", type=Path, required=True)
    ap.add_argument("--output", type=Path, default=ROOT / ".artifacts/benchmarks/brush-cli.json")
    args = ap.parse_args()
    args.output.parent.mkdir(exist_ok=True, parents=True)
    out = {}
    for name in SOURCES:
        src = ROOT / "experiments/finals/six-scenes" / (name + ".png")
        data = out[name] = {"klad": [], "impasto": []}
        count = None
        for i in range(3):
            for kind in ("impasto", "klad") if i == 1 else ("klad", "impasto"):
                row = measure(kind, src, args.klad, count)
                if kind == "klad":
                    count = row["strokes"]
                data[kind].append(row)
                print(name, kind, row["strokes"], row["total_s"], flush=True)
        assert len({row["strokes"] for rows in data.values() for row in rows}) == 1
        for kind, rows in data.items():
            assert len({r["sha256"] for r in rows}) == 1
            print(kind, median(r["total_s"] for r in rows), flush=True)
        args.output.write_text(json.dumps(out, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    main()
