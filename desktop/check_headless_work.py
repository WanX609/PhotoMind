"""Measure real edits on copies using only the Windows package's Python runtime."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path


def worker(project, runtime):
    start = time.perf_counter()
    if (
        not sys.flags.isolated
        or not Path(sys.executable).samefile(runtime / "python.exe")
        or Path.cwd() != project.parent
        or Path(os.environ["LOCALAPPDATA"]) != project.parent / "profile"
    ):
        raise ValueError("Expected an isolated, disposable copy")

    import impasto
    from impasto import Canvas

    assert Path(impasto.__file__).resolve().is_relative_to(runtime)
    assert "mcp" not in sys.modules and "impasto.tool_packs" not in sys.modules
    times = {}

    def finish(label):
        nonlocal start
        now = time.perf_counter()
        times[label] = round(1000 * (now - start), 1)
        start = now

    def pixels(image):
        return hashlib.sha256(image.convert("RGBA").tobytes()).hexdigest()

    finish("import")
    memory = {"import": memory_sample()}
    doc = Canvas.open(project)
    finish("open")
    memory["open"] = memory_sample()
    original = doc.version
    layers = doc.layers()
    before = doc.image()
    size = before.size
    initial = pixels(before)
    del before
    finish("renderAndHash")
    memory["render"] = memory_sample()
    doc.render_stats(reset=True)
    x, y = (n // 2 for n in size)
    with doc.edit("局部试笔"):
        doc.layer("回归测试")
        for i, color in enumerate(["#386253", "#bfc8b2", "#aa916b", "#9f9279"]):
            doc.stroke([(x, y), (x + 25, y - 32 + 20 * i)], color, 10)
    modified = doc.version
    assert modified != original
    patch = (x - 10, y - 60, x + 60, y + 60)
    edited = pixels(doc.image(patch))
    finish("editAndInspect")
    assert doc.undo() == original and doc.layers() == layers
    assert pixels(doc.image()) == initial
    assert doc.redo() == modified and pixels(doc.image(patch)) == edited
    finish("undoRedoAndVerify")
    replayed = doc.render_stats()["operations"]
    doc.save()
    del doc
    memory["closed"] = memory_sample()
    reopened = Canvas.open(project)
    assert reopened.version == modified and pixels(reopened.image(patch)) == edited
    assert reopened.undo() == original and pixels(reopened.image()) == initial
    assert "impasto.tool_packs" not in sys.modules
    assert not any(m in sys.modules for m in ("desktop.engine", "impasto.viewer", "mcp"))
    finish("saveReopenAndVerify")
    print(
        json.dumps(
            {
                "size": size,
                "layers": len(layers),
                "operations": sum(l["count"] for l in layers),
                "rgbaSha256": initial,
                "trialAndUndoOperations": replayed,
                "memory": memory,
                "timesMs": times,
            }
        )
    )


def memory_sample():
    # Keep the shipped interpreter dependency-free. psutil on the test host
    # separately samples the peak across import, editing and reopening.
    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("faults", wintypes.DWORD),
            ("peakWorkingSet", ctypes.c_size_t),
            ("workingSet", ctypes.c_size_t),
            ("other", ctypes.c_size_t * 6),
            ("private", ctypes.c_size_t),
        ]

    stats = Counters()
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    query = kernel.K32GetProcessMemoryInfo
    query.argtypes = (wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD)
    if not query(-1, ctypes.byref(stats), ctypes.sizeof(stats)):
        raise ctypes.WinError(ctypes.get_last_error())
    return {
        "privateMiB": round(stats.private / 1048576, 1),
        "workingSetMiB": round(stats.workingSet / 1048576, 1),
    }


def exercise(source, automatic):
    import psutil
    from check_runtime import APP, isolated_run

    runtime = APP / "runtime"
    if not source.is_file() or source.suffix.lower() not in (".photomind", ".impasto"):
        raise ValueError("Use a saved PhotoMind painting")
    with isolated_run() as root:
        project = root / ("work" + source.suffix)
        shutil.copyfile(source, project)
        profile = root / "profile"
        profile.mkdir()
        env = {k: v for k, v in os.environ.items() if not k.startswith("IMPASTO_LIVE")}
        env["LOCALAPPDATA"] = str(profile)
        if not automatic:
            env["IMPASTO_LIVE"] = "0"
        command = [
            runtime / "python.exe",
            "-I",
            "-B",
            "-X",
            "utf8",
            Path(__file__).resolve(),
            "--worker",
            project,
            runtime,
        ]
        peak = 0
        begin = time.monotonic()
        with subprocess.Popen(command, cwd=root, env=env, stdout=subprocess.PIPE) as app:
            proc = psutil.Process(app.pid)
            try:
                while app.poll() is None:
                    if time.monotonic() - begin > 180:
                        raise TimeoutError("Headless edit timed out")
                    try:
                        peak = max(peak, proc.memory_info().private)
                    except psutil.NoSuchProcess:
                        break
                    time.sleep(0.02)
                data = app.communicate(timeout=5)[0]
            finally:
                if app.poll() is None:
                    app.kill()
        if app.returncode:
            raise RuntimeError(f"Headless worker failed ({app.returncode})")
        result = json.loads(data)
        result["sampledPeakPrivateMiB"] = round(peak / 1048576, 1)
        result["elapsedMs"] = round(1000 * (time.monotonic() - begin))
        assert not (profile / "PhotoMind/WebView2").exists()
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("projects", type=Path, nargs="+")
    parser.add_argument(
        "--automatic", action="store_true", help="default behavior without a viewer"
    )
    args = parser.parse_args()
    print(json.dumps([exercise(source, args.automatic) for source in args.projects]))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        worker(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        main()
