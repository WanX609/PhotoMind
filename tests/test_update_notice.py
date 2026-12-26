"""Test the Windows notice with an isolated feed and a real browser profile."""

import json
from pathlib import Path

import pytest

from benchmarks.editor_events import CHROME, ROOT, bundle


def test_release_notice(tmp_path, monkeypatch):
    with monkeypatch.context() as scoped:
        scoped.setenv("IMPASTO_LIVE", "0")
        from desktop import build

    monkeypatch.setattr(build, "HERE", tmp_path)
    path = tmp_path / "releases.win.json"
    name = "PhotoMind.Studio-2.0.0-full.nupkg"
    path.write_text(json.dumps({"Assets": [{"FileName": name}, {"FileName": "old"}]}))
    original = path.read_bytes()
    folder = tmp_path / "notices"
    folder.mkdir()
    note = folder / "2.0.0.txt"
    note.write_text("升级\nUpgrade", encoding="utf8")
    build.add_update_notice(tmp_path, "2.1.0")
    assert path.read_bytes() == original
    build.add_update_notice(tmp_path, "2.0.0")
    target, old = json.loads(path.read_bytes())["Assets"]
    assert target["NotesMarkdown"] == "PhotoMind:important\n升级\nUpgrade"
    assert "NotesMarkdown" not in old
    note.write_text("x" * 221 + "\nUpgrade")
    with pytest.raises(ValueError):
        build.add_update_notice(tmp_path, "2.0.0")


def test_notice_once(tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    if not Path(CHROME).is_file():
        pytest.skip("Set CHROME_BIN for Windows notification checks.")
    with playwright.sync_playwright() as system:
        browser = system.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(error.stack))
        page.set_default_timeout(3000)
        page.goto(bundle(tmp_path / "ui.html"))

        def check(**options):
            page.reload()
            page.add_script_tag(path=ROOT / "desktop/updates.js")
            page.add_style_tag(path=ROOT / "desktop/desktop.css")
            page.evaluate(
                """options=>{
                document.documentElement.lang='en'
                $('#head').innerHTML='<button class="updateNotice"><span></span></button>'
                window.calls=[]
                // The browser-only studio omits desktop settings.
                connection=section=>calls.push(section)
                window.ui=createUpdateUI(async (_,doc,{action})=>{
                  calls.push(action)
                  return {latest:'2.0.0',official:true,automatic:true,...options}
                })
                ui.start()
                }""",
                {"notice": "PhotoMind:important\n升级\nUpgrade <img>", **options},
            )
            page.wait_for_function("calls.includes('startup')")
            return page.locator(".updateCard")

        for options in ({"automatic": False}, {"official": False}, {"notice": "normal"}):
            assert not check(**options).count()
        card = check()
        assert card.locator("p").inner_text() == "Upgrade <img>"
        card.locator("button").first.click()
        assert not check().count()
        check(latest="2.1.0").locator("button").last.click()
        assert not errors
        assert page.evaluate("calls") == ["status", "startup", "updates", "download"]
        check(latest="2.2.0").locator("button").nth(1).click()
        assert page.evaluate("calls") == ["status", "startup", "updates", "release"]
        check(latest="2.3.0", prepared=True).locator("button").last.click()
        assert page.evaluate("calls") == ["status", "startup", "updates"]
        assert not errors
        browser.close()
