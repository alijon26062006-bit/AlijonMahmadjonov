"""Playwright + a second authenticated player on an isolated server.
Usage: python3 -B tools/qc_taj_browser.py rust /tmp/taj-screens
"""
import math
import sys
import time
import tempfile
import shutil
from pathlib import Path
from playwright.sync_api import sync_playwright
from qc_cls_trial import launch, ws, guest
from qc_taj_ws import emit, event, enter

def verify(page, host, dest):
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('console', lambda m: errors.append(m.text[:500]) if m.type == 'error' else None)
    page.add_init_script('Element.prototype.requestFullscreen = async () => {}')
    page.set_default_timeout(120000)
    ev = page.evaluate
    def wait(expr):
        until = time.monotonic() + 95
        while time.monotonic() < until:
            if ev('Boolean('+expr+')'):
                return
            if errors:
                raise AssertionError(errors)
            page.wait_for_timeout(230)
        raise AssertionError((expr, ev('document.body.innerText.slice(-400)')))
    def tap(q):
        page.locator(q).tap()
    def shot(name):
        page.screenshot(path=str(dest/(name+'.png')))
        print(name, ev('App.journey?.link?.room'), flush=True)
    def draw():
        ev('App.journey.draw(.15)')
    page.goto('http://'+host+'/?touch&q=0',wait_until='domcontentloaded')
    tap('.ent [data-k=guest]')
    wait("window.App && App.ready && App.net.acc && App.state==='menu' && document.querySelector('#load.off')")
    ev('App.r.setAnimationLoop(null)')
    print('login',flush=True)
    tap('.tj-enter')
    wait('App.journey?.picker?.counts')
    wait("App.journey.picker.room(App.journey.picker.selected)==='c5'")
    ev('App.warp=7-new Date().getUTCHours()')
    tap('.tj-go')
    wait('App.journey?.link.online')
    ev("App.journey.$('.tj-msg').hidden=true")
    draw()
    shot('drive')
    ev('App.warp=18-new Date().getUTCHours(); App.journey.atmosphere.refresh()')
    draw()
    shot('night')
    ev('App.warp=7-new Date().getUTCHours(); App.journey.atmosphere.refresh()')
    with ws(host,'192.0.2.30') as other:
        guest(other)
        s=ev('App.journey.link.state()')
        s[0]+=math.sin(s[3])*12
        s[1]-=math.cos(s[3])*12
        enter(other,'c17',s=s)
        assert not ev('App.journey.peers.players.size')
        joined=enter(other,'c5',s=s)
        assert len(joined['peers'])==1
        wait('App.journey.peers.players.size===1')
        draw()
        wait('[...App.journey.peers.players.values()][0].view')
        draw()
        emit(other,'say',text='Салом, Душанбе!')
        wait('document.querySelector(".tj-msg").textContent.includes("Салом")')
        shot('together')
        tap('.tj-chat-toggle')
        page.locator('.tj-chat input').fill('Салом!')
        tap('.tj-chat button')
        event(other,'say',lambda m:m['text']=='Салом!')
        print('chat OK',flush=True)
        for mode in [1,2,0]:
            moved=s.copy()
            moved[5]=mode
            if mode==2:
                moved[2]+=5
            emit(other,'move',s=moved)
            wait('[...App.journey.peers.players.values()][0].mode==='+str(mode))
            draw()
        old=ev('App.journey.link.id')
        pose=ev('[App.journey.p.x, App.journey.p.z]')
        ev('App.net.ws.close()')
        event(other,'drop',lambda m:m['id']==old)
        wait(f'App.journey?.link.online && App.journey.link.id!=={old}')
        assert ev('[App.journey.p.x, App.journey.p.z]')==pose
        assert ev('App.journey.peers.players.size===1')
        print('resume OK',flush=True)
        tap('.tj-radar')
        tap('[data-scope=country]')
        tap('.tj-go')
        wait('App.journey?.link.online && App.journey.link.room==="tj"')
        assert ev('App.journey.peers.players.size===0')
        enter(other,'tj',s=s)
        wait('App.journey.peers.players.size===1')
        tap('.tj-radar')
        wait('App.journey.picker.counts.tj===2')
        shot('country')
        tap('[data-scope=city]')
        page.locator('.tj-search').fill('Худжанд')
        page.locator('.tj-list button').filter(has_text='в сети').first.tap()
        tap('.tj-go')
        event(other,'drop',lambda m:m['room']=='tj',seconds=20)
        wait('App.journey?.link.online && App.journey.link.room==="c17"')
        ev("App.journey.$('.tj-msg').hidden=true")
        draw()
        shot('khujand')
        ev('App.warp=18-new Date().getUTCHours(); App.journey.atmosphere.refresh()')
        draw()
        shot('khujand-night')
        tap('.tj-hud [data-act=exit]')
        ev('App.warp=7-new Date().getUTCHours()')
    assert ev("!App.journey && App.state==='menu' && App.ava.root.parent===App.scene")
    ev('App.menuFrame(1/60,15); App.draw(1/60)')
    ev("App.go('drive')")
    wait("App.net.on && App.state==='city' && App.reg.map==='map'")
    ev('App.frame(); App.draw(1/60)')
    page.wait_for_timeout(500)
    shot('original')
    assert not errors, errors
    print('PASS',flush=True)

if __name__=='__main__':
    engine=sys.argv[1] if len(sys.argv)>1 else 'rust'
    dest=Path(sys.argv[2] if len(sys.argv)>2 else '/tmp/taj-screens')
    dest.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as data, launch(data,engine) as host, sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=shutil.which('chromium'),args=['--enable-unsafe-swiftshader','--use-angle=swiftshader','--disable-dev-shm-usage'])
        try:
            verify(browser.new_page(viewport={'width':844,'height':390},has_touch=True,locale='ru-RU',
                service_workers='block'),host,dest)
        finally:
            browser.close()
