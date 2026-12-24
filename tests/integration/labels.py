"""Independent reference on saved M3 rows. No account, network, clock or ML."""
import json, os, subprocess, tempfile
from pathlib import Path
from fractions import Fraction
from math import ceil

binary=os.environ.get("TRACE_TEST_CORE","target/release/trace-core")
horizons=[1,3,5,10,15,30,60,180,300,900,1800,3600,14400,43200,86400,259200,604800]
checked=0

def launch():
    global child,gen
    gen=0
    child=subprocess.Popen([binary,folder],stdin=-1,stdout=-1,text=True)
    return send('init')

def send(op,fail=False,**data):
    global gen
    print(json.dumps(dict(v=1,gen=gen,op=op,**data)),file=child.stdin,flush=True)
    r=json.loads(child.stdout.readline())
    assert ('error' in r)==fail,(op,r.get('error'))
    gen=r.get('gen',gen)
    return r

def close():
    send('quit')
    assert child.wait(timeout=3)==0

def label(delta,width):
    return 'up' if delta>width else 'down' if delta<-width else 'flat'

def verify(d,mask,h,t):
    global checked
    assert d['horizons_s']==horizons and d['as_of_ms']==t and d['horizon_s']==h
    assert d['unit']=='0.005 USDT' and d['fixed_band']==20 and d['tick']==2
    assert len(d['rows'])==t//1000
    raw=[json.loads(l.split(' ',1)[1]) for l in (folder/(d['scope']+'.ndjson')).read_text().splitlines()]
    for k,bit in [('mid',2),('trade',1)]:
        price=[Fraction(x['market']['bid']+x['market']['ask'],2) if k=='mid' else Fraction(x['a']) for x in raw] if mask&bit else []
        for sec,r in enumerate(d['rows'],1):
            assert (r['issue_ms'],r['target_ms'])==(sec*1000,(sec+h)*1000)
            z=r[k]
            if not mask&bit:
                assert z==dict(fixed=None,adaptive=None,status='channel')
                continue
            i,j=sec*4-1,(sec+h)*4-1
            assert z['start']['price']==2*price[i] and z['start']['id']==raw[i]['id']
            assert z['start']['known_ms']<=sec*1000
            width=ceil(sum(abs(price[q]-price[q-1]) for q in range(i-7,i+1))/8) if i>=8 else None
            assert z['adaptive_band']==(2*width if width is not None else None)
            if (sec+h)*1000>t:
                assert z['status']==('outside' if sec+h>120 else 'pending')
                assert z['fixed']==z['adaptive']==None and 'end' not in z and 'change' not in z
                continue
            assert z['status']=='observed' and z['end']['price']==price[j]*2
            assert z['end']['id']==raw[j]['id'] and z['end']['known_ms']<=r['target_ms']<=t
            diff=price[j]-price[i]
            assert z['change']==diff*2 and z['fixed']==label(diff,10)
            assert z['adaptive']==(label(diff,width) if width is not None else None)
            checked+=1+int(width is not None)
    for key,a,b,x,y in [('basis_fixed','mid','trade','fixed','fixed'),('basis_adaptive','mid','trade','adaptive','adaptive'),('trade_bands','trade','trade','fixed','adaptive'),('mid_bands','mid','mid','fixed','adaptive')]:
        valid=[r for r in d['rows'] if r[a][x] and r[b][y]]
        assert d['summary'][key]=={'paired':len(valid),'changed_ms':[r['issue_ms'] for r in valid if r[a][x]!=r[b][y]]}
    assert d['summary']['all_four']==sum(all(r[k][n] for k in ['mid','trade'] for n in ['fixed','adaptive']) for r in d['rows'])

with tempfile.TemporaryDirectory() as root:
    folder=Path(root)
    launch()
    send('labels',True,id='M',at=0)
    for key in ['L','Q','T']:
        send('open',id=key)
        send('labels',True,id=key,at=0,horizon=5)
    for mask in range(1,8):
        key='M' if mask==7 else 'M'+str(mask)
        send('open',id=key)
        def report(t,h=None,key=key):
            return send('labels',at=t,horizon=h,id=key)['labels']
        def go(t):
            return send('view',at=t,basis='mid')['frame']
        go(120000)
        d=report(120000,5)
        verify(d,mask,5,120000)
        print('mask',mask,'all four',d['summary']['all_four'])
    print('5s full sample',d['summary'])
    for t in [0,250,1000,2999,7999,8000,45250]:
        go(t)
        snap=report(t)
        verify(snap,7,5,t)
        for r in snap['rows']:
            if r['target_ms']<=t: assert r==d['rows'][r['issue_ms']//1000-1]
    send('labels',True,id='M1',at=t,horizon=5)
    send('labels',True,id='M',at=120000,horizon=5)
    for bad in [0,2,61,-1,3.5,'5',True]:
        send('labels',True,id='M',at=t,horizon=bad)
    go(120000)
    for h in horizons:
        verify(report(120000,h),7,h,120000)
    before=report(120000,5)
    assert before==d and before['summary']['basis_fixed']['changed_ms']==[3000]
    send('interval',seconds=30)
    assert report(120000)==before
    report(120000,15)
    close()
    init=launch()
    assert init['frame'] is None and init['meta'] is None
    assert send('open',id='M')['frame']['seconds']==30
    assert report(0)['horizon_s']==15
    go(45000)
    saved=report(45000)
    child.kill()
    child.wait(timeout=3)
    child.stdin.close()
    child.stdout.close()
    restored=launch()
    assert restored['frame']['at']==45000 and restored['frame']['seconds']==30
    assert report(45000)==saved
    close()
    print('OK 17 horizons, 7 masks, stale requests, partial seconds, rewind, independent candle and horizon, restart')
    print('Checked',checked,'individual labels against exact rational arithmetic, including repeated cases')
