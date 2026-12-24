"""One closed-candle outlook per minute. An outlook cannot emit an order.

The journal contains evidence only. Restart, reapproval and pause drop the
in-memory authority. Both models see an identical bounded numeric snapshot.
"""
import json
import math
import threading
import time
from . import chat, demo_context, demo_learning, frames, indicators, oversight, providers, qwen, research
from .safeio import canonical, digest
from .safety import gate

TTL=15
TITLES={"buy":1,"sell":-1,"wait":0}
RULES=("normal","strong")
FIELDS=("direction","strength","note")


def analyze(facts):
    cell=dict(type="object",additionalProperties=False,required=list(FIELDS),
              properties={"direction":dict(type="string",enum=list(TITLES)),
                          "strength":dict(type="string",enum=list(RULES)),"note":dict(type="string")})
    schema=dict(type="object",additionalProperties=False,properties={k:cell for k in facts},required=list(facts))
    task=("Lập kịch bản độc lập cho nến sắp đóng của từng khung XAUUSD Demo. Chỉ dựa vào dữ kiện đã biết. "
          "Đây là đề xuất có điều kiện, không ra lệnh hay cấp quyền. direction buy/sell chỉ cho phép "
          "xét tín hiệu mới cùng hướng khi nến đóng, nhịp tick xác nhận, giá, phí, trạng thái và rủi ro còn hợp lệ. "
          "normal yêu cầu đạt ngưỡng, strong cần ít nhất 1,25 lần. Nếu mâu thuẫn, thiếu căn cứ chọn wait. "
          "score là điểm chia ngưỡng của nến trước. Không tự suy ra giá, phí hay tài khoản. "
          "council tổng hợp phiếu kỹ thuật có trọng số, recent_sim là mô phỏng đã biết, tách riêng hai hướng. "
          "Nêu một điều có thể bác bỏ trong note tiếng Việt 8–200 ký tự. Trả JSON theo từng khung.")
    raw,metrics=qwen.respond(task+"\n"+canonical(facts),schema=schema,cap=180*len(facts))
    try:
        out=json.loads(raw)
        if not isinstance(out,dict) or set(out)!=set(facts) or not metrics.get("version"):
            raise ValueError()
        for cell in out.values():
            if (not isinstance(cell,dict) or set(cell)!=set(FIELDS) or cell["direction"] not in TITLES
                    or cell["strength"] not in RULES or not isinstance(cell["note"],str)
                    or not 8<=len(cell["note"].strip())<=200 or chat.sensitive(cell["note"])):
                raise ValueError()
    except (TypeError,ValueError) as exc:
        raise qwen.ModelUnavailable("Kịch bản không hợp lệ. Giữ chờ xác nhận.") from exc
    return dict(choices=out,version=metrics["version"],tokens=sum(metrics.get(k) or 0 for k in ("tokens","input_tokens")))


def review_peer(record,seconds,turn):
    # Retain a periodic shadow check so a slow or weak peer can recover.
    if not record or record.get("measured",0)<24:
        return True
    if record["seconds"]>=seconds*.8 or (record.get("mean_r") or 0)<-.2:
        return turn%5==0
    return True


def disconnected(app):
    r=app.router
    return bool(r.external and r.link and not r.hold and not r.stopped.is_set() and r.lost_transport
                and r.choice["provider"]=="deepseek" and r.choice.get("reconnect") and r.recovery())


def scope(app):
    a,d,g=app.account,app.d,app.guard
    return digest([app.src,d["session"],d["epoch"],d["proof"]["frame_approval"],g["boot"],
                   a["source"],app.frames.profiles,app.router.generation,app.router.choice,
                   app.sidecar.router.generation,app.receipt["protection"],
                   {str(m):c["id"] for m,c in app.frame_book.active.items()}])


def safe(app):
    a,d,g=app.account,app.d,app.guard
    return bool(not app.offline and not app.control.broken and app.settings["research"]
                and not app.settings["manual"] and app.available_space and not app.read_error
                and not app.next_scan and app.frame_book.active and demo_learning.allowed(a) and g
                and not gate(d,a,g,d["strategy"])
                and a["connected"] and a["fresh"] and not a["foreign"] and not a["positions"] and not a["orders"]
                and not d["locks"] and not d["paused"] and not d["pending"] and not d["exposure"]
                and not d.get("gap") and not d.get("settling") and not app.event_check
                and app.router.link and not app.router.hold and not app.router.stopped.is_set()
                and not app.info.get("conflicts") and app.quality.get("state")=="ok"
                and not app.j.archive.checking and not app._review_blocker())


