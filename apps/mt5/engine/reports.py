"""Reports by broker day. Replays and observed paper fills never count as Demo results."""
from datetime import datetime,timedelta,timezone
import json
from itertools import groupby
from .frames import MINUTES
from .ledger import lessons
from .journal import now


def bounds(period,stamp,offset=0,back=0):
    if period not in ("day","week","month","all") or not 0<=back<=120:
        raise ValueError("Kỳ báo cáo không hợp lệ.")
    if period=="all":
        return 0,2**61,"Toàn kỳ"
    at=datetime.fromtimestamp(stamp+offset,timezone.utc).replace(hour=0,minute=0,second=0,microsecond=0)
    if period=="day":
        start=at-timedelta(days=back)
        end=start+timedelta(days=1)
    elif period=="week":
        start=at-timedelta(days=at.weekday()+back*7)
        end=start+timedelta(days=7)
    else:
        index=at.year*12+at.month-1-back
        start=at.replace(year=index//12,month=index%12+1,day=1)
        end=(start+timedelta(days=32)).replace(day=1)
    label=start.strftime("%d/%m/%Y")
    if period!="day":
        label+=" – "+(end-timedelta(days=1)).strftime("%d/%m/%Y")
    return int(start.timestamp())-offset,int(end.timestamp())-offset,label


def summary(results,uncertain=0,open_count=0,*,ordered=False):
    net=fees=peak=dd=0.
    worst=None
    wins=trades=0
    for _,pnl,cost in (results if ordered else sorted(results,key=lambda item:item[0])):
        trades+=1
        net+=pnl
        fees+=cost
        peak=max(peak,net)
        dd=max(dd,peak-net)
        worst=pnl if worst is None else min(worst,pnl)
        wins+=int(pnl>0)
    return dict(trades=trades,net=round(net,4) if trades else None,cost=round(fees,4) if trades else None,
                wins=wins,drawdown=round(dd,4) if trades else None,worst=round(worst,4) if trades else None,
                unknown=uncertain,open=open_count)


def equity_metric(j,src,stamp,equity):
    bucket=stamp//60
    with j.db:
        j.db.execute("""INSERT INTO equity(src,minute,peak,trough,last,decline,local_fraction) VALUES(?,?,?,?,?,0,0)
                     ON CONFLICT(src,minute) DO UPDATE SET
                     local_fraction=max(coalesce(local_fraction,decline/max(peak,0.00001)),
                              CASE WHEN peak>0 THEN (peak-excluded.last)/peak ELSE 0 END),
                     decline=max(decline,peak-excluded.last),peak=max(peak,excluded.peak),
                     trough=min(trough,excluded.trough),last=excluded.last""",(src,bucket,equity,equity,equity))


def equity_summary(j,src,start,end):
    peak=None
    draw=frac=0.
    samples=0
    for high,low,last,local,ratio in j.db.execute("SELECT peak,trough,last,decline,local_fraction FROM equity WHERE src=? AND minute>=? AND minute<? ORDER BY minute",
                                      (src,start//60,end//60)):
        samples+=1
        if peak is not None and peak>0:
            draw=max(draw,peak-low)
            frac=max(frac,(peak-low)/peak)
        peak=high if peak is None else max(peak,high)
        draw=max(draw,local)
        if peak>0:
            frac=max(frac,ratio if ratio is not None else local/peak)
    return dict(peak=peak,max_loss=round(draw,2) if samples else None,
                max_pct=round(frac*100,3) if samples else None,minutes=samples)


def period_book(j,src,book,lo,hi):
    # Count open balances as they stood at the end of this period, before later exits.
    args=(src,book)
    opened=j.db.execute("""SELECT count(*) FROM outcomes WHERE src=? AND book=? AND
       filled<? AND (ended>=? OR ended IS NULL) AND status NOT IN ('rejected','cancelled')""",
       (*args,hi,hi)).fetchone()[0]
    uncertain=j.db.execute("""SELECT count(*) FROM outcomes WHERE src=? AND book=? AND
       ((status='unknown' AND ended>=? AND ended<?) OR
        (created>=? AND created<? AND (status IN ('prepared','accepted','unknown','filled','partial_final')
          AND ended IS NULL OR filled>=? OR (filled IS NULL AND ended>=?))))""",
       (*args,lo,hi,lo,hi,hi,hi)).fetchone()[0]
    rows=j.db.execute("""SELECT ended,net,cost FROM outcomes WHERE src=? AND book=? AND status='closed'
                 AND ended>=? AND ended<? ORDER BY ended,id""",(*args,lo,hi))
    value=summary(rows,uncertain,opened,ordered=True)
    if book=="demo":
        swap,denied,cancelled=j.db.execute("""SELECT sum(CASE WHEN status='closed' THEN swap ELSE 0 END),
            sum(status='rejected'),sum(status='cancelled') FROM outcomes
            WHERE src=? AND book=? AND ended>=? AND ended<?""",(*args,lo,hi)).fetchone()
        value.update(swap=round(swap or 0.,4),denied=denied or 0,cancelled=cancelled or 0)
    return value


def frame_books(j,src,lo,hi):
    """One pass over simulated legs. A leg belongs to its entry frame even after a settings change."""
    rows=j.db.execute("""SELECT coalesce(json_extract(s.payload,'$.costs.profile.minutes'),1) AS frame,
            o.book,o.ended,o.net,o.cost,o.status,o.filled,o.created
        FROM outcomes o JOIN signals s ON s.id=o.id AND s.src=o.src AND s.book='pair'
        WHERE o.src=? AND o.book IN ('A','B') AND o.created<? AND (o.ended>=? OR o.ended IS NULL)
        ORDER BY frame,o.book,o.ended,o.id""",(src,hi,lo))
    result={m:dict(minutes=m,A=summary([]),B=summary([])) for m in MINUTES}
    for (m,book),group in groupby(rows,key=lambda row:row[:2]):
        if m not in result:
            continue
        counts=dict(open=0,unknown=0)
        def closed(group,counts):
            for _,_,ended,net,fee,status,filled,created in group:
                if ended is None or ended>=hi:
                    if filled is not None and filled<hi:
                        counts["open"]+=1
                elif status=="unknown":
                    counts["unknown"]+=1
                elif status=="closed":
                    yield ended,net,fee
        result[m][book]=dict(summary(closed(group,counts),ordered=True),**counts)
    return list(result.values())


def training_review(j,src,start=0,end=2**62,limit=8,minutes=None):
    """List training attempts in time order. Repeated weeks and ideas are never additive P&L."""
    scope=(src,start,end) if minutes is None else (src,start,end,minutes)
    period="" if minutes is None else " AND minutes=?"
    total,with_trades,distinct=j.db.execute("""SELECT count(*),coalesce(sum(valid),0),
        count(DISTINCT CASE WHEN valid=1 THEN formula END) FROM ideas
        WHERE src=? AND t>=? AND t<?"""+period,scope).fetchone()
    recent=[]
    for ref,t,valid,minutes in j.db.execute("""SELECT ref,t,valid,minutes FROM ideas WHERE src=? AND t>=? AND t<?"""+period+
                  " ORDER BY t DESC,rowid DESC LIMIT ?",(*scope,limit)):
        try:
            item=j.archive.load(ref)
            v=item["exploration"]
            if v["scope"]!="training" or v["deployable"] is not False:
                raise ValueError("Sai phạm vi.")
            # Always compare the raw new formula, without choosing the best learner after seeing results.
            raw=next((z for z in v["results"] if z.get("novel") and z["style"]=="Công thức mới"),{})
            weeks=None
            h=item.get("history")
            if h and h["scope"]=="training" and h["deployable"] is False:
                weeks={k:h["summary"][0][k] for k in ("positive","negative","complete","uncertain")}
            recent.append(dict(t=t,minutes=minutes,ref=ref,title=item["title"][:200],n=v["n"],valid=bool(valid),
                          net=raw.get("net") if raw.get("n") else None,trades=raw.get("n",0),
                          unknown=raw.get("unknown",0),weeks=weeks,reason=v["reason"][:350]))
        except (OSError,TypeError,ValueError,KeyError,IndexError,AttributeError):
            recent.append(dict(t=t,minutes=minutes,ref=None,title="Chưa đọc được bằng chứng",net=None))
    return dict(attempts=total,with_trades=with_trades,distinct=distinct,recent=recent)


def report(j,src,period="day",offset=0,back=0,stamp=None):
    start,end,label=bounds(period,stamp or now(),offset,back)
    lo,hi=start*1000,min(2**53,end)*1000
    demo_summary=period_book(j,src,"demo",lo,hi)
    books={k:period_book(j,src,k,lo,hi) for k in ("A","B")}
    scope=(src,start,end)
    issues=[dict(id=i,t=t,kind=k,title=title,body=json.loads(body),ref=ref)
            for i,t,k,title,body,ref in j.db.execute("""SELECT id,t,kind,title,body,ref FROM events
            WHERE (src=? OR src IS NULL) AND t>=? AND t<? AND kind IN ('danger','warning','recovery')
            ORDER BY id DESC LIMIT 50""",scope)]
    incidents,failures=j.db.execute("""SELECT sum(kind IN ('danger','warning','recovery')),sum(kind='failure')
           FROM events WHERE (src=? OR src IS NULL) AND t>=? AND t<?""",scope).fetchone()
    n,tested,ok,retired=j.db.execute("""SELECT count(*),sum(json_extract(manifest,'$.independent')),
            sum(state='qualified'),sum(state='retired') FROM trials WHERE src=? AND t>=? AND t<?""",scope).fetchone()
    estimated=j.db.execute("""SELECT 1 FROM outcomes WHERE src=? AND book IN ('A','B') AND measured=0
        AND created<? AND (ended IS NULL OR ended>=?) LIMIT 1""",(src,hi,lo)).fetchone()
    training=training_review(j,src,start,end)
    return dict(period=period,label=label,back=back,offset=offset,start=start,end=end,
                demo=demo_summary,books=books,frame_books=frame_books(j,src,lo,hi),equity=equity_summary(j,src,start,end),
                ideas=training["attempts"],training=training,
                previews=j.db.execute("""SELECT count(*) FROM signals s JOIN ideas i ON s.policy=i.ref AND s.src=i.src
                      WHERE s.src=? AND s.t>=? AND s.t<? AND s.book='pair'""",scope).fetchone()[0],
                avoided=j.db.execute("""SELECT count(*) FROM signals WHERE src=? AND t>=? AND t<?
                        AND book='pair' AND status='skipped'""",scope).fetchone()[0],
                incidents=issues,incident_count=incidents or 0,failures=failures or 0,experiments=n,
                generations=j.trials(src,start,end,limit=50),tested=tested or 0,qualified=ok or 0,rejected=retired or 0,
                fees_estimated=bool(estimated),lessons=lessons(j,src,start,end),
                basis="Giờ máy chủ MT5. Lệnh tính theo lúc đóng từng sổ. Sụt giảm của toàn tài khoản có thể gồm vị thế ngoài TRACE.")


def periodic(j,src,offset,at=None):
    updated=[]
    t=at or now()
    for period in ("day","week","month"):
        start,_,_=bounds(period,t,offset)
        k="start:"+src+":"+period
        previous=j.get(k)
        if previous and previous!=start and previous<start:
            r=report(j,src,period,offset,1,t)
            key=j.archive.store(r)
            updated.append(r["label"])
            j.event("report","Đã tổng kết "+r["label"],dict(period=period,demo=r["demo"],books=r["books"]),key)
        if previous!=start:
            j.put(k,start)
    return updated
