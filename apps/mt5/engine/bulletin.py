"""Small, typed figures from dated US public announcements, for local retrospective checks."""
import datetime as dt
from fractions import Fraction
import html
import json
import re
from zoneinfo import ZoneInfo

from .safeio import canonical

# Canonical paths verified on the issuing agency. Never forward requests to a redirect target.
ALIAS={
    "/news/2025/gross-domestic-product-fourth-quarter-and-year-2024-advance-estimate":
        "/news/2025/gross-domestic-product-4th-quarter-and-year-2024-advance-estimate",
    "/news/2025/gross-domestic-product-1st-quarter-2025-second-estimate-and-corporate-profits-preliminary":
        "/news/2025/gross-domestic-product-second-estimate-corporate-profits-preliminary-estimate-1st-quarter",
    "/news/2025/gross-domestic-product-second-estimate-corporate-profits-preliminary-estimate-2nd-quarter":
        "/news/2025/gross-domestic-product-2nd-quarter-2025-second-estimate-and-corporate-profits-preliminary",
}

NY=ZoneInfo("America/New_York")
MONTHS="January February March April May June July August September October November December".split()
QUARTERS=("first","second","third","fourth")
DAYS=("Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday")
SLUGS={"TRADE":"us-international-trade-(?:in-)?goods-and-services-","PCE":"personal-income-and-outlays-",
       "GDP":"(?:gdp-|gross-domestic-product-)"}


def expect(value):
    if not value:
        raise ValueError("Chưa khớp kỳ báo cáo, số liệu hoặc giờ công bố.")
    return value


def clean(s):
    return " ".join(html.unescape(re.sub(r"<[^>]{0,1024}>","",s)).split())


def article_path(path,series=None):
    """Only regular BEA articles for the 3 supported statistical series."""
    match=expect(re.fullmatch(r"/news/(20[0-9]{2})/([a-z0-9-]{6,180})",path))
    expect(int(match[1])>=2016)
    expect(any((not series or code==series) and re.fullmatch(prefix+r"[a-z0-9-]+",match[2])
               for code,prefix in SLUGS.items()))
    return path


def report_link(tr,item):
    if item["kind"] not in SLUGS or (item["kind"]=="TRADE" and "Annual Update" in item["title"]):
        return None
    links=re.findall(r'href="(/news/20[0-9]{2}/[a-z0-9-]{6,180})"',tr)
    if len(links)!=1:
        return None
    year=dt.datetime.fromtimestamp(item["when"],NY).year
    try:
        if links[0].startswith("/news/"+str(year)+"/"):
            return "press:"+article_path(ALIAS.get(links[0],links[0]),item["kind"])
    except ValueError:
        pass
    return None


def rate_range(s):
    """Federal funds target bounds, in percent. Never use the change in basis points as a level."""
    plain=clean(s).translate(str.maketrans("‐‑–−","----"))
    matches=set(re.findall(r"\bdecided (?:today )?to (?:raise|lower|keep|maintain) the target range for the federal funds rate "
                           r"(?:by [0-9/-]+ percentage points?,? )?"
                           r"(?:at|to) ([0-9/-]+) to ([0-9/-]+) percent\b",plain,re.I))
    if len(matches)!=1:
        return None
    def level(v):
        expect(re.fullmatch(r"(?:[0-9]{1,2}-)?[0-9]{1,2}(?:/[248])?",v))
        return sum(Fraction(a) for a in v.split("-"))
    try:
        low,high=map(level,next(iter(matches)))
        expect(0<=low<high<=30 and high-low<=2)
    except ValueError:
        return None
    return dict(metric="rate_range",unit="percent",low=float(low),high=float(high))


def percent(match):
    direction,v=match.groups()[:2]
    return float(v)*(-1 if direction.lower()=="decreased" else 1)


def headline(body,series,title,published):
    """Extract the headline for the advertised period, not a prior comparison or forecast."""
    if series=="GDP":
        period=expect(re.search(r"\b([1-4])(?:st|nd|rd|th) Quarter(?: and Year)? (20\d\d)",title,re.I))
        q=int(period[1])
        edition=expect(re.search(r"\((Advance|Second|Third|Initial|Updated) Estimate\)",title,re.I))
        match=expect(re.search(r"\bReal gross domestic product \(GDP\) (increased|decreased) at an annual "
                     r"rate of (\d{1,2}(?:\.\d+)?) percent in the (first|second|third|fourth) quarter of (20\d\d)",body,re.I))
        expect(match[3].lower()==QUARTERS[q-1] and match[4]==period[2] and
               (int(period[2]),q*3)<(published.year,published.month))
        return dict(metric="gdp_annualized",unit="percent",period=period[2]+"-Q"+str(q),
                    edition=edition[1].lower(),value=percent(match))
    # Two months in one release need separate observations. Do not silently pick one.
    period=expect(re.search(r", ([A-Za-z]+)(?: and Annual)? (20\d\d)$",title))
    month=MONTHS.index(period[1])+1
    expect((int(period[2]),month)<(published.year,published.month))
    label=period[2]+"-"+str(month).zfill(2)
    if series=="TRADE":
        match=expect(re.search(r"\bgoods and services (deficit|surplus) was \$(\d{1,4}(?:\.\d+)?) billion "
                              r"in ([A-Za-z]+)\b",body,re.I))
        expect(match[3]==period[1])
        return dict(metric="trade_balance",unit="billion_usd",period=label,
                    value=float(match[2])*(-1 if match[1].lower()=="deficit" else 1))
    expect(series=="PCE")
    match=expect(re.search(r"\bFrom the preceding month, the PCE price index (?:for "+period[1]+
                           r" )?(increased|decreased) (\d{1,2}(?:\.\d+)?) percent\b",body,re.I))
    return dict(metric="pce_monthly",unit="percent",period=label,value=percent(match))


