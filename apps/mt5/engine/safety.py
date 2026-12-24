"""Independent, fail-closed Mac admission checks. The EA repeats all execution checks."""
from decimal import Decimal, ROUND_FLOOR
import math
import re
from .journal import fresh_id, now
from .market import key_for
from .safeio import digest
from .journal import Damaged

class Denied(ValueError):
    pass


def insist(condition,message):
    if not condition:
        raise Denied(message)


def amount(value,positive=True):
    return type(value) in (int,float) and math.isfinite(value) and (value>0 if positive else value>=0)


def risk_for(volume,entry,sl,unit,slippage,cost):
    return (abs(entry-sl)+slippage)*unit*volume+cost*volume


def choose_volume(budget,minimum,step,maximum,per_lot):
    if not all(amount(x) for x in (budget,minimum,step,maximum,per_lot)):
        return 0
    cap=min(Decimal(str(maximum)),Decimal(str(budget))/Decimal(str(per_lot)))
    base=Decimal(str(minimum))
    quantum=Decimal(str(step))
    if cap<base:
        return 0
    count=((cap-base)/quantum).to_integral_value(rounding=ROUND_FLOOR)
    return float(base+count*quantum)


def reference(a,d):
    """Confirmations bind to the account, operation epoch and the exact remaining positions."""
    return digest([key_for(a) if a else None,d.get("session"),d.get("epoch"),d.get("locks"),
        [[p["id"],p["ticket"],p["volume"],p["sl"],p["tp"]] for p in (a or {}).get("positions",[])],
        [[p["ticket"],p["volume"]] for p in (a or {}).get("orders",[])]])


def identity(a,g):
    return bool(a and g and a.get("environment")=="demo" and a["currency"]=="USD" and
                a["server"].lower().startswith("exness-") and a["symbol"].startswith("XAUUSD") and
                a["account"]==g.get("account") and a["symbol"]==g.get("symbol") and
                a["connected"] and g.get("connected") and g.get("unique") and
                -1<=a["observed"]-g.get("utc",0)<=3)


def matches(d,a,g):
    return bool(identity(a,g) and key_for(a)==d.get("source") and d.get("session")==g.get("session")
                and d.get("proof") and d["proof"]["version"]==g.get("proof"))


def valid_caps(caps):
    return isinstance(caps,dict) and all(amount(caps.get(k)) for k in ("position","total","daily")) and \
           caps["position"]<=caps["total"] and caps["position"]<=caps["daily"]


def trace_book(a,g):
    """Scope tickets only. Equity, balance, margin and risk limits stay account-wide."""
    from .demo_learning import allowed
    if not allowed(a) or a.get("margin_mode")!="hedging" or (g and g.get("revision") not in ("23.18","23.21")):
        return a
    # A missing Guard still blocks execution. Independent tickets are not evidence
    # of TRACE exposure during the interruption.
    g=g or {}
    ids={g.get("position"),*g.get("owned",[])}
    tickets={g.get("order"),*g.get("orders",[])}
    positions=[p for p in a["positions"] if p["ours"] or p["id"] in ids]
    orders=[o for o in a["orders"] if o["ours"] or o["ticket"] in tickets]
    return dict(a,positions=positions,orders=orders,
                outside_positions=len(a["positions"])-len(positions),
                outside_orders=len(a["orders"])-len(orders),
                foreign=any(not (p["ours"] and p["gold"]) for p in positions+orders))


