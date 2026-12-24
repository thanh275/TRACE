"""Optional reviews of an already protected TRACE Demo trade. No order creation in this module."""
import json
import math
import threading
import time
from . import chat, demo_learning, providers, qwen
from .safeio import canonical, digest
from .safety import Denied, insist, matches

OFF=dict(mode="off",calls=0,usd=0,exit=False,adapt=False)
MODES=("off","auto","tick","5","10","30","60")
TTL=15


def normalize(raw,choice):
    if raw is None:
        return dict(OFF)
    extra={"plans","backup_ai"}
    insist(isinstance(raw,dict) and (set(raw)==set(OFF) or set(raw)==set(OFF)|extra and
           all(type(raw[k]) is bool for k in extra) and (not raw["backup_ai"] or raw["plans"]) and
           (not raw["plans"] or choice["provider"]=="deepseek") and
           (not raw["backup_ai"] or choice.get("reconnect") is True)) and raw.get("mode") in MODES and
           all(type(raw[k]) is bool for k in ("exit","adapt")),"Kiểm tra quyền tự động của phiên.")
    n,usd=raw["calls"],raw["usd"]
    insist(type(n) is int and type(usd) in (int,float) and math.isfinite(usd) and round(usd,2)==usd,
           "Hạn mức phải là số hợp lệ.")
    if raw["mode"]=="off":
        insist(not raw["exit"] and n==usd==0,"Không thể đóng sớm khi đã tắt phân tích vị thế.")
    else:
        insist(1<=n<=min(3600,choice["calls"] or 3600),"Nhập số lượt mỗi giờ trong hạn mức AI đã chọn.")
        insist((.01<=usd<=choice["budget"] if choice["provider"] in providers.API_MODELS else usd==0),
               "Ngân sách theo dõi phải nằm trong ngân sách API mỗi ngày.")
    return dict(raw)


def analyze(facts):
    labels=["hold","invalidated","uncertain"]
    schema=dict(type="object",properties=dict(verdict=dict(type="string",enum=labels),note=dict(type="string")),
                required=["verdict","note"],additionalProperties=False)
    task=("Đánh giá lại căn cứ vào lệnh Demo. side 1 mua, -1 bán. R đo theo khoảng cắt lỗ gốc. "
          "Đối chiếu ban đầu với hiện tại và tìm bằng chứng ngược. Chỉ trả invalidated khi căn cứ đã mất "
          "và reversal=true. Không chỉ dựa vào lỗ hoặc dự báo tick. Nếu thiếu bằng chứng chọn uncertain. "
          "Trả JSON verdict và note giải thích ngắn bằng tiếng Việt, tối đa 240 ký tự. Không ra lệnh.")
    raw,metrics=qwen.respond(task+"\n"+canonical(facts),schema=schema,cap=240)
    try:
        r=json.loads(raw)
        if (not isinstance(r,dict) or set(r)!={"verdict","note"} or r.get("verdict") not in labels or
                not isinstance(r["note"],str) or not 8<=len(r["note"].strip())<=240 or chat.sensitive(r["note"])):
            raise ValueError()
    except (ValueError,TypeError) as exc:
        raise qwen.ModelUnavailable("Bỏ kết quả theo dõi không hợp lệ.") from exc
    return dict(verdict=r["verdict"],note=r["note"].strip(),version=metrics.get("version"),
                tokens=(metrics.get("tokens") or 0)+(metrics.get("input_tokens") or 0))


def permission(app):
    """Bind the extra authority to the archived native approval, not editable UI values."""
    d=app.d
    proof=d.get("proof") or {}
    if (not demo_learning.active(d) or not proof.get("frames") or not proof.get("extras") or
            not proof.get("accepted") or not demo_learning.build_allowed(app) or
            proof.get("service_hash")!=digest(app.router.choice) or not demo_learning.allowed(app.account)):
        return dict(OFF)
    try:
        seal=app.j.archive.load(proof["frame_approval"])
        owner=seal["decision"]
        if (seal["binding"]==proof["version"] and owner["frames"]==proof["frames"]
                and owner["service_hash"]==proof["service_hash"] and owner["extras"]==proof["extras"]
                and owner["source"]==d["source"]==app.src and owner["protection"]==proof["build"]
                and owner["base"]==d["base"] and owner["caps"]==d["caps"] and
                owner["lot"]==proof["lot"]==app.account["minimum"] and owner["reviewed"] is True):
            return normalize(owner["extras"],app.router.choice)
    except (OSError,ValueError,TypeError,KeyError):
        pass
    return dict(OFF)


