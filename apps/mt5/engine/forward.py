"""Precommitted paired paper decisions on newly observed bid/ask only."""
import json
import math
from statistics import fmean
from .safeio import canonical,digest
from . import ledger, frames, news as events
from .replay import STANDARDS,ratchet,changes_valid,adjust_at_open,barrier,before_rollover,protection,record_extreme,valid_marks
from .learning import scores
from .market import key_for


def history(j,src,start=0,end=2**62,limit=500,ref=None):
    query="SELECT payload FROM signals WHERE src=? AND book='pair' AND t>=? AND t<? "
    params=[src,start,end]
    if ref:
        query+="AND policy=? "
        params.append(ref)
    query+="ORDER BY t DESC,rowid DESC LIMIT ?"
    params.append(limit)
    return [json.loads(s) for (s,) in j.db.execute(query,params)]


def open_pair(j,src,width):
    for ref,raw in j.db.execute("SELECT policy,payload FROM signals WHERE src=? AND book='pair' AND status='open'",(src,)):
        entry=json.loads(raw)
        if frames.span(entry.get("costs",{}))==width:
            return ref,entry
    return None


def record_mark(d,value):
    """Keep a running high and its following minimum for each rise to a new high.
    Monotone rises coalesce. This preserves daily lows and drawdown in time order
    for any positive lot multiplier without storing every quote in the decision.
    """
    marks=d.get("marks")
    if not marks:  # Do not reconstruct an unobserved path for an older position.
        return
    record_extreme(marks,round(value,6))


