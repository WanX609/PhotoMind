"""Time synchronous editor events in headless Chrome. Requires optional Playwright."""

import argparse
import json
import os
import re
import statistics
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UI = Path("prototypes/studio")
CHROME = os.getenv("CHROME_BIN") or r"C:\Program Files\Google\Chrome\Application\chrome.exe"


def bundle(target, revision=None):
    """Assemble the editor without gallery images or replay data."""

    def load(name):
        if revision:
            return subprocess.check_output(
                ["git", "show", f"{revision}:{UI.as_posix()}/{name}"], cwd=ROOT
            ).decode("utf8")
        return (ROOT / UI / name).read_text(encoding="utf8")

    page = load("template.html")
    # Keep timing historical revisions that predate the optional UI catalog.
    if "{{english}}" in page:
        page = page.replace("{{english}}", load("locales/en.json").replace("<", r"\u003c"))
    for name in re.findall(r"\{\{([\w-]+\.(?:js|css))\}\}", page):
        page = page.replace("{{" + name + "}}", load(name))
    target.write_text(
        page.replace("{{samples}}", "[]").replace("{{replays}}", "[]"), encoding="utf8"
    )
    return target.as_uri()


EVENTS = """(n)=>{
    const v=$('#viewport'),r=v.getBoundingClientRect(),bar=$('.status'), rail=$('.rail')
    const send=(kind,x,y)=>v.dispatchEvent(new PointerEvent(kind,{pointerType:'mouse',pointerId:3,
        button:1,bubbles:true,clientX:r.left+x,clientY:r.top+y}))
    const prev=v.setPointerCapture
    v.setPointerCapture=()=>{}
    const times=[],replaced=[],sizes=[],buttons=[]
    for(let j=0;j<6;j++){
        run('fit')
        let swaps=0,old=bar.firstElementChild,start=performance.now()
        send('pointerdown',240,220)
        for(let i=0;i<n;i++){
            send('pointermove',240+(i%50),220+Math.sin(i*.2)*20)
            if(old!==bar.firstElementChild){swaps++; old=bar.firstElementChild}
        }
        send('pointerup',240,220)
        const cost=performance.now()-start
        if(j){times.push(+cost.toFixed(2));replaced.push(swaps)}
        old=rail.firstElementChild;swaps=0;start=performance.now()
        for(let i=0;i<60;i++){
            v.dispatchEvent(new KeyboardEvent('keydown',{key:i%2?'[':']',bubbles:true}))
            if(old!==rail.firstElementChild){swaps++;old=rail.firstElementChild}
        }
        if(j){sizes.push(+(performance.now()-start).toFixed(2));buttons.push(swaps)}
    }
    v.setPointerCapture=prev
    return {pan_ms:times,footer_replacements:replaced,resize_ms:sizes,rail_replacements:buttons}
}"""


def main():
    from playwright.sync_api import sync_playwright

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", help="Git commit of the prior version of the UI")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with sync_playwright() as playwright, tempfile.TemporaryDirectory() as d:
        pages = {"after": bundle(Path(d) / "new.html")}
        order = ["after"]
        if args.baseline:
            prior = subprocess.check_output(
                ["git", "rev-parse", "--verify", "--end-of-options", args.baseline + "^{commit}"],
                cwd=ROOT,
                text=True,
            ).strip()
            pages["before"] = bundle(Path(d) / "old.html", prior)
            order = ["before", "after", "after", "before"]
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        win = browser.new_page(viewport={"width": 1440, "height": 900})
        errors = []
        win.on("pageerror", lambda exc: errors.append(str(exc)))
        results = {key: [] for key in pages}
        for key in order:
            win.goto(pages[key])
            win.evaluate("create('手感',640,400,'白色')")
            data = win.evaluate(EVENTS, 180)
            assert not errors, errors
            results[key].append(data)
            print(key, {k: statistics.median(v) for k, v in data.items()})
        browser.close()
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(results, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    main()
