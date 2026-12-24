"""Point-in-time memory projected from the original journals. No text or identifiers reach the model."""
import json
import math
from collections import defaultdict
from statistics import fmean
from . import frames
from .safeio import canonical, digest

CAP=1200
DAY=86400
COLUMNS=(("ema_gap_atr",2),("range_atr",2),("body_atr",1),("rsi",.3),
         ("spread_atr",.2),("strength",2),("move_3_atr",2))


def install(j):
    j.db.executescript("""
    CREATE INDEX IF NOT EXISTS trade_memory ON trade_checks(src,stage,updated DESC,id DESC);
    CREATE TABLE IF NOT EXISTS memory_changes(
         seq INTEGER PRIMARY KEY,src TEXT,t INTEGER,scope TEXT,state TEXT,weight REAL,n INTEGER,basis TEXT);
    CREATE INDEX IF NOT EXISTS memory_log ON memory_changes(src,seq DESC);
    """)


def finite(v):
    return type(v) in (int,float) and math.isfinite(v)


def identity(f):
    m,side=f.get("minutes"),f.get("side")
    if (type(m) is not int or m not in frames.MINUTES or type(side) is not int or
            side not in (-1,1) or not all(finite(f.get(k)) for k,_ in COLUMNS)):
        return
    gap=f["ema_gap_atr"]*side
    return (m,side,1 if gap>.3 else -1 if gap<-.3 else 0,int(bool(f.get("event"))))


def read(j,src,stamp):
    # first-known time and execution time must BOTH precede the current decision.
    # Work on the latest bounded window, while preserving all underlying evidence.
    sql="""WITH items AS (
          SELECT src,id,state,updated,facts FROM trade_checks
          WHERE src=? AND stage='entry' AND updated<? ORDER BY updated DESC,id DESC LIMIT ?)
        SELECT e.id,e.state,e.facts,a.status,a.net,a.risk,a.known,a.ended,a.measured,
            b.status,b.net,b.risk,b.known,b.ended,b.measured,
            d.status,d.net,d.risk,d.known,d.ended,d.measured,c.state,c.facts,b.filled,b.ended,d.filled,d.ended
        FROM items e
        LEFT JOIN outcomes a ON a.src=e.src AND a.id=e.id AND a.book='A'
        LEFT JOIN outcomes b ON b.src=e.src AND b.id=e.id AND b.book='B'
        LEFT JOIN outcomes d ON d.src=e.src AND d.paper=e.id AND d.book='demo'
        LEFT JOIN trade_checks c ON c.src=e.src AND c.id=d.id AND c.stage='outcome'"""
    def result(leg):
        status,net,risk,known,end,measured=leg
        if (status=='closed' and measured and finite(net) and finite(risk) and risk>0 and
                finite(known) and finite(end) and 0<max(known,end)<stamp*1000 and
                min(known,end)>0 and abs(net/risk)<=1000):
            return round(net/risk,5),max(known,end)//1000
        return None,0
    cases={}
    for row in j.db.execute(sql,(src,stamp,CAP)):
        ident,state,raw=row[:3]
        if ident in cases:
            # Two executions cannot be attributed to one opportunity unambiguously.
            cases[ident]["demo"]=None
            continue
        f=json.loads(raw)
        a,at=result(row[3:9])
        b,bt=result(row[9:15])
        d,dt=result(row[15:21])
        actual=json.loads(row[22]) if row[22] else {}
        if (state!="checked" or row[21]=="unsettled" or actual.get("side")!=f.get("side") or
            actual.get("minutes")!=f.get("minutes") or not finite(actual.get("net_r")) or d is None or
            abs(actual["net_r"]-d)>.0001):
            d=None
        if a is None or b is None:
            a=b=None
        cases[ident]=dict(key=identity(f),state=state,features=f,a=a,b=b,demo=d,dt=dt,pt=max(at,bt),
                          analyzed=row[21]=="done",id=ident,sim_span=row[23:25],demo_span=row[25:27])
    return list(cases.values())


def groups(cases):
    buckets=defaultdict(list)
    for row in cases:
        if not row["key"]:
            continue
        if row["demo"] is not None:
            channel,t,v="demo",row["dt"],row["demo"]
        elif row["state"]=="abstain" and row["b"] is not None:
            channel,t,v="declined_sim",row["pt"],row["b"]
        else:
            continue
        buckets[(channel,*row["key"])].append((t,v,row))
    for key,items in buckets.items():
        items.sort(key=lambda x:(x[0],x[2]["id"]),reverse=True)
        yield key,items[:64]


def confidence(items,stamp):
    n=len(items)
    age=max(0,stamp-items[0][0])/DAY
    recent=[max(-2,min(2,r)) for _,r,_ in items[:4]]
    earlier=[max(-2,min(2,r)) for _,r,_ in items[4:]]
    state="active" if n>=8 else "learning"
    if age>30:
        state="stale"
    elif len(earlier)>=4 and abs(fmean(earlier))>=.2 and abs(fmean(recent))>=.2 and fmean(earlier)*fmean(recent)<0:
        state="suspended"
    weight=n/(n+12)*2**(-age/14) if state in ("active","learning") else 0
    return state,round(weight,3)


