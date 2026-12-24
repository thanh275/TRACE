"""34C. Versioned formula research. No service calls and no access to a portfolio or test window."""
import re
from . import frames, hypothesis, lab
from .learning import formula, ModelError, fit_policy, GAP
from .replay import simulate, objective
from .safeio import digest
from .journal import now

VERSION=1


def install(j):
    j.db.executescript("""
        CREATE TABLE IF NOT EXISTS workshop(
          origin TEXT PRIMARY KEY,src TEXT NOT NULL,minutes INTEGER NOT NULL,boundary INTEGER NOT NULL,
          title TEXT NOT NULL,state TEXT NOT NULL,stamp INTEGER NOT NULL,reason TEXT NOT NULL,
          latest TEXT,signature TEXT NOT NULL,UNIQUE(src,minutes,signature));
        CREATE TABLE IF NOT EXISTS workshop_seen(origin TEXT PRIMARY KEY,src TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS revisions(
          ref TEXT PRIMARY KEY,origin TEXT NOT NULL REFERENCES workshop(origin),stamp INTEGER NOT NULL,
          boundary INTEGER NOT NULL,state TEXT NOT NULL,score REAL NOT NULL);
        CREATE INDEX IF NOT EXISTS workshop_due ON workshop(src,state,stamp);
        CREATE INDEX IF NOT EXISTS revision_origin ON revisions(origin,stamp);
    """)
    # No synthetic owner acceptance. Keep old signatures, declined items and all immutable objects.
    with j.db:
        j.db.execute("""INSERT OR IGNORE INTO workshop
            SELECT p.ref,p.src,coalesce(i.minutes,t.minutes,1),coalesce(i.boundary,0),'Công thức từ bản trước',
                'queued',p.t,'Chờ tự đối chiếu trên mẫu học.',NULL,p.signature FROM proposals p
            LEFT JOIN ideas i ON i.ref=p.ref AND i.src=p.src
            LEFT JOIN trials t ON t.id=p.ref AND t.src=p.src
            WHERE p.kind='28C' AND p.state IN ('pending','review','accept')""")
        j.db.execute("""UPDATE proposals SET state='auto' WHERE kind='28C' AND state='pending'""")


def original(value):
    return value["experiment"] if "report" in value else value


def enqueue(j,src,ref,item):
    x=item.get("exploration") or {}
    check=item.get("lab") or {}
    if not item.get("experiment") or check.get("scope")!="training" or check.get("deployable") is not False:
        return
    signature=digest(item["experiment"])
    if j.db.execute("SELECT 1 FROM proposals WHERE kind='28C' AND src=? AND signature=? AND state='reject'",
                    (src,signature)).fetchone():
        return
    if x:
        width=frames.span(x.get("costs") or {})//60
        end=x["end"]
    else:
        value=j.archive.load(ref).get("report")
        if not value:
            return
        width=frames.span(value["policy"])//60
        end=value["split"]["train_end"]
    if width not in frames.MINUTES:
        return
    with j.db:
        j.db.execute("INSERT OR IGNORE INTO workshop VALUES(?,?,?,?,?,'queued',?,?,NULL,?)",
                     (ref,src,width,end,item["title"][:150],now(),"Chờ tự đối chiếu trên mẫu học.",signature))


def adopt(j,src,limit=4):
    """Index old training records in small batches. Never run scripts during a schema migration."""
    adopted=0
    for table,field in (("ideas","ref"),("trials","id")):
        query=f"""SELECT v.{field},v.minutes FROM {table} v
                    WHERE v.src=? AND NOT EXISTS (SELECT 1 FROM workshop WHERE origin=v.{field})
                    AND NOT EXISTS (SELECT 1 FROM workshop_seen WHERE origin=v.{field})
                    ORDER BY v.t DESC LIMIT ?"""
        for ref,m in j.db.execute(query,(src,limit-adopted)).fetchall():
            try:
                item=original(j.archive.load(ref))
                if item.get("experiment") and m in frames.MINUTES:
                    enqueue(j,src,ref,item)
            except (KeyError,TypeError,ValueError):
                # Damaged/unstructured legacy data cannot become a candidate.
                pass
            with j.db:
                j.db.execute("INSERT OR IGNORE INTO workshop_seen VALUES(?,?)",(ref,src))
            adopted+=1
        if adopted>=limit:
            break
    return adopted


