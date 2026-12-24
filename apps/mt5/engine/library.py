"""A small, fixed reading list. Nothing from a topic, an account or a model is sent online."""
import datetime as dt
import email.utils
import http.client
import re
import ssl
import html
from urllib.parse import urlparse
import xml.etree.ElementTree as xml
from .journal import now,normalize
from .safeio import digest

SOURCES={
    "Fed":("www.federalreserve.gov","/feeds/press_monetary.xml"),
    "ECB":("www.ecb.europa.eu","/rss/press.html"),
    "Liên Hợp Quốc":("news.un.org","/feed/subscribe/en/news/topic/peace-and-security/feed/rss.xml"),
    "arXiv · Thống kê":("rss.arxiv.org","/rss/stat.ML"),
    "arXiv · Kinh tế":("rss.arxiv.org","/rss/econ.EM"),
}
MAX_SIZE=2500000
# Terms are expanded only for local ranking. No query, account or market fact leaves the Mac.
VOCABULARY={
    "vang":"gold metal metals bullion","lam phat":"inflation cpi prices","cpi":"inflation prices consumer",
    "lai suat":"interest monetary rates fomc","tien te":"monetary policy currency forex central bank",
    "usd":"dollar federal reserve","viec lam":"employment payrolls unemployment labour labor",
    "xung dot":"conflict war sanctions security","dia chinh tri":"geopolitical security war sanctions",
    "bien dong":"volatility variance tails","xac suat":"probabilistic probability statistical",
    "hoc may":"learning machine neural regression","hoc tang cuong":"learning reinforcement policy reward",
    "rui ro":"risk drawdown tail uncertainty losses","chuoi thoi gian":"time series forecasting",
}


def record(j,name,items,added=0,at=None):
    stamp=at or now()
    old=j.get("feed:"+name,{})
    status=dict(name=name,attempt=stamp,success=old.get("success"),state="failed",count=0,usable=0,added=0)
    if items is not None:
        n=sum(bool(x.get("usable")) for x in items)
        state="empty" if not items else "undated" if not n else "added" if added else "unchanged"
        status.update(success=stamp,state=state,count=len(items),usable=n,added=added)
    j.put("feed:"+name,status)
    return status


def health(j,active=None):
    rows=[]
    for name in SOURCES:
        item=j.get("feed:"+name,dict(name=name,state="pending"))
        rows.append(dict(item,state="reading") if name==active else item)
    return rows


def next_source(j,at):
    due=[]
    for item in health(j):
        name=item["name"]
        cooldown=3600 if name.startswith("arXiv") else 480
        if item["state"]=="failed":
            cooldown=max(cooldown,1800)
        deadline=item.get("attempt",0)+cooldown if item.get("attempt") else 0
        if at>=deadline:
            due.append((deadline,name))
    return min(due,key=lambda x:x[0])[1] if due else None


def read_source(name):
    host,path=SOURCES[name]
    client=http.client.HTTPSConnection(host,timeout=8,context=ssl.create_default_context())
    try:
        client.request("GET",path,headers={"User-Agent":"TRACE LocalResearch/1.0 RSS reader",
                                          "Accept":"application/rss+xml, application/xml, text/xml"})
        response=client.getresponse()
        if response.status!=200:
            raise ValueError("Nguồn không trả bản tin trực tiếp.")
        return parse(name,response.read(MAX_SIZE+1),now())
    finally:
        client.close()


def timestamp(value):
    try:
        d=email.utils.parsedate_to_datetime(value)
    except (TypeError,ValueError,OverflowError):
        try:
            d=dt.datetime.fromisoformat(value.replace("Z","+00:00"))
        except (ValueError,TypeError):
            return None
    return int(d.timestamp()) if d and d.tzinfo else None


def clean(s,n):
    s=html.unescape(s)
    s=re.sub(r"<[^>]*>"," ",s)
    return " ".join(s.split())[:n]