def pulse_ok(app,side):
    pulse=app.reflex.facts(app.account)
    if not pulse or pulse["shift"] or pulse["state"]=="shock":
        return None
    return pulse["impulse"]*side>0 and ("p_up" not in pulse or (pulse["p_up"]-.5)*side>0)


def summary(c,rows,a):
    from .learning import scores
    p=c["policy"]
    b=rows[-1]
    score=scores(p,rows)[-1]/p["threshold"]
    ind=demo_context.indicators(rows)
    if not ind or b[9]<=0 or not math.isfinite(score):
        return
    return dict(score=round(max(-5,min(5,score)),4),rsi=round(b[7]/100,4),
                body=round((b[4]-b[1])/b[9],4),spread=round((a["ask"]-a["bid"])/b[9],4),
                indicators=ind,regime=indicators.regime(rows))


class Plans:
    def __init__(self,j):
        self.batch=None
        self.last=None
        self.last_choices={}
        self.turn=0
        self.revision_number=0
        self.local_version=None
        self.eligibility=None
        self.message="Chờ duyệt lập kế hoạch trước."
        self.cancel=threading.Event()
        self.held=j.get("plans:hold")
        self.samples={}
        j.db.executescript("""
          CREATE TABLE IF NOT EXISTS forecasts(
            src TEXT, ref TEXT, m INTEGER, target INTEGER, model TEXT, version TEXT,
            stamp INTEGER, answer INTEGER, direction INTEGER, strong INTEGER, note TEXT,
            context TEXT, signal TEXT, result TEXT, elapsed REAL, tokens INTEGER,
            PRIMARY KEY(src,ref,m,target,model)) WITHOUT ROWID;
          CREATE INDEX IF NOT EXISTS forecast_source ON forecasts(src,stamp DESC);
          CREATE INDEX IF NOT EXISTS forecast_answer ON forecasts(src,m,model,version,stamp DESC);
          CREATE INDEX IF NOT EXISTS forecast_signal ON forecasts(src,signal);
        """)

    def permissions(self,app):
        proof=app.d.get("proof") or {}
        if self.held==proof.get("frame_approval") or not (proof.get("extras") or {}).get("plans"):
            return {}
        return oversight.permission(app)

    def clear(self,reason):
        self.cancel.set()
        self.batch=None
        self.message=reason

    def revision(self,app):
        return digest([app.src,(app.d.get("proof") or {}).get("frame_approval"),
                       self.revision_number,self.held,app.market_epoch])

    def switch(self,app,on):
        from .safety import insist
        grant=(app.d.get("proof") or {}).get("frame_approval")
        insist(type(on) is bool and grant and oversight.permission(app).get("plans"),
               "Cần duyệt quyền lập kế hoạch trong phiên Demo trên Mac.")
        self.revision_number+=1
        self.held=None if on else grant
        app.j.put("plans:hold",self.held)
        self.clear("Đã dừng lập kế hoạch." if not on else "Chờ chu kỳ lập kế hoạch mới.")
        app.reviews_ai.invalidate(app,app.account["utc"])
        return dict(plans_enabled=on)

    def qualified(self,app,m,version,stamp):
        """Prospective local plans must earn their role per strategy and model version."""
        c=app.frame_book.active.get(m)
        if not c or not version or not self.permissions(app).get("backup_ai"):
            return False
        # Same-direction, measurable, non-overlapping paper observations known before now.
        rows=app.j.db.execute("""SELECT f.target,f.elapsed,b.net,b.risk,
                  json_extract(s.payload,'$.side'),f.direction,b.ended
            FROM forecasts f JOIN outcomes b ON b.src=f.src AND b.id=f.signal AND b.book='B'
            JOIN signals s ON s.id=b.id AND s.src=b.src AND s.book='pair'
            WHERE f.src=? AND f.m=? AND f.ref=? AND f.model='ollama' AND f.version=?
              AND f.stamp>? AND f.answer<f.target AND f.direction!=0 AND f.result='match'
              AND b.known<? AND b.ended<? AND b.status='closed' AND b.measured=1
            ORDER BY f.target DESC LIMIT 160""",
            (app.src,m,c["id"],version,stamp-30*86400,stamp*1000,stamp*1000))
        sample=[]
        bound=stamp*1000
        for target,elapsed,net,risk,side,direction,end in rows:
            if end>=bound or not risk or risk<=0 or side!=direction or elapsed>40 or net is None:
                continue
            sample.append(max(-3,min(3,net/risk)))
            bound=target*1000
        n=len(sample)
        if n<24 or sum(sample[:8])<=0:
            return False
        mean=sum(sample)/n
        return mean-1.96*math.sqrt(sum((v-mean)**2 for v in sample)/(n*(n-1)))>0

    def current(self,app,stamp):
        q=self.batch
        return bool(q and safe(app) and self.permissions(app).get("plans") and
                    q["seal"]==scope(app) and q["stamp"]<=stamp<q["target"]+TTL
                    and time.monotonic()<q["end"] and not app.calendar.blocker(stamp)
                    and app.account["tick_ms"]>=q["tick"] and not self.cancel.is_set()
                    and q["gaps"]==app.reflex.snapshot.get("gaps"))

    def outage(self,app,stamp):
        if not disconnected(app) or not self.current(app,stamp):
            return False
        q=self.batch
        if q["primary"]:
            return True
        local=q["peer"]
        return bool(local and app.sidecar.enabled and any(self.qualified(app,m,local["version"],stamp)
                                                         for m in q["frames"]))

    def schedule(self,app,stamp):
        if self.batch and not self.current(app,stamp):
            self.clear("Kế hoạch cũ đã hết hiệu lực.")
        if (not safe(app) or app.reviews_ai.current or app.reviews_ai.ticket or app.calendar.blocker(stamp)
                or not self.permissions(app).get("plans") or "outlook" in app.pending or "peer" in app.pending):
            return
        a=app.account
        boundary=(a["tick_ms"]//60000+1)*60
        target=boundary-round((a["server_time"]-a["utc"])/60)*60
        if (not 18<=target-stamp<=42 or self.last==target or self.batch or
                research.resource_plan(app.machine)[0]=="rest"):
            return
        transport=disconnected(app)
        usable=not app.health.blocker(app.model,time.monotonic()) and not app.runtime_blockers
        can_primary=(usable and not app.router.recovery() and not app.router.line.locked()
                   and not (providers.JOBS.intersection(app.pending)-app.sidecar.jobs.keys()))
        can_local=(app.sidecar.enabled and not app.sidecar.jobs and not app.sidecar.blocker(app)
                   and (can_primary or transport and self.permissions(app).get("backup_ai")))
        if not can_primary and not can_local:
            return
        inputs={}
        contexts={}
        from .demo_frames import spec_for
        for m,c in app.frame_book.active.items():
            if boundary%(m*60):
                continue
            spec=spec_for(a,c)
            if gate(app.d,spec,app.guard,app.d["strategy"]) or not app._spec_for(c,None):
                continue
            rows=app._rows(spec,800,m)
            if len(rows)<120 or rows[-1][0]!=boundary-2*m*60:
                continue
            facts=summary(c,rows,a)
            if not facts:
                continue
            state=facts["regime"]["state"]
            if state in ("unknown","shock","spread","news"):
                continue
            facts["council"]=app.observatory.context(app,c,rows,stamp)
            from . import observatory
            historical=observatory.experience_at(app.j,app.src,c["id"],m,state,stamp)
            if historical:
                facts["recent_sim"]=historical
            inputs[frames.name(m)]=facts
            contexts[m]=dict(id=c["id"],regime=state,atr=rows[-1][9],bar=digest(rows[-1]),
                             close=boundary,spread=a["ask"]-a["bid"])
        if not inputs:
            return
        self.turn+=1
        if can_local and can_primary:
            report=app.observatory.cache.get(app.src,{})
            record=next((v for v in report.get("models",[]) if v["model"]=="ollama"),None)
            can_local=review_peer(record,target-stamp,self.turn)
        self.last=target
        self.cancel=threading.Event()
        now=time.monotonic()
        self.batch=dict(stamp=stamp,target=target,seal=scope(app),primary=None,peer=None,
                    frames=contexts,gaps=app.reflex.snapshot.get("gaps"),bid=a["bid"],ask=a["ask"],tick=a["tick_ms"],used=False,
                    end=now+target-stamp+TTL,started=now,inputs=inputs)
        guard=dict(cancel=self.cancel,deadline=now+target-stamp)
        if can_primary:
            app.submit("outlook",analyze,inputs,_guard=guard)
        if can_local:
            app.sidecar.start(app,"peer",analyze,(inputs,),{"_guard":guard})
        self.message="Đang lập kịch bản trước khi nến đóng."

    def finish(self,app,job,result,stamp):
        q=self.batch
        if not q or not self.current(app,stamp) or stamp>=q["target"] or not result:
            self.message="Lượt lập kế hoạch không kịp hoặc đã bị hủy."
            return
        primary=job=="outlook"
        if primary and result["version"]!=app.model.get("version"):
            return
        if not primary and not app.sidecar.enabled:
            return
        if not primary:
            self.local_version=result["version"]
            self.eligibility=None
        q["primary" if primary else "peer"]=result
        who="deepseek" if primary else "ollama"
        with app.j.db:
            for m,item in q["frames"].items():
                cell=result["choices"][frames.name(m)]
                app.j.db.execute("""INSERT OR IGNORE INTO forecasts VALUES(
                         ?,?,?,?,?,?,?,?,?,?,?,?,NULL,NULL,?,?)""",
                      (app.src,item["id"],m,q["target"],who,result["version"],q["stamp"],stamp,
                       TITLES[cell["direction"]],int(cell["strength"]=="strong"),cell["note"],
                       canonical(q["inputs"][frames.name(m)]),time.monotonic()-q["started"],result["tokens"]//len(q["frames"])+int(m==min(q["frames"]))*int(result["tokens"]%len(q["frames"]))))
        self.message="Đã lập kế hoạch. Chờ nến mới và nhịp giá xác nhận."
        return True

    def inspect(self,app,c,rows,side,score,stamp):
        """Classify a new candidate. Approval is consumed only on the selected frame."""
        self.last_choices={}
        if not self.current(app,stamp):
            return
        q=self.batch
        m=frames.span(c["policy"])//60
        meta=q["frames"].get(m)
        if (q["used"] or not meta or meta["id"]!=c["id"] or q["target"]>stamp or len(rows)<120
                or rows[-1][0]+m*60!=meta["close"] or digest(rows[-2])!=meta["bar"]):
            return
        a=app.account
        if (not meta["close"]*1000<=a["tick_ms"]<(meta["close"]+TTL)*1000
                or indicators.regime(rows)["state"]!=meta["regime"]
                or a["ask"]-a["bid"]>meta["spread"]*1.25+1e-9
                or max(abs(a[f]-q[f]) for f in ("ask","bid"))>.75*meta["atr"]):
            return
        name=frames.name(m)
        answers={}
        primary=q["primary"]
        peer=q["peer"]
        if primary and primary["version"]==app.model.get("version"):
            answers["deepseek"]=primary["choices"][name]
        if peer and app.sidecar.enabled:
            answers["ollama"]=peer["choices"][name]
        source="deepseek"
        if not answers.get(source):
            if not (answers.get("ollama") and disconnected(app) and
                    self.qualified(app,m,peer["version"],stamp)):
                return
            source="ollama"
        cell=answers[source]
        direction=TITLES[cell["direction"]]
        self.last_choices={k:dict(side=TITLES[v["direction"]],strong=v["strength"]=="strong") for k,v in answers.items()}
        if any(TITLES[v["direction"]]!=direction for v in answers.values()):
            self.message="Hai AI bất đồng. Chờ AI chính xét tín hiệu mới."
            return
        confirming=pulse_ok(app,direction) if direction else True
        if direction:
            power=abs(score)/c["policy"]["threshold"]
            if (direction!=side or confirming is None
                    or power<max(1.25 if v["strength"]=="strong" else 1 for v in answers.values())):
                return
        return dict(verdict="consistent" if direction else "abstain",note=cell["note"],route=source,
                   version=app.model["version"],origin=(peer if source=="ollama" else primary)["version"],
                   planned=q["stamp"],target=q["target"],reviews=len(answers),tokens=0,
                   frame=m,side=direction,waiting=not confirming)

    def link(self,app,p):
        if not self.batch:
            return
        q=self.batch
        m=frames.span(p["costs"])//60
        meta=q["frames"].get(m)
        if not meta or p["ref"]!=meta["id"] or p["signal"]+m*60!=meta["close"]:
            return
        with app.j.db:
            app.j.db.execute("""UPDATE forecasts SET signal=?,result=CASE WHEN direction=0 THEN 'wait'
                WHEN direction=? AND (strong=0 OR ?>=1.25) THEN 'match' ELSE 'other' END
                WHERE src=? AND ref=? AND target=? AND signal IS NULL""",
                (p["id"],p["side"],abs(p["score"])/p["threshold"],app.src,p["ref"],q["target"]))

    def consume(self,app,answer,stamp,p):
        if (not answer or not self.current(app,stamp) or self.batch["used"] or
                answer.get("target")!=self.batch["target"] or stamp<answer["target"]):
            return
        self.batch["used"]=True
        self.message="Đã xét một tín hiệu. Không dùng lại kế hoạch."
        if answer["waiting"]:
            self.message="Đã có tín hiệu. Chờ tick xác nhận trong thời hạn kế hoạch."
        return dict(grant=scope(app),end=self.batch["end"],route=answer["route"],target=answer["target"],
                    side=answer["side"],frame=answer["frame"],bar=p["bar"],armed=not answer["waiting"])

    def valid(self,app,claim,stamp):
        if not (self.current(app,stamp) and self.batch["used"] and self.batch["target"]==claim["target"]
                and claim["grant"]==scope(app) and time.monotonic()<claim["end"]
                and (claim["route"]=="deepseek" or app.sidecar.enabled and disconnected(app))):
            return False
        q=self.batch
        m=claim["frame"]
        a=app.account
        from .demo_frames import spec_for
        rows=app._rows(spec_for(a,app.live),800,m)
        meta=q["frames"][m]
        if (len(rows)<120 or digest(rows[-1])!=claim["bar"] or digest(rows[-2])!=meta["bar"]
                or not meta["close"]*1000<=a["tick_ms"]<(meta["close"]+TTL)*1000
                or indicators.regime(rows)["state"]!=meta["regime"]
                or a["ask"]-a["bid"]>meta["spread"]*1.25+1e-9
                or max(abs(a[f]-q[f]) for f in ("ask","bid"))>.75*meta["atr"]):
            return False
        if not claim["side"]:
            return True
        confirm=pulse_ok(app,claim["side"])
        if confirm is None or claim["armed"] and not confirm:
            self.message="Nhịp giá đã đổi hoặc thiếu dữ liệu. Đã hủy tín hiệu."
            return False
        if confirm:
            claim["armed"]=True
            self.message="Tick xác nhận kế hoạch. Kiểm tra lần cuối trước khi gửi."
        return True

    def view(self,app,stamp):
        cfg=self.permissions(app)
        ready=bool(self.current(app,stamp) and not self.batch["used"] and
                   (self.batch["primary"] or self.outage(app,stamp)))
        permitted=oversight.permission(app) if (app.d.get("proof") or {}).get("extras") else {}
        slots=sorted(app.frame_book.active)
        probe=(self.revision(app),app.sidecar.enabled,self.local_version,bool(cfg.get("backup_ai")),
               tuple(app.frame_book.active[m]["id"] for m in slots),stamp//15)
        if not self.eligibility or self.eligibility[0]!=probe:
            eligible=[dict(minutes=m,qualified=bool(app.sidecar.enabled and cfg.get("backup_ai")
                        and self.qualified(app,m,self.local_version,stamp))) for m in slots]
            self.eligibility=probe,eligible
        eligible=self.eligibility[1]
        return dict(permitted=bool(permitted.get("plans")),on=bool(cfg.get("plans")),backup=bool(cfg.get("backup_ai")),
                    revision=probe[0],frames=eligible,backup_ready=any(v["qualified"] for v in eligible),
                    message=self.message,ready=ready,target=self.batch["target"] if ready else None,
                    outage=bool(self.batch and self.outage(app,stamp)),
                    waiting=bool((app.reviews_ai.current or {}).get("claim",{}).get("armed") is False))
