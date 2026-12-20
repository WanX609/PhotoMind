"""Exercise an installed CLI without touching an existing project. Pass its command as arguments."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLI = sys.argv[1:] or ["photomind"]


def command(cwd, *args, error=False):
    done = subprocess.run(
        [*CLI, *args],
        check=False,
        cwd=cwd,
        env=dict(os.environ, IMPASTO_LIVE="0", PYTHONUTF8="1"),
        capture_output=True,
        encoding="utf-8",
    )
    if bool(done.returncode) != error:
        raise RuntimeError((args, done.returncode, done.stdout[:500], done.stderr[-500:]))
    if not error:
        return json.loads(done.stdout)


def check(folder):
    work = "study.photomind"
    candidate = "option.photomind"
    original = command(folder, "new", work, "480", "300")
    rev = original["revision"]
    paint = command(folder, "apply", work, "--base", rev, "--input", HERE / "light.json")
    current = command(folder, "info", work)["revision"]
    assert current != rev and paint["refs"]["beam"]
    command(
        folder, "preview", work, "crop.png", "--box", "160", "90", "320", "210", "--size", "480"
    )
    command(folder, "diff", work, "--without", paint["refs"]["beam"])
    command(
        folder,
        "stage-edit",
        work,
        candidate,
        "compare.png",
        "--base",
        current,
        "--input",
        HERE / "retouch.json",
    )
    assert current == command(folder, "info", work)["revision"]
    command(folder, "accept", work, candidate, "--base", rev, error=True)
    command(folder, "accept", work, candidate, "--base", current)
    assert current != command(folder, "info", work)["revision"]
    command(folder, "preflight", work, "psd")
    for ext in ("png", "psd", "ora"):
        target = "study." + ext
        command(folder, "export", work, target)
        assert (folder / target).stat().st_size > 20
    command(folder, "history", work)
    new_revision = command(folder, "info", work)["revision"]
    command(folder, "undo", work, "--base", new_revision)
    undo_revision = command(folder, "info", work)["revision"]
    assert undo_revision != new_revision
    command(folder, "redo", work, "--base", undo_revision)
    assert command(folder, "info", work)["revision"] == new_revision
    print(
        "CLI OK: new, apply, preview, diff, stage, reject stale base, accept, preflight, PNG/PSD/ORA, history, undo, redo"
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="PhotoMind 画布 ") as temp:
        check(Path(temp))
