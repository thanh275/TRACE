"""Tick-only research, with no order output. Work on verified minutes of a training partition."""
from bisect import bisect_left, bisect_right
from statistics import median, fmean
from .quotes import read_window
from .market import conflict_summary
from .replay import protection
from .safeio import digest

METHODS=("Động lượng","Hồi quy","Gia tốc","Phá vỡ","Đảo chiều sau phá vỡ")
HORIZONS=(5,15,30,60,120)
LATENCY_MS=250
MAX_GAP=5000
PROTOCOL=digest(dict(version=2,methods=METHODS,horizons=HORIZONS,latency=LATENCY_MS,gap=MAX_GAP))
OBSERVE=(-3600,-900,-300,1,5,30,60,300,900,3600)


def reaction(ticks,base_ms):
    """Last available quote at each horizon. Missing stamps never borrow the next quote."""
    times=[q[0] for q in ticks]
    def quote(ms):
        i=bisect_right(times,ms)-1
        if i<0 or ms-times[i]>MAX_GAP:
            return None
        return ticks[i]
    base=quote(base_ms-1)
    if not base:
        return []
    out=[]
    for seconds in OBSERVE:
        target=quote(base_ms+seconds*1000)
        if not target:
            continue
        if seconds>0 and target[0]<base_ms:
            continue
        lo,hi=sorted((base_ms-1,base_ms+seconds*1000))
        a,b=bisect_left(times,lo),bisect_right(times,hi)
        selected=ticks[a:b]
        if not selected:
            continue
        change=(target[2]-base[2])*(1 if seconds>0 else -1)
        out.append(dict(seconds=seconds,move=round(change,6),spread=round(target[3]-target[2],6),
              max_spread=round(max(q[3]-q[2] for q in selected),6),n=len(selected),
              gaps=sum(times[j]-times[j-1]>MAX_GAP for j in range(max(1,a),b))))
    return out


def observations(ticks):
    """Fixed one-second sampling on observed bid/ask. Features only see ticks through i."""
    times=[q[0] for q in ticks]
    marks=[]
    prev=-1
    for i,(t,_,bid,ask,_) in enumerate(ticks):
        if t//1000==prev:
            continue
        prev=t//1000
        a=bisect_right(times,t-10000,0,i)-1
        b=bisect_right(times,t-5000,0,i)-1
        if a<0 or b<=a or times[a]<t-12000 or times[b]<t-7000 or i-b<2:
            continue
        window=ticks[a:i]
        if any(times[j]-times[j-1]>MAX_GAP for j in range(a+1,i+1)):
            continue
        past=[q[2] for q in window]
        spread=ask-bid
        typical=median(q[3]-q[2] for q in window)
        hi,lo=max(past),min(past)
        distance=max(hi-lo,spread)
        d=bid-ticks[b][2]
        acceleration=d-(ticks[b][2]-ticks[a][2])
        up=bid>hi
        down=bid<lo
        older=[q[2] for q in ticks[a:b]]
        false_up=hi>max(older)>bid and d<0
        false_down=lo<min(older)<bid and d>0
        def sign(x,threshold=spread):
            return int(x>threshold)-int(x < -threshold)
        jump=int(up)-int(down)
        flip=int(false_down)-int(false_up)
        sides=(sign(d),-sign(d),sign(acceleration),jump,flip)
        marks.append((i,distance,spread,typical,i-b,d/5,acceleration/25,sides))
    return marks


def score(ticks,times,marks,k,method,horizon,*,stress=1.):
    n=wins=lost=dropped=0
    prev=day=-1
    net=peak=dd=losses=0.
    prefs=k.get("profile") or {}
    policy=dict(profile=prefs,stop=1.5,take=2.)
    limits=prefs.get("limits") or {}
    slip=k["slip"]*stress
    for idx,scale,spread,typical,speed,velocity,acc,sides in marks:
        side=sides[method]
        t=times[idx]
        if not side or prev>=t or spread>max(k["tick"],typical*1.5) or scale<k["tick"]:
            continue
        i=bisect_left(times,t+int(LATENCY_MS*stress),idx+1)
        if i>=len(times) or times[i]-t>MAX_GAP:
            dropped+=1
            continue
        deadline=times[i]+horizon*1000
        if deadline>times[-1]:
            break
        if deadline//86400000!=t//86400000:
            dropped+=1
            continue
        bid,ask=ticks[i][2:4]
        entry=(ask if side>0 else bid)+side*slip
        sl,tp=protection(side,entry,ask-bid,scale,policy,k,slip)
        risk=((abs(sl-entry)+slip)*k["unit"]+k["fee"]*stress)*k["lot"]
        if day!=t//86400000:
            day=t//86400000
            losses=0.
        if (risk>=k["capital"]+net or limits and (risk>min(limits["position"],limits["total"])
                or risk+losses>limits["daily"])):
            dropped+=1
            continue
        exit_price=None
        for j in range(i+1,len(ticks)):
            ts=times[j]
            if ts-times[j-1]>MAX_GAP:
                break
            px=ticks[j][2 if side>0 else 3]
            if (px-sl)*side<=0 or (px-tp)*side>=0 or ts>=deadline:
                exit_price=(min(px,tp) if side>0 else max(px,tp))-side*slip
                prev=ts
                break
        if exit_price is None:
            prev=deadline
            lost+=1
            continue
        pnl=((exit_price-entry)*side*k["unit"]-k["fee"]*stress)*k["lot"]
        net+=pnl
        losses+=max(0.,-pnl)
        peak=max(net,peak)
        dd=max(dd,peak-net)
        n+=1
        wins+=int(pnl>0)
    return dict(n=n,wins=wins,net=round(net,5),drawdown=round(dd,5),unknown=lost,skipped=dropped)


