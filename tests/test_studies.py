from pathlib import Path

import pytest

from scripts.studies import check, create, pack


def test_pack_selected_files_only(tmp_path):
    from zipfile import ZipFile

    work, *_ = create(tmp_path, "rain")
    (work / "a").mkdir()
    (work / "a/test.impasto").write_bytes(b"sample")
    (work / "notes.txt").write_text("notes")
    with pytest.raises(ValueError):
        pack(tmp_path, "rain", [".."])
    target = pack(tmp_path, "rain", ["a/test.impasto"])
    with ZipFile(target) as z:
        assert z.namelist() == ["a/test.impasto"] and z.read("a/test.impasto") == b"sample"
    with pytest.raises(FileExistsError):
        pack(tmp_path, "rain", ["notes.txt"])


def test_shared_archive():
    assert list(check(Path(__file__).resolve().parents[1])) == []


def test_gallery_refs_are_offline_and_checked(tmp_path):
    _, _, _, report = create(tmp_path, "light")
    archive = report.parent.parent
    (archive / "projects").mkdir()
    gallery = archive / "gallery.html"
    gallery.write_text("no manifest")
    assert any("invalid gallery" in e for e in check(tmp_path))
    gallery.write_text(
        '<script type="application/json" id="studies">'
        '[{"link":"reports/LIGHT.md","rows":[{"images":[["test","finals/light/test.png"]]}]}]'
        "</script>"
    )
    assert any("test.png" in e for e in check(tmp_path))
    (archive / "finals/light/test.png").touch()
    assert list(check(tmp_path)) == []


def test_create_without_local_packages(tmp_path):
    archive = tmp_path / "experiments"
    (archive / "projects").mkdir(parents=True)
    work, finals, evidence, report = create(tmp_path, "morning-light")
    assert work == tmp_path / ".artifacts/studies/morning-light"
    assert work.is_dir()
    assert report.name == "MORNING_LIGHT.md"
    (finals / "a.png").touch()
    (evidence / "runs.json").write_text("[]")
    report.write_text("[a](../finals/morning-light/a.png) [url](https://example.org)")
    assert list(check(tmp_path)) == []
    with pytest.raises(FileExistsError):
        create(tmp_path, "morning-light")
    assert report.read_text().startswith("[a]")


@pytest.mark.parametrize("slug", ["../demo", "Test", "nul", "d/a", "", "con", "a--b"])
def test_invalid_name(tmp_path, slug):
    with pytest.raises(ValueError):
        create(tmp_path, slug)
    assert not list(tmp_path.iterdir())


def test_existing_package(tmp_path):
    packages = tmp_path / "experiments/projects"
    packages.mkdir(parents=True)
    (packages / "old.zip").touch()
    with pytest.raises(FileExistsError):
        create(tmp_path, "old")
    assert not (tmp_path / ".artifacts").exists()


def test_diagnostics(tmp_path):
    (tmp_path / "experiments/projects").mkdir(parents=True)
    _, finals, evidence, report = create(tmp_path, "mist")
    report.write_text("![x](../finals/mist/absent.png#detail)")
    (finals / "measure.json").touch()
    (evidence.parent / "loose.png").touch()
    evidence.rmdir()
    errors = "\n".join(check(tmp_path))
    for problem in ("absent.png", "measure.json", "loose.png", "Missing evidence"):
        assert problem in errors
