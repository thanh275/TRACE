"""Public US release history for descriptive research only.

Only fixed HTTPS destinations, identified on the Mac. No broker or strategy
information goes into a request. A published schedule is not a market release.
Never use this archive to grant entry or fill in a missing MT5 price/calendar.
"""
import datetime as dt
import html
import http.client
import json
import re
import ssl
from zoneinfo import ZoneInfo

from .safeio import canonical, database, digest
from . import bulletin

DAY=86400
LIMIT=2_500_000
DB="public-calendar.sqlite"
FED="www.federalreserve.gov"
BEA="www.bea.gov"
BLS="www.bls.gov"
ROUTES={
    "meetings":(FED,"/monetarypolicy/fomccalendars.htm"),
    "bea":(BEA,"/news/schedule/full"),
    "next":(BEA,"/news/schedule/next-year"),
    "bls":(BLS,"/schedule/news_release/bls.ics"),
}
LABELS={"FOMC":"Thông báo FOMC","GDP":"GDP","PCE":"Thu nhập và chi tiêu cá nhân",
        "TRADE":"Cán cân thương mại","CPI":"CPI","PPI":"PPI","NFP":"Việc làm",
        "JOLTS":"Việc làm trống","COST":"Chi phí lao động","OTHER":"Công bố khác"}
MONTHS="January February March April May June July August September October November December".split()
NY=ZoneInfo("America/New_York")
FIRST=2016


def check(ok):
    if not ok:
        raise ValueError("Chưa xác minh được thời gian hoặc nguồn công bố.")


def source(key):
    if key in ROUTES:
        return ROUTES[key]
    if key.startswith("press:"):
        return BEA,bulletin.article_path(key[6:])
    if re.fullmatch(r"board:20[0-9]{2}",key):
        check(int(key[6:])>=FIRST)
        return FED,"/monetarypolicy/fomchistorical"+key[6:]+".htm"
    if re.fullmatch(r"bea:20[0-9]{2}",key):
        check(int(key[4:])>=FIRST)
        return BEA,"/news/schedule/full-"+key[4:]
    check(re.fullmatch(r"fed:20[0-9]{6}[a-z]",key) and int(key[4:8])>=FIRST)
    dt.date(int(key[4:8]),int(key[8:10]),int(key[10:12]))
    return FED,"/newsevents/pressreleases/monetary"+key[4:]+".htm"


def download(key):
    """One bounded GET, no redirects, credentials, or data-dependent parameters."""
    host,path=source(key)
    c=http.client.HTTPSConnection(host,timeout=9,context=ssl.create_default_context())
    try:
        c.request("GET",path,headers={"User-Agent":"TRACE LocalResearch/1.0 public economic calendar",
                                     "Accept":"text/calendar, text/html, text/plain"})
        r=c.getresponse()
        if r.status!=200:
            return r.status,None
        check(r.length is None or r.length<=LIMIT)
        raw=r.read(LIMIT+1)
        check(0<len(raw)<=LIMIT)
        return 200,raw
    finally:
        c.close()


def text(raw):
    check(isinstance(raw,bytes) and 0<len(raw)<=LIMIT and b"\x00" not in raw)
    return raw.decode("utf-8-sig")


def links(raw,at):
    # Follow only statement labels, on a literal relative path, not arbitrary links or anchors.
    days=set()
    today=dt.datetime.utcfromtimestamp(at).strftime("%Y%m%d")
    for entry in re.findall(r'<a\s[^>]{0,300}href="/newsevents/pressreleases/monetary(20[0-9]{6}[a-z])\.htm"[^>]{0,100}>\s*(?:HTML|Statement)\s*</a>',text(raw),re.I):
        if str(FIRST)+"0101"<=entry[:8]<=today:
            key="fed:"+entry
            source(key)
            days.add(key)
    check(0<len(days)<=150)
    return sorted(days,reverse=True)


def clean(value):
    return " ".join(html.unescape(re.sub(r"<[^>]{0,700}>"," ",value)).split())


