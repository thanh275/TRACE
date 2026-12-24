"""Generated local journals only. Verify research provenance before group lock."""
import json
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from paper import core


def capture(c, root, index, mask=3, seconds=24):
    time.sleep(.003)
    response=c("archive_begin",mask=mask,purpose="research",limit=16777216)
    start=1760000000000+index*60000
    events=[(0,'init '+json.dumps(dict(mask=mask,tick='0.01')))]
    for s in range(seconds):
        seq=1000+index*100+s
        bid=100+s
        if mask&1:
            msg=dict(stream="btcusdt@trade",data=dict(e='trade',s='BTCUSDT',p=str(bid),t=seq,T=start+s*1000,m=False,q='0.01'))
            events.append((s*1000,"event "+json.dumps(msg)))
        if mask&2:
            q=dict(stream='btcusdt@bookTicker',data=dict(s='BTCUSDT',u=seq,b=str(bid),B='1',a=str(bid+1),A='1'))
            events.append((s*1000,"event "+json.dumps(q)))
    events.append((seconds*1000,"poll"))
    path=Path(root)/response['name']
    path.write_text(''.join(f'{i} {start} {start+t} {line}\n' for i,(t,line) in enumerate(events,1)))
    return c("archive_list")["items"][-1]["id"],path


def run():
    with TemporaryDirectory() as tmp:
        with core(tmp) as c:
            one,_=capture(c,tmp,0)
            two,log= capture(c,tmp,1)
            other,_=capture(c,tmp,2,mask=1)
            time.sleep(.004)
            hidden=c("archive_begin",mask=3,purpose="final",limit=16777216)
            (Path(tmp)/hidden["name"]).write_text("must not read this")
            secret=c("archive_list")["items"][-1]["id"]
            three,_=capture(c,tmp,3)
            scope=dict(mask=3,horizon_s=5)
            span=dict(**scope,first=one,last=three)
            c("archive_walk",**dict(span,last=secret),fail=True)
            c("archive_walk",**dict(span,last=other),fail=True)
            c("archive_walk",**dict(span,first=three,last=one),fail=True)
            partial=c("archive_walk",**dict(span,last=two))
            assert not partial["walk"]["checked"]
            checked=c("archive_walk",**span)
            w=checked["walk"]
            assert w["checked"] and len(w["rules"])==12
            assert [f["count"] for f in w["folds"]]==[11]*3
            assert [r["hits"] for r in w["rules"]]==[[0,0],[11,11],[0,0],[0,0],[0,0],[0,0]]*2
            proposal=w["slippage"]["proposal"]
            assert w["slippage"]["moves"]==69 and proposal=={"normal":[8929,0],"adverse":[9804,0]},proposal
            cost=dict(mode="accepted",fees=[1000,1100],slippage=proposal)
            reg=dict(run=checked["run"],ids=[1,7],costs=cost)
            args=dict(**span,alpha_bp=500,configurations=2,margin_milli_r=20,
                      deadlines=[int(time.time()*1000)+120000],registration=reg)
            def deny(**changes):
                c("archive_estimate",**dict(args,registration=dict(reg,**changes)),fail=True)
            for ids in ([],[1],[1,1],[1,99],[True,2]):
                deny(ids=ids)
            deny(run=partial["run"])
            deny(costs=dict(cost,fees=[100]))
            deny(costs=dict(cost,slippage=dict(proposal,normal=[0,0])))
            deny(costs=dict(cost,mode='manual',slippage=dict(proposal,adverse=[0,0])))
            c("archive_estimate",**dict(args,horizon_s=3),fail=True)
            def estimate(**changes):
                return c("archive_estimate",**dict(args,registration=dict(reg,**changes)))["plan"]
            assert estimate(costs=None)["registration"]["direction_only"]
            manual=dict(cost,mode="manual",slippage=dict(normal=[1,2],adverse=[3,4]))
            assert estimate(costs=manual)["registration"]["costs"]["mode"]=="manual"
            plan=estimate()
            assert plan["registration"]["candidates"]==[w["rules"][i] for i in reg["ids"]]
            assert plan["registration"]["policy"]=="normal_gain_stress_net_v1"
            assert plan["registration"]["costs"]["fees"]==[1000,1100]
            assert plan["comparisons"]==32 and plan["status"]=="preview"
            old=log.read_text()
            log.write_text(old.replace('"q": "0.01"','"q": "0.02"'))
            assert old!=log.read_text()
            deny()
            log.write_text(old)
            lock=dict(args,preview=plan,ack="LOCK_COVERAGE")
            for altered in [dict(reg,ids=[1,2]),dict(reg,costs=manual),None]:
                c("archive_lock",**dict(lock,registration=altered),fail=True)
            saved=c("archive_lock",**lock)["plan"]
            c("archive_lock",**lock,fail=True)
            assert saved["registration"]==plan["registration"]
        with core(tmp) as c:
            restored=c("archive_plan",**scope)["plan"]
            assert restored["registration"]==saved["registration"] and not restored["eligible"]
            assert restored["technical"]["state"]=="scheduled"
            c("archive_replay",key=secret,ms=1000,fail=True)
    with TemporaryDirectory() as tmp,core(tmp) as c:
        ids=[capture(c,tmp,i,mask=1)[0] for i in range(3)]
        span=dict(mask=1,horizon_s=5,first=ids[0],last=ids[-1])
        result=c("archive_walk",**span)
        assert result["walk"]["slippage"]["proposal"] is None
        assert len(result["walk"]["rules"])==6
        reg=dict(reg,run=result["run"])
        arg=dict(args,**span)
        for wrong in [dict(reg,ids=[0,1]),dict(reg,costs=None)]:
            c("archive_estimate",**dict(arg,registration=wrong),fail=True)
        row=c("archive_estimate",**dict(arg,registration=dict(reg,ids=[0,1],costs=None)))["plan"]
        assert row["registration"]["direction_only"]
    # Each file is too short on its own. Pairs of files may join only
    # inside a window, with an unbroken sequence and no partial UTC shift.
    with TemporaryDirectory() as tmp,core(tmp) as c:
        ids=[]
        logs=[]
        for i in range(6):
            key,path=capture(c,tmp,i,mask=2,seconds=8)
            old=1760000000000+i*60000
            events=[]
            for line in path.read_text().splitlines():
                k,_,ms,cmd=line.split(' ',3)
                start=1760000000000+i*8000
                if cmd.startswith('event '):
                    v=json.loads(cmd[6:])
                    v["data"]["u"]=1000+8*i+(int(ms)-old)//1000
                    cmd="event "+json.dumps(v)
                events.append(f"{k} {start} {int(ms)-old+start} {cmd}")
            path.write_text(chr(10).join(events)+chr(10))
            logs.append(path)
            ids.append(key)
        span=dict(mask=2,horizon_s=5,first=ids[0],last=ids[-1])
        w=c("archive_walk",**span)["walk"]
        assert w["checked"] and [f["count"] for f in w["folds"]]==[3,3,3]
        logs[3].write_text(logs[3].read_text().replace('"u": 1024','"u": 1023'))
        w=c("archive_walk",**span)["walk"]
        assert not w["checked"] and [f["count"] for f in w["folds"]]==[3,0,3]
    print("OK walk-forward scopes, sealed exclusions, causal labels, cost options and immutable registration")


if __name__=="__main__":
    run()
