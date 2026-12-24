"""114C: audit each crossing and excursion from the immutable BTCUSDT fixture."""
from pathlib import Path
import json, os, subprocess, tempfile, html
binary=os.environ.get("TRACE_TEST_CORE","target/release/trace-core")
custom={"upper":300,"lower":400}
counts=[0,0]
def start():
    global proc,gen
    gen=0
    proc=subprocess.Popen([binary,folder],stdin=-1,stdout=-1,text=True)
    return call('init')
def call(op,invalid=False,**args):
    global gen
    print(json.dumps(dict(v=1,op=op,gen=gen,**args)),file=proc.stdin,flush=True)
    v=json.loads(proc.stdout.readline())
    assert ('error' in v)==invalid,(op,v.get('error'))
    gen=v.get('gen',gen)
    return v.get('labels',v)
def close():
    call('quit')
    assert proc.wait(timeout=3)==0
    proc.stdin.close()
    proc.stdout.close()
def labels(h=5):
    return call('labels',id=key,at=cursor,horizon=h)
def setting(value,prev,h=5,reject=False):
    return call('set_path',id=key,at=cursor,horizon=h,personal=value,previous=prev,invalid=reject)
def move(t):
    global cursor
    cursor=t
    call('view',at=t,basis='mid')
def audit(d):
    raw=[json.loads(l.split(' ',1)[1]) for l in (folder/(key+'.ndjson')).read_text().splitlines()]
    assert d['version']=='M4-sim-2'
    for r in d['rows']:
        for k in ['mid','trade']:
            z=r[k]
            if z['status']!='observed':
                assert 'path' not in z
                continue
            p=z['path']
            assert p['status']=='complete'
            def quote(e,k=k):
                return 2*e['a'] if k=='trade' else e['market']['bid']+e['market']['ask']
            indexes=range(r['issue_ms']//250-1,r['target_ms']//250)
            prices=[quote(raw[i]) for i in indexes]
            delta=[x-prices[0] for x in prices]
            assert delta[1:]==p['deltas'] and p['rise']==max(delta) and p['decline']==-min(delta)
            def evidence(j,indexes=indexes,prices=prices):
                i=indexes[j]
                return dict(id=raw[i]['id'],price=prices[j],event_ms=raw[i]['event'],known_ms=raw[i]['known'])
            assert p['peak']==evidence(prices.index(max(prices)))
            assert p['trough']==evidence(prices.index(min(prices)))
            counts[0]+=1
            for layer in ['fixed','adaptive','personal']:
                if layer=='personal': band=d['personal']
                else:
                    w=d['fixed_band'] if layer=='fixed' else z['adaptive_band']
                    band={'upper':w,'lower':w} if w else None
                if not band:
                    assert p[layer] is None
                    continue
                hits={'upper':None,'lower':None,'first':'neither'}
                for j,x in enumerate(delta):
                    side='upper' if x>=band['upper'] else 'lower' if x<=-band['lower'] else None
                    if side and not hits[side]:
                        if hits['first']=='neither':hits['first']=side
                        hits[side]=evidence(j)
                assert hits==p[layer]
                counts[1]+=1
with tempfile.TemporaryDirectory() as root:
    folder=Path(root)
    start()
    key='L'
    call('open',id=key)
    move(45000)
    setting(custom,None,reject=True)
    key='M'
    call('open',id=key)
    move(120000)
    baseline=labels()
    assert baseline['personal'] is None
    for v in [True,{},{"upper":2}, *[dict(upper=x,lower=100) for x in (0,-2,1,3.5,'10',False,2**54)]]:
        setting(v,None,reject=True)
    call('set_path',id=key,at=45000,horizon=5,previous=None,personal=custom,invalid=True)
    after=setting(custom,None)
    assert after['personal']==custom and baseline['summary']==after['summary']
    for r1,r2 in zip(baseline['rows'],after['rows']):
        for k in ['mid','trade']:
            z=json.loads(json.dumps(r2[k]))
            if 'path' in z:z['path']['personal']=None
            assert z==r1[k]
    audit(after)
    setting(None,None,reject=True)
    assert labels(15)['personal'] is None
    setting(dict(upper=400,lower=10),None,h=15)
    assert labels()==after
    close()
    start()
    for m in range(1,8):
        key='M'+str(m) if m<7 else 'M'
        call('open',id=key)
        move(120000)
        d=labels()
        assert d['personal']==custom
        audit(d)
    assert d==after
    assert labels(15)['personal']==dict(upper=400,lower=10)
    size=0
    for h in [1,3,5,10,15,30,60]:
        d=labels(h)
        audit(d)
        size=max(size,len(html.escape(json.dumps(d,separators=(',',':')),quote=True).encode()))
    assert size<970000,size
    move(7999)
    assert 'path' not in labels()['rows'][2]['trade']
    move(8000)
    assert labels()['rows'][2]==after['rows'][2]
    move(120000)
    assert setting(None,custom)==baseline
    assert labels(15)['personal']==dict(upper=400,lower=10)
    close()
print('OK 114C',counts[0],'paths,',counts[1],'barrier checks including repeats, peak escaped JSON',size,'bytes')
print('OK asymmetric settings, exact crossings, invalid and stale writes, per horizon, relaunch, rewind, 7 masks, reset')
