"""Owner-selected timeframes for a single Trial14 Demo position.

The personal selection, per-frame strategies and execution parameters are sealed
before use. Switching the viewed tab or completing a new exploration has no effect
on the strategies allowed to trade. This module never writes an MT5 order.
"""
import math
from . import sizing, demo_learning as learn, demo_context as context, frames, news, oversight
from .learning import scores, moving_averages
from .forward import open_pair
from .replay import costs, before_rollover
from .safeio import digest
from .safety import Denied, gate, insist, matches, valid_caps

SCOPE="learning-frames/1"
ERRORS=(KeyError,ValueError,IndexError,TypeError,OSError,StopIteration,ArithmeticError)


def enabled(d):
    return learn.active(d) and "frames" in d["proof"]


def effective(d,key):
    proof=d.get("proof") or {}
    base=proof.get("frames",{}).get(key)
    route=(d.get("adaptations") or {}).get(key)
    if not route:
        return base
    from . import adaptation
    if (not base or route.get("grant")!=proof.get("frame_approval") or not route.get("evidence") or
            (proof.get("extras") or {}).get("adapt") is not True or not adaptation.same_limits(base,route.get("item"))):
        return
    return route["item"]


def accepted(d,profile,strategy):
    if not enabled(d) or not profile:
        return False
    item=effective(d,str(profile.get("minutes")))
    return bool(item and strategy==item["strategy"] and profile==item["profile"]
                and d["strategy"]==strategy and d["proof"].get("frame_approval"))


def periods(value):
    insist(isinstance(value,list) and value and len(value)<=len(frames.MINUTES) and
           all(type(m) is int and m in frames.MINUTES for m in value) and len(set(value))==len(value),
           "Chọn khung hợp lệ, mỗi khung một lần.")
    return sorted(value)


def record(bundle):
    profile=bundle["profile"]
    execution=bundle["execution"]
    return dict(ref=digest(bundle),profile=profile,strategy=execution["id"],
                stop=profile["stop"] or execution["stop"],take=None if profile["rr"] else execution["take"],
                training=bundle["lesson"]["training"],examples=bundle["lesson"]["examples"])


def reopen(j,a,d,profiles):
    """The EA's proof stays intact on a host-only upgrade. Recheck the separate native consent."""
    if not enabled(d) or not learn.allowed(a):
        return {}
    proof=d["proof"]
    try:
        approved=j.archive.load(proof["frame_approval"])
        decision=approved["decision"]
        items=proof["frames"]
        if not (approved["kind"]==SCOPE and decision["reviewed"] is True and
                approved["binding"]==proof["version"] and decision["protection"]==proof["build"]
                and decision["prior_session"] in (None,d["session"]) and
                decision["source"]==d["source"]==a["source"]==proof["source"] and
                proof["news"]==news.STAMP and decision["lot"]==proof["lot"]==a["minimum"] and decision["caps"]==d["caps"]
                and decision["base"]==d["base"] and decision["frames"]==items and
                decision.get("auto_lot",False) is proof.get("auto_lot",False) and
                decision.get("extras")==proof.get("extras") and decision.get("service_hash")==proof.get("service_hash") and
                items and set(items)<={str(m) for m in frames.MINUTES} and
                proof["owner"] is True and proof["protected"] is True):
            return {}
        out={}
        if not set(d.get("adaptations",{}))<=set(items):
            return {}
        for key,item in items.items():
            if key in d.get("adaptations",{}):
                from . import adaptation
                item=effective(d,key)
                if not item or not adaptation.verified(j,d,key):
                    return {}
            m=int(key)
            saved=j.archive.load(item["ref"])
            training=saved["lesson"]
            profile=profiles[m]
            spec=dict(a,profile=profile)
            policy=saved["execution"]
            if policy.get("management") and key not in d.get("adaptations",{}):
                return {}
            if not (record(saved)==item and saved["kind"]==learn.MODE and saved["source"]==a["source"]
                    and saved["lot"]==a["minimum"] and item["profile"]==profile and profile["minutes"]==m
                    and training==learn.lesson(j,spec,training["training"])
                    and policy==context.execution(training["policy"]) and frames.matches(policy,spec)
                    and saved["costs"]["measured"] and frames.matches(saved["costs"],spec)):
                return {}
            out[m]=dict(id=item["ref"],policy=policy,learning=True,training=training["training"],
                        examples=training["examples"],context=saved["context"],ok=False,compatible=False,
                        forward=[],report=dict(eligible_history=False,costs=saved["costs"],
                                              reason="Mẫu học trên Demo, chưa kiểm định độc lập."))
        if sum(p["policy"]["id"]==d["strategy"] for p in out.values())!=1:
            return {}
        return out
    except ERRORS:
        return {}