def eastern(d,abbr=None):
    # Refuse both skipped and repeated local hours instead of guessing a DST fold.
    aware=d.replace(tzinfo=NY,fold=0)
    check(aware.utcoffset()==aware.replace(fold=1).utcoffset() and
          (abbr is None or aware.tzname()==abbr))
    return int(aware.timestamp())


def clock(year,date,hm,tz=None):
    month,day=date.split()
    hour,minute,period=re.fullmatch(r"([0-9]{1,2}):([0-9]{2})\s*([AP]M)",hm).groups()
    check(1<=int(hour)<=12)
    return eastern(dt.datetime(year,MONTHS.index(month)+1,int(day),int(hour)%12+12*(period=="PM"),int(minute)),tz)


def field(s,pattern):
    values=re.findall(pattern,s,re.I|re.S)
    check(len(values)==1)
    return clean(values[0])


def event(source_name,identity,when,kind,title,action=None):
    check(kind in LABELS and 0<len(title)<=350 and title.isprintable() and when%60==0)
    return dict(publisher=source_name,uid=digest([source_name,identity]),when=when,kind=kind,title=title,
                released=source_name=="Fed",action=action)


class NotStatement(ValueError):
    pass


def statement(s,key,at):
    title=field(s,r'<h3 class="title">(.{1,200}?)</h3>')
    if title=="Statement Regarding Monetary Policy Implementation":
        raise NotStatement("Thông báo kỹ thuật, không xếp cùng nhóm FOMC.")
    check(re.fullmatch(r"Federal Reserve issues FOMC statement",title,re.I))
    date=field(s,r'<p class="article__time">([^<]{1,60})</p>')
    hm=field(s,r'<p class="releaseTime">([^<]{1,140})')
    m=re.fullmatch(r"For release at ([0-9]{1,2}:[0-9]{2}) ([ap])\.m\. (EST|EDT)",hm)
    check(m)
    label,y=date.split(", ")
    when=clock(int(y),label,m[1]+" "+m[2].upper()+"M",m[3])
    check(dt.datetime.fromtimestamp(when,NY).strftime("%Y%m%d")==key[4:12] and when<=at)
    verbs=set(re.findall(r"\bdecided (?:today )?to (maintain|keep|lower|raise) the target range for the federal funds rate\b",clean(s),re.I))
    verb=next(iter(verbs)).lower() if len(verbs)==1 else None
    return [event("Fed",key,when,"FOMC","FOMC","maintain" if verb=="keep" else verb)]


def kind(title):
    t=title.casefold()
    for prefix,code in [
          ("gross domestic product,","GDP"),("gross domestic product (","GDP"),("gdp (","GDP"),
          ("personal income and outlays","PCE"),("u.s. international trade in goods and services","TRADE"),
          ("consumer price index","CPI"),("producer price index","PPI"),("employment situation","NFP"),
          ("job openings and labor turnover","JOLTS"),("employment cost index","COST")]:
        if t.startswith(prefix):
            return code
    return "OTHER"


def schedule(s,key,at,linked=None):
    check(s.count('id="release-schedule-table"')==1)
    table=s.split('id="release-schedule-table"',1)[1]
    check("</table>" in table)
    table=table.split("</table>",1)[0]
    year=int(field(table,r"<th\b[^>]*>\s*Year (20[0-9]{2})\s*</th>"))
    expected=(int(key[4:]) if key.startswith("bea:") else dt.datetime.fromtimestamp(at,NY).year+int(key=="next"))
    check(year==expected)
    rows=[]
    undated=0
    for record in table.split("</tr>"):
        if "scheduled-date" not in record:
            continue
        if '<small class="text-muted">To Be Announced' in record and 'class="release-date"' not in record:
            undated+=1
            continue
        day=field(record,r'<div class="release-date">([^<]{1,45})</div>')
        hm=field(record,r'<small class="text-muted">([^<]{1,20})</small>')
        subject=field(record,r'<td class="release-title[^"]*"[^>]*>(.{1,1700}?)</td>')
        when=clock(year,day,hm)
        item=event("BEA",[year,subject.casefold()],when,kind(subject),subject)
        rows.append(item)
        if linked is not None and when<=at:
            route=bulletin.report_link(record,item)
            if route:
                linked.append((item,route))
    check(len(rows)+undated==table.count('class="scheduled-date')==table.count('class="release-title'))
    return rows


