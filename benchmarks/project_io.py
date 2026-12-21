"""Compare native project copies and CLI handoffs in independent headless processes.

Pass closed files and a baseline directory containing the older impasto package.
Use the same Python interpreter and native extension for both revisions.
"""

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from time import perf_counter


def elapsed(start):
    return round((perf_counter() - start) * 1000, 2)


def measure(path, target):
    import impasto
    import psutil
    from impasto import Canvas

    if Path(impasto.__file__).resolve().parents[1] != Path(os.environ["PYTHONPATH"]):
        raise RuntimeError("unexpected SDK on sys.path")
    process = psutil.Process()
    start = perf_counter()
    doc = Canvas.open(path)
    result = {"open_ms": elapsed(start), "open_rss": process.memory_info().rss}
    start = perf_counter()
    doc.save(target)
    result.update(save_ms=elapsed(start), saved_bytes=target.stat().st_size)
    revision = doc.version
    del doc
    start = perf_counter()
    doc = Canvas.open(target)
    result["reopen_ms"] = elapsed(start)
    if doc.version != revision:
        raise ValueError("revision changed on save")
    start = perf_counter()
    pixels = doc.image().tobytes()
    result.update(
        render_ms=elapsed(start),
        rgba=hashlib.sha256(pixels).hexdigest(),
        marks=sum(layer["count"] for layer in doc.layers()),
        revisions=len(doc.history()),
    )
    print(json.dumps(result))


def run(folder, source, library, sample, counter):
    env = dict(os.environ, IMPASTO_LIVE="0", PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    env["PYTHONPATH"] = str(library)

    def invoke(*args):
        return subprocess.check_output([sys.executable, *args], cwd=folder, env=env).rstrip()

    out = folder / f"{sample}.photomind"
    result = json.loads(invoke(Path(__file__).resolve(), "--worker", source, out))
    start = perf_counter()
    report = invoke("-m", "impasto", "info", source, *(["--brief"] if sample == "after" else []))
    result.update(cli_ms=elapsed(start), utf8_bytes=len(report))
    if counter:
        result["tokens"] = len(counter.encode_ordinary(report.decode("utf-8")))
    return result, json.loads(report)


def compare(source, libraries, rounds, counter):
    result = {"name": source.stem, "rounds": []}
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        copy = folder / "source.photomind"
        shutil.copyfile(source, copy)
        result["source_sha256"] = hashlib.sha256(copy.read_bytes()).hexdigest()
        for i in range(rounds):
            work = folder / str(i)
            work.mkdir()
            samples, reports = {}, {}
            order = list(libraries) if i % 2 == 0 else list(reversed(libraries))
            for label in order:
                samples[label], reports[label] = run(work, copy, libraries[label], label, counter)
            for key in ("rgba", "marks", "revisions"):
                if samples["before"][key] != samples["after"][key]:
                    raise ValueError(f"mismatched {key}")
                result[key] = samples["before"].pop(key)
                samples["after"].pop(key)
            before, after = reports["before"], reports["after"]
            for key in ("size", "ppi", "active", "revision", "tags"):
                if before[key] != after[key]:
                    raise ValueError(f"mismatched {key}")
            for full, row in zip(before["layers"], after["layers"], strict=True):
                if full["id"] != row["id"] or any(full[k] != v for k, v in row.items()):
                    raise ValueError("mismatched layer outline")
            result["rounds"].append(samples)
    return result


def main():
    if sys.argv[1:2] == ["--worker"]:
        measure(Path(sys.argv[2]), Path(sys.argv[3]))
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("projects", nargs="+", type=Path)
    parser.add_argument("--baseline", required=True, type=Path)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument(
        "--count-tokens", action="store_true", help="use optional tiktoken o200k_base"
    )
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("use at least one round")
    libraries = {
        "before": args.baseline.resolve(),
        "after": Path(__file__).resolve().parents[1] / "python",
    }
    for path in libraries.values():
        if not (path / "impasto" / "__init__.py").is_file():
            parser.error(f"missing impasto package in {path}")
    report = {"python": platform.python_version(), "os": platform.system(), "projects": []}
    counter = None
    if args.count_tokens:
        import tiktoken

        counter = tiktoken.get_encoding("o200k_base")
        report.update(encoding=counter.name, tiktoken=tiktoken.__version__)
    for path in args.projects:
        report["projects"].append(compare(path, libraries, args.rounds, counter))
        print(f"checked {path.stem}", flush=True)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
