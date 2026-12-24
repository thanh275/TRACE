"""Append-only USD calendar from a read-only MT5 service. All observation times are UTC.

MT5 schedules are broker times. Keep both clocks. Historical snapshots are strictly descriptive:
we do not backdate an actual, a forecast, a revision or knowledge of the event itself.
"""
import json
import re
from .market import VERSION, FrameError, decode, natural, require
from .safeio import EXCHANGE, atomic, canonical, digest, read_bytes

DAY=86400
AGE=75
PHASES={"before":"Trước tin","during":"Trong tin","after":"Sau tin","unknown":"Chưa chốt giờ"}
BOUNDARIES=((-3600,0,"before"),(0,300,"during"),(300,3600,"after"))
PROTOCOL=dict(age=AGE,phases=BOUNDARIES,calendar="USD-MT5-v2",overlap="abstain")


STATES={
    "idle":"TraceCalendar đang chờ yêu cầu mới từ TRACE.",
    "request":"TraceCalendar chưa đọc được yêu cầu trên Mac.",
    "identity":"Thông tin yêu cầu lịch chưa khớp tài khoản hoặc phiên bản.",
    "clock":"Giờ máy chủ MT5 và giờ UTC chưa khớp.",
    "reading":"TraceCalendar đang đọc lịch USD từ máy chủ.",
    "query":"Máy chủ MT5 chưa trả đủ lịch USD.",
    "event":"MT5 chưa trả đủ thông tin sự kiện.",
    "write":"MT5 chưa ghi được lịch vào thư mục chung.",
    "late":"MT5 trả lời quá muộn, đang thử lại từng ngày.",
    "empty":"MT5 trả lịch USD trống, cần xác minh lại.",
    "ready":"Đã nhận phản hồi từ TraceCalendar.",
}


def service_state(data,a,at):
    """Health is informational. Only parse() can supply calendar evidence."""
    head,rows=decode(data,"calendar_state")
    require(not rows and len(head)==7 and head[2]==a["account"])
    stamp,stage,code,count=natural(head[3]),head[4],natural(head[5]),natural(head[6])
    past=stage.startswith("past_")
    step=stage[5:] if past else stage
    require(-1<=at-stamp<=AGE and code<=2**31-1 and count<=4000 and step in STATES)
    require(not past or step in ("reading","event","write","query","late","ready"))
    require(not code or step in ("request","query","event","write"))
    text=STATES[step]
    if code==5401:
        text="MT5 quá thời gian chờ. TraceCalendar sẽ thử lại từng ngày."
    if code:
        text+=" Mã MT5 "+str(code)+"."
    return dict(stamp=stamp,step=step,past=past,count=count,code=code,message=text)


def install(j):
    j.db.executescript("""
        CREATE TABLE IF NOT EXISTS releases(src TEXT,uid TEXT,stamp INTEGER,seq INTEGER,scheduled INTEGER,
           offset INTEGER,important INTEGER,exact INTEGER,code TEXT,title TEXT,revision INTEGER,history INTEGER,
           signature TEXT,body TEXT,PRIMARY KEY(src,uid,seq)) WITHOUT ROWID;
        CREATE INDEX IF NOT EXISTS released ON releases(src,scheduled,stamp);
        CREATE INDEX IF NOT EXISTS learned_release ON releases(src,stamp);
        CREATE TABLE IF NOT EXISTS reactions(src TEXT,kind TEXT,uid TEXT,seq INTEGER,stamp INTEGER,
            through INTEGER,body TEXT,PRIMARY KEY(src,kind,uid,seq,through)) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS reaction_retry(src TEXT,kind TEXT,uid TEXT,seq INTEGER,deadline INTEGER,
            PRIMARY KEY(src,kind,uid,seq)) WITHOUT ROWID;
    """)


def field(s):
    if s in ("-","-9223372036854775808"):
        return None
    require(re.fullmatch(r"-?[0-9]{1,19}",s) and -(2**63)<int(s)<2**63)
    return int(s)/1_000_000