def release(s,key,item,at):
    expect(item["publisher"]=="BEA" and item["when"]<=at and key.startswith("press:"))
    path=article_path(key[6:],item["kind"])
    pub=dt.datetime.fromtimestamp(item["when"],NY)
    expect(path.startswith("/news/"+str(pub.year)+"/") and pub.second==0)
    headers=[clean(v) for v in re.findall(r"<h1(?: [^>]*)?>(.{1,800}?)</h1>",s,re.S|re.I)]
    expect(headers.count(item["title"])==1)
    stamps=re.findall(r'field--name-field-release-date[^>]{0,200}>([^<]{1,150})<',s)
    expect(len(stamps)==1)
    h=str(pub.hour%12 or 12)+":"+str(pub.minute).zfill(2)+(" a.m." if pub.hour<12 else " p.m.")
    observed=f"EMBARGOED UNTIL RELEASE AT {h} {pub.tzname()}, {DAYS[pub.weekday()]}, {MONTHS[pub.month-1]} {pub.day}, {pub.year}"
    expect(clean(stamps[0]).replace(",","").casefold()==observed.replace(",","").casefold())
    expect("field--name-body " in s)
    chunk=s.split("field--name-body ",2)[1].partition(">")[2][:50000]
    chunk=re.sub(r"<(?:style|script)\b.*?</(?:style|script)>"," ",chunk,flags=re.I|re.S)
    body=clean(re.sub(r"</(?:p|li|td|div)>"," ",chunk,flags=re.I))[:3800]
    return headline(body,item["kind"],item["title"],pub)


def install(db):
    db.executescript("""
      CREATE TABLE IF NOT EXISTS articles(uid TEXT PRIMARY KEY,route TEXT UNIQUE,day INTEGER) WITHOUT ROWID;
      CREATE TABLE IF NOT EXISTS published(uid TEXT,known INTEGER,day INTEGER,route TEXT,sha TEXT,body TEXT,
              PRIMARY KEY(uid,known)) WITHOUT ROWID;
      CREATE INDEX IF NOT EXISTS published_day ON published(day,known);
    """)


def queue(db,linked):
    for row,route in linked:
        db.execute("""INSERT INTO articles VALUES(?,?,?) ON CONFLICT(uid)
                    DO UPDATE SET route=excluded.route,day=excluded.day""",(row["uid"],route,row["when"]))


def pending(db,at):
    return [r[0] for r in db.execute("""SELECT a.route FROM articles a
            JOIN schedule s ON s.uid=a.uid AND s.day=a.day AND s.until IS NULL AND s.known<=?
            LEFT JOIN pages p ON a.route=p.route
            WHERE s.day<=? AND (p.route IS NULL OR (p.next>0 AND p.next<=?))
            ORDER BY a.day DESC,a.route LIMIT 8""",(at,at,at))]


def ingest(db,key,s,at,sha,items):
    if key.startswith("press:"):
        row=db.execute("""SELECT s.payload FROM articles a JOIN schedule s
                  ON a.uid=s.uid AND a.day=s.day WHERE s.known<=? AND s.until IS NULL AND a.route=?""",
                  (at,key)).fetchone()
        item=json.loads(expect(row)[0])
        result=release(s,key,item,at)
    else:
        expect(key.startswith("fed:") and len(items)==1)
        item=items[0]
        result=rate_range(s)
        if not result:
            return 0
    body=canonical(result)
    uid=item["uid"]
    last=db.execute("SELECT known,day,body FROM published WHERE uid=? ORDER BY known DESC LIMIT 1",
                    (uid,)).fetchone()
    if last and (item["when"],body)==last[1:]:
        return 0
    expect(not last or at>last[0])
    db.execute("INSERT INTO published VALUES(?,?,?,?,?,?)",(uid,at,item["when"],key,sha,body))
    return 1


def results(db,at,lower=0,upper=2**62):
    # These are observations as seen at retrieval, not forecasts known at the event.
    rows=db.execute("""SELECT p.uid,p.known,p.body,s.publisher,p.day FROM published p
              JOIN schedule s ON s.uid=p.uid AND s.day=p.day
              WHERE p.day BETWEEN ? AND ? AND p.day<=? AND p.known<=? AND s.known<=? AND (s.until IS NULL OR s.until>?)
              AND p.known=(SELECT max(q.known) FROM published q WHERE q.uid=p.uid AND q.known<=?)""",
              (lower,upper,at,at,at,at,at))
    return {uid:dict(json.loads(body),known=seen,publisher=publisher,when=day)
            for uid,seen,body,publisher,day in rows}
