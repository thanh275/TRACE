"""Strict decoder for the local MQL5 Service. Timestamps for bars/ticks are broker time."""
from collections import Counter
import json
from math import isfinite
from .quotes import complete as complete_minute
from pathlib import Path
import re
import time
from .safeio import ChangingFile, EXCHANGE, atomic, canonical, database, directory, plain, read_bytes, digest

VERSION="21.1"
HEADER=("kind version utc server_time account server environment currency symbol margin_mode "
        "balance equity free tick_ms bid ask point tick_size tick_value contract minimum step maximum "
        "stops freeze trade_mode swap_mode swap_long swap_short leverage can_trade terminal_trade can_ea "
        "order_mode server_quote build").split()
STATUS={"standby":"Bộ đọc đang chờ TRACE.", "offline":"MT5 mất kết nối.",
        "wrong_account":"Cần tài khoản Demo Exness bằng USD.", "symbol":"Chọn đúng XAUUSD trong Market Watch.",
        "indicators":"MT5 chưa tính được chỉ báo.", "quote":"Chưa có giá hai chiều.",
        "stopped":"Bộ đọc MT5 đã dừng.", "identity":"Chưa nhận diện tài khoản."}
MONEY=set("balance equity free bid ask point tick_size tick_value contract minimum step maximum swap_long swap_short".split())


class FrameError(ValueError):
    pass


class MonitorOnly(FrameError):
    """A fresh login for display only. Never return it as a trading account."""
    def __init__(self,mode,uid,server,currency,positions,orders,utc,reason):
        super().__init__("MT5 đã kết nối ở chế độ chỉ đọc.")
        self.view=dict(environment=mode,alias=uid[:8].upper(),server=server,currency=currency,
                       positions=positions,orders=orders,utc=utc,reason=reason)


def require(ok, reason="Khung dữ liệu MT5 không hợp lệ."):
    if not ok:
        raise FrameError(reason)


def number(s):
    try:
        v=float(s)
        require(isfinite(v) and abs(v)<1e15)
        return v
    except (TypeError,ValueError,OverflowError):
        raise FrameError("Dữ liệu số không hợp lệ.") from None


def natural(x):
    require(isinstance(x,str) and x.isascii() and x.isdigit() and len(x)<=20)
    n=int(x)
    require(n<=2**63-1)
    return n


def decode(data,kind):
    try:
        require(data.endswith(b"\n") and b"\0" not in data)
        rows=[s.split("\t") for s in data.decode("utf-8-sig").splitlines()]
        require(len(rows)>=2 and rows[-1]==["end",str(len(rows)-2)],"Thiếu bằng chứng ghi trọn khung MT5.")
        require(rows[0][:2]==[kind,VERSION],"Sai phiên bản cầu nối MT5.")
        return rows[0],rows[1:-1]
    except UnicodeError:
        raise FrameError("Sai mã ký tự MT5.") from None


def decode_items(rows):
    positions,orders=[],[]
    seen=set()
    for row in rows:
        require(len(row)>=3 and tuple(row[:2]) not in seen)
        seen.add(tuple(row[:2]))
        if row[0]=="position":
            require(len(row)==13)
            p=dict(zip(("ticket","id","ours","gold","side","volume","entry","sl","tp","profit","swap","opened"),
                       [*map(natural,row[1:6]),*map(number,row[6:12]),natural(row[12])]))
            require(p["side"] in (0,1) and p["entry"]>0 and p["id"] and min(p["sl"],p["tp"])>=0)
            positions.append(p)
        else:
            require(row[0]=="order" and len(row)==7)
            p=dict(zip(("ticket","ours","gold","type","volume","opened"),
                       [*map(natural,row[1:5]),number(row[5]),natural(row[6])]))
            orders.append(p)
        require(p["ticket"] and p["volume"]>0 and max(p["ours"],p["gold"])<=1)
    return positions,orders


