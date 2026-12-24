"""Prospective strategy comparisons inside the owner's sealed Trial14 mandate.

Only a data-only policy from the verified library can replace the execution policy.
Bar selection, fee assumptions, incumbent and candidate are frozen before evaluation.
"""
from concurrent.futures import ThreadPoolExecutor
import math
import threading
from . import demo_context, demo_frames, demo_learning, frames, oversight, replay, research
from .safeio import digest
from .safety import gate

VERSION="frame-test/1"
BLOCKS=12
WIDTH=80
SIZE=replay.STANDARDS["warmup"]+BLOCKS*WIDTH
ERRORS=(ValueError,KeyError,TypeError,IndexError,ArithmeticError,StopIteration)


def blocks_for(n):
    # Later experiments need more independent time blocks, not a permanently unreachable cutoff.
    return max(BLOCKS,math.ceil(math.log2(len(frames.MINUTES)*n*(n+1)/.05))+1)


def size_for(n):
    return replay.STANDARDS["warmup"]+blocks_for(n)*WIDTH


def compare(old,new,k,rows,stress):
    reports=[replay.simulate(p,rows,k,include=True,stress=stress,delay=int(stress>1)) for p in (old,new)]
    groups={row[0]:i//WIDTH for i,row in enumerate(rows[replay.STANDARDS["warmup"]:])}
    net=[0.]*(1+max(groups.values()))
    for sign,report in zip((-1,1),reports):
        for order in report["orders"]:
            net[groups[order["signal"]]]+=sign*(order["B"]["pnl"] or 0)
    return dict(old=reports[0]["B"],new=reports[1]["B"],wins=sum(round(v,5)>0 for v in net),
                blocks=[round(v,5) for v in net])


def passes(item):
    # A conservative screening heuristic. Serial price blocks need not be independent.
    # Penalize repeated search, and require a better result under BOTH cost assumptions.
    n=item["number"]
    if type(n) is not int or n<=0:
        return False
    blocks=blocks_for(n)
    for key in ("normal","stress"):
        test=item[key]
        wins=test["wins"]
        a,b=test["old"],test["new"]
        if (len(test["blocks"])!=blocks or sum(v>0 for v in test["blocks"])!=wins or
                min(a["trades"],b["trades"])<replay.STANDARDS["minimum_test_trades"] or
                a["unknown"] or b["unknown"] or a["bankrupt"] or b["bankrupt"] or
                not (b["net"]>max(0,a["net"]) and b["lower_r"] is not None and b["lower_r"]>0
                    and b["drawdown_pct"]<30 and b["drawdown"]<=a["drawdown"]+1e-6) or
                min(sum(test["blocks"][:blocks//2]),sum(test["blocks"][blocks//2:]))<=0):
            return False
        tail=sum(math.comb(blocks,i) for i in range(wins,blocks+1))/2**blocks
        if tail>.05/(len(frames.MINUTES)*n*(n+1)):
            return False
    return True


def evaluate(old,new,k,rows,start,number,cancelled=lambda:False):
    width=frames.span(new)
    if (not k["measured"] or not k["capital"] or k["capital"]<=0 or new["id"]==old["id"] or
            not new["profile"]==old["profile"]==k["profile"] or len(rows)!=size_for(number) or
            rows[0][0]<start or min(start,rows[0][0])<=max(old["trained"],new["trained"]) or
            any(frames.seconds(r)!=width or r[0]%width for r in rows) or
            any(a[0]>=b[0] for a,b in zip(rows,rows[1:]))):
        raise ValueError("Chưa xác minh được kỳ kiểm tra mới.")
    if cancelled():
        return
    item=dict(version=VERSION,sample=digest(rows),first=rows[0][0],last=rows[-1][0],number=number,
              normal=compare(old,new,k,rows,1))
    if cancelled():
        return
    item["stress"]=compare(old,new,k,rows,replay.STANDARDS["stress_multiple"])
    item["promote"]=passes(item)
    return item


def install(j):
    j.db.executescript("""
    CREATE TABLE IF NOT EXISTS strategy_tests(
          id TEXT PRIMARY KEY,src TEXT,grant_ref TEXT,minutes INTEGER,training TEXT,number INTEGER,
          state TEXT,t INTEGER,updated INTEGER,receipt TEXT,UNIQUE(src,grant_ref,minutes,training));
    CREATE INDEX IF NOT EXISTS experiments ON strategy_tests(src,grant_ref,minutes,state);
    CREATE INDEX IF NOT EXISTS recent_tests ON strategy_tests(src,updated DESC);
    """)


def ready(app):
    a,g,d=app.account,app.guard,app.d
    return bool(not app.offline and not app.read_error and not app.control.broken and app.available_space
            and not app.j.archive.checking and not d["pending"] and not d["exposure"] and not app.next_scan
            and not app.runtime_blockers and app.settings["research"] and not app.settings["manual"]
            and not d["locks"] and not d.get("gap") and not d.get("settling") and not d["paused"]
            and a and g and not a["positions"] and not a["orders"] and not a["foreign"] and a["fresh"]
            and not app.info.get("conflicts") and app.quality.get("state")=="ok"
            and app.reviews_ai.current is None and app.reviews_ai.ticket is None and not app.bot.signal
            and not app.confirm.pending and not any(k in app.pending for k in ("entry","watch","outcome","probe","outlook","peer"))
            and not app.plans.batch
            and app.live and demo_frames.enabled(d) and not gate(d,demo_frames.spec_for(a,app.live),g,d["strategy"])
            and oversight.permission(app)["adapt"])


def same_limits(base,item):
    return bool(base and item and all(base[k]==item[k] for k in ("profile","stop","take"))
                and base["strategy"]!=item["strategy"])


def freeze(app,m,stamp):
    if not ready(app) or m not in app.frame_book.active:
        return
    d=app.d
    proof=d["proof"]
    grant=proof["frame_approval"]
    j=app.j
    args=(app.src,grant,m)
    if j.db.execute("SELECT 1 FROM strategy_tests WHERE src=? AND grant_ref=? AND minutes=? AND state='frozen'",args).fetchone():
        return
    base=demo_frames.effective(d,str(m))
    a=dict(app.account,profile=app.frames.profiles[m])
    width=m*60
    number=j.db.execute("SELECT count(*) FROM strategy_tests WHERE src=? AND grant_ref=? AND minutes=?",args).fetchone()[0]+1
    for (ref,) in j.db.execute("""SELECT ref FROM ideas i WHERE src=? AND minutes=? AND valid=1 AND t<=?
            AND boundary<? AND NOT EXISTS(SELECT 1 FROM strategy_tests x WHERE x.src=i.src AND
            x.grant_ref=? AND x.minutes=i.minutes AND x.training=i.ref)
            ORDER BY t DESC,rowid DESC LIMIT 16""",(app.src,m,stamp,a["server_time"],grant)):
        if ref in (base["training"],proof["frames"][str(m)]["training"]):
            continue
        try:
            lesson=demo_learning.lesson(j,a,ref)
            if (not replay.exit_lab.allowed(lesson["policy"],oversight.permission(app)) or
                    lesson["policy"].get("management") and app.watch.held==grant):
                continue
            if lesson["policy"]["kind"] not in ("factor","ridge","q","compact","council"):
                continue
            x=demo_learning.prepare(j,a,app.observed,lesson)
            k=x["costs"]
            if k["fee"]>proof["cost"] or k["slip"]>proof["slippage"]:
                continue
            policy=demo_context.execution(lesson["policy"])
            if policy["id"] in (base["strategy"],proof["frames"][str(m)]["strategy"]):
                continue
            x.update(execution=policy,context=demo_context.reproduce(j,lesson,policy))
            proposed=demo_frames.record(x)
            if not same_limits(base,proposed):
                continue
        except ERRORS:
            continue
        j.archive.store(x)
        start=((max(a["server_time"],stamp+app.offset,lesson["through"])//width)+1+replay.STANDARDS["embargo"])*width
        job=dict(version=VERSION,src=app.src,grant=grant,base=base,new=proposed,
                session=d["session"],minutes=m,number=number,start=start,stamp=stamp,costs=k)
        key=j.archive.store(job)
        with j.db:
            j.db.execute("INSERT INTO strategy_tests VALUES(?,?,?,?,?,?,'frozen',?,?,NULL)",
                         (key,*args,ref,number,stamp,stamp))
        j.event("research","Đã chốt chiến lược để so sánh trên nến mới.",dict(minutes=m,number=number))
        return job


def window(job,rows,server):
    width=job["minutes"]*60
    selected=[r for r in rows if job["start"]<=r[0]<=server-width]
    size=size_for(job["number"])
    return selected[:size] if len(selected)>=size else None


def bound(app,job):
    d=app.d
    m=job["minutes"]
    if not ready(app):
        return False
    return bool(job["version"]==VERSION and job["session"]==d["session"] and job["src"]==app.src
            and job["grant"]==d["proof"]["frame_approval"] and job["base"]==demo_frames.effective(d,str(m))
            and same_limits(job["base"],job["new"]) and app.frames.profiles[m]==job["new"]["profile"]
            and app.j.db.execute("SELECT 1 FROM strategy_tests WHERE id=? AND state='frozen'",(digest(job),)).fetchone())


def policies(j,job):
    pair=[]
    for item in (job["base"],job["new"]):
        bundle=j.archive.load(item["ref"])
        if (demo_frames.record(bundle)!=item or bundle["source"]!=job["src"] or
                bundle["lot"]!=job["costs"]["lot"] or bundle["profile"]!=job["costs"]["profile"] or
                bundle["lesson"]["through"]>=job["start"] or
                bundle["execution"]!=demo_context.execution(bundle["lesson"]["policy"])):
            raise ValueError("Chiến lược không khớp bộ mẫu đã chốt.")
        pair.append(bundle["execution"])
    return pair


def verified(j,d,key):
    """Recheck both the record and the prospective result before loading a substitution."""
    route=d["adaptations"][key]
    approved=d["proof"]
    proof=j.archive.load(route["evidence"])
    job=j.archive.load(proof["job"])
    result=proof["result"]
    row=j.db.execute("""SELECT state,receipt FROM strategy_tests
        WHERE id=? AND src=? AND grant_ref=? AND minutes=? AND training=? AND number=?""",
        (proof["job"],d["source"],approved["frame_approval"],int(key),route["item"]["training"],job["number"])).fetchone()
    if (not row or row[1]!=route["evidence"] or row[0] not in ("qualified","active") or
            not (job["src"]==d["source"] and str(job["minutes"])==key and job["session"]==d["session"]
            and job["grant"]==route["grant"]==approved["frame_approval"] and job["version"]==VERSION
            and job["new"]==route["item"] and same_limits(approved["frames"][key],job["new"])
            and job["costs"]["lot"]==approved["lot"] and job["costs"]["fee"]<=approved["cost"]
            and job["costs"]["slip"]<=approved["slippage"] and result["promote"] and passes(result))):
        return False
    pair=policies(j,job)
    if not replay.exit_lab.allowed(pair[1],approved.get("extras") or {}):
        return False
    rows=j.archive.load(result["sample"])
    # Archive.load checks content for every object. Cache computation only for an identical receipt.
    cache=getattr(j,"verified_substitutions",set())
    if route["evidence"] not in cache:
        if evaluate(*pair,job["costs"],rows,job["start"],job["number"])!=result:
            return False
        j.verified_substitutions=cache|{route["evidence"]}
    return True


def change(app,m,route):
    d=app.d
    before=demo_frames.effective(d,str(m))
    current=dict(d.get("adaptations",{}))
    if route:
        current[str(m)]=route
    else:
        current.pop(str(m),None)
    revised=dict(d,adaptations=current,epoch=d["epoch"]+1)
    after=demo_frames.effective(revised,str(m))
    if not after:
        return False
    if revised["strategy"]==before["strategy"]:
        revised["strategy"]=after["strategy"]
    group=demo_frames.reopen(app.j,app.account,revised,app.frames.profiles)
    actual=demo_frames.active_item(group,revised)
    if not actual or not app._spec_for(group[m],None) or not ready(app):
        return False
    app.control.data=revised
    app.control.persist()
    app.frame_book.active=group
    app.frame_book.keys.pop(m,None)
    app.live=actual
    app.shadow=group.get(app.profile["minutes"])
    app.next_scan=app.report_due=True
    return True


def commit(app,job,rows,result,stamp):
    if not bound(app,job) or not result or digest(rows)!=result["sample"]:
        return False
    j=app.j
    m=job["minutes"]
    original=window(job,app._rows(app.account,6000,m),app.account["server_time"])
    if not original or digest(original)!=result["sample"] or job["start"]<=job["stamp"]+app.offset:
        return False
    pair=policies(j,job)
    if (not replay.exit_lab.allowed(pair[1],oversight.permission(app)) or
            pair[1].get("management") and app.watch.held==job["grant"]):
        return False
    if evaluate(*pair,job["costs"],rows,job["start"],job["number"])!=result:
        return False
    if j.archive.store(rows)!=result["sample"]:
        return False
    ident=digest(job)
    evidence=j.archive.store(dict(job=ident,result=result))
    accept=result["promote"] and passes(result)
    stage="qualified" if accept else "rejected"
    # The independent replay just performed is for the identical immutable objects.
    if accept:
        j.verified_substitutions=getattr(j,"verified_substitutions",set())|{evidence}
    with j.db:
        if not j.db.execute("""UPDATE strategy_tests SET state=?,updated=?,receipt=?
                            WHERE id=? AND state='frozen'""",(stage,stamp,evidence,ident)).rowcount:
            return False
    if not accept:
        j.event("research","Giữ chiến lược hiện tại sau khi thử ngoài mẫu.",dict(minutes=m))
        return False
    previous=(app.d.get("adaptations") or {}).get(str(m))
    route=dict(grant=job["grant"],item=job["new"],evidence=evidence,since=stamp)
    if not change(app,m,route):
        return False
    with j.db:
        j.db.execute("UPDATE strategy_tests SET state='active' WHERE id=?",(ident,))
        if previous:
            j.db.execute("UPDATE strategy_tests SET state='replaced',updated=? WHERE receipt=?",(stamp,previous["evidence"]))
    j.event("research","Đã áp dụng chiến lược qua đối chứng trên "+frames.name(m)+".",
            dict(minutes=m,blocks=len(result["normal"]["blocks"]),trades=result["normal"]["new"]["trades"]))
    return True


def restore(app,m,stamp):
    route=(app.d.get("adaptations") or {}).get(str(m))
    if not route or not ready(app):
        return False
    values=[r for (r,) in app.j.db.execute("""SELECT net/risk FROM outcomes WHERE src=? AND book='demo' AND
          ref=? AND status='closed' AND risk>0 AND measured=1 AND net IS NOT NULL AND
          known>=? AND known<? AND ended<? ORDER BY ended DESC,id DESC LIMIT 8""",
          (app.src,route["item"]["ref"],1000*route["since"],1000*stamp,1000*stamp))]
    if len(values)<3 or (sum(values)>-3 and not all(r<0 for r in values[:3])):
        return False
    if not change(app,m,None):
        return False
    with app.j.db:
        app.j.db.execute("UPDATE strategy_tests SET state='restored',updated=? WHERE receipt=?",
                         (stamp,route["evidence"]))
        app.j.db.execute("""UPDATE strategy_tests SET state='withdrawn',updated=? WHERE
                grant_ref=? AND minutes=? AND state='frozen'""",(stamp,route["grant"],m))
    app.j.event("research","Đã khôi phục chiến lược anh duyệt trên "+frames.name(m)+".",
                dict(n=len(values),total_r=round(sum(values),3)))
    return True


class Runner:
    def __init__(self):
        self.pool=ThreadPoolExecutor(1,thread_name_prefix="compare-frames")
        self.future=None
        self.stop=threading.Event()
        self.job=None
        self.index=0
        self.counts={}
        self.info=""

    def close(self):
        self.stop.set()
        self.pool.shutdown(wait=False,cancel_futures=True)

    def worker_active(self):
        return self.future is not None

    def reset(self):
        self.stop.set()
        self.counts.clear()
        self.info=""
        self.index=0

    def before_entry(self,app,stamp):
        # When a comparison is in force, restored limits must be reloaded before any new signal.
        if not app.d.get("adaptations"):
            return True
        if not ready(app):
            return False
        for m in app.frame_book.active:
            if restore(app,m,stamp):
                self.info="Đã quay về chiến lược được duyệt."
                self.stop.set()
                return False
        return True

    def advance(self,app,stamp):
        try:
            self._advance(app,stamp)
        except ERRORS as error:
            self.info="Chưa xác nhận được kỳ so sánh. Giữ nguyên chiến lược."
            if app.due("candidate_error",180):
                app.j.event("notice",self.info,dict(problem=type(error).__name__))

    def _advance(self,app,stamp):
        if not ready(app):
            self.stop.set()
            return
        if app.d.get("adaptations") and app.due("rollback",2) and not self.before_entry(app,stamp):
            return
        if research.resource_plan(app.machine)[0]!="normal" or app.active or app.router.line.locked():
            self.stop.set()
            return
        if self.future:
            if self.future.done():
                job,rows=self.job
                f,self.future=self.future,None
                self.job=None
                if not self.stop.is_set() and bound(app,job):
                    decision=f.result()
                    if decision:
                        changed=commit(app,job,rows,decision,stamp)
                        self.info="Đã áp dụng chiến lược mới." if changed else "Giữ chiến lược hiện tại."
            return
        if not app.due("strategy_test",8):
            return
        active=sorted(app.frame_book.active)
        if not active:
            return
        m=active[self.index%len(active)]
        self.index+=1
        grant=app.d["proof"]["frame_approval"]
        row=app.j.db.execute("""SELECT id FROM strategy_tests WHERE src=? AND grant_ref=?
                     AND minutes=? AND state='frozen'""",(app.src,grant,m)).fetchone()
        if not row:
            if freeze(app,m,stamp):
                self.info="Chờ dữ liệu mới kể từ khi chốt phương án."
            return
        job=app.j.archive.load(row[0])
        if not bound(app,job):
            return
        bars=app._rows(app.account,6000,m)
        if len(bars)>=6000 and bars[0][0]>job["start"]:
            with app.j.db:
                app.j.db.execute("UPDATE strategy_tests SET state='missing',updated=? WHERE id=?",(stamp,row[0]))
            return
        selected=window(job,bars,app.account["server_time"])
        self.counts[row[0]]=min(size_for(job["number"]),sum(r[0]>=job["start"] for r in bars))
        if not selected:
            return
        old,new=policies(app.j,job)
        self.stop=threading.Event()
        self.info="Đang đối chiếu trên cùng mẫu nến mới."
        self.job=(job,selected)
        self.future=self.pool.submit(evaluate,old,new,job["costs"],selected,job["start"],job["number"],self.stop.is_set)

    def view(self,app):
        rows=[]
        current=(app.d.get("proof") or {}).get("frame_approval")
        for key,m,stage,num,at,receipt,grant in app.j.db.execute("""SELECT id,minutes,state,number,updated,receipt,grant_ref
                FROM strategy_tests WHERE src=? ORDER BY updated DESC,rowid DESC LIMIT 12""",(app.src,)):
            state=stage if current==grant or stage not in ("active","frozen") else "past"
            item=dict(minutes=m,at=at,state=state,progress=self.counts.get(key,0),need=size_for(num))
            if receipt:
                try:
                    data=app.j.archive.load(receipt)["result"]
                    item.update(old=data["normal"]["old"]["net"],new=data["normal"]["new"]["net"],
                                stressed=data["stress"]["new"]["net"],wins=data["normal"]["wins"],
                                blocks=len(data["normal"]["blocks"]))
                except (ValueError,OSError,TypeError,KeyError):
                    item.update(state="unconfirmed")
            rows.append(item)
        authorized=oversight.permission(app)["adapt"]
        active=sorted((app.d.get("adaptations") or {}).keys(),key=int) if authorized else []
        return dict(active=active,recent=rows,message=self.info if authorized else "",authorized=authorized)
