"""Check the browser presentation and the coordinates sent back to the real renderer."""

import io
import os
from pathlib import Path

import pytest
from impasto import Canvas
from PIL import Image


def test_select_reference_mirror_and_hold(tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    chrome = os.getenv("CHROME_BIN") or r"C:\Program Files\Google\Chrome\Application\chrome.exe"
    if not Path(chrome).is_file():
        pytest.skip("Set CHROME_BIN to run the studio browser check.")
    c = Canvas(120, 90)
    with c.edit("first red"):
        c.fill("#ff0000")
    c.fill("lime")
    with c.edit("right blue"), c.selection((60, 0, 120, 90)):
        c.fill("blue")
    path = tmp_path / "old.impasto"
    c.save(path)
    original = path.read_bytes()
    with c.viewer() as v, playwright.sync_playwright() as system:
        browser = system.chromium.launch(executable_path=chrome, headless=True)
        page = browser.new_page(viewport={"width": 1140, "height": 720})
        page.set_default_timeout(20000)
        errors = []
        frames = []
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.on(
            "request",
            lambda r: frames.append(r.url) if r.url.startswith(v.url + "frame.png") else None,
        )
        page.goto(v.url)
        page.locator("#stage[data-frame]").wait_for()
        page.locator("#historyTab").click()
        page.locator("#history .reference").nth(2).click()
        page.locator("#divider").wait_for()
        assert page.locator("#beforeLabel").text_content() == "first red"
        assert len(frames) == 2

        def pixels():
            image = Image.open(io.BytesIO(page.locator("#paper").screenshot())).convert("RGB")
            return [image.getpixel((int(image.width * x), image.height // 2)) for x in (0.18, 0.82)]

        red, green, blue = (255, 0, 0), (0, 255, 0), (0, 0, 255)
        assert pixels() == [red, blue]
        page.keyboard.press("m")
        assert pixels() == [red, green]
        page.keyboard.down("b")
        assert pixels() == [red, red]
        page.keyboard.up("b")
        assert pixels() == [red, green]
        page.keyboard.press("v")
        for c1 in pixels():
            assert max(c1) - min(c1) <= 1
        page.keyboard.press("v")
        for c2 in pixels():
            assert min(abs(c2[0] - v) for v in [0, 64, 128, 191, 255]) <= 1
        page.keyboard.press("i")
        rect = page.locator("#paper").bounding_box()
        for x, code in [(0.8, "#00FF00"), (0.2, "#FF0000")]:
            page.mouse.click(rect["x"] + x * rect["width"], rect["y"] + 0.5 * rect["height"])
            page.wait_for_function(
                "code => document.querySelector('#hex').textContent === code", arg=code
            )
        page.keyboard.press("c")
        page.locator("#divider").wait_for(state="hidden")
        assert len(frames) == 2
        page.keyboard.press("v")
        assert pixels() == [blue, green]
        page.set_viewport_size({"width": 370, "height": 650})
        page.locator("aside").wait_for(state="hidden")
        page.locator("#side").click()
        page.locator("#history .reference").nth(2).click()
        page.locator("aside").wait_for(state="hidden")
        page.locator("#divider").wait_for()
        assert not errors
        browser.close()
    assert path.read_bytes() == original