def ical(s,at):
    """BLS appointments only, never accept a link, timezone guess, attachment or recurrence."""
    plain=re.sub(r"\r?\n[ \t]","",s).strip()
    check(plain.startswith("BEGIN:VCALENDAR") and plain.endswith("END:VCALENDAR"))
    parts=plain.split("BEGIN:VEVENT")
    check(len(parts)-1==plain.count("END:VEVENT"))
    rows=[]
    for block in parts[1:]:
        content=block.split("END:VEVENT",1)[0]
        values={}
        for line in content.splitlines():
            name,sep,value=line.partition(":")
            base=name.partition(";")[0]
            check(base not in ("RRULE","RDATE","RECURRENCE-ID","EXDATE"))
            if base not in ("DTSTART","UID","SUMMARY","STATUS"):
                continue
            check(sep and base not in values and len(value)<480)
            values[base]=(name,value.strip())
        if values.get("STATUS",("",""))[1]=="CANCELLED":
            continue
        check({"UID","SUMMARY","DTSTART"}<=values.keys())
        fmt,token=values["DTSTART"]
        if fmt=="DTSTART" and re.fullmatch(r"\d{8}T\d{6}Z",token):
            when=int(dt.datetime.strptime(token,"%Y%m%dT%H%M%SZ").replace(tzinfo=dt.timezone.utc).timestamp())
        else:
            check(fmt in ("DTSTART;TZID=America/New_York","DTSTART;TZID=US/Eastern","DTSTART;TZID=Eastern Standard Time")
                  and re.fullmatch(r"\d{8}T\d{6}",token))
            when=eastern(dt.datetime.strptime(token,"%Y%m%dT%H%M%S"))
        uid=values["UID"][1]
        title=clean(values["SUMMARY"][1].replace(r"\,",","))
        check(uid and when<=at+2*366*DAY and when>=at-15*366*DAY)
        rows.append(event("BLS",uid,when,kind(title),title))
    return rows


def parse(key,raw,at,linked=None):
    host,_=source(key)
    s=text(raw)
    try:
        if host==BEA:
            rows=schedule(s,key,at,linked)
        elif host==BLS:
            rows=ical(s,at)
        else:
            check(key.startswith("fed:"))
            rows=statement(s,key,at)
    except (AttributeError,OverflowError,IndexError,TypeError) as exc:
        raise ValueError("Không đọc được lịch công bố.") from exc
    check(0<len(rows)<=4000 and len({r["uid"] for r in rows})==len(rows))
    return rows

