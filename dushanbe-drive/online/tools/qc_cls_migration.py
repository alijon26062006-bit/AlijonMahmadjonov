# Requires Python 3 with websockets >= 15. Run with python3 tools/qc_cls_migration.py [node rust node:rust]
import time, tempfile, secrets, sys, hashlib, base64, json
from pathlib import Path
from qc_cls_trial import launch, ws, op, guest, fixture, send, read

def current(dat,key):
    key=base64.b64encode(hashlib.sha256(key.encode()).digest()).decode()[:32]
    acct=None
    for fn in ['snap.jsonl','log.jsonl']:
        for line in (Path(dat)/fn).read_text().splitlines():
            v=json.loads(line)
            for a in v['a'] if fn=='log.jsonl' else [v]:
                if key in a.get('keys',[]): acct=a
    assert acct
    return acct

def previous(dat,key,price=0,car=True):
    update=dict(bought=[dict(item='cls63',price=price,at=int(time.time()*1000)-1200000,own='TEST')],own={'cls63':'TEST'},up={'cls63':[1,2,0]})
    if car:update.update(cars=['vaz2106','cls63'],car='cls63')
    fixture(dat,key,**update)

def run(engine,other):
    with tempfile.TemporaryDirectory(prefix='cls-trial-') as dat:
        first=secrets.token_hex(20)
        second=secrets.token_hex(20)
        with launch(dat,engine) as host,ws(host) as a,ws(host) as b:
            assert guest(a,first)['clsUntil']==guest(b,second)['clsUntil']==0
            for sock in a,b:send(sock,op='trial',id='cls63',n=1)
            aa,bb=read(a,'re'),read(b,'re')
            assert ('e' in aa) != ('e' in bb)
            winner,loser=(first,second) if 'e' in bb else (second,first)
        fixture(dat,winner,clsUntil=int(time.time()*1000)-1200000)
        previous(dat,loser)
        with launch(dat,other) as host,ws(host) as a,ws(host) as b:
            expired=guest(a,winner)
            assert expired['clsUntil']==-1 and expired['car']=='vaz2106' and 'cls63' not in expired['cars']
            blocked=guest(b,loser)
            assert blocked['clsUntil']==-1 and blocked['car']=='vaz2106' and 'cls63' not in blocked['cars']
            assert 'cls63' not in op(b,'restore')['cars']
            op(b,ok=False)
            print(engine,other,'PASS concurrent activation, offline expiry, blocked migration on shared IP')
    with tempfile.TemporaryDirectory(prefix='cls-trial-') as dat:
        old,paid,stale=[secrets.token_hex(20) for _ in range(3)]
        with launch(dat,engine) as host:
            for key in [old,paid,stale]:
                with ws(host) as s:guest(s,key)
        previous(dat,old)
        previous(dat,paid,35000)
        previous(dat,stale,car=False)
        with launch(dat,other) as host:
            with ws(host) as s:
                buyer=guest(s,paid)
                assert buyer['car']=='cls63' and buyer['clsUntil']==0
            with ws(host) as s:
                assert guest(s,stale)['clsUntil']==0
                assert 'cls63' not in op(s,'restore')['cars']
        assert not current(dat,old).get('clsUntil')
        assert current(dat,paid).get('clsPaid') is True
        with launch(dat,other) as host,ws(host) as s:
            time.sleep(.2)
            now=int(time.time()*1000)
            a=guest(s,old)
            until=a['clsUntil']
            assert now+86400000<=until<=int(time.time()*1000)+86400000, (now,until)
            assert a['car']=='cls63' and a['cars'].count('cls63')==1 and a['up']['cls63']==[1,2,0]
            op(s,ok=False)
            with ws(host) as another:assert guest(another)['clsUntil']==-1
        acc=current(dat,old)
        assert 'cls63' not in acc.get('own',{}) and all(q['item']!='cls63' for q in acc.get('bought',[]))
        with launch(dat,engine) as host,ws(host,'192.0.2.17') as s:
            assert guest(s,old)['clsUntil']==until
        fixture(dat,old,clsUntil=int(time.time()*1000)-999,money=35555)
        with launch(dat,engine) as host,ws(host) as s:
            assert guest(s,old)['clsUntil']==-1
            assert 'cls63' not in op(s,'restore')['cars']
            a=op(s,'buy')
            assert a['clsUntil']==0 and a['up']['cls63']==[1,2,0] and a['money']==35555-a['price']['cls63']
        assert current(dat,old).get('clsPaid') is True
        with launch(dat,other) as host,ws(host) as s:
            a=guest(s,old)
            assert a['car']=='cls63' and a['clsUntil']==0
        print(engine,other,'PASS first-login migration, preserving tuning and paid cars, no restore of a zero receipt, valid purchase')
for arg in sys.argv[1:] or ['node','rust','node:rust']:
    names=arg.split(':')
    run(names[0],names[-1])
