"""Prospective research only. No capabilities for orders, settings or provider calls.

Each observation uses its first executable quote, two paper exits and the same
fill/cost rules as Forward. Evidence is separate from the paper and broker ledgers.
All timestamps in this table are UTC except the candle key and in-flight tick cursor.
"""
import json
import math
from statistics import fmean,stdev
from . import demo_learning, demo_frames, demo_context, frames, forward, indicators, replay, research
from .learning import scores
from .safeio import canonical,digest

DAY=86400
LABELS=("competing","conflict","position","busy","late","expired","abstain","rejected","cancelled",
        "unavailable","checked","unresolved","blocked")
LIMIT=2500


def compare(pairs):
    valid=[(a,b) for a,b in pairs if a is not None and b is not None and math.isfinite(a) and math.isfinite(b)]
    n=len(valid)
    delta=[a-b for a,b in valid]
    gain=fmean(delta) if n else None
    low=gain-1.96*stdev(delta)/math.sqrt(n) if n>=2 else None
    return dict(n=n,gain=round(gain,4) if n else None,lower=round(low,4) if low is not None else None,
                supported=bool(n>=30 and low>0),better=sum(d>0 for d in delta),
                same=sum(d==0 for d in delta),worse=sum(d<0 for d in delta))


def paired_summary(pairs):
    """Report the whole matched set, screen support on non-overlapping intervals only."""
    out=compare([(a,b) for a,b,start,end in pairs])
    separate=[]
    through=-1
    for a,b,start,end in sorted(pairs,key=lambda v:(v[2],v[3])):
        if start>through and start<=end:
            separate.append((a,b))
            through=end
    independent=compare(separate)
    out.update(separate=independent["n"],lower=independent["lower"],supported=independent["supported"])
    return out


def excursions(rows,side,entry,distance,start,end):
    """Maximum favourable / adverse movement in initial price risk, before fees."""
    if side not in (-1,1) or not entry or not distance or distance<=0 or not 0<start<=end:
        return
    high=low=0.
    last=start
    cursor=None
    n=0
    for t,rank,bid,ask,_ in rows:
        if t<start or t>end:
            continue
        if (cursor and (t,rank)<=cursor or t-last>15000 or not 0<bid<=ask or
                not all(map(math.isfinite,(bid,ask,entry,distance)))):
            return
        change=((bid if side==1 else ask)-entry)*side/distance
        high=max(high,change)
        low=min(low,change)
        last=t
        cursor=t,rank
        n+=1
    if n and end-last<=15000:
        return dict(mfe=round(high,4),mae=round(low,4),ticks=n)


def _curve(rows,slots,mix,cap):
    equity=top=draw=peak=0.
    n=same=opposite=0
    opened=[]
    day=None
    daily=0.
    def realize(t):
        nonlocal daily,equity,draw,top
        while opened and opened[0]["end"]<=t:
            net=opened.pop(0)["net"]
            equity+=net
            top=max(top,equity)
            draw=max(draw,top-equity)
            daily+=min(0,net)
    for item in rows:
        realize(item["start"])
        if day!=item["start"]//86400000:
            day=item["start"]//86400000
            daily=0.
        book=opened+[item]
        total=sum(p["risk"] for p in book)
        if (len(book)>slots or total>min(cap,min(p["limit"] for p in book))+1e-8
                or total-daily>min(p["day"] for p in book)+1e-8):
            continue
        conflict=any(p["side"]!=item["side"] for p in opened)
        if conflict and mix=="same":
            continue
        if opened:
            same+=int(not conflict)
            opposite+=int(conflict)
        n+=1
        peak=max(peak,total)
        # Conservative simultaneous stress, not an observed equity path.
        draw=max(draw,top-equity-sum(min(0,p["low"]) for p in book))
        opened.append(item)
        opened.sort(key=lambda p:(p["end"],p["key"]))
    realize(math.inf)
    return dict(slots=slots,mix=mix,n=n,net=round(equity,4),stress=round(draw,4),peak=round(peak,4),
                same=same,opposite=opposite)