class Archive:
    """Append observations, keeping the originally known calendar for time-based evaluation."""
    def __init__(self,home):
        db=self.db=database(home/DB)
        db.executescript("""
            CREATE TABLE IF NOT EXISTS pages(route TEXT PRIMARY KEY,attempt INTEGER,ok INTEGER,
                error INTEGER,next INTEGER,sha TEXT,rows INTEGER) WITHOUT ROWID;
            CREATE TABLE IF NOT EXISTS queue(route TEXT PRIMARY KEY) WITHOUT ROWID;
            CREATE TABLE IF NOT EXISTS schedule(uid TEXT,known INTEGER,until INTEGER,route TEXT,
                publisher TEXT,day INTEGER,kind TEXT,payload TEXT,PRIMARY KEY(uid,known)) WITHOUT ROWID;
            CREATE INDEX IF NOT EXISTS lookup ON schedule(day,known,until);
            CREATE UNIQUE INDEX IF NOT EXISTS current_item ON schedule(uid) WHERE until IS NULL;
        """)

        bulletin.install(db)

    def close(self):
        self.db.close()

    def _latest(self,key):
        now=self.db.execute("SELECT attempt FROM pages WHERE route=?",(key,)).fetchone()
        return now[0] if now else 0

    def ingest(self,key,raw,at):
        check(at>=self._latest(key))
        index=key=="meetings" or key.startswith("board:")
        linked=[]
        article=key.startswith("press:")
        new=[] if index or article else parse(key,raw,at,linked)
        urls=links(raw,at) if index else []
        if key.startswith("board:"):
            check(all(url[4:8]==key[6:] for url in urls))
        db=self.db
        changed=0
        with db:
            db.executemany("INSERT OR IGNORE INTO queue VALUES(?)",((v,) for v in urls))
            if new and new[0]["publisher"]=="BEA":
                # A yearly schedule can move from "next" to "current" without changing any event.
                year=dt.datetime.fromtimestamp(new[0]["when"],NY).year
                lo,hi=(eastern(dt.datetime(y,1,1)) for y in (year,year+1))
                old={v[0] for v in db.execute("""SELECT uid FROM schedule WHERE publisher='BEA'
                    AND day>=? AND day<? AND until IS NULL""",(lo,hi))}
                check(len(new)>=.7*len(old))
                for removed in old-{item["uid"] for item in new}:
                    check(db.execute("UPDATE schedule SET until=? WHERE uid=? AND until IS NULL AND known<?",
                                     (at,removed,at)).rowcount==1)
                    changed+=1
            for item in new:
                uid=item["uid"]
                body=canonical(item)
                prior=db.execute("SELECT known,until,payload FROM schedule WHERE uid=? ORDER BY known DESC LIMIT 1",
                                 (uid,)).fetchone()
                if prior:
                    if prior[1] is None and body==prior[2]:
                        continue
                    check(at>prior[0] and (prior[1] is None or at>=prior[1]))
                    db.execute("UPDATE schedule SET until=? WHERE uid=? AND until IS NULL",(at,uid))
                db.execute("INSERT INTO schedule VALUES(?,?,NULL,?,?,?,?,?)",
                           (uid,at,key,item["publisher"],item["when"],item["kind"],body))
                changed+=1
            bulletin.queue(db,linked)
            if article or key.startswith("fed:"):
                changed+=bulletin.ingest(db,key,text(raw),at,digest(raw),new)
            refresh=6*3600 if key in ROUTES else (90*DAY if key.startswith(("fed:","board:","press:")) else 7*DAY)
            db.execute("INSERT OR REPLACE INTO pages VALUES(?,?,?,0,?,?,?)",
                       (key,at,at,at+refresh,digest(raw),1 if article else len(urls or new)))
        return changed

    def failure(self,key,code,at):
        source(key)
        check(at>=self._latest(key))
        # Access refusals are sticky. Never change hosts, identities or routes to work around one.
        restart=0 if code in (401,403,404,410,422) else at+(DAY if code==429 else 3600)
        with self.db:
            self.db.execute("""INSERT INTO pages VALUES(?,?,0,?,?,NULL,0)
               ON CONFLICT(route) DO UPDATE SET attempt=excluded.attempt,error=excluded.error,next=excluded.next""",
               (key,at,code,restart))

    def due(self,key,at):
        host,_=source(key)
        if self.db.execute("SELECT 1 FROM pages WHERE error IN (401,403,429) AND (next=0 OR next>?) AND "+
             {FED:"(route='meetings' OR route LIKE 'fed:%' OR route LIKE 'board:%')",
              BLS:"route='bls'",BEA:"(route IN ('bea','next') OR route LIKE 'bea:%' OR route LIKE 'press:%')"}[host]+
             " LIMIT 1",(at,)).fetchone():
            return False
        state=self.db.execute("SELECT next FROM pages WHERE route=?",(key,)).fetchone()
        return not state or 0<state[0]<=at

    def pick(self,at):
        year=dt.datetime.fromtimestamp(at,NY).year
        for key in ("bea","meetings","next","bls","bea:"+str(year-1)):
            if self.due(key,at):
                return key
        for key, in self.db.execute("""SELECT q.route FROM queue q LEFT JOIN pages p ON q.route=p.route
                WHERE p.route IS NULL OR (p.next>0 AND p.next<=?) ORDER BY q.route DESC LIMIT 1""",(at,)):
            if self.due(key,at):
                return key
        for key in bulletin.pending(self.db,at):
            if self.due(key,at):
                return key
        # Older indexes are published when years roll off the main FOMC calendar.
        oldest=self.db.execute("SELECT min(substr(route,5,4)) FROM queue").fetchone()[0]
        if oldest:
            for y in range(int(oldest)-1,FIRST-1,-1):
                key="board:"+str(y)
                if self.due(key,at):
                    return key

    def events(self,at,first=0,last=2**62):
        return [dict(json.loads(body),known=known,route=route) for body,known,route in self.db.execute(
            """SELECT payload,known,route FROM schedule WHERE known<=? AND (until IS NULL OR until>?)
            AND day>=? AND day<? ORDER BY day,uid""",(at,at,first,last))]

    def status(self,at):
        db=self.db
        feeds={key:dict(stamp=ok,error=err,attempt=t) for key,t,ok,err in db.execute(
           "SELECT route,attempt,ok,error FROM pages WHERE route IN ('bls','bea','meetings','next')")}
        info={}
        for publisher,count,first,last,past in db.execute("""SELECT publisher,count(*),min(day),max(day),sum(day<=?)
             FROM schedule WHERE known<=? AND (until IS NULL OR until>?) GROUP BY publisher""",(at,at,at)):
            info[publisher]=dict(count=count,first=first,last=last,past=past)
        changes=db.execute("SELECT count(*) FROM schedule WHERE until IS NOT NULL AND until<=?",(at,)).fetchone()[0]
        pending=db.execute("""SELECT count(*) FROM queue q LEFT JOIN pages p ON q.route=p.route WHERE
            p.ok IS NULL OR (p.ok=0 AND p.error!=422)""").fetchone()[0]
        facts=bulletin.results(db,at)
        counts={k:sum(x["publisher"]==k for x in facts.values()) for k in ("Fed","BEA")}
        unread=db.execute("""SELECT count(*) FROM articles a JOIN schedule s ON a.uid=s.uid AND a.day=s.day
                 AND s.until IS NULL AND s.known<=? LEFT JOIN pages p ON a.route=p.route WHERE a.day<=?
                 AND (p.route IS NULL OR p.ok=0)""",(at,at)).fetchone()[0]
        latest={}
        for value in sorted(facts.values(),key=lambda v:v["when"],reverse=True):
            latest.setdefault(value["metric"],value)
        return dict(feeds=feeds,by=info,revisions=changes,pending=pending,figures=counts,unread=unread,
                    latest=list(latest.values()),
                    total=sum(x["count"] for x in info.values()),deployable=False)