def project(app,a,p,plan,paired):
    from .trade_review import ratio
    side=plan["side"]
    m=plan["profile"]["minutes"]
    rows=app._rows(a,80,minutes=m)
    if len(rows)<21 or not all(type(rows[-1][k]) in (int,float) and math.isfinite(rows[-1][k]) for k in (7,8,9)):
        return
    distance=abs(plan["price"]-plan["sl"])
    mark=a["bid"] if side>0 else a["ask"]
    if distance<=0 or (mark-p["sl"])*side<=0 or (p["tp"]-mark)*side<=0:
        return
    original=app.j.db.execute("""SELECT facts FROM trade_checks WHERE src=? AND id=? AND
            stage='entry' AND state='checked'""",(app.src,plan["paper"])).fetchone()
    if not original:
        return
    basis=json.loads(original[0])
    if basis.get("minutes")!=m or basis.get("side")!=side:
        return
    initial={k:basis[k] for k in ("strength","ema_gap_atr","body_atr","rsi","spread_atr","move_3_atr")
             if type(basis.get(k)) in (int,float)}
    last=rows[-1]
    atr=last[9]
    if atr<=0:
        return
    move=ratio(side*(mark-p["entry"]),distance)
    gap=ratio(side*(mark-last[8]),atr)
    boundary=last[3] if side>0 else last[2]
    broken=side*(mark-boundary)<-.05*atr
    pulse=app.reflex.facts(a)
    pressured=bool(pulse and side*pulse["impulse"]<-.25)
    weak=side*(last[7]-50)<-3
    reversal=bool(move<-.22 and gap<-.12 and (broken or weak) and (pressured or weak))
    return dict(minutes=m,side=side,initial=initial,move_r=move,remaining_sl_r=ratio((mark-p["sl"])*side,distance),
        remaining_tp_r=ratio((p["tp"]-mark)*side,distance),ema_along_atr=gap,rsi=ratio(last[7],100),
        spread_r=ratio(a["ask"]-a["bid"],distance),breakout_against=broken,reversal=reversal,
        ticks=pulse,adjustments=len(paired["B"]["adjustments"]))


