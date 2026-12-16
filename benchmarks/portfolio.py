"""Open the offline portfolio in a fresh browser and check all paintings and download links."""

import argparse
import hashlib
import json
import os
from pathlib import Path
from zipfile import ZipFile

from playwright.sync_api import sync_playwright


def check(folder, chrome, output):
    output.mkdir(exist_ok=True, parents=True)
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    hashes = manifest["sha256"]
    rows = manifest["works"]
    archive = folder.with_name(folder.name + ".zip")
    with ZipFile(archive) as data:
        for name, expected in hashes.items():
            assert hashlib.sha256(data.read(name)).hexdigest() == expected
            assert hashlib.sha256((folder / name).read_bytes()).hexdigest() == expected
    failures = []
    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=chrome,
            headless=True,
            args=["--disable-background-networking", "--no-first-run"],
        )
        page = browser.new_page(
            viewport={"width": 1440, "height": 946}, locale="zh-CN", offline=True
        )
        page.on("pageerror", lambda err: failures.append(str(err)))
        page.goto((folder / "index.html").resolve().as_uri())
        page.set_default_timeout(12000)
        page.wait_for_function("document.querySelectorAll('.thumb').length === 6")
        for i, work in enumerate(rows):
            page.locator(".thumb").nth(i).click()
            page.locator("#hero").evaluate("async img => await img.decode()")
            assert page.locator("#title").inner_text() == work["title"]
            assert (
                page.locator('.thumb[aria-current="true"]').get_attribute("aria-label")
                == work["title"]
            )
            assert page.locator("#hero").evaluate(
                "img => [img.naturalWidth,img.naturalHeight]"
            ) == [work["width"], work["height"]]
            assert page.locator("#hero").evaluate("img => img.getBoundingClientRect().height > 400")
            for ext in ("impasto", "png", "psd", "ora"):
                elem = page.locator("#original" if ext == "impasto" else "#" + ext)
                ref = "art/" + work["key"] + "." + ext
                assert elem.get_attribute("href") == ref
                if not i:
                    if ext == "png":
                        with page.expect_popup() as window:
                            elem.click()
                        original = window.value
                        original.wait_for_load_state()
                        assert original.url == (folder / ref).resolve().as_uri()
                        assert original.locator("img").evaluate(
                            "img => [img.naturalWidth,img.naturalHeight]"
                        ) == [work["width"], work["height"]]
                        original.close()
                        continue
                    with page.expect_download() as download:
                        elem.click()
                    target = download.value
                    assert target.suggested_filename == Path(ref).name
                    assert hashlib.sha256(target.path().read_bytes()).hexdigest() == hashes[ref]
                    target.delete()
        page.keyboard.press("ArrowRight")
        assert page.locator("#title").inner_text() == rows[0]["title"]
        page.locator("#previous").click()
        assert page.locator("#title").inner_text() == rows[-1]["title"]
        page.locator("#next").click()
        page.locator("#hero").evaluate("async img => await img.decode()")
        for width, height in ((1440, 946), (390, 844), (320, 720)):
            page.set_viewport_size({"width": width, "height": height})
            assert page.evaluate("document.body.scrollWidth<=innerWidth")
            page.screenshot(path=output / f"gallery-{width}.png", full_page=True)
        browser.close()
    assert not failures, failures
    print(
        len(rows),
        "offline works,",
        len(hashes),
        "verified files, 3 downloads, original PNG and 3 viewports",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--folder", type=Path, default=Path(".artifacts/Impasto-Gallery"))
    parser.add_argument(
        "--chrome",
        default=os.getenv("CHROME_BIN") or r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    )
    parser.add_argument("--output", type=Path, default=Path(".artifacts/portfolio-check"))
    args = parser.parse_args()
    check(args.folder, args.chrome, args.output)
