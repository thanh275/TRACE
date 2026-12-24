"""Local MT5 mailbox. Only structured operations from an owner-approved session may be written."""
import json
import re
from collections import defaultdict
from .safeio import atomic, read_bytes, canonical, digest
from .market import FrameError, Bridge, natural, number, VERSION, require, decode, key_for
from .safety import Denied, insist, matches, identity, valid_caps
from .journal import fresh_id, now
from . import ledger, sizing

GUARD_FIELDS=("kind version utc account symbol session enabled history flat lock peak day_base decision result "
              "order position ready paused foreign cash_changed last_deal_utc closing ack retcode boot pending "
              "liquidate beat drawdown proof continuous_since day_key protection").split()
FLAG_KEYS="enabled history flat ready paused foreign cash_changed closing pending liquidate drawdown".split()
STATES={"-","prepared","accepted","partial","partial_final","filled","rejected","unknown"}
LOCKS={"ok","gap","foreign","drawdown","storage","cash","emergency","sl","ambiguous","day"}


REJECTIONS={
    "expired":"Ý định hết hạn trước khi được EA xử lý",
    "storage":"Không xác minh được nhật ký EA",
    "day":"Đã đổi ngày máy chủ",
    "hours":"Không đủ thời gian trước khi phiên đóng",
    "quote":"Thiếu báo giá",
    "stale":"Báo giá MT5 quá cũ",
    "lots":"Lot ngoài bước khối lượng của sàn",
    "scope":"Quyền tính lot khác phiên",
    "budget":"Ngân sách vượt mức được phép",
    "account":"Sai điều kiện tài khoản học hoặc lô tối thiểu",
    "geometry":"TP/SL sai bước giá hoặc quá gần",
    "rr":"Giá mới không đáp ứng RR hoặc hướng TP/SL",
    "fill":"Không có cách khớp lệnh phù hợp",
    "price":"Giá dự kiến không hợp lệ",
    "spread":"Spread tăng sau khi tính lot",
    "drift":"Chênh giá vượt giới hạn",
    "profit":"MT5 không tính được rủi ro tới SL",
    "margin_calc":"MT5 không tính được ký quỹ",
    "margin":"Thiếu ký quỹ",
    "risk":"Vượt giới hạn rủi ro",
    "adverse":"Rủi ro sau trượt giá vượt ngân sách AI",
    "stress_calc":"MT5 không tính được rủi ro sau trượt giá",
    "check":"MT5 từ chối khi kiểm tra trước khi gửi",
    "check_margin":"Không còn ký quỹ sau kiểm tra",
    "unsafe":"EA không còn đủ điều kiện mở mới",
    "run":"Đã mất quyền chạy hoặc chiến lược đã đổi",
    "changed":"Báo giá đổi sau kiểm tra cuối",
    "broker":"MT5 từ chối khi gửi lệnh",
}


ADAPTIVE_REVISIONS=("23.16","23.17","23.18","23.21")


def response_details(g,plan):
    info=dict(order=g["order"],position=g["position"],code=g["retcode"])
    if g["result"]=="rejected":
        key=g.get("rejection")
        info.update(gate=key,reason=REJECTIONS.get(key,"EA chưa ghi rõ bước từ chối"))
    if g.get("revision") in ADAPTIVE_REVISIONS:
        for k in ("ea_ms","send_ms"):
            if k in g:
                info[k]=g[k]
    if g.get("checked_price"):
        change=round((g["checked_price"]-plan["price"])*plan["side"],8)
        info.update(checked_price=g["checked_price"],drift=abs(change),signed_drift=change)
    return info


class FillConflict(FrameError):
    """A previously recorded fill no longer agrees with a complete history frame."""


class BeforeDelivery(Denied):
    """Preflight stopped before this process attempted a mailbox write."""


def token(value,n,blank=False):
    return bool(isinstance(value,str) and ((blank and value=="-") or re.fullmatch("[0-9a-f]{%d}"%n,value)))