def study(ticks,k,cancelled,*,source="Exness",frozen=None):
    if len(ticks)<300 or ticks[-1][0]-ticks[0][0]<600000:
        return None
    cut=ticks[0][0]+(ticks[-1][0]-ticks[0][0])*3//5 if not frozen else frozen["cut"]
    train=[q for q in ticks if q[0]<cut]
    test=[q for q in ticks if q[0]>=cut+10000]
    if min(len(train),len(test))<100:
        return None
    marks=observations(train)
    if cancelled() or not marks:
        return None
    rankings=[]
    train_time=[q[0] for q in train]
    if frozen and (frozen["method"] not in range(len(METHODS)) or frozen["seconds"] not in HORIZONS):
        return None
    for i in (range(len(METHODS)) if not frozen else (frozen["method"],)):
        for seconds in (HORIZONS if not frozen else (frozen["seconds"],)):
            if cancelled():
                return None
            result=score(train,train_time,marks,k,i,seconds)
            rank=result["net"]-result["drawdown"] if result["n"]>=5 and not result["unknown"] else -1e15
            rankings.append(dict(method=i,seconds=seconds,result=result,rank=rank))
    best=max(rankings,key=lambda x:x["rank"])
    method,seconds=best["method"],best["seconds"]
    sample=observations(test)
    if not sample:
        return None
    times=[q[0] for q in test]
    observed=score(test,times,sample,k,method,seconds)
    adverse=score(test,times,sample,k,method,seconds,stress=2.)
    watch=(best["rank"]>0 and min(observed["n"],adverse["n"])>=5 and not observed["unknown"]
           and not adverse["unknown"] and min(observed["net"],adverse["net"])>0)
    return dict(scope="training",deployable=False,source=source,protocol=PROTOCOL,latency=LATENCY_MS,
        start=ticks[0][0],end=ticks[-1][0],cut=cut,n=len(ticks),sample=digest(ticks),method=method,
        title=METHODS[method],seconds=seconds,train=best["result"],
        test=observed,adverse=adverse,versions=len(rankings),measured=k["measured"],action="watch" if watch else "abstain",
        spread=round(median(m[2] for m in marks),6),speed=round(fmean(m[4]/5 for m in marks),3),
        velocity=round(fmean(abs(m[5]) for m in marks),6),acceleration=round(fmean(abs(m[6]) for m in marks),6),
        breakouts=sum(bool(m[7][3]) for m in marks),reversals=sum(bool(m[7][4]) for m in marks))


def analyze(path,src,rows,k,cancelled):
    paths=read_window(path,src,rows,cancelled)
    if cancelled():
        return None
    ticks=[q for row in rows for q in paths.get(row[0],())]
    study_result=study(ticks,k,cancelled)
    if not study_result:
        return None
    if len(paths)!=len(rows):
        study_result["action"]="abstain"
    study_result.update(verified=len(paths),minutes=len(rows),costs=k)
    return study_result


def scan_history(home,src,before,k,cancelled):
    """Non-overlapping full hours, training only. Leave a full gap to the rolling recent experiment."""
    from contextlib import closing
    from .snapshots import readonly
    path=home/"market.sqlite"
    profile=digest(k["profile"])
    results=[]
    with closing(readonly(home/"journal.sqlite")) as journal, closing(readonly(path)) as market:
        seen={v[0] for v in journal.execute("""SELECT hour FROM tick_hours WHERE src=? AND protocol=? AND profile=?""",
                                           (src,PROTOCOL,profile))}
        if conflict_summary(market,src)[0]:
            return None
        pages=market.execute("""SELECT start FROM tick_audit WHERE src=? AND start<=? AND
                             start%3600=0 AND verified=15 AND incomplete=0 ORDER BY start DESC""",(src,before-3600))
        for (hour,) in pages:
            if cancelled():
                return None
            if hour in seen:
                continue
            full=market.execute("""SELECT count(*) FROM tick_audit WHERE src=? AND start>=? AND start<?
                     AND verified=15 AND incomplete=0""",(src,hour,hour+3600)).fetchone()
            if full[0]!=4:
                continue
            rows=market.execute("""SELECT t,o,h,l,c,vol,spread,rsi,ema,atr FROM bars WHERE src=? AND t>=?
                             AND t<? ORDER BY t""",(src,hour,hour+3600)).fetchall()
            if len(rows)!=60:
                continue
            result=analyze(path,src,rows,k,cancelled)
            if cancelled():
                return None
            if result is None or result["verified"]!=60:
                result=dict(source="Exness",scope="training",deployable=False,action="sparse",n=0,costs=k)
            results.append(dict(result,hour=hour))
            if len(results)==2:
                break
    return dict(hours=results,costs=k)