def recall(j,src,facts,stamp):
    return context(j,src,facts,stamp)[1]


def setup(facts):
    """Relationship of this signal to the last closed body, not a permanent strategy label."""
    side,body=facts.get("side"),facts.get("body_atr")
    if side not in (-1,1) or not finite(body) or not body:
        return "neutral"
    return "reversal" if side*body<0 else "momentum"


def lessons(j,src,facts,stamp,cases):
    """One chronological, non-overlapping sample per channel. Net R, no future outcomes."""
    groups=defaultdict(list)
    key=identity(facts)
    if not key:
        return {}
    route=setup(facts)
    for row in cases:
        if row["key"]!=key or setup(row["features"])!=route:
            continue
        if row["demo"] is not None:
            groups["demo"].append((*row["demo_span"],row["demo"]))
        elif row["state"] in ("abstain","expired") and row["b"] is not None:
            channel="declined" if row["state"]=="abstain" else "expired"
            groups[channel].append((*row["sim_span"],row["b"]))
    # Match only a verdict received before the simulated exit. Older observations
    # without a verdict still contribute to the independent paper record.
    rows=j.db.execute("""SELECT b.filled,b.ended,b.net/b.risk,json_extract(s.payload,'$.body_side'),
               CASE WHEN (r.finished+1)*1000<=b.ended AND r.finished<? THEN r.state END
        FROM outcomes b JOIN signals s ON s.src=b.src AND s.id=b.id AND s.book='practice'
        LEFT JOIN practice_reviews r ON r.src=b.src AND r.id=b.id
        WHERE b.src=? AND b.book='practice_B' AND b.status='closed' AND b.measured=1 AND b.risk>0
          AND b.known<? AND b.known>? AND b.ended<? AND json_extract(s.payload,'$.paper_only')=1
          AND json_extract(s.payload,'$.costs.profile.minutes')=? AND json_extract(s.payload,'$.side')=?
        ORDER BY b.filled DESC,b.id LIMIT 120""",(stamp,src,stamp*1000,(stamp-30*DAY)*1000,stamp*1000,key[0],key[1]))
    for begin,end,value,body,opinion in rows:
        if body in (-1,0,1) and setup(dict(body_atr=body,side=key[1]))==route:
            groups["paper"].append((begin,end,value,opinion))
    result={}
    for channel,group in groups.items():
        valid=[(a,b,v,tag[0] if tag else None) for a,b,v,*tag in group if all(finite(x) for x in (a,b,v)) and
               (stamp-30*DAY)*1000<=a<b<stamp*1000 and abs(v)<=1000]
        last=0
        values=[]
        decisions=[]
        for begin,end,value,opinion in sorted(valid,key=lambda item:item[0]):
            if begin>=last:
                last=end
                values.append(value)
                if channel=="paper":
                    decisions.append(opinion)
        values=values[-20:]
        if values:
            result[channel]=dict(n=len(values),wins=sum(v>0 for v in values),losses=sum(v<0 for v in values),
                                 mean_r=round(fmean(values),3),last_r=round(values[-1],3))
            if decisions:
                for verdict in ("consistent","abstain"):
                    subset=[v for v,d in zip(values,decisions[-20:]) if d==verdict]
                    if subset:
                        result[channel][verdict]=dict(n=len(subset),wins=sum(v>0 for v in subset),
                                                     losses=sum(v<0 for v in subset))
    return result


def context(j,src,facts,stamp):
    """One point-in-time cut for both the broad feedback and the nearest cases."""
    target=identity(facts)
    result={}
    broader=[]
    cases=read(j,src,stamp)
    if facts.get("setup"):
        summary=lessons(j,src,facts,stamp,cases)
        if summary:
            result["lessons"]=summary
    for key,items in groups(cases):
        if not target or key[1:3]!=target[:2]:
            continue
        state,weight=confidence(items,stamp)
        if not weight:
            continue
        if key[0]=="demo":
            broader.extend((t,v) for t,v,_ in items if stamp-t<=30*DAY)
        if key[1:]!=target:
            continue
        ranked=[]
        for t,value,row in items:
            age=max(0,stamp-t)/DAY
            distance=fmean(min(3,abs(row["features"][k]-facts[k])/scale) for k,scale in COLUMNS)
            if age<=30 and distance<=.8:
                ranked.append((distance+age/28,-t,value))
        if not ranked:
            continue
        nearby=sorted(ranked,key=lambda r:r[:2])[:8]
        values=[r[2] for r in nearby]
        streak=0
        for _,_,v in sorted(ranked,key=lambda r:r[1]):
            if v>=0:
                break
            streak+=1
        result[key[0]]=dict(n=len(values),mean_r=round(fmean(values),3),worst_r=round(min(values),3),
             wins=sum(v>0 for v in values),loss_streak=streak,weight=min(weight,round(len(values)/8,3)),
             provisional=state!="active")
    values=[v for t,v in sorted(broader,key=lambda r:r[0],reverse=True)[:20]]
    return (dict(n=len(values),mean_r=round(fmean(values),4) if values else None,
                 wins=sum(v>0 for v in values),last_r=values[:4]), result)