def _closing(control,a,g):
    """The two MT5 producers commit separately. Never infer ownership from flatness.

    A tail from the Reader may be classified as settling only against the exact
    filled intent. It is never inserted into the Guard's list of owned tickets.
    """
    from .terminal import demo_rows,manual_exit
    d=control.data
    pending=d.get("settling")
    key=g.get("decision")
    if a["foreign"] or g.get("foreign"):
        control.lock("foreign")
        return False
    if pending and (key!=pending["decision"] or g.get("position")!=pending["position"]):
        control.lock("ambiguous")
        return False
    if (not key or key=="-" or g.get("result") not in ("filled","partial_final") or
            not g.get("position") or d["pending"] or g.get("pending") or g["owned"] or
            not (g.get("flat") or g.get("closing")) or g.get("orders") or a["orders"]):
        return False
    if not pending and not a["positions"] and key==d.get("settled"):
        return False
    rows=demo_rows(control.j,d["source"],ids=[key],audit=True)
    if not rows or rows[0]["session"]!=d["session"] or rows[0]["position"]!=g["position"]:
        if pending or d["exposure"] and not a["positions"]:
            control.lock("ambiguous")
        return False
    row=rows[0]
    side=0 if row["side"]==1 else 1
    opens=[v for v in row["fills"] if v["entry"]==0]
    if (not opens or row["state"]!=g["result"] or row["status"]=="unknown" or
            any(v["order"]!=g["order"] or v["side"]!=side or v["id"] not in ("-",key)
                for v in opens) or any(v["entry"]!=0 and (v["entry"]!=1 or v["side"]==side or
                (not manual_exit(v) and v.get("origin") not in ("DEAL_REASON_EXPERT","DEAL_REASON_TP","DEAL_REASON_SL","DEAL_REASON_SO")))
                for v in row["fills"])):
        control.lock("ambiguous")
        return False
    if a["positions"]:
        p=a["positions"][0]
        if (len(a["positions"])!=1 or not p["gold"] or not p["ours"] or p["side"]!=side or
                p["id"]!=g["position"] or not 0<p["volume"]<=row["filled"]+1e-8):
            return False
    if (not a["positions"] and g["flat"] and not g.get("closing") and a["fresh"]
            and row["status"]=="closed" and row["net"] is not None and not g.get("cash_changed")
            and (a.get("outside_positions") or abs(a["equity"]-a["balance"])<.005)
            and row["fills"][-1]["time"]//1000-row["offset"]==g.get("last_deal_utc")):
        d["settled"]=key
        if d.pop("settling",None):
            control.j.event("recovery","Đã đối chiếu vị thế TRACE vừa đóng với MT5.")
        return False
    if not pending:
        d["settling"]=dict(decision=key,position=g["position"],since=a["observed"])
    elif not 0<=a["observed"]-pending["since"]<=12:
        control.lock("ambiguous")
    return True


def gate(d,a,g,strategy):
    reasons=[]
    if not d["enabled"]:
        reasons.append("Chưa duyệt lần bật Demo.")
    if d["enabled"] and not d["proof"].get("accepted"):
        reasons.append("Chưa nhận xác nhận phiên và ba trần từ EA.")
    if a and a["server_time"]%86400+480*(a.get("profile") or {}).get("minutes",1)+3>=86400:
        reasons.append("Chưa đủ thời gian giữ vị thế trước khi sang ngày mới.")
    if d.get("settling"):
        reasons.append("Đang đối chiếu vị thế vừa đóng với MT5.")
    if d["paused"]:
        reasons.append("Chủ dự án tạm dừng mở mới.")
    if d["gap"] or d["locks"]:
        reasons.append("Đang khóa mở mới.")
    if d["enabled"] and a and g and not (g.get("day_key")==d["day"]==a["server_time"]//86400):
        reasons.append("Chờ EA xác nhận ngày giao dịch theo giờ máy chủ.")
    if d["pending"]:
        reasons.append("Có yêu cầu chưa đối chiếu xong.")
    if d["enabled"] and bool((d["proof"] or {}).get("mode"))!=bool((g or {}).get("learning")):
        reasons.append("Chế độ học Demo không khớp với EA.")
    if not valid_caps(d["caps"]):
        reasons.append("Chưa có đủ ba trần.")
    if not strategy or strategy!=d.get("strategy"):
        reasons.append("Chiến lược chưa đủ bằng chứng.")
    if not matches(d,a,g) or not g.get("ready") or not g.get("enabled") or not g.get("history") or \
       g.get("lock")!="ok" or not g.get("flat") or g.get("pending") or g.get("closing") or \
       g.get("owned") or g.get("orders") or g.get("foreign") or g.get("cash_changed") or g.get("liquidate"):
        reasons.append("Chưa đối chiếu đầy đủ với EA.")
    if not g or not a or not -1<=a["observed"]-g.get("beat",0)<=3:
        reasons.append("Thiếu xác nhận của EA đúng phiên.")
    elif g.get("paused",True) and not d["paused"]:
        reasons.append("EA đã kết nối, đang tạm ngừng mở mới.")
    if not a or not a["fresh"] or not all(a[k] for k in ("terminal_trade","can_trade","can_ea")) or \
       a["trade_mode"]!=4 or a["order_mode"] & 49 != 49:
        reasons.append("Thiếu giá mới, quyền giao dịch hoặc cắt lỗ máy chủ.")
    if a and (a["foreign"] or a["positions"] or a["orders"]):
        reasons.append("Còn vị thế hoặc lệnh cần đối chiếu với TRACE.")
    return reasons


def guard_actions(d,a,g,*,emergency=False):
    """Mirror expected protective actions for simulation and comparison with EA acknowledgements."""
    if not matches(d,a,g) or not g["enabled"] or not d["enabled"] or \
       not all(a[k] for k in ("terminal_trade","can_trade","can_ea")):
        return []
    out=[]
    force=emergency or bool(set(d["locks"]) & {"emergency","drawdown"})
    for o in a["orders"]:
        if o["ours"] and o["gold"] and o["ticket"] in g.get("orders",[]):
            out.append({"action":"cancel","ticket":o["ticket"]})
    for p in a["positions"]:
        if p["ours"] and p["gold"] and p["id"] in g.get("owned",[]) and (force or p["sl"]<=0 or p.get("tp",0)<=0):
            out.append(dict(action="close",ticket=p["ticket"],id=p["id"],volume=p["volume"]))
    return out


def verified_protection(a,g):
    return bool(identity(a,g) and g.get("ready") and g["enabled"] and g.get("history") and
                not g.get("flat") and not g.get("pending") and not g.get("closing") and
                not g.get("liquidate") and g.get("lock") in ("ok","day") and not g.get("foreign") and
                a["terminal_trade"] and a["can_trade"] and a["can_ea"] and not a["foreign"] and not a["orders"] and
                len(a["positions"])==1 and len(g["owned"])==1 and
                all(p["ours"] and p["gold"] and p["id"] in g["owned"] and p["sl"]>0 and p.get("tp",0)>0 for p in a["positions"]))


def protection_warning(d,a,g):
    """Describe unresolved reductions using the current account, never a previous quote or session."""
    if not d["enabled"]:
        return ""
    if not matches(d,a,g):
        if d["exposure"] or d["pending"] or (d.get("gap") or {}).get("exposure"):
            return "Mất xác nhận từ EA khi có rủi ro. Kiểm tra trực tiếp trong MT5. Chưa xác minh đóng hết."
        return ""
    if g.get("flat") and g.get("history") and not a["positions"] and not a["orders"] and not d["pending"]:
        return ""
    if not (g.get("closing") or g.get("liquidate") or "sl" in d["locks"] or "drawdown" in d["locks"]
            or "emergency" in d["locks"] or any((p["sl"]<=0 or p.get("tp",0)<=0) and p["ours"] and p["gold"] for p in a["positions"])):
        return ""
    code=g.get("retcode",0)
    if not (g["enabled"] and a["can_trade"] and a["can_ea"] and a["terminal_trade"]):
        return "EA chưa có quyền đóng. Cần kiểm tra trực tiếp trong MT5. Chưa xác minh đóng hết."
    if g.get("closing") and code not in (10008,10009,10010):
        latest=(" Phản hồi MT5 gần nhất "+str(code)+".") if code else ""
        return ("Chưa xác nhận yêu cầu đóng."+latest+" Cần kiểm tra trong MT5. TRACE không gửi lại khi chưa rõ.")
    if g.get("closing") and code==10010:
        return "Yêu cầu mới khớp một phần. Đang đối chiếu khối lượng còn lại trong MT5."
    return "Đang đối chiếu với MT5. Chưa xác minh đóng hết."


def exit_options(a,g):
    if not a or not a["connected"]:
        return ["unverified_quit"]
    if not a["positions"] and not a["orders"] and (not g or g.get("flat")):
        return ["quit"]
    owned=identity(a,g) and not a["foreign"] and all(p["id"] in g["owned"] for p in a["positions"])
    choices=[]
    if owned and g["enabled"]:
        choices+=["background"]
        if (not a["orders"] and len(a["positions"])==1 and a["terminal_trade"] and a["can_trade"] and a["can_ea"]
            and not g.get("closing") and not g.get("liquidate")):
            choices.append("close")
        if verified_protection(a,g):
            choices.append("protected_quit")
    return choices


def registry_choice(entries,ts):
    for p in entries:
        if p["ok"] and p["compatible"] and p["until"]>ts and not p["declined"]:
            return p["id"]
    return None


class Confirmations:
    def __init__(self):
        self.pending=None

    def issue(self,action,scope,params,ts=None):
        self.pending=dict(action=action,scope=scope,params=params,nonce=fresh_id(),expires=(ts or now())+45)
        return self.pending.copy()

    def consume(self,nonce,scope,ts=None):
        q,self.pending=self.pending,None
        t=ts or now()
        insist(q and nonce==q["nonce"] and q["scope"]==scope and q["expires"]-45<=t<q["expires"],
               "Xác nhận đã dùng, hết hạn hoặc phạm vi đã đổi.")
        return q


def initial():
    return dict(enabled=False,paused=False,source=None,session=None,caps=None,base=None,epoch=0,day=None,
                peak=0.,lifetime_peak=0.,day_base=None,locks=[],exposure=False,gap=None,pending=None,
                proof=None,strategy=None,last_observed=0,balance=None)


class Safety:
    def __init__(self,journal):
        self.j=journal
        self.broken=False
        try:
            self.data=journal.control() or initial()
            if not initial().keys()<=self.data.keys():
                raise Damaged("Sai phiên bản khóa.")
        except (Damaged,OSError,TypeError):
            self.broken=True
            self.data=initial()
            self.data["locks"]=["storage"]

    def persist(self):
        if self.broken:
            raise Damaged("Thiếu bằng chứng khóa.")
        try:
            self.j.save_control(self.data)
        except Exception:
            self.broken=True
            self.data["enabled"]=False
            self.data["locks"]=sorted(set(self.data["locks"]+["storage"]))
            raise

    def lock(self,key):
        if key not in self.data["locks"]:
            self.data["locks"].append(key)
            self.data["epoch"]+=1

    def activate(self,a,g,caps,proof,base):
        d=self.data
        insist(not self.broken and identity(a,g) and a["fresh"] and g["history"] and g["flat"] and
               not a["positions"] and not a["orders"] and not d["pending"],"Chưa đối chiếu sạch tài khoản.")
        insist(g["enabled"] and g["ready"] and not a["foreign"],"EA chưa sẵn sàng.")
        insist(matches(d,a,g) if d.get("session") else g["session"]=="-" and g.get("lock")=="ok",
               "EA đang giữ phiên hoặc giới hạn khác.")
        insist(not d["source"] or d["source"]==key_for(a),"Tài khoản khác phiên đã xác nhận.")
        insist(proof.get("owner") is True and proof.get("protected") is True and
               proof.get("source")==key_for(a) and proof.get("strategy") and proof.get("version")
               and amount(proof.get("slippage")) and amount(proof.get("cost"),False),
               "Thiếu bằng chứng hoặc xác nhận của chủ dự án.")
        insist(valid_caps(caps) and amount(base) and abs(a["equity"]-base)<.005 and
               max(caps[k] for k in ("position","total","daily"))<=base,"Sai mốc vốn hoặc giới hạn rủi ro.")
        if d["session"] or d["locks"]:
            insist(proof.get("reopen") and proof.get("investigation") and proof.get("recovery"),
                   "Cần hồ sơ điều tra, thử phục hồi và duyệt phiên mới.")
            if d["session"]:
                self.j.put("capital:"+d["session"],d)
        self.data=dict(initial(),session=fresh_id(),source=key_for(a),caps={k:caps[k] for k in ("position","total","daily")},
                       epoch=d["epoch"]+1,base=base,peak=base,lifetime_peak=max(base,d["lifetime_peak"]),
                       day=a["server_time"]//86400,day_base=base,balance=a["balance"],enabled=True,
                       proof=dict(proof,previous=g["session"],accepted=False,permitted=a["observed"]),
                       strategy=proof["strategy"],last_observed=a["observed"],paused=d["paused"])
        self.persist()
        self.j.event("session","Đã lưu phê duyệt phiên vốn mới.",dict(base=base,caps=self.data["caps"]))

    def pause(self,value):
        self.data["paused"]=bool(value)
        self.data["epoch"]+=1
        self.persist()

    def halt(self):
        self.lock("emergency")
        self.persist()

    def disconnect(self):
        d=self.data
        if d["enabled"] and d["gap"] is None:
            d["gap"]=dict(start=d["last_observed"],exposure=bool(d["exposure"] or d["pending"]))
            self.persist()

    def _partial(self,a,g):
        """A current account value is still evidence even if the EA or its history is late."""
        self.disconnect()
        d=self.data
        if not a or not a.get("connected") or a["environment"]!="demo" or a["currency"]!="USD" or \
           key_for(a)!=d["source"] or not -1<=a["observed"]-a["utc"]<=4:
            return
        gap=d["gap"]
        d["exposure"]=bool(a["positions"] or a["orders"] or d["pending"] or d["exposure"])
        gap["exposure"]=bool(gap["exposure"] or d["exposure"])
        if a["foreign"]:
            self.lock("foreign")
        if any(p["ours"] and p["gold"] and (p["sl"]<=0 or p.get("tp",0)<=0) for p in a["positions"]):
            self.lock("sl")
        if g and g.get("lock") in ("drawdown","gap","sl","foreign","emergency","cash","storage","ambiguous","day"):
            self.lock(g["lock"])
        if g and g.get("cash_changed"):
            self.lock("cash")
        # Hold observations separately until transfers can be ruled out. Do not treat a
        # later high as if it preceded an earlier low during the same interruption.
        if "cash" not in d["locks"]:
            eq=a["equity"]
            gap["high"]=max(gap.get("high",d["peak"]),eq,(g or {}).get("peak",0))
            gap["threshold"]=gap.get("threshold",False) or round(100*eq)*10<=round(100*gap["high"])*7
            if d["balance"]!=a["balance"]:
                gap["changed"]=True
            if not gap.get("changed"):
                d["peak"]=gap["high"]
                d["lifetime_peak"]=max(d["lifetime_peak"],d["peak"])
                if gap["threshold"]:
                    self.lock("drawdown")
                if d["day_base"]-eq>=d["caps"]["daily"]-.000001:
                    self.lock("day")
        self.persist()

    def observe(self,a,g):
        d=self.data
        if not d["enabled"]:
            return
        if not matches(d,a,g):
            self._partial(a,None)
            return
        if not g["history"]:
            self._partial(a,g)
            return
        if not d["proof"].get("accepted"):
            if not g["history"] or not g["ready"] or not g.get("enabled"):
                return
            d["proof"]["accepted"]=True
            self.j.event("session","EA đã xác nhận đúng phiên vốn và giới hạn đã duyệt.")
        if a["observed"]-d["last_observed"]>6 and not d["gap"]:
            self.disconnect()
        exposure=bool(a["orders"] or a["positions"] or d["pending"])
        if d["gap"]:
            if not g.get("cash_changed") and "cash" not in d["locks"]:
                d["peak"]=max(d["peak"],d["gap"].get("high",0))
                if d["gap"].get("threshold"):
                    self.lock("drawdown")
            uncertain=d["gap"]["exposure"] or exposure or d["gap"].get("changed") or not g.get("flat") or \
                      g.get("last_deal_utc",0)>=d["gap"]["start"] or d["balance"]!=a["balance"]
            continuous=bool(0<g.get("boot",0)<=g.get("continuous_since",0)<=d["gap"]["start"] and
               g.get("ready") and g.get("enabled") and g["lock"]=="ok" and not g.get("pending") and
               not d["pending"] and not g.get("foreign") and not g.get("cash_changed") and
               g.get("peak",0)>=d["peak"] and not a["foreign"] and not a["orders"] and
               all(p["id"] in g["owned"] and p["sl"]>0 and p.get("tp",0)>0 for p in a["positions"]))
            if uncertain and not continuous:
                self.lock("gap")
            d["last_gap"]=dict(**d["gap"],end=a["observed"],uncertain=bool(uncertain and not continuous),continuous=continuous)
            self.j.event("recovery","Đã đối chiếu sau gián đoạn.",d["last_gap"])
            d["gap"]=None
        arriving=bool(d["pending"] and g.get("pending") and g.get("decision")==d["pending"]["id"] and
                      len(a["positions"])==1 and a["positions"][0]["ours"] and a["positions"][0]["gold"])
        settling=_closing(self,a,g)
        if a["foreign"] or not (arriving or settling) and any(p["id"] not in g["owned"] for p in a["positions"]):
            self.lock("foreign")
        if any(p["ours"] and p["gold"] and (p["sl"]<=0 or p.get("tp",0)<=0) for p in a["positions"]):
            self.lock("sl")
        if g.get("lock") in ("drawdown","gap","sl","foreign","emergency","cash","storage","ambiguous","day"):
            self.lock(g["lock"])
        if g.get("cash_changed"):
            self.lock("cash")
        if "cash" not in d["locks"]:
            eq=a["equity"]
            d["peak"]=max(d["peak"],eq,g.get("peak",0))
            d["lifetime_peak"]=max(d["peak"],d["lifetime_peak"])
            if round(100*eq)*10<=round(100*d["peak"])*7:
                self.lock("drawdown")
            day=a["server_time"]//86400
            if day>d["day"] and g["history"] and g.get("day_key")==day and g.get("day_base",0)>0:
                d["day"]=day
                d["day_base"]=g["day_base"]
                if "day" in d["locks"] and g["lock"]!="day":
                    d["locks"].remove("day")
            elif day!=d["day"]:
                self.lock("day")
            if d["day_base"]-eq>=d["caps"]["daily"]-.000001:
                self.lock("day")
        d["balance"]=a["balance"]
        d["exposure"]=exposure
        # Guard persists its own peak independently. Avoid a disk sync for every quote.
        if a["observed"]-d["last_observed"]>=3:
            d["last_observed"]=a["observed"]
        self.persist()

    def plan(self,a,g,strategy,side,sl,tp,ts,order_type="market",allocation=None):
        """Price and size only. A preview never creates an intent or a permit."""
        d=self.data
        insist(not self.broken and not gate(d,a,g,strategy),"Chưa đáp ứng điều kiện mở Demo.")
        insist(order_type=="market" and side in (-1,1) and abs(ts-a["utc"])<=3,"Chỉ chấp nhận ý định tức thời đang giám sát.")
        entry=a["ask" if side>0 else "bid"]
        mark=a["bid" if side>0 else "ask"]
        distance=max(a["freeze"],a["stops"])*a["point"]
        insist(amount(sl) and amount(tp) and side*(tp-entry)>0 and side*(entry-sl)>0 and side*(mark-sl)>distance and side*(tp-mark)>distance and
               all(abs(v/a["tick_size"]-round(v/a["tick_size"]))<1e-6 for v in [sl,tp]),"Bảo vệ không hợp lệ.")
        proof=d["proof"]
        prefs=a.get("profile")
        if prefs and prefs.get("rr"):
            insist((tp-entry)*side+1e-8>=prefs["rr"]*(entry-sl)*side,
                   "Giá đã đổi khiến RR ban đầu thấp hơn cài đặt.")
        unit=a["tick_value"]/a["tick_size"]
        each=risk_for(1,entry,sl,unit,proof["slippage"],proof["cost"])
        room=d["caps"]["daily"]-max(0,d["day_base"]-a["equity"])
        reserve=(d["pending"] or {}).get("risk",0)
        budget=min(d["caps"]["position"],d["caps"]["total"]-reserve,room,a["equity"]-.7*d["peak"])
        from . import sizing
        dynamic=sizing.enabled(d,getattr(self,"size_scope",None))
        insist(dynamic==bool(allocation),"Thiếu hoặc sai quyền tính lot.")
        if proof.get("mode"):
            from . import demo_learning
            insist(demo_learning.active(d) and demo_learning.allowed(a) and proof.get("lot")==a["minimum"],
                   "Tài khoản hoặc lô học Demo đã đổi.")
            if "frames" in proof:
                from . import demo_frames
                insist(demo_frames.accepted(d,prefs,strategy),"Khung và bảo vệ chưa được duyệt.")
                limits=prefs["limits"]
                if limits:
                    budget=min(budget,limits["position"],limits["total"]-reserve,
                               limits["daily"]-max(0,d["day_base"]-a["equity"]))
            if dynamic:
                insist(g.get("protection")==sizing.PROTOCOL and isinstance(allocation,dict),"Cần TraceGuard 23.11 và phân bổ AI.")
                choice=sizing.calculate(a,d,entry,sl,allocation)
                volume=choice["volume"]
                each=choice["per_lot"]
            else:
                volume=a["minimum"]
        else:
            volume=choose_volume(budget,a["minimum"],a["step"],a["maximum"],each)
        insist(volume and volume*each<=budget+1e-8,"Khối lượng tối thiểu vượt ngân sách.")
        insist(a["free"]>volume*a["contract"]*entry/a["leverage"],"Không đủ ký quỹ ước tính.")
        record=dict(id=fresh_id()[:20],session=d["session"],strategy=strategy,side=side,volume=volume,
                    price=entry,sl=sl,tp=tp,created=ts,expires=ts+3,risk=volume*each,state="prepared")
        if dynamic:
            record["sizing"]=choice
        if prefs:
            record["profile"]=dict(prefs)
        return record

    def intention(self,a,g,strategy,side,sl,tp,ts,order_type="market",allocation=None):
        record=self.plan(a,g,strategy,side,sl,tp,ts,order_type,allocation)
        self.data["pending"]=record
        self.persist()
        return record.copy()

    def response(self,ident,state,reconciled=False):
        p=self.data["pending"]
        if not p or p["id"]!=ident:
            return
        if reconciled and state in ("rejected","filled","closed","cancelled"):
            self.data["pending"]=None
        elif p["state"]!="partial":
            p["state"]=state
        self.persist()
