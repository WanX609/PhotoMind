"""Drive a real local browser against a live document. No server or user profile is reused."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import urlsplit

from impasto import Canvas
from playwright.sync_api import sync_playwright


def verify_comparison(browser, errors):
    """Pick from each side, then hold a past revision while the painter keeps working."""
    doc = Canvas(120, 80)
    doc.fill("red")
    red = doc.version
    doc.fill("blue")
    with doc.viewer() as viewer:
        page = browser.new_page(viewport={"width": 1200, "height": 800})
        page.set_default_timeout(12000)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(viewer.url)
        page.wait_for_selector("#stage[data-status=committed]")
        page.locator("#compare").click()
        page.wait_for_selector("#divider:visible")
        page.locator("[data-tool=pick]").click()
        stage = page.locator("#stage")
        bounds = stage.bounding_box()

        def sample(side, rgb):
            with page.expect_response(lambda r: r.url.startswith(viewer.url + "sample?")) as req:
                stage.click(position={"x": bounds["width"] * side, "y": bounds["height"] / 2})
            picked = req.value.json()
            assert picked["rgba"] == [*rgb, 255], picked
            page.wait_for_function(
                'hex => document.querySelector("#hex").textContent === hex',
                arg="#" + bytes(rgb).hex().upper(),
            )

        sample(0.36, (255, 0, 0))
        sample(0.64, (0, 0, 255))
        page.locator("#compare").click()
        page.wait_for_selector("#divider", state="hidden")
        page.locator("#prev").click()
        page.wait_for_selector(f'#stage[data-revision="{red}"]')
        for i in range(6):
            doc.configure(name=f"Layer {i}")
        page.wait_for_function(
            'n => Number(document.getElementById("historyCount").textContent) === n',
            arg=len(doc.history()),
        )
        assert stage.get_attribute("data-revision") == red
        sample(0.64, (255, 0, 0))
        page.locator("#follow").click()
        page.wait_for_selector(f'#stage[data-revision="{doc.version}"]')
        sample(0.36, (0, 0, 255))
        page.close()


def verify_guide(page, out):
    with TemporaryDirectory() as tmp, patch.dict(os.environ, {"IMPASTO_CONFIG_DIR": tmp}):
        page.locator("#guideButton").click()
        page.wait_for_selector("#guideText:enabled")
        text = page.locator("#guideText")
        original = text.input_value()
        assert "分层" in original
        page.screenshot(path=out / "guide.png")
        text.fill("分层改稿")
        text.press("End")
        text.press("Space")
        text.press("c")
        assert text.input_value() == "分层改稿 c"
        page.locator("#guideEnabled").check()
        page.locator("#guideSave").click()
        page.wait_for_function(
            "() => document.getElementById('guideMessage').textContent.includes('已保存')"
        )
        page.reload()
        page.wait_for_selector("#stage[data-status=committed]")
        page.locator("#guideButton").click()
        page.wait_for_selector("#guideText:enabled")
        assert text.input_value() == "分层改稿 c"
        assert page.locator("#guideEnabled").is_checked()
        page.locator("#guideDefault").click()
        assert text.input_value() == original
        page.keyboard.press("Escape")
        assert not page.locator("#guideDialog").is_visible()


def run(chrome, out):
    out.mkdir(exist_ok=True, parents=True)
    doc = Canvas.open("gallery/headland.impasto")
    version = doc.version
    errors = []
    other_hosts = set()
    with doc.viewer(title="海岬", fps=20) as viewer, sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=chrome,
            headless=True,
            args=["--disable-background-networking", "--no-first-run"],
        )
        verify_comparison(browser, errors)
        page = browser.new_page(viewport={"width": 1440, "height": 944}, locale="zh-CN")
        page.set_default_timeout(30000)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on(
            "request",
            lambda r: (
                other_hosts.add(urlsplit(r.url).hostname)
                if not r.url.startswith((viewer.origin, "data:", "blob:"))
                else None
            ),
        )
        # A browser may have system-injected scripts. Independently verify the
        # actual requests initiated by the application's own script via CDP.
        cdp = page.context.new_cdp_session(page)

        def inspect_request(event):
            frames = event["initiator"].get("stack", {}).get("callFrames", [])
            if any(frame["url"] == viewer.url + "studio.js" for frame in frames):
                url = event["request"]["url"]
                if not url.startswith((viewer.url, "blob:", "data:")):
                    errors.append("studio requested an external resource")

        cdp.on("Network.requestWillBeSent", inspect_request)
        cdp.send("Network.enable")
        page.goto(viewer.url)
        page.wait_for_selector("#stage[data-status=committed]")
        page.wait_for_selector('.cell[style*="blob:"]')
        page.locator("#overview").evaluate("img => img.decode()")
        assert page.locator("#layers .row").count() == len(doc.layers())
        page.screenshot(path=out / "studio.png")
        verify_guide(page, out)
        page.reload()
        page.wait_for_selector("#stage[data-status=committed]")
        stage = page.locator("#stage")
        bounds = stage.bounding_box()
        center = {"x": bounds["width"] / 2, "y": bounds["height"] / 2}
        page.locator("[data-tool=pick]").click()
        stage.click(position=center)
        page.wait_for_selector("#readout:visible")
        swatch = page.locator("#hex").inner_text()
        assert swatch == "#" + bytes(doc.sample(900, 600)[:3]).hex().upper(), swatch
        page.locator("#actual").click()
        assert page.locator("#zoom").inner_text() == "100%"
        page.locator("#fit").click()
        page.locator("#layers .eye").first.click()
        page.wait_for_selector("#layers .row.off")
        assert doc.layers()[-1]["visible"]
        page.locator("#reset").click()
        page.wait_for_selector("#layers .row.off", state="detached")
        page.locator("#compare").click()
        page.wait_for_selector("#divider:visible")
        page.locator("#historyTab").click()
        page.locator("#prev").click()
        last = doc.history(limit=2)[0]["id"]
        page.wait_for_selector(f'#stage[data-revision="{last}"]')
        page.screenshot(path=out / "compare.png")
        assert doc.version == version
        page.locator("#compare").click()
        page.wait_for_selector("#divider", state="hidden")
        page.locator("#play").click()
        page.wait_for_selector(f'#stage[data-revision="{version}"]')
        page.wait_for_selector("#follow:disabled")
        page.locator("#layersTab").click()
        try:
            with doc.batch("草稿"):
                doc.fill("slategray")
                page.wait_for_selector("#stage[data-status=preview]")
                raise ArithmeticError("cancel")
        except ArithmeticError:
            pass
        page.wait_for_selector("#stage[data-status=rollback]")
        with doc.batch("绘画中"):
            doc.stroke([(250, 250), (1100, 810)], "coral", 40)
            page.wait_for_selector("#stage[data-status=preview]")
            page.screenshot(path=out / "live.png")
        page.wait_for_selector(f'#stage[data-revision="{doc.version}"]')
        page.close()
        doc.undo()
        page = browser.new_page(viewport={"width": 390, "height": 844}, locale="zh-CN")
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(viewer.url)
        page.wait_for_selector("#stage[data-status=committed]")
        assert page.locator("aside").is_hidden()
        assert page.locator("#stage").get_attribute("data-revision") == version
        assert page.evaluate("document.body.scrollWidth <= innerWidth")
        page.screenshot(path=out / "phone.png")
        page.locator("#guideButton").click()
        page.wait_for_selector("#guideText:enabled")
        assert page.evaluate("document.getElementById('guideDialog').scrollWidth <= innerWidth")
        page.screenshot(path=out / "guide-phone.png")
        page.locator("#guideClose").click()
        page.locator("#side").click()
        assert page.locator("aside").is_visible()
        result = {
            "browser": browser.version,
            "width": 1440,
            "phone": 390,
            "sample": swatch,
            "split_and_pinned_pixels": "verified",
            "reconnected_to_original": doc.version == version,
            "other_browser_hosts": sorted(other_hosts),
            "errors": errors,
        }
        browser.close()
        assert not errors, errors
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return result


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument(
        "--chrome",
        default=os.getenv("CHROME_BIN") or r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    )
    args.add_argument("--output", type=Path, default=Path(".artifacts/viewer"))
    options = args.parse_args()
    run(options.chrome, options.output)