def variants(source):
    """Bounded search over expressions, never convert arbitrary source into host code."""
    if not isinstance(source,str) or len(source)>800 or not source.strip():
        return
    yield source,"Gốc"
    lines=source.strip().splitlines()
    tail=lines[-1].strip()
    for expr in ("tanh("+tail+")","-("+tail+")","2*("+tail+")-1"):
        yield "\n".join(lines[:-1]+[expr]),"Đổi thang điểm"
    text=re.sub(r"[\t ]","",source.strip())
    if "volume" in text:
        yield re.sub(r"\b(mean|std)\(volume,",r"\1(lag(volume,1),",text),"Cửa sổ khối lượng đã đóng"
        yield re.sub(r"\(volume-mean\(volume,(\d+)\)\)/\(std\(volume,\1\)\+[\d.]+\)",
                     r"zscore(volume,\1)",text),"Chuẩn hóa phương sai"
    if "close>open" in text and "close<open" in text:
        yield re.sub(r"mean\(close([<>])open,(\d+)\)",lambda m:
                     "mean(max(" + ("close-open" if m[1]==">" else "open-close") + ",0),"+m[2]+")*"+m[2],
                     text),"So sánh tổng thân nến"
    for m in re.finditer(r"(?m)^([A-Za-z]\w*)=choose\(close>open,([^,()\n]+),([^,()\n]+)\)$",text):
        expr=m[1]+"=choose(choose(close>open,"+m[2]+",choose(close<open,"+m[3]+",0)),1,-1)"
        yield text[:m.start()]+expr+text[m.end():],"Tách nến trung tính và đổi dấu"


def match(item,rows,cancelled):
    sample=[b[:10] for b in rows[-2048:]]
    if len(sample)<360:
        return None
    code=item["experiment"]
    observed=lab.trial(code,sample,cancelled=cancelled)
    if max(observed[120:])-min(observed[120:])<1e-8:
        return None
    for source,change in variants(item.get("formula")):
        if cancelled():
            return None
        try:
            expected=formula(source,rows)
            if any(abs(a-b)>1e-6*max(1.,abs(b)) for a,b in zip(observed[120:],expected[-len(sample)+120:])):
                continue
            check=lab.discovery(code,rows,cancelled,expected)
            if check["equivalent"] is True:
                return source,change,check
        except ModelError:
            continue
    return None


def examine(job,rows,k,cancelled):
    """Screen on training data alone. A candidate still goes through the normal immutable holdout."""
    item=job["item"]
    outcome=dict(version=VERSION,origin=job["origin"],src=job["src"],minutes=job["minutes"],
                 title=item["title"][:150],boundary=rows[-1][0],sample=digest(rows),count=len(rows),
                 previous=job["latest"],scope="training",deployable=False,state="excluded",score=-1e12)
    if len(rows)<495 or frames.seconds(rows[-1])!=job["minutes"]*60 or frames.span(k)!=frames.seconds(rows[-1]):
        raise ValueError("Mẫu thư viện sai khung.")
    try:
        matched=match(item,rows,cancelled)
        if cancelled():
            return None
        if not matched:
            return dict(outcome,reason="Cách tính còn lệch hoặc điểm không đổi. Giữ mã gốc trong phòng thử.")
        source,change,check=matched
        bound=hypothesis.bind(dict(item,formula=source))
        n=int(len(rows)*.6)
        stats=[]
        for kind in ("factor","ridge","q"):
            if cancelled():
                return None
            policy=fit_policy(kind,rows[:n],source,profile=k.get("profile"))
            test=rows[n+GAP:]
            normal=simulate(policy,test,k)
            stress=simulate(policy,test,k,stress=1.5,delay=1)
            b=normal["B"]
            stats.append(dict(method=kind,trades=b["trades"],unknown=b["unknown"]+stress["B"]["unknown"],
                              stress_trades=stress["B"]["trades"],net=b["net"],stress=stress["B"]["net"],
                              score=round(min(objective(normal),objective(stress)),5)))
        usable=[s for s in stats if min(s["trades"],s["stress_trades"])>=5 and not s["unknown"] and s["score"]>0]
        return dict(outcome,formula=source,change=change,check=check,bound=bound,stats=stats,costs=k,
              state="candidate" if usable else "watch",score=max((s["score"] for s in usable),default=-1e12),
              reason=("Đã khớp, đưa vào nhóm so sánh khi có kỳ kiểm tra mới." if usable else
                      "Đã khớp công thức. Chưa vượt thử chi phí và trễ, chờ mẫu học mới."))
    except (lab.LabError,ModelError):
        return None if cancelled() else dict(outcome,reason="Mã thử hoặc công thức không tái lập được. Đã cách ly.")