def movement(db,minute,src=None):
    """Previous minute's final Bid vs contiguous M1 closes, no forward-fill."""
    if src is None:
        sql="SELECT t,c FROM minutes WHERE t>=? AND t<? ORDER BY t"
        args=()
    else:
        sql="SELECT t,c FROM bars WHERE src=? AND t>=? AND t<? ORDER BY t"
        args=(src,)
    start=minute-3660
    rows=db.execute(sql,(*args,start,minute+3600)).fetchall()
    if len(rows)!=121 or any(t!=start+i*60 or not (0<c<1_000_000) for i,(t,c) in enumerate(rows)):
        return None
    base=rows[60][1]
    return dict(before=round(base-rows[0][1],6),m5=round(rows[65][1]-base,6),
                m15=round(rows[75][1]-base,6),h1=round(rows[120][1]-base,6))


def mt_kind(code,title):
    text=(code+" "+title).lower().replace("-"," ")
    for pattern,key in [
          (r"\b(fed interest rate decision|fomc statement|federal funds target rate)\b","FOMC"),
          (r"\b(gdp|gross domestic product)\b","GDP"),
          (r"\b(personal spending|personal income|pce)\b","PCE"),(r"\btrade balance\b","TRADE"),
          (r"\b(non ?farm payrolls|unemployment rate)\b","NFP"),
          (r"\b(consumer price index|cpi)\b","CPI"),(r"\b(producer price index|ppi)\b","PPI"),
          (r"\bjolts\b","JOLTS"),(r"\bemployment cost index\b","COST")]:
        if re.search(pattern,text):
            return key


