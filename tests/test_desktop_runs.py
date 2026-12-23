"""A self-test owns exactly the scratch directory it created."""

import json
import os
import runpy
import sys
from pathlib import Path

import pytest

from desktop import check_runtime as runner


@pytest.fixture(autouse=True)
def profile(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    monkeypatch.setattr(runner, "CHECK", tmp_path / "checks")
    monkeypatch.delenv("PHOTOMIND_KEEP_TEST_DATA", raising=False)


def test_staging_targets_only_complete_unpacked_copies(tmp_path, monkeypatch):
    current = tmp_path / ".artifacts" / "upgrade" / "current"
    current.mkdir(parents=True)
    monkeypatch.setenv("PHOTOMIND_TEST_APP", str(current))
    with pytest.raises(FileNotFoundError):
        runner.app_dir()
    (current / "PhotoMind.exe").touch()
    (current / "runtime").mkdir()
    (current / "runtime" / "python.exe").touch()
    assert runner.app_dir() == current
    monkeypatch.setattr(runner, "APP", current)
    with runner.isolated_run():
        assert runner.app_dir() == current
    installed = tmp_path / "dist" / "current"
    installed.mkdir(parents=True)
    monkeypatch.setenv("PHOTOMIND_TEST_APP", str(installed))
    with pytest.raises(ValueError, match="never an installed"):
        runner.app_dir()


@pytest.mark.parametrize("fresh", [False, True])
def test_window_reports_only_its_own_startup_failure(fresh, monkeypatch):
    from contextlib import nullcontext
    from unittest.mock import Mock

    runner.CHECK.mkdir()
    failure = runner.CHECK / "failure.txt"
    failure.write_text("WebView2 · 0x800700AA", encoding="utf8")
    (runner.CHECK / "report.json").write_bytes(b'{"ok":true}')
    os.utime(runner.CHECK / "report.json", (1, 1))
    os.utime(failure, (3, 3) if fresh else (1, 1))
    monkeypatch.setattr(runner.time, "time_ns", lambda: 2_000_000_000)
    app = Mock()
    app.wait.return_value = 1
    monkeypatch.setattr(runner, "start", lambda: nullcontext(app))
    with pytest.raises(RuntimeError, match="exit 1") as exc:
        runner.window()
    assert ("0x800700AA" in str(exc.value)) == fresh


def test_canvas_benchmark_does_not_skip_requested_video(monkeypatch):
    seen = []

    def window(**flags):
        seen.append((os.environ["PHOTOMIND_TEST_SESSION"], flags))
        return {"steps": [], "switchMs": [], "zoomMs": [], "copies": 0}

    monkeypatch.setattr(runner, "window", window)
    monkeypatch.setattr("sys.argv", ["check_runtime.py", "--canvas", "--video", "--perf"])
    runner.main()
    assert [flags for _, flags in seen] == [{"CANVAS": 1}, {"VIDEO": 1, "PERF": 1}]
    assert seen[0][0] != seen[1][0]


@pytest.mark.parametrize("options", [[], ["--resize", "--compact"]])
def test_transition_count_requires_resize_and_complete_pairs(monkeypatch, options):
    monkeypatch.setattr(
        "sys.argv", ["check_runtime.py", *options, "--transitions", "3" if options else "8"]
    )
    with pytest.raises(SystemExit) as error:
        runner.main()
    assert error.value.code == 2


@pytest.mark.parametrize(
    "screen,pixels,transitions,error",
    [
        (False, 8, 8, "Missing home page pixel probes"),
        (True, 9, 8, "did not verify screen pixels"),
        (False, 9, 6, "every requested transition"),
    ],
)
def test_resize_does_not_accept_partial_measurements(
    monkeypatch, screen, pixels, transitions, error
):
    def window(**flags):
        assert flags == {"RESIZE": 1, "TRANSITIONS": 8, "SCREEN_PIXELS": int(screen)}
        return {
            "pixels": [{"screen": False} for _ in range(pixels)],
            "scenarios": {
                "homeToggle": {"transitions": [0] * 8},
                "gridToggle": {"transitions": [0] * 8},
                "canvasToggle": {"transitions": [0] * transitions},
            },
        }

    monkeypatch.setattr(runner, "window", window)
    args = ["check_runtime.py", "--resize", "--transitions", "8"]
    if screen:
        args.append("--screen-pixels")
    monkeypatch.setattr("sys.argv", args)
    with pytest.raises(RuntimeError, match=error):
        runner.main()


def test_slow_button_and_native_resize_are_reported_even_if_the_window_fits():
    report = {
        "buttons": {"grid-end": [3317, 8.3], "list-start": [15, 9]},
        "scenarios": {"canvasToggle": {"latency": [12, 409.6]}, "home": {}},
    }
    # The earlier build captured button timings without per-frame details.
    slow = runner.slow_transitions(report)
    assert slow == [
        {"scene": "grid-end", "index": 0, "ms": 3317},
        {"scene": "canvasToggle", "index": 1, "ms": 409.6},
    ]
    report["captionTimings"] = {
        "grid-end": [{"frameMs": 3316}, {"frameMs": 9}],
        "list-start": [{"frameMs": 16}, {"frameMs": 100}],
    }
    assert runner.slow_transitions(report) == [
        slow[0],
        {"scene": "list-start", "index": 1, "ms": 100},
        slow[1],
    ]


def test_slow_transitions_separate_queued_commands_from_native_stalls():
    queued = {"nativeMs": 20}
    stalled = {
        "nativeMs": 315,
        "afterCalcMs": 304,
        "nextMessage": 133,
        "threadMs": 15.62,
        "gcPauseMs": 0,
    }
    result = runner.slow_transitions(
        {
            "buttons": {"home": [10]},
            "captionTimings": {"home": [{"window": queued, "queueMs": 90, "frameMs": 12}]},
            "scenarios": {"systemMenu": {"transitions": [stalled], "latency": [310]}},
        }
    )
    assert result == [
        {"scene": "home", "index": 0, "ms": 110, "queueMs": 90, "native": queued},
        {"scene": "systemMenu", "index": 0, "ms": 315, "native": stalled},
    ]


def test_replay_reports_native_caption_delays_and_older_latency_only_reports():
    details = {"nativeMs": 325, "afterCalcMs": 310}
    report = {
        "projects": [
            {"switches": [{"latency": 12}, {"latency": 200}]},
            {"switches": [{"latency": 8, "queueMs": 4, "window": details}]},
        ]
    }
    assert runner.slow_transitions(report) == [
        {"scene": "replay-1", "index": 1, "ms": 200},
        {"scene": "replay-2", "index": 0, "ms": 329, "queueMs": 4, "native": details},
    ]


def test_replay_checks_transition_count_on_each_opened_project(monkeypatch, tmp_path):
    projects = [tmp_path / name for name in ("a.photomind", "b.photomind")]
    for project in projects:
        project.touch()
    script = Path(runner.__file__).with_name("check_performance.py")
    monkeypatch.setitem(sys.modules, "check_runtime", runner)
    monkeypatch.setattr(sys, "argv", [str(script), *map(str, projects), "--transitions", "4"])
    monkeypatch.setattr(
        runner,
        "window",
        lambda **flags: {"projects": [{"switches": [1] * flags["TRANSITIONS"]}, {"switches": []}]},
    )
    with pytest.raises(RuntimeError, match="every replay window transition"):
        runpy.run_path(str(script), run_name="__main__")
    assert all(project.is_file() for project in projects)


def test_edit_run_rejects_a_project_that_skipped_drawing(monkeypatch, tmp_path):
    project = tmp_path / "locked.photomind"
    project.touch()
    script = Path(runner.__file__).with_name("check_performance.py")
    monkeypatch.setitem(sys.modules, "check_runtime", runner)
    monkeypatch.setattr(sys, "argv", [str(script), str(project), "--edit"])
    monkeypatch.setattr(runner, "window", lambda **flags: {"projects": [{}]})
    with pytest.raises(RuntimeError, match="writable paint layer"):
        runpy.run_path(str(script), run_name="__main__")
    assert project.is_file()


def test_cache_fault_test_never_accepts_a_real_folder(monkeypatch, tmp_path):
    script = Path(runner.__file__).with_name("check_directory.py")
    monkeypatch.setitem(sys.modules, "check_runtime", runner)
    monkeypatch.setattr(sys, "argv", [str(script), str(tmp_path), "--verify-cache"])
    with pytest.raises(SystemExit) as error:
        runpy.run_path(str(script), run_name="__main__")
    assert error.value.code == 2
    assert not list(tmp_path.iterdir())


def test_failure_cleans_own_files_and_restores_inherited_switches(monkeypatch):
    monkeypatch.setenv("PHOTOMIND_TEST_WORKSPACE", "1")
    monkeypatch.setenv("PHOTOMIND_TEST_COMPACT", "1")
    with pytest.raises(RuntimeError, match="synthetic"), runner.isolated_run() as root:
        assert "PHOTOMIND_TEST_WORKSPACE" not in os.environ
        assert os.environ["PHOTOMIND_TEST_COMPACT"] == "1"
        assert root.name == "test-" + os.environ["PHOTOMIND_TEST_SESSION"]
        other = root.parent / "test-not-mine"
        other.mkdir()
        (other / "kept.photomind").touch()
        (root / "sample.photomind").touch()
        mine = runner.CHECK / "live-blue-123.json"
        neighbor = runner.CHECK / "live-blue-321.json"
        for file, folder in ((mine, root), (neighbor, other)):
            file.write_text(json.dumps({"workspace": str(folder)}), encoding="utf8")
        raise RuntimeError("synthetic")
    assert not root.exists() and not mine.exists()
    assert neighbor.exists() and (other / "kept.photomind").exists()
    assert os.environ["PHOTOMIND_TEST_WORKSPACE"] == "1"


def test_directory_substitution_is_rejected():
    with pytest.raises(ValueError, match="left untouched"), runner.isolated_run() as root:
        original = root.rename(root.with_name("moved"))
        root.mkdir()
        (root / "keep").touch()
    assert (root / "keep").exists() and original.exists()


def test_delayed_windows_handle_is_retried(monkeypatch):
    original = runner.shutil.rmtree
    attempts = []

    def busy(path):
        attempts.append(path)
        if len(attempts) < 3:
            raise PermissionError
        return original(path)

    monkeypatch.setattr(runner.shutil, "rmtree", busy)
    monkeypatch.setattr(runner.time, "sleep", lambda _: None)
    with runner.isolated_run() as root:
        (root / "snapshot").touch()
    assert not root.exists()
    assert attempts == [root, root, root]