def critique(j,src,ident,outcome,stamp):
    """Reconstruct the initial, bounded numeric inputs. Never copy a note, ticket or raw quote."""
    row=j.db.execute("""SELECT d.paper,e.facts FROM outcomes d JOIN trade_checks e
          ON d.src=e.src AND d.paper=e.id AND e.stage='entry' AND e.state='checked'
          WHERE d.src=? AND d.book='demo' AND d.id=? AND d.status='closed' AND e.updated<?""",
          (src,ident,stamp)).fetchone()
    if not row:
        return {}
    paper,raw=row
    f=json.loads(raw)
    if (f.get("side") not in (-1,1) or f.get("minutes") not in frames.MINUTES or
            any(f.get(k)!=outcome.get(k) for k in ("side","minutes"))):
        return {}
    features=tuple(k for k,_ in COLUMNS)+("target_over_stop","spread_over_stop","move_12_atr")
    initial={k:f[k] for k in features if finite(f.get(k)) and abs(f[k])<=1000}
    context=dict(initial=initial)
    streak=((f.get("memory") or {}).get("demo") or {}).get("loss_streak")
    if type(streak) is int and 0<=streak<=64:
        context["prior_losses"]=streak
    paired={book:round(net/risk,4) for book,net,risk in j.db.execute("""SELECT book,net,risk
        FROM outcomes WHERE src=? AND id=? AND book IN ('A','B') AND measured=1 AND status='closed'
        AND risk>0 AND known>0 AND ended>0 AND known<? AND ended<?""",(src,paper,stamp*1000,stamp*1000))
        if finite(net) and finite(risk) and abs(net/risk)<=1000}
    if len(paired)==2:
        context["paper_r"]=dict(hold=paired["A"],managed=paired["B"])
    return context


def audit(j,src,stamp):
    cases=read(j,src,stamp)
    pairs=[r for r in cases if r["a"] is not None and r["state"] in ("checked","abstain")]
    matched=[r for r in pairs if r["demo"] is not None]
    refused=[r for r in pairs if r["state"]=="abstain"]
    real=[r for r in cases if r["demo"] is not None]
    rules=[]
    latest=j.get("experience:weights:"+src,{})
    current={}
    with j.db:
        for key,items in groups(cases):
            state,weight=confidence(items,stamp)
            channel,minutes,side,trend,event=key
            scope=canonical(key)
            basis=digest([(t,v,row["id"]) for t,v,row in items])
            rules.append(dict(channel=channel,minutes=minutes,side=side,trend=trend,event=bool(event),
                state=state,weight=weight,n=len(items),last=items[0][0],losses=sum(x[1]<0 for x in items[:8])))
            current[scope]=[state,basis]
            if latest.get(scope)!=current[scope]:
                j.db.execute("INSERT INTO memory_changes(src,t,scope,state,weight,n,basis) VALUES(?,?,?,?,?,?,?)",
                             (src,stamp,scope,state,weight,len(items),basis))
        for scope in set(latest)-set(current):
            j.db.execute("INSERT INTO memory_changes(src,t,scope,state,weight,n,basis) VALUES(?,?,?,?,0,0,?)",
                         (src,stamp,scope,"withdrawn",latest[scope][1]))
        if current!=latest:
            j.db.execute("INSERT OR REPLACE INTO kv VALUES(?,?)",("experience:weights:"+src,canonical(current)))
    changes=[dict(t=t,scope=json.loads(scope),state=state,weight=weight,n=n)
             for t,scope,state,weight,n in j.db.execute("""SELECT t,scope,state,weight,n FROM memory_changes
               WHERE src=? ORDER BY seq DESC LIMIT 12""",(src,))]
    return dict(window=CAP,decisions=len(cases),expired=sum(r["state"]=="expired" for r in cases),
        unavailable=sum(r["state"]=="unavailable" for r in cases),checked=sum(r["state"]=="checked" for r in cases),
        pairs=len(pairs),matched=len(matched),executed=len(real),reviewed=sum(r["analyzed"] for r in real),
        declined=len(refused),missed=sum(r["b"]>0 for r in refused),avoided=sum(r["b"]<0 for r in refused),
        declined_r=round(sum(r["b"] for r in refused),4),demo_r=round(sum(r["demo"] for r in matched),4),
        a_r=round(sum(r["a"] for r in matched),4),b_r=round(sum(r["b"] for r in matched),4),
        demo_minus_b=round(sum(r["demo"]-r["b"] for r in matched),4),
        rules=sorted(rules,key=lambda r:r["last"],reverse=True),changes=changes)
