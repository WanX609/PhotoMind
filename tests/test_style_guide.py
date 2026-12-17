"""Local notes are available on demand and never become project data."""

import json
import os
from pathlib import Path

import pytest
from impasto import Canvas, guide, guide_topics, painting_guide, reference
from impasto.bridge import compact_reference
from impasto.cli import invoke
from impasto.styles import NOTES


@pytest.fixture(autouse=True)
def local_config(monkeypatch, tmp_path):
    monkeypatch.setenv("IMPASTO_CONFIG_DIR", str(tmp_path))
    return tmp_path / "guide.json"


def test_only_requested_note_is_shared(local_config):
    assert painting_guide() == ""
    index = {key: title for key, (title, _) in NOTES.items()}
    assert guide_topics() == invoke("guide", {"list": True})["topics"] == index
    assert reference("guides") == {"guides": index}
    for key, (_, text) in NOTES.items():
        assert painting_guide(key) == text
        assert reference("guide:" + key) == {"guide:" + key: text}
        assert invoke("guide", {"topic": key}) == {"painting_guide": text}
    assert not local_config.exists()
    for bad in ("", "missing", ["oil"]):
        with pytest.raises(ValueError, match="unknown guide topic"):
            painting_guide(bad)


def test_one_typo_does_not_discard_other_lookups():
    data = reference("guide:graphite", "hatch", "stroke", "guide:ovrpaint")
    assert data["guide:graphite"] == painting_guide("graphite")
    assert data["stroke"]["action"]
    assert "guide:hatching" in data["hatch"]["try"]
    assert "guide:overpaint" in data["guide:ovrpaint"]["try"]
    with pytest.raises(ValueError):
        reference("stroke", "_node")
    with pytest.raises(ValueError, match="guide:watercolor"):
        reference("guide:watercolour")
    assert reference("path")["path"] == reference()["units"]
    assert reference("index")["index"] == compact_reference()


def test_legacy_updates_preserve_topics_and_resets_remove_overrides(local_config):
    old = {"enabled": True, "text": "分层修改"}
    local_config.write_text(json.dumps(old), encoding="utf8")
    assert guide.settings() == old
    guide.save_topic("oil", {"enabled": False, "text": "局部提亮"})
    guide.save_topic("my-ink", {"title": "水墨", "enabled": True, "text": "保留纸白"})
    assert "oil" not in guide_topics() and painting_guide("oil") == ""
    assert guide_topics()["my-ink"] == "水墨"
    assert painting_guide("my-ink") == "保留纸白"
    assert guide.editor_settings()["topics"]["oil"]["text"] == "局部提亮"
    for response in (compact_reference(), reference(), invoke("guide", {})):
        assert response["painting_guide"] == old["text"]
        assert "保留纸白" not in str(response) and "局部提亮" not in str(response)
    general = old | {"enabled": False}
    assert guide.save_settings(general) == general
    assert painting_guide() == "" and painting_guide("my-ink") == "保留纸白"
    guide.save_topic("oil", {"enabled": True, "text": NOTES["oil"][1]})
    guide.save_topic("my-ink", None)
    assert guide.settings() == general
    assert painting_guide("oil") == NOTES["oil"][1]


def test_corrupt_notes_fail_closed(local_config):
    local_config.write_text('{"enabled":true,"text":"private","topics":[]}', encoding="utf8")
    assert painting_guide() == painting_guide("oil") == ""
    assert guide_topics() == {}
    with pytest.raises(ValueError, match="invalid topics"):
        guide.editor_settings()


def test_studio_note_drafts_and_custom_entry():
    playwright = pytest.importorskip("playwright.sync_api")
    chrome = os.getenv("CHROME_BIN") or r"C:\Program Files\Google\Chrome\Application\chrome.exe"
    if not Path(chrome).is_file():
        pytest.skip("Set CHROME_BIN to run the studio browser check.")
    with Canvas(48, 48).viewer() as viewer, playwright.sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome, headless=True)
        page = browser.new_page(viewport={"width": 320, "height": 568})
        page.set_default_timeout(8000)
        page.goto(viewer.url)
        topic = page.locator("#guideTopic")
        text = page.locator("#guideText")
        page.locator("#guideButton").click()
        text.fill("通用草稿")
        topic.select_option("oil")
        text.fill("油画草稿")
        page.locator("#guideClose").click()
        page.locator("#guideButton").click()
        assert text.input_value() == "油画草稿"
        page.locator("#guideDefault").click()
        assert text.input_value() == NOTES["oil"][1]
        page.locator("#guideNew").click()
        assert not page.locator("#guideEnabled").is_checked()
        page.locator("#guideName").fill("<b>彩铅</b>")
        text.fill("从浅色画起")
        page.locator("#guideSlug").fill("oil")
        assert page.locator("#guideSave").is_disabled()
        page.locator("#guideSlug").fill("constructor")
        page.locator("#guideEnabled").check()
        page.locator("#guideSave").click()
        page.locator("#guideMessage").get_by_text("已保存到本机").wait_for()
        assert painting_guide("constructor") == "从浅色画起"
        assert guide.settings()["text"] == guide.DEFAULT
        assert page.locator("#guideDialog b").count() == 0
        assert page.locator("#guideDialog").evaluate("d => d.scrollWidth <= d.clientWidth")
        topic.select_option("")
        assert text.input_value() == "通用草稿"
        page.reload()
        page.locator("#guideButton").click()
        topic.select_option("constructor")
        assert text.input_value() == "从浅色画起"
        page.once("dialog", lambda dialog: dialog.accept())
        page.locator("#guideDelete").click()
        page.locator("#guideMessage").get_by_text("已删除").wait_for()
        assert "constructor" not in guide_topics()
        browser.close()
