"""Optional browser validation of the complete study page including its three videos."""

import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright

parser = argparse.ArgumentParser()
parser.add_argument("target", help="HTTPS page URL or local HTML file")
parser.add_argument("screens", type=Path, help="Dedicated directory for report screenshots")
args = parser.parse_args()
base = args.screens
base.mkdir(parents=True, exist_ok=True)
url = (
    args.target
    if args.target.startswith("https://")
    else Path(args.target).resolve(strict=True).as_uri()
)
errors = []
with sync_playwright() as pl:
    browser = pl.chromium.launch(headless=True, channel="chrome")
    page = browser.new_page(viewport={"width": 1510, "height": 970}, accept_downloads=False)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on(
        "response",
        lambda r: (
            errors.append(str(r.status) + " " + r.url[:120])
            if r.status >= 400 and not r.url.endswith("favicon.ico")
            else None
        ),
    )
    page.goto(url, wait_until="load", timeout=90000)
    print("Load", url, errors, flush=True)
    page.set_default_timeout(12000)

    def photos():
        page.wait_for_function(
            "() => document.querySelectorAll('#grid img').length===4 && [...document.querySelectorAll('#grid img, #details img')].every(i=>i.naturalWidth>0 && i.complete)",
            timeout=45000,
        )

    photos()
    page.screenshot(path=str(base / "report-top.png"))
    page.locator("#scores").scroll_into_view_if_needed()
    page.screenshot(path=str(base / "report-scores.png"))
    page.locator("#performance").evaluate("e=>e.scrollIntoView()")
    page.screenshot(path=str(base / "report-times.png"))
    n = page.locator("#rounds button").count()
    print("Rounds", n, flush=True)
    assert n == 3
    assert page.locator("#tradeoffs article").count() == 3
    assert page.locator("#decisions h3").count() >= 1
    assert page.locator("#bundles a").count() >= 13
    for i in range(n):
        page.locator("#rounds button").nth(i).click()
        for s in range(4):
            page.locator("#stages button").nth(s).click()
            photos()
            assert page.locator("#grid .frame").count() == 4
        assert (
            page.locator(".mirror button[aria-pressed=true]").all_inner_texts()
            == [f"第{i + 1}轮"] * 3
        )
        page.locator("#play").click()
        page.wait_for_function("document.getElementById('reel').currentTime>0.10", timeout=40000)
        assert page.locator("#reel").evaluate("v=>v.duration===22 && v.videoWidth===1536")
        page.locator("#reel").evaluate("v=>{v.currentTime=20;v.pause()}")
        page.wait_for_function("!document.getElementById('reel').seeking")
        page.screenshot(path=str(base / f"report-reel-{i + 1}.png"))
        page.keyboard.press("Escape")
        page.wait_for_function("!document.getElementById('reel').hasAttribute('src')")
    page.locator("#grid .frame").nth(2).click()
    assert page.locator("#viewImage").is_visible()
    page.keyboard.press("Escape")
    page.locator("#blind").click()
    assert not page.locator("#findings").is_visible()
    assert not page.locator("#play").is_visible()
    assert "PhotoMind" not in page.locator("#grid").inner_text()
    page.locator("#votes button").first.click()
    page.locator("#reveal").click()
    assert "构图选了" in page.locator("#personalResult").inner_text()
    limit = page.locator("#limit")
    limit.press("Home")
    assert page.locator(".waiting").count() == 3
    limit.press("End")
    assert page.locator("#perDollar img").count() == 4
    assert page.locator(".waiting").count() == 0
    page.locator("#perDollar .frame").last.click()
    assert page.locator("#viewTitle").inner_text() == "Klad · 成稿"
    page.keyboard.press("Escape")
    page.locator("#spots button").nth(1).click()
    page.locator("#zoom").press("ArrowRight")
    assert page.locator("#zoom").input_value() == "4.5"
    page.locator(".tile").first.press("ArrowLeft")
    assert "自选位置" in page.locator("#region").inner_text()
    page.locator("#wipe").press("ArrowRight")
    assert (
        page.locator(".wipe").first.evaluate(
            "e=>getComputedStyle(e).getPropertyValue('--position').trim()"
        )
        == "49%"
    )
    page.locator("#differenceMode button").last.click()
    assert not page.locator("#wipe").is_visible()
    page.locator(".mask").first.scroll_into_view_if_needed()
    page.wait_for_function(
        "[...document.querySelectorAll('.mask')].every(i=>i.naturalWidth===1200 && i.naturalHeight===800)"
    )
    page.screenshot(path=str(base / "report-diff.png"))
    page.locator("#differenceMode button").first.click()
    assert page.locator("#wipe").input_value() == "49"
    for width in (1280, 990, 800, 440, 360):
        page.set_viewport_size({"width": width, "height": 930})
        page.evaluate("window.scrollTo(0,0)")
        assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth"), width
        if width == 440:
            page.screenshot(path=str(base / "report-mobile.png"))
    assert not errors, errors
    print("Passed", page.locator("table").count(), "tables", flush=True)
    page.set_viewport_size({"width": 1400, "height": 900})
    page.goto(url + "?blind=1#gallery", wait_until="load", timeout=90000)
    photos()
    assert not page.locator("#findings").is_visible()
    assert page.locator("#grid").get_by_text("作品 A", exact=False).count() >= 1
    choices = []
    for i in range(n):
        page.locator("#rounds button").nth(i).click()
        photos()
        assert not page.locator("#play").is_visible()
        page.locator("#votes button").nth(i).click()
        choices.append(page.evaluate("i=>names[order[i]]", i))
    page.locator("#rounds button").first.click()
    assert page.locator("#votes button").first.get_attribute("aria-pressed") == "true"
    page.locator("#reveal").click()
    rows = page.locator("#personalResult").text_content().splitlines()
    assert len(rows) == n and all(
        "构图选了 " + choice in row for choice, row in zip(choices, rows)
    ), rows
    print("Direct blind link and all per-round choices passed", flush=True)
    assert not errors, errors
    browser.close()
