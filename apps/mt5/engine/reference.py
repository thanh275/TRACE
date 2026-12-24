"""Licensed, local Dukascopy XAU/USD observations. Never opened by the MT5 price or order paths."""
import base64
import csv
import datetime as dt
import json
import os
import re
import stat
import struct
import time
import zlib
from contextlib import closing
from itertools import groupby
from .safeio import plain, atomic, read_bytes, database, digest, canonical
from .snapshots import readonly
from . import frames, micro, economy

HOUR=3600000
MIN=631152000000
HEADER=struct.Struct(">8sqqi")
QUOTE=struct.Struct(">iddff")
MAX_TICKS=300000
MAX_PAGE=10*1024**2
LIMIT=HEADER.size+MAX_TICKS*QUOTE.size
NOTICE="Dukascopy JForex · XAU/USD · nghiên cứu riêng trên Mac"
CHANNELS=("pages.tsv","swfx.tsv","events.tsv")
DATABASE="reference.sqlite"


def check(ok):
    if not ok:
        raise ValueError("Dữ liệu đối chứng chưa hợp lệ.")


def validate_folder(folder):
    path=plain(folder)
    check(path.is_absolute() and path.name=="TraceXAU" and path.is_dir() and not path.is_symlink())
    check(any(plain(path/name).is_file() for name in (*CHANNELS,"XAUUSD.csv")))
    return path


