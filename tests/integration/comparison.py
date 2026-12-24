"""Independent multi-horizon registration. Only temporary offline data."""
import json, sqlite3, time, sys
from pathlib import Path
from tempfile import TemporaryDirectory
from paper import core
from settlement import prepare, write_session


def run(cut=False,personal=10):
    with TemporaryDirectory() as d:
        call, count, _ = prepare(d, win=True)
        p = call['preview']
        now = int(time.time()*1000)
        later = now + 60000

        def put(key, value):
            with sqlite3.connect(Path(d)/'state.sqlite') as db:
                db.execute('INSERT OR REPLACE INTO kv VALUES (?,?)', (key, json.dumps(value)))

        pref=dict(personal_s=personal,revision=1,standard_s=10)
        put('bench-pref-BTCUSDT',pref)
        for h in (5, 10):
            prefix = f'coverage-BTCUSDT-2-{h}'
            key = prefix + '-1-shadow'
            shadow = dict(p, key=key, horizon_s=h, purpose='shadow', min_sessions=count+h//10)
            put(key, shadow)
            rule = next(x for x in p['registration']['candidates'] if x['id']==7)
            record = dict(key=key, rule=rule, changed_ms=now, version=1, expires_ms=now+3600000)
            put(prefix+'-display', dict(mid=record))
        args = dict(mask=2,horizons=[5,10],bases=['mid'],deadlines=[later,later+60000])
        op = 'archive_compare'
        with core(d) as c:
            assert len(c(op,mask=2,action='read')['options'])==2
            for field,bad in [('mask',3),('bases',['trade']),('horizons',[5,5]),('deadlines',[now+3600000])]:
                c(op,action='preview',**dict(args,**{field:bad}),fail=True)
            plan = c(op,action='preview',**args)['plan']
            assert plan['min_sessions']==count+1 and plan['comparisons']==(48 if personal==10 else 64)
            lock = dict(args,action='lock',ack='LOCK_COMPARE',preview=plan)
            c(op,**dict(lock,preview=dict(plan,coverage_ppm=1)),fail=True)
        put(key,dict(shadow,registration=dict(shadow['registration'],standard_s=15)))
        with core(d) as c:
            c(op,**lock,fail=True)
        put(key,shadow)
        with core(d) as c:
            locked = c(op,**lock)['plan']
            c(op,**lock,fail=True)
            conf = dict(mask=2,plan=locked['key'],limit=16777216,purpose='compare')
            c('archive_begin',**dict(conf,plan=None),fail=True)
            c('archive_begin',**dict(conf,purpose='shadow'),fail=True)
            now = int(time.time())*1000-1000
            sessions=count+4
            for i in range(sessions):
                time.sleep(.003)
                name = c('archive_begin',**conf)['name']
                write_session(Path(d)/name,now-60000*(sessions-i),False,True)
        put(locked['key'],dict(locked,locked_ms=now-60000*(sessions+1),deadlines=[int(time.time()*1000),later]))
        with core(d) as c:
            state = c(op,mask=2,action='read')
            assert state['current'] and state['plan']['technical']['state']=='covered', state['plan']['technical']
            assert state['receipt'] is None
            assert not c('archive_list')['schedules']
            c(op,mask=2,action='open',preview=state['plan'],ack='OPEN_FINAL_ONCE',fail=True)
            assert c(op,mask=2,action='read')['receipt'] is None
            once=dict(mask=2,action='open',preview=state['plan'],ack='OPEN_COMPARE_ONCE')
            c(op,**dict(once,preview=dict(state['plan'],members=[])),fail=True)
        if cut:
            with core(d,'sealed_after_receipt') as c:
                c(op,**once,ends=True)
            with core(d) as c:
                stored=c(op,mask=2,action='read')['receipt']
                assert stored['state']=='consumed' and 'frames' not in stored
                c(op,**once,fail=True)
                assert c('archive_rules',mask=2)['frames'] is None
            return
        with core(d) as c:
            receipt=c(op,**once)['receipt']
            c(op,**once,fail=True)
            rows=receipt['result']['cases']
            assert len(rows)==plan["comparisons"]//2 and receipt['result']['directions']==[]
            assert receipt['frames']['mid']['leader']==5 and receipt['frames']['common'] is None, (receipt['frames'],rows[0])
            assert receipt['frames']['mid']['beats_personal']==(personal==10)
            assert receipt['result']['spacing_s']==personal
            assert any(v['against'] is None and v['id']==0 for v in rows)
            rows=[v for v in rows if v['against'] is not None]
            assert rows[0]['count']==rows[0]['opportunities']['valid']>0
            if personal==10: assert rows[0]['opportunities']['main']['intent']<rows[0]['count']
            assert c(op,mask=2,action='read')['receipt']==receipt
            assert c('archive_rules',mask=2)['frames']==receipt['frames']
            assert c('archive_rules',mask=3)['frames'] is None
        with core(d) as c:
            if personal==10:
                from spot_books import exercise
                exercise(c,d)
            c(op,mask=2,action='personal',expected=pref,seconds=30,ack='SET_PERSONAL')
            changed=c(op,mask=2,action='read')
            assert not changed['personal_current'] and changed['receipt']==receipt
            assert c('archive_rules',mask=2)['frames'] is None
            c(op,mask=2,action='personal',expected=changed['prefs'],seconds=personal,ack='SET_PERSONAL')
            assert not c(op,mask=2,action='read')['personal_current']
            assert c('archive_rules',mask=2)['frames'] is None
        put(prefix+'-display',dict(mid=dict(record,expires_ms=now)))
        with core(d) as c:
            assert not c(op,mask=2,action='read')['current']
            assert c('archive_rules',mask=2)['frames'] is None
        # A separate fixture has no registered comparison recordings. Final
        # and shadow records must never provide coverage, even in reserve.
        empty=dict(locked,key='compare-BTCUSDT-2-2',version=2,locked_ms=now-5000000,deadlines=[now,later])
        put(prefix+'-display',dict(mid=record))
        put('compare-BTCUSDT-2',2)
        put(empty['key'],empty)
        with core(d) as c:
            assert c(op,mask=2,action='read')['plan']['technical']['state']=='reserve'
        put(empty['key'],dict(empty,deadlines=[now,now+1]))
        with core(d) as c:
            failed=c(op,mask=2,action='read')
            if not cut:
                old=c(op,mask=2,action='read',version=1)
                assert old['receipt']==receipt and old['latest']==2 and not old['personal_current']
            assert failed['plan']['technical']['state']=='insufficient' and failed['receipt'] is None

if __name__=='__main__':
    run('--cuts' in sys.argv)
    if '--cuts' not in sys.argv: run(personal=15)
    print('OK comparison')