def next_job(j,src,boundaries):
    if not boundaries:
        return None
    clauses=[]
    args=[src]
    for m,end in boundaries.items():
        clauses.append("(minutes=? AND boundary<=? AND (latest IS NULL OR boundary<=?))")
        args.extend((m,end,end-500*m*60))
    rows=j.db.execute("""SELECT origin,minutes,boundary,latest,state,signature FROM workshop
        WHERE src=? AND state IN ('queued','watch','candidate') AND ("""+" OR ".join(clauses)+
        ") ORDER BY state!='queued',stamp,rowid LIMIT 32",args).fetchall()
    for ref,m,end,latest,state,signature in rows:
        edge=boundaries.get(m,0)
        if not edge or edge<end or latest and edge-end<500*m*60:
            continue
        try:
            data=j.archive.load(ref)
            item=original(data)
            labinfo=item["lab"]
            edge0=(data["report"]["split"]["train_end"] if "report" in data else item["exploration"]["end"])
            if edge<edge0:
                continue
            if (signature!=digest(item["experiment"]) or labinfo["scope"]!="training" or
                labinfo["deployable"] is not False or not isinstance(item["title"],str)):
                raise ValueError()
            return dict(origin=ref,src=src,minutes=m,latest=latest,item=item)
        except (OSError,KeyError,TypeError,ValueError):
            with j.db:
                j.db.execute("UPDATE workshop SET state='excluded',reason=? WHERE origin=?",
                             ("Thiếu bằng chứng. Giữ cách ly.",ref))
    return None


def save(j,src,result,rows):
    if (not result or result["src"]!=src or result["sample"]!=digest(rows) or
        result["scope"]!="training" or result["deployable"] is not False):
        return
    origin=result["origin"]
    latest=result["previous"]
    at=now()
    ref=j.archive.store(result)
    sample=j.archive.store(rows)
    with j.db:
        updated=j.db.execute("""UPDATE workshop SET title=?,boundary=?,stamp=?,state=?,reason=?,latest=?
          WHERE src=? AND origin=? AND minutes=? AND latest IS ?""",(result["title"],result["boundary"],
          at,result["state"],result["reason"],ref,src,origin,result["minutes"],latest)).rowcount
        if not updated:
            return
        j.db.execute("INSERT INTO revisions VALUES(?,?,?,?,?,?)",(ref,origin,at,result["boundary"],result["state"],result["score"]))
        j.db.execute("INSERT OR IGNORE INTO training_inputs VALUES(?,?)",(ref,sample))
    j.event("research","Thư viện tự kiểm tra · "+result["title"],dict(reason=result["reason"]),ref)
    return ref


def shortlist(j,src,minutes,boundary,limit):
    found=[]
    for ref,origin in j.db.execute("""SELECT r.ref,r.origin FROM revisions r JOIN workshop w ON w.latest=r.ref
              WHERE w.src=? AND w.minutes=? AND w.state='candidate' AND w.boundary<=?
              ORDER BY r.score DESC,r.stamp DESC LIMIT 30""",(src,minutes,boundary)):
        try:
            record=j.archive.load(ref)
            if (record["src"]==src and record["minutes"]==minutes and record["version"]==VERSION
                and record["origin"]==origin and record["state"]=="candidate" and record["boundary"]<=boundary
                and record["scope"]=="training" and record["deployable"] is False and record["check"]["equivalent"] is True):
                found.append(dict(ref=ref,formula=record["formula"],title=record["title"],end=record["boundary"],
                                  bound=record.get("bound")))
        except (OSError,KeyError,TypeError,ValueError):
            continue
        if len(found)>=limit:
            break
    return found


def status(j,src):
    counts=dict(j.db.execute("SELECT state,count(*) FROM workshop WHERE src=? GROUP BY state",(src,)))
    rows=j.db.execute("""SELECT title,minutes,state,reason,latest,origin,stamp FROM workshop
                       WHERE src=? ORDER BY stamp DESC,rowid DESC LIMIT 12""",(src,))
    return dict(counts=counts,rows=[dict(title=t,frame=frames.name(m),state=s,reason=why,ref=ref or org,t=at)
                                    for t,m,s,why,ref,org,at in rows])
