"""Verify new time ranges, locked floors, rank, human review, replacement and rollback."""
import json, sqlite3, time
from pathlib import Path
from tempfile import TemporaryDirectory
from paper import core
from settlement import scope,prepare,write_session

def run(prior,regress=False):
    with TemporaryDirectory() as d:
        call,count,_=prepare(d,win=True,prior=prior)
        with core(d) as c:
            receipt=c("archive_open",**call)["receipt"]
            assert receipt["result"]["shadow_candidates"]==[7],receipt["result"]["cases"][0]
            p=call["preview"]
            later=int(time.time()*1000)+60000
            args=dict(**scope,ack="LOCK_SHADOW",version=1,preview=p,deadlines=[later,later+60000])
            c("archive_parallel",**dict(args,deadlines=[later,later]),fail=True)
            c("archive_parallel",**dict(args,preview=dict(p,min_sessions=1)),fail=True)
            shadow=c("archive_parallel",**args)["shadow"]
            for k in ["min_sessions","coverage_ppm","execution","alpha_bp","registration","margin_milli_r"]:
                assert shadow[k]==p[k]
            key=shadow["key"]
            # The final approval never works for the new, separately sealed data.
            c("archive_open",**dict(call,ack='OPEN_SHADOW_ONCE',preview=shadow),fail=True)
            c("archive_display",**scope,expected=None,ack="APPROVE_FIRST",basis="mid",id=7,fail=True)
            c("archive_parallel",**args,fail=True)
            assert c("archive_list")["schedules"][0]["purpose"]=="shadow"
            conf=dict(mask=2,plan=key,limit=16777216)
            c("archive_begin",**conf,purpose="final",fail=True)
            c("archive_begin",**dict(conf,plan=p["key"]),purpose="shadow",fail=True)
            now=int(time.time())*1000-1000
            for i in range(count):
                time.sleep(.003)
                name=c("archive_begin",**conf,purpose="shadow")["name"]
                write_session(Path(d)/name,now-40000*(count-i),i%2,not regress)
        due=int(time.time()*1000)
        with sqlite3.connect(Path(d)/'state.sqlite') as db:
            fixture=dict(shadow,locked_ms=now-40000*count-1000,deadlines=[due,later+60000])
            db.execute('UPDATE kv SET v=? WHERE k=?',(json.dumps(fixture),key))
        with core(d) as c:
            state=c("archive_plan",**scope)
            assert state['shadow']['technical']['state']=='covered'
            c("archive_open",**dict(call,preview=state["shadow"]),fail=True)
            once=dict(call,preview=state["shadow"],ack="OPEN_SHADOW_ONCE")
            follow=c("archive_open",**once)["receipt"]
            c("archive_open",**once,fail=True)
            c("archive_parallel",**args,fail=True)
            status=c('archive_plan',**scope)
            assert [v["id"] for v in follow["result"]["directions"]]==[7]
            review=follow["reviews"]["mid"]
            owner=dict(**scope,version=1,expected=status["display"],basis="mid",ack="APPROVE_FIRST",id=7)
            c("archive_display",**dict(owner,id=8),fail=True)
            if regress:
                assert review["excluded"][0]["quarantined"] and review["state"]=="insufficient",review
                assert status['display']==state['display']
                c('archive_display',**owner,fail=True)
            elif not prior:
                assert review["state"]=="review" and status["display"] is None
                for value in (None,0,-1,1.5,True,10**15):
                    c("archive_display",**owner,valid_minutes=value,fail=True)
                selected=c("archive_display",**owner,valid_minutes=60)["display"]
                assert selected["mid"]["expires_ms"]-selected["mid"]["changed_ms"]==3600000
                assert len(c("archive_rules",mask=2)["rules"])==1
                assert not c("archive_rules",mask=3)["rules"]
                assert selected["mid"]["reason"]=="owner_approved"
                c("archive_display",**owner,fail=True)
            else:
                assert review['state']=='upgrade',review
                direct=[v for v in follow["result"]["cases"] if v["against"]==8 and v["delay_s"]==1]
                assert len(direct)==2 and direct[0]["count"]==count*2
                assert direct[0]['opportunities']['main']['executed']==count
                assert direct[0]['opportunities']['standard']['executed']==count
                assert direct[0]["main_r"]>0>direct[0]["standard_r"]
                assert status["display"]["mid"]["rule"]["id"]==7
                assert status["display"]["mid"]["duration_ms"]==3600000
                rollback=dict(owner,ack="ROLLBACK_DISPLAY")
                assert status['display']['mid']['expires_ms']-status['display']['mid']['changed_ms']==3600000
                back=c("archive_display",**rollback)["display"]
                assert back['mid']['expires_ms']==state['display']['mid']['expires_ms']
                assert back['mid']['rule']['id']==8 and back['mid']['reason']=='rollback'
                c("archive_display",**rollback,fail=True)

        if not prior:
            with core(d) as c:
                assert c("archive_rules",mask=2)["rules"][0]["expires_ms"]==selected["mid"]["expires_ms"]
            selected["mid"]["expires_ms"]=1
            with sqlite3.connect(Path(d)/"state.sqlite") as db:
                db.execute("UPDATE kv SET v=? WHERE k=?",(json.dumps(selected),"coverage-BTCUSDT-2-5-display"))
            with core(d) as c:
                assert not c("archive_rules",mask=2)["rules"]
                c("archive_display",**dict(owner,expected=selected,valid_minutes=60),fail=True)

if __name__=="__main__":
    run(False)
    run(True)
    run(True,regress=True)
    print("OK separate shadow, held defaults, human approval, direct 0R, automatic update, rollback and quarantine")
