import os, time, subprocess, sys, ctypes, xml.etree.ElementTree as ET
from pathlib import Path
from playwright.sync_api import sync_playwright
import urllib.request,json,socket
app=Path(sys.argv[1]).resolve()
out=app.parent if (app/".portable").exists() and not os.getenv('GITHUB_ACTIONS') else Path(".artifacts/ui")
out.mkdir(exist_ok=True)
t=time.monotonic()
def log(*args):
    print(round(time.monotonic()-t,1),*args,flush=True)
def version():
    return ET.parse(app/'current/sq.version').findtext('.//{*}version')
if not app.exists():
    import hashlib
    setup=Path('.artifacts/setup.exe').resolve()
    assert hashlib.sha256(setup.read_bytes()).hexdigest()=='e35563362cbaa8d5ce4ceb26e0e54144d35f72daad7433d4536d30d20dccf816'
    subprocess.run([setup,'--silent'],check=True,timeout=120)
    app=next(x.parent.parent for x in Path(os.environ['LOCALAPPDATA']).rglob('sq.version') if 'photomind' in str(x).lower())
log('installed',app)
assert version()=='0.21.0'
assert not (Path(os.environ['LOCALAPPDATA'])/'PhotoMind/updates.json').exists()
assert (app/'current/UpdateSource.txt').read_text('utf-8-sig').strip()=='https://github.com/WanX609/PhotoMind/'
si=subprocess.STARTUPINFO()
if (app/'.portable').exists() and not os.getenv('GITHUB_ACTIONS'):
    u=ctypes.WinDLL('user32',use_last_error=True)
    u.CreateDesktopW.restype=ctypes.c_void_p
    si.lpDesktop='PMupgrade'+str(os.getpid())
    desk=u.CreateDesktopW(si.lpDesktop,None,None,0,0x1ff,None)
    if not desk: raise ctypes.WinError(ctypes.get_last_error())
    os.environ['WEBVIEW2_USER_DATA_FOLDER']=str(out/'wv')
with socket.socket() as sock:
    sock.bind(('127.0.0.1',0))
    port=sock.getsockname()[1]
os.environ['WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS']=f'--remote-debugging-port={port}'
url=f'http://127.0.0.1:{port}'
def attach(pw):
    for i in range(50):
        if i in (8,45):
            subprocess.run(['powershell.exe','-NoProfile','-Command',"Get-Process PhotoMind,msedgewebview2,Update -ErrorAction SilentlyContinue|Select-Object Name,Id,MainWindowTitle,Path|Format-List"])
            log('launcher status',proc.poll())
        try:
            with urllib.request.urlopen(url+'/json/list',timeout=1) as f:
                if any(x['type']=='page' and x['url'].startswith('https://') for x in json.load(f)):
                    break
        except OSError as e:
            if i==8: log(str(e))
        time.sleep(.5)
    else:
        subprocess.run(['tasklist','/FI','IMAGENAME eq PhotoMind.exe'])
        raise RuntimeError('no WebView')
    time.sleep(2)
    browser=pw.chromium.connect_over_cdp(url)
    for _ in range(100):
        pages=[p for c in browser.contexts for p in c.pages]
        if pages: break
        pw.request.new_context().dispose()
        time.sleep(.1)
    log('pages',[p.url for p in pages])
    page=pages[0]
    page.set_default_timeout(20000)
    page.locator('#head [data-act=settings]').first.click()
    page.locator('[data-act="section:updates"]').first.click()
    pane=page.locator('#updatePane')
    pane.get_by_text('PhotoMind '+version(),exact=False).first.wait_for()
    return page,pane
with sync_playwright() as pw:
    log('launch',version())
    proc=subprocess.Popen([app/'current/PhotoMind.exe'],startupinfo=si)
    page,pane=attach(pw)
    for step in ['before','after']:
        last=''
        tried=False
        downloaded=False
        for tick in range(750 if step=='before' else 130):
            msg=pane.inner_text()
            if msg!=last:
                log(step,msg.replace('\n',' '))
                last=msg
            if tick==0 or pane.locator('[role=alert]').count() or pane.locator('[data-update=restart]').count():
                pane.screenshot(path=str(out/(step+str(tick)+'.png')))
            assert pane.locator('#updateMode').input_value()=='notify'
            if step=='after' and ('已是最新版本' in msg or 'up to date' in msg.lower() or 'latest version' in msg.lower()):
                log('end-to-end PASS')
                break
            if pane.locator('[data-update=restart]:enabled').count():
                pane.locator('[data-update=restart]').click()
                log('clicked restart')
                for _ in range(180):
                    time.sleep(.5)
                    try:
                        if version()=='0.21.1': break
                    except OSError: pass
                assert version()=='0.21.1'
                page,pane=attach(pw)
                break
            if pane.locator('[role=alert]').count():
                if tried or downloaded: raise RuntimeError(msg)
                pane.locator('[data-update=check]').click()
                tried=True
                log('manual retry')
            elif pane.locator('[data-update=download]:enabled').count():
                assert not downloaded
                pane.locator('[data-update=download]').click()
                downloaded=True
                log('clicked download')
            time.sleep(.65)
        else: raise TimeoutError(last)