def write_line(path,fields):
    row=[(format(v,".8f") if type(v)==float else str(v)) for v in fields]
    insist(all(re.fullmatch(r"[a-zA-Z0-9_.-]{1,80}",s) for s in row),"Giá trị không nằm trong hợp đồng với EA.")
    atomic(path,"\t".join(row)+"\r\n",durable=path.name!="run.tsv")


def bind(a,d):
    insist(d["enabled"] and d["source"]==key_for(a) and a["environment"]=="demo" and a["currency"]=="USD" and
           token(d["session"],32) and d["proof"]["owner"] and valid_caps(d["caps"]),"Chưa được gửi yêu cầu.")
    return [VERSION,a["account"],a["symbol"],d["session"]]


class Terminal(Bridge):
    def read_guard(self,a):
        h,rows=decode(self.frame("guard"),"guard")
        details={}
        if len(h)==len(GUARD_FIELDS)+6 and h[-6] in ADAPTIVE_REVISIONS:
            details["ping_us"]=natural(h[-3])
            for k,v in zip(("ea_ms","send_ms"),h[-2:]):
                if v!="-1":
                    details[k]=natural(v)
            h=h[:-3]
        if len(h)==len(GUARD_FIELDS)+3 and h[-3] in (ADAPTIVE_REVISIONS if details else ("23.14",)):
            details.update(revision=h[-3],rejection=h[-2],checked_price=number(h[-1]))
            require((h[-2]=="-" or h[-2] in REJECTIONS) and details["checked_price"]>=0)
            h=h[:-3]
        if len(h)==len(GUARD_FIELDS)-1:
            h.append("legacy")
        require(len(h)==len(GUARD_FIELDS))
        g=dict(zip(GUARD_FIELDS,h),**details)
        require(g["lock"] in LOCKS and g["result"] in STATES and token(g["session"],32,True)
                and token(g["decision"],20,True) and token(g["ack"],32,True))
        require((g["session"]=="-" and g["proof"]=="-") or (g["session"]!="-" and token(g["proof"],64)))
        for k in FLAG_KEYS+["utc","order","position","last_deal_utc","retcode","boot","beat","continuous_since","day_key"]:
            g[k]=natural(g[k])
        require(all(g[k]<=1 for k in FLAG_KEYS))
        for k in ("peak","day_base"):
            g[k]=number(g[k])
        g.update(owned=[],orders=[],unique=True,connected=bool(g["ready"]))
        for r in rows:
            require(len(r)==2 and r[0] in ("owned","ownedorder"))
            g["owned" if r[0]=="owned" else "orders"].append(natural(r[1]))
        require(a["account"]==g["account"] and a["symbol"]==g["symbol"] and
                -1<=a["observed"]-g["utc"]<=3,"EA chưa xác nhận đúng thời điểm hoặc tài khoản.")
        g["learning_capable"]=g["protection"] in ("brackets-v3","learn-v1",sizing.PROTOCOL)
        g["learning"]=g["protection"] in ("learn-v1",sizing.PROTOCOL)
        if not g["learning_capable"] and g["protection"]!="brackets-v2":
            # Continue seeing active positions and allow emergency reductions only.
            g["ready"]=0
        if g["drawdown"]:
            g["lock"]="drawdown"
        return g

    def entry_quote(self,a,g,p,stamp,drift):
        """The newer tick is scoped to sizing only. Never revive a stale Reader snapshot."""
        if g.get("revision") not in ("23.14",*ADAPTIVE_REVISIONS):
            return a
        try:
            h,rows=decode(read_bytes(self.folder/"entry_quote.tsv",512),"entry_quote")
            require(len(h)==10 and not rows)
            if h[2:5]!=[a["account"],a["symbol"],g["session"]] or natural(h[5])!=g["boot"]:
                return a
            utc,t=map(natural,h[6:8])
            if t<a["tick_ms"] or utc<a["utc"]:
                return a
            bid,ask=map(number,h[8:])
            require(0<bid<=ask and -1<=stamp-utc<=3 and a["fresh"])
            clock=a["server_time"]+utc-a["utc"]
            require(-2<=clock-t/1000<=4 and clock//86400==a["server_time"]//86400)
        except FileNotFoundError:
            return a
        except (ValueError,OSError) as exc:
            raise Denied("Chưa xác minh được báo giá nhanh từ EA.") from exc
        insist(max(abs(bid-p["bid"]),abs(ask-p["ask"]))<=drift+1e-8 and
               max(clock,t//1000)<p["signal"]+a["profile"]["minutes"]*60+60,
               "Giá mới ra ngoài phạm vi AI đã xét hoặc đã qua cửa sổ vào lệnh.")
        return dict(a,bid=bid,ask=ask,tick_ms=t,quote_age=round(clock-t/1000,3))

    def permit(self,a,d,g,ts):
        header=bind(a,d)
        insist(g["session"]==d["proof"]["previous"] and not d["proof"]["accepted"] and
               abs(a["equity"]-d["base"])<.005 and identity(a,g) and g["flat"] and g["history"] and g["enabled"] and g["ready"] and
               not d["locks"] and not d["pending"] and a["fresh"] and not a["positions"] and not a["orders"]
               and token(d["proof"]["version"],64),"Không thể xác nhận khởi đầu phiên Demo.")
        c=d["caps"]
        action="first" if g["session"]=="-" else "reopen"
        if d["proof"].get("mode"):
            from . import demo_learning
            insist(demo_learning.active(d) and demo_learning.allowed(a) and d["proof"]["lot"]==a["minimum"] and
                   g.get("learning_capable") and not g.get("learning") and action=="first",
                   "Cần TraceGuard hỗ trợ lô học trực tiếp trên Trial14.")
            action="learn"
        write_line(self.folder/"permit.tsv",header+[ts,d["base"],c["position"],c["total"],c["daily"],
              d["proof"]["slippage"],d["proof"]["cost"],d["proof"]["version"],g["session"],
              action])

    def beat(self,a,d,g,want_run,ts):
        header=bind(a,d)
        coherent=not (g.get("flat") and (g.get("owned") or g.get("orders") or g.get("closing") or g.get("pending")))
        run=want_run and coherent and not g.get("foreign") and d["proof"]["accepted"] and matches(d,a,g) and g["lock"]=="ok" and g["ready"] and g["history"] and g["enabled"] and \
            not d["locks"] and not d.get("settling") and not d["paused"] and not d["gap"] and a["fresh"] and token(d["strategy"],20) and \
            d["day"]==g["day_key"]==a["server_time"]//86400
        write_line(self.folder/"run.tsv",header+[ts,"run" if run else "pause",d["strategy"] or "-",d["epoch"]])

    def _check_order(self,a,d,plan,ts,limits=None):
        header=bind(a,d)
        insist(d["proof"]["accepted"] and not d["locks"] and not d.get("settling") and not d["paused"] and not d["gap"] and a["fresh"] and d["pending"]==plan and
               plan["created"]<=ts<plan["expires"]<=plan["created"]+3 and plan["session"]==d["session"] and
               plan["strategy"]==d["strategy"] and token(plan["id"],20),"Ý định đã cũ hoặc ngoài phạm vi.")
        dynamic=sizing.enabled(d,getattr(self,"size_scope",None))
        insist(dynamic==("sizing" in plan),"Đã đổi quyền tính lot.")
        if d["proof"].get("mode"):
            from . import demo_learning
            insist(demo_learning.active(d) and demo_learning.allowed(a)
                   and d["proof"]["lot"]==a["minimum"] and (dynamic or plan["volume"]==a["minimum"]),"Sai lô học Demo.")
            if "frames" in d["proof"]:
                from . import demo_frames
                insist(plan.get("profile")==a.get("profile") and
                       demo_frames.accepted(d,plan.get("profile"),plan["strategy"]),
                       "Khung hoặc cấu hình khác ý định đã duyệt.")
        guard=self.read_guard(a)
        insist(bool(guard.get("learning"))==bool(d["proof"].get("mode")),"Chế độ EA đã thay đổi.")
        insist(matches(d,a,guard) and guard["flat"] and guard["enabled"] and guard["history"]
               and guard["day_key"]==d["day"]==a["server_time"]//86400
               and guard["lock"]=="ok" and not guard["pending"] and not guard["paused"] and
               -1<=ts-guard["beat"]<=3,"EA chưa sẵn sàng.")
        if limits is not None:
            insist(dynamic and plan.get("profile") and guard.get("revision") in ADAPTIVE_REVISIONS and
                   0<=limits["adverse"]<=d["proof"]["slippage"]+1e-8 and
                   limits["favorable"]>=limits["adverse"] and abs(limits["spread"]-(a["ask"]-a["bid"]))<1e-8,
                   "Không còn khớp báo giá hoặc phiên EA.")
        if dynamic:
            choice=plan["sizing"]
            insist(guard["protection"]==sizing.PROTOCOL and isinstance(choice,dict)
                   and choice==sizing.calculate(a,d,plan["price"],plan["sl"],choice)
                   and choice["volume"]==plan["volume"] and plan["risk"]<=choice["budget"]+1e-8,
                   "Khối lượng hoặc ngân sách không còn hợp lệ.")
        return header

    def order(self,a,d,plan,ts,limits=None):
        try:
            header=self._check_order(a,d,plan,ts,limits)
        except (Denied,FrameError,FileNotFoundError) as exc:
            raise BeforeDelivery("Đã bỏ ý định trước khi gửi vì giá, quyền hoặc trạng thái EA thay đổi.") from exc
        marker=self.folder/("sent-"+d["session"]+".id")
        if marker.exists():
            prior=read_bytes(marker,256).decode().split()
            insist(len(prior)==2 and plan["created"]>int(prior[0]) and prior[1]!=plan["id"],"Đã ghi ý định, không gửi lại.")
        atomic(marker,str(plan["created"])+" "+plan["id"])
        write_line(self.folder/"intent.tsv",header+[plan[k] for k in
                   ("created","expires","strategy","id","side","volume","price","sl","tp")]+
                   ([plan["profile"]["minutes"],plan["profile"]["rr"] or 0] if plan.get("profile") else [])+
                   ([sizing.PROTOCOL,d["proof"]["version"],plan["sizing"]["budget"]] if "sizing" in plan else [])+
                   ([float(limits[k]) for k in ("adverse","favorable","spread")] if limits else []))

    def validate_management(self,a,d,g,decision,action,target,new_tp=None):
        header=bind(a,d)
        insist(action in ("tighten","reduce") and matches(d,a,g) and g["enabled"] and g["history"] and
               not g["pending"] and not g["closing"] and g["decision"]==decision["id"] and
               decision["session"]==d["session"] and a["fresh"] and not a["foreign"] and
               len(a["positions"])==1 and not a["orders"],"Vị thế không còn khớp quyết định gốc.")
        p=a["positions"][0]
        insist(p["id"] in g["owned"] and p["ours"] and p["gold"] and 0<p["volume"]<=decision["volume"]
               and p["sl"]>0 and p["tp"]>0 and decision["side"]==(1 if p["side"]==0 else -1),
               "Không có quyền điều chỉnh vị thế.")
        if action=="tighten":
            side=decision["side"]
            mark=a["bid"] if side==1 else a["ask"]
            take=p["tp"] if new_tp is None else new_tp
            distance=max(a["stops"],a["freeze"])*a["point"]
            insist(not d["locks"] and d["strategy"]==decision["strategy"] and
                   (target-p["sl"])*side>0 and (mark-target)*side>distance and take>0
                   and (take-mark)*side>distance and (take-p["entry"])*side>0
                   and ((take-p["tp"])*side<=0 or (target-p["entry"])*side>0)
                   and all(abs(x/a["tick_size"]-round(x/a["tick_size"]))<1e-6 for x in (target,take)),
                   "Không được nới cắt lỗ hoặc đổi quyền quản lý.")
        return header,p

    def manage(self,a,d,g,decision,action,target,ts,new_tp=None):
        header,p=self.validate_management(a,d,g,decision,action,target,new_tp)
        write_line(self.folder/"manage.tsv",header+[ts,ts+3,decision["id"],decision["strategy"],
            p["id"],p["ticket"],p["volume"],action,p["sl"],target,p["tp"]]+([new_tp] if new_tp is not None else []))

    def stop(self,a,d,action,ts,nonce=None):
        header=bind(a,d)
        insist(action in ("emergency","close"),"Sai thao tác bảo vệ.")
        rest=[0,0,0]
        if action=="close":
            g=self.read_guard(a)
            insist(matches(d,a,g) and len(a["positions"])==1 and not a["foreign"] and not a["orders"],
                   "Vị thế đã thay đổi hoặc chưa xác định.")
            p=a["positions"][0]
            insist(p["ours"] and p["gold"] and p["id"] in g["owned"] and not g["closing"],
                   "EA chưa xác nhận quyền trên vị thế.")
            rest=[p["ticket"],p["id"],p["volume"]]
        nonce=nonce if token(nonce,32) else fresh_id()
        write_line(self.folder/"halt.tsv",header+[ts,action,nonce,*rest])
        return nonce

    def ingest(self,j,a,g):
        packet=self.frame("deals")
        h,rows=decode(packet,"deals")
        require(len(h)==7 and h[2:5]==[a["account"],a["symbol"],g["session"]] and
                natural(h[6])<=natural(h[5]) and h[2]==g["account"] and g["symbol"]==a["symbol"])
        stamp,begin=natural(h[5]),natural(h[6])
        offset=a["server_time"]-a["utc"]
        require(-2<=a["server_time"]-stamp<=45 and g.get("last_deal_utc",0)<=stamp-offset+2,
                "Lịch sử khớp chưa cập nhật kịp. Đang chờ EA.")
        require(rows and len(rows[-1])==4 and rows[-1][0]=="cost")
        _,value,n,volume=rows.pop()
        rate=number(value)
        receipts=natural(n)
        require(rate>=0 and number(volume)>=0)
        observed=dict(roundtrip_per_lot=rate,receipts=receipts,total_lots=number(volume),at=natural(h[5]))
        added=0
        src=key_for(a)
        require(g["session"]!="-" or not rows,"Từ chối lịch sử cá nhân trước khi cấp quyền.")
        signature=(src,g["session"],digest(packet))
        if getattr(self,"_verified",None)==signature:
            return dict(added=0,observed=observed)
        seen=set()
        updated=set()
        protective=set()
        manual=set()
        with j.db:
            for r in rows:
                require(len(r) in (15,16) and r[0]=="deal" and token(r[-1],20,True))
                fill=dict(zip(("deal","order","position","time","entry","side","volume","price","profit",
                    "commission","fee","swap","reason","id"),
                    [*map(natural,r[1:7]),*map(number,r[7:13]),natural(r[13]),r[-1]]))
                if len(r)==16:
                    require(re.fullmatch("DEAL_REASON_[A-Z_]{2,24}",r[14]))
                    fill["origin"]=r[14]
                require(fill["entry"] in (0,1,2,3) and fill["side"] in (0,1) and
                        min(fill[k] for k in ("volume","price","deal","position"))>0)
                if fill["entry"] and (fill["reason"] in MANUAL_REASONS or fill.get("origin") in MANUAL_REASONS.values()):
                    require(g.get("revision")=="23.21" and manual_exit(fill))
                    manual.add(fill["position"])
                if fill["order"]==0:
                    # A broker-side stop can carry a deal ticket but no order ticket.
                    require(fill["entry"]==1 and fill["id"]=="-" and
                            (fill["reason"],fill.get("origin")) in
                            ((4,"DEAL_REASON_SL"),(5,"DEAL_REASON_TP"),(6,"DEAL_REASON_SO")))
                    protective.add(fill["position"])
                require(begin*1000<=fill["time"]<(stamp+3)*1000)
                seen.add(str(fill["deal"]))
                fill["session"]=g["session"]
                old=j.db.execute("SELECT payload FROM fills WHERE src=? AND deal=?",(src,str(fill["deal"]))).fetchone()
                value=canonical(fill)
                if old:
                    if old[0]!=value:
                        raise FillConflict("Lịch sử khớp đã thay đổi. Cần đối chiếu.")
                    continue
                j.db.execute("INSERT INTO fills VALUES(?,?,?,?,?)",
                     (src,str(fill["deal"]),fill["id"],fill["time"],value))
                ledger.index_fill(j,src,fill)
                updated.add((g["session"],str(fill["position"])))
                added+=1
            for deal,payload in j.db.execute("SELECT deal,payload FROM fills WHERE src=? AND t>=?",(src,begin*1000)):
                if deal not in seen and json.loads(payload)["session"]==g["session"]:
                    raise FillConflict("Lịch sử mới thiếu lần khớp đã ghi. Cần đối chiếu.")
            if protective or manual:
                verify_protective_exits(j,src,g["session"],protective|manual,manual)
            ledger.fills_changed(j,src,updated)
        self._verified=signature
        return dict(added=added,observed=observed)


MANUAL_REASONS={0:"DEAL_REASON_CLIENT",1:"DEAL_REASON_MOBILE",2:"DEAL_REASON_WEB"}


def manual_exit(f):
    return (f["entry"]==1 and f["order"]>0 and f["id"]=="-" and
            f["reason"] in MANUAL_REASONS and MANUAL_REASONS[f["reason"]]==f.get("origin"))


def verify_protective_exits(j,src,session,positions,manual=()):
    """Check the whole position after indexing, even for reversed delivery order."""
    for position in positions:
        ids={r[0] for r in j.db.execute("""SELECT request FROM execution_map WHERE
            src=? AND session=? AND position=? AND request!='-' UNION SELECT id FROM outcomes
            WHERE src=? AND session=? AND position=? AND book='demo'""",
            (src,session,str(position),src,session,str(position)))}
        require(len(ids)==1)
        rows=demo_rows(j,src,limit=-1,ids=ids,audit=True)
        require(len(rows)==1 and rows[0]["session"]==session and rows[0]["position"]==position)
        row=rows[0]
        require(row["side"] in (-1,1) and row["status"] in ("closed","partial"))
        side=0 if row["side"]==1 else 1
        remaining=0
        for f in row["fills"]:
            if position in manual:
                require(f["session"]==session and f["position"]==position)
                if f["entry"]==0:
                    require(f.get("origin")=="DEAL_REASON_EXPERT" and f["reason"]==3)
                elif not manual_exit(f):
                    require(f.get("origin") in ("DEAL_REASON_SL","DEAL_REASON_TP","DEAL_REASON_SO","DEAL_REASON_EXPERT"))
            if f["entry"]==0:
                require(f["order"]>0 and f["side"]==side and f["id"] in ("-",row["id"]) and
                        (f["id"]==row["id"] or any(h.get("order")==f["order"] and
                         h.get("position")==position for h in row.get("history",[]))))
                remaining+=f["volume"]
            else:
                require(f["entry"]==1 and f["side"]!=side and f["volume"]<=remaining+1e-8)
                remaining-=f["volume"]
        if position in manual:
            require(any(manual_exit(f) for f in row["fills"]))
            j.db.execute("INSERT OR IGNORE INTO manual_exits VALUES(?,?,?)",(src,row["id"],row.get("paper")))


def final_response(j,a,g,plan):
    """A fill acknowledgement must have an independent match in the committed ledger."""
    if not g["history"] or g["pending"] or g["session"]!=plan["session"] or g["decision"]!=plan["id"] or \
       g["result"] not in ("rejected","filled","partial_final"):
        return False
    entries=[]
    for row, in j.db.execute("SELECT payload FROM fills WHERE src=? AND t>=?",
            (key_for(a),(plan["created"]+a["server_time"]-a["utc"]-4)*1000)):
        f=json.loads(row)
        if f["session"]!=plan["session"] or f["entry"]!=0:
            continue
        if f["id"]==plan["id"] or f["order"]==g["order"]:
            entries.append(f)
    if g["result"]=="rejected":
        return not entries
    if not entries or not all(f["order"]==g["order"] and f["position"]==g["position"] and
            f["side"]==(0 if plan["side"]==1 else 1) and f["id"] in ("-",plan["id"]) for f in entries):
        return False
    volume=sum(x["volume"] for x in entries)
    return abs(volume-plan["volume"])<1e-8 if g["result"]=="filled" else 0<volume<plan["volume"]-1e-8


def add_decision(j,a,decision):
    decision=dict(decision,offset=round((a["server_time"]-a["utc"])/60)*60)
    with j.db:
        j.db.execute("INSERT INTO signals VALUES(?,?,?,?,?,?,?)",(decision["id"],key_for(a),decision["created"],
                     decision["strategy"],"demo",decision["state"],canonical(decision)))
        ledger.refresh(j,key_for(a),{decision["id"]})


def interval(j,ident,**values):
    """Set each local duration once. Missing durations stay unknown after a restart."""
    row=j.db.execute("SELECT payload FROM signals WHERE id=? AND book='demo'",(ident,)).fetchone()
    if not row:
        return
    p=json.loads(row[0])
    times=p.setdefault("timing",{})
    changed=False
    for key,value in values.items():
        if key not in times and key in ("ai_ms","prepare_ms","write_ms","response_ms","confirmed_ms","quote_age_ms") and value>=0:
            times[key]=round(value,2)
            changed=True
    if changed:
        with j.db:
            j.db.execute("UPDATE signals SET payload=? WHERE id=?",(canonical(p),ident))


def update_decision(j,ident,state,details):
    row=j.db.execute("SELECT payload,src FROM signals WHERE id=? AND book='demo'",(ident,)).fetchone()
    if not row:
        return
    p=json.loads(row[0])
    if p["state"]==state and all((p.get("history") or [{}])[-1].get(k)==v for k,v in details.items()):
        return
    p["state"]=state
    p.setdefault("history",[]).append(dict(t=now(),state=state,**details))
    with j.db:
        j.db.execute("UPDATE signals SET status=?,payload=? WHERE id=?",(state,canonical(p),ident))
        ledger.refresh(j,row[1],{ident})


def management_record(j,ident,a,g,phase,target,ts,new_tp=None):
    row=j.db.execute("SELECT payload FROM signals WHERE id=? AND src=? AND book='demo'",(ident,key_for(a))).fetchone()
    if not row:
        return None
    record=json.loads(row[0])
    p=a["positions"][0]
    changes=record.setdefault("protection",[])
    if changes and changes[-1]["phase"]==phase and changes[-1]["target"]==target and changes[-1].get("target_tp")==new_tp:
        return None
    changes.append(dict(t=ts,phase=phase,target=target,observed=p["sl"],target_tp=new_tp,observed_tp=p.get("tp"),ticket=p["ticket"],volume=p["volume"]))
    with j.db:
        j.db.execute("UPDATE signals SET payload=? WHERE id=?",(canonical(record),ident))
    return record


def demo_rows(j,src,start=0,end=2**62,limit=300,ids=None,offset=0,*,audit=False):
    query="SELECT payload FROM signals WHERE src=? AND book='demo' AND t>=? AND t<?"
    if not audit:
        query+=" AND NOT EXISTS(SELECT 1 FROM manual_exits x WHERE x.src=signals.src AND x.id=signals.id)"
    params=[src,start,end]
    if ids is not None:
        if not ids:
            return []
        if len(ids)>400:
            batch=list(ids)
            rows=[r for i in range(0,len(batch),400)
                  for r in demo_rows(j,src,start,end,-1,batch[i:i+400],audit=audit)]
            rows.sort(key=lambda r:r["created"],reverse=True)
            return rows[offset:] if limit<0 else rows[offset:offset+limit]
        query+=" AND id IN ("+",".join("?" for _ in ids)+")"
        params.extend(ids)
    plans=j.db.execute(query+" ORDER BY t DESC,rowid DESC LIMIT ? OFFSET ?",(*params,limit,offset)).fetchall()
    items=[]
    for (raw,) in plans:
        d=json.loads(raw)
        if "reason" in d:
            d["rationale"]=d.pop("reason")
        candidates={int(pos) for pos, in j.db.execute(
             "SELECT position FROM execution_map WHERE src=? AND session=? AND request=?",
             (src,d["session"],d["id"]))}
        candidates.update(e["position"] for e in d.get("history",[]) if e.get("position"))
        pos=next(iter(candidates)) if len(candidates)==1 else None
        fills=[json.loads(payload) for payload, in j.db.execute("""SELECT f.payload FROM execution_map m
              JOIN fills f ON f.src=m.src AND f.deal=m.deal WHERE m.src=? AND m.session=? AND m.position=?
              ORDER BY f.t,length(f.deal),f.deal""",(src,d["session"],str(pos)))] if pos else []
        opens=[x for x in fills if x["entry"]==0]
        exits=[x for x in fills if x["entry"] in (1,3)]
        opened=sum(x["volume"] for x in opens)
        closed=sum(x["volume"] for x in exits)
        remaining=round(opened-closed,8)
        avg=sum(x["volume"]*x["price"] for x in opens)/opened if opened else None
        status=d["state"]
        if len(candidates)>1 or remaining<0 or opened>d["volume"]+1e-8 or any(x["entry"]==2 for x in fills):
            status="unknown"
        elif opened:
            status="closed" if remaining==0 else "partial" if exits or opened<d["volume"]-1e-8 else "open"
        totals={k:round(sum(f[k] for f in fills),6) if fills else None for k in ("profit","commission","fee","swap")}
        net=round(sum(totals.values()),6) if status=="closed" else None
        comparison=None
        if d.get("paper") and net is not None and not any(manual_exit(f) for f in exits):
            row=j.db.execute("SELECT payload FROM signals WHERE src=? AND id=? AND book='pair'",(src,d["paper"])).fetchone()
            if row:
                pair=json.loads(row[0])
                if pair["status"]=="closed" and pair["lot"]>0:
                    normalized={key:round(pair[key]["pnl"]*opened/pair["lot"],4) for key in ("A","B")}
                    difference=round(net-normalized["B"],4)
                    comparison=dict(normalized,net_delta=difference,measured_volume=round(opened,6),
                         note="Quy đổi tuyến tính theo khối lượng khớp, chỉ để đối chiếu.",
                         lesson="Kết quả thấp hơn sổ chủ động. Kiểm tra giá khớp, độ trễ và chi phí." if difference<-.005 else
                                "Kết quả cao hơn sổ chủ động. Kiểm tra độ lệch trước khi thay mô hình." if difference>.005 else
                                "Kết quả sát sổ chủ động ở độ chính xác một xu.")
        items.append(dict(**d,**totals,comparison=comparison,position=pos,status=status,net=net,fills=fills,filled=round(opened,8),
            remaining=remaining,actual=avg,slippage=round((avg-d["price"])*d["side"],8) if avg is not None else None,
            origin=exits[-1].get("origin") if exits else None,
            exit_price=sum(f["volume"]*f["price"] for f in exits)/closed if closed else None,
            reason=exits[-1]["reason"] if exits else None))
    return items
