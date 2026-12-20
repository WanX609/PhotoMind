"""An unchanged engine should not depend on its random staging directory or clock."""

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile, ZipInfo

import pytest


@pytest.fixture
def build(monkeypatch):
    # The packaging script disables live discovery while preparing its assets.
    monkeypatch.setenv("IMPASTO_LIVE", "0")
    from desktop import build as packaging

    return packaging


def test_dependency_cache_survives_relocation_and_checks_content(tmp_path, monkeypatch, build):
    def artifact(stage, value):
        folder = tmp_path / stage
        monkeypatch.setattr(build, "RUNTIME", folder, raising=False)
        path = folder / "packages" / "example.py"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"value = {value}\n", encoding="utf8")
        build.cache_module(path)
        return Path(importlib.util.cache_from_source(str(path))).read_bytes()

    first = artifact("first", 1)
    assert first == artifact("different-staging-path", 1)
    assert str(tmp_path).encode() not in first
    assert first != artifact("first", 2)


def test_stdlib_cache_reuses_source_date(tmp_path, monkeypatch, build):
    host = tmp_path / "host"
    std = host / "Lib"
    std.mkdir(parents=True)
    source = std / "sample.py"
    source.write_text("value = 1\n", encoding="utf8")
    monkeypatch.setattr(
        build, "sys", SimpleNamespace(version_info=sys.version_info, base_prefix=host)
    )
    monkeypatch.setattr(build, "RUNTIME", tmp_path, raising=False)
    path = tmp_path / f"python{sys.version_info.major}{sys.version_info.minor}.zip"
    when = (2020, 3, 1, 0, 0, 0)
    with ZipFile(path, "w") as archive:
        archive.writestr(ZipInfo("sample.py", date_time=when), source.read_bytes())
    build.cache_stdlib([source, path / "missing.py", path / "sample.py"])
    with ZipFile(path) as archive:
        assert archive.namelist() == ["sample.py", "sample.pyc"]
        assert archive.getinfo("sample.pyc").date_time == when
        assert str(tmp_path).encode() not in archive.read("sample.pyc")
