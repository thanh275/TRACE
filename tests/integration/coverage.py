"""Public protocol, generated local journal fixtures only."""
import json
import time
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from paper import core


def session(c, root, start, first_id, purpose='research',plan=None):
    time.sleep(.003)
    file = c('archive_begin', mask=1, limit=16777216, purpose=purpose,plan=plan)
    path = Path(root) / file['name']
    if purpose != 'research':
        path.write_text("must never be parsed for research")
    else:
        rows = [(0, 'init {"mask":1,"tick":"0.01"}')]
        for i in range(3):
            data = dict(e='trade',s='BTCUSDT',p='101',q='0.001',m=False,t=first_id+i,T=start+i*1000)
            rows.append((i*1000, 'event '+json.dumps(dict(stream='btcusdt@trade',data=data))))
        rows.append((3000,'poll'))
        path.write_text(''.join(f'{i} {start} {start+t} {line}\n' for i,(t,line) in enumerate(rows,1)))
    return c('archive_list')['items'][-1]['id']


with TemporaryDirectory() as d:
    with core(d) as c:
        start=1760000000000
        one=session(c,d,start,10)
        two=session(c,d,start+3000,13)
        scope=dict(mask=1,horizon_s=5)
        args=dict(**scope,first=one,last=two,deadlines=[int(time.time()*1000)+60000],configurations=1,alpha_bp=500,margin_milli_r=1)
        for k,v in [('mask',3),('alpha_bp',None),('configurations',0),('margin_milli_r',None),('horizon_s',7)]:
            c('archive_estimate',**dict(args,**{k:v}),fail=True)
        p=c('archive_estimate',**args)['plan']
        assert p['joined']==1 and p['possible']==p['usable']==1 and p['min_sessions']==20
        assert p['coverage_ppm']==1000000 and not p['eligible']
        assert c('archive_plan',**scope)['plan'] is None
        c('archive_estimate',**args,response={'action':'lock_observed','profile':{'decisions':99},'minimum':1},fail=True)
        c('archive_estimate',**args,main_bp=10001,fail=True)
        c('archive_lock',**args,standard_bp=9900,preview=p,ack='LOCK_COVERAGE',fail=True)
        c('archive_lock',**args,preview=p,fail=True)
        c('archive_lock',**args,preview=dict(p,min_sessions=1),ack='LOCK_COVERAGE',fail=True)
        locked=c('archive_lock',**args,preview=p,ack='LOCK_COVERAGE')['plan']
        assert locked['status']=='locked' and not locked['eligible']
        c('archive_lock',**args,preview=p,ack='LOCK_COVERAGE',fail=True)
        c('archive_begin',mask=1,limit=16777216,purpose='research',plan=locked['key'],fail=True)
        c('archive_begin',mask=2,limit=16777216,purpose='final',plan=locked['key'],fail=True)
        hidden=session(c,d,0,0,'final',locked['key'])
        end=session(c,d,start+6000,16)
        c('archive_estimate',**dict(args,last=hidden),fail=True)
        after=dict(args,first=two,last=end)
        insufficient=c('archive_estimate',**after)['plan']
        assert insufficient['status']=='insufficient' and not insufficient['joined']
        c('archive_lock',**after,preview=insufficient,ack='LOCK_COVERAGE',fail=True)
        gap=session(c,d,start+9000,24)
        assert not c('archive_estimate',**dict(args,first=end,last=gap))['plan']['joined']
    with core(d) as c:
        saved=c('archive_plan',**scope)['plan']
        assert saved.pop('technical')['state']=='scheduled' and saved==locked
        assert c('archive_plan',mask=1,horizon_s=3)['plan'] is None
    # Simulate past deadlines solely by shifting the fixture clock in the
    # disposable DB. The protected log is deliberately unreadable as quotes.
    def shift(primary,reserve):
        with sqlite3.connect(Path(d)/'state.sqlite') as db:
            fixture=dict(locked,deadlines=[primary,reserve],locked_ms=primary-360000)
            db.execute('UPDATE kv SET v=? WHERE k=?',(json.dumps(fixture),locked['key']))
    now=int(time.time()*1000)
    shift(now,now+60000)
    with core(d) as c:
        t=c('archive_plan',**scope)['plan']['technical']
        assert t['state']=='reserve' and t['missing']==1 and t['next']==now+60000 and not t['eligible']
    shift(now,now+1)
    with core(d) as c:
        t=c('archive_plan',**scope)['plan']['technical']
        assert t['state']=='insufficient' and not t['eligible'] and 'next' not in t
        assert c('archive_list')['schedules']==[]
        c('archive_begin',mask=1,limit=16777216,purpose='final',plan=locked['key'],fail=True)
        c('archive_replay',key=hidden,ms=4200000,fail=True)
    with core(d) as c:
        assert c('archive_plan',**scope)['plan']['technical']==t
# All twenty files below have deliberately invalid raw bodies. Reading
# prices instead of the separate coverage indices must fail this test.
with TemporaryDirectory() as d:
    with core(d) as c:
        one=session(c,d,start,100)
        two=session(c,d,start+3000,103)
        params=dict(args,first=one,last=two,deadlines=[int(time.time()*1000)+60000])
        p=c('archive_estimate',**params)['plan']
        reserve=c('archive_lock',**params,preview=p,ack='LOCK_COVERAGE')['plan']
        ids=[session(c,d,0,0,'final',reserve['key']) for _ in range(20)]
    now=int(time.time()*1000)
    with sqlite3.connect(Path(d)/'state.sqlite') as db:
        fixture=dict(reserve,deadlines=[now],locked_ms=now-120000)
        db.execute('UPDATE kv SET v=? WHERE k=?',(json.dumps(fixture),reserve['key']))
    for i,ident in enumerate(ids):
        path=Path(d)/f'btc-{ident}.m3log'
        ts=(now//1000-70+i*3)*1000
        seq=500+i*3
        doc=dict(v=1,bytes=path.stat().st_size,start=ts,end=ts+3000,mask=1,tick=1000000,usable=True,
                 first=[[ts,seq],None,None],last=[[ts+2000,seq+2],None,None],
                 slots={str(ts//1000+j):[1,0] for j in range(3)})
        path.with_suffix('.m3cov').write_text(json.dumps(doc))
    with core(d) as c:
        tech=c('archive_plan',**scope)['plan']['technical']
        assert tech['state']=='covered' and tech['sessions']==20
        assert tech['coverage_ppm']==1000000 and not tech['eligible'] and 'next' not in tech
        c('archive_replay',key=ids[0],ms=0,fail=True)
print('OK research-only coverage, 17-horizon policy, discontinuities, sealed scope, durable approval')
