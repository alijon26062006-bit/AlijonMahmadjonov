"""Automatic first launch on the production server with a clean Chromium profile.
python3 -Bu tools/qc_download_browser.py rust /tmp/dd-startup
"""
import shutil
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
from qc_cls_trial import launch


def verify(page, host, dest, engine):
    errors, installed, served = [], [], []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('request', lambda r: installed.append(r.url) if r.headers.get('x-dushanbe-pack') else None)
    page.on('response', lambda r: served.append(r.url) if r.from_service_worker else None)
    page.set_default_timeout(180000)
    page.add_init_script('''Element.prototype.requestFullscreen=async()=>{};
        const stopLobby=setInterval(()=>{
          if(window.App?.ready) {App.r.setAnimationLoop(null);clearInterval(stopLobby)}
        },25)''')
    ev = page.evaluate
    def wait(condition, timeout=140):
        deadline = time.monotonic()+timeout
        while time.monotonic() < deadline:
            if errors:
                raise AssertionError(errors)
            if ev('Boolean('+condition+')'):
                return
            page.wait_for_timeout(75)
        raise AssertionError((condition,ev('document.body.innerText.slice(-320)')))

    def visit():
        page.goto('http://'+host+'/?touch&q=0',wait_until='domcontentloaded')
        ev("async()=>{window.manager=(await import('./src/cache.js')).box}")

    def saved():
        return set(ev("""async()=>{const c=await caches.open('dushanbe-files');
          return (await c.keys()).map(k=>k.url)}"""))

    def account():
        wait('document.querySelector(".ent [data-k=guest]") && !manager.busy')
        assert not ev('manager.bad'), ev('manager.bad')
        n, total, count, expected = ev('manager.progress')
        assert n == total > 0 and count == expected > 1000
        assert ev('''async()=>{const m=await import('./src/cache.js'),c=await caches.open('dushanbe-files');
          const urls=new Set((await c.keys()).map(k=>k.url));
          const files=Object.keys(JSON.parse(document.getElementById('files').textContent));
          return files.filter(u=>u!=='data/regions.json').every(u=>urls.has(new URL(m.ver(u),location.href).href))
               && files.filter(u=>u.startsWith('map_tj/')).length>1000
               && [...urls].every(u=>!u.includes('/api/') && !u.includes('/shop/') && !u.includes('net.json'))}''')
        if engine=='rust':
            assert any('/data/regions.json?' in u for u in saved())
        assert not ev('document.querySelector(".bget,.tj-download,#downloads")')
        print('verified', count,'static files,',total,'bytes')

    visit()
    wait('manager.busy && manager.progress[2]>50')
    assert not ev('App.net.ws || App.r || document.querySelector(".ent [data-k=guest]")')
    wait('document.querySelector("#load p").textContent.includes("МБ")')
    page.screenshot(path=str(dest/'automatic.png'))
    page.context.set_offline(True)
    try:
        wait('manager.reason==="network" && !manager.busy')
        assert not ev('App.net.ws || App.r')
        partial = saved()
        assert len(partial)>10
        print('offline, retained',len(partial))
    finally:
        page.context.set_offline(False)
    wait('manager.busy && manager.progress[2]>'+str(len(partial)+30))
    # Simulate the tab closing in the middle of the download.
    page.goto('about:blank')
    installed.clear()
    visit()
    account()
    assert not set(installed).intersection(partial)
    assert len(installed)>0
    print('resumed after reload, fetched',len(installed),'files')
    installed.clear()
    served.clear()
    visit()
    account()
    assert [u for u in installed if '/data/regions.json?' not in u]==[], installed[:3]
    assert any('/src/' in u for u in served)
    print('warm launch, no static downloads')
    tile = next(u for u in saved() if '/map_tj/v' in u)
    assert ev("async u=>(await caches.open('dushanbe-files')).delete(u,{ignoreVary:true})",tile)
    installed.clear()
    visit()
    account()
    assert [u for u in installed if '/data/regions.json?' not in u]==[tile], installed[:3]
    print('repaired one missing tile',urlsplit(tile).path)
    # Real login and online map, without clicking any download controls.
    page.locator('.ent [data-k=guest]').tap()
    wait("App.ready && App.net.acc && App.state==='menu' && document.querySelector('#load.off')")
    page.locator('.tj-enter').tap()
    wait('App.journey?.picker?.selected')
    assert not ev('document.querySelector(".tj-download")')
    assert any('/map_tj/atlas.bin?' in u for u in served)
    page.locator('.tj-go').tap()
    wait('App.journey?.link.online && App.journey.world.ready(App.journey.p.x,App.journey.p.z)')
    assert any('/map_tj/v' in u for u in served)
    assert not errors, errors
    print('OK online city loaded from local cache')


if __name__ == '__main__':
    dest = Path(sys.argv[2] if len(sys.argv)>2 else '/tmp/dd-startup')
    engine = sys.argv[1] if len(sys.argv)>1 else 'rust'
    dest.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as data, launch(data,engine) as host, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which('chromium'),args=[
            '--enable-unsafe-swiftshader','--use-angle=swiftshader','--disable-dev-shm-usage'])
        page = browser.new_page(viewport={'width':844,'height':390},has_touch=True,locale='ru-RU')
        try:
            verify(page,host,dest,engine)
        except Exception:
            print(page.evaluate('document.body.innerText.slice(-390)'))
            raise
        finally:
            browser.close()
