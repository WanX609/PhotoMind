"""Exercise an installed CLI without touching an existing project. Pass its command as arguments."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLI = sys.argv[1:] or ["photomind"]
TOOLS = CLI[0] == "--tools"
if TOOLS:
    CLI = CLI[1:] or ["photomind"]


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


def check_tools(folder):
    """Each invocation starts a fresh process. Only the workspace is shared."""
    work = "tide.photomind"
    pack = "artist.tide.pmpack"
    command(folder, "technique", "tide", "--input", HERE / "tidelight.json")
    command(folder, "technique", "tide", "--pack", pack)
    topic = "tool:tide:" + pack
    card = command(folder, "reference", topic)[topic]
    call = card["use"]
    assert "actions" not in card and call["pack"] == pack and call["revision"]
    arc = call["params"]["arc"]
    variant = {
        "compose": [dict(call, params={"glint": "@light", "width": 16})],
        "defaults": {"light": "#D9EAF0"},
        "example": {"arc": arc},
    }
    command(folder, "technique", "foam", "--json", json.dumps(variant))
    # No files from the original tool or pack are available in this folder.
    independent = folder / "second"
    (independent / "techniques").mkdir(parents=True)
    (folder / "techniques/foam.json").rename(independent / "techniques/foam.json")
    meta = command(independent, "reference", "tool:foam")["tool:foam"]
    assert meta["controls"]["light"]["format"] == "color"
    rev = command(independent, "new", work, "340", "180")["revision"]
    args = ("apply", work, "--base", rev, "--json")
    bad = dict(meta["use"], params={"arc": arc, "relief": 2})
    command(independent, *args, json.dumps([bad]), error=True)
    changed = command(independent, *args, json.dumps([meta["use"]]))["revision"]
    assert changed != rev
    command(independent, "undo", work, "--base", changed)
    assert command(independent, "info", work)["revision"] == rev
    print("Tool OK: import, pack, inspect, compose, reuse in another workspace, bounds and undo")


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
        if TOOLS:
            check_tools(Path(temp))
        else:
            check(Path(temp))
