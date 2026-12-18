"""The portable viewer only needs a local verified ZIP, never artist code."""

import hashlib
import io
import json
import os
from pathlib import Path
from zipfile import ZipFile

import pytest
from PIL import Image

from scripts.studies import ROOT, create, review


@pytest.fixture
def rounds(tmp_path):
    _, _, evidence, _ = create(tmp_path, "test-study")
    package = tmp_path / "experiments/projects/test-study.zip"
    package.parent.mkdir(exist_ok=True)
    config = json.loads((ROOT / "experiments/evidence/long-studio/review.json").read_text("utf8"))
    config["scenes"] = config["scenes"][:1]
    config["scenes"][0]["name"] = "雨 <script>留稿</script>"
    (evidence / "review.json").write_text(json.dumps(config), encoding="utf8")
    records = {}
    with ZipFile(package, "w") as z:
        for i, arm in enumerate(config["tracks"]):
            steps = []
            for n in range(1, 7):
                use_base = arm == "same" and n <= 3
                im = Image.new("RGBA", (864, 576), (0 if use_base else i * 15, n * 21, 120, 255))
                steps.append({"step": n, "rgba_sha256": hashlib.sha256(im.tobytes()).hexdigest()})
                if not use_base:
                    buf = io.BytesIO()
                    im.save(buf, "PNG")
                    folder = f"train-{arm}/" if n <= 3 else f"train-{arm}/next/"
                    z.writestr(folder + f"{n:02}.png", buf.getvalue())
            records["train-" + arm] = {"steps": steps}
        z.writestr("unused.py", "raise RuntimeError()")
    (evidence / "replay.json").write_text(json.dumps(records), encoding="utf8")
    digest = hashlib.sha256(package.read_bytes()).hexdigest()
    (evidence / "package.json").write_text(json.dumps({"sha256": digest}), encoding="utf8")
    return tmp_path, package, evidence


def test_offline_rounds_only_publish_verified_pngs(rounds):
    root, package, evidence = rounds
    page = review(root, "test-study")
    assert "<script>留稿" not in page.read_text(encoding="utf8")
    assert len(list((page.parent / "frames").glob("*.png"))) == 21
    assert not (page.parent / "unused.py").exists()
    doc = json.loads((evidence / "replay.json").read_text())
    doc["train-old"]["steps"][0]["rgba_sha256"] = "wrong"
    (evidence / "replay.json").write_text(json.dumps(doc), encoding="utf8")
    with pytest.raises(ValueError, match="differs from replay"):
        review(root, "test-study")
    package.write_bytes(b"incomplete")
    with pytest.raises(ValueError, match="audited"):
        review(root, "test-study")


def test_round_reveal_hold_and_open(rounds):
    playwright = pytest.importorskip("playwright.sync_api")
    chrome = os.getenv("CHROME_BIN") or r"C:\Program Files\Google\Chrome\Application\chrome.exe"
    if not Path(chrome).is_file():
        pytest.skip("Set CHROME_BIN to run the browser check")
    root, *_ = rounds
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(executable_path=chrome, headless=True)
        page = browser.new_page()
        page.set_default_timeout(10000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(review(root, "test-study").as_uri())

        def sources():
            return page.locator("#grid img").evaluate_all("imgs=>imgs.map(i=>i.src)")

        for w, h in ((1440, 900), (320, 568)):
            page.set_viewport_size({"width": w, "height": h})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        initial = sources()
        assert len(initial) == 3 and "Impasto" not in page.locator("#grid").inner_text()
        page.locator(".star").first.click()
        page.locator("#reveal").click()
        assert sources() == initial and "Klad" in page.locator("#grid").inner_text()
        assert page.locator(".star").first.get_attribute("aria-pressed") == "true"
        page.locator(".open").first.click()
        large = page.locator("#large")
        assert large.get_attribute("src") in initial[0]
        page.keyboard.down("b")
        before = sources()
        assert before != initial and large.get_attribute("src") in before[0]
        page.keyboard.up("b")
        assert sources() == initial
        page.keyboard.press("ArrowDown")
        assert large.get_attribute("src") in initial[1]
        page.keyboard.press("ArrowLeft")
        assert sources() == before
        page.keyboard.press("Escape")
        page.locator("#modes button").last.click()
        page.locator("#timeline button").nth(2).click()
        assert len(sources()) == 2 and len(set(sources())) == 1
        assert page.locator(".hold").first.is_disabled()
        page.keyboard.press("ArrowRight")
        assert len(set(sources())) == 2
        assert not errors
        browser.close()
