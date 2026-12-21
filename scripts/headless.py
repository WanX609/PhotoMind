"""Build and smoke-test one native portable engine from a local release wheel."""

import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WINDOWS = sys.platform == "win32"
PYTHON = "3.12.12"


def smoke(root):
    cli = (
        [root / "runtime/python.exe", "-I", "-B", "-X", "utf8", "-m", "impasto"]
        if WINDOWS
        else [root / "impasto"]
    )

    def call(*args):
        return subprocess.check_output(
            [*cli, *args],
            cwd=root.parent,
            env=dict(os.environ, IMPASTO_LIVE="0"),
            encoding="utf8",
            timeout=60,
        )

    if not call("--version").strip().startswith("Impasto 0.9."):
        raise RuntimeError("Review plugin compatibility before releasing")
    project = "first.photomind"
    rev = json.loads(call("new", project, "160", "120"))["revision"]
    marks = [{"op": "stroke", "path": [[20, 30], [80, 50]], "size": 8, "color": "#237eb1"}]
    edited = json.loads(call("apply", project, "--base", rev, "--json", json.dumps(marks)))
    summary = json.loads(call("info", project, "--brief"))
    if summary["revision"] != edited["revision"] or len(summary["layers"]) != 1:
        raise RuntimeError("Project summary does not match the first stroke")
    result = json.loads(
        call("export", project, "--format", "png", "--revision", edited["revision"])
    )
    if rev == edited["revision"] or not (root.parent / result["output"]).read_bytes().startswith(
        b"\x89PNG\r\n\x1a\n"
    ):
        raise RuntimeError("Roundtrip failed")
    subprocess.run(
        [sys.executable, "-I", ROOT / "docs/examples/check_cli.py", "--tools", *cli],
        check=True,
        timeout=180,
    )


def build(wheel, dest):
    system = {"darwin": "macos", "win32": "windows", "linux": "linux"}[sys.platform]
    arch = {"amd64": "x86_64", "aarch64": "arm64"}.get(
        platform.machine().lower(), platform.machine().lower()
    )
    dest.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        root = work / "bundle"
        root.mkdir()
        subprocess.run(
            ["uv", "python", "install", PYTHON, "--no-bin", "--install-dir", work / "py"],
            check=True,
        )
        (source,) = (work / "py").glob(f"cpython-{PYTHON}-*")
        runtime = root / "runtime"
        shutil.copytree(
            source, runtime, symlinks=not WINDOWS, ignore=shutil.ignore_patterns("__pycache__")
        )
        site = runtime / ("Lib" if WINDOWS else "lib/python3.12") / "site-packages"
        subprocess.run(
            [
                "uv",
                "pip",
                "install",
                "--python",
                runtime / ("python.exe" if WINDOWS else "bin/python3.12"),
                "--target",
                site,
                "--only-binary",
                ":all:",
                "--no-config",
                wheel,
                "numpy==2.3.5",
                "pillow==12.1.1",
            ],
            check=True,
        )
        if not any((site / "impasto/_licenses").glob("*/LICENSE*")):
            raise RuntimeError("Build the release wheel with scripts/native_notices.py first")
        for name in ("LICENSE", "LICENSING.md"):
            shutil.copy(ROOT / name, root)
        if not WINDOWS:
            launcher = root / "impasto"
            launcher.write_text(
                '#!/bin/sh\nexec "${0%/*}/runtime/bin/python3.12" -I -B -X utf8 -m impasto "$@"\n'
            )
            launcher.chmod(0o755)
        archive = Path(
            shutil.make_archive(
                str(dest / f"photomind-{system}-{arch}"), "zip" if WINDOWS else "gztar", root
            )
        )
        moved = work / "clean install"
        shutil.unpack_archive(archive, moved)
        smoke(moved)
        with archive.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        archive.with_name(archive.name + ".sha256").write_bytes(
            f"{digest}  {archive.name}\n".encode()
        )
        print(archive, digest)


if __name__ == "__main__":
    wheel, output = sys.argv[1:]
    build(Path(wheel).resolve(strict=True), Path(output).resolve())
