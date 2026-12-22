import os
from pathlib import Path

import pytest

from scripts.studies import check, create, pack


@pytest.mark.parametrize("category", ["studies", "deliveries"])
def test_local_archive_reserves_study_name(tmp_path, category):
    (tmp_path / "archives" / category / "rain").mkdir(parents=True)
    with pytest.raises(FileExistsError):
        create(tmp_path, "rain")
    assert not (tmp_path / ".artifacts").exists()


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


def test_offline_gallery_viewer():
    playwright = pytest.importorskip("playwright.sync_api")
    chrome = os.getenv("CHROME_BIN") or r"C:\Program Files\Google\Chrome\Application\chrome.exe"
    if not Path(chrome).is_file():
        pytest.skip("Set CHROME_BIN to run the gallery browser check.")
    url = (Path(__file__).resolve().parents[1] / "experiments/gallery.html").as_uri()
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome, headless=True)
        page = browser.new_page()
        page.set_default_timeout(6000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(url)
        for w, h in ((1440, 945), (320, 568)):
            page.set_viewport_size({"width": w, "height": h})
            assert page.locator("nav").evaluate("n=>n.scrollWidth<=n.clientWidth")
            for tab in page.locator("nav a").all():
                tab.click()
                page.wait_for_function(
                    "() => document.querySelector('nav a[aria-current]').hash === location.hash"
                    " && Array.from(document.querySelectorAll('figure img')).every(i=>i.naturalWidth)"
                )
                assert page.locator("figure img").count() > 0
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.locator('nav a[href="#scenes"]').click()
            page.locator(".process").first.wait_for()
            page.locator("#blind").click()
            assert not page.locator("#report").is_visible()
            assert not page.locator(".process").count()
            images = page.locator("figure img")
            order = images.evaluate_all("imgs=>imgs.map(i=>i.src)")
            assert all("版本" in name for name in images.evaluate_all("imgs=>imgs.map(i=>i.alt)"))
            page.locator("figure .flag").first.click()
            page.locator(".frame").first.click()
            assert page.locator("#mark").get_attribute("aria-pressed") == "true"
            assert page.locator("#original").get_attribute("href") is None
            page.keyboard.press("ArrowRight")
            assert page.locator("#main").evaluate("i=>i.src") == order[1]
            page.keyboard.press("Escape")
            page.locator("#blind").click()
            assert order == images.evaluate_all("imgs=>imgs.map(i=>i.src)")
            assert page.locator("nav").evaluate("n=>n.scrollWidth<=n.clientWidth")
            page.locator("figure .flag").first.click()
            page.locator("#reset").click()
            page.locator('nav a[href="#brush"]').click()
            page.locator("#extra").wait_for()
            page.locator(".frame").nth(2).click()
            page.locator("#wipe").click()
            page.wait_for_function(
                "()=>['main','base'].every(id=>document.getElementById(id).naturalWidth)"
            )
            page.locator("#slider").press("ArrowRight")
            assert page.locator("#canvas").evaluate("c=>c.style.getPropertyValue('--pos')") == "51%"
            assert page.locator("#split").is_visible()
            page.locator("#slider").press("ArrowLeft")
            page.locator("#close").click()
        page.goto(url + "?blind=1#matched")
        page.wait_for_function("()=>document.querySelector('#blind').ariaPressed==='true'")
        first = page.locator("article").first
        assert first.locator("img").count() == 3
        assert "第三稿" in first.locator("img").first.get_attribute("alt")
        assert "版本 A" in first.locator("img").nth(1).get_attribute("alt")
        assert not page.locator("#extra").is_visible()
        page.locator("#blind").click()
        page.locator('nav a[href="#long"]').click()
        page.get_by_text("六轮过程 ↗").first.click()
        assert "train-rounds.png" in page.locator("#main").get_attribute("src")
        page.locator("#close").click()
        page.locator('nav a[href="#landscapes"]').click()
        # Anchor navigation queues hashchange, which mounts the new collection.
        page.locator('nav a[href="#landscapes"][aria-current="page"]').wait_for()
        scenes = page.locator(".collection .frame")
        assert scenes.count() == 10
        scenes.first.click()
        assert "aurora-isles" in page.locator("#main").get_attribute("src")
        page.keyboard.press("ArrowLeft")
        assert "dusk-bend" in page.locator("#original").get_attribute("href")
        page.keyboard.press("ArrowRight")
        assert "aurora-isles" in page.locator("#original").get_attribute("href")
        assert not errors
        browser.close()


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