class Bridge:
    def __init__(self, folder=EXCHANGE):
        self.folder=plain(folder)
        self._requested=0

    def request(self, now=None, *, reconnecting=False):
        now=int(now or time.time())
        if self.folder==EXCHANGE and not self.folder.parent.is_dir():
            raise FrameError("Chưa tìm thấy thư mục MT5 trên Mac.")
        if abs(now-self._requested)>=(1 if reconnecting else 4):
            directory(self.folder)
            atomic(self.folder/"reader.run",str(now)+"\r\n",durable=False)
            self._requested=now

    def frame(self, name):
        require(name in ("account","status","ticks","bars","history","guard","deals","fees","past","calendar","calendar_past","calendar_state"))
        limit=16*1024*1024 if name in ("ticks","deals") else 512 if name=="calendar_state" else 2*1024*1024
        # One fresh open for a replaced inbound snapshot. Never replay a command.
        for attempt in range(2):
            try:
                return read_bytes(self.folder/(name+".tsv"),limit)
            except ChangingFile:
                if attempt:
                    raise FrameError("MT5 đang thay dữ liệu. Chờ khung ổn định.") from None

    def fee_sample(self,a):
        h,rows=decode(self.frame("fees"),"fees")
        require(len(h)==10 and not rows and h[2:4]==[a["account"],a["symbol"]],"Sai tài khoản ở mẫu phí.")
        at,server,receipts=map(natural,h[4:7])
        lots,rate=map(number,h[7:9])
        require(lots>=0 and rate>=0 and h[9] in ("0","1") and receipts<=5000)
        if receipts==0 or lots<=0 or h[9]=="1" or not -2<=a["observed"]-at<=720:
            return None
        return dict(receipts=receipts,total_lots=lots,roundtrip_per_lot=rate,at=server,
                    observed_utc=at,method="closed-positions",days=90)

    def read_account(self, now=None):
        now=int(now or time.time())
        h,rows=decode(self.frame("status"),"status")
        require(not rows)
        if len(h)==10 and h[3] in ("monitor","symbol","indicators","quote"):
            mode,uid,server,currency=h[4:8]
            require(-1<=now-natural(h[2])<=4,"Mất tín hiệu mới từ MT5.")
            require(mode in ("real","demo") and re.fullmatch("[a-f0-9]{32}",uid)
                    and server.strip() and len(server)<=128 and server.isprintable()
                    and currency.strip() and len(currency)<=32 and currency.isprintable())
            raise MonitorOnly(mode,uid,server,currency,natural(h[8]),natural(h[9]),natural(h[2]),h[3])
        # Legacy readers send four fields. Reader 23.20 binds ready to its snapshot.
        require(len(h)==4 or (len(h)==5 and h[3]=="ready"))
        require(h[3]=="ready",STATUS.get(h[3],"Đang kiểm tra MT5."))
        header,rows=decode(self.frame("account"),"account")
        require(len(header)==len(HEADER))
        a=dict(zip(HEADER,header))
        require(len(h)==4 or h[4]==a["account"],"Đang đồng bộ tài khoản MT5.")
        require(re.fullmatch("[a-f0-9]{32}",a["account"]) and
                re.fullmatch("Exness-[a-zA-Z0-9_.-]{1,48}",a["server"],re.I) and
                a["environment"]=="demo" and a["currency"]=="USD" and
                re.fullmatch("XAUUSD[a-zA-Z0-9_.]{0,8}",a["symbol"]) and
                a["margin_mode"] in ("hedging","netting"),"Nguồn không phải XAUUSD trên Exness Demo USD.")
        for key in HEADER[2:4]+HEADER[10:]:
            a[key]=(number if key in MONEY else natural)(a[key])
        require(a["ask"]>=a["bid"] and a["maximum"]>=a["minimum"])
        require(min(a[k] for k in ("bid","point","tick_size","tick_value","contract","minimum","step","leverage","tick_ms"))>0)
        require(all(a[k] in (0,1) for k in ("can_trade","terminal_trade","can_ea")))
        a["positions"],a["orders"]=decode_items(rows)
        a["foreign"]=any(not(p["ours"] and p["gold"]) for p in a["positions"]+a["orders"])
        a["observed"]=now
        a["age"]=max(0,now-a["utc"])
        a["quote_age"]=round(a["server_time"]-a["tick_ms"]/1000,3)
        a["fresh"]=(-1<=now-a["utc"]<=4 and -1<=now-natural(h[2])<=4 and
                    -1<=a["quote_age"]<=5 and abs(a["utc"]-natural(h[2]))<=2)
        a["connected"]= -1<=now-a["utc"]<=4 and -1<=now-natural(h[2])<=4
        a["source"]=key_for(a)
        return a


def key_for(a):
    return digest([a["server"],a["account"],a["symbol"]])[:32]


def validate_rows(kind, head, rows, a):
    require(len(head)==7 and head[2:4]==[a["account"],a["symbol"]],"Dữ liệu khác phiên MT5.")
    previous=(-1,-1)
    require(0<len(rows)<=(4096 if kind=="bars" else 200000))
    x,y=natural(head[5]),natural(head[6])
    if kind=="bars":
        require(head[4]=="M1" and x%60==0 and x<=a["server_time"]+60)
    else:
        require(head[4]=="recorded" and x<=y and y<=(a["server_time"]+3)*1000)
    values=[]
    for row in rows:
        if kind=="bars":
            require(len(row)==10)
            t=natural(row[0])
            o,h,l,c=map(number,row[1:5])
            v,spread=map(natural,row[5:7])
            r,e,at=map(number,row[7:])
            require(t%60==0 and 0<t<x and t>previous[0] and 0<l<=min(o,c)<=max(o,c)<=h and v>0 and
                    0<=r<=100 and min(e,at)>0,"Nến M1 hoặc chỉ báo không hợp lệ.")
            previous=(t,0)
            values.append((t,o,h,l,c,v,spread,r,e,at))
        else:
            require(len(row)==5)
            t,k=map(natural,row[:2])
            b,ask=map(number,row[2:4])
            flags=natural(row[4])
            require(flags<2**32)
            require(x<=t<=y and 0<b<=ask and (t,k)>previous and k==(previous[1]+1 if t==previous[0] else 0))
            previous=(t,k)
            values.append((t,k,b,ask,flags))
    return values


