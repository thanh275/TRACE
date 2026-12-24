"""Chronological evidence for a specific strategy during observed public news.

This never interprets a headline as an order or a directional market feature.
"""
import json
import math
import re
from . import economy
from statistics import fmean,pstdev
from .safeio import digest

SOURCES=("Fed","ECB","Liên Hợp Quốc")
RULE=dict(version=3,calendar=economy.PROTOCOL,seconds=1800,maximum_delay=900,events=12,days=5,valid_for=30*86400,
          basis="First eligible signal per publication. Stand aside unless validated against abstention.")
STAMP=digest(RULE)

def context(j,at):
    recent=j.db.execute("""SELECT id,publisher,title,published,t,url FROM articles WHERE
       publisher IN (?,?,?) AND t<=? AND t>? AND (published IS NULL OR published>=?)
       ORDER BY t DESC,rowid DESC LIMIT 50""",(*SOURCES,at,at-RULE["seconds"],at-7200)).fetchall()
    if not recent:
        return None
    ident,scope,title,pub,known,url=recent[0]
    revised=j.db.execute("SELECT 1 FROM articles WHERE url=? AND id!=? AND t<=? LIMIT 1",(url,ident,at)).fetchone()
    # Conflicting or multiple contemporaneous stories do not inherit a single-event approval.
    delayed=pub is None or not 0<=known-pub<=RULE["maximum_delay"]
    reason=("Nội dung đã được chỉnh sửa." if revised else
            "Nhiều bản tin đồng thời, chưa tách được tác động." if len(recent)>1 else
            "Thiếu thời điểm công bố đáng tin cậy hoặc nhận tin muộn." if delayed else "")
    return dict(id=ident,scope=scope,published=pub,known=known,url=url,
        titles=[x[2][:200] for x in recent[:4]],blocked=bool(reason),reason=reason,protocol=STAMP)


def combine(headline,scheduled):
    if not headline or not scheduled:
        return headline or scheduled
    return dict(scheduled,blocked=True,titles=(scheduled["titles"]+headline["titles"])[:4],
                reason="Tin và lịch kinh tế trùng nhau. Chưa tách được tác động.")


def timed(event,at):
    if event.get("calendar"):
        window=economy.phase(at-event["scheduled"])
        return bool(window and window[0]==event["phase"] and event["seen"]<=event["known"]<=at<event["until"]
                    and event["known"]==max(event["seen"],event["scheduled"]+window[1])
                    and event["until"]==event["scheduled"]+window[2]
                    and event["scope"].endswith("/"+window[0]) and event["protocol"]==STAMP)
    return 0<=at-event["known"]<RULE["seconds"]


def assess(j,src,ref,scope,at):
    """Precommitted event samples ending strictly before this event was known."""
    values=[]
    ids=set()
    days=set()
    missing=0
    for (raw,) in j.db.execute("""SELECT payload FROM signals WHERE src=? AND policy=? AND book='event'
             AND t<? AND t>=? AND status IN ('closed','unknown') ORDER BY t DESC LIMIT 400""",
             (src,ref,at,at-RULE["valid_for"])):
        sample=json.loads(raw)
        event=sample["event"]
        if event["scope"]!=scope or event.get("protocol")!=STAMP or event["id"] in ids:
            continue
        ids.add(event["id"])
        b=sample["B"]
        ended=b.get("closed")
        late=not event.get("calendar") and (not event.get("published") or
                  not 0<=event["known"]-event["published"]<=RULE["maximum_delay"])
        if (event["blocked"] or late
            or not timed(event,sample["created"]) or sample["status"]!="closed" or
            not sample["costs"]["measured"] or sample["risk"]<=0 or ended is None):
            missing+=1
            continue
        if sample["created"]+(ended-sample["opened"])/1000>=at:
            continue
        # Charge a second reserve for measured fees, modeled slippage and the quoted spread.
        extra=b["cost"]+(sample["ask"]-sample["bid"])*sample["costs"]["unit"]*sample["lot"]
        values.append((b["pnl"]-extra)/sample["risk"])
        days.add(sample["opened"]//86400000)
    n=len(values)
    lower=fmean(values)-1.96*pstdev(values)/math.sqrt(n) if n>1 else None
    valid_scope=scope in SOURCES or re.fullmatch(r"USD/[0-9]{1,20}/(before|during|after)",scope)
    ok=bool(valid_scope and not missing and n>=RULE["events"] and len(days)>=RULE["days"] and
            lower is not None and lower>0 and sum(values[:5])>0)
    return dict(ok=ok,scope=scope,n=n,days=len(days),missing=missing,minimum=RULE["events"],
                lower=round(lower,5) if lower is not None else None,protocol=STAMP,until=at)
