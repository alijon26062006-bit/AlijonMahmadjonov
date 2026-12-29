# Requires Python 3 with websockets >= 15. Run with python3 tools/qc_cls_trial.py [node rust node:rust]
"""Independent WebSocket trial checks on an ephemeral localhost game server. No real player data."""
import base64, contextlib, hashlib, json, os, secrets, socket, subprocess, sys, tempfile, time
from pathlib import Path
from websockets.sync.client import connect

GAME=Path(__file__).resolve().parents[1]
def send(s,**kw):
    s.send(json.dumps(kw))
def read(s,key,seconds=8):
    stop=time.monotonic()+seconds
    while time.monotonic()<stop:
        data=s.recv(timeout=seconds)
        if type(data)!=str: continue
        msg=json.loads(data)
        if key in msg:return msg
        if 'e' in msg:raise RuntimeError(msg['e'])
    raise RuntimeError(key)
@contextlib.contextmanager
def launch(dat,engine):
    exe=['./server/bin/dushanbe-x86_64'] if engine=='rust' else ['node','server/server.js']
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        port=sock.getsockname()[1]
    proc=subprocess.Popen(exe+[str(port)],cwd=GAME,env=dict(os.environ,DATA=dat,HOST='127.0.0.1',WEATHER='0'),stdout=subprocess.DEVNULL)
    try:
        for _ in range(140):
            if proc.poll() is not None:raise RuntimeError('exited')
            try:
                with socket.create_connection(('127.0.0.1',port),timeout=.15):break
            except OSError:time.sleep(.10)
        yield f'127.0.0.1:{port}'
    finally:
        proc.terminate()
        proc.wait(timeout=15)
def ws(host,ip='192.0.2.1'):
    return connect('ws://'+host+'/ws',origin='http://'+host,additional_headers={'X-Forwarded-For':ip},proxy=None,close_timeout=.3)
def guest(s,key=None):
    send(s,auth=key or secrets.token_hex(20),n='Driver',d='test',p=1,a='m1')
    a=read(s,'you')['you']
    assert 'clsIp' not in a
    return a
def op(s,op='trial',item='cls63',ok=True,**kw):
    send(s,op=op,n=42,id=item,rq=secrets.token_hex(6),**kw)
    m=read(s,'re')
    assert ('e' not in m)==ok,(op,item,ok,m.get('e'))
    if ok:assert 'clsIp' not in m['u']
    return m.get('u',{})
def fixture(dat,key,**update):
    # Edit only this test's throwaway account while both servers are stopped.
    k=base64.b64encode(hashlib.sha256(key.encode()).digest()).decode()[:32]
    edited=0
    for filename in ['snap.jsonl','log.jsonl']:
        f=Path(dat)/filename
        rows=[json.loads(s) for s in f.read_text().splitlines() if s]
        for row in rows:
            for acc in row['a'] if filename=='log.jsonl' else [row]:
                if k not in acc.get('keys',[]):continue
                acc.update(update)
                edited+=1
                if acc.get('clsIp'):
                    assert acc['clsIp']==base64.b64encode(hashlib.sha256(b'cls63:192.0.2.1').digest()).decode()[:32]
        f.write_text(''.join(json.dumps(row,ensure_ascii=False)+'\n' for row in rows))
    assert edited
def run(engine,other):
    print('trial',engine,'restart',other,flush=True)
    key=secrets.token_hex(20)
    with tempfile.TemporaryDirectory(prefix='cls-trial-') as dat:
        with launch(dat,engine) as host, ws(host) as s:
            g=guest(s,key)
            price=g['price']['cls63']
            assert price==35000 and price>max(v for k,v in g['price'].items() if k!='cls63'),price
            assert g['clsUntil']==0 and 'cls63' not in g['cars']
            op(s,'buy',ok=False)
            op(s,item='x5',ok=False)
            now=int(time.time()*1000)
            a=op(s,ip='192.0.2.99',clsUntil=9999999999999)
            until=a['clsUntil']
            assert now+86400000<=until<=int(time.time()*1000)+86400000
            assert 0<until-a['clsNow']<=86400000
            assert a['car']=='cls63' and a['cars']==g['cars']+['cls63'] and a['money']==g['money']
            op(s,ok=False)
            op(s,'tune',ok=False,k='eng')
            with ws(host,'::ffff:192.0.2.1') as duplicate:
                assert guest(duplicate)['clsUntil']==-1
                op(duplicate,ok=False,ip='192.0.2.55')
            with ws(host,'2001:db8::ab') as second:
                assert guest(second)['clsUntil']==0
                assert op(second)['car']=='cls63'
            with ws(host,'2001:0DB8:0:0:0:0:0:00ab') as duplicate:
                assert guest(duplicate)['clsUntil']==-1
                op(duplicate,ok=False)
            print('price',price,'24h, eligibility, account and IP checks passed',flush=True)
        with launch(dat,other) as host, ws(host,'192.0.2.22') as s:
            saved=guest(s,key)
            assert saved['clsUntil']==until and saved['car']=='cls63'
            op(s,ok=False)
            with ws(host) as otherguest:
                assert guest(otherguest)['clsUntil']==-1
                op(otherguest,ok=False)
        fixture(dat,key,clsUntil=int(time.time()*1000)+4500)
        with launch(dat,other) as host, ws(host) as s, ws(host,'192.0.2.35') as watcher:
            a=guest(s,key)
            assert a['clsUntil']>0,a['clsUntil']
            send(s,j='',n='Driver',c='cls63',p=5,a='m1',rg=0)
            me=read(s,'me')['me']
            guest(watcher)
            send(watcher,j='',n='Test Second',c='vaz2106',p=1,a='m1',rg=0)
            assert any(c['i']==me and c['c']=='cls63' for c in read(watcher,'me')['l'])
            expired=read(s,'clsExpired',seconds=10)['u']
            assert expired['money']==g['money'] and expired['clsUntil']==-1 and 'cls63' not in expired['cars'] and expired['car']=='vaz2106'
            card=read(watcher,'c')['c']
            assert card['i']==me and card['c']=='vaz2106',card
            op(s,ok=False)
            op(s,'restore')
            not_owned=op(s,'wallet')
            assert 'cls63' not in not_owned['cars']
            print('restart, live expiry and multiplayer fallback passed',flush=True)
        fixture(dat,key,money=price+400)
        with launch(dat,engine) as host, ws(host,'192.0.2.25') as s:
            assert guest(s,key)['clsUntil']==-1
            op(s,ok=False)
            a=op(s,'buy')
            assert a['money']==400 and a['car']=='cls63' and a['clsUntil']==0
            op(s,'buy',ok=False)
            assert op(s,'wallet')['money']==400
        with launch(dat,other) as host, ws(host) as s:
            a=guest(s,key)
            assert a['money']==400 and a['car']=='cls63' and a['clsUntil']==0 and a['cars'].count('cls63')==1
            with ws(host) as duplicate:
                assert guest(duplicate)['clsUntil']==-1
                op(duplicate,ok=False)
        print('PASS: explicit purchase, single debit, permanence and IP restriction',flush=True)
if __name__=='__main__':
    for engine in sys.argv[1:] or ['node','rust','node:rust']:
        names=engine.split(':')
        run(names[0],names[-1])