def parse(name,data,received):
    if not data or len(data)>MAX_SIZE or b"\x00" in data or re.search(br"<!\s*(ENTITY|DOCTYPE)",data,re.I):
        raise ValueError("Từ chối dữ liệu XML.")
    host=SOURCES[name][0]
    root=xml.fromstring(data)
    results=[]
    def tag(e):
        return e.tag.split("}")[-1].lower()
    for node in root.iter():
        if tag(node) not in ("item","entry"):
            continue
        props={tag(c):"".join(c.itertext()).strip() or c.get("href","") for c in node}
        title=clean(props.get("title",""),350)
        pub=timestamp(props.get("pubdate") or props.get("published") or props.get("date") or "")
        description=clean(props.get("description",props.get("summary","")),1100)
        u=urlparse(props.get("link",""))
        if not title or u.scheme!="https" or u.netloc not in (host,host.removeprefix("www."),"arxiv.org" if host=="rss.arxiv.org" else host):
            continue
        url=u._replace(query="",fragment="").geturl()[:500]
        ok=bool(pub and 0<pub<=received)
        results.append(dict(publisher=name,url=url,published=pub,known=received,title=title,
                            description=description,usable=ok,read_only=True))
        if len(results)>=35:
            break
    return results


def save_articles(j,items):
    count=0
    for item in items:
        key=digest({k:item[k] for k in ("publisher","url","published","title","description")})
        if j.db.execute("SELECT 1 FROM articles WHERE id=?",(key,)).fetchone():
            continue
        ref=j.archive.store(item)
        with j.db:
            count+=j.db.execute("INSERT OR IGNORE INTO articles VALUES(?,?,?,?,?,?,?)",
                (key,item["known"],item["published"],item["publisher"],item["title"],ref,item["url"])).rowcount
    return count


def context(j,at,topic="",limit=8):
    normalized=normalize(topic)
    terms=set(re.findall(r"[a-z]{3,}",normalized))
    for phrase,words in VOCABULARY.items():
        if re.search(r"\b"+phrase+r"\b",normalized):
            terms.update(words.split())
    rows=j.db.execute("SELECT ref FROM articles WHERE t<=? AND published>0 AND published<=t ORDER BY t DESC,rowid DESC LIMIT 100",(at,))
    records=[]
    for (ref,) in rows:
        item=j.archive.load(ref)
        if item["usable"]:
            score=len(terms & set(re.findall(r"[a-z]{3,}",normalize(item["title"]+" "+item["description"]))))
            records.append((score,item))
    ranked=sorted(records,key=lambda r:(-r[0],-r[1]["known"],-r[1]["published"]))
    return [r[1] for r in ranked[:limit]]


# A dated publication is evidence of a question, never a market quote or order.
# All research prompts here are local templates. Do not run code or follow article links.
QUESTIONS=(
    (r"regime|change point|structural break|drift|nonstationar",
     "Thử tách trạng thái biến động rồi đo xem lựa chọn tín hiệu có ổn định hơn không."),
    (r"volatility|variance|heteroscedastic|tail risk",
     "So sánh dự báo biến động từ biên độ nến với độ lệch chuẩn trên cùng cửa sổ."),
    (r"liquidity|execution|slippage|spread",
     "Kiểm tra khi nào chi phí làm mất lợi thế của tín hiệu giá sau khi nến đóng."),
    (r"forecast|ensemble|time series|momentum",
     "Đối chiếu tổ hợp dự báo với từng thành phần khi xu hướng suy yếu."),
    (r"interest rate|monetary|employment|inflation",
     "Đo độ bền của tín hiệu khi biên độ hoặc spread tăng mạnh, tách riêng lúc có sự kiện."),
    (r"reinforcement|reward|exploration",
     "Thử hai cách đánh giá hành động giữ hoặc thoát trên cùng dữ liệu giá đã biết."),
)