def parse(data,a,at,history=False):
    h,rows=decode(data,"calendar_past" if history else "calendar")
    require(len(h)==8 and h[2]==a["account"] and h[-1]=="USD" and len(rows)<=4000)
    stamp,first,end=map(natural,(h[3],h[5],h[6]))
    require(re.fullmatch("-?[0-9]{1,5}",h[4]))
    offset=int(h[4])
    require(-1<=at-stamp<=(180 if history else AGE) and abs(offset)<=14*3600 and offset%60==0 and
            abs(a["server_time"]-a["utc"]-offset)<=5)
    if history:
        require(end-first==14*DAY and end%DAY==0 and end<=stamp+offset)
    else:
        require(first==stamp+offset-DAY and end==stamp+offset+7*DAY and len(rows)>0)
    values=[]
    seen=set()
    for r in rows:
        require(len(r)==15)
        uid,event,t,period,rev,level,exact=map(natural,r[:7])
        unit,multiple=map(natural,r[-2:])
        require(uid>0 and uid not in seen and event>0 and first<=t<end and level<=3 and exact<=1 and
                rev<100000 and unit<=1000 and multiple<=1000 and 0<len(r[8])<=160 and len(r[7])<=160 and
                all(c.isprintable() for c in r[7]+r[8]))
        seen.add(uid)
        actual,forecast,previous,revised=map(field,r[9:13])
        require(not (actual is not None and t>stamp+offset+5 and exact))
        item=dict(uid=str(uid),event=str(event),server=t,offset=offset,scheduled=t-offset,revision=rev,
             level=level,exact=bool(exact),code=r[7],title=r[8],period=period,unit=unit,multiplier=multiple,
             actual=actual,forecast=forecast,previous=previous,revised=revised,history=history)
        values.append(item)
    return dict(first=first,end=end,stamp=stamp,offset=offset,values=values,history=history)


def record(j,src,packet,at):
    known=max(at,packet["stamp"])
    changes=0
    with j.db:
        for v in packet["values"]:
            old=j.db.execute("""SELECT seq,signature,stamp,history FROM releases WHERE src=? AND uid=?
                            ORDER BY seq DESC LIMIT 1""",(src,v["uid"])).fetchone()
            sig=digest(v)
            if old and (sig==old[1] or known<old[2] or (v["history"] and not old[3])):
                continue
            seq=old[0]+1 if old else 1
            j.db.execute("INSERT INTO releases VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
               (src,v["uid"],known,seq,v["scheduled"],v["offset"],v["level"],int(v["exact"]),
                v["code"],v["title"],v["revision"],int(v["history"]),sig,canonical(v)))
            changes+=1
    return changes


def phase(delta):
    for lo,hi,name in BOUNDARIES:
        if lo<=delta<hi:
            return name,lo,hi
    return None


def cluster_end(events,at):
    """Display only. Merge adjacent known calendar windows, never extend a decision."""
    end=None
    for t in sorted(v["scheduled"] for v in events if v["exact"] and not v["history"]
                    and v["level"]>=2 and v["known"]<=at):
        if t+BOUNDARIES[0][0]>(end or at):
            break
        if t+BOUNDARIES[-1][1]>at:
            end=t+BOUNDARIES[-1][1]
    return end


def live_context(events,at,protocol):
    matches=[]
    for v in events:
        if v["history"] or v["level"]<2 or v["known"]>at:
            continue
        window=phase(at-v["scheduled"])
        if not v["exact"] and (at+v["offset"])//DAY==v["server"]//DAY:
            window=("unknown",0,DAY)
        if window:
            matches.append((v,window))
    if not matches:
        return None
    v,(part,lo,hi)=max(matches,key=lambda x:x[0]["level"])
    start=v["scheduled"]+lo
    # The phase cannot begin before the program has observed this calendar entry.
    known=v["known"] if part=="unknown" else max(start,v["known"])
    reason=("Nhiều sự kiện USD cùng khoảng. Chưa tách được tác động." if len(matches)>1 else
            "Sự kiện chưa có giờ chính xác." if not v["exact"] else
            "Lịch hoặc kết quả đã sửa." if v["revision"] or v["changed"] else "")
    scope="USD/"+v["event"]+"/"+part
    return dict(id=digest(["MT5",v["uid"],part]),scope=scope,phase=part,scheduled=v["scheduled"],
                known=known,published=None,seen=v["known"],until=v["scheduled"]+hi,calendar=True,
                titles=[PHASES[w[0]]+" · "+x["title"] for x,w in matches[:4]],
                blocked=bool(reason),reason=reason,protocol=protocol)


