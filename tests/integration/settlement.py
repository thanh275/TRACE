"""End-to-end sealed exercise. Only generated files in disposable profiles."""
from tempfile import TemporaryDirectory
from pathlib import Path
from registration import capture
from paper import core
import json, time, sqlite3, sys

scope=dict(mask=2,horizon_s=5)

def write_session(path,start,short,win=False):
    rows=[(0,'init {"mask":2,"tick":"0.01"}')]
    def tick(ms,bid,qty):
        data=dict(s="BTCUSDT",u=len(rows),b=str(bid),a=f'{bid+.01:.2f}',B=qty,A='1')
        rows.append((ms,'event '+json.dumps(dict(stream="btcusdt@bookTicker",data=data))))
    for i in range(30):
        if win:
            # At 8s trend buys and beats the 10s hold. At 18s only
            # the reverse rule buys and loses. No overlapping positions.
            px={13:117,14:114,15:114,16:114,17:114,18:112,19:113,20:108}.get(i,100+i)
            tick(i*1000+100,px,'1')
            continue
        if i==10:
            tick(i*1000,105,'0.01' if short else '1')
        tick(i*1000+100,100+i,'1')
    rows.append((30000,"poll"))
    path.write_text(''.join(f'{i} {start} {start+t} {line}\n' for i,(t,line) in enumerate(rows,1)))
    meta=dict(v=1,mask=2,tick=1000000,bytes=path.stat().st_size,start=start,end=start+30000,
              first=[None,[start+100,1],None],last=[None,[start+29100,30 if win else 31],None],usable=True,
              slots={str(start//1000+i):[2,0] for i in range(30)})
    path.with_suffix('.m3cov').write_text(json.dumps(meta))

def prepare(d,direction=False,win=False,prior=False):
    with core(d) as c:
        ids=[capture(c,d,i,2,30)[0] for i in range(3)]
    def put(k,v):
        with sqlite3.connect(Path(d)/"state.sqlite") as db:
            db.execute("INSERT OR REPLACE INTO kv VALUES (?,?)",(k,json.dumps(v)))
    if win: put("response-BTCUSDT",[dict(tape='M',at=45000,open_ms=100,decision_ms=450,action='participate')])
    if prior: put("coverage-BTCUSDT-2-5-display",dict(mid=dict(key='previous',version=0,changed_ms=1,duration_ms=3600000,expires_ms=int(time.time()*1000)+3600000,rule=dict(id=8,basis='mid',rule='reverse',band='fixed'))))
    put("bench-pref-BTCUSDT",dict(standard_s=10,personal_s=15,revision=1))
    with core(d) as c:
        span=dict(**scope,first=ids[0],last=ids[-1])
        w=c("archive_walk",**span)
        reg=dict(run=w['run'],ids=[7,8],quantity="0.5",stop_ppm=10000,
            costs=dict(mode='manual',fees=[0,0],slippage=dict(normal=[0,0],adverse=[1000,1000])))
        args=dict(**span,deadlines=[int(time.time()*1000)+120000],configurations=2,alpha_bp=500,margin_milli_r=1,
                  registration=reg,main_bp=5000,standard_bp=5000)
        if win:
            profile=c("archive_plan",**scope)["profile"]
            args["response"]=dict(action="lock_observed",minimum=1,profile=profile)
        for field,bad in [('stop_ppm',1000000),('quantity','0'),('quantity','1e-6')]:
            c('archive_estimate',**dict(args,registration=dict(reg,**{field:bad})),fail=True)
        if direction: reg.pop('stop_ppm')
        p=c("archive_estimate",**args)["plan"]
        assert p["registration"]["direction_only"]==direction
        assert p["coverage_window_s"]==(13 if direction else 18)
        c('archive_lock',**dict(args,registration=dict(reg,quantity='1',stop_ppm=10000)),preview=p,ack='LOCK_COVERAGE',fail=True)
        locked=c("archive_lock",**args,preview=p,ack="LOCK_COVERAGE")['plan']
        c('archive_open',**scope,preview=locked,ack='OPEN_FINAL_ONCE',fail=True)
        count=p['min_sessions']
        now=int(time.time())*1000-(2000000 if win else 1000)
        for i in range(count):
            time.sleep(.003)
            response=c('archive_begin',mask=2,purpose='final',plan=locked['key'],limit=16777216)
            path=Path(d)/response["name"]
            write_session(path,now-40000*(count-i),i%2,win)
    # Move deadlines only in this isolated fixture. No waiting for the market.
    due=int(time.time()*1000)
    put(locked['key'],dict(locked,locked_ms=now-40000*count-1000,deadlines=[due]))
    with core(d) as c:
        state=c('archive_plan',**scope)
        pending=state["plan"]
        assert pending['technical']['state']=='covered' and state['receipt'] is None
        call=dict(**scope,preview=pending,ack='OPEN_FINAL_ONCE',version=1)
        c('archive_open',**dict(call,ack='yes'),fail=True)
        c('archive_open',**dict(call,preview=dict(pending,margin_milli_r=0)),fail=True)
        meta=path.with_suffix('.m3cov')
        original=meta.read_text()
        doc=json.loads(original)
        doc["tick"]*=2
        meta.write_text(json.dumps(doc))
        c('archive_open',**call,fail=True)
        assert c('archive_plan',**scope)['receipt'] is None
        meta.write_text(original)
    return call,count,path

def check(direction=False,cut=False):
    with TemporaryDirectory() as d:
        call,count,path=prepare(d,direction)
        with core(d,'sealed_after_receipt' if cut else None) as c:
            if cut:
                c('archive_open',**call,ends=True)
            else:
                rec=c('archive_open',**call)['receipt']
                assert rec["state"]=='complete' and not rec["approved"]
                result=rec['result']
                assert result['directions']==[dict(id=7,count=17*count,hits=17*count,up=17*count),dict(id=8,count=17*count,hits=0,up=0)]
                assert result['shadow_candidates']==[] and not result['notify']
                if direction:
                    assert result['cases']==[]
                else:
                    normal,adverse=result['cases'][:2]
                    assert normal['scheduled']==count*2 and normal['opportunities']['valid']==count*2
                    assert normal['count']==count*2-count//2
                    side=normal['opportunities']['main']
                    assert side['stopped']==count//2 and side['short_exit']==count//2
                    assert result['cases'][6]['opportunities']['main']['expired']==2*count
                    assert result['cases'][8]['opportunities']['main']['intent']==0
                    assert result['cases'][8]['scheduled']==2*count
                    # First fixed slot bought 109.01, hits 105 before recovery.
                    # Second fixed slot bought 119.01, sells 123 at second 23.
                    def ratio(delta,den):return int(round(delta*1000000,5)/den)/1000000
                    for row,slip in [(normal,0),(adverse,.001)]:
                        stop=ratio(105*(1-slip)-109.01*(1+slip),1.10)
                        hold=ratio(123*(1-slip)-119.01*(1+slip),1.20)
                        assert abs(row['main_r']-(stop+2*hold)/3)<1e-6,row
                c('archive_open',**call,fail=True)
        path.write_text("closed after opening")
        with core(d) as c:
            stored=c('archive_plan',**scope)['receipt']
            if cut: assert stored['state']=='consumed' and 'result' not in stored
            else: assert stored==rec
            c('archive_open',**call,fail=True)

if __name__=='__main__':
    if '--cuts' in sys.argv:check(cut=True)
    else:
        check()
        check(direction=True)
    print("OK single-use sealed scoring, same risk, fixed spacing, intrasecond stop, short bids and abstention")