def save_hours(j,src,result,at):
    profile=digest(result["costs"]["profile"])
    for item in result["hours"]:
        ref=j.archive.store(item)
        with j.db:
            j.db.execute("INSERT OR IGNORE INTO tick_hours VALUES(?,?,?,?,?,?,?,?)",
                (src,item["hour"],PROTOCOL,profile,at,ref,item["action"],item["n"]))


def hours(j,src,at,profile):
    params=(src,PROTOCOL,digest(profile),at)
    n,usable,watch,ticks=j.db.execute("""SELECT count(*),sum(action!='sparse'),sum(action='watch'),sum(n)
        FROM tick_hours WHERE src=? AND protocol=? AND profile=? AND stamp<=?""",params).fetchone()
    if not n:
        return None
    example=j.db.execute("""SELECT ref FROM tick_hours WHERE src=? AND protocol=? AND profile=?
            AND stamp<=? AND action!='sparse' ORDER BY hour DESC LIMIT 1""",params).fetchone()
    return dict(processed=n,usable=usable,watch=watch,ticks=ticks,ref=example[0] if example else None)


def install(j):
    j.db.executescript("""
       CREATE TABLE IF NOT EXISTS tick_studies(
          ref TEXT PRIMARY KEY,src TEXT,stamp INTEGER,first INTEGER,last INTEGER,profile TEXT,action TEXT,
          UNIQUE(src,first,last,profile));
       CREATE INDEX IF NOT EXISTS tick_study_index ON tick_studies(src,stamp);
       CREATE TABLE IF NOT EXISTS tick_hours(src TEXT,hour INTEGER,protocol TEXT,profile TEXT,stamp INTEGER,
          ref TEXT,action TEXT,n INTEGER,PRIMARY KEY(src,protocol,profile,hour)) WITHOUT ROWID;
       CREATE TABLE IF NOT EXISTS comparisons(ref TEXT PRIMARY KEY,src TEXT,stamp INTEGER,minutes INTEGER);
       CREATE INDEX IF NOT EXISTS comparison_time ON comparisons(src,stamp);
    """)


def persist(j,src,r,at):
    ref=j.archive.store(r)
    with j.db:
        added=j.db.execute("INSERT OR IGNORE INTO tick_studies VALUES(?,?,?,?,?,?,?)",
             (ref,src,at,r["start"],r["end"],digest(r["costs"]["profile"]),r["action"])).rowcount
    if added:
        j.event("research","Scalping · "+r["title"]+" · "+str(r["seconds"])+" giây",
                dict(ticks=r["n"],verified=r["verified"],decision="Theo dõi ảo" if r["action"]=="watch" else "Đứng ngoài"),ref)
    return ref


def summary(j,src,cutoff,profile=None):
    params=(src,cutoff)+( (digest(profile),) if profile else () )
    row=j.db.execute("SELECT ref FROM tick_studies WHERE src=? AND stamp<=?"+
                     (" AND profile=?" if profile else "")+" ORDER BY stamp DESC LIMIT 1",params).fetchone()
    if not row:
        return None
    record=j.archive.load(row[0])
    return dict({k:record[k] for k in ("n","verified","minutes","action","versions","title","seconds","measured",
                                        "speed","spread","breakouts","reversals","test","adverse")},ref=row[0])


def lesson(j,src,cutoff,profile=None):
    r=summary(j,src,cutoff,profile)
    if not r:
        return ""
    past=hours(j,src,cutoff,profile) if profile else None
    earlier=(" Trên "+str(past["usable"])+" giờ học khác, "+str(past["watch"])+
             " giờ còn đáng xem sau khi tăng phí và trễ.") if past else ""
    return ("Trên mẫu học M1, "+r["title"]+" "+str(r["seconds"])+" giây, "+str(r["verified"])+
            " phút đủ tick, "+str(r["reversals"])+" dấu hiệu phá vỡ giả, chọn "+
            ("tiếp tục quan sát." if r["action"]=="watch" else "đứng ngoài sau chi phí.")+earlier)


def study_event(path,src,rows,item,cancelled):
    paths=read_window(path,src,rows,cancelled)
    if cancelled():
        return None
    ticks=[q for row in rows for q in paths.get(row[0],())]
    points=reaction(ticks,item["server"]*1000)
    return dict(item,points=points,verified=len(paths),expected=len(rows),sample=digest(ticks),
                scope="observation",deployable=False)