def measure(home,src,cutoff,offset,at,reference=False,cancelled=lambda:False):
    """Retrospective diagnostics, bounded to a training cutoff. No entry signal or model input."""
    from contextlib import ExitStack,closing
    from collections import Counter
    from .snapshots import readonly
    from .reference import DATABASE
    check(type(offset) is int and abs(offset)<=14*3600 and offset%60==0)
    ceiling=min(cutoff-offset,at)
    with ExitStack() as stack:
        def read(name):
            db=stack.enter_context(closing(readonly(home/name)))
            db.execute("BEGIN")
            return db
        market=read("market.sqlite")
        official=read(DB)
        mt=read("journal.sqlite")
        other=read(DATABASE) if reference else None
        if other and other.execute("SELECT 1 FROM disputes LIMIT 1").fetchone():
            other=None
        first=market.execute("SELECT min(t) FROM bars WHERE src=?",(src,)).fetchone()[0]
        if first is None:
            return None
        lower=first+3660-offset
        upper=ceiling-3600
        # Use the latest version known at analysis time. Never treat a later schedule as a live forecast.
        events=official.execute("""SELECT day,publisher,kind,known,payload FROM schedule
              WHERE known<=? AND (until IS NULL OR until>?) AND day BETWEEN ? AND ?
              AND kind!='OTHER' ORDER BY day DESC,uid LIMIT 2000""",(at,at,lower,upper)).fetchall()
        matching=set()
        for stamp,code,title in mt.execute("""SELECT r.scheduled,r.code,r.title FROM releases r
             WHERE r.src=? AND r.scheduled BETWEEN ? AND ? AND r.stamp<=? AND r.exact=1
             AND NOT EXISTS(SELECT 1 FROM releases n WHERE n.src=r.src AND n.uid=r.uid
                        AND n.seq>r.seq AND n.stamp<=?)""",(src,lower,upper,at,at)):
            matching.add((stamp,mt_kind(code,title)))
        counts=Counter(r[0] for r in events)
        known_figures=bulletin.results(official,at,lower,upper)
        by_time={}
        for stamp,_,_,_,raw in events:
            result=known_figures.get(json.loads(raw)["uid"])
            if result:
                by_time.setdefault(stamp,[]).append(result)
        out=dict(checked=at,until=ceiling,offset=offset,scope="retrospective",deployable=False,
                 eligible=len(counts),complete=0,overlap=0,paired=0,same_time=0,
                 has_reference=other is not None,items=[],groups={})
        recent=None
        for stamp,publisher,series,observed,raw in events:
            if cancelled():
                return None
            if stamp==recent:
                continue
            recent=stamp
            aligned=(stamp,series) in matching
            grouped=counts[stamp]>1
            out["overlap"]+=int(grouped)
            out["same_time"]+=int(aligned and not grouped)
            row=movement(market,stamp+offset,src)
            if not row:
                continue
            ref=movement(other,stamp) if other is not None else None
            out["complete"]+=1
            out["paired"]+=int(ref is not None)
            if len(out["items"])<12:
                out["items"].append(dict(when=stamp,source=publisher,series=series if not grouped else "overlap",
                        released=(bool(json.loads(raw)["released"]) or bool(by_time.get(stamp))) and not grouped,
                        figures=by_time.get(stamp,[]),qty=counts[stamp],
                        mt=aligned and not grouped,received=observed,exness=row,dukascopy=ref))
            if not grouped:
                group=out["groups"].setdefault(series,dict(n=0,paired=0))
                group["n"]+=1
                group["paired"]+=int(ref is not None)
        return out

