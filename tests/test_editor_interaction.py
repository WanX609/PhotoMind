"""Exercise real keyboard, mouse capture and focus in the shared desktop editor UI."""

from pathlib import Path

import pytest

from benchmarks.editor_events import CHROME, bundle


@pytest.fixture
def editor(tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    if not Path(CHROME).is_file():
        pytest.skip("Set CHROME_BIN to run the editor input checks.")
    source = bundle(tmp_path / "editor.html")
    with playwright.sync_playwright() as system:
        browser = system.chromium.launch(executable_path=CHROME, headless=True)
        win = browser.new_page(viewport={"width": 1280, "height": 800})
        errors = []
        win.on("pageerror", lambda exc: errors.append(str(exc)))
        win.set_default_timeout(5000)
        win.goto(source)
        assert not errors, f"Editor failed to start: {errors}"
        win.evaluate("create('近岸',640,400,'白色')")
        win.mouse.move(405, 295)
        yield win
        browser.close()
        assert not errors


def test_brush_input_and_temporary_tools(editor):
    win, key = editor, editor.keyboard
    state = win.evaluate
    assert state("document.activeElement.id==='viewport' && !$('#cursor').hidden")
    default = state("brush")
    state("window.savedRail=$('.rail').firstElementChild")
    key.press("]")
    assert state("brush") > default
    assert state("parseFloat($('#cursor').style.width)/current.zoom") == pytest.approx(
        state("brush")
    )
    key.press("[")
    assert state("brush") == default and state("savedRail===$('.rail').firstElementChild")
    key.down("Alt")
    assert state("$('#cursor').classList.contains('sampling')")
    win.mouse.click(405, 295)
    assert state("[fg,tool,current.index]") == ["#ffffff", "pen", 0]
    key.up("Alt")
    assert state("!$('#cursor').classList.contains('sampling')")
    key.press("d")
    assert state("[fg,bg]") == ["#000000", "#ffffff"]
    key.press("Control+1")
    assert state("current.zoom") == 1
    state("window.savedFooter=$('.status').firstElementChild")
    key.down("Space")
    assert state("$('#viewport').style.cursor") == "grab"
    win.mouse.down()
    win.mouse.move(480, 330, steps=10)
    assert state("$('#viewport').style.cursor") == "grabbing"
    win.mouse.up()
    key.up("Space")
    assert state("[current.dx,current.dy,tool,current.index]") == [75, 35, "pen", 0]
    assert state("savedFooter===$('.status').firstElementChild && !$('#cursor').hidden")
    key.press("Control+0")
    assert state("current.fit && !current.dx && !current.dy")
    win.locator("#cmd").focus()
    key.type("edx ] [0")
    key.press("Escape")
    assert state("[document.activeElement.id,fg,tool,brush,current.cmd]") == [
        "viewport",
        "#000000",
        "pen",
        default,
        "edx ] [0",
    ]


def test_language_switch_preserves_the_drawing_and_local_text(editor):
    win = editor
    language = win.evaluate("uiLanguage.locale")
    next_language = "en" if language == "zh-CN" else "zh-CN"
    win.evaluate("connection('appearance')")
    win.select_option("#uiLanguage", next_language)
    win.wait_for_function("() => !document.querySelector('#languageNotice').hidden")
    assert win.evaluate("document.documentElement.lang") == language
    assert win.evaluate("tabs.some(t => t.name === '近岸' && t.w === 640)") is True
    win.reload()
    assert win.evaluate("document.documentElement.lang") == next_language
    assert win.evaluate("tr('主会话')") == ("Main session" if next_language == "en" else "主会话")
    assert win.evaluate("tr('保存「{0}」的修改？','{0} {1}')").count("{0} {1}") == 1
    win.evaluate("localStorage.setItem('photomind.ui.language', '<b>invalid</b>')")
    win.reload()
    assert win.evaluate("uiLanguage.preference") == "system"


def test_custom_keys_dispatch_real_input_and_keep_text_editing_local(editor):
    win, key = editor, editor.keyboard
    state = win.evaluate
    state("""() => {
        keymap.apply({'tool:pen':'P', undo:'Ctrl+U', blank:'N', redo:'Ctrl+Shift+U'})
        renderOptions()
    }""")
    key.press("e")
    key.press("b")
    assert state("tool") == "eraser"
    key.press("p")
    assert state("tool") == "pen"
    win.mouse.click(445, 310)
    assert state("current.index") == 1
    key.press("Control+z")
    assert state("current.index") == 1
    key.press("Control+u")
    assert state("current.index") == 0
    key.press("Control+Shift+u")
    assert state("current.index") == 1
    win.locator("#cmd").focus()
    key.type("pen")
    assert state("$('#cmd').value==='pen' && !dialog.open && tool==='pen'")
    key.press("Control+z")
    assert state("current.index") == 1
    key.press("Escape")
    key.press("n")
    assert state("dialog.open")
    key.press("Escape")
    assert state("!dialog.open")
    with pytest.raises(Exception, match="快捷键冲突"):
        state("keymap.apply({'tool:pen':'V'})")
    assert state("keymap.show('tool:pen')") == "P"


def test_cancel_restores_ink_selection_and_movement(editor):
    win, mouse, key = editor, editor.mouse, editor.keyboard
    state = win.evaluate
    image = "()=>$('#art').toDataURL()"
    blank = state(image)
    mouse.down()
    mouse.move(570, 310)
    assert state(image) != blank
    key.press("Escape")
    mouse.up()
    assert state(image) == blank and state("!gesture && !dirty(current)")
    mouse.click(465, 305)
    painted = state(image)
    assert painted != blank and state("current.index") == 1
    key.press("m")
    mouse.down()
    mouse.move(485, 400)
    assert state(image) != painted
    state("$('#viewport').dispatchEvent(new PointerEvent('pointercancel',{pointerId:gesture.id}))")
    mouse.up()
    assert state(image) == painted and state("current.index") == 1
    key.press("r")
    mouse.down()
    mouse.move(650, 450)
    mouse.up()
    selected = state("current.rect")
    assert selected and min(selected[2:]) > 0
    mouse.down()
    mouse.move(700, 495)
    key.press("Escape")
    mouse.up()
    assert state("current.rect") == selected
    key.press("Control+z")
    assert state(image) == blank
    key.press("Control+Shift+z")
    assert state(image) == painted


@pytest.fixture
def review(editor):
    """Use real editor dialogs and canvases with a deterministic native bridge."""
    win = editor
    desktop = Path(__file__).resolve().parents[1] / "desktop"
    win.add_style_tag(content=(desktop / "desktop.css").read_text("utf8"))
    source = "\n".join((desktop / name).read_text("utf8") for name in ("review.js", "versions.js"))
    win.evaluate(
        "() => {\n"
        + source.replace("export ", "")
        + """
        const p = current
        p.frame = $('#art')
        p.revision = 'base'
        p.layers.forEach(l => { l.ref = l.id===p.sel ? 'layer-1' : 'other-'+l.id })
        p.rect = [10, 15, 70, 55]
        window.calls = []
        window.valid = true
        const actions = {
            ready: () => valid, clip: () => [10, 15, 80, 70],
            handoff: () => dialog.close(),
            releaseFrame: image => { image.width = 1 },
            mutate: async (p, cmd, body) => {
                calls.push([cmd, body])
                return {revision:'next'}
            },
            send: async (cmd, doc, body) => {
                calls.push([cmd, body])
                if(cmd==='receiveStart') return {working:true}
                if(cmd==='receivePoll') return {
                    image:document.createElement('canvas'), file:'copy.photomind',
                    ticket:blocked?null:'checked',
                    report:{violations:blocked?['protected']:[],task:'<img src="x">',
                        pixels:{count:14},steps:3,layers:[],allowed:[],protect:[],notes:[]}
                }
            }
        }
        window.start = () => compose(p, actions)
        window.receiveDraft = async flag => {
            window.blocked = flag
            await receive(p, {...actions,review:{ready:actions.ready,summary}})
        }
    }"""
    )
    return win


def test_review_selection_annotations_and_protection(review):
    win = review
    win.evaluate("start()")
    win.fill("#reviewTask", "Replace title")
    win.fill("#reviewBox", "0, 0, 641, 300")
    assert win.is_disabled("#reviewAdd") and win.is_disabled("#reviewCreate")
    win.fill("#reviewBox", "0, 0, 20, 20")
    win.click("#reviewAdd")
    area = win.locator(".reviewStage canvas").bounding_box()
    win.mouse.move(area["x"] + area["width"] / 2, area["y"] + area["height"] / 2)
    win.mouse.down()
    win.mouse.move(area["x"] + area["width"] / 4, area["y"] + area["height"] / 4)
    win.mouse.up()
    win.click("#reviewAdd")
    win.select_option("#reviewKind", "note")
    win.fill("#reviewBox", "12, 15, 35, 40")
    win.fill("#reviewNote", "<img>中英文")
    win.click("#reviewAdd")
    assert not win.locator(".reviewEditor img").count()
    win.click("#reviewCreate")
    calls = win.evaluate("calls")
    # Pointer events are quantized to the preview's CSS pixels.
    drawn = calls[0][1]["protect"][1]
    assert drawn == pytest.approx([160, 100, 320, 200], abs=2)
    assert calls == [
        [
            "reviewDraft",
            {
                "base": "base",
                "task": "Replace title",
                "layers": ["layer-1"],
                "within": [10, 15, 80, 70],
                "protect": [[0, 0, 20, 20], drawn],
                "notes": [{"box": [12, 15, 35, 40], "text": "<img>中英文"}],
            },
        ]
    ]


def test_review_violations_stale_and_confirmed_adoption(review):
    win = review
    win.evaluate("receiveDraft(true)")
    assert win.is_visible(".compareStage")
    assert not win.locator("[data-receive],.layerReview img").count()
    win.keyboard.press("Escape")
    win.evaluate("receiveDraft(false)")
    win.evaluate("valid=false")
    win.click("[data-receive]")
    assert not win.evaluate("calls.some(([cmd])=>cmd==='adopt')")
    win.evaluate("valid=true")
    win.evaluate("receiveDraft(false)")
    win.click("[data-receive]")
    assert win.evaluate("calls.at(-1)") == ["adopt", {"ticket": "checked", "base": "base"}]
    assert win.evaluate("current.lastAgentChange") == ["base", "next"]
