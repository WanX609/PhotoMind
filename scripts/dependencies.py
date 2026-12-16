"""Collect locally declared dependencies without fetching or shipping third-party code."""

import hashlib
import json
import sqlite3
import subprocess
from importlib.metadata import distribution
from pathlib import Path


def sha256(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def installed(name):
    dist = distribution(name)
    info = dist.metadata
    return {
        "name": name,
        "version": dist.version,
        "license": info.get("License-Expression") or info.get("License"),
        "notices": [
            str(p)
            for p in dist.files or []
            if "/licenses/" in str(p) and "license" in p.name.lower()
        ],
    }


def main():
    manifest = json.loads(
        subprocess.check_output(
            ["cargo", "metadata", "--format-version", "1", "--locked", "--offline"]
        )
    )
    crates = [
        {key: p[key] for key in ("name", "version", "license", "repository")}
        for p in manifest["packages"]
        if p["source"] is not None
    ]
    report = {
        "cargo_lock_sha256": sha256(Path("Cargo.lock")),
        "rust": sorted(crates, key=lambda c: (c["name"], c["version"])),
        "runtime": [installed(n) for n in ("numpy", "pillow")],
        "sqlite_from_python": sqlite3.sqlite_version,
        "build_and_qa": [installed(n) for n in ("maturin", "pytest", "ruff", "psutil")],
    }
    dest = Path("docs/dependencies.json")
    dest.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(len(crates), "Rust packages and", len(report["runtime"]), "Python runtime dependencies")


if __name__ == "__main__":
    main()