class Monitor:
    """Schedule one low-priority, non-trading task. The owner alone accepts changes."""
    def __init__(self):
        self.store=None
        self.future=None
        self.route=None
        self.scope=None
        self.status={}
        self.report=None
        self.warning=""
        self.read_at=0
        self.compare_at=0
        self.refresh_at=0
        self.retry_at=0
        self.hours=None

    def close(self):
        if self.future:
            self.future.cancel()
        if self.store:
            self.store.close()

    def reset(self):
        if self.future:
            self.future.cancel()
        self.future=None
        self.route=None
        self.report=None
        self.scope=None
        self.hours=None
        self.compare_at=0

    def tick(self,app,at):
        from . import learning,research
        from .safeio import APP_HOME
        if (app.offline or app.home!=APP_HOME or not app.settings["web"] or
                not app.settings["research"] or not app.available_space):
            if self.scope or self.future:
                self.reset()
            return
        a=app.account
        if not a or not a.get("connected") or app.read_error or app.info.get("conflicts") or app.d["enabled"] or (
                app.d["pending"] or app.d["exposure"] or app.d["locks"] or app.control.broken):
            self.reset()
            return
        scope=(app.src,app.offset,app.reference.path if app.reference.usable() else None)
        if scope!=self.scope:
            self.reset()
            self.scope=scope
        hours=app.reference.status.get("hours") if scope[2] else None
        if hours!=self.hours:
            self.hours=hours
            self.compare_at=0
        if self.retry_at>at or research.resource_plan(app.machine)[0]=="rest":
            return
        try:
            if self.store is None:
                self.store=Archive(app.home)
            if self.future:
                if not self.future.done():
                    return
                f,self.future=self.future,None
                route,self.route=self.route,None
                if route:
                    self.accept(route,f,at)
                    self.refresh_at=self.compare_at=0
                else:
                    self.report=f.result()
            if self.refresh_at<=at:
                self.status=self.store.status(at)
                self.refresh_at=at+120
                self.warning=""
            if self.read_at<=at:
                self.read_at=at+60
                key=self.store.pick(at)
                if key:
                    app.j.archive.check(8*1024**2)
                    self.route=key
                    self.future=app.feed_worker.submit(download,key)
                    return
            if self.compare_at<=at and app.info.get("bars",0)>=900 and self.status.get("total"):
                self.compare_at=at+300
                rows=app._rows(a,minutes=1)
                if len(rows)>=900:
                    cut=learning.split_rows(rows)[0][-1][0]+60
                    self.future=app.feed_worker.submit(measure,app.home,app.src,cut,app.offset,at,bool(scope[2]))
        except Exception:
            # Optional public data may fail without affecting the MT5 reader or protection loop.
            self.warning="Chưa cập nhật được nguồn công khai. Giữ kết quả đã kiểm tra."
            self.retry_at=self.compare_at=self.read_at=at+300
            self.refresh_at=0

    def accept(self,key,future,at):
        try:
            code,body=future.result()
            if code!=200:
                self.store.failure(key,code,at)
            else:
                self.store.ingest(key,body,at)
        except ValueError as err:
            self.store.failure(key,422 if isinstance(err,NotStatement) or key.startswith("press:") else 503,at)
        except (OSError,http.client.HTTPException):
            self.store.failure(key,503,at)

    def view(self,app):
        allow=app.settings["web"] and app.settings["research"]
        ref=app.reference.path if app.reference.usable() else None
        valid=self.scope==(app.src,app.offset,ref) and not app.info.get("conflicts")
        active=bool(allow and valid and not app.d["enabled"] and not app.offline)
        return dict(self.status,warning=self.warning,active=active,
                    reading=bool(active and self.route),report=self.report if active else None)