def material(items,cutoff):
    """Only supported, deduplicated, as-of versions can reach the training prompt."""
    valid={}
    for x in items:
        if (not isinstance(x,dict) or x.get("publisher") not in SOURCES or x.get("read_only") is not True
                or x.get("usable") is not True or type(x.get("known")) is not int
                or type(x.get("published")) is not int or not 0<x["published"]<=x["known"]<=cutoff
                or not all(isinstance(x.get(k),str) for k in ("title","description","url"))):
            continue
        host=SOURCES[x["publisher"]][0]
        try:
            link=urlparse(x["url"])
        except ValueError:
            continue
        if (link.scheme!="https" or link.query or link.fragment or not link.path or
                link.netloc not in (host,host.removeprefix("www."),"arxiv.org" if host=="rss.arxiv.org" else host)):
            continue
        if x["url"] not in valid or valid[x["url"]]["known"]<x["known"]:
            valid[x["url"]]=x
    return list(valid.values())


def reference(item):
    info={k:item[k] for k in ("publisher","url","published","known","title")}
    tier=("preprint" if info["publisher"].startswith("arXiv") else "institution")
    return dict(info,tier=tier,version=digest(item))


def agenda(j,src,minute,at):
    latest={r[0].casefold() for r in j.db.execute("""SELECT title FROM tasks WHERE src=? AND minutes=?
        ORDER BY id DESC LIMIT 12""",(src,minute))}
    for row in material(context(j,at,"biến động rủi ro chuỗi thời gian học máy",limit=20),at):
        words=normalize(row["title"]+" "+row["description"][:400])
        for pattern,question in QUESTIONS:
            if re.search(pattern,words) and question.casefold() not in latest:
                item=reference(row)
                return dict(topic=question,refs=[item["version"]],tier=item["tier"])
    return None


def register(j,src,ref,extra,minutes,stamp,report=None):
    # Run in the same transaction as the experiment, no separate source of truth.
    sources=extra.get("sources",[])
    if not sources:
        return
    if report and report.get("independent"):
        stage="qualified" if report.get("eligible_history") else "independent"
    elif extra.get("exploration",{}).get("valid") and (extra.get("lab") or {}).get("equivalent"):
        stage="internal"
    else:
        stage="question"
    for s in sources:
        if (not s.get("version") or s.get("publisher") not in SOURCES
                or s.get("tier") not in ("institution","preprint") or s.get("known",stamp+1)>stamp):
            continue
        j.db.execute("""INSERT OR IGNORE INTO method_sources VALUES(?,?,?,?,?,?,?,?,?)""",
            (src,ref,s["version"],minutes,stamp,s["publisher"],s["tier"],s["known"],stage))


def progress(j,src):
    rows=j.db.execute("""SELECT ref,minutes,t,publisher,tier,known,stage,count(*)
        FROM method_sources WHERE src=? GROUP BY ref ORDER BY t DESC,ref DESC LIMIT 8""",(src,))
    records=[dict(ref=ref,minutes=m,t=t,publisher=p,tier=tier,known=at,stage=step,sources=n)
               for ref,m,t,p,tier,at,step,n in rows]
    counts=dict.fromkeys(("question","internal","independent","qualified"),0)
    counts.update(dict(j.db.execute("""SELECT stage,count(DISTINCT ref) FROM method_sources
                 WHERE src=? GROUP BY stage""",(src,))))
    return dict(counts=counts,rows=records)


def reading(j,at,topic):
    """Keep the dated reference that inspired an automatically selected question first."""
    match=next((p for p,q in QUESTIONS if q==topic),None)
    items=context(j,at,topic)
    if match:
        choices=context(j,at,"biến động rủi ro chuỗi thời gian học máy",limit=20)
        named=[r for r in choices if re.search(match,normalize(r["title"]+" "+r["description"][:400]))]
        items=named[:1]+items
    return material(items,at)[:8]
