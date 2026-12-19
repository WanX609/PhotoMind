"""Names, independent branches and history operations shared with the desktop."""

import json

import pytest
from impasto import Canvas, ConflictError
from impasto.cli import main
from impasto.storage import save

from desktop.engine import Studio
from desktop.recovery import frozen


def test_version_name_keeps_the_operation_and_undo_stack(tmp_path):
    doc = Canvas(112, 67)
    doc.fill("tomato")
    first = doc.version
    title = doc.history()[-1]["label"]
    doc.resize(225, 100)
    second = doc.version
    doc.undo()
    doc.name_version(second, "  定稿  ")
    doc.name_version(first, "初稿")
    assert doc.version == first and len(doc.history()) == 3
    assert doc.history()[-1]["name"] == "定稿"
    snapshot = frozen(doc)
    doc.name_version(first, "")
    assert doc.version_title(first) == title
    assert "name" not in doc.history()[-2]
    dest = tmp_path / "snapshot.photomind"
    save(snapshot, dest)
    restored = Canvas.open(dest)
    assert restored.version_title(first) == "初稿"
    assert restored.history()[-2]["label"] == title
    assert restored.redo() == second
    assert restored.summary()["version_name"] == "定稿"
    fork = restored.fork(first)
    fork.save(tmp_path / "branch.photomind")
    assert fork.size == (112, 67) and fork.version_title(first) == "初稿"
    assert fork._doc_id != restored._doc_id
    assert second not in fork._history and not fork._redo
    with pytest.raises(ConflictError):
        fork.save(dest)
    assert restored.size == (225, 100)
    for name in ["a\nb", "x" * 81, "bad\0", 23]:
        with pytest.raises(ValueError):
            restored.name_version(first, name)
    with pytest.raises(KeyError):
        restored.name_version("missing", "fail")


def test_navigation_restores_without_losing_subsequent_edits(tmp_path):
    app = Studio(tmp_path)
    doc = Canvas(80, 64)
    doc.fill("orange")
    orange = doc.version
    doc.fill("blue")
    blue = doc.version
    doc.undo()
    doc.fill("green")
    green = doc.version
    path = tmp_path / "original.photomind"
    doc.save(path)
    app.request("open", "a", path=path)
    base = {"base": green}
    items = app.request("versionPage", "a", base)["items"]
    assert items[1]["revision"] == blue
    named = app.request("navigate", "a", {**base, "revision": blue, "mode": "name", "name": "深蓝"})
    assert named["saved"] is None and "image" not in named
    cleared = app.request("navigate", "a", {**base, "revision": blue, "mode": "name", "name": ""})
    assert cleared["saved"] == green
    fork = app.request("versionCopy", "b", {**base, "source": "a", "revision": blue})
    assert not fork["path"] and not fork["saved"]
    assert fork["image"].getpixel((0, 0))[:3] == (0, 0, 255)
    result = app.request("navigate", "a", {**base, "mode": "restore", "revision": blue})
    current = result["revision"]
    assert current not in (orange, blue, green)
    assert result["image"].tobytes() == fork["image"].tobytes()
    assert app.sessions["a"].doc.history()[-1]["restored_from"] == blue
    assert result["history"][-2]["revision"] == green
    app.request("navigate", "a", {"base": current, "revision": orange})
    redo = app.request("navigate", "a", {"base": orange, "revision": green})
    assert redo["history"][-1]["revision"] == current
    assert redo["image"].getpixel((0, 0))[:3] == (0, 128, 0)


def test_version_name_cli_preserves_history_and_checks_head(tmp_path, capsys):
    path = tmp_path / "v.photomind"
    doc = Canvas(50, 50)
    doc.fill("green")
    doc.save(path)
    assert not main(["name-version", str(path), doc.version, "绿", "--base", doc.version])
    assert json.loads(capsys.readouterr().out)["title"] == "绿"
    assert Canvas.open(path).version_title(doc.version) == "绿"
    assert main(["name-version", str(path), doc.version, "bad", "--base", "old"])
    assert Canvas.open(path).version_title(doc.version) == "绿"