def evidence_ok(r,src,ref,after):
    try:
        k=r["costs"]
        a,b=r["A"],r["B"]
        width=frames.span(k)
        side=r["side"]
        if not valid_marks(r.get("marks"),b["pnl"]):
            return False
        if r.get("preview") or r.get("learning") or not (r["status"]=="closed" and k["measured"] is True and r["version"]==STANDARDS["version"]
                and after<=r["created"] and r["source"]==src and r["ref"]==ref and side in (-1,1)
                and r["signal"]%width==0 and r["deadline"]==r["opened"]+STANDARDS["horizon"]*1000*width
                and r["id"]==digest([src,ref,r["signal"]])[:28] and abs(r["score"])>=r["threshold"]-1e-6
                and r["score"]*side>0 and before_rollover(r["opened"]//1000,width) and width<=r["opened"]//1000-r["signal"]<width+60
                and r["lot"]==k["lot"]>0 and a["entry"]==b["entry"] and a["tp"]==b.get("original_tp",b["tp"])
                and changes_valid(a,side,k) and changes_valid(b,side,k)
                and a["original_sl"]==b["original_sl"] and a["sl"]==a["original_sl"]
                and r["risk"]==((abs(a["entry"]-a["original_sl"])+k["slip"])*k["unit"]+k["fee"])*k["lot"]):
            return False
        for x in (a,b):
            pnl=side*(x["exit"]-x["entry"])*k["unit"]*k["lot"]-k["fee"]*k["lot"]
            if not (r["opened"]<=x["closed"]<=r["deadline"]+15000 and x["pnl"]==round(pnl,6)):
                return False
        return True
    except (TypeError,KeyError,ArithmeticError,ValueError):
        return False


def assess(j,src,ref,after=0,terms=None):
    samples=[]
    rows=j.db.execute("""SELECT payload FROM signals WHERE src=? AND policy=? AND
        book IN ('watch','pair') AND status IN ('closed','unknown') ORDER BY t DESC,rowid DESC LIMIT 5000""",(src,ref))
    for (raw,) in reversed(rows.fetchall()):
        record=json.loads(raw)
        if record.get("preview") or record.get("learning") or record.get("event") or record["status"] not in ("closed","unknown"):
            continue
        b=record["B"]
        compatible=(terms is None or frames.matches(record.get("costs",{}),terms) and all(record.get("costs",{}).get(k)==terms[k]
                       for k in ("lot","unit","point","step","tick")))
        samples.append(dict(signal=record["signal"],day=record["opened"]//86400000,marks=record.get("marks"),
                     pnl=b["pnl"],risk=record["risk"],strategy=record["strategy"],
                     complete=compatible and evidence_ok(record,src,ref,after)))
    return samples


def evaluate_next(samples):
    size=STANDARDS["monitor"]
    recent=[t["pnl"]/t["risk"] for t in samples[-size:] if t["complete"] and t["risk"]>0]
    incomplete=len(recent)<STANDARDS["minimum_recent"] and len(samples)>=size
    decline=incomplete or len(samples)>=size and sum(recent)<=STANDARDS["decline_r"]
    return dict(declined=decline,n=len(recent),total_r=round(sum(recent),4),
        reason="Thiếu bằng chứng liên tục." if incomplete else
               "Lỗ tích lũy ít nhất ba đơn vị rủi ro trên 20 mẫu." if decline else "Đang theo dõi.")


def prepare(a,rows,policy,ref,k,key,score,*,news=(),skip=None,event=None,preview=None,learning=False,book="pair"):
    """Construct a hypothetical pair, without writing either ledger or consulting the broker."""
    src=key_for(a)
    t=rows[-1][0]
    width=frames.span(policy)
    side=int(score>=policy["threshold"])-int(score<=-policy["threshold"])
    d=dict(id=key,source=src,ref=ref,strategy=policy["id"],score=round(score,6),side=side,
           signal=t,created=a["utc"],offset=round((a["server_time"]-a["utc"])/60)*60,opened=a["tick_ms"],bid=a["bid"],ask=a["ask"],lot=k["lot"],
           style=policy["style"],threshold=policy["threshold"],news=list(news)[:4],costs=k,bar=digest(rows[-1]),version=STANDARDS["version"])
    if learning:
        if book!="pair" or preview is not None:
            return None
        d["learning"]=True
    if preview is not None:
        d.update(preview=True,selected_at=preview)
    if event:
        d["event"]=event
    if not skip and not before_rollover(a["tick_ms"]//1000,width):
        skip="Không đủ thời gian giữ vị thế trước khi sang ngày mới."
    if side and not skip:
        entry=(a["ask"] if side>0 else a["bid"])+side*k["slip"]
        atr=rows[-1][9]
        sl,tp=protection(side,entry,a["ask"]-a["bid"],atr,policy,k,k["slip"])
        limits=(policy.get("profile") or {}).get("limits")
        loss=((abs(entry-sl)+k["slip"])*k["unit"]+k["fee"])*k["lot"]
        if loss>=a["equity"]:
            skip="Rủi ro của lô nhỏ nhất vượt vốn thực."
        elif limits and loss>limits["position"]:
            skip="Lô nhỏ nhất vượt trần từng vị thế."
    if book=="event" and (not side or skip):
        return None
    if not side or skip:
        d.update(status="skipped",reason=skip or "Điểm dưới mức kích hoạt.")
    else:
        book=dict(entry=entry,sl=sl,original_sl=sl,original_tp=tp,tp=tp,pnl=None,exit=None,closed=None,reason=None,
                  adjustments=[],cost=round((2*k["slip"]*k["unit"]+k["fee"])*k["lot"],6))
        d.update(status="open",A=dict(book),B=dict(book),last=[a["tick_ms"],2**30],atr=atr,
                 deadline=a["tick_ms"]+STANDARDS["horizon"]*1000*width,
                 risk=((abs(entry-sl)+k["slip"])*k["unit"]+k["fee"])*k["lot"],marks=[[0.,0.]])
        if policy.get("management"):
            d["management"]=policy["management"]
        mark=a["bid"] if side>0 else a["ask"]
        record_mark(d,((side*(mark-entry)-k["slip"])*k["unit"]-k["fee"])*k["lot"])
    return d


def advance(d,ticks,closed=None):
    """Walk one paper pair over executable bid or ask, treating gaps as unknown."""
    from . import exit_lab
    k,side,start=d["costs"],d["side"],d["opened"]
    width=frames.span(k)
    for ts,rank,bid,ask,_flags in ticks:
        if [ts,rank]<=d["last"]:
            continue
        if ts-d["last"][0]>15000 or start//86400000!=ts//86400000:
            d.update(status="unknown",resolved=ts-1000*d.get("offset",0),reason="Thiếu tick hoặc chưa xác định swap qua ngày.")
            break
        minute=ts//(width*1000)*width
        new_bar=minute>d["last"][0]//(width*1000)*width
        d["last"]=[ts,rank]
        px=bid if side>0 else ask
        for name in ("A","B"):
            b=d[name]
            if b["closed"] is not None:
                continue
            why=barrier(side,px,b["sl"],b["tp"])
            if not why and ts>=d["deadline"]:
                why="time"
            if not why and name=="B" and new_bar and closed and minute-width in closed and k.get("profile",{}).get("adaptive") is not False:
                previous,score=closed[minute-width]
                action,target=adjust_at_open(side,px,b["entry"],b["sl"],b["tp"],previous,score,
                                            d["threshold"],k,ask-bid,d.get("management"),(minute-d["signal"])//width-1)
                if action=="tighten":
                    b["sl"]=target
                    step=[ts,target]
                    goal=exit_lab.goal(d.get("management"),side,px,b["entry"],b["original_sl"],
                                       b["original_tp"],b["tp"],target,k)
                    if goal!=b["tp"]:
                        b["tp"]=goal
                        step.append(goal)
                    b["adjustments"].append(step)
                else:
                    why=action
            if not why and name=="B" and k.get("profile",{}).get("adaptive"):
                stop,goal=ratchet(side,px,b["entry"],b["sl"],b["tp"],b["original_sl"],b["original_tp"],k,ask-bid)
                if stop!=b["sl"]:
                    b.update(sl=stop,tp=goal)
                    b["adjustments"].append([ts,stop,goal])
            close=(b["tp"] if why=="tp" else px)-side*k["slip"]
            pnl=side*(close-b["entry"])*k["unit"]*k["lot"]-k["fee"]*k["lot"]
            if name=="B":
                record_mark(d,pnl)
            if why:
                b.update(reason=why,closed=ts,exit=close,pnl=round(pnl,6))
        if all(d[book]["closed"] for book in ("A","B")):
            d.update(status="closed",lesson="Quản lý chủ động cải thiện kết quả." if d["B"]["pnl"]>d["A"]["pnl"] else
                     "Giữ bảo vệ gốc tốt hơn." if d["B"]["pnl"]<d["A"]["pnl"] else "Hai cách có cùng kết quả.")
            break


class Forward:
    def __init__(self,j,book="pair"):
        if book not in ("pair","watch","event","practice"):
            raise ValueError("Chỉ dùng môi trường mô phỏng.")
        self.j=j
        self.book=book

    def signal(self,a,rows,policy,ref,k,*,score=None,news=(),skip=None,event=None,preview=None,learning=False):
        paper_only=self.book=="practice"
        if paper_only and (not learning or preview is not None):
            return None
        width=frames.span(policy)
        if not rows or not frames.matches(policy,k) or frames.seconds(rows[-1])!=width or rows[-1][0]%width:
            return None
        if preview is not None and (self.book!="pair" or rows[-1][0]+width<=preview):
            return None
        if not a["fresh"] or not width<=a["tick_ms"]//1000-rows[-1][0]<width+60:
            return None
        t=rows[-1][0]
        src=key_for(a)
        if self.book=="event":
            if not event or event["blocked"] or not events.timed(event,a["utc"]):
                return None
            key=digest([src,ref,"event",event["id"]])[:28]
        else:
            key=digest([src,ref,t])[:28]
        if self.j.db.execute("SELECT 1 FROM signals WHERE id=?",(key,)).fetchone():
            return None
        if self.book=="event" and self.j.db.execute(
                "SELECT 1 FROM signals WHERE src=? AND book='event' AND policy=? AND status='open' LIMIT 1",
                (src,ref)).fetchone():
            return None
        # A/B for learning is counterfactual only. A verified forward portfolio
        # still has a strict single position and excludes all learning rows.
        independent=learning is True and self.book in ("pair","practice") and preview is None
        if not independent and self.book=="pair" and open_pair(self.j,src,width):
            return None
        if not independent and self.book!="event" and self.j.db.execute("""SELECT 1 FROM signals WHERE src=? AND status='open' AND
              policy=? AND book IN ('pair','watch') LIMIT 1""",(src,ref)).fetchone():
            return None
        if score is None:
            score=scores(policy,rows)[-1]
        d=prepare(a,rows,policy,ref,k,key,score,news=news,skip=skip,event=event,
                  preview=preview,learning=learning,book="pair" if paper_only else self.book)
        if not d:
            return
        if paper_only:
            d["paper_only"]=True
            d["body_side"]=int(rows[-1][4]>rows[-1][1])-int(rows[-1][4]<rows[-1][1])
        with self.j.db:
            self.j.db.execute("INSERT INTO signals VALUES(?,?,?,?,?,?,?)",
                (key,src,a["utc"],ref,self.book,d["status"],canonical(d)))
            if self.book in ("pair","practice"):
                ledger.paper(self.j,src,d)
        return d

    def update(self,a,ticks,closed=None,ref=None):
        src=key_for(a)
        pending=self.j.db.execute("""SELECT payload FROM signals WHERE src=? AND book=? AND status='open'
              AND (? IS NULL OR policy=?)""",(src,self.book,ref,ref)).fetchall()
        completed=[]
        for (raw,) in pending:
            d=json.loads(raw)
            old=list(d["last"])
            advance(d,ticks,closed)
            if d["status"]!="open" or d["last"]!=old:
                with self.j.db:
                    self.j.db.execute("UPDATE signals SET status=?,payload=? WHERE id=?",(d["status"],canonical(d),d["id"]))
                    if self.book in ("pair","practice") and d["status"]!="open":
                        ledger.paper(self.j,src,d)
                    elif self.book in ("pair","practice") and any(d[b]["closed"] and d[b]["closed"]>old[0] for b in ("A","B")):
                        ledger.paper(self.j,src,d)
            if d["status"]!="open":
                completed.append(d)
        return completed