def gap_profile(intervals):
    """Observed breaks, never a claim about a broker holiday or a fabricated missing candle."""
    items=list(intervals)
    def clock(pair):
        return pair[0]%86400,pair[1]%86400,pair[1]-pair[0]
    repetition=Counter(clock(p) for p in items)
    weekend=repeated=0
    other=[]
    for start,end in items:
        if end-start>=86400 and time.gmtime(start).tm_wday==4 and time.gmtime(end).tm_wday in (6,0):
            weekend+=1
        elif end-start<86400 and repetition[clock((start,end))]>=3:
            repeated+=1
        else:
            other.append(dict(before=start,after=end,missing=(end-start)//60-1))
    return dict(weekend=weekend,repeated=repeated,other=len(other),examples=sorted(other,key=lambda v:-v["before"])[:6])


def quality_issue(info,quality):
    if quality.get("state")=="mismatch":
        return "indicators"
    if info.get("conflicts"):
        return "waiting" if info.get("pending_flags")==info["conflicts"] else "conflict"
    return None


def conflict_summary(db,src):
    return _conflict_review(db,src)[:2]


def _conflict_review(db,src,server_time=0,last=None,repairs=None):
    """Keep every revision. Price-only consumers never interpret the undocumented 0x80 bit.

    Only this exact flag delta on a two-sided quote can be classified as metadata.
    Re-check the entire minute from the same source on every review. A late extra
    quote or a broken ordinal revokes the classification, including after restart.
    """
    unresolved=reviewed=pending=0
    minute=None
    minute_quotes={}
    for kind,raw in db.execute("SELECT kind,revision FROM conflicts WHERE src=?",(src,)):
        unresolved+=1
        if kind=="bars" and volume_verified(db,src,raw):
            unresolved-=1
            continue
        if kind!="ticks" or not isinstance(raw,str) or len(raw)>256:
            continue
        try:
            row=json.loads(raw)
        except (TypeError,ValueError,RecursionError):
            continue
        if not isinstance(row,list) or len(row)!=5:
            continue
        t,k,bid,ask,flags=row
        if not (type(t) is int and 0<t<2**62 and type(k) is int and k>=0 and
                type(bid) in (int,float) and type(ask) in (int,float) and 0<bid<=ask<1e15 and
                type(flags) is int and flags in (2,4,6,130,132,134)):
            continue
        start=t//60000*60
        if minute!=start:
            minute=start
            minute_quotes={}
            bar=db.execute("SELECT t,o,h,l,c,vol FROM bars WHERE src=? AND t=?",(src,start)).fetchone()
            if bar and 0<bar[5]<=25000:
                series=db.execute("""SELECT t,k,bid,ask,flags FROM ticks WHERE src=? AND t>=? AND t<?
                        ORDER BY t,k LIMIT ?""",(src,start*1000,(start+60)*1000,bar[5]+1)).fetchall()
                if complete_minute(bar,series):
                    minute_quotes={(stamp,rank):(b,a,f) for stamp,rank,b,a,f in series}
        if minute_quotes.get((t,k))==(bid,ask,flags^0x80):
            reviewed+=1
            unresolved-=1
        elif (bar and 0<bar[5]<=25000 and 0<len(series)<bar[5] and
              any(r==(t,k,bid,ask,flags^0x80) for r in series)):
            # Missing quotes may arrive after rollover. Keep the gate closed without
            # latching a permanent lock just because the Reader missed an update.
            pending+=1
            if repairs is not None:
                repairs.add(start)
        # Never approve or train during the wait. Allow one Reader refresh
        # after rollover, only for the minute directly following the last bar.
        elif (not bar and last==start-60 and t//1000<=server_time<start+75
              and db.execute("SELECT bid,ask,flags FROM ticks WHERE src=? AND t=? AND k=?",
                             (src,t,k)).fetchone()==(bid,ask,flags^0x80)):
            pending+=1
    return unresolved,reviewed,pending


def volume_verified(db,src,raw):
    """Recheck the exact quote path on every review, including after a restart."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='volume_proofs'").fetchone():
        return False
    proof=db.execute("SELECT t,quotes FROM volume_proofs WHERE src=? AND revision=?",(src,raw)).fetchone()
    if not proof:
        return False
    t,signature=proof
    bar=db.execute("SELECT t,o,h,l,c,vol,spread,rsi,ema,atr FROM bars WHERE src=? AND t=?",(src,t)).fetchone()
    if not bar or canonical(bar)!=raw or not 0<bar[5]<=25000:
        return False
    rows=db.execute("""SELECT t,k,bid,ask,flags FROM ticks WHERE src=? AND t>=? AND t<?
                     ORDER BY t,k LIMIT ?""",(src,t*1000,(t+60)*1000,bar[5]+1)).fetchall()
    return complete_minute(bar,rows) and digest(rows)==signature


class Market:
    """Append-only market facts. Changed records remain separate and prevent silent retraining."""
    def __init__(self, path):
        self.db=database(path,durable=False)
        self.seen={}
        self.frames={}
        self.last_source=None
        self.repair_request=None
        self.repair_retry={}
        self.recheck=False
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS bars(src TEXT,t INTEGER,o REAL,h REAL,l REAL,c REAL,vol INTEGER,
              spread INTEGER,rsi REAL,ema REAL,atr REAL,PRIMARY KEY(src,t)) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS ticks(src TEXT,t INTEGER,k INTEGER,bid REAL,ask REAL,flags INTEGER,
              PRIMARY KEY(src,t,k)) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS conflicts(src TEXT,kind TEXT,observed INTEGER,revision TEXT,
              PRIMARY KEY(src,kind,revision)) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS volume_proofs(src TEXT,t INTEGER,original TEXT,revision TEXT,
              quotes TEXT,added TEXT,observed INTEGER,incident TEXT,PRIMARY KEY(src,t)) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS coverage(src TEXT,series TEXT,n INTEGER,first INTEGER,last INTEGER,gaps INTEGER,
              PRIMARY KEY(src,series)) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS past_pages(src TEXT,start INTEGER,stamp INTEGER,received INTEGER,items INTEGER,
              PRIMARY KEY(src,start)) WITHOUT ROWID;
        CREATE INDEX IF NOT EXISTS past_pending ON past_pages(src,received,stamp);
        CREATE TABLE IF NOT EXISTS bar_breaks(src TEXT,prev INTEGER,next INTEGER,
              PRIMARY KEY(src,prev)) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS tick_audit(src TEXT,start INTEGER,verified INTEGER,incomplete INTEGER,
              attempts INTEGER,retry INTEGER,PRIMARY KEY(src,start)) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS tick_queue(src TEXT,start INTEGER,PRIMARY KEY(src,start)) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS queue_initialized(src TEXT PRIMARY KEY);
        CREATE INDEX IF NOT EXISTS tick_retry ON tick_audit(src,retry,start);
        CREATE TABLE IF NOT EXISTS specs(src TEXT,t INTEGER,facts TEXT, PRIMARY KEY(src,t)) WITHOUT ROWID;
        """)

    def close(self):
        self.db.close()

    def _coverage(self,src,kind):
        require(kind in ("bars","ticks"))
        result=self.db.execute("SELECT n,first,last,gaps FROM coverage WHERE src=? AND series=?",(src,kind)).fetchone()
        if result:
            return result
        # One-time migration for databases written before incremental coverage.
        n,first,last=self.db.execute("SELECT count(*),min(t),max(t) FROM "+kind+" WHERE src=?",(src,)).fetchone()
        gaps=0
        if kind=="bars" and n:
            gaps=self.db.execute("SELECT count(*) FROM (SELECT t-lag(t) OVER(ORDER BY t) d FROM bars WHERE src=?) WHERE d>60",(src,)).fetchone()[0]
        self.db.execute("INSERT INTO coverage VALUES(?,?,?,?,?,?)",(src,kind,n,first,last,gaps))
        return n,first,last,gaps

    def _insert(self,src,kind,rows,at):
        bars=kind=="bars"
        sql="INSERT OR IGNORE INTO bars VALUES(?,?,?,?,?,?,?,?,?,?,?)" if bars else \
            "INSERT OR IGNORE INTO ticks VALUES(?,?,?,?,?,?)"
        select="SELECT * FROM "+kind+" WHERE src=? AND t BETWEEN ? AND ?"
        previous={r[1:2 if bars else 3]:r[1:] for r in self.db.execute(select,(src,rows[0][0],rows[-1][0]))}
        new=[]
        for row in rows:
            old=previous.get(row[:1 if bars else 2])
            if old is None:
                new.append((src,*row))
            elif old!=row:
                # Tiny changes in indicator seeds when MT5 extends history are distinct
                # from a broker correction of OHLC, volume, spread or tick order.
                if bars and old[:7]==row[:7]:
                    continue
                if self.db.execute("INSERT OR IGNORE INTO conflicts VALUES(?,?,?,?)",
                                   (src,kind,at,canonical(row))).rowcount:
                    self.recheck=True
        if new:
            n,first,last,gaps=self._coverage(src,kind)
            if bars:
                # Only gaps bounded by this page and its two neighbours can change.
                before=self.db.execute("SELECT t FROM bars WHERE src=? AND t<? ORDER BY t DESC LIMIT 1",
                        (src,rows[0][0])).fetchone()
                after=self.db.execute("SELECT t FROM bars WHERE src=? AND t>? ORDER BY t LIMIT 1",
                        (src,rows[-1][0])).fetchone()
                current={key[0] for key in previous}
                if before:
                    current.add(before[0])
                if after:
                    current.add(after[0])
                def breaks(seq):
                    times=sorted(seq)
                    return {(x,y) for x,y in zip(times,times[1:]) if y-x>60}
                old=breaks(current)
                updated=breaks(current|{r[1] for r in new})
                gaps+=len(updated)-len(old)
                self.db.executemany("DELETE FROM bar_breaks WHERE src=? AND prev=?",((src,x) for x,_ in old-updated))
                self.db.executemany("INSERT OR REPLACE INTO bar_breaks VALUES(?,?,?)",((src,x,y) for x,y in updated-old))
                self.db.executemany("INSERT OR IGNORE INTO tick_queue VALUES(?,?)",
                                    ((src,t) for t in {r[1]//900*900 for r in new}))
                self.db.execute("DELETE FROM tick_audit WHERE src=? AND start BETWEEN ? AND ?",
                    (src,new[0][1]//900*900,new[-1][1]//900*900))
            self.db.executemany(sql,new)
            self.db.execute("UPDATE coverage SET n=?,first=?,last=?,gaps=? WHERE src=? AND series=?",
                (n+len(new),min(new[0][1],first or new[0][1]),max(new[-1][1],last or 0),gaps,src,kind))
        return len(new)

    def sync(self,bridge,a):
        src=key_for(a)
        if self.last_source!=src:
            # The terminal has a single receipt mailbox for all accounts. Replay
            # validation and the committed watermark when a previous source returns.
            self.frames.clear()
            self.seen.clear()
            self.last_source=src
        metrics={"bars":0,"ticks":0}
        s=canonical({k:a[k] for k in ["point","tick_size","tick_value","contract","minimum","maximum",
                     "step","stops","freeze","swap_mode","swap_long","swap_short","leverage"]})
        with self.db:
            row=self.db.execute("SELECT facts FROM specs WHERE src=? ORDER BY t DESC LIMIT 1",(src,)).fetchone()
            if not row or row[0]!=s:
                self.db.execute("INSERT OR IGNORE INTO specs VALUES(?,?,?)",(src,a["server_time"],s))
        for name in ("bars","history","ticks"):
            try:
                stamp=plain(bridge.folder/(name+".tsv")).stat()
                signature=(stamp.st_ino,stamp.st_size,stamp.st_mtime_ns,stamp.st_ctime_ns)
                if self.frames.get((src,name))==signature:
                    continue
                data=bridge.frame(name)
            except FileNotFoundError:
                continue
            sha=digest(data)
            if self.seen.get((src,name))==sha:
                self.frames[(src,name)]=signature
                continue
            kind="ticks" if name=="ticks" else "bars"
            h,rows=decode(data,kind)
            # A previous terminal account may leave its last page in the mailbox.
            # Do not import, acknowledge or let that page block current data.
            if len(h)==7 and h[2:4]!=[a["account"],a["symbol"]]:
                self.frames[(src,name)]=signature
                continue
            values=validate_rows(kind,h,rows,a)
            with self.db:
                metrics[kind]+=self._insert(src,kind,values,a["utc"])
            if name in ("history","ticks"):
                # Acknowledge only after the rows and coverage counters are committed together.
                watermark=values[0 if name=="history" else -1][0]
                message="\t".join([VERSION,a["account"],a["symbol"],str(watermark)])+"\r\n"
                atomic(bridge.folder/(name+".ack"),message,durable=False)
            self.frames[(src,name)]=signature
            self.seen[(src,name)]=sha
        return metrics

    def review_volume(self,bridge,a,case,grant,now):
        """Confirm a scoped count-only revision from two distinct fresh Reader pages."""
        src=key_for(a)
        if (not grant or a["source"]!=src or not a["fresh"] or a["positions"] or a["orders"]
                or a.get("outside_positions") or a.get("outside_orders")):
            return False
        revisions=self.db.execute("""SELECT observed,revision FROM conflicts
            WHERE src=? AND kind='bars' AND observed BETWEEN ? AND ? LIMIT 2""",
            (src,case["t"]-3,case["t"])).fetchall()
        if len(revisions)!=1 or grant!=digest([case["id"],src,revisions[0][1]]):
            return False
        stamp,raw=revisions[0]
        if volume_verified(self.db,src,raw):
            return conflict_summary(self.db,src)[0]==0
        if conflict_summary(self.db,src)[0]!=1:
            return False
        bar=tuple(json.loads(raw))
        start=bar[0]
        old=self.slice(a,1,start+1)
        if (not old or old[0][:5]!=bar[:5] or old[0][6:]!=bar[6:] or
                not 0<old[0][5]<bar[5]<=25000 or start+60>stamp):
            return False
        # Require a current closed-bar page as well as the archived revision.
        h,items=decode(bridge.frame("bars"),"bars")
        if bar not in validate_rows("bars",h,items,a):
            return False
        bounds=[str(start*1000),str((start+60)*1000-1)]
        try:
            stat=plain(bridge.folder/"past.tsv").stat()
            page=(stat.st_ino,stat.st_mtime_ns,stat.st_ctime_ns)
        except FileNotFoundError:
            page=None
        prior=getattr(self,"volume_request",None)
        def request(first):
            atomic(bridge.folder/"past.run","\t".join([VERSION,a["account"],a["symbol"],str(now),*bounds])+"\r\n",durable=False)
            self.volume_request=(grant,now,page,first)
        if not prior or prior[0]!=grant or not 0<=now-prior[1]<=8:
            request(None)
            return False
        if not page or page==prior[2] or now<=prior[1]:
            return False
        h,items=decode(bridge.frame("past"),"ticks")
        if h[5:]!=bounds or len(items)!=bar[5]:
            return False
        rows=validate_rows("ticks",h,items,a)
        if not complete_minute(bar,rows):
            return False
        signature=digest(rows)
        if prior[3] is None:
            request(signature)
            return False
        if signature!=prior[3]:
            return False
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            before=self.ticks(a,start*1000,(start+60)*1000,25001)
            incoming={r[:2]:r for r in rows}
            if (self.slice(a,1,start+1)!=old or not old[0][5]<=len(before)<=len(rows)
                    or any(incoming.pop(row[:2],None)!=row for row in before)):
                return False
            added=list(incoming.values())
            # Preserve the full original and every prior tick. Only the active count changes.
            self.db.execute("INSERT INTO volume_proofs VALUES(?,?,?,?,?,?,?,?)",
                (src,start,canonical(old[0]),raw,signature,canonical(added),now,case["id"]))
            if added:
                self._insert(src,"ticks",added,a["utc"])
            self.db.execute("UPDATE bars SET vol=? WHERE src=? AND t=?",(bar[5],src,start))
            block=start//900*900
            self.db.execute("DELETE FROM tick_audit WHERE src=? AND start=?",(src,block))
            self.db.execute("INSERT OR IGNORE INTO tick_queue VALUES(?,?)",(src,block))
            require(volume_verified(self.db,src,raw) and not conflict_summary(self.db,src)[0])
        self.recheck=True
        return True

    def repair(self,bridge,a,start,now):
        """One closed minute via Reader, separate from the live receipt and training queue."""
        src=key_for(a)
        if (not a["connected"] or a["positions"] or a["orders"] or start%60 or
                start+60>a["server_time"] or a["source"]!=src):
            return False
        key=(src,start)
        bounds=[str(start*1000),str((start+60)*1000-1)]
        try:
            stat=plain(bridge.folder/"past.tsv").stat()
            page=(stat.st_ino,stat.st_size,stat.st_mtime_ns,stat.st_ctime_ns)
        except FileNotFoundError:
            page=None
        pending=self.repair_request
        if pending and pending[:2]==key and 0<=now-pending[2]<=10:
            if not page or page==pending[3]:
                return False
            try:
                h,items=decode(bridge.frame("past"),"ticks")
                require(h[5:]==bounds and len(items)<=25000)
                rows=validate_rows("ticks",h,items,a)
            except (FrameError,FileNotFoundError):
                return False
            bar=self.db.execute("SELECT t,o,h,l,c,vol FROM bars WHERE src=? AND t=?",key).fetchone()
            if not bar or not complete_minute(bar,rows):
                return False
            old=self.ticks(a,start*1000,(start+60)*1000,25001)
            incoming={r[:2]:r for r in rows}
            if len(old)>=len(rows):
                return False
            for original in old:
                new=incoming.pop(original[:2],None)
                if new!=original and not (new and original[:4]==new[:4] and
                        original[4] in (2,4,6,130,132,134) and original[4]^new[4]==128):
                    return False
            # No UPDATE or REPLACE of a price. Existing conflicts remain auditable.
            with self.db:
                self._insert(src,"ticks",list(incoming.values()),a["utc"])
                block=start//900*900
                self.db.execute("DELETE FROM tick_audit WHERE src=? AND start=?",(src,block))
                self.db.execute("INSERT OR IGNORE INTO tick_queue VALUES(?,?)",(src,block))
            self.repair_request=None
            self.repair_retry.pop(key,None)
            return len(incoming)
        if now>=self.repair_retry.get(key,0):
            atomic(bridge.folder/"past.run","\t".join([VERSION,a["account"],a["symbol"],str(now),*bounds])+"\r\n",durable=False)
            self.repair_request=(*key,now,page)
            self.repair_retry[key]=now+20
        return False

    def _audit_page(self,src,start,attempts,now):
        # Store a quality summary only. A correction never overwrites observed prices or fills a gap.
        bars=self.db.execute("""SELECT t,o,h,l,c,vol FROM bars WHERE src=? AND t>=? AND t<? ORDER BY t""",
                             (src,start,start+900)).fetchall()
        ticks={row[0]:[] for row in bars}
        packets=self.db.execute("""SELECT t,k,bid,ask,flags FROM ticks WHERE src=? AND t>=? AND t<?
                                   ORDER BY t,k LIMIT 25001""",(src,start*1000,(start+900)*1000))
        size=0
        for tick in packets:
            minute=tick[0]//60000*60
            if minute in ticks:
                ticks[minute].append(tick)
            size+=1
        verified=sum(complete_minute(r,ticks[r[0]]) for r in bars)
        missing=len(bars)-verified
        wait=(0,180,900,3600,86400)[min(4,attempts)]
        retry=now+wait if missing else 0
        self.db.execute("INSERT OR REPLACE INTO tick_audit VALUES(?,?,?,?,?,?)",
                        (src,start,verified,missing,attempts,retry))
        self.db.execute("DELETE FROM tick_queue WHERE src=? AND start=?",(src,start))
        return missing,size

    def _older_request(self,bridge,a,src,now):
        """The tick API is independent of the chart limit. Silence never proves an empty session."""
        first=self.db.execute("SELECT min(t) FROM bars WHERE src=?",(src,)).fetchone()[0]
        if not first:
            return "idle"
        first=first//900*900
        # Finish requests backed by M1 before extending backwards. The frontier only
        # marks attempted intervals. The number of verified minutes is never inferred.
        oldest=self.db.execute("SELECT min(start) FROM past_pages WHERE src=? AND start<?",(src,first)).fetchone()[0]
        start=(oldest or first)-900
        retry=None
        if now//60%15==0 or start<631152000:
            retry=self.db.execute("""SELECT start FROM past_pages WHERE src=? AND received IS NULL
                       AND stamp<? AND start<? ORDER BY stamp LIMIT 1""",(src,now-7*86400,first)).fetchone()
        if retry:
            start=retry[0]
        elif oldest:
            # Slow the scan on long silent stretches. Keep weekends and missing blocks explicit.
            recent=self.db.execute("""SELECT max(stamp),sum(received IS NOT NULL) FROM past_pages
                    WHERE src=? AND start BETWEEN ? AND ?""",(src,oldest,min(first-900,oldest+7*86400))).fetchone()
            if (not recent[1] and first-oldest>=7*86400 and recent[0]>now-3600) or start<631152000:
                return "idle"
        if start<631152000:
            return "idle"
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO past_pages VALUES(?,?,?,NULL,0)",(src,start,now))
        atomic(bridge.folder/"past.run","\t".join((VERSION,a["account"],a["symbol"],str(now),
               str(start*1000),str((start+900)*1000-1)))+"\r\n",durable=False)
        return "requested"

    def past_page(self,bridge,a,now,request=True,*,deep=False):
        """One 15-minute packet at a time. Live ticks and their delivery receipts stay independent."""
        src=key_for(a)
        if not a["connected"] or a["positions"] or a["orders"]:
            return "idle"
        pending=self.db.execute("""SELECT start FROM past_pages WHERE src=? AND received IS NULL
                         AND stamp>? ORDER BY stamp DESC LIMIT 1""",(src,now-60)).fetchone()
        if pending:
            start=pending[0]
            try:
                h,items=decode(bridge.frame("past"),"ticks")
                if h[2:4]!=[a["account"],a["symbol"]] or h[5:]!=[str(start*1000),str((start+900)*1000-1)]:
                    return "waiting"
                require(len(items)<=25000)
                rows=validate_rows("ticks",h,items,a)
            except (FrameError,FileNotFoundError):
                return "waiting"
            with self.db:
                self._insert(src,"ticks",rows,a["utc"])
                audit=self.db.execute("SELECT attempts FROM tick_audit WHERE src=? AND start=?",(src,start)).fetchone()
                if audit or self.db.execute("SELECT 1 FROM bars WHERE src=? AND t>=? AND t<? LIMIT 1",
                        (src,start,start+900)).fetchone():
                    self._audit_page(src,start,audit[0] if audit else 1,now)
                self.db.execute("UPDATE past_pages SET received=?,items=? WHERE src=? AND start=?",
                                (now,len(rows),src,start))
            return "stored"
        if not request:
            return "idle"
        # Prioritise recent checks. Deep mode also walks every older closed block available
        # in this MT5 account, without sorting millions of M1 rows on every heartbeat.
        stop=a["server_time"]//900*900
        if deep:
            if not self.db.execute("SELECT 1 FROM queue_initialized WHERE src=?",(src,)).fetchone():
                with self.db:
                    self.db.execute("""INSERT OR IGNORE INTO tick_queue SELECT ?,block FROM
                        (SELECT DISTINCT t/900*900 block FROM bars WHERE src=?) WHERE NOT EXISTS
                        (SELECT 1 FROM tick_audit WHERE src=? AND start=block)""",(src,src,src))
                    self.db.execute("INSERT INTO queue_initialized VALUES(?)",(src,))
            fresh=self.db.execute("""SELECT start,0,NULL FROM tick_queue WHERE src=? AND start<?
                        ORDER BY start DESC LIMIT 2""",(src,stop)).fetchall()
            retry=self.db.execute("""SELECT start,attempts,NULL FROM tick_audit WHERE src=? AND retry>0 AND retry<=?
                        AND start<? ORDER BY retry,start DESC LIMIT 2""",(src,now,stop)).fetchall()
            # A sparse/stalled page must not starve unseen history.
            ranges=(retry+fresh if now//60%5==0 else fresh+retry)[:2]
        else:
            ranges=self.db.execute("""SELECT block,coalesce(q.attempts,0),p.stamp FROM
                (SELECT DISTINCT (t/900)*900 AS block FROM
                  (SELECT t FROM bars WHERE src=? AND t<? ORDER BY t DESC LIMIT ?))
                LEFT JOIN tick_audit q ON q.src=? AND q.start=block
                LEFT JOIN past_pages p ON p.src=? AND p.start=block
                WHERE q.start IS NULL OR (q.retry>0 AND q.retry<=?) ORDER BY block DESC LIMIT 2""",
                (src,stop,2700*((a.get("profile") or {}).get("minutes",1)),src,src,now)).fetchall()
        if deep and not ranges:
            return self._older_request(bridge,a,src,now)
        for start,attempts,stamp in ranges:
            first,end=start*1000,(start+900)*1000-1
            with self.db:
                missing,have=self._audit_page(src,start,attempts,now)
                if not missing:
                    self.db.execute("INSERT OR REPLACE INTO past_pages VALUES(?,?,?,?,?)",(src,start,stamp or now,now,have))
                    continue
                pause=(180,900,3600,86400)[min(3,attempts)]
                self.db.execute("UPDATE tick_audit SET attempts=?,retry=? WHERE src=? AND start=?",
                                (attempts+1,now+pause,src,start))
                self.db.execute("INSERT OR REPLACE INTO past_pages VALUES(?,?,?,NULL,0)",(src,start,now))
            atomic(bridge.folder/"past.run","\t".join([VERSION,a["account"],a["symbol"],
                     str(now),str(first),str(end)])+"\r\n",durable=False)
            return "requested"
        return "idle"

    def slice(self,a,n=4096,before=None):
        q=("SELECT t,o,h,l,c,vol,spread,rsi,ema,atr FROM bars WHERE src=? AND t<? ORDER BY t DESC LIMIT ?")
        return self.db.execute(q,(key_for(a),before or 2**62,n)).fetchall()[::-1]

    def ticks(self,a,start,end,limit=200000):
        return self.db.execute("SELECT t,k,bid,ask,flags FROM ticks WHERE src=? AND t>=? AND t<? ORDER BY t,k LIMIT ?",
            (key_for(a),start,end,limit)).fetchall()

    def fresh_count(self,src,last,needed):
        return self.db.execute("""SELECT count(*) FROM
               (SELECT 1 FROM bars WHERE src=? AND t>? LIMIT ?)""",(src,last,needed)).fetchone()[0]

    def has_new_bars(self,a,last,needed):
        return self.fresh_count(key_for(a),last,needed)>=needed

    def info(self,a):
        src=key_for(a)
        with self.db:
            n,first,last,gaps=self._coverage(src,"bars")
            ticks,begin,end,_=self._coverage(src,"ticks")
            current=self.db.execute("SELECT prev,next FROM bar_breaks WHERE src=?",(src,)).fetchall()
            if len(current)!=gaps:
                # One-time migration from coverage-only databases, without changing market observations.
                current=self.db.execute("""SELECT p,t FROM (SELECT t,lag(t) OVER(ORDER BY t) p
                       FROM bars WHERE src=?) WHERE t-p>60""",(src,)).fetchall()
                require(len(current)==gaps,"Cần đối chiếu lại phạm vi nến M1.")
                self.db.execute("DELETE FROM bar_breaks WHERE src=?",(src,))
                self.db.executemany("INSERT INTO bar_breaks VALUES(?,?,?)",((src,x,y) for x,y in current))
            valid,lost,blocks=self.db.execute("""SELECT coalesce(sum(verified),0),coalesce(sum(incomplete),0),
                   count(*) FROM tick_audit WHERE src=?""",(src,)).fetchone()
        pending=self.db.execute("SELECT count(*) FROM tick_queue WHERE src=? AND start<?",
                (src,(a.get("server_time",last or 0)//900)*900)).fetchone()[0]
        attempted,received,old_ticks,oldest=self.db.execute("""SELECT count(*),count(received),
             coalesce(sum(items),0),min(start) FROM past_pages WHERE src=? AND start<?""",
             (src,(first or 0)//900*900)).fetchone()
        out=dict(bars=n,first=first,last=last,gaps=gaps,ticks=ticks,tick_first=begin,tick_last=end,
                 extended=dict(attempted=attempted,received=received,ticks=old_ticks,oldest=oldest),
                 breaks=gap_profile(current),tick_quality=dict(verified=valid,incomplete=lost,blocks=blocks,waiting=pending))
        repairs=set()
        out["conflicts"],out["reviewed_flags"],out["pending_flags"]=_conflict_review(
            self.db,src,a.get("server_time",0),last,repairs)
        out["repair_minutes"]=sorted(repairs)
        self.recheck=False
        return out


def compare_indicators(values,point):
    """Recompute MT5 EMA(20), Wilder RSI(14), SMA of true range(14) on closed bars."""
    if len(values)<256:
        return {"state":"short","n":len(values)}
    ema=values[0][4]
    up=down=0
    tr=[]
    errors=[]
    for i,row in enumerate(values[1:],1):
        prev=values[i-1][4]
        move=row[4]-prev
        ema+=(row[4]-ema)*2/21
        up=(up*13+max(move,0))/14
        down=(down*13+max(-move,0))/14
        tr.append(max(row[2],prev)-min(row[3],prev))
        if i>=max(200,len(values)-48):
            r=100*up/(up+down) if up+down else 50
            errors.append((abs(r-row[7]),abs(ema-row[8]),abs(sum(tr[-14:])/14-row[9])))
    tol=max(point*.01,1e-7)
    delta=[max(x) for x in zip(*errors)]
    ok=delta[0]<.001 and max(delta[1:])<tol
    return {"state":"ok" if ok else "mismatch","n":len(errors),
            "max_error":[round(d,8) for d in delta]}
