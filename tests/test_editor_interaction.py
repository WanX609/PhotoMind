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