def portfolios(rows,cap):
    ordered=sorted(rows,key=lambda r:(r["start"],-r["rank"],r["minute"],r["key"]))
    variants=[(1,"single"),(2,"same"),(2,"mixed"),(3,"same"),(3,"mixed")]
    trials=[_curve(ordered,n,mix,cap) for n,mix in variants]
    # An advisory suggestion also needs improvement in a later disjoint time window.
    suggestion=None
    if len(ordered)>=60 and trials[0]["n"]>=24:
        mid=ordered[len(ordered)//2]["start"]
        parts=([x for x in ordered if x["end"]<mid],[x for x in ordered if x["start"]>=mid])
        def improved(x,b):
            return (x["n"]>=b["n"]+5 and b["n"]>=10 and x["net"]>max(0,b["net"])
                    and x["stress"]<=b["stress"] and x["peak"]<=cap)
        for t in sorted(trials[1:],key=lambda x:-x["net"]):
            if improved(t,trials[0]) and all(improved(_curve(data,t["slots"],t["mix"],cap),
                    _curve(data,1,"single",cap)) for data in parts):
                suggestion=dict(slots=t["slots"],mix=t["mix"],risk=t["peak"],approval_required=True)
                break
    return dict(limit=1,research=True,cap=cap,trials=trials,suggested=suggestion)


def memory(j,src,m,side,stamp):
    """Point-in-time feedback from missed trades. No narrative, accounts or prices."""
    sql="""SELECT s.net/s.risk,s.category,e.state,
        EXISTS(SELECT 1 FROM outcomes r WHERE r.src=s.src AND r.paper=s.paper AND r.book='demo'
               AND r.status IN ('rejected','cancelled') AND r.known<? AND r.filled IS NULL)
        FROM shadows s
        LEFT JOIN trade_checks e ON e.src=s.src AND e.id=s.paper AND e.stage='entry' AND e.updated<?
        WHERE s.src=? AND s.minute=? AND s.side=? AND s.kind='current' AND s.state='closed'
        AND s.known<? AND s.ended<? AND s.known>? AND s.risk>0
        AND NOT EXISTS(SELECT 1 FROM manual_exits x WHERE x.src=s.src AND x.paper=s.paper)
        AND NOT EXISTS(SELECT 1 FROM outcomes o WHERE o.src=s.src AND o.paper=s.paper
           AND o.book='demo' AND o.status NOT IN ('rejected','cancelled'))
        ORDER BY s.known DESC,s.id DESC LIMIT 48"""
    rows=j.db.execute(sql,(stamp*1000,stamp,src,m,side,stamp,stamp*1000,stamp-30*DAY))
    eligible=[(r,failed) for r,c,e,failed in rows if (failed or e in ("abstain","expired","blocked") or
            e is None and c in ("competing","conflict","position","busy","late","blocked"))
            and r is not None and abs(r)<1000][:24]
    values=[r for r,_ in eligible]
    if values:
        return dict(simulated=True,execution_misses=sum(f for _,f in eligible),n=len(values),wins=sum(v>0 for v in values),mean_r=round(fmean(values),4),
                    worst_r=round(min(values),4))


def install(j):
    j.db.executescript("""
        CREATE TABLE IF NOT EXISTS shadows(
          src TEXT,id TEXT,kind TEXT,paper TEXT,ref TEXT,minute INTEGER,side INTEGER,
          stamp INTEGER,bar INTEGER,started INTEGER,category TEXT,regime TEXT,rank REAL,
          state TEXT,payload TEXT,facts TEXT,known INTEGER,ended INTEGER,risk REAL,net REAL,base REAL,low REAL,
          PRIMARY KEY(src,id)) WITHOUT ROWID;
        CREATE INDEX IF NOT EXISTS shadow_pending ON shadows(src,state,started);
        CREATE INDEX IF NOT EXISTS shadow_history ON shadows(src,stamp DESC);
        CREATE INDEX IF NOT EXISTS shadow_match ON shadows(src,paper,kind);
        CREATE INDEX IF NOT EXISTS shadow_memory ON shadows(src,minute,side,kind,state,known DESC);
        CREATE TABLE IF NOT EXISTS demo_excursions(
          src TEXT,id TEXT,basis TEXT,known INTEGER,mfe REAL,mae REAL,ticks INTEGER,
          PRIMARY KEY(src,id)) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS lab_reports(
          src TEXT,day INTEGER,stamp INTEGER,payload TEXT,PRIMARY KEY(src,day)) WITHOUT ROWID;
    """)


def section(values):
    return dict(n=len(values),wins=sum(v>0 for v in values),
                mean_r=round(fmean(values),4) if values else None)


def comparisons(db,src,stamp):
    """Paired local filters on the very same opportunities. No invented model replays."""
    pairs={k:[] for k in ("r22","management","memory","deepseek","ollama")}
    missed={}
    rows=[]
    # Query the latest bounded window. Never let a later state of a trade change an earlier result.
    data=db.execute("""SELECT s.id,s.started,s.ended,s.side,s.risk,s.net,s.minute,s.rank,s.low,s.facts,s.category,
        s.base,s.known,e.state,d.status,f.net,f.risk,f.started,f.known,f.ended,d.net,d.risk,d.known,d.ended
      FROM shadows s
      LEFT JOIN trade_checks e ON e.src=s.src AND e.id=s.paper AND e.stage='entry' AND e.updated<?
      LEFT JOIN outcomes d ON d.src=s.src AND d.paper=s.paper AND d.book='demo' AND d.known<?
      LEFT JOIN shadows f ON f.src=s.src AND f.paper=s.paper AND f.kind='r22' AND f.state='closed'
      WHERE s.src=? AND s.kind='current' AND s.known<? AND s.ended<? AND s.stamp>=?
        AND NOT EXISTS(SELECT 1 FROM manual_exits x WHERE x.src=s.src AND x.paper=s.paper)
        AND s.state='closed' AND s.risk>0
      ORDER BY s.stamp DESC,s.id DESC LIMIT ?""",(stamp,stamp*1000,src,stamp,stamp*1000,stamp-30*DAY,LIMIT))
    actual=[]
    for key,start,end,side,risk,net,m,rank,low,raw,category,base,settled,state,demo,old,oldrisk,oldstart,known,oldend,dn,dr,dk,de in data:
        facts=json.loads(raw)
        r=net/risk
        if base is not None:
            pairs["management"].append((r,base/risk,start,max(end,settled*1000)))
        if old is not None and oldrisk and oldstart==start and known<stamp and oldend<stamp*1000:
            pairs["r22"].append((r,old/oldrisk,start,max(end,oldend)))
        # Freeze the counterfactual filter at the quote, before learning its result.
        votes=facts.get("votes",{})
        for name in ("memory","deepseek","ollama"):
            if name in votes and "joint" in votes:
                pairs[name].append((r*int(votes["joint"]),r*int(votes[name]),start,end))
        rows.append(dict(start=start,end=end,side=side,risk=risk,net=net,minute=m,key=key,
                  rank=rank,low=low,limit=facts["limit"],day=facts["day"]))
        if demo=="closed" and dr and dn is not None and de and dk<stamp*1000 and de<stamp*1000:
            actual.append(dn/dr)
        if demo in ("rejected","cancelled"):
            category=demo
        elif demo:
            continue
        elif state in ("abstain","expired","blocked"):
            category=state
        elif state in ("checking","ready","checked"):
            continue
        if category in LABELS:
            missed.setdefault(category,[]).append(r)
    return rows,{k:paired_summary(v) for k,v in pairs.items()},{k:section(v) for k,v in missed.items()},section(actual)


def filters(j,src,ref,stamp,minutes,side,power,regime):
    """Freeze numeric leave-one-out filters, not extra paid inference or fictitious decisions."""
    choices={}
    for model,v,strong in j.db.execute("""SELECT model,direction,strong FROM forecasts
          WHERE src=? AND ref=? AND m=? AND target=? AND answer<target AND stamp<target""",
          (src,ref,minutes,stamp)):
        choices[model]=bool(v==side and power>=(1.25 if strong else 1))
    past=memory(j,src,minutes,side,stamp)
    if past and past["n"]>=8:
        choices["memory"]=past["mean_r"]>-.25
    if not choices:
        return {}
    return dict(joint=all(choices.values()),**{k:all(v for name,v in choices.items() if name!=k) for k in choices})


def experience_at(j,src,ref,m,regime,stamp):
    """Independent record of recent outcomes. Never change a pre-approved policy."""
    sql="""SELECT side,net/risk,started,ended FROM shadows WHERE src=? AND minute=? AND ref=?
        AND kind='current' AND regime=? AND state='closed' AND known<? AND ended<? AND known>?
        ORDER BY started DESC LIMIT 96"""
    history=j.db.execute(sql,(src,m,ref,regime,stamp,stamp*1000,stamp-30*DAY))
    bound=stamp*1000
    seen={1:[],-1:[]}
    for side,r,start,end in history:
        if end>=bound or r is None or not math.isfinite(r):
            continue
        bound=start
        seen[side].append(max(-2,min(2,r)))
    return {str(side):section(r[:20]) for side,r in seen.items() if r}


class Observatory:
    def __init__(self,j,d):
        install(j)
        self.recent={}
        self.cache={}
        self.diagnostic=""
        self.preview=None
        self.pin(j,d)

    def pin(self,j,d):
        """Pin the last pre-R23 approved strategies once. No approval transfers to the new build."""
        proof=d.get("proof") or {}
        if (not demo_frames.enabled(d) or not proof.get("accepted") or not proof.get("extras")
                or "plans" in proof["extras"] or not d.get("source")):
            return
        key="r22control:"+d["source"]
        if j.get(key):
            return
        try:
            owner=j.archive.load(proof["frame_approval"])["decision"]
            if (owner["source"]!=d["source"] or owner["frames"]!=proof["frames"] or
                owner["extras"]!=proof["extras"] or owner["protection"]!=proof["build"]):
                return
            sealed={}
            for k in proof["frames"]:
                record=demo_frames.effective(d,k)
                b=j.archive.load(record["ref"])
                if b["source"]==d["source"] and demo_frames.record(b)==record:
                    sealed[k]=record["ref"]
            if sealed:
                j.put(key,sealed)
        except demo_frames.ERRORS:
            self.diagnostic="Chưa đọc được phiên bản đối chứng. Không suy diễn kết quả."

    @staticmethod
    def can_sample(app):
        a=app.account
        d=app.d
        return bool(not app.offline and app.src and app.settings["research"] and app.frame_book.active
               and demo_frames.enabled(d) and d["proof"].get("accepted") and not d["paused"]
               and not d["locks"] and not d.get("gap") and not d.get("settling")
               and d["source"]==app.src and demo_learning.build_allowed(app)
               and app.available_space and not app.control.broken and not app.read_error
               and not app.info.get("conflicts") and app.quality.get("state")=="ok"
               and a and a["connected"] and a["fresh"] and demo_learning.allowed(a)
               and not a["foreign"] and not a["orders"] and not app.event_check
               and (not a["positions"] or len(a["positions"])==1 and d["exposure"] and app.guard
                    and a["positions"][0].get("id") in app.guard.get("owned",()))
               and research.resource_plan(app.machine)[0]!="rest")

    def sample(self,app,stamp,reason=None):
        if not self.can_sample(app) or app.calendar.blocker(stamp):
            return
        a=app.account
        clock=a["tick_ms"]//1000
        if reason is None:
            reason=("position" if app.d["exposure"] or app.d["pending"] or a["positions"] else
                "busy" if app.reviews_ai.current or app.reviews_ai.ticket or app.router.line.locked() else
                "unavailable" if not app.model.get("ready") else "blocked" if app.runtime_blockers else "late")
        for m,c in app.frame_book.active.items():
            width=m*60
            if clock%width>=60 or not replay.before_rollover(clock,width):
                continue
            key=(app.src,clock//width,c["id"],app.info.get("last"))
            if self.recent.get(m)==key:
                continue
            spec=demo_frames.spec_for(a,c)
            if not app._spec_for(c,None) or spec["profile"]!=app.frames.profiles[m]:
                continue
            bars=app._rows(spec,800,m)
            if (len(bars)<120 or bars[-1][0]+width!=clock//width*width or frames.seconds(bars[-1])!=width
                    or not bars[-1][9]>0):
                continue
            self.recent[m]=key
            k=replay.costs(spec,app.observed)
            paper=digest([app.src,c["id"],bars[-1][0]])[:28]
            if (not k["measured"] or app.j.db.execute("SELECT 1 FROM shadows WHERE src=? AND paper=?",
                    (app.src,paper)).fetchone()):
                continue
            try:
                state=indicators.regime(bars)["state"]
                self.capture(app,c["id"],c["policy"],spec,k,bars,paper,stamp,reason,state,"current")
                baseline=(app.j.get("r22control:"+app.src) or {}).get(str(m))
                if baseline:
                    policy=app.j.archive.load(baseline)["execution"]
                    if policy["profile"]==spec["profile"]:
                        self.capture(app,baseline,policy,spec,k,bars,paper,stamp,reason,state,"r22")
            except (KeyError,ValueError,TypeError,IndexError,ArithmeticError):
                self.diagnostic="Không xác minh được tín hiệu nghiên cứu. Đã loại mẫu."

    def capture(self,app,ref,policy,spec,k,bars,paper,stamp,reason,regime,kind):
        score=scores(policy,bars)[-1]
        if not math.isfinite(score) or not policy["threshold"]>0 or abs(score)<policy["threshold"]:
            return
        ident=digest([paper,kind])
        d=forward.prepare(spec,bars,policy,ref,k,ident,score,learning=True)
        if not d or d["status"]!="open" or not d.get("risk"):
            return
        m=frames.span(policy)//60
        offset=d["offset"]
        start=d["opened"]-1000*offset
        limits=spec["profile"]["limits"] or app.d["caps"]
        if d["risk"]>min(limits["position"],app.d["caps"]["position"]):
            return
        power=abs(score)/policy["threshold"]
        ind=demo_context.indicators(bars)
        if not ind:
            return
        priority=demo_context.rank(d["side"],score,policy,ind,k["spread"]/bars[-1][9],bars[-1][4]-bars[-1][1])
        target=bars[-1][0]+m*60-offset
        votes=filters(app.j,app.src,ref,target,m,d["side"],power,regime) if kind=="current" else {}
        facts=dict(limit=min(limits["total"],app.d["caps"]["total"]),day=min(limits["daily"],app.d["caps"]["daily"]),
                   votes=votes,regime=regime,version=1)
        with app.j.db:
            app.j.db.execute("""INSERT OR IGNORE INTO shadows
              VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,'open',?,?,NULL,NULL,?,NULL,NULL,NULL)""",
                (app.src,ident,kind,paper,ref,m,d["side"],stamp,d["signal"],start,reason,regime,
                 priority,canonical(d),canonical(facts),d["risk"]))
        self.cache.clear()

    def classify(self,app,p,reason):
        if not p.get("side") or reason not in LABELS:
            return
        with app.j.db:
            app.j.db.execute("""UPDATE shadows SET category=? WHERE src=? AND paper=? AND kind='current'
                    AND category NOT IN ('position','busy')""",(reason,app.src,p["id"]))
        self.cache.clear()

    def advance(self,app,stamp,ticks=None):
        if not app.src or not app.account or not app.available_space or app.control.broken:
            return
        j=app.j
        pending=j.db.execute("""SELECT id,minute,ref,payload FROM shadows
            WHERE src=? AND state='open' ORDER BY started LIMIT 128""",(app.src,)).fetchall()
        if not pending:
            return
        entries=[(i,m,r,json.loads(x)) for i,m,r,x in pending]
        if ticks is None:
            begin=min(d["last"][0] for i,m,r,d in entries)
            ticks=app.market.ticks(app.account,begin,app.account["tick_ms"]+1,4096)
        if not ticks:
            return
        closed={}
        dirty=[]
        for ident,m,ref,d in entries:
            old=d["last"]
            width=m*60
            if old[0]//(width*1000)<ticks[-1][0]//(width*1000) and ref not in closed:
                active=app.frame_book.active.get(m)
                policy=active["policy"] if active and active["id"]==ref else app.j.archive.load(ref)["execution"]
                bars=app._rows(dict(app.account,profile=policy["profile"]),800,m)
                values=scores(policy,bars) if bars else []
                closed[ref]={b[0]:(b,score) for b,score in zip(bars[-12:],values[-12:])}
            forward.advance(d,ticks,closed.get(ref))
            if old==d["last"] and d["status"]=="open":
                continue
            if d["status"]=="closed":
                ended=d["B"]["closed"]-d["offset"]*1000
                known=max(stamp,math.ceil((max(d[b]["closed"] for b in ("A","B"))-d["offset"]*1000)/1000))
                low=min(mark[1] for mark in d["marks"])
                net=d["B"]["pnl"]
                base=d["A"]["pnl"]
            else:
                ended=low=net=base=None
                known=stamp if d["status"]=="unknown" else None
            dirty.append((d["status"],canonical(d),known,ended,net,base,low,app.src,ident))
        if dirty:
            with j.db:
                j.db.executemany("""UPDATE shadows SET state=?,payload=?,known=?,ended=?,net=?,base=?,low=?
                      WHERE src=? AND id=? AND state='open'""",dirty)
            if any(v[0]!="open" for v in dirty):
                self.cache.clear()

    def tick(self,app,stamp):
        if app.offline or not app.settings["research"] or not app.available_space or not app.account:
            return
        if not app.info.get("conflicts") and app.quality.get("state")=="ok" and not app.read_error:
            self.advance(app,stamp)
        self.sample(app,stamp)

    def report(self,app,stamp):
        db=app.j.db
        rows,pairs,missed,actual=comparisons(db,app.src,stamp)
        totals=dict(db.execute("""SELECT state,count(*) FROM shadows WHERE src=? AND stamp>=?
                   AND stamp<=? AND kind='current' GROUP BY state""",(app.src,stamp-30*DAY,stamp)))
        cap=(app.d.get("caps") or {}).get("total") or 0
        return dict(stamp=stamp,matched=len(rows),open=totals.get("open",0),unknown=totals.get("unknown",0),
            missed=missed,compare=pairs,portfolio=portfolios(rows,cap),demo=actual,
            diagnostic=self.diagnostic,window=30)

    def panel(self,app,stamp):
        m=app.frames.selected
        c=app.frame_book.active.get(m)
        if (not c or not app.src or not app.account or not app.account["connected"] or
                not app.settings["research"] or app.info.get("conflicts") or app.quality.get("state")!="ok"):
            return
        key=(app.src,m,c["id"],app.info.get("last"))
        if not self.preview or self.preview[0]!=key:
            bars=app._rows(demo_frames.spec_for(app.account,c),800,m)
            if len(bars)<120 or not bars[-1][9]:
                return
            try:
                view=self.context(app,c,bars,stamp)
                if not view:
                    return
                self.preview=key,dict(view,minutes=m,bar=bars[-1][0],style=c["policy"]["style"])
            except (ArithmeticError,KeyError,ValueError,IndexError):
                return
        return self.preview[1]

    def context(self,app,c,bars,stamp):
        from . import council
        p=c["policy"]
        m=frames.span(p)//60
        regime=indicators.regime(bars)
        if p["kind"]=="council":
            view=council.inspect(p,bars)
        else:
            # Advisory votes for frozen, older policies. Only an approved recipe
            # supplies its direction. Related signals share a single vote.
            ind=demo_context.indicators(bars)
            if not ind:
                return {}
            last=bars[-1]
            atr=last[9]
            close=last[4]
            prior=bars[-21:-1]
            votes=dict(trend=ind["ema_slope_atr"]+(close-last[8])/atr*.25,
                       revert=-(ind["band_z"] or 0)/2,
                       histogram=ind["macd_hist_atr"]*4,
                       strength=(last[7]-50)/25,
                       pressure=(close-last[1])/atr*min(2,ind["tick_activity"] or 0),
                       breakout=(max(0,close-max(r[2] for r in prior))+min(0,close-min(r[3] for r in prior)))/atr)
            state=regime["state"]
            trend=state in ("up","down","break","expanding")
            weights={k:1. for k in votes}
            weights.update(trend=1.6 if trend else .65,revert=.45 if trend else 1.55,
                           breakout=1.5 if trend else .7,pressure=.5 if state in ("noise","shock") else 1.)
            past=experience_at(app.j,app.src,c["id"],m,state,stamp)
            for name,v in votes.items():
                prior=past.get("1" if v>0 else "-1")
                if v and prior and prior["n"]>=5:
                    weights[name]*=max(.65,min(1.35,1+prior["mean_r"]*.3))
            total=sum(weights.values())
            items=[dict(method=k,vote=round(math.tanh(v),4),weight=round(weights[k]/total,5)) for k,v in votes.items()]
            view=dict(opinions=items,regime=regime,
                      score=round(council.vote([v["vote"] for v in items],[v["weight"] for v in items]),4))
        view["scope"]="trained" if p["kind"]=="council" else "advisory"
        return view

    def audit(self,app,stamp):
        """Persist one small daily projection. Archive immutable prior snapshots at the day boundary."""
        report=self.report(app,stamp)
        db=app.j.db
        src=app.src
        windows={}
        for days in (1,7,30):
            data=[v for v, in db.execute("""SELECT net/risk FROM outcomes WHERE src=? AND book='demo'
                 AND status='closed' AND measured=1 AND net IS NOT NULL AND risk>0
                 AND ended>=? AND ended<? AND known<? ORDER BY ended DESC LIMIT 4096""",
                 (src,(stamp-days*DAY)*1000,stamp*1000,stamp*1000))]
            windows[str(days)]=section(data)
        rows=[v for v, in db.execute("""SELECT net/risk FROM outcomes WHERE src=? AND book='demo'
                AND status='closed' AND measured=1 AND net IS NOT NULL AND risk>0 AND ended>=? AND ended<? AND known<?
                ORDER BY ended DESC LIMIT 40""",(src,(stamp-30*DAY)*1000,stamp*1000,stamp*1000))]
        drift=bool(len(rows)==40 and fmean(rows[:20])<0 and fmean(rows[:20])<fmean(rows[20:])-.25)
        model=peer_metrics(db,src,stamp)
        walk=db.execute("""SELECT count(*),avg(mfe),avg(mae) FROM demo_excursions x JOIN outcomes o
              ON x.id=o.id AND x.src=o.src AND o.book='demo' WHERE x.src=? AND o.status='closed'
              AND o.known<=x.known*1000 AND x.known<? AND o.ended>=? AND x.ticks>0""",
              (src,stamp,(stamp-30*DAY)*1000)).fetchone()
        criteria=dict(closed=windows["30"]["n"],mean_r=windows["30"]["mean_r"],win_count=windows["30"]["wins"],
                      mfe=round(walk[1],4) if walk[0] else None,mae=round(walk[2],4) if walk[0] else None,
                      managed=report["compare"]["management"]["gain"],
                      missed=sum(b["wins"] for b in report["missed"].values()),
                      tiebreak=report["compare"]["r22"]["gain"],coverage=report["matched"],
                      drift=drift if len(rows)==40 else None)
        suggestions=[]
        if drift:
            suggestions.append("Hiệu quả Demo gần đây giảm. Rà soát từng khung trước khi đổi chiến lược.")
        if report["unknown"]:
            suggestions.append("Đối chiếu khoảng thiếu tick. Các mẫu này chưa dùng để so sánh.")
        if report["portfolio"]["suggested"]:
            suggestions.append("Có phương án giới hạn khác trong mô phỏng. Cần anh duyệt riêng để thay đổi.")
        if criteria["missed"] and report["matched"]>=20:
            top=max(report["missed"],key=lambda k:report["missed"][k]["wins"])
            if report["missed"][top]["n"]>=5 and report["missed"][top]["mean_r"]>0:
                suggestions.append("Nên kiểm tra riêng nguyên nhân bỏ qua có kết quả giả định dương.")
        if not suggestions:
            suggestions.append("Tiếp tục đối chiếu trên nến mới. Giữ nguyên giới hạn hiện tại.")
        from . import library
        report.update(reading=library.progress(app.j,app.src),criteria=criteria,drift=drift,paths=walk[0],models=model,windows=windows,
                      suggestions=suggestions)
        with db:
            db.execute("""INSERT INTO lab_reports VALUES(?,?,?,?) ON CONFLICT(src,day) DO UPDATE
                    SET stamp=excluded.stamp,payload=excluded.payload WHERE excluded.stamp>=stamp""",
                    (src,stamp//DAY,stamp,canonical(report)))
        self.cache[src]=report
        return report

    def view(self,app,stamp):
        if not app.src:
            return {}
        rows=app.j.db.execute("SELECT payload FROM lab_reports WHERE src=? AND stamp<=? ORDER BY day DESC LIMIT 8",
                              (app.src,stamp)).fetchall()
        reports=[json.loads(row[0]) for row in rows]
        out=dict(reports[0]) if reports else {}
        out.update(history=[dict(stamp=r["stamp"],n=r["matched"],demo=r["windows"]["1"]["n"],
                gain=r["compare"]["r22"]["gain"]) for r in reports])
        return out


def peer_metrics(db,src,stamp):
    """Synchronized opportunities. Exclude partial/out-of-order/unknown fills."""
    values={}
    for model,version,dt,tokens,direction,strong,side,risk,net,raw in db.execute("""
      SELECT f.model,f.version,f.elapsed,f.tokens,f.direction,f.strong,s.side,s.risk,s.net,s.payload
      FROM forecasts f LEFT JOIN shadows s ON s.src=f.src AND s.ref=f.ref AND s.minute=f.m
         AND s.kind='current' AND s.state='closed' AND s.known<? AND s.ended<? AND s.started>=f.target*1000
         AND s.started<(f.target+60)*1000
      WHERE f.src=? AND f.stamp>=? AND f.answer<? AND f.answer<f.target
      ORDER BY f.stamp DESC LIMIT 4096""",(stamp,stamp*1000,src,stamp-30*DAY,stamp)):
        key=model,version
        bucket=values.setdefault(key,dict(model=model,version=version[:32],frames=0,seconds=[],tokens=0,
                      measured=0,approved=0,wins=0,avoided=0,missed=0,realized=0.))
        bucket["frames"]+=1
        bucket["seconds"].append(dt)
        bucket["tokens"]+=tokens or 0
        if not risk or risk<=0 or net is None or not side:
            continue
        bucket["measured"]+=1
        p=json.loads(raw)
        if direction==side and (not strong or abs(p["score"])>=1.25*p["threshold"]):
            bucket["approved"]+=1
            bucket["wins"]+=int(net>0)
            bucket["realized"]+=net/risk
        elif net>0:
            bucket["missed"]+=1
        elif net<0:
            bucket["avoided"]+=1
    for value in values.values():
        n=value["measured"]
        value["mean_r"]=round(value.pop("realized")/n,4) if n else None
        value.pop("realized",None)
        value["seconds"]=round(fmean(value["seconds"]),2)
    return list(values.values())[:8]


def path(j,src,ident,stamp):
    row=j.db.execute("""SELECT x.mae,x.mfe,x.ticks FROM demo_excursions x JOIN outcomes o
        ON o.src=x.src AND o.id=x.id AND o.book='demo'
        WHERE x.src=? AND x.id=? AND o.status='closed' AND o.measured=1 AND x.ticks>0
        AND o.ended<? AND o.known<=x.known*1000 AND x.known<?""",(src,ident,stamp*1000,stamp)).fetchone()
    if row:
        return dict(mae=row[0],mfe=row[1],ticks=row[2])


def measure(app,stamp):
    """Reconcile one owned Demo deal at a time. No metrics for other positions or unobserved intervals."""
    from .terminal import demo_rows
    j=app.j
    src=app.src
    row=j.db.execute("""SELECT o.id,o.known FROM outcomes o LEFT JOIN demo_excursions x
          ON o.src=x.src AND o.id=x.id WHERE o.src=? AND o.book='demo' AND o.measured=1
          AND o.status='closed' AND o.known<? AND o.ended<? AND o.filled>0 AND o.ended>=o.filled
          AND (x.id IS NULL OR x.known*1000<o.known OR (x.ticks=0 AND x.known<? AND o.ended>?))
          ORDER BY o.ended DESC LIMIT 1""",(src,stamp*1000,stamp*1000,stamp-1800,(stamp-2*DAY)*1000)).fetchone()
    if not row:
        return
    values=demo_rows(j,src,ids={row[0]})
    if len(values)!=1 or values[0].get("status")!="closed":
        return
    d=values[0]
    start=min(f["time"] for f in d["fills"] if f["entry"]==0)
    end=max(f["time"] for f in d["fills"] if f["entry"] in (1,3))
    distance=abs(d["actual"]-d["sl"])
    data=app.market.ticks(app.account,start,end+1,50001)
    movement=excursions(data,d["side"],d["actual"],distance,start,end) if len(data)<=50000 else None
    basis=digest([row[1],d["actual"],d["sl"],start,end])
    with j.db:
        j.db.execute("INSERT OR REPLACE INTO demo_excursions VALUES(?,?,?,?,?,?,?)",
            (src,d["id"],basis,stamp,(movement or {}).get("mfe"),(movement or {}).get("mae"),
             (movement or {}).get("ticks",0)))
