"""Offline contracts for English, optional signed language packs and Mac resources."""

import json
import plistlib
import re
import subprocess
import sys

import pytest

from macos.package import localizations
from scripts.check_locales import PLUGINS, ROOT, STUDIO, audit, catalog_changes, read
from scripts.pack_plugin import build


def source(folder, **changes):
    manifest = {
        "api": 2,
        "id": "photomind.languages",
        "name": "日本語",
        "description": "UI",
        "version": "1.0.0",
        "languages": ["ja"],
        **changes,
    }
    (folder / "manifest.json").write_text(json.dumps(manifest), "utf8")
    (folder / "languages").mkdir()
    path = folder / "languages/ja.json"
    path.write_text('{"{0} of {1}": "{1} 件中 {0} 件"}', "utf8")
    return path


def test_host_catalogs():
    counts = audit(complete=True)
    assert counts["en"] == counts["ja"] == counts["ko"] > 0


@pytest.mark.parametrize("tag", ["", "ja", "ko"])
def test_offline_fixture(tmp_path, tag):
    file = PLUGINS / ("photomind.languages" + (f".{tag}" if tag else "") + ".pmpack")
    assert file.stat().st_size <= 256 * 1024
    envelope = read(file)
    assert envelope["signature"]
    payload = envelope["package"]
    assert set(payload) == {"manifest", "translations"}
    assert set(payload["translations"]) == ({tag} if tag else {"ja", "ko"})
    source(tmp_path, **payload["manifest"])
    if tag == "ko":
        (tmp_path / "languages/ja.json").unlink()
    for code, table in payload["translations"].items():
        (tmp_path / f"languages/{code}.json").write_text(json.dumps(table), "utf8")
    assert json.loads(build(tmp_path))["package"] == payload


def test_partial_catalog_with_reordered_placeholders(tmp_path):
    source(tmp_path)
    compiled = json.loads(build(tmp_path))["package"]
    assert compiled["translations"]["ja"] == {"{0} of {1}": "{1} 件中 {0} 件"}


def test_translation_queue_keeps_drafts_and_excludes_english_plurals(tmp_path):
    draft = tmp_path / "ja.json"
    draft.write_bytes(b"{}")
    template = catalog_changes(draft)
    assert template["translated"] == 0
    assert template["missing"]["图层 {0}"] == "Layer {0}"
    assert not any(k.endswith("#one") for k in template["missing"])
    original = '{"图层 {0}":"レイヤー {0}","旧菜单":"以前のメニュー"}'.encode()
    draft.write_bytes(original)
    args = [sys.executable, ROOT / "scripts/check_locales.py", "--catalog", draft]
    result = subprocess.run(args, capture_output=True, check=True)
    changes = json.loads(result.stdout)
    assert changes["translated"] == 1
    assert changes["obsolete"] == ["旧菜单"]
    assert "图层 {0}" not in changes["missing"]
    assert changes["missing"]["打开工程…"] == template["missing"]["打开工程…"]
    strict = subprocess.run([*args, "--complete"], check=False, capture_output=True)
    assert strict.returncode == 1 and json.loads(strict.stdout) == changes
    assert draft.read_bytes() == original
    draft.write_text('{"图层 {0}":"レイヤー {1}"}', "utf8")
    with pytest.raises(ValueError, match="placeholder"):
        catalog_changes(draft)


def test_mac_new_keys_fall_back_to_the_english_swiftui_label(tmp_path, monkeypatch):
    monkeypatch.setattr("macos.package.ROOT", tmp_path)
    (tmp_path / "macos").mkdir()
    (tmp_path / "desktop").mkdir()
    (tmp_path / "desktop/layer-notices.json").write_text("{}", "utf8")
    (tmp_path / "plugins").mkdir()
    keys = {"Open": "打开", "New label {0}": "新增标签 {0}"}
    (tmp_path / "macos/strings.json").write_text(json.dumps(keys), "utf8")
    tables = {"ja": {"打开": "開く"}, "ko": {"打开": "열기"}}
    for code, table in tables.items():
        pack = {"package": {"translations": {code: table}}}
        (tmp_path / f"plugins/photomind.languages.{code}.pmpack").write_text(
            json.dumps(pack), "utf8"
        )
    localizations(tmp_path)
    for code, table in tables.items():
        strings = plistlib.loads((tmp_path / f"{code}.lproj/Localizable.strings").read_bytes())
        assert strings == {"Open": table["打开"], "New label {0}": "New label {0}"}