def active_item(book,d):
    return next((v for v in book.values() if v["policy"]["id"]==d["strategy"]),None)


def spec_for(a,chosen):
    if not a or not chosen or not chosen.get("learning"):
        return a
    return dict(a,profile=chosen["policy"]["profile"])


class FrameBook:
    def __init__(self):
        self.options={}
        self.keys={}
        self.active={}
        self.last={}
        self.notes={}
        self.evaluations={}
        self.paper_last={}
        self.practice_cache=None

    def practice_view(self,app):
        if not enabled(app.d):
            return {}
        key=(app.src,app.j.db.total_changes)
        if not self.practice_cache or self.practice_cache[0]!=key:
            rows=app.j.db.execute("""SELECT json_extract(s.payload,'$.costs.profile.minutes'),
                count(*),sum(b.status='closed' AND b.measured=1),
                sum(b.status='closed' AND b.measured=1 AND b.net>0),
                sum(b.status='closed' AND b.measured=1 AND b.net<0),max(s.t)
                FROM signals s LEFT JOIN outcomes b ON s.src=b.src AND s.id=b.id AND b.book='practice_B'
                WHERE s.src=? AND s.book='practice' GROUP BY 1""",(app.src,))
            self.practice_cache=key,{m:dict(bars=n,closed=c or 0,wins=w or 0,losses=l or 0,last=t)
                                   for m,n,c,w,l,t in rows}
            for m,item in self.practice_cache[1].items():
                latest=app.j.db.execute("""SELECT t,state,note FROM practice_reviews
                    WHERE src=? AND minutes=? ORDER BY t DESC LIMIT 1""",(app.src,m)).fetchone()
                if latest:
                    item["review"]=dict(at=latest[0],state=latest[1],note=latest[2])
        return self.practice_cache[1]

    def refresh(self,app,stamp):
        a,d=app.account,app.d
        self.active=reopen(app.j,a,d,app.frames.profiles)
        if not learn.allowed(a) or app.offline or (d["enabled"] and not learn.active(d)):
            self.options.clear()
            self.keys.clear()
            return
        if app.j.archive.checking or d["pending"] or d["exposure"] or a["positions"] or a["orders"]:
            return
        for m,profile in app.frames.profiles.items():
            spec=dict(a,profile=profile)
            pinned=self.active.get(m)
            oldref=(d.get("proof") or {}).get("evidence")
            latest=app.j.db.execute("SELECT max(rowid) FROM ideas WHERE src=? AND minutes=? AND valid=1",
                                   (app.src,m)).fetchone()[0]
            key=(app.src,digest(profile),latest,oldref,pinned and pinned["id"])
            if self.keys.get(m)==key and m in self.options:
                continue
            self.keys[m]=key
            self.options.pop(m,None)
            choice=None
            try:
                if pinned:
                    # Fresh approval starts from the approved base for learned exits.
                    # Prospective adapt/exit authority belongs to the previous grant.
                    old=d["proof"]["frames"][str(m)] if pinned["policy"].get("management") else pinned
                    choice=learn.lesson(app.j,spec,old["training"])
                elif learn.active(d) and not enabled(d) and m==app.profile["minutes"]:
                    old=learn.runtime(app.j,spec,d)
                    if old:
                        choice=learn.lesson(app.j,spec,old["training"])
                elif not d["enabled"] and m==app.profile["minutes"] and app.lesson:
                    choice=learn.lesson(app.j,spec,app.lesson["training"])
                if not choice:
                    choice=learn.choose(app.j,spec,stamp)
                if choice:
                    self.options[m]=choice
            except ERRORS:
                continue

    @staticmethod
    def _cloud_busy(app):
        return app.router.external and app.router.line.locked()

    def view(self,app):
        a,d=app.account,app.d
        if app.offline or not learn.allowed(a) or (d["enabled"] and not learn.active(d)):
            return None
        selected=(sorted(int(k) for k in d["proof"]["frames"]) if enabled(d) else
                  [app.profile["minutes"]] if learn.active(d) else [])
        refresh=bool(learn.active(d) and (not learn.build_allowed(app)
                    or enabled(d) and not self.active))
        choices=[]
        for m in frames.MINUTES:
            v=self.options.get(m)
            profile=app.frames.profiles[m]
            if not v or v["policy"]["profile"]!=profile:
                choices.append(dict(minutes=m,available=False))
                continue
            p=context.execution(v["policy"])
            choices.append(dict(minutes=m,available=True,style=p["style"],examples=v["examples"],
                         stop=profile["stop"] or p["stop"],take=None if profile["rr"] else p["take"],
                         rr=profile["rr"],adaptive=profile["adaptive"],limits=profile["limits"]))
        revision=digest([app.src,app.frames.profiles,{m:v["training"] for m,v in self.options.items()},
                        d["session"],d["proof"] and d["proof"].get("frame_approval"),app.receipt.get("protection")])
        reasons=app.eligible(learning=True,group=True)
        if not self.options:
            reasons.append("Đang kiểm tra mẫu học theo khung.")
        live=active_item(self.active,d)
        blocked={}
        for m,c in self.active.items():
            reasons_for_frame=gate(d,spec_for(a,c),app.guard,d["strategy"])
            if reasons_for_frame:
                blocked[m]=reasons_for_frame[0]
            elif not app._spec_for(c,None):
                blocked[m]="Quy cách hoặc chi phí đã thay đổi."
        waiting=""
        if (enabled(d) and not d["paused"] and not d["exposure"] and not d["pending"]
                and not app.reviews_ai.current and not app.reviews_ai.ticket and self._cloud_busy(app)):
            waiting="AI đang xử lý lượt trước. Khi rảnh, TRACE sẽ kiểm tra lại nến còn hiệu lực."
        diagnostics={}
        for m,c in self.active.items():
            p=c["policy"]
            result=self.evaluations.get(m,{})
            diagnostics[m]=dict(style=p["style"],averages=moving_averages(p),threshold=p["threshold"],
                                **(result if result.get("ref")==c["id"] else {}))
        return dict(auto_lot=sizing.enabled(d,app.receipt.get("sizing")),size_ready=(app.guard or {}).get("protection")==sizing.PROTOCOL,
                    diagnostics=diagnostics,practice=self.practice_view(app),choices=choices,blocked=blocked,waiting=waiting,revision=revision,approved=selected,reasons=reasons,upgrade=refresh,
                    current=live["policy"]["profile"]["minutes"] if live else app.profile["minutes"],
                    notes=dict(self.notes),lot=a["minimum"],multi=enabled(d))

    def proposal(self,app,params):
        a,d,g=app.account,app.d,app.guard
        menu=self.view(app)
        insist(menu and not menu["reasons"] and params.get("reviewed") is True
               and params.get("revision")==menu["revision"],"Kiểm tra lại tài khoản, bài học và quyền Demo.")
        minutes=periods(params.get("minutes"))
        auto_lot=params.get("auto_lot",False)
        insist(type(auto_lot) is bool and (not auto_lot or menu["size_ready"] and d["enabled"] and
               not (params.get("extras") or {}).get("plans")),"Tính lot cần EA 23.11 và phân tích sau khi nến đóng.")
        if d["enabled"]:
            insist(learn.active(d) and d["proof"].get("accepted") and matches(d,a,g)
                   and g["learning"] and g["lock"]=="ok" and not g["closing"] and not g["pending"]
                   and not app.reviews_ai.current and not app.reviews_ai.ticket,
                   "Chờ phiên đang chạy hoàn tất đối chiếu.")
        bundles={}
        for m in minutes:
            choice=self.options.get(m)
            profile=app.frames.profiles[m]
            insist(choice and choice["policy"]["profile"]==profile,"Cần bài học cùng khung và cấu hình.")
            insist(not choice["policy"].get("management"),
                   "Phương pháp thoát mới cần kiểm chứng theo đúng phiên vừa duyệt.")
            spec=dict(a,profile=profile)
            bundle=learn.prepare(app.j,spec,app.observed,choice)
            execution=context.execution(choice["policy"])
            bundle.update(execution=execution,context=context.reproduce(app.j,choice,execution))
            bundles[str(m)]=bundle
        caps=d["caps"] if d["enabled"] else {k:max(b["caps"][k] for b in bundles.values()) for k in frames.KEYS}
        insist(valid_caps(caps),"Thiếu giới hạn phiên.")
        k=next(iter(bundles.values()))["costs"]
        if d["enabled"]:
            insist(k["slip"]<=d["proof"]["slippage"] and k["fee"]<=d["proof"]["cost"],
                   "Chi phí hiện tại vượt phạm vi đã duyệt.")
        detail=dict(auto_lot=auto_lot,minutes=minutes,frames={m:record(v) for m,v in bundles.items()},caps=caps,
             base=d["base"] if d["enabled"] else a["equity"],lot=a["minimum"],source=app.src,
             learning=True,reviewed=True,boot=g["boot"],protection=app.receipt["protection"],
             extras=oversight.normalize(params.get("extras"),app.router.choice),service_hash=digest(app.router.choice),
             prior_session=d["session"],revision=menu["revision"],model=app.router.choice["model"],
             prior_grant=(d.get("proof") or {}).get("frame_approval"),paused=d["paused"])
        return detail,bundles

    def grant(self,app,decision,stamp):
        expected,bundles=self.proposal(app,decision)
        insist(all(decision.get(k)==v for k,v in expected.items()) and decision.get("profile")==app.profile,
               "Chi phí, bài học, tài khoản hoặc khung đã thay đổi. Cần xem lại.")
        a,d,g=app.account,app.d,app.guard
        first=bundles[str(decision["minutes"][0])]
        strategy=first["execution"]["id"]
        for m,b in bundles.items():
            insist(app.j.archive.store(b)==decision["frames"][m]["ref"],"Không lưu được mẫu đã kiểm tra.")
        previous=d["enabled"]
        version=d["proof"]["version"] if previous else digest([decision,app.receipt])
        approval=app.j.archive.store(dict(kind=SCOPE,decision=decision,binding=version,t=stamp))
        common=dict(auto_lot=decision["auto_lot"],frames=decision["frames"],frame_approval=approval,build=decision["protection"],
                    extras=decision["extras"],service_hash=decision["service_hash"])
        if previous:
            # An owner-approved host or set change never resets the EA, account day,
            # ceiling, high-water mark or pause. It cannot clear even one lock.
            proof=dict(d["proof"],**common)
            update=dict(d,proof=proof,strategy=strategy,epoch=d["epoch"]+1,adaptations={})
            insist(reopen(app.j,a,update,app.frames.profiles),"Không xác nhận được quyền của các khung.")
            app.control.data=update
            app.control.persist()
        else:
            k=first["costs"]
            proof=dict(owner=True,protected=True,version=version,source=app.src,approval=approval,
                       strategy=strategy,slippage=2*k["slip"],cost=2*k["fee"],approved_at=stamp,
                       evidence=digest(first),news=news.STAMP,mode=learn.MODE,lot=first["lot"],**common)
            app.control.activate(a,g,decision["caps"],proof,decision["base"])
        self.active=reopen(app.j,a,app.d,app.frames.profiles)
        app.adaptation.reset()
        app.plans.clear("Chờ lượt lập kế hoạch mới theo phiên đã duyệt.")
        app.live=active_item(self.active,app.d)
        insist(app.live,"Không đọc được mẫu đã duyệt. Giữ chặn mở mới.")
        app.shadow=self.active.get(app.profile["minutes"])
        app.offer=None
        app.next_scan=True
        app.last_signal=app.last_watch=None
        app.watching.clear()
        self.notes.clear()
        self.evaluations.clear()
        self.last.clear()
        app.reviews_ai.invalidate(app,stamp)
        if not previous:
            app.terminal.permit(a,app.d,g,stamp)
            app.stop_request=None
            app.j.put("last_stop",None)
        app.notify("notice","Đã duyệt khung Demo "+", ".join(frames.name(m) for m in decision["minutes"])+
                   (". Giữ nguyên phiên và mốc vốn." if previous else ". Chờ xác nhận từ EA."),
                   dict(lot=decision["lot"]),approval)

    def paper(self,app,material):
        """Create isolated A/B observations. AI opinions can never authorize these records."""
        a,d=app.account,app.d
        if (not enabled(d) or not self.active or not learn.allowed(a) or a["source"]!=d["source"]
                or not app.settings["research"] or app.next_scan or not a["fresh"] or not app.available_space
                or app.control.broken or app.read_error or app.info.get("conflicts")
                or app.quality.get("state")!="ok" or d["locks"] or d.get("gap")
                or app.offline or app.j.archive.checking):
            return
        for m,choice in self.options.items():
            if not learn.paper_only(d,m) or choice["policy"]["profile"]!=app.frames.profiles[m]:
                continue
            width=m*60
            if a["tick_ms"]//1000%width>=60:
                continue
            spec=dict(a,profile=app.frames.profiles[m])
            bars=app._rows(spec,800,m)
            if len(bars)<120 or not width<=a["tick_ms"]//1000-bars[-1][0]<width+60:
                continue
            candle=bars[-1][0]
            if self.paper_last.get(m)==candle:
                continue
            try:
                policy=context.execution(choice["policy"])
                k=costs(spec,app.observed)
                if not k["measured"] or not frames.matches(policy,spec):
                    continue
                ref=app.j.archive.store(dict(kind=learn.MODE,paper_only=True,source=app.src,
                                      training=choice["training"],execution=policy))
                p=app.practice.signal(spec,bars,policy,ref,k,learning=True,
                        skip="Chỉ quan sát khi có tin." if material else None)
                self.paper_last[m]=candle
                if p:
                    app.report_due=True
                    if p["status"]=="open":
                        app.reviews_ai.observe_paper(app,p,bars,m)
            except ERRORS:
                self.notes[m]="Chưa đủ dữ liệu cho lệnh ảo."

    def scan(self,app,stamp):
        """Select at most one closed-bar signal for review. Never queue the other frames."""
        a,d,g=app.account,app.d,app.guard
        if (not enabled(d) or d["paused"] or not self.active or not a or not a["fresh"] or not learn.allowed(a)
                or not app.settings["research"] or app.settings["manual"] or app.offline or app.read_error
                or app.runtime_blockers or app.next_scan or (not app.model.get("ready") and not app.plans.outage(app,stamp)) or d["exposure"]
                or app.reviews_ai.current or app.reviews_ai.ticket or "entry" in app.pending
                or app.event_check or app.calendar.blocker(stamp) or app.control.broken
                or not learn.build_allowed(app)):
            return
        # Do not consume the bar or start the virtual pair behind another cloud call.
        # Once free, read fresh quotes and run all eligibility checks from scratch.
        pre=app.plans.current(app,stamp) and bool(app.plans.batch["primary"] or app.plans.outage(app,stamp))
        if (self._cloud_busy(app) and not pre) or not app.adaptation.before_entry(app,stamp):
            return
        candidates=[]
        for m,c in self.active.items():
            spec=spec_for(a,c)
            width=m*60
            if spec["profile"]!=app.frames.profiles[m]:
                return
            if gate(d,spec,g,d["strategy"]) or not app._spec_for(c,None):
                continue
            # Learning observations belong to a bar, not the whole timeframe.
            # The account gate above is the only owner of Demo exposure.
            rows=app._rows(spec,800,m)
            if (not rows or frames.seconds(rows[-1])!=width or rows[-1][0]%width
                    or not width<=a["tick_ms"]//1000-rows[-1][0]<width+60
                    or not before_rollover(a["tick_ms"]//1000,width)):
                self.notes[m]="Chờ nến "+frames.name(m)+" tiếp theo đóng."
                continue
            key=digest([app.src,c["id"],rows[-1][0]])[:28]
            if self.last.get(m)==key:
                continue
            if app.j.db.execute("SELECT 1 FROM signals WHERE id=?",(key,)).fetchone():
                self.last[m]=key
                self.notes[m]="Nến đã được xét. Chờ nến tiếp theo."
                continue
            policy=c["policy"]
            try:
                ind=context.indicators(rows)
                score=scores(policy,rows)[-1]
                if not ind or not math.isfinite(score) or not policy["threshold"]>0:
                    self.notes[m]="Thiếu chỉ báo để đánh giá nến vừa đóng."
                    continue
                side=int(score>=policy["threshold"])-int(score<=-policy["threshold"])
                priority=context.rank(side,score,policy,ind,(a["ask"]-a["bid"])/rows[-1][9],rows[-1][4]-rows[-1][1]) if side else 0
            except ERRORS:
                self.notes[m]="Chưa tính được tín hiệu cho nến này."
                continue
            candidates.append((priority,m,side,c,spec,rows,score,key))
        if not candidates:
            return
        candidates.sort(key=lambda row:(-row[0],row[1]))
        best,winning,direction=candidates[0][:3]
        conflict=direction and any(side==-direction and rank>=.9*best for rank,_,side,*_ in candidates[1:])
        selected=None
        for priority,m,side,c,spec,rows,score,key in candidates:
            reason=None
            if side and conflict:
                reason="Hai khung trái hướng có điểm gần nhau. Đứng ngoài."
            elif side and m!=winning:
                reason="Ưu tiên đánh giá "+frames.name(winning)+". Không xếp hàng tín hiệu này."
            p=app.forwards.signal(spec,rows,c["policy"],c["id"],costs(spec,app.observed),
                                  score=score,learning=True,skip=reason)
            if not p:
                continue
            self.last[m]=key
            app.plans.link(app,p)
            if side and (conflict or m!=winning):
                app.observatory.classify(app,p,"conflict" if conflict else "competing")
            app.report_due=True
            self.notes[m]=p.get("reason") or "Đã chọn tín hiệu để AI đánh giá."
            self.evaluations[m]=dict(ref=c["id"],at=p["created"],score=p["score"],
                                     reason=p.get("reason") or "Đạt ngưỡng xét của chiến lược.")
            if p["status"]=="open" and m==winning and not conflict:
                selected=c,spec,rows,p
        if not selected:
            return
        c,spec,rows,p=selected
        planned=None if sizing.enabled(d,app.receipt.get("sizing")) else app.plans.inspect(app,c,rows,p["side"],p["score"],stamp)
        if not planned and (not app.model.get("ready") or self._cloud_busy(app) or app.router.recovery()):
            self.notes[winning]="Kế hoạch không còn phù hợp. Chờ lần phân tích mới."
            return
        # Keep the EA session and risk envelope. Switch only while flat and before
        # recording a review. Subsequent dispatch checks the bound epoch and ref.
        if d["strategy"]!=c["policy"]["id"]:
            d.update(strategy=c["policy"]["id"],epoch=d["epoch"]+1)
            app.control.persist()
            if planned:
                from .planning import scope
                app.plans.batch["seal"]=scope(app)
            app.terminal.beat(spec,d,g,True,stamp)
        app.live=c
        if learn.authorized(d,spec,c) and not gate(d,spec,g,d["strategy"]):
            app.reviews_ai.start(app,p,rows,stamp,planned=planned)