class Watch:
    def __init__(self,app):
        self.current=None
        self.latest=None
        self.last_tick=None
        self.sent_at=0
        self.delay=0
        self.last_move=None
        self.message=""
        self.quote=None
        self.meter=None
        self.epoch=0
        self.held=app.j.get("watch:hold")
        app.j.db.executescript("""
            CREATE TABLE IF NOT EXISTS watch_reviews(
                seq INTEGER PRIMARY KEY,src TEXT,trade TEXT,t INTEGER,at INTEGER,state TEXT,
                facts TEXT,result TEXT,guard TEXT);
            CREATE INDEX IF NOT EXISTS watch_log ON watch_reviews(src,trade,seq DESC);
            CREATE INDEX IF NOT EXISTS watch_history ON watch_reviews(src,seq DESC);
            UPDATE watch_reviews SET state='interrupted' WHERE state='checking';
        """)

    def record(self,app,state,t):
        q=self.current
        if q:
            with app.j.db:
                app.j.db.execute("""UPDATE watch_reviews SET state=?,at=?,result=?
                    WHERE seq=? AND src=? AND state='checking'""",
                    (state,t,canonical(q["result"]) if q.get("result") else None,q["seq"],q["src"]))
            self.latest=None

    def invalidate(self,app,t,state="expired"):
        if self.current:
            self.current["cancel"].set()
            self.record(app,state,t)
            self.current=None

    def revision(self,app):
        return digest([app.src,(app.d.get("proof") or {}).get("frame_approval"),self.epoch,self.held])

    def switch(self,app,on,t,revision):
        insist(revision==self.revision(app),"Quyền theo dõi vừa thay đổi. Kiểm tra lại trạng thái.")
        grant=(app.d.get("proof") or {}).get("frame_approval")
        insist(type(on) is bool and grant and (not on or permission(app)["mode"]!="off"),
               "Cần duyệt quyền theo dõi trong phần khung Demo trên Mac.")
        self.invalidate(app,t)
        self.held=None if on else grant
        self.epoch+=1
        app.j.put("watch:hold",self.held)
        self.message="Chờ vị thế đủ điều kiện." if on else "Đã dừng suy luận bổ sung. TP/SL vẫn được giữ."
        app.j.event("notice",self.message)
        return {"watch_enabled":on}

    def finish(self,app,result,stamp,error=None):
        if self.current:
            if result:
                self.current["result"]=result
                if (time.monotonic()<self.current["end"] and result.get("version") and
                        result["version"]==app.model.get("version")):
                    app.health.success(result["version"],time.monotonic())
            else:
                limited=isinstance(error,providers.WatchDeferred)
                self.invalidate(app,stamp,"budget" if limited else "incomplete")
                self.delay=stamp+(60 if limited else 15)
                self.message=str(error) if limited else "Phản hồi thiếu hoặc trễ. Giữ TP/SL."

    def view(self,app):
        cfg=permission(app)
        proof=app.d.get("proof") or {}
        stamp=int(time.time())
        key=(app.src,app.router.choice["provider"],stamp//5)
        if not self.meter or self.meter[0]!=key:
            self.meter=key,app.router.usage.watch(app.router.choice,stamp)
        if not self.latest or self.latest[0]!=app.src:
            self.latest=app.src,self.history(app,None,1)
        return dict(extras=cfg,revision=self.revision(app),on=bool(cfg["mode"]!="off" and self.held!=proof.get("frame_approval")),
                  busy=bool(self.current),message=self.message,usage=self.meter[1],
                  last=next(iter(self.latest[1]),None))

    def history(self,app,ident,limit=8):
        query="SELECT t,at,state,facts,result FROM watch_reviews WHERE src=?"
        args=[app.src]
        if ident:
            query+=" AND trade=?"
            args.append(ident)
        return [dict(start=t,at=at,state=s,facts=json.loads(f),result=json.loads(r) if r else None)
                for t,at,s,f,r in app.j.db.execute(query+" ORDER BY seq DESC LIMIT ?",(*args,limit))]

    def allowed(self,app,a,g,plan,p,ts):
        d=app.d
        cfg=permission(app)
        fill=(plan.get("history") or [{}])[-1]
        if (cfg["mode"]=="off" or self.held==d["proof"]["frame_approval"] or app.offline or
                app.read_error or not app.settings["research"] or app.control.broken or not app.available_space or
                not d["exposure"] or d["paused"] or d["locks"] or d.get("gap") or d.get("settling") or
                not matches(d,a,g) or g["lock"]!="ok" or g["owned"]!=[p["id"]] or g["position"]!=p["id"] or
                g.get("orders") or g.get("foreign") or g.get("flat") or not g.get("learning") or
                g["paused"] or not g["ready"] or not -1<=ts-g["beat"]<=3 or
                g["day_key"]!=d["day"] or g["day_key"]!=a["server_time"]//86400 or
                fill.get("state")!="filled" or not g["order"] or g["order"]!=fill.get("order") or
                g["position"]!=fill.get("position") or
                not -1<=ts-g["utc"]<=3 or not -1<=ts-a["utc"]<=3 or a["foreign"] or a["orders"] or
                not app.model.get("ready") or not app.model.get("version") or
                app.router.recovery() or app.router.stopped.is_set() or app._review_blocker() or
                app.quality.get("state")!="ok" or app.info.get("conflicts") or
                not plan.get("learning") or plan["strategy"]!=d["strategy"] or plan.get("state")!="filled"
                or not demo_learning.authorized(d,a,app.live) or app.live["id"]!=plan["ref"]
                or (plan.get("protection") or [{}])[-1].get("phase") in ("tighten","reduce")):
            return
        try:
            app.terminal.validate_management(a,d,g,plan,"reduce",p["sl"])
        except Denied:
            return
        return cfg

    def step(self,app,a,g,p,plan,paired,ts):
        cfg=self.allowed(app,a,g,plan,p,ts)
        if not cfg:
            self.invalidate(app,ts)
            return
        d=app.d
        stamp=app.reflex.view(a)
        if not stamp["fresh"]:
            self.invalidate(app,ts)
            self.message="Chờ tick MT5 khớp vị thế."
            return
        key=(plan["id"],*stamp["cursor"])
        binding=digest([app.src,d["session"],d["proof"]["frame_approval"],d["epoch"],g["boot"],
                  plan["id"],plan["strategy"],p["id"],p["ticket"],p["volume"],p["sl"],p["tp"],p["entry"],
                  plan["side"],app.model["version"],self.epoch,app.settings["manual"]])
        if self.current:
            q=self.current
            if (q["binding"]!=binding or not 0<=ts-q["sent"]<TTL or time.monotonic()>=q["end"] or
                    key[1:]<q["key"][1:]):
                self.invalidate(app,ts)
                self.message="Đã bỏ đánh giá cũ. Chờ dữ liệu mới."
                return
            result=q.get("result")
            if not result:
                return
            facts=project(app,a,p,plan,paired)
            if (not facts or result.get("version")!=app.model.get("version") or
                    abs(facts["move_r"]-q["facts"]["move_r"])>.2 or
                    facts["reversal"]!=q["facts"]["reversal"] or
                    facts["spread_r"]>max(.2,q["facts"]["spread_r"]*2)):
                self.invalidate(app,ts)
                self.message="Hoàn cảnh đã đổi. Bỏ nhận định cũ."
                return
            if result["verdict"]=="invalidated" and cfg["exit"] and facts["reversal"] and not app.settings["manual"]:
                return True
            self.invalidate(app,ts,"advisory" if result["verdict"]=="invalidated" else result["verdict"])
            self.message="Đã phân tích. Giữ bảo vệ hiện tại."
            return
        if key==self.last_tick or ts<self.delay or not app.available_space:
            return
        # On-device position checks have their own worker and cancellation scope.
        busy=providers.JOBS.intersection(app.pending)-app.sidecar.jobs.keys()
        if not app.router.external:
            busy.intersection_update({"entry","outcome","probe","watch","compare"})
        if (app.router.line.locked() or busy
                or app.reviews_ai.current or app.reviews_ai.ticket):
            self.message="AI đang bận. Sẽ lấy tick mới nhất."
            return
        elapsed=ts-self.sent_at if self.last_tick and key[0]==self.last_tick[0] else 10**6
        mode=cfg["mode"]
        if mode.isdigit() and elapsed<int(mode) or mode=="auto" and elapsed<5:
            return
        facts=project(app,a,p,plan,paired)
        if not facts:
            return
        if (mode=="auto" and elapsed<60 and not facts["reversal"] and
                abs(facts["move_r"]-(self.last_move or 0))<.25 and not (facts.get("ticks") or {}).get("shift")):
            return
        scope=dict(watch=cfg,cancel=threading.Event(),deadline=time.monotonic()+TTL)
        with app.j.db:
            seq=app.j.db.execute("""INSERT INTO watch_reviews(src,trade,t,at,state,facts,guard)
             VALUES(?,?,?,?,'checking',?,?)""",(app.src,plan["id"],ts,ts,canonical(facts),binding)).lastrowid
        self.current=dict(src=app.src,seq=seq,binding=binding,sent=ts,end=scope["deadline"],key=key,
                          facts=facts,cancel=scope["cancel"])
        self.last_tick=key
        self.sent_at=ts
        self.last_move=facts["move_r"]
        self.latest=None
        self.message="Đang kiểm tra lại căn cứ vào lệnh."
        app.submit("watch",analyze,facts,_guard=scope)

    def delivered(self,app,sent,stamp):
        self.invalidate(app,stamp,"requested" if sent else "blocked")
        self.message="Đã đề nghị EA đóng sớm. Chờ MT5 xác nhận." if sent else "Giữ TP/SL. Chưa gửi yêu cầu."