@pytest.mark.parametrize(
    "change",
    [
        {"id": "example.unsigned"},
        {"languages": ["ja", "ja"]},
        {"languages": ["ja", "ko"]},
        {"languages": ["../ja"]},
        {"languages": []},
        {"languages": ["en"]},
        {"languages": ["zh-CN"]},
        {"permissions": []},
        {"view": "live.status", "permissions": ["live.read"]},
        {"commands": [{"name": "test", "text": "ignored"}]},
        {"swatches": ["#001122"]},
    ],
)
def test_pack_cannot_request_other_capabilities(tmp_path, change):
    source(tmp_path, **change)
    with pytest.raises(ValueError):
        build(tmp_path)


@pytest.mark.parametrize(
    "data",
    [
        "{}",
        "[]",
        '{"A":"translated","\\u0041":"again"}',
        '{"A":null}',
        '{"A":"  "}',
        '{"A":{"nested":"text"}}',
        '{"{0}":"{1}"}',
        '{"{0} {0}":"{0}"}',
        '{"{0}":"{0} {0}"}',
        '{"A":"{}"}',
        '{"A":"<script>"}',
        '{"A":"&gt;"}',
        '{"A":"\\u202etxt.exe"}',
        '{"A":"hidden\\nline"}',
        '{"A":"bad|*.png"}',
        '{"A":"\\u0000"}',
        json.dumps({"label": "🍀" * 1025}),
        json.dumps({str(i): str(i) for i in range(4097)}),
        json.dumps({str(i): "x" * 1024 for i in range(256)}),
    ],
)
def test_reject_ambiguous_or_invalid_text(tmp_path, data):
    source(tmp_path).write_text(data, "utf8")
    with pytest.raises(ValueError):
        build(tmp_path)


def test_data_only_pack_rejects_unexpected_payload(tmp_path):
    path = source(tmp_path)
    path.with_name("ko.json").write_text("{}", "utf8")
    with pytest.raises(ValueError):
        build(tmp_path)
    path.with_name("ko.json").unlink()
    (tmp_path / "worker.js").write_text("function render() {}", "utf8")
    with pytest.raises(ValueError):
        build(tmp_path)


def test_mac_resources_are_a_small_complete_subset(tmp_path):
    localizations(tmp_path)
    keys = read(ROOT / "macos/strings.json")
    keys.update(read(ROOT / "desktop/layer-notices.json"))
    english = read(STUDIO / "locales/en.json")
    assert set(keys.values()) <= english.keys()
    swift = (ROOT / "macos/PhotoMind.swift").read_text("utf8")
    labels = re.findall(
        r'(?:Button|Text|Label|TextField|ColorPicker|Menu|Picker|localized|help)\("([^"\\]+)"',
        swift,
    )
    assert set(labels) - {"PhotoMind"} <= keys.keys()
    assert not list(tmp_path.rglob("*.pmpack"))
    for code, title in [
        ("en", "Open Project…"),
        ("zh-Hans", "打开工程…"),
        ("ja", "プロジェクトを開く…"),
        ("ko", "프로젝트 열기…"),
    ]:
        path = tmp_path / f"{code}.lproj/Localizable.strings"
        strings = plistlib.loads(path.read_bytes())
        assert strings.keys() == keys.keys()
        assert strings["Open Project…"] == title
        assert "{0}" in strings["Layer {0}"]
        assert path.stat().st_size < 16384
