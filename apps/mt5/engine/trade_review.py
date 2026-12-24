"""A model can veto one live signal. It may allocate part of a bounded risk budget.

The only durable queue is for explanations of already settled Demo outcomes.
All decisions are applied by the owner loop, never from the inference worker.
"""
import json
import math
import threading
import time
from . import chat, frames, providers, qwen, experience
from .safeio import canonical, digest
from .safety import insist

WINDOW=45
ENTRY="entry"
CLOSED="outcome"


def install(j):
    j.db.executescript("""
        CREATE TABLE IF NOT EXISTS trade_checks(
            src TEXT, id TEXT, stage TEXT, basis TEXT, state TEXT, due INTEGER, tries INTEGER,
            updated INTEGER, facts TEXT, result TEXT, PRIMARY KEY(src,id,stage)) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS entry_expiry(
            src TEXT,id TEXT,reason TEXT,PRIMARY KEY(src,id)) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS practice_reviews(
            src TEXT,id TEXT,minutes INTEGER,t INTEGER,state TEXT,note TEXT,finished INTEGER,
            PRIMARY KEY(src,id)) WITHOUT ROWID;
        CREATE INDEX IF NOT EXISTS practice_recent ON practice_reviews(src,minutes,t DESC);
        CREATE INDEX IF NOT EXISTS trade_wait ON trade_checks(src,stage,state,due);
    """)
    with j.db:
        j.db.execute("UPDATE practice_reviews SET state='interrupted' WHERE state='checking'")
        # A cold start cannot reconstitute a live ticket or a remote confirmation.
        j.db.execute("UPDATE trade_checks SET state='expired' WHERE stage='entry' AND state IN ('checking','ready')")
        j.db.execute("UPDATE trade_checks SET state='uncertain' WHERE stage='outcome' AND state='checking'")
        if not j.get("review_projection"):
            for src,ident,t,net,cost,swap,risk,slip,reason in j.db.execute("""SELECT src,id,known,net,cost,swap,risk,slippage,reason
                    FROM outcomes WHERE book='demo' AND status='closed'"""):
                row=j.db.execute("SELECT payload FROM signals WHERE src=? AND id=? AND book='demo'",(src,ident)).fetchone()
                if row:
                    settle(j,src,json.loads(row[0]),"closed",net,cost,swap,slip,reason,t//1000)
            j.db.execute("INSERT OR REPLACE INTO kv VALUES('review_projection','1')")


def ratio(value,base):
    if any(type(x) not in (float,int) or not math.isfinite(x) for x in (value,base)) or base<=0:
        return None
    return round(max(-1000,min(1000,value/base)),4)


def settle(j,src,d,status,net,cost,swap,slip,reason,stamp):
    """Called inside the ledger transaction. Late corrected fills invalidate prior work."""
    ident=d["id"]
    if status!="closed" or net is None:
        j.db.execute("UPDATE trade_checks SET state='unsettled',result=NULL WHERE src=? AND id=? AND stage='outcome'",
                     (src,ident))
        return
    risk=d.get("risk")
    minutes=(d.get("profile") or {}).get("minutes",1)
    side=d.get("side")
    distance=abs(d["price"]-d["sl"]) if d.get("price") and d.get("sl") else None
    facts=dict(minutes=minutes if minutes in frames.MINUTES else None,side=side if side in (-1,1) else None,
          net_r=ratio(net,risk),cost_r=ratio(cost,risk),swap_r=ratio(swap,risk),
          slippage_over_stop=ratio(slip,distance),positive=net>0,flat=net==0,
          exit={"DEAL_REASON_TP":"tp","DEAL_REASON_SL":"sl","DEAL_REASON_SO":"margin"}.get(reason,"other"))
    basis=digest(facts)
    j.db.execute("""INSERT INTO trade_checks VALUES(?,?,'outcome',?,'queued',0,0,?,?,NULL)
        ON CONFLICT(src,id,stage) DO UPDATE SET basis=excluded.basis,state='queued',due=0,tries=0,
        updated=excluded.updated,facts=excluded.facts,result=NULL
        WHERE trade_checks.basis!=excluded.basis OR trade_checks.state='unsettled'""",
        (src,ident,basis,stamp,canonical(facts)))


def describe(p,rows,minutes):
    b=p["A"]
    risk=abs(b["entry"]-b["sl"])
    atr=p["atr"]
    last=rows[-1]
    return dict(minutes=minutes,side=p["side"],strength=ratio(abs(p["score"]),p["threshold"]),
        target_over_stop=ratio(abs(b["tp"]-b["entry"]),risk),
        spread_over_stop=ratio(p["ask"]-p["bid"],risk),spread_atr=ratio(p["ask"]-p["bid"],atr),
        range_atr=ratio(last[2]-last[3],atr),body_atr=ratio(last[4]-last[1],atr),
        ema_gap_atr=ratio(last[4]-last[8],atr),rsi=ratio(last[7],100),
        move_3_atr=ratio(last[4]-rows[-4][4],atr) if len(rows)>3 else None,event=bool(p.get("event")))


def add_learning(app,p,rows,facts,stamp):
    facts["setup"]=experience.setup(facts)
    bar=rows[-1]
    facts.update(upper_wick_atr=ratio(bar[2]-max(bar[1],bar[4]),p["atr"]),
                 lower_wick_atr=ratio(min(bar[1],bar[4])-bar[3],p["atr"]))
    feedback,memory=experience.context(app.j,app.src,facts,stamp)
    facts.update(learning=True,feedback=feedback,
        recent_bodies=[ratio(x[4]-x[1],p["atr"]) for x in rows[-6:]],
        move_12_atr=ratio(rows[-1][4]-rows[-13][4],p["atr"]) if len(rows)>=13 else None)
    if memory:
        facts["memory"]=memory


def entry_drift(p):
    leg=p["A"]
    return min(p["atr"],abs(leg["sl"]-leg["entry"]),abs(leg["tp"]-leg["entry"]))/4


def lesson_note(facts,note):
    """Render counts from the frozen pre-decision ledger, never from model prose."""
    import re
    lessons=(facts.get("memory") or {}).get("lessons") or {}
    groups=[(label,lessons.get(key)) for key,label in
            (("demo","Demo"),("declined","Bỏ qua"),("expired","Hết hạn"),("paper","Ảo"))]
    paper=lessons.get("paper") or {}
    groups.extend([("↳ Đồng thuận",paper.get("consistent")),("↳ Đứng ngoài",paper.get("abstain"))])
    counts=[f"{label} {v['n']} ({v['wins']} lãi, {v['losses']} lỗ)" for label,v in groups
            if v and all(k in v for k in ("n","wins","losses"))]
    if not counts:
        return note
    sentences=re.split(r"(?<=[.!?])\s+|\n+",note)
    qualitative=" ".join(s for s in sentences if not re.search(
        r"\d|consistent|abstain|đồng thuận|đứng ngoài|paper|lessons?|thắng|thua|lãi|lỗ|bài học|mẫu|lệnh ảo|lịch sử|phản hồi|feedback|nhóm con",s,re.I))
    prefix="Đối chiếu trước tín hiệu · "+" · ".join(counts)
    return (qualitative[:max(0,355-len(prefix))].strip()+" "+prefix).strip()


def analyze(stage,facts):
    # A strict, numeric projection only. Never interpolate journal text into this prompt.
    choices=["consistent","abstain"] if stage==ENTRY else ["reviewed"]
    schema={"type":"object","properties":{"verdict":{"type":"string","enum":choices},"note":{"type":"string"}},
            "required":["verdict","note"],"additionalProperties":False}
    auto=stage==ENTRY and facts.get("auto_size") is True
    if auto:
        schema["properties"]["share"]=dict(type="integer",minimum=0,maximum=100)
        schema["required"].append("share")
    scope=("Tín hiệu thử trên tài khoản Demo từ công thức học, chưa được kiểm định độc lập. "
           "feedback chỉ gồm lệnh TRACE cùng hướng và khung trong 30 ngày, đã đối chiếu, loại nhóm lỗi thời hoặc đảo chiều. "
           "feedback.n=0 là chưa có mẫu Demo phù hợp, không tự động bác hay chấp nhận tín hiệu. "
           "training nếu có chỉ là mô phỏng trên mẫu học đã chọn, không phải kiểm định độc lập hay lệnh Demo. "
           "total là số lệnh hai hướng gốc. same_side, adjusted, stressed là các lần cùng hướng theo bảo vệ gốc, "
           "theo bảo vệ của khung và khi tăng chi phí, trễ một nến. Không cộng ba nhóm. "
           "n là số đã đóng, unknown chưa rõ, wins số thắng, mean_r trung bình sau phí theo rủi ro ban đầu. "
           "indicators dùng nến đã đóng. Đối chiếu MACD và chênh với tín hiệu, dốc EMA, vị trí theo độ lệch chuẩn, "
           "tỷ lệ hoạt động tick và ATR so với 20 nến trước. Chú ý dữ kiện thiếu, ngược hướng hoặc mẫu ít. "
           if facts.get("learning") else "Xem riêng tín hiệu Demo đã qua kiểm định. ")
    task=(scope+"side 1 là mua, -1 là bán. strength là độ lớn điểm chia ngưỡng. "
          "rsi chia 100. Đối chiếu hướng, động lượng, nhiễu và chi phí. Nếu mâu thuẫn hoặc thiếu cơ sở, verdict là abstain. "
          "Chỉ trả consistent khi nhất quán với tín hiệu đã có. Không đưa lệnh, giá hay khối lượng."
          if stage==ENTRY else
          "Phân tích kết quả một vị thế Demo đã đóng. Các số có hậu tố _r tính theo rủi ro gốc. "
          "Nêu ảnh hưởng của chi phí hoặc trượt giá và một điều cần kiểm chứng tiếp. verdict là reviewed.")
    if facts.get("paper_only"):
        scope=("Chỉ nghiên cứu tín hiệu giả lập. Không đặt lệnh MT5. feedback là mẫu Demo riêng. "
               "Đánh giá độc lập hướng giả định, rút kinh nghiệm từ các mẫu ảo đã đóng. ")
    if stage==ENTRY and facts.get("setup"):
        task=scope+(" side 1 mua, -1 bán. strength là độ lớn điểm chia ngưỡng. rsi chia 100. "
            "Đánh giá cơ hội trước, quyết định mức rủi ro sau. setup mô tả hướng so với thân nến vừa đóng. "
            "reversal đi ngược thân nến: tìm dấu hiệu quá đà và hồi phục, xem xét râu nến, vị trí biên, "
            "đà yếu đi hoặc phản ứng giá. Đà trước ngược hướng tự nó không phủ quyết đảo chiều. "
            "momentum đi cùng nến: xem độ bền xu hướng, khả năng tiếp diễn và nguy cơ đuổi giá. "
            "neutral: cần bằng chứng hướng khác ngoài thân nến. Không đếm nhiều lần các chỉ báo cùng nguồn. "
            "Nếu có bằng chứng thuận phù hợp và chi phí hợp lý, chọn consistent kể cả khi chưa có lệnh Demo. "
            "Không lấy thiếu mẫu, mô phỏng chưa độc lập hay phiếu tham khảo trái chiều làm lý do duy nhất để từ chối. "
            "Nếu thiếu luận cứ về giá, có phản chứng mạnh hoặc chi phí bất lợi, chọn abstain. "
            "Nêu căn cứ cụ thể. Chỉ xét hướng đã cho, không đề xuất giá hoặc số lot.")
        if (facts.get("memory") or {}).get("lessons"):
            task+=(" memory.lessons cùng khung, hướng và kiểu tín hiệu. demo là giao dịch đã đối chiếu. "
                   "declined là lệnh ảo đã từ chối, expired là lệnh ảo hết hạn, paper là lúc tắt Demo. "
                   "Trong paper, consistent và abstain là hai nhóm con trước khi đóng, có thể thiếu nhận định. "
                   "paper.n là toàn bộ, chỉ dùng paper.consistent.n cho nhóm đồng thuận, paper.abstain.n cho nhóm đứng ngoài. "
                   "Trong note chỉ diễn giải giá và tín hiệu bằng lời. TRACE tự ghi số liệu bài học và kết quả từng nhóm. "
                   "So sánh lãi bỏ lỡ và lỗ tránh được, tìm lỗi lặp lại sau phí. Không cộng các nhóm với nhau "
                   "hay với missed, không coi mẫu ít là kết luận, không đuổi theo một lần thắng.")
    if stage==CLOSED and facts.get("critique"):
        task+=(" So sánh với chỉ báo ban đầu trong initial, rsi đã chia 100. prior_losses là chuỗi lỗ ở tình huống gần trước khi mở. "
               "paper_r nếu có là hai phương án ảo cùng tín hiệu, hold giữ TP/SL gốc, managed điều chỉnh. "
               "Nêu bằng chứng đi ngược nhận định ban đầu nếu có, không coi hai sổ ảo là lệnh đã thực hiện.")
    if facts.get("memory"):
        task+=" memory.demo và memory.declined_sim mỗi nhóm tối đa 8 trường hợp gần. lessons có cửa sổ riêng. demo là lệnh thật trên Demo, declined_sim là mô phỏng B khi từ chối. Không gộp. weight là trọng số tham khảo. Nêu phản chứng nếu có."
    if facts.get("council"):
        task+=" Hội đồng cung cấp điểm từ -1 đến 1 và trọng số theo trạng thái. advisory chỉ là nhóm tham khảo. Không đếm lặp bằng chứng."
    if facts.get("missed"):
        task+=" missed chỉ là kết quả mô phỏng sau phí của tín hiệu bỏ qua. Không cộng vào kết quả Demo hoặc coi là mẫu độc lập."
    if facts.get("path"):
        task+=" path là biên độ thuận và ngược từ giá khớp theo khoảng SL gốc, trước phí, chỉ đo trên tick đủ dữ liệu."
    if facts.get("stances"):
        task+=" stances là hướng dự kiến của hai mô hình trước khi nến đóng. 0 đứng ngoài. Kiểm tra lại độc lập, chỉ rõ phản chứng nếu có."
    if facts.get("ticks"):
        task+=" ticks là dự báo thử nghiệm trên bốn tick tới. Chỉ có p_up khi sai số Brier trên mẫu thấp hơn mốc dự báo 0,5. Không coi là xác suất thắng lệnh."
    if auto:
        task+=(" Chọn share là phần trăm nguyên của ngân sách rủi ro đã điều chỉnh (allocation.weight), "
               "từ 1 đến 100 khi consistent, bằng 0 khi abstain. Đây không phải phần trăm vốn. "
               "Khi n=0 hoặc còn ít mẫu và luận cứ giá vẫn tốt, cân nhắc thử nhỏ trong ngân sách đã giảm. "
               "Cân nhắc ATR, hoạt động tick, phí và kết quả cùng khung, cùng hướng. Không tăng để gỡ lỗ. "
               "minimum_share là tỷ lệ tối thiểu theo giá lúc xét để đủ lô nhỏ nhất. "
               "buffered_share là tỷ lệ để vẫn đủ lô tối thiểu nếu giá đi đến biên cho phép trong lúc chờ. "
               "Chỉ cân nhắc dự phòng này nếu rủi ro hợp lý. Nếu minimum_share null hoặc "
               "lớn hơn mức hợp lý thì abstain, không nâng tỷ lệ để ép vào lệnh. "
               "Khoảng SL đã tính ATR. Ghi ngắn gọn lý do chọn tỷ lệ trong note.")
    fields="verdict, share và note" if auto else "verdict và note"
    text,metrics=qwen.respond(task+" Trả JSON gồm "+fields+". Viết note 1–2 câu tiếng Việt tối đa 360 ký tự. "
                              "Không suy diễn nguyên nhân từ một quan sát.\n"+canonical(facts),schema=schema,cap=300)
    try:
        item=json.loads(text)
        if (not isinstance(item,dict) or set(item)!=set(schema["required"]) or item["verdict"] not in choices or
            not isinstance(item["note"],str) or not 8<=len(item["note"].strip())<=360 or chat.sensitive(item["note"])):
            raise ValueError()
        if auto and (type(item["share"]) is not int or not 0<=item["share"]<=100 or
                     (item["share"]==0)!=(item["verdict"]=="abstain")):
            raise ValueError()
    except (ValueError,TypeError,AttributeError) as exc:
        raise qwen.ModelUnavailable("Chưa xác minh được bản phân tích. Giữ chặn tín hiệu này.") from exc
    allocation=dict(facts["allocation"],share=item["share"]) if auto else None
    return dict(**({"allocation":allocation} if auto else {}),verdict=item["verdict"],note=lesson_note(facts,item["note"].strip()),model=metrics.get("model"),
                version=metrics.get("version"),attempts=metrics.get("attempts",1))


def explain_expiry(app,q,stamp):
    p=q["p"]
    a=app.account
    elapsed=max(0,stamp-p["created"])
    if stamp>=q["until"]:
        return f"Đã hết thời gian xét tín hiệu sau {elapsed} giây."
    if not a or p["source"]!=app.src or not a.get("fresh"):
        return "Không còn giá mới của đúng nguồn MT5."
    if p.get("learning"):
        limit=entry_drift(p)
        if max(abs(a[k]-p[k]) for k in ("bid","ask"))>limit+1e-8:
            return f"Giá đã ra ngoài khoảng cho phép sau {elapsed} giây. Không dùng lại tín hiệu."
    if app.d["paused"] or app.d["locks"] or not app.settings["research"]:
        return "Đã dừng hoặc khóa mở mới."
    if app.event_check and app.event_check.get("event"):
        return "Bối cảnh tin tức đã thay đổi."
    return "Điều kiện kiểm tra, phiên hoặc lệnh ảo đã thay đổi."


def detail(j,src,ident,stage):
    r=j.db.execute("""SELECT state,due,tries,updated,result,basis,facts FROM trade_checks
                        WHERE src=? AND id=? AND stage=?""",(src,ident,stage)).fetchone()
    if r:
        data=dict(state=r[0],due=r[1],tries=r[2],at=r[3],basis=r[5],result=json.loads(r[4]) if r[4] else None)
        if stage==ENTRY:
            why=j.db.execute("SELECT reason FROM entry_expiry WHERE src=? AND id=?",(src,ident)).fetchone()
            if why:
                data["expired_reason"]=why[0]
            facts=json.loads(r[6])
            if facts.get("training") and facts.get("indicators"):
                data["sample"]={k:facts.get(k) for k in ("minutes","side","training","indicators","feedback","spread_atr","rsi","memory","ticks","council","missed","stances","setup")}
        return data


class Reviews:
    def __init__(self):
        self.current=None
        self.closing=None
        self.ticket=None
        self.paper_queue={}
        self.paper_job=None

    def observe_paper(self,app,p,rows,minutes):
        """Freeze only signal-time features. Keep at most one unsent sample per period."""
        from . import demo_context, demo_learning
        if not (p.get("paper_only") and p["source"]==app.src and p["status"]=="open"
                and demo_learning.paper_only(app.d,minutes) and p["bar"]==digest(rows[-1])):
            return
        facts=describe(p,rows,minutes)
        facts.update(paper_only=True,indicators=demo_context.indicators(rows))
        add_learning(app,p,rows,facts,p["created"])
        self.paper_queue[minutes]=(p["created"],app.src,p["id"],app.router.generation,
                                   app.d["session"],digest(app.frames.profiles[minutes]),facts)

    def next_paper(self,app,stamp):
        """Research only. Never create a Demo ticket, touch its queue or retry an ambiguous job."""
        from . import demo_learning
        if (not self.paper_queue or self.paper_job or self.current or self.ticket or self.closing
                or app.offline or not app.settings["research"] or not app.model.get("ready")
                or app.control.broken or app.d["locks"] or app.d["pending"] or app.d["exposure"]
                or app.read_error or not demo_learning.allowed(app.account) or not app.account["fresh"]
                or app.info.get("conflicts") or app.quality.get("state")!="ok" or app.d.get("gap")
                or app.router.stopped.is_set() or app.router.recovery()
                or app.router.external and (app.router.line.locked() or not app.router.status()["ready"])):
            return False
        for m in sorted(self.paper_queue,key=lambda k:self.paper_queue[k][0]):
            created,src,ident,generation,session,profile,facts=self.paper_queue.pop(m)
            if (not 0<=stamp-created<60 or src!=app.src or src!=app.account["source"]
                    or generation!=app.router.generation or session!=app.d["session"]
                    or not demo_learning.paper_only(app.d,m) or profile!=digest(app.frames.profiles[m])):
                continue
            with app.j.db:
                saved=app.j.db.execute("""INSERT OR IGNORE INTO practice_reviews(src,id,minutes,t,state)
                    SELECT src,id,?,?,'checking' FROM signals WHERE src=? AND id=? AND book='practice'
                    AND status='open' AND json_extract(payload,'$.paper_only')=1""",
                    (m,created,src,ident)).rowcount
            if saved:
                self.paper_job=(src,ident)
                app.submit("practice",analyze,ENTRY,facts)
                return True
        return False

    def finish_paper(self,app,result,stamp):
        src,ident=self.paper_job
        self.paper_job=None
        with app.j.db:
            app.j.db.execute("""UPDATE practice_reviews SET state=?,note=?,finished=?
                WHERE src=? AND id=? AND state='checking'""",
                (result["verdict"] if result else "unavailable",result["note"] if result else None,
                 stamp,src,ident))
        if result and src==app.src:
            app.j.event("paper","AI đã phân tích tín hiệu ảo.",dict(result=result["note"]))

    def invalidate(self,app,stamp):
        for item in (self.current,self.ticket):
            if item:
                item["cancel"].set()
                self.record(app,item,"expired",stamp)
        if self.ticket:
            app.bot.signal=None
        self.current=self.ticket=None

    def start(self,app,p,rows,stamp,planned=None):
        if p.get("paper_only") or self.current or ENTRY in app.pending or app.offline:
            return
        until=min(p["created"]+WINDOW,p["signal"]+frames.span(app.live["policy"])+60-p["offset"])
        if stamp>=until:
            return
        minutes=frames.span(app.live["policy"])//60
        facts=describe(p,rows,minutes)
        if p.get("learning"):
            from . import demo_context, demo_frames, demo_learning
            spec=demo_frames.spec_for(app.account,app.live) if demo_frames.enabled(app.d) else app.account
            if not demo_learning.authorized(app.d,spec,app.live):
                return
            if demo_frames.enabled(app.d):
                training=app.live.get("context",{}).get(str(p["side"]))
                indicators=demo_context.indicators(rows)
                if (not training or not indicators or app.frames.profiles[minutes]!=spec["profile"]
                        or not frames.matches(p["costs"],spec) or p["ref"]!=app.live["id"]
                        or p["bar"]!=digest(rows[-1]) or p["strategy"]!=app.d["strategy"]):
                    return
                facts.update(training=training,indicators=indicators)
                from . import observatory
                facts["council"]=app.observatory.context(app,app.live,rows,stamp)
                missed=observatory.memory(app.j,app.src,minutes,p["side"],stamp)
                if missed:
                    facts["missed"]=missed
                if app.plans.last_choices:
                    facts["stances"]=app.plans.last_choices
                pulse=app.reflex.facts(app.account)
                if pulse:
                    facts["ticks"]=pulse
            add_learning(app,p,rows,facts,stamp)
            from . import sizing
            if sizing.enabled(app.d,app.receipt.get("sizing")):
                adjusted=sizing.adjustment(facts)
                facts.update(auto_size=True,allocation=adjusted,minimum_share=sizing.minimum_share(spec,app.d,p,adjusted),
                             buffered_share=sizing.minimum_share(spec,app.d,p,adjusted,entry_drift(p)))
        basis=digest(p)
        with app.j.db:
            if not app.j.db.execute("""INSERT OR IGNORE INTO trade_checks
                  VALUES(?,?,'entry',?,'checking',?,1,?,?,NULL)""",
                  (app.src,p["id"],basis,until,stamp,canonical(facts))).rowcount:
                return
        self.ticket=None
        cancel=threading.Event()
        self.current=dict(src=app.src,p=p,basis=basis,scope=app._scope(),until=until,version=app.model["version"],
                          cancel=cancel,started=time.monotonic(),end=time.monotonic()+until-stamp,result=None)
        if planned:
            self.current["claim"]=app.plans.consume(app,planned,stamp,p)
            if not self.current["claim"]:
                self.invalidate(app,stamp)
                return
            self.current["result"]=planned
            return
        app.submit(ENTRY,analyze,ENTRY,facts,_guard=dict(cancel=cancel,deadline=self.current["end"]))

    def valid(self,app,q,stamp):
        if (not q or q["cancel"].is_set() or app.src!=q["src"] or app._scope()!=q["scope"] or
            not q["p"]["created"]<=stamp<q["until"] or time.monotonic()>=q["end"] or
            app.model.get("version")!=q["version"] or not app.live or app.live["id"]!=q["p"]["ref"]):
            return False
        if q.get("claim") and not app.plans.valid(app,q["claim"],stamp):
            return False
        p=q["p"]
        a=app.account
        material=(app.event_check or {}).get("event")
        drift=app.d["proof"]["slippage"]
        if p.get("learning"):
            from . import demo_frames, demo_learning
            if demo_frames.enabled(app.d):
                a=demo_frames.spec_for(a,app.live)
                if (not a or a["profile"]!=app.frames.profiles[a["profile"]["minutes"]]
                        or not frames.matches(p["costs"],a) or p["strategy"]!=app.d["strategy"]):
                    return False
            if (not demo_learning.authorized(app.d,a,app.live) or app.calendar.blocker(stamp) or material
                    or a["tick_ms"]<p["opened"] or a["server_time"]>=p["signal"]+frames.span(app.live["policy"])+60):
                return False
            # The model reviews a closed candle, not an execution price. Re-price only
            # within the original setup. The much smaller EA fill tolerance is unchanged.
            drift=entry_drift(p)
        if not (a and a.get("fresh") and abs(stamp-a["utc"])<=3 and p["source"]==app.src and
                p.get("event")==material and (not material or app.event_check.get("allowed")) and
                max(abs(a[price]-p[price]) for price in ("ask","bid"))<=drift+1e-8):
            return False
        row=app.j.db.execute("""SELECT payload FROM signals WHERE src=? AND id=? AND policy=?
                               AND book='pair' AND status='open'""",(app.src,p["id"],p["ref"])).fetchone()
        if not row:
            return False
        actual=json.loads(row[0])
        return (all(actual.get(k)==p.get(k) for k in ("side","signal","bar","strategy","event","ref","learning")) and
                all(actual[k]["closed"] is None for k in ("A","B")) and
                all(actual["A"][k]==p["A"][k] for k in ("sl","tp")) and digest(p)==q["basis"])

    def record(self,app,q,state,stamp):
        with app.j.db:
            if state=="expired":
                app.j.db.execute("INSERT OR REPLACE INTO entry_expiry VALUES(?,?,?)",
                                 (q["src"],q["p"]["id"],explain_expiry(app,q,stamp)))
            app.j.db.execute("""UPDATE trade_checks SET state=?,updated=?,result=?
                     WHERE src=? AND id=? AND stage='entry' AND basis=?""",
                     (state,stamp,canonical(q["result"]) if q["result"] else None,q["src"],q["p"]["id"],q["basis"]))

    def resolve(self,app,eligible,stamp):
        if self.ticket and (not eligible or not self.valid(app,self.ticket,stamp)):
            self.record(app,self.ticket,"expired",stamp)
            self.ticket=None
            app.bot.signal=None
        q=self.current
        if not q:
            return
        if not self.valid(app,q,stamp) or not app.settings["research"] or app.d["paused"] or app.d["locks"]:
            q["cancel"].set()
            self.current=None
            self.record(app,q,"expired",stamp)
            return
        if not q["result"] or q.get("claim") and not q["claim"]["armed"]:
            return
        if q.get("claim"):
            q["result"].pop("waiting",None)
        self.current=None
        if q["result"]["verdict"]!="consistent":
            state="abstain"
        elif not eligible or q["result"]["version"]!=q["version"]:
            state="expired"
        else:
            self.ticket=q
            state="ready"
        self.record(app,q,state,stamp)
        if state=="ready":
            return q["p"]
        if state=="abstain":
            app.j.event("trade","AI đề nghị đứng ngoài sau khi kiểm tra tín hiệu.",dict(result=q["result"]["note"]))

    def take(self,app,p,stamp):
        q,self.ticket=self.ticket,None
        insist(self.valid(app,q,stamp) and q["basis"]==digest(p) and q["result"]["verdict"]=="consistent"
               and q["result"]["version"]==app.model.get("version") and (
               not app.router.recovery() and not app.health.blocker(app.model,time.monotonic())
               or q.get("claim") and q["claim"]["armed"] and app.plans.outage(app,stamp)),"Thiếu phân tích còn hiệu lực cho tín hiệu này.")
        self.record(app,q,"checked",stamp)
        return q["result"]

    def next(self,app,stamp):
        if (self.closing or self.current or self.ticket or app.offline or not app.src or app.control.broken
                or not app.settings["research"] or not app.model.get("ready") or app.router.stopped.is_set()
                or app.router.recovery() or app.router.external and not app.router.status()["ready"]):
            return False
        retry=not app.router.external or app.router.choice.get("reconnect",False)
        row=app.j.db.execute("""SELECT id,basis,facts,tries FROM trade_checks WHERE src=? AND stage='outcome'
                AND due<=? AND (state='queued' OR (? AND state IN ('waiting','uncertain')))
                ORDER BY due,updated,id LIMIT 1""",(app.src,stamp,retry)).fetchone()
        if not row:
            return False
        ident,basis,raw,n=row
        facts=json.loads(raw)
        from . import observatory
        observed=observatory.path(app.j,app.src,ident,stamp)
        if observed:
            facts["path"]=observed
        critique=experience.critique(app.j,app.src,ident,facts,stamp)
        if critique:
            facts["critique"]=critique
        self.closing=(app.src,ident,basis,n+1,critique)
        with app.j.db:
            app.j.db.execute("""UPDATE trade_checks SET state='checking',tries=tries+1,updated=?,due=?
                   WHERE src=? AND id=? AND stage='outcome'""",(stamp,stamp+60,app.src,ident))
        app.submit(CLOSED,analyze,CLOSED,facts)
        return True

    def finish(self,app,kind,result,stamp,error=None):
        if kind==ENTRY:
            if self.current:
                if result:
                    self.current["result"]=dict(result)
                    if "started" in self.current:
                        self.current["result"]["ai_ms"]=round((time.monotonic()-self.current["started"])*1000,2)
                else:
                    state="expired" if isinstance(error,providers.SignalWithdrawn) else "unavailable"
                    self.record(app,self.current,state,stamp)
                    self.current=None
            return
        src,ident,basis,n,critique=self.closing
        self.closing=None
        if result and critique:
            result=dict(result,critique=critique)
        retry=not app.router.external or app.router.choice.get("reconnect",False)
        if result:
            state,due="done",0
        elif retry and isinstance(error,providers.ServiceError) and not isinstance(error,providers.Incomplete):
            state,due="waiting",stamp+min(900,60*2**min(n-1,4))
        else:
            state,due="review",0
        with app.j.db:
            changed=app.j.db.execute("""UPDATE trade_checks SET state=?,updated=?,due=?,result=? WHERE
                src=? AND id=? AND stage='outcome' AND basis=? AND state='checking'""",
                (state,stamp,due,canonical(result) if result else None,src,ident,basis)).rowcount
        if changed and state=="done" and app.src==src:
            app.j.event("trade","AI đã phân tích kết quả một lệnh Demo.",dict(result=result["note"]))

    def requeue(self,app,ident,basis):
        insist(app.settings["research"] and not app.offline and app.model.get("ready"),
               "Chờ mô hình sẵn sàng rồi yêu cầu phân tích lại.")
        with app.j.db:
            changed=app.j.db.execute("""UPDATE trade_checks SET state='queued',due=0 WHERE
                  src=? AND id=? AND stage='outcome' AND basis=? AND state IN ('review','uncertain','waiting')""",
                  (app.src,ident,basis)).rowcount
        insist(changed==1,"Kết quả đã thay đổi hoặc đang phân tích.")

    def summary(self,app):
        counts=dict(app.j.db.execute("""SELECT state,count(*) FROM trade_checks
                     WHERE src=? AND stage='outcome' AND state!='unsettled' GROUP BY state""",(app.src,)))
        recent={}
        if app.d["enabled"]:
            # Keep the latest status for each frame, without joining history or copying prompts.
            for state,t,raw,answer,why in app.j.db.execute("""SELECT state,updated,facts,result,x.reason FROM trade_checks
                   LEFT JOIN entry_expiry x USING(src,id)
                   WHERE src=? AND stage='entry' ORDER BY updated DESC,id DESC LIMIT 100""",(app.src,)):
                v=json.loads(raw)
                m=v.get("minutes")
                if m in frames.MINUTES and m not in recent:
                    training=v.get("training") or {}
                    result=json.loads(answer) if answer else {}
                    recent[m]=dict(at=t,state=state,setup=v.get("setup"),lessons=(v.get("memory") or {}).get("lessons"),n=(training.get("same_side") or {}).get("n"),
                                closed=(v.get("feedback") or {}).get("n"),allocation=result.get("allocation"),note=why or result.get("note"))
                    if len(recent)==len(frames.MINUTES):
                        break
        return dict(total=sum(counts.values()),complete=counts.get("done",0),recent=recent,
                    review=counts.get("review",0)+counts.get("uncertain",0),
                    entry=bool(self.current),awaiting=bool(self.ticket))
