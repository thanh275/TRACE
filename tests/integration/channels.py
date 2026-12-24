"""Build 6. Test all selections at the core boundary, across seeks, interval changes and restart."""
import json, os, subprocess, tempfile
from pathlib import Path
from decimal import Decimal

binary=os.environ.get("TRACE_TEST_CORE","target/release/trace-core")
def name(mask): return 'M' if mask==7 else 'M'+str(mask)
def run():
    global proc, gen
    proc=subprocess.Popen([binary,root],stdin=-1,stdout=-1,text=True)
    gen=0
    return send('init')
def send(op,reject=False,**kwargs):
    global gen
    print(json.dumps(dict(v=1,op=op,gen=gen,**kwargs)),file=proc.stdin,flush=True)
    r=json.loads(proc.stdout.readline())
    assert ('error' in r)==reject,(op,r.get('error'))
    gen=r.get('gen',gen)
    return r
def view(at,basis='mid'):
    return send('view',at=at,basis=basis)['frame']
def stop(crash=False):
    if crash:proc.kill()
    else:send('quit')
    proc.wait(timeout=3)
    proc.stdout.close()
    proc.stdin.close()

with tempfile.TemporaryDirectory() as root:
    run()
    for bad in ['M0','M7','M8','M01','BTCUSDT','../M']:
        send('open',reject=True,id=bad)
    for mask in range(1,8):
        active=name(mask)
        start=send('open',id=active)
        assert start['lastMask']==mask==start['meta']['mask']
        assert start['meta']['stream']=='+'.join(k for bit,k in [(1,'trade'),(2,'bookTicker'),(4,'depth')] if mask&bit)
        assert start['offline'] and start['frame']['market'] is None
        rows=[json.loads(line.split(' ',1)[1]) for line in (Path(root)/(active+'.ndjson')).read_text().splitlines()]
        assert len(rows)==480
        for e in rows:
            m=e['market']
            assert ('bid' in m)==bool(mask&2)==('ask' in m)
            assert ('bids' in m)==bool(mask&4)==('asks' in m)
            assert ('matched' in m)==(mask&6==6)
            assert isinstance(e.get('maker'),bool)==bool(mask&1)
            assert ('a' in e)==bool(mask&3)
        f=view(59999)
        assert not f['incident'] and f['market']['ready']
        lost=view(60000)
        assert bool(lost['incident'])==bool(mask&4)
        if mask&4:
            assert not lost['market']['ready'] and lost['incident']==dict(channel='depth',start=60000,restored=None)
            assert not view(62999)['market']['bids']
            assert view(63000)['incident']['restored']==63000
        assert f==view(59999)
        last=view(120000)
        assert bool(last['volume'])==bool(mask&1)
        assert len(last['bars'])==(120 if mask&3 else 0)
        assert last['basis']==('last' if mask&1 else 'mid' if mask&2 else 'depth')
        assert ('buy' in last['bars'][0])==bool(mask&1) if mask&3 else not last['bars']
        if mask in (2,6):
            for basis,field in [('bid','bid'),('ask','ask')]:
                q=view(120000,basis)
                assert q['bars'][-1]['c']==q['market'][field]/100 and q['volume'] is None
            view(120000)
        send('interval',reject=True,seconds=0)
        if not mask&3:
            send('interval',reject=True,seconds=5)
        else:
            send('settings',prefs={'tag':'original'})
            for n in [5,15,30,60]:
                v=send('interval',seconds=n)
                assert v['prefs'] is None
                frame=v['frame']
                assert frame['at']==120000 and frame['seconds']==n and len(frame['bars'])==120//n
                assert frame['volume']==last['volume']
                for j,b in enumerate(frame['bars']):
                    subset=last['bars'][n*j:n*(j+1)]
                    assert (b['time'],b['o'],b['h'],b['l'],b['c'])==(j*n,subset[0]['o'],max(z['h'] for z in subset),min(z['l'] for z in subset),subset[-1]['c'])
                    assert b['ids']==sum([z['ids'] for z in subset],[])
                    if mask&1:
                        for k in ('buy','sell'):
                            assert Decimal(str(b[k]))==sum(Decimal(str(z[k])) for z in subset)
                partial=view(17125)
                last_bar=partial['bars'][-1]
                inspect=send('inspect',time=last_bar['time'])['rows']
                assert [z['id'] for z in inspect]==last_bar['ids'] and all(z['known']<=17125 for z in inspect)
                view(120000)
            assert send('interval',seconds=1)['prefs']=={'tag':'original'}
        print('OK',mask,start['meta']['stream'])
    send('interval',seconds=15)
    snap=view(61250)
    baseline=send('init')
    for target in ['M','Q','L','T','../M','M0']:
        send('compare',reject=True,id=target,at=61250,basis='mid')
    send('compare',reject=True,id='M1',at=120000,basis='mid')
    for m in range(1,7):
        c=send('compare',id=name(m),at=61250,basis='mid')
        assert c['left']['volume']==snap['volume'] and c['at']==61250
        assert c['right']['volume']==(snap['volume'] if m&1 else None)
        assert c['right']['bars']==(5 if m!=4 else 0)
        assert c['right']['incident']==(snap['incident'] if m&4 else None)
    saved=Path(root)/'M1.ndjson'
    original=saved.read_bytes()
    saved.write_bytes(b'!'+original[1:])
    send('compare',reject=True,id='M1',at=61250,basis='mid')
    assert saved.read_bytes().startswith(b'!')
    saved.write_bytes(original)
    assert send('init')['frame']==baseline['frame']
    print('OK read-only comparison, stale cursor, no future data, corrupted archive rejected')
    stop(True)
    reopened=run()
    assert reopened['frame']==snap and reopened['lastMask']==7
    assert send('open',id='L')['frame']['seconds']==1
    assert send('open',id='M2')['frame']['seconds']==15
    send('pin',id='M4')
    send('remove_pair',confirm=True,reject=True)
    assert len(send('init')['segments'])==8
    send('pin',id='M4')
    assert [s['id'] for s in send('remove_pair',confirm=True)['segments']]==['L']
    stop()
    print('OK 7 combinations, event isolation, partial bar, 5 intervals, restore, pin and grouped deletion')