class Calendar:
    def __init__(self,j,bridge,receipt):
        install(j)
        self.j=j
        self.bridge=bridge
        self.receipt=receipt
        self.reset("")

    def reset(self,src):
        self.src=src
        self.received=0
        self.timeout_at=None
        self.service=None
        self.backfill=False
        self.signature=None
        self.values=[]
        self.offset=None
        self.warning="Chờ dịch vụ TraceCalendar trong MT5."
        self.requested=0
        self.cursor=self.j.get("calendar_cursor:"+src)
        self.count=self.j.db.execute("SELECT count(*) FROM releases WHERE src=?",(src,)).fetchone()[0]

    def retrying_timeout(self,at):
        """A recent, observed transport timeout is distinct from a missing or mismatched service."""
        return bool(self.timeout_at and self.service and not self.service["past"] and
                    self.service["step"] in ("query","reading") and
                    0<=at-self.timeout_at<=AGE and -1<=at-self.service["stamp"]<=AGE and
                    self.warning and "5401" in self.warning)

    def blocker(self,at):
        if self.warning:
            return self.warning
        if not -1<=at-self.received<=AGE:
            return "Lịch USD đã cũ. Giữ khóa mở mới."
        return ""

    def status(self,at):
        items=sorted((x for x in self.values if x["scheduled"]>=at and x["level"]>=2),key=lambda x:x["scheduled"])
        health=self.service if self.service and -1<=at-self.service["stamp"]<=AGE else None
        return dict(warning=self.blocker(at),stamp=self.received,count=self.count,history=self.cursor,
                    service=health,backfill=self.backfill,window=len(self.values),
                    upcoming=[dict(title=x["title"],at=x["scheduled"],exact=x["exact"],level=x["level"]) for x in items[:4]])

    def load(self,packet,at):
        previous={x["uid"]:x for x in self.values}
        self.count+=record(self.j,self.src,packet,at)
        current=[]
        for v in packet["values"]:
            if v["level"]<2:
                continue
            known,seq=self.j.db.execute("""SELECT stamp,seq FROM releases WHERE src=? AND uid=?
                      ORDER BY seq DESC LIMIT 1""",(self.src,v["uid"])).fetchone()
            # A first actual release is normal. A changed schedule/forecast or a second actual is not.
            prev=self.j.db.execute("""SELECT scheduled,body FROM releases WHERE src=? AND uid=? AND seq<?
                                  AND history=0 ORDER BY seq DESC LIMIT 3""",(self.src,v["uid"],seq)).fetchall()
            changed=(len(prev)>1 or any(t!=v["scheduled"] or json.loads(raw)["actual"] is not None or
                       json.loads(raw)["forecast"]!=v["forecast"] for t,raw in prev))
            current.append(dict(v,known=known,changed=changed))
            previous.pop(v["uid"],None)
        if any(abs(v["scheduled"]-at)<3600 or (not v["exact"] and (at+v["offset"])//DAY==v["server"]//DAY)
               for v in previous.values()):
            self.warning="Lịch USD thiếu sự kiện đã biết. Chờ xác minh."
            return
        self.values=current
        self.received=packet["stamp"]
        self.offset=packet["offset"]
        self.timeout_at=None
        self.warning=""

    def sync(self,a,at,backfill):
        if self.src!=a["source"]:
            self.reset(a["source"])
        self.backfill=backfill
        self.service=None
        broker_day=a["server_time"]//DAY*DAY
        end=(self.cursor or broker_day) if backfill else 0
        if end and end<631152000+14*DAY:
            end=0
        try:
            if not self.requested or at-self.requested>=6:
                if self.bridge.folder==EXCHANGE:
                    path=EXCHANGE.parents[1]/"Services"/"TraceCalendar.ex5"
                    if not path.exists():
                        self.warning="Chờ dịch vụ TraceCalendar trong MT5."
                        return
                    if not self.receipt.get("calendar") or digest(read_bytes(path,8*1024**2))!=self.receipt["calendar"]:
                        self.warning="TraceCalendar khác bản đóng gói. Chưa dùng lịch."
                        return
                atomic(self.bridge.folder/"calendar.run","\t".join((VERSION,a["account"],str(at),str(end)))+"\r\n",durable=False)
                self.requested=at
            try:
                data=self.bridge.frame("calendar_state")
            except FileNotFoundError:
                if self.bridge.folder==EXCHANGE:
                    self.warning="Chưa thấy phản hồi. Trong MT5, kiểm tra hoặc khởi động lại riêng TraceCalendar."
                    return
            else:
                self.service=service_state(data,a,at)
                state=self.service
                if not state["past"] and state["step"]=="query" and state["code"]==5401:
                    self.timeout_at=state["stamp"]
                elif state["past"] or state["step"]!="reading":
                    self.timeout_at=None
                # MT5 overwrites the error almost immediately when retrying. A previous
                # successful frame cannot be presented as recovery after a failed request.
                if self.timeout_at and 0<=at-self.timeout_at<=AGE and state["step"]=="reading":
                    self.warning="Lịch USD quá thời gian chờ (MT5 5401). TraceCalendar đang thử lại."
                    return
                if not self.service["past"] and self.service["step"] not in ("ready","reading"):
                    self.warning=self.service["message"]
                    return
            data=self.bridge.frame("calendar")
            sig=digest(data)
            if sig!=self.signature or self.warning or abs(a["server_time"]-a["utc"]-(self.offset or 0))>5:
                live=parse(data,a,at)
                require(live["stamp"]>=self.received)
                self.load(live,at)
                self.signature=sig
        except FileNotFoundError:
            self.warning=(self.service["message"] if self.service and self.service["step"]=="reading" else
                          "Chưa nhận được lịch USD từ TraceCalendar.")
            return
        except (ValueError,OSError):
            self.warning="Chưa xác minh được lịch USD mới từ MT5."
            return
        if end and not self.blocker(at):
            try:
                past=parse(self.bridge.frame("calendar_past"),a,at,True)
                if past["end"]==end:
                    self.count+=record(self.j,self.src,past,at)
                    self.cursor=past["first"]
                    self.j.put("calendar_cursor:"+self.src,self.cursor)
            except (OSError,ValueError):
                pass  # Older pages cannot replace or invalidate current releases.

    def context(self,at,protocol):
        if self.blocker(at):
            return None
        return live_context(self.values,at,protocol)


def category(text):
    from .journal import normalize
    t=normalize(text)
    for key,pattern in (
        ("Lạm phát",r"\b(cpi|ppi|pce|inflation|consumer price|producer price|lam phat)\b"),
        ("Lao động",r"payroll|jobs?|unemployment|employment|jobless|that nghiep|viec lam"),
        ("Tiền tệ",r"\bfed\b|interest rate|monetary|central bank|\bfomc\b|lai suat"),
        ("Tăng trưởng",r"\bgdp\b|retail sales|\bpmi\b|manufacturing|gross domestic"),
        ("Địa chính trị",r"\bwar\b|conflict|sanction|military|ceasefire|security council|peace"),
        ("Vàng",r"\bgold\b|bullion|xauusd")):
        if re.search(pattern,t):
            return key
    return "Khác"


def pending(j,src,first,last,offset,web):
    """Only summarize post-event paths after the entire hour is behind the observation point."""
    if not first or not last or last-first<7200:
        return None
    lower,upper=first+3600-offset,last-3600-offset
    clock=last-offset
    row=j.db.execute("""SELECT uid,seq,stamp,body FROM releases r WHERE src=? AND scheduled BETWEEN ? AND ?
        AND important>=2 AND exact=1 AND NOT EXISTS
          (SELECT 1 FROM reactions s LEFT JOIN reaction_retry k USING(src,kind,uid,seq)
           WHERE s.src=r.src AND s.kind='calendar' AND s.uid=r.uid AND s.seq=r.seq
             AND (k.deadline IS NULL OR k.deadline>?))
        ORDER BY scheduled DESC,seq DESC LIMIT 1""",(src,lower,upper,clock)).fetchone()
    if row:
        uid,seq,known,raw=row
        v=json.loads(raw)
        forecast=None
        if not v["history"]:
            early=j.db.execute("""SELECT body FROM releases WHERE src=? AND uid=? AND stamp<? AND seq<=?
                        AND history=0 ORDER BY seq DESC LIMIT 1""",(src,uid,v["scheduled"],seq)).fetchone()
            if early:
                forecast=json.loads(early[0])["forecast"]
        delta=None if forecast is None or v["actual"] is None else round(v["actual"]-forecast,6)
        return dict(kind="calendar",uid=uid,seq=seq,title=v["title"],server=v["server"],at=v["scheduled"],
             category=category(v["code"]+" "+v["title"]),known=known,surprise=delta,history=v["history"],
             revision=v["revision"],unit=v["unit"],multiplier=v["multiplier"])
    if web:
        row=j.db.execute("""SELECT id,published,t,title,publisher FROM articles r WHERE published BETWEEN ? AND ?
          AND t>=published AND publisher IN ('Fed','ECB','Liên Hợp Quốc') AND NOT EXISTS
          (SELECT 1 FROM reactions s LEFT JOIN reaction_retry k USING(src,kind,uid,seq)
            WHERE s.src=? AND s.kind='article' AND s.uid=r.id AND (k.deadline IS NULL OR k.deadline>?))
          ORDER BY published DESC LIMIT 1""",(lower,upper,src,clock)).fetchone()
        if row:
            uid,pub,at,title,provider=row
            return dict(kind="article",uid=uid,seq=1,title=title,server=pub+offset,at=pub,category=category(title),
                 known=at,surprise=None,history=at>pub+900,publisher=provider)
    return None


def remember(j,src,r,at):
    key=src,r["kind"],r["uid"],r["seq"]
    with j.db:
        if not r["points"] or r["verified"]<r["expected"]:
            j.db.execute("INSERT OR REPLACE INTO reaction_retry VALUES(?,?,?,?,?)",(*key,at+21600))
        else:
            j.db.execute("DELETE FROM reaction_retry WHERE src=? AND kind=? AND uid=? AND seq=?",key)
        old=j.db.execute("SELECT body FROM reactions WHERE src=? AND kind=? AND uid=? AND seq=?",key).fetchone()
        if not old or r["verified"]>json.loads(old[0])["verified"]:
            j.db.execute("INSERT OR REPLACE INTO reactions VALUES(?,?,?,?,?,?,?)",
                (*key,at,r["at"]+3600,canonical(r)))


def memory(j,src,at,limit=5):
    return [json.loads(raw) for raw, in j.db.execute("""SELECT body FROM reactions WHERE src=? AND stamp<=?
        AND through<=? ORDER BY through DESC,seq DESC LIMIT ?""",(src,at,at,limit))]


def lesson(j,src,cutoff):
    parts=[]
    for item in memory(j,src,cutoff):
        delta=next((v["move"] for v in item["points"] if v["seconds"]==300 and not v["gaps"]),None)
        if delta is not None:
            parts.append(item["category"]+" sau 5 phút "+str(delta)+" USD/oz")
    return ("Phản ứng quan sát, không suy ra nguyên nhân. "+", ".join(parts)) if parts else ""
