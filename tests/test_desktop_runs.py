"""A self-test owns exactly the scratch directory it created."""

import json
import os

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
