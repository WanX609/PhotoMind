"""Shared Windows desktop self-test runner. Own only the current run's scratch directory."""

import argparse
import json
import os
import shutil
import stat
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]


def app_dir():
    # Run the identical suite on a freshly extracted or upgraded package.
    # The optional override is restricted to disposable copies in this checkout.
    stage = os.getenv("PHOTOMIND_TEST_APP")
    if not stage:
        return (
            ROOT
            / "dist"
            / ("PhotoMind-0.11" if os.getenv("PHOTOMIND_SIDE_BY_SIDE") == "1" else "PhotoMind")
        )
    app = Path(stage).resolve(strict=True)
    if not app.parent.is_relative_to(ROOT / ".artifacts"):
        raise ValueError("Use a test package under .artifacts, never an installed application")
    for name in ("PhotoMind.exe", "runtime/python.exe"):
        binary = app / name
        if binary.resolve(strict=True) != binary or not binary.is_file():
            raise ValueError("Expected a local, unpacked PhotoMind package")
    return app


APP = app_dir()
# Mirror the isolated profile chosen by Program.cs for --self-test.
CHECK = APP.parents[1] / ".artifacts" / "desktop-check"


def ordinary(path):
    info = path.lstat()
    return not (
        stat.S_ISLNK(info.st_mode)
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _remove(root, identity):
    # Never expand a wildcard over previous runs. Keep the run for inspection
    # if it was moved, replaced or acquired an unexpected junction.
    base = CHECK / "runs"
    if (
        root.parent != base
        or root.resolve() != root
        or not ordinary(root)
        or not os.path.samestat(root.stat(), identity)
    ):
        raise ValueError(f"Test folder changed, left untouched: {root}")
    # AppContainer recovery records must outlive a crashed test, too.
    if any((root / "plugins/plugin-host-v1").glob("*.lease")):
        raise RuntimeError(f"Unreclaimed desktop plugin identities. Retained test profile: {root}")
    for folder, dirs, files in os.walk(root):
        for name in dirs + files:
            entry = Path(folder) / name
            if not ordinary(entry):
                raise ValueError(f"Unexpected link in test folder, left untouched: {root}")
            if os.name == "nt":
                # Local test clients may create read-only Git pack files.
                # Never change the attributes of a link to another file.
                meta = entry.lstat()
                if meta.st_file_attributes & stat.FILE_ATTRIBUTE_READONLY and meta.st_nlink == 1:
                    entry.chmod(stat.S_IWRITE)
    remove_test_tree(root, identity)


def remove_test_tree(root, identity):
    # After PhotoMind exits, WebView2 may still hold and then unlink its
    # lockfile during traversal. Retry only transient filesystem errors and
    # never follow a replaced test root. Preserve unrelated failures.
    for delay in (0, 0.1, 0.3, 0.6, 1, 2, 3, 4):
        time.sleep(delay)
        if (
            root.resolve() != root
            or not ordinary(root)
            or not os.path.samestat(root.stat(), identity)
        ):
            raise ValueError(f"Test folder changed, left untouched: {root}")
        try:
            shutil.rmtree(root)
            return
        except OSError as exc:
            transient = isinstance(exc, (PermissionError, FileNotFoundError)) or getattr(
                exc, "winerror", None
            ) in (32, 33, 145)
            if not transient or delay == 4:
                raise


@contextmanager
def isolated_run(*, plugins=False):
    base = CHECK / "runs"
    if base.resolve() != base or not base.is_relative_to(ROOT):
        raise ValueError("The test directory must be inside this checkout")
    base.mkdir(parents=True, exist_ok=True)
    token = uuid4().hex
    root = base / ("test-" + token)
    root.mkdir()
    identity = root.stat()
    flags = {k: v for k, v in os.environ.items() if k.startswith("PHOTOMIND_TEST_")}
    for k in flags:
        del os.environ[k]
    # The isolated pairing writer must resolve the same package as the viewer.
    if flags.get("PHOTOMIND_TEST_APP"):
        os.environ["PHOTOMIND_TEST_APP"] = str(APP)
    os.environ["PHOTOMIND_TEST_SESSION"] = token
    os.environ["PHOTOMIND_TEST_COMPACT"] = flags.get("PHOTOMIND_TEST_COMPACT", "0")
    start = time.time_ns()
    try:
        # Fixtures live only in this disposable user profile, never in the app.
        if plugins:
            catalog = root / "catalog"
            catalog.mkdir()
            for name in (
                "photomind.collaboration",
                "photomind.shortcuts",
                "photomind.languages",
                "photomind.languages.ja",
                "photomind.languages.ko",
                "example.sketchbook",
                "example.live-count",
            ):
                shutil.copyfile(ROOT / "plugins" / (name + ".pmpack"), catalog / (name + ".pmpack"))
        yield root
    finally:
        for k in list(os.environ):
            if k.startswith("PHOTOMIND_TEST_"):
                del os.environ[k]
        os.environ.update(flags)
        if os.environ.get("PHOTOMIND_KEEP_TEST_DATA") == "1":
            print(f"Retained test folder: {root}", file=sys.stderr)
        else:
            _remove(root, identity)
            # Live producer signals can have recycled PIDs. Only remove a signal
            # when its JSON explicitly identifies this run's generated folder.
            for signal in (*CHECK.glob("live-*.json"), *CHECK.glob("handoff-*.json")):
                try:
                    if signal.stat().st_mtime_ns < start or not ordinary(signal):
                        continue
                    data = json.loads(signal.read_bytes())
                    if isinstance(data, dict) and data.get("workspace") == str(root):
                        signal.unlink()
                except (OSError, ValueError):
                    pass


def start(*args, **flags):
    startup = subprocess.STARTUPINFO()
    if not flags.get("SCREEN_PIXELS"):
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = subprocess.SW_HIDE
    return subprocess.Popen(
        [str(APP / "PhotoMind.exe"), "--self-test", *args],
        cwd=APP,
        env={**os.environ, **{"PHOTOMIND_TEST_" + k: str(v) for k, v in flags.items()}},
        startupinfo=startup,
    )


def window(**flags):
    clock = time.time_ns()
    with start(**flags) as app:
        try:
            rc = app.wait(timeout=205 + flags.get("PLAY_THROUGH", 0))
        except subprocess.TimeoutExpired:
            app.terminate()
            raise
    return read_report(clock, rc)


def read_report(clock, rc):
    path = CHECK / "report.json"
    if not path.is_file() or path.stat().st_mtime_ns < clock:
        # Native startup can fail before the page that produces the JSON runs.
        # This folder survives restarts, so never blame a previous run's error.
        failure = CHECK / "failure.txt"
        message = f"Desktop window did not produce a new report (exit {rc})"
        if failure.is_file() and ordinary(failure) and failure.stat().st_mtime_ns >= clock:
            message += "\n" + failure.read_text(encoding="utf-8", errors="replace").strip()
        raise RuntimeError(message)
    result = json.loads(path.read_bytes())
    if rc or not result.get("ok"):
        raise RuntimeError(
            result.get("failure")
            or result.get("error")
            or result.get("errors")
            or "Desktop check failed"
        )
    return result


def slow_transitions(report):
    """Keep correct but slow transitions visible even on older packages."""
    slow = []

    def record(name, index, ms, sample, queue=0):
        total = max(ms, queue + sample.get("nativeMs", 0))
        if total < 100:
            return
        row = {"scene": name, "index": index, "ms": round(total, 2)}
        if sample:
            row["native"] = sample
        if queue:
            row["queueMs"] = queue
        slow.append(row)

    def button(name, index, latency, detail):
        record(
            name,
            index,
            max(latency, detail.get("frameMs", 0)),
            detail.get("window") or {},
            detail.get("queueMs", 0),
        )

    for name, timings in report.get("buttons", {}).items():
        details = report.get("captionTimings", {}).get(name, ())
        for i, latency in enumerate(timings):
            button(name, i, latency, details[i] if i < len(details) else {})
    for number, project in enumerate(report.get("projects", ())):
        for i, detail in enumerate(project.get("switches", ())):
            button(f"replay-{number + 1}", i, detail["latency"], detail)
    for name, scene in report.get("scenarios", {}).items():
        samples = scene.get("transitions", ())
        for i, latency in enumerate(scene.get("latency", ())):
            record(name, i, latency, samples[i] if i < len(samples) else {})
    return slow


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--workspace", action="store_true", help="recovery, plugins, restart")
    mode.add_argument(
        "--resize", action="store_true", help="exercise native window sizing, maximize and restore"
    )
    parser.add_argument(
        "--transitions",
        type=int,
        metavar="N",
        help="maximize/restore transitions per scene with --resize (even, 2–96, default 6)",
    )
    mode.add_argument("--all", action="store_true", help="include live, Agent and handoff tests")
    parser.add_argument("--compact", action="store_true")
    parser.add_argument("--keep", action="store_true", help="keep disposable test projects")
    parser.add_argument("--video", action="store_true")
    parser.add_argument("--canvas", action="store_true", help="benchmark canvas events")
    parser.add_argument("--perf", action="store_true", help="include editor event timings")
    parser.add_argument(
        "--screen-pixels",
        action="store_true",
        help="also sample the visible, unobscured test window",
    )
    args = parser.parse_args()
    if args.compact:
        os.environ["PHOTOMIND_TEST_COMPACT"] = "1"
    if args.keep:
        os.environ["PHOTOMIND_KEEP_TEST_DATA"] = "1"
    if (args.workspace or args.resize) and (args.video or args.canvas or args.perf):
        parser.error("editor tests cannot be combined with --workspace or --resize")
    if args.transitions is not None and (
        not args.resize or args.transitions not in range(2, 97, 2)
    ):
        parser.error("--transitions requires --resize and an even value from 2 to 96")
    if args.screen_pixels and not args.resize:
        parser.error("--screen-pixels requires --resize")
    if args.resize:
        with isolated_run():
            report = window(
                RESIZE=1, TRANSITIONS=args.transitions or 6, SCREEN_PIXELS=int(args.screen_pixels)
            )
            pixels = report.get("pixels", [])
            if len(pixels) != (args.transitions or 6) + 1:
                raise RuntimeError("Missing home page pixel probes")
            if args.screen_pixels and not all(p["screen"] for p in pixels):
                raise RuntimeError("Desktop did not verify screen pixels")
            if "systemMenu" in report["scenarios"] and (
                len(report["scenarios"]["systemMenu"]["transitions"]) != 6
                or len(report["captionTimings"].get("home", [])) != len(pixels) - 1
            ):
                raise RuntimeError("Incomplete system or home caption timings")
            if args.transitions and any(
                len(report["scenarios"][scene].get("transitions", [])) != args.transitions
                for scene in ("homeToggle", "gridToggle", "canvasToggle")
            ):
                raise RuntimeError("This desktop build did not measure every requested transition")
            report["slowTransitions"] = slow_transitions(report)
            if report["slowTransitions"]:
                print("Window transitions >= 100 ms:", report["slowTransitions"], file=sys.stderr)
            print(json.dumps(report, ensure_ascii=False), flush=True)
        return
    # The 4K canvas benchmark exits at the home screen. Never let that
    # shortcut silently skip requested video or full editor checks.
    if args.canvas:
        with isolated_run():
            report = window(CANVAS=1)
            print({k: report[k] for k in ("switchMs", "zoomMs", "copies")}, flush=True)
        if not (args.all or args.video or args.perf):
            return
    if not args.workspace:
        with isolated_run():
            report = window(VIDEO=int(args.video), PERF=int(args.perf))
            print(report["steps"], flush=True)
        if not args.all:
            return
    with isolated_run(plugins=True):
        for resume in (0, 1):
            print(window(WORKSPACE=1, RESUME=resume)["steps"], flush=True)
    if args.all:
        for entry in (
            "check_plugins",
            "check_creation",
            "check_handoff",
            "check_live",
            "check_pair",
            "check_live --collaboration",
        ):
            script, *argv = entry.split()
            subprocess.run(
                [sys.executable, str(ROOT / "desktop" / (script + ".py")), *argv], check=True
            )


if __name__ == "__main__":
    main()