def open_db(home):
    db=database(home/DATABASE)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS cursors(dataset TEXT,channel TEXT,position INTEGER,tail TEXT,
                    PRIMARY KEY(dataset,channel)) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS hours(hour INTEGER PRIMARY KEY,observed INTEGER,imported INTEGER,n INTEGER,
                    spread REAL,bytes INTEGER,hash TEXT,data BLOB);
        CREATE INDEX IF NOT EXISTS hour_sizes ON hours(hour,n,bytes);
        CREATE TABLE IF NOT EXISTS walk(hour INTEGER,protocol TEXT,hash TEXT,usable INTEGER,watch INTEGER,result TEXT,
                    PRIMARY KEY(hour,protocol)) WITHOUT ROWID;
        CREATE INDEX IF NOT EXISTS walk_quality ON walk(protocol,usable,watch);
        CREATE TABLE IF NOT EXISTS minutes(t INTEGER PRIMARY KEY,o REAL,h REAL,l REAL,c REAL,n INTEGER,spread REAL);
        CREATE TABLE IF NOT EXISTS sentiment(t INTEGER PRIMARY KEY,known INTEGER,imported INTEGER,longs REAL);
        CREATE TABLE IF NOT EXISTS releases(id TEXT PRIMARY KEY,kind TEXT,known INTEGER,imported INTEGER,
                    at INTEGER,body TEXT);
        CREATE INDEX IF NOT EXISTS when_news ON releases(at,known);
        CREATE INDEX IF NOT EXISTS sentiment_known ON sentiment(known);
        CREATE TABLE IF NOT EXISTS disputes(channel TEXT,item INTEGER,signature TEXT,observed INTEGER,
                    PRIMARY KEY(channel,item,signature));
    """)
    return db


def pack(hour,seen,ticks):
    header=HEADER.pack(b"TRCXAU01",hour,seen,len(ticks))
    compressor=zlib.compressobj(4,zlib.DEFLATED,31)
    return compressor.compress(header+b"".join(QUOTE.pack(*q) for q in ticks))+compressor.flush()


def decode_page(blob,expected,at):
    check(0<len(blob)<=MAX_PAGE)
    z=zlib.decompressobj(31)
    raw=z.decompress(blob,LIMIT+1)
    check(z.eof and not z.unused_data and not z.unconsumed_tail and HEADER.size<=len(raw)<=LIMIT)
    version,hour,seen,n=HEADER.unpack_from(raw)
    check(version==b"TRCXAU01" and hour==expected and hour%HOUR==0 and MIN<=hour<=seen-HOUR and
          seen<=at+1000 and 0<=n<=MAX_TICKS and len(raw)==HEADER.size+n*QUOTE.size)
    out=[]
    prev=-1
    k=0
    for ms,bid,ask,volb,vola in QUOTE.iter_unpack(memoryview(raw)[HEADER.size:]):
        check(prev<=ms<HOUR and ms>=0 and 20<bid<=ask<1_000_000 and ask-bid<=.2*bid and
              0<=volb<=1e12 and 0<=vola<=1e12)
        k=k+1 if ms==prev else 0
        prev=ms
        out.append((hour+ms,k,bid,ask,0))
    return seen,out,digest(raw[HEADER.size:])


def import_page(db,hour,blob,at):
    seen,ticks,sig=decode_page(blob,hour,at)
    old=db.execute("SELECT hash FROM hours WHERE hour=?",(hour,)).fetchone()
    if old:
        if sig!=old[0]:
            db.execute("INSERT OR IGNORE INTO disputes VALUES('ticks',?,?,?)",(hour,sig,at))
        return False
    spread=sum(q[3]-q[2] for q in ticks)/len(ticks) if ticks else None
    db.execute("INSERT INTO hours VALUES(?,?,?,?,?,?,?,?)",(hour,seen,at,len(ticks),spread,len(blob),sig,blob))
    for minute,group in groupby(ticks,lambda v:v[0]//60000*60):
        bars=list(group)
        prices=[v[2] for v in bars]
        db.execute("INSERT INTO minutes VALUES(?,?,?,?,?,?,?)",
                   (minute,prices[0],max(prices),min(prices),prices[-1],len(prices),bars[0][3]-bars[0][2]))
    return True


def accept_sentiment(db,values,at):
    check(len(values)==3)
    known,t=map(int,values[:2])
    value=float(values[2])
    check(MIN<=t<=known<=at+1000 and 0<=value<=100)
    old=db.execute("SELECT longs FROM sentiment WHERE t=?",(t,)).fetchone()
    if old and abs(old[0]-value)>1e-8:
        db.execute("INSERT OR IGNORE INTO disputes VALUES('SWFX',?,?,?)",(t,digest(values),at))
    db.execute("INSERT OR IGNORE INTO sentiment VALUES(?,?,?,?)",(t,known,at,value))


def accept_event(db,values,at):
    check(len(values)==7 and values[0] in ("news","USD"))
    kind=values[0]
    known,t=map(int,values[1:3])
    check(MIN<=known<=at+1000 and MIN<=t<=known+(120*24*HOUR if kind=="USD" else 0))
    fields=[" ".join(base64.b64decode(v,validate=True).decode("utf-8").split()) for v in values[3:]]
    ident,title,info,copyright_note=fields
    check(all(len(x)<=360 for x in fields) and title and ident)
    doc=dict(id=digest(ident),title=title,category=economy.category(title),details=info,copyright=copyright_note)
    db.execute("INSERT OR IGNORE INTO releases VALUES(?,?,?,?,?,?)",
               (digest([kind,t,doc]),kind,known,at,t,canonical(doc)))


def chunk(path,position,tail,limit):
    """Read a bounded append-only publisher index. Detect replacement or a torn last row."""
    fd=os.open(plain(path),os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        s=os.fstat(fd)
        check(stat.S_ISREG(s.st_mode) and s.st_nlink==1 and position<=s.st_size<=512*1024**2)
        f.seek(max(0,position-128))
        prior=f.read(min(128,position))
        check(digest(prior)==tail)
        block=f.read(256*1024)
        check(not block or b"\n" in block or len(block)<12000)
        for line in block.splitlines(keepends=True)[:limit]:
            if not line.endswith(b"\n"):
                break
            check(len(line)<=12000)
            position+=len(line)
            prior=(prior+line)[-128:]
            yield line.rstrip(b"\r\n").decode("ascii").split("\t"),position,digest(prior)


def consume(db,path,dataset,name,at,cancelled):
    f=plain(path/name)
    if not f.exists():
        return 0
    pos,tail=db.execute("SELECT position,tail FROM cursors WHERE dataset=? AND channel=?",
                       (dataset,name)).fetchone() or (0,digest(b""))
    count=0
    for fields,newpos,newtail in chunk(f,pos,tail,4 if name=="pages.tsv" else 64):
        if cancelled():
            return count
        with db:
            if name=="pages.tsv":
                check(len(fields)==2 and re.fullmatch("[0-9]{12,13}",fields[0]))
                hour,size=map(int,fields)
                check(hour%HOUR==0 and MIN<=hour<=at-HOUR and 0<size<=MAX_PAGE)
                blob=read_bytes(path/(str(hour)+".xau.gz"),MAX_PAGE)
                check(len(blob)==size)
                import_page(db,hour,blob,at)
            elif name=="swfx.tsv":
                accept_sentiment(db,fields,at)
            elif name=="events.tsv":
                accept_event(db,fields,at)
            else:
                raise ValueError()
            db.execute("INSERT OR REPLACE INTO cursors VALUES(?,?,?,?)",(dataset,name,newpos,newtail))
        count+=1
    return count


def state(db):
    n,ticks,first,last,size,empty=db.execute("""SELECT count(*),coalesce(sum(n),0),min(hour),max(hour),
            coalesce(sum(bytes),0),coalesce(sum(n=0),0) FROM hours INDEXED BY hour_sizes""").fetchone()
    count,seen=db.execute("SELECT count(*),max(t) FROM sentiment").fetchone()
    latest=db.execute("SELECT longs FROM sentiment WHERE t=?",(seen,)).fetchone()
    news=dict(db.execute("SELECT kind,count(*) FROM releases GROUP BY kind"))
    issues=db.execute("SELECT count(*) FROM disputes").fetchone()[0]
    missing=(last-first)//HOUR+1-n if n else 0
    return dict(hours=n,ticks=ticks,empty=empty,first=first,last=last,size=size,missing=missing,
             conflicts=issues,walk=rolling(db) if not issues else None,sentiment=count,latest=seen,longs=latest[0] if latest else None,
             news=news.get("news",0),calendar=news.get("USD",0),notice=NOTICE)


def ingest(home,folder,at,cancelled):
    path=validate_folder(folder)
    key=digest(str(path))
    with closing(open_db(home)) as db:
        issues=[]
        added=0
        for name in CHANNELS:
            if cancelled():
                return None
            try:
                added+=consume(db,path,key,name,at,cancelled)
            except (OSError,ValueError,OverflowError,zlib.error):
                issues.append(name)
        if not cancelled():
            try:
                added+=csv_page(db,path,key,at,cancelled)
            except (OSError,ValueError,OverflowError,struct.error,csv.Error,zlib.error):
                issues.append("XAUUSD.csv")
        return dict(state(db),errors=issues,loaded=added,stamp=at//1000)


def rolling(db):
    n,good,watch=db.execute("""SELECT count(*),coalesce(sum(usable),0),coalesce(sum(watch),0)
                             FROM walk WHERE protocol=?""",(micro.PROTOCOL,)).fetchone()
    latest=db.execute("""SELECT result FROM walk WHERE protocol=? AND usable=1
                        ORDER BY hour DESC LIMIT 1""",(micro.PROTOCOL,)).fetchone()
    example=json.loads(latest[0]) if latest else None
    return dict(processed=n,usable=good,watch=watch,example=example)


def walk(home,cutoff,k,cancelled):
    """Scan each complete historical hour once, independent of the Exness registry.
    Pick a rule on the first 60 percent and freeze it for the remainder of that hour.
    This measures robustness of a process. The returns of different hours are never compounded.
    """
    with closing(open_db(home)) as db:
        check(not db.execute("SELECT 1 FROM disputes LIMIT 1").fetchone())
        rows=db.execute("""SELECT hour FROM hours h WHERE n>0 AND hour<=? AND NOT EXISTS
                        (SELECT 1 FROM walk w WHERE w.hour=h.hour AND protocol=?)
                        ORDER BY hour DESC LIMIT 4""",(cutoff*1000-HOUR,micro.PROTOCOL)).fetchall()
        for hour, in rows:
            if cancelled():
                return None
            blob,sig=db.execute("SELECT data,hash FROM hours WHERE hour=?",(hour,)).fetchone()
            _,ticks,actual=decode_page(blob,hour,int(time.time()*1000))
            check(actual==sig)
            # Require both ends and no missing minute. Sparse partitions remain visible separately.
            covered=len({t[0]//60000 for t in ticks})
            study=micro.study(ticks,k,cancelled,source="Dukascopy") if covered==60 else None
            if cancelled():
                return None
            result=(dict(study,costs=k,hour=hour) if study else
                    dict(source="Dukascopy",hour=hour,observed=covered,deployable=False))
            with db:
                db.execute("INSERT OR IGNORE INTO walk VALUES(?,?,?,?,?,?)",
                           (hour,micro.PROTOCOL,sig,int(bool(study)),int(result.get("action")=="watch"),canonical(result)))
        return rolling(db)


def event_windows(db,until,cancelled):
    """Report observed movements without claiming a surprise or backdating a late headline."""
    out=[]
    query="""SELECT kind,body,at,known FROM releases WHERE at<=? AND known<=?
           AND at>=(SELECT min(hour)+? FROM hours) ORDER BY at DESC,known DESC LIMIT 8"""
    for name,val,at,known in db.execute(query,(until-HOUR,until,HOUR)):
        if cancelled():
            return []
        event=json.loads(val)
        start=at-HOUR-micro.MAX_GAP
        finish=at+HOUR
        ticks=[]
        for h,blob,sig in db.execute("""SELECT hour,data,hash FROM hours
                   WHERE hour BETWEEN ? AND ? ORDER BY hour""",(start//HOUR*HOUR,finish)):
            if cancelled():
                return []
            _,q,actual=decode_page(blob,h,int(time.time()*1000))
            check(actual==sig)
            ticks.extend(t for t in q if start<=t[0]<=finish)
            if len(ticks)>600000:
                ticks=[]
                break
        if not ticks:
            continue
        out.append(dict(kind=name,at=at//1000,known=known//1000,title=event["title"],uid=event["id"],
                     seq=len(out)+1,category=event["category"],history=known>at,expected=120,surprise=None,
                     verified=len({(q[0]-at)//60000 for q in ticks if at-HOUR<=q[0]<finish}),
                     points=micro.reaction(ticks,at),copyright=event["copyright"],deployable=False))
    return out


def asof(db,t):
    # A historical import does not make a reading available to a decision in the past.
    return db.execute("""SELECT t,longs FROM sentiment WHERE t<=? AND known<=? AND imported<=?
                     ORDER BY t DESC LIMIT 1""",(t,t,t)).fetchone()


def bars(db,cutoff,limit=1200,minutes=1,point=.001):
    """Derive indicators from this feed alone. Do not borrow a single row from Exness."""
    source=db.execute("""SELECT t,o,h,l,c,n,spread FROM minutes WHERE t<? ORDER BY t DESC LIMIT ?""",
                (cutoff,limit*minutes)).fetchall()[::-1]
    if not source:
        return []
    check(0<point<=1)
    # Replay the same units in both formulas. Only the quote grid is shared.
    source=[[*row[:6],round(row[6]/point,6)] for row in source]
    if minutes>1:
        return frames.compose(source,minutes)
    result=[]
    tr=[]
    up=down=0.
    ema=prev=source[0][4]
    for row in source:
        _,op,hi,lo,close,n,spread=row
        tr=(tr+[max(hi,prev)-min(lo,prev)])[-14:]
        up=(13*up+max(0,close-prev))/14
        down=(13*down+max(0,prev-close))/14
        ema+=(close-ema)*2/21
        prev=close
        result.append([*row,100*up/(up+down) if up+down else 50.,ema,sum(tr)/len(tr)])
    return result


def sentiment_comparison(db,cutoff):
    """Each observation uses the first new minute after it was known to the exporter.
    Treat imported history as descriptive, never a feature on the live order path.
    """
    results=[]
    previous=0
    values=db.execute("""SELECT t,known,longs FROM sentiment WHERE known<? AND t<? ORDER BY known DESC LIMIT 500""",
                       (cutoff,cutoff)).fetchall()[::-1]
    for t,known,percent in values:
        start=(known//60000+1)*60
        if start<previous or start+1800>cutoff//1000 or known-t>HOUR:
            continue
        sample=db.execute("SELECT o,c FROM minutes WHERE t>=? AND t<? ORDER BY t",(start,start+1800)).fetchall()
        if len(sample)==30 and percent!=50:
            previous=start+1800
            results.append((sample[-1][1]-sample[0][0])*(1 if percent>50 else -1))
    return dict(n=len(results),aligned=sum(x>0 for x in results),contrary=sum(x<0 for x in results),
                mean=round(sum(results)/len(results),6) if results else None)


def compare(path,src,rows,k,source,offset,shortlist,cancelled):
    """Same challenge, two independent replays. Cost and timeline assumptions remain explicit."""
    from .quotes import read_window
    from .learning import ModelError
    from .hypothesis import measure
    with closing(readonly(path/DATABASE)) as ref:
        ref.execute("BEGIN")
        check(not ref.execute("SELECT 1 FROM disputes LIMIT 1").fetchone())
        limit=rows[-1][0]+60-offset
        out=dict(source="Dukascopy",basis="Exness",clock=offset,cutoff=limit,deployable=False,scope="training",
                 sentiment=sentiment_comparison(ref,limit*1000),matched=0,formulas=[],news=[],status="waiting")
        # Clock alignment is exploratory only. Never turn an inferred offset into execution evidence.
        seconds=ref.execute("""SELECT t FROM minutes WHERE t>=? AND t<? ORDER BY t""",
                            (rows[0][0]-offset,limit)).fetchall()
        timestamps={v[0]+offset for v in seconds}
        overlap=[r for r in rows if r[0] in timestamps]
        out["matched"]=len(overlap)
        out["news"]=event_windows(ref,limit*1000,cancelled)
        out["walk"]=rolling(ref)
        if cancelled():
            return None
        foreign=bars(ref,limit,point=k["point"])
        common={r[0] for r in overlap}
        foreign=[r for r in foreign if r[0]+offset in common]
        local_times={r[0]+offset for r in foreign}
        local=[r for r in overlap if r[0] in local_times]
        # Fit nothing on Dukascopy in this comparison. Reuse each frozen hypothesis unchanged.
        for pick in shortlist:
            if cancelled():
                return None
            plan=pick.get("bound")
            if not plan or len(foreign)<250 or pick["end"]>rows[-1][0]:
                continue
            try:
                paired=dict(title=pick["title"],ref=pick["ref"],
                    exness=measure(pick["formula"],plan["check"],local),
                    reference=measure(pick["formula"],plan["check"],foreign))
                out["formulas"].append(paired)
            except ModelError:
                pass
        if len(overlap)<60 or not source or source.get("protocol")!=micro.PROTOCOL or source["end"]>(rows[-1][0]+60)*1000:
            return out
        start=source["start"]-offset*1000
        end=source["end"]-offset*1000
        received=[]
        for t,blob,sig in ref.execute("SELECT hour,data,hash FROM hours WHERE hour>=? AND hour<=? ORDER BY hour",
                                  (start//HOUR*HOUR,end)):
            if cancelled():
                return None
            _,quotes,actual=decode_page(blob,t,int(time.time()*1000))
            check(sig==actual)
            received.extend(x for x in quotes if start<=x[0]<=end)
        if len(received)>600000:
            return out
        eligible=[r for r in overlap if start//60000*60<=r[0]-offset<=end//60000*60]
        verified=read_window(path/"market.sqlite",src,eligible,cancelled)
        other={q[0]//60000*60+offset for q in received}
        same=sorted(other.intersection(verified))
        if len(same)<60:
            return out
        same_set=set(same)
        ticks=[q for q in received if q[0]//60000*60+offset in same_set]
        exness=[q for t in same for q in verified[t] if source["start"]<=q[0]<=source["end"]]
        frozen={k:source[k] for k in ("method","seconds","cut")}
        baseline=micro.study(exness,k,cancelled,frozen=frozen)
        check_ref=micro.study(ticks,k,cancelled,source="Dukascopy",frozen=dict(frozen,cut=frozen["cut"]-offset*1000))
        if not baseline or not check_ref or cancelled():
            return out
        out.update(status="compared",minutes=len(same),exness=baseline,reference=check_ref,costs=k)
        return out


def csv_schema(raw):
    """Allow labelled bid/ask exports, never infer the side or the timezone from prices."""
    check(len(raw)<256 and raw.endswith(b"\n"))
    header=raw.decode("utf-8-sig").strip().casefold()
    sep=";" if ";" in header else ","
    cols=[v.replace(" ","") for v in next(csv.reader([header],delimiter=sep,strict=True))]
    check(len(cols)==5 and cols[0] in ("gmttime","utctime","localtime") and
          set(cols[1:])=={"ask","bid","askvolume","bidvolume"})
    return sep,cols[0]=="localtime",tuple(cols.index(v) for v in ("bid","ask","bidvolume","askvolume"))


def tick_ms(value,local):
    match=re.fullmatch(r"(\d{2}\.\d{2}\.\d{4} \d\d:\d\d:\d\d\.\d{3})(?: (?:GMT|UTC)([+-])(\d\d):?(\d\d))?",value)
    check(match and (not local or match[2]))
    offset=0
    if match[2]:
        h,m=int(match[3]),int(match[4])
        check(m<60 and h*60+m<=840 and (local or (not h and not m)))
        offset=(h*60+m)*60*(1 if match[2]=="+" else -1)
    stamp=dt.datetime.strptime(match[1],"%d.%m.%Y %H:%M:%S.%f").replace(tzinfo=dt.timezone.utc)
    return (int(stamp.timestamp())-offset)*1000+stamp.microsecond//1000


def csv_page(db,path,dataset,at,cancelled):
    """One authorized JForex tick export. Commit only at an hour boundary, then resume by byte."""
    file=plain(path/"XAUUSD.csv")
    if not file.exists():
        return 0
    pos,tail=db.execute("SELECT position,tail FROM cursors WHERE dataset=? AND channel='csv'",
                       (dataset,)).fetchone() or (0,digest(b""))
    fd=os.open(file,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        s=os.fstat(fd)
        check(stat.S_ISREG(s.st_mode) and s.st_nlink==1 and pos<=s.st_size<=200*1024**3)
        header=f.readline(256)
        sep,local,order=csv_schema(header)
        if pos:
            fixed=db.execute("SELECT tail FROM cursors WHERE dataset=? AND channel='csv-header'",(dataset,)).fetchone()
            check(fixed==(digest(header),) if fixed else (sep,local,order)==(",",False,(2,1,4,3)))
            f.seek(max(0,pos-128))
            check(digest(f.read(min(128,pos)))==tail)
        if pos==s.st_size:
            return 0
        records=[]
        hour=None
        end=f.tell()
        for i in range(MAX_TICKS+1):
            if i%512==0 and cancelled():
                return 0
            line=f.readline(256)
            if not line:
                break
            check(len(line)<256 and line.endswith(b"\n"))
            row=next(csv.reader([line.decode("ascii")],delimiter=sep,strict=True))
            check(len(row)==5)
            ms=tick_ms(row[0].strip(),local)
            if hour is None:
                hour=ms//HOUR*HOUR
            if ms>=hour+HOUR:
                break
            check(ms>=hour and i<MAX_TICKS)
            bid,ask,volb,vola=(float(row[j]) for j in order)
            records.append((ms-hour,bid,ask,volb,vola))
            end=f.tell()
        check(records and hour>=MIN and hour+HOUR<=at)
        f.seek(max(0,end-128))
        checksum=digest(f.read(min(end,128)))
        after=os.fstat(fd)
        check(s.st_mtime_ns==after.st_mtime_ns and s.st_size==after.st_size and after.st_nlink==1)
        blob=pack(hour,at,records)
        with db:
            import_page(db,hour,blob,at)
            db.execute("INSERT OR REPLACE INTO cursors VALUES(?,'csv-header',0,?)",(dataset,digest(header)))
            db.execute("INSERT OR REPLACE INTO cursors VALUES(?,'csv',?,?)",(dataset,end,checksum))
        return 1


class Link:
    """Only a native owner selection may link a fixed directory. Never expose its path in UI or backups."""
    def __init__(self,home):
        self.home=home
        self.file=home/"reference-source.json"
        self.path=None
        self.status={}
        try:
            setting=json.loads(read_bytes(self.file,16384))
            if setting.get("permission")==1:
                self.path=validate_folder(setting["folder"])
        except FileNotFoundError:
            pass
        except (TypeError,KeyError,ValueError,OSError):
            self.status=dict(error="Chọn lại thư mục TraceXAU đã cấp quyền.")

    def configure(self,folder):
        path=validate_folder(folder) if folder else None
        atomic(self.file,canonical(dict(permission=1 if path else 0,folder=str(path) if path else "")))
        self.path=path
        self.status={}

    def usable(self):
        return bool(self.path and self.status.get("stamp") and not self.status.get("conflicts")
                    and not self.status.get("error") and not self.status.get("errors"))

    def view(self):
        return dict(self.status,enabled=bool(self.path))


def context(j,src,cutoff):
    stamp=j.db.execute("SELECT ref FROM comparisons WHERE src=? AND stamp<=? ORDER BY stamp DESC LIMIT 1",
                       (src,cutoff)).fetchone()
    if not stamp:
        return ""
    result=j.archive.load(stamp[0])
    if result.get("status")!="compared" or result.get("deployable") is not False:
        return ""
    return ("Đối chứng riêng cùng phương pháp trên "+str(result["minutes"])+" phút. Khi tăng chi phí, "
            "mô phỏng Exness "+("dương" if result["exness"]["adverse"]["net"]>0 else "không dương")+
            ", Dukascopy "+("dương" if result["reference"]["adverse"]["net"]>0 else "không dương")+
            ". Chỉ dùng để đặt giả thuyết.")
