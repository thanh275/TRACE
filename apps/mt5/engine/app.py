"""Orchestrator. Only this thread changes account, owner or UI state.

No sockets accept requests. The signed Mac host exchanges JSON on inherited pipes.
Slow model, document and numerical work is isolated from the heartbeat and the stop path.
"""
import json
import math
import os
import queue
import threading
import time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

from . import live_context, providers, telegram, contextpack, frames, qwen, library, research, chat, recovery, news, comparison, proposals, ledger
from .desk import Desk
from .mt5_link import DemoLink
from . import execution, sizing, trade_review, demo_learning, demo_frames, assistant, reflex, experience, oversight, adaptation, planning, observatory
from . import evolution, economy, macro, micro, reference as external_data
from .forward import Forward,history,open_pair
from .multiframe import Timeframes
from .journal import Journal,Memory,now,normalize,QUOTA,Damaged,fresh_id
from .market import Market,FrameError,MonitorOnly,key_for,compare_indicators,quality_issue
from .safeio import APP_HOME,EXCHANGE,canonical,digest,read_bytes,plain,directory
from .safety import trace_book,verified_protection,protection_warning
from .safety import Safety,Confirmations,Denied,insist,reference,gate,matches,exit_options,valid_caps,identity
from .terminal import (ADAPTIVE_REVISIONS,Terminal,FillConflict,BeforeDelivery,add_decision,update_decision,demo_rows,
                       management_record,final_response,interval,response_details)
from .reports import report,equity_metric,periodic,training_review
from .replay import costs,STANDARDS,replay_limits

APPROVAL_ACTIONS=("activate","reopen","redeliver","learn_demo","learn_frames")
LOCK_TEXT={
    "storage":"Không xác minh được lưu trữ hoặc khóa.","cash":"Có biến động vốn cần đối chiếu.",
    "day":"Đã chạm trần ngày hoặc chưa đủ mốc đầu ngày.","gap":"Thiếu bằng chứng khi từng có rủi ro.",
    "emergency":"Chủ dự án đã dừng khẩn cấp.","drawdown":"Đã chạm ngưỡng giảm 30% từ đỉnh.",
    "sl":"Chưa xác nhận đủ SL và TP trên máy chủ.","foreign":"Chưa xác minh được quyền quản lý lệnh. TRACE đang đối chiếu với MT5.",
    "ambiguous":"Chưa đối chiếu được phản hồi.","history":"Lịch sử khớp thay đổi.","quality":"Dữ liệu cần kiểm tra."
}

def readable_error(exc):
    return str(exc)[:350] if isinstance(exc,(Denied,FrameError,Damaged,qwen.ModelUnavailable,providers.ServiceError,providers.Limit)) else \
        "Không hoàn tất được thao tác. Đã giữ trạng thái an toàn."


def diagnostic_location(exc):
    # Only static Python symbols from the bundled engine, never paths, input or locals.
    tb=exc.__traceback__
    where=None
    while tb:
        frame=tb.tb_frame
        name=frame.f_globals.get("__name__","")
        module=name[7:] if name.startswith("engine.") else ""
        fn=frame.f_code.co_name
        if module.isidentifier() and fn.isidentifier():
            where=f"{module}.{fn} · dòng {tb.tb_lineno}"
        tb=tb.tb_next
    return where


def display_marks(item):
    # Only summarize the UI copy. The sealed chronological evidence stays intact.
    marks=item.pop("marks",None)
    if marks:
        item["floating"]=dict(peak=marks[-1][0],low=min(v for _,v in marks),
                              drawdown=max(h-v for h,v in marks))


def status_reference(a,g):
    if not a:
        return None
    return dict(server=a["server"],symbol=a["symbol"],alias=a["account"][:8].upper(),
           mode=a["margin_mode"],currency=a["currency"],equity=a["equity"],balance=a["balance"],
           connected=a["connected"],fresh=a["fresh"],age=a["age"],quote_age=a["quote_age"],build=a["build"],
           positions=a["positions"],orders=a["orders"],foreign=a["foreign"],
           outside_positions=a.get("outside_positions",0),outside_orders=a.get("outside_orders",0),
           trade_permission=bool(a["can_trade"] and a["terminal_trade"] and a["can_ea"]),
           guard=bool(g and g["ready"]),ea_enabled=bool(g and g["enabled"]),minimum=a["minimum"],
           step=a["step"],server_offset=a["server_time"]-a["utc"])


class App:
    def __init__(self,home=APP_HOME,exchange=EXCHANGE,*,offline=False,proof=None):
        self.home=directory(home)
        self.offline=offline
        if offline and (self.home==APP_HOME or plain(exchange)==EXCHANGE):
            raise Denied("Mẫu phải tách khỏi môi trường vận hành.")
        self.terminal=Terminal(exchange)
        self.j=Journal(self.home)
        self.memory=Memory(self.home,self.j.get("last_src",""))
        self.last_pack=None
        self.learned_key=None
        self.learned=[]
        self.market=Market(self.home/"market.sqlite")
        self.control=Safety(self.j)
        self.bot=telegram.Telegram()
        self.forwards=Forward(self.j)
        self.practice=Forward(self.j,"practice")
        self.candidates=Forward(self.j,"watch")
        self.event_trials=Forward(self.j,"event")
        self.event_check=None
        self.event_key=None
        self.watching=[]
        self.last_watch=None
        self.confirm=Confirmations()
        micro.install(self.j)
        experience.install(self.j)
        adaptation.install(self.j)
        self.adaptation=adaptation.Runner()
        self.lessons_audit=None
        self.desk=Desk()
        self.public_calendar=macro.Monitor()
        self.reference=external_data.Link(self.home)
        self.worker=ThreadPoolExecutor(2,thread_name_prefix="research")
        self.model_workers={}
        self.panel_open=False
        self.local_models=None
        self.context_worker=ThreadPoolExecutor(1,thread_name_prefix='context-monitor')
        self.history_open=False
        self.feed_worker=ThreadPoolExecutor(1,thread_name_prefix="library")
        self.storage_worker=ThreadPoolExecutor(1,thread_name_prefix="storage")
        self.j.archive.scan_with(self.storage_worker)
        self.pending={}
        self.progress=queue.Queue()
        self.cancel=threading.Event()
        self.stop_backup=threading.Event()
        self.active=None
        self.active_src=None
        self.memory_epoch=0
        self.question=None
        self.account=self.guard=None
        self.src=self.j.get("last_src","")
        self.offset=self.j.get("server_offset",0)
        self.info=self.j.get("coverage:"+self.src,{})
        self.monitor=None
        self.market_status="Đang kiểm tra MT5."
        self.guard_status="Chưa có xác nhận từ EA."
        self.quality={}
        self.observed=self.j.get("tariff:"+self.src)
        self.local_efforts=[]
        self.model=dict(name=qwen.MODEL,ready=False,message="Đang kiểm tra")
        self.health=qwen.Health()
        self.runtime_blockers=[]
        self.last_history=None
        self.last_snapshot=0
        self.plan_watch=None
        self.halt_watch=None
        self.machine={}
        self.defaults=dict(research=True,web=True,keep_awake=False,alerts=False,login=False,manual=False)
        self.settings={**self.defaults,**self.j.get("settings",{})}
        self.router=providers.Router(self.home,self.j.get("provider"))
        local_name=None if self.router.external else self.router.choice["model"]
        self.model_sample=live_context.ModelSample(local_name)
        if local_name:
            self.model["name"]=local_name
        self.watch=oversight.Watch(self)
        self.plans=planning.Plans(self.j)
        self.observatory=observatory.Observatory(self.j,self.d)
        self.reflex=reflex.Stream()
        self.sidecar=assistant.Local(self)
        self.reviews_ai=trade_review.Reviews()
        self.lesson=None
        self.lesson_scope=None
        if self.router.external:
            self.model=self.router.status()
        if not self.settings["research"]:
            self.router.stopped.set()
        self.series=frames.Series(self.market)
        self.profile=frames.normalize(self.j.get("profile:"+self.src,frames.defaults()))
        self.frames=Timeframes(self.j,self.src,self.profile)
        self.frame_book=demo_frames.FrameBook()
        self.timers={}
        self.live=self.shadow=self.offer=None
        self.latest_news=[]
        self.feed_name=None
        self.now_status="Đang kiểm tra dữ liệu và khóa."
        self.alert=None
        self.connection_alert=None
        self.stop_request=self.j.get("last_stop")
        self.install_job=None
        self.install_status=""
        self.receipt=proof or {}
        self.control.size_scope=self.terminal.size_scope=self.receipt.get("sizing")
        self.calendar=economy.Calendar(self.j,self.terminal,self.receipt)
        self.selected="activity"
        self.trade_page=self.task_page=self.event_page=0
        self.event_filter="all"
        self.period="day"
        self.back=0
        self.query=""
        self.current_detail=None
        self.cached_report={}
        self.tick_summary=None
        self.older_ticks=None
        self.reactions=[]
        self.reviews=[]
        self.reader_missing=False
        self.read_error=False
        self.digital_signature=None
        self.next_scan=True
        self.available_space=True
        self.guard_confirmed=False
        self.waiting_close=False
        self.protection_warning=""
        self.observed_foreign=None
        self.exit_safe=False
        self.closing=False
        self.last_signal=None
        self.last_event=None
        self.link=DemoLink()
        self.last_guard_sent=None
        self.state_revision=0
        self.market_epoch=0
        self.failed_check=None
        self.report_due=True
        self._initialized=False
        if self.control.data["enabled"]:
            self.control.disconnect()
        self.j.event("start","Đã mở TRACE trên Mac.",dict(mode="Mẫu cách ly" if offline else "MT5 Exness Demo",
            read_only=not self.control.data["enabled"]))

    @property
    def d(self):
        return self.control.data

    def due(self,key,interval,force=False):
        t=time.monotonic()
        if force or t-self.timers.get(key,-1e12)>=interval:
            self.timers[key]=t
            return True
        return False

    def notify(self,level,text,meta=None,key=None):
        self.alert=dict(kind=level,title=text,t=now())
        if not self.control.broken:
            self.j.event(level,text,meta,key)
        self.report_due=True

    def submit(self,name,fn,*args,**kwargs):
        if name not in self.pending:
            if self.sidecar.handles(self,name):
                self.sidecar.start(self,name,fn,args,kwargs)
                return
            pool=self.feed_worker if name=="feed" else self.worker
            if name in providers.JOBS:
                guard=dict(generation=self.router.generation,**kwargs.pop("_guard",{}))
                if name in ("study","idea","explore","compare","improve"):
                    guard["cancel"]=self.cancel
                router=self.router.for_job(name)
                if not self.router.external:
                    lane=providers.LANES[name]
                    if lane=="research" and self.model_sample.shorten(now(),self.d,self.account):
                        guard["short_idle"]=True
                    if lane not in self.model_workers:
                        self.model_workers[lane]=ThreadPoolExecutor(1,thread_name_prefix="trace-"+lane)
                    pool=self.model_workers[lane]
                self.pending[name]=pool.submit(router.run_guarded,name,guard,fn,*args,**kwargs)
            else:
                self.pending[name]=pool.submit(fn,*args,**kwargs)
            if not kwargs.get("seed") and (name!="study" or self.model["ready"]):
                self.health.start(name,time.monotonic())

    def _new_source(self,a):
        if self.d["enabled"] and self.d["source"]!=a["source"]:
            if a["connected"]:
                raise MonitorOnly("demo",a["account"],a["server"],a["currency"],
                                  len(a["positions"]),len(a["orders"]),a["utc"],"switch")
            raise FrameError("Tài khoản khác phiên Demo đã duyệt. Đã chặn mở mới.")
        if self.src==a["source"]:
            return
        if self.active and self.active_src==self.src and not self.cancel.is_set():
            self.cancel.set()
            if self.src:
                self.j.progress(self.active["id"],"review","Nguồn MT5 đã đổi. Giữ nhiệm vụ cũ để xem lại.",0)
            else:
                self.j.progress(self.active["id"],"queued","Đã nhận diện nguồn đầu tiên, chuẩn bị tiếp tục.",0)
        if self.src and not self.d["enabled"] and not self.control.broken:
            self.j.reader_status(False,now(),switch=True)
        if "compare" in self.pending:
            self.cancel.set()
        self.desk.cancel()
        self.router.invalidate()
        self.adaptation.reset()
        self.calendar.reset(a["source"])
        self.src=a["source"]
        self.memory.bind(self.src)
        self.history_open=False
        self.bot.attach(self,{})
        self.last_pack=None
        self.profile=frames.normalize(self.j.get("profile:"+self.src,frames.defaults()))
        self.frames=Timeframes(self.j,self.src,self.profile)
        self.frame_book=demo_frames.FrameBook()
        self.market_epoch+=1
        self.j.put("last_src",self.src)
        with self.j.db:
            self.j.db.execute("UPDATE tasks SET src=? WHERE src='' AND state NOT IN ('done','cancelled')",(self.src,))
        self.trade_page=self.task_page=self.event_page=0
        for timer in ("first_history","fees","spec","status_cache","schedule","owner_review",
                      "pending_tasks","explore","past","past_request","coverage","draft","registry",
                      "errors","deals","period","literature"):
            self.timers.pop(timer,None)
        self.failed_check=None
        self.observed_foreign=None
        self.runtime_blockers=[]
        self.reviews=[]
        self.last_signal=None
        self.report_due=True
        self.cached_report={}
        self.last_history=None
        self.last_snapshot=0
        self.confirm.pending=None
        self._forget_question()
        self.memory_epoch+=1
        self.alert=None
        self.connection_alert=None
        self.event_filter="all"
        self.event_key=self.event_check=None
        self.observed=self.j.get("tariff:"+self.src)
        self.quality={}
        self.live=self.shadow=self.offer=None
        self.watching.clear()
        self.last_watch=None
        self.latest_news=[]
        self.info={}
        self.next_scan=True
        self.j.event("market","Đã nhận diện MT5 Exness Demo.",{"symbol":a["symbol"],"mode":a["margin_mode"]})

    def _read_guard(self):
        try:
            self.guard=self.terminal.read_guard(self.account)
            g=self.guard
            self.account=trace_book(self.account,g)
            self.guard_status=("EA đang theo dõi." if g["enabled"] else "EA hiện chỉ quan sát.")
            if not g["ready"]:
                self.guard_status=("Cần đúng TraceGuard hỗ trợ khung thời gian và cả TP/SL."
                                   if not g.get("learning_capable") and g["protection"]!="brackets-v2" else "EA chưa sẵn sàng.")
            if self.d["enabled"] and self.d["session"]!=g["session"]:
                self.guard_status="Chưa khớp phiên đã duyệt."
            if g["session"]!="-" and not matches(self.d,self.account,g):
                old=self.j.get("capital:"+g["session"]) if self.d["enabled"] and \
                    self.d["proof"].get("previous")==g["session"] else None
                if not old or not matches(old,self.account,g):
                    self.last_history=None
                    g["history"]=False
                    self.guard_status="Phiên EA chưa được xác nhận trên Mac này."
            receipt=(g["account"],g["session"],g["boot"],g["decision"],g["result"],g["last_deal_utc"],g["flat"])
            if g["history"] and self.due("deals",1.2,receipt!=self.last_history):
                try:
                    v=self.terminal.ingest(self.j,self.account,g)
                    self.last_history=receipt
                    self.last_snapshot=now()
                    # Guard deal snapshots may include one side of an unfinished trade.
                    # They are not evidence of completed round-trip costs.
                    if v["added"]:
                        self.next_scan=True
                        self.notify("trade","Đã đối chiếu thêm lần khớp Demo.",{"count":v["added"]})
                except FileNotFoundError:
                    self.last_history=None
                    g["history"]=False
                except FrameError as exc:
                    self.last_history=None
                    g["history"]=False
                    if self.d["enabled"] and isinstance(exc,FillConflict):
                        self.control.lock("history")
                        self.control.persist()
            if receipt!=self.last_history or not 0<=now()-self.last_snapshot<=4:
                g["history"]=False
            if self.d["enabled"] and matches(self.d,self.account,g):
                p=self.d["pending"]
                if p and g["decision"]==p["id"]:
                    result=g["result"]
                    exact=final_response(self.j,self.account,g,p)
                    if not exact and result in ("filled","partial_final","rejected"):
                        result="unknown"
                    if self.plan_watch and self.plan_watch[0]==p["id"]:
                        elapsed=(time.monotonic()-self.plan_watch[1])*1000
                        interval(self.j,p["id"],response_ms=elapsed,confirmed_ms=elapsed if exact else -1)
                        if exact:
                            self.plan_watch=None
                    update_decision(self.j,p["id"],result,response_details(g,p))
                    self.control.response(p["id"],"filled" if result=="partial_final" else result,exact)
                if self.d["pending"] and now()>=p["expires"]+3 and getattr(self,"late_plan",None)!=p["id"]:
                    self.late_plan=p["id"]
                    self.notify("danger","Chưa xác nhận kết quả ý định Demo. Đã chặn mở mới và không gửi lại.")
                if self.stop_request and g["ack"]==self.stop_request.get("id"):
                    if not self.stop_request.get("ack"):
                        self.stop_request["ack"]=True
                        if self.halt_watch and self.halt_watch[0]==self.stop_request["id"]:
                            self.stop_request["ack_ms"]=round((time.monotonic()-self.halt_watch[1])*1000,1)
                        self.j.put("last_stop",self.stop_request)
                    if g["flat"] and g["history"] and not self.d["pending"] and not self.account["positions"] and not self.account["orders"]:
                        if not self.stop_request.get("done"):
                            self.stop_request["done"]=True
                            if self.halt_watch and self.halt_watch[0]==self.stop_request["id"]:
                                self.stop_request["flat_ms"]=round((time.monotonic()-self.halt_watch[1])*1000,1)
                            self.j.put("last_stop",self.stop_request)
                            self.notify("notice","EA đã xác nhận TRACE không còn vị thế hay lệnh chờ.")
                        self.exit_safe=self.waiting_close
        except (FileNotFoundError,FrameError):
            self.guard=None
            self.guard_status="Chưa có xác nhận từ EA."

    def _lock_note(self,key):
        if key=="quality":
            return self._quality_note()
        if key=="gap" and self.d["locks"]==["gap"]:
            if self.link.message:
                return self.link.message
            if self.d["paused"]:
                return "Đang tạm dừng theo yêu cầu. Chưa đối chiếu gián đoạn MT5."
            if getattr(self,"gap_note",""):
                return self.gap_note
        return LOCK_TEXT.get(key,key)

    def _quality_note(self):
        issue=quality_issue(self.info,self.quality)
        if issue=="indicators":
            return "RSI, EMA hoặc ATR tính lại lệch với MT5. Đang khóa mở mới."
        if issue=="waiting" and self.info.get("repair_minutes"):
            return "Thiếu tick ở nến đã đóng. TRACE sẽ tự đọc bù từ MT5 khi tài khoản trống và đối chiếu lại giá trước khi xét lệnh."
        if issue=="waiting":
            return "Giá mua và bán giữ nguyên, cờ tick thay đổi. Chờ nến M1 đóng và khớp đủ tick trước khi mở mới."
        if issue=="conflict":
            return f'Còn {self.info["conflicts"]} khác biệt về tick hoặc nến M1 chưa xác minh với MT5.'
        if not self.account or not self.account.get("fresh") or self.quality.get("state")!="ok":
            return "Chờ báo giá mới và kiểm tra lại nến M1 cùng chỉ báo MT5."
        return "Dữ liệu hiện tại đã khớp. TRACE còn phải xác minh nguyên nhân khóa cũ và đối chiếu phiên EA."

    def _scan_market(self,a):
        if not self.available_space:
            return
        self.j.archive.check(20*1024**2)
        before=self.info.get("last")
        added=self.market.sync(self.terminal,a)
        past=None
        if (not self.info.get("repair_minutes") and not self.offline and not self.d["enabled"] and not self.d["locks"] and not self.control.broken
                and not (self.guard or {}).get("enabled") and not self.d["exposure"] and not self.d["pending"]
                and self.settings["research"] and self.info.get("bars",0)>=900 and
                research.resource_plan(self.machine)[0]=="normal" and self.due("past",2)):
            past=self.market.past_page(self.terminal,dict(a,profile=self.frames.profiles[max(frames.MINUTES)]),now(),request=self.due("past_request",4),deep=True)
        if past=="stored" or added["bars"] or self.market.recheck or self.info.get("pending_flags") or not self.info or self.due("coverage",6):
            self.info=self.market.info(a)
            if self.info.get("bars") and (added["bars"] or self.due("status_cache",60)):
                self.j.put("coverage:"+self.src,self.info)
        repair=self.info.get("repair_minutes")
        d,g=self.d,self.guard
        if (repair and not self.offline and not self.control.broken and not d["pending"]
                and not d["exposure"] and not d.get("settling") and not d["gap"] and not a["foreign"]
                and (not d["enabled"] or matches(d,a,g) and g["flat"] and g["history"]
                     and not g["pending"] and not g["closing"]) and self.due("repair_ticks",1)):
            # Rotate stale requests so a minute unavailable at MT5 cannot starve others.
            pending=self.market.repair_request
            start=(pending[1] if pending and pending[0]==self.src and pending[1] in repair and
                   0<=now()-pending[2]<=10 else min(repair,key=lambda t:self.market.repair_retry.get((self.src,t),0)))
            count=self.market.repair(self.terminal,a,start,now())
            if count:
                self.info=self.market.info(a)
                self.j.put("coverage:"+self.src,self.info)
                self.j.event("recovery","Đã đọc bù tick và đối chiếu toàn bộ nến M1 với MT5.",
                             dict(minute=start,added=count,remaining=self.info["conflicts"]))
                self.next_scan=True
        if added["bars"] or not self.quality:
            self.quality=compare_indicators(self.market.slice(a,800),a["point"])
        issue=quality_issue(self.info,self.quality)
        if issue in ("indicators","conflict") and self.d["enabled"]:
            if "quality" not in self.d["locks"]:
                self.control.lock("quality")
                self.control.persist()
        elif (not issue and self.quality.get("state")=="ok" and not self.offline and self.guard
              and self.d["locks"] in (["quality"],["quality","emergency"]) and not self.j.archive.checking
              and self.receipt.get("protection") and self.receipt["protection"]!=recovery.OPEN_MINUTE_BUILD
              and self.due("verify_flag",1) and recovery.settle_flag(self.control,a,self.guard,self.market)):
            text=("Đã xác minh tick. Vẫn giữ Dừng khẩn cấp." if self.d["locks"] else
                  "Cờ tick đã được đối chiếu. Anh có thể duyệt lại khung Demo.")
            self.alert=dict(kind="recovery",title=text,t=now())
            self.next_scan=True
            self.report_due=True
        self.reflex.advance(self,a)
        if a["connected"]:
            equity_metric(self.j,self.src,a["utc"],a["equity"])
        if self.info.get("last")!=before:
            self.next_scan=True
            self.report_due=True
        if self.due("period",30):
            updated=periodic(self.j,self.src,self.offset)
            if updated:
                self.report_due=True
                if not self.alert or self.alert["kind"]!="danger":
                    self.alert=dict(kind="report",title="Đã có báo cáo "+", ".join(updated)+".",t=now())
        if self.info.get("bars",0)>=900 and self.due("pending_tasks",30):
            waiting=self.j.db.execute("SELECT DISTINCT minutes FROM tasks WHERE state='waiting' AND src=? AND reason=?",
                                      (self.src,research.INITIAL_WAIT)).fetchall()
            for (minutes,) in waiting:
                if self._test_window(minutes)["size"]>=900:
                    with self.j.db:
                        self.j.db.execute("""UPDATE tasks SET state='queued',reason='' WHERE state='waiting'
                              AND src=? AND reason=? AND minutes=?""",(self.src,research.INITIAL_WAIT,minutes))

    def observe(self):
        t=now()
        self.monitor=None
        previous=self.market_status
        previous_gap=self.d.get("last_gap")
        confirmed=bool((self.d["proof"] or {}).get("accepted"))
        old_locks=list(self.d["locks"])
        self.read_error=False
        self.reader_missing=False
        try:
            self.terminal.request(t,reconnecting=self.link.since is not None)
            a=self.terminal.read_account(t)
            self._new_source(a)
            a["profile"]=self.profile
            self.account=a
            if a["connected"] and not self.d["enabled"]:
                outside=bool(a["positions"] or a["orders"])
                if outside and self.observed_foreign!=self.src:
                    self.notify("warning","MT5 có vị thế hoặc lệnh ngoài phiên TRACE. Chỉ quan sát, không tác động.")
                elif not outside and self.observed_foreign==self.src:
                    self.j.event("market","MT5 không còn báo vị thế hoặc lệnh ngoài TRACE. Quyền giao dịch được giữ nguyên.")
                self.observed_foreign=self.src if outside else None
            self.offset=round((a["server_time"]-a["utc"])/60)*60
            if abs(self.offset)>15*3600:
                raise FrameError("Múi giờ máy chủ chưa hợp lệ.")
            if self.j.get("server_offset")!=self.offset:
                self.j.put("server_offset",self.offset)
            if self.due("fees",5):
                try:
                    measured=self.terminal.fee_sample(a)
                except (FileNotFoundError,FrameError):
                    measured=None
                if self.observed!=measured:
                    self.observed=measured
                    self.j.put("tariff:"+self.src,self.observed)
                    self.next_scan=True
            self._read_guard()
            if not self.guard:
                self.account=trace_book(a,None)
            a=self.account
            self.control.observe(a,self.guard)
            if (not self.offline and self.available_space and self.guard and self.d["locks"]==["foreign"]
                    and self.receipt.get("protection")!=recovery.PRE_SETTLEMENT_BUILD):
                if recovery.settle_legacy(self.control,a,self.guard):
                    self.alert=dict(kind="recovery",title="Đã đối chiếu xong lệnh TRACE. Cần duyệt lại bản mới.",t=t)
                    self.next_scan=True
            self._deliver_stop()
            self.market_status=("Đã kết nối MT5." if a["fresh"] else "MT5 đã kết nối, giá chưa cập nhật."
                                if a["connected"] else "Mất tín hiệu mới từ MT5.")
            if a["connected"]:
                self._scan_market(a)
                if self.settings["research"] or self.d["enabled"]:
                    self.calendar.sync(a,t,not self.d["enabled"] and self.available_space and not self.d["locks"] and
                         not a["positions"] and not a["orders"] and research.resource_plan(self.machine)[0]=="normal")
            else:
                self.control.disconnect()
        except (FileNotFoundError,FrameError) as exc:
            if isinstance(exc,MonitorOnly):
                self.monitor=exc.view
            self.reader_missing=isinstance(exc,FileNotFoundError)
            self.read_error=True
            self.account=self.guard=None
            self.market_status=(str(exc) if isinstance(exc,FrameError) else
                "Đang chờ bộ đọc TraceReader trong MT5.")
            self.control.disconnect()
        # The Mac can be suspended long enough for Safety to detect and reconcile a gap
        # in a single call. A previously issued analysis still belongs to the old feed.
        missed=confirmed and self.d.get("last_gap") is not previous_gap and self.link.since is None
        self.link.observe(self,t,missed)
        if self.src and not self.d["enabled"] and not self.control.broken:
            if self.j.reader_status(bool((self.account or {}).get("connected")),t,self.market_status):
                self.report_due=True
        if self.d["locks"]!=old_locks or self.link.since is not None:
            self.gap_sample=None
            self.gap_note=""
        for k in set(self.d["locks"])-set(old_locks):
            self.notify("danger",self._quality_note() if k=="quality" else LOCK_TEXT.get(k,"Đã khóa mở mới."))
        warning=protection_warning(self.d,self.account,self.guard)
        if warning and warning!=self.protection_warning:
            self.notify("danger",warning)
        elif not warning and previous!=self.market_status and self.read_error and self.d["enabled"]:
            self.notify("warning",self.market_status)
            self.link.note_warning(self.alert)
        self.protection_warning=warning
        self._initialized=True

    def _finished(self):
        for lane in self.router.lanes.values():
            while not lane.events.empty():
                state,kind,delay=lane.events.get_nowait()
                message=("Ollama đã kết nối lại." if state=="connected" else
                         f"Ollama tạm gián đoạn. Thử lại luồng này sau {delay} giây.")
                self.j.event("notice",message,dict(stage=kind,connection=state))
        while not self.router.events.empty():
            state,kind,n=self.router.events.get_nowait()
            if state=="connected":
                message="Đã nhận lại phản hồi AI. Không gửi lại lệnh MT5."
            elif state=="truncated":
                self.health.checked=-1e12
                message="DeepSeek đã dùng hết độ dài trả lời. Bỏ kết quả và chờ phản hồi mới, không lặp yêu cầu cũ."
            elif state=="discarded":
                self.health.checked=-1e12
                message=f"AI trả dữ liệu không hợp lệ. Kiểm tra lại sau {n} giây. Không gửi lại yêu cầu cũ."
            else:
                self.health.checked=-1e12
                message=f"Mất kết nối AI. Tự thử lại sau {n} giây. "+("Chỉ xét kế hoạch đã duyệt còn hiệu lực." if self.plans.outage(self,now()) else "Tạm ngừng mở mới.")
            self.j.event("notice",message,dict(stage=kind,connection=state))
        while not self.progress.empty():
            ident,pct,reason=self.progress.get_nowait()
            if self.active and self.active["id"]==ident and not self.cancel.is_set():
                self.j.progress(ident,"running",reason,pct)
        for key in [k for k,f in self.pending.items() if f.done()]:
            f=self.pending.pop(key)
            local=self.sidecar.jobs.pop(key,None)
            try:
                if local and not self.sidecar.valid(local):
                    continue
                result=f.result()
                if local:
                    self.sidecar.settled(self,True)
                stamp=time.monotonic()
                ok=key!="study" or bool(result and result[1].get("metrics"))
                timely=not local and self.health.finish(key,ok,stamp)
                if timely and key in ("study","idea","probe","explore","improve"):
                    metrics=(result[1].get("metrics",{}) if key=="study" else result if key=="probe"
                             else (result or {}).get("metrics",{}))
                    self.health.success(metrics.get("version"),stamp)
                if timely and self.connection_alert and not self.health.blocker(self.model,stamp):
                    if self.alert is self.connection_alert:
                        self.alert=None
                    self.connection_alert=None
                if key in ("outlook","peer"):
                    accepted=self.plans.finish(self,key,result,now())
                    if key=="outlook" and accepted:
                        self.health.success(result["version"],stamp)
                elif key=="watch":
                    self.watch.finish(self,result,now())
                elif key=="practice":
                    self.reviews_ai.finish_paper(self,result,now())
                elif key in ("entry","outcome"):
                    self.reviews_ai.finish(self,key,result,now())
                    if timely and result:
                        self.health.success(result.get("version"),stamp)
                elif key=="backup":
                    self.j.put("checkpoint_time",result["t"])
                    self.j.put("checkpoint_latest",result)
                    self.j.event("storage","Đã sao lưu sổ, khóa và bằng chứng trên Mac.",
                                 dict(files=result["objects"],seq=result["seq"]))
                elif key=="levels":
                    self.local_models=result
                elif key=="model":
                    if not self.router.external and result["name"]==self.router.choice["model"]:
                        self.local_efforts=result.get("efforts",[])
                        self.model=result
                elif key=="probe":
                    if not timely:
                        raise qwen.ModelUnavailable("AI phản hồi chậm. Chưa mở mới.")
                elif key=="compare":
                    if not result or self.cancel.is_set():
                        continue
                    ref=self.j.archive.store(result)
                    proposals.from_comparison(self.j,ref)
                    stats=[v["correct"] for v in result["variants"]]
                    self.j.put("qwen_comparison",dict(ref=ref,started=result["started"],scores=stats,n=result["n"]))
                    self.notify("report","Đã so sánh ba chế độ Ollama.",dict(result=" · ".join(str(x)+"/"+str(result["n"]) for x in stats)),ref)
                elif key=="feed":
                    if not self.settings["web"]:
                        continue
                    count=library.save_articles(self.j,result)
                    if self.feed_name:
                        library.record(self.j,self.feed_name,result,count)
                    self.latest_news=library.context(self.j,now())
                    if count:
                        self.j.event("source","Đã đọc thêm tài liệu công khai.",dict(count=count,publisher=result[0]["publisher"]))
                elif key=="bot":
                    self.bot.finish(self,result)
                elif key=="chat":
                    self.question=None
                    epoch,text=result
                    if epoch==self.memory_epoch:
                        self.memory.add("ai",text,minutes=getattr(self,"chat_minutes",0))
                elif key=="study":
                    self.finish_study(result)
                elif key=="explore":
                    if not result or not self.active or self.active_src!=self.src or self.cancel.is_set():
                        continue
                    ident=self.active["id"]
                    ref=research.save_idea(self.j,self.src,ident,result)
                    proposals.from_sandbox(self.j,self.src,ref)
                    self.j.put("seed:"+str(ident),ref)
                    x=result["exploration"]
                    if x.get("preview"):
                        self.next_scan=True
                    if self.active["owner"] and x["valid"]:
                        self.j.progress(ident,"waiting","Chờ đoạn kiểm tra mới.",60)
                    else:
                        self.j.progress(ident,"done",x["reason"],100)
                    self.j.event("idea",result["title"],dict(hypothesis=result.get("hypothesis"),
                                 reason=x["reason"],task=ident),ref)
                    self.report_due=True
                elif key=="idea":
                    if not self.active or self.cancel.is_set():
                        continue
                    task=self.active
                    evidence=self.j.archive.store(result)
                    self.j.event("idea","AI đề xuất hướng nghiên cứu.",dict(title=result["title"],
                        hypothesis=result["hypothesis"],state="Chưa chạy, chờ lịch sử MT5."),evidence)
                    self.j.progress(task["id"],"waiting",research.INITIAL_WAIT,12)
                    self.j.put("seed:"+str(task["id"]),evidence)
                    self.j.put("draft_after:"+str(task["id"]),result.get("earliest_training",0))
                    self.timers.pop("pending_tasks",None)
            except Exception as exc:
                if key in ("outlook","peer"):
                    self.plans.finish(self,key,None,now())
                    if local and self.sidecar.valid(local):
                        self.sidecar.settled(self,False)
                    if isinstance(exc,(OSError,Damaged)):
                        raise
                    continue
                if key=="watch":
                    self.watch.finish(self,None,now(),exc)
                    if isinstance(exc,(OSError,Damaged)):
                        raise
                    continue
                if local and isinstance(exc,(qwen.ModelUnavailable,providers.ServiceError)):
                    if self.sidecar.valid(local):
                        self.sidecar.settled(self,False)
                    continue
                withdrawn=key=="entry" and isinstance(exc,providers.SignalWithdrawn)
                # Release the slot. Never renew a health check using an expired signal.
                if not local:
                    self.health.finish(key,withdrawn,time.monotonic())
                if key=="practice":
                    self.reviews_ai.finish_paper(self,None,now())
                    if isinstance(exc,(OSError,Damaged)):
                        raise
                    continue
                if key in ("entry","outcome"):
                    self.reviews_ai.finish(self,key,None,now(),exc)
                    if withdrawn:
                        self.j.event("notice","Tín hiệu hết hiệu lực. Không gửi lệnh.",dict(stage=key))
                    elif self.settings["research"]:
                        self.j.event("warning","Không mở từ tín hiệu chưa xác minh." if key=="entry" else
                            "Đã lưu lệnh cần phân tích lại.",dict(stage=key,error=readable_error(exc)))
                    if isinstance(exc,(OSError,Damaged)):
                        raise
                    continue
                if key in ("study","idea","explore") and self.active:
                    if self.cancel.is_set():
                        continue
                    task_id=self.active["id"]
                    if isinstance(exc,providers.ConnectionLost):
                        self.j.progress(task_id,"waiting",research.MODEL_WAIT)
                        self.report_due=True
                        continue
                    if isinstance(exc,qwen.ModelUnavailable) and not self.router.external:
                        counter="qwen_retries:"+str(task_id)
                        tries=self.j.get(counter,0)
                        if tries<2:
                            self.j.put(counter,tries+1)
                            self.j.progress(task_id,"waiting",research.QWEN_WAIT,0)
                            self.j.event("failure",research.QWEN_WAIT,dict(task=task_id,attempt=tries+1))
                            self.report_due=True
                            continue
                    self.j.progress(task_id,"review","Đã giữ nhiệm vụ để xem lại lỗi.",0)
                    if self.router.external and isinstance(exc,qwen.ModelUnavailable):
                        self.notify("warning",readable_error(exc))
                        continue
                if key=="bot":
                    self.bot.finish(self,None)
                    if not isinstance(exc,providers.ServiceError):
                        continue
                if isinstance(exc,providers.ServiceError):
                    if key=="chat" and getattr(self,"chat_epoch",None)==self.memory_epoch:
                        if isinstance(exc,providers.ConnectionLost) and self._question_valid():
                            self.question["retry"]=True
                            continue
                        self._forget_question()
                        self.memory.add("ai",readable_error(exc),minutes=getattr(self,"chat_minutes",0))
                    if self.settings["research"]:
                        self.notify("warning",readable_error(exc))
                        if isinstance(exc,(providers.ConnectionLost,providers.Incomplete)):
                            self.connection_alert=self.alert
                    continue
                if key=="backup":
                    if not isinstance(exc,InterruptedError):
                        self.notify("warning","Chưa sao lưu được sổ và bằng chứng. Vẫn giữ các bản trước.")
                        if isinstance(exc,(OSError,Damaged)):
                            raise
                elif key=="feed":
                    if self.feed_name and self.settings["web"]:
                        library.record(self.j,self.feed_name,None)
                        if self.due("feed_error:"+self.feed_name,3600):
                            self.j.event("source","Chưa đọc được tin từ "+self.feed_name+". Sẽ kiểm tra lại sau.")
                elif key=="probe":
                    if self.due("probe_warning",300):
                        self.notify("warning","Chưa xác nhận mô hình hoạt động. Đã ngừng mở mới.")
                elif key=="chat":
                    self._forget_question()
                    if getattr(self,"chat_epoch",None)==self.memory_epoch:
                        self.memory.add("ai",readable_error(exc),minutes=getattr(self,"chat_minutes",0))
                else:
                    self.notify("failure","Đã dừng lượt thử không hợp lệ.",dict(stage=key,
                                error=readable_error(exc),type=type(exc).__name__,where=diagnostic_location(exc)))
            finally:
                if key in ("study","idea","explore"):
                    if self.active:
                        # A cancellation can arrive between worker completion and this tick.
                        with self.j.db:
                            self.j.db.execute("""UPDATE tasks SET state='queued',reason=?,updated=?
                               WHERE id=? AND state='running'""",("Đã giữ điểm tiếp tục.",now(),self.active["id"]))
                    self.active=None
                    self.active_src=None

    def finish_study(self,result):
        if not result or not self.active or self.active_src!=self.src or self.cancel.is_set():
            return
        report_data,invention=result
        ident=self.active["id"]
        if report_data is None:
            key=research.save_idea(self.j,self.src,ident,invention)
            self.j.put("attempt:"+str(ident),key)
            self.j.put("seed:"+str(ident),None)
            reason=invention["exploration"]["reason"]
            self.j.progress(ident,"review" if self.active["owner"] else "done",reason,100)
            proposals.from_sandbox(self.j,self.src,key)
            self.notify("failure",reason,dict(task=ident,attempts=len(invention.get("attempts",[]))),key)
            return
        key=self.j.record_trial(self.src,ident,report_data,invention)
        proposals.from_sandbox(self.j,self.src,key)
        self.j.progress(ident,"done",report_data["reason"],100)
        title=("Ứng viên đã qua kiểm tra lịch sử." if report_data["eligible_history"] else
               "Đã so sánh "+str(len(report_data["comparisons"]))+" phương pháp.")
        self.notify("research",title,dict(hypothesis=invention.get("hypothesis",""),
                    result=report_data["reason"],attempts=len(invention.get("attempts",[]))),key)
        if report_data["independent"]:
            self.j.put("last_training:"+frames.series_key(self.src,frames.span(report_data["policy"])//60),
                       frames.end(report_data["split"],report_data["policy"]))
        self.next_scan=True
        self.report_due=True

    def _rows(self,a,n=6000,minutes=None):
        return self.series.get(a,self.info,minutes or self.profile["minutes"],n) if a else []

    def _progress(self,minutes=None,shadow=None):
        if minutes is None:
            minutes=self.profile["minutes"]
            shadow=self.shadow
        info=self._test_window(minutes)
        out=dict(last=None,reason="",selected=None,active=False)
        if not self.settings["research"]:
            out["reason"]="Đã dừng AI. MT5 vẫn cập nhật, bảo vệ vẫn hoạt động."
        elif not self.account or not self.account["connected"] or not self.account["fresh"]:
            out["reason"]="Chờ MT5 cập nhật giá."
        elif self.d["locks"] or self.info.get("conflicts") or self.read_error:
            out["reason"]="Đang khóa hoặc chờ đối chiếu dữ liệu."
        elif not self.model["ready"]:
            out["reason"]="Chờ mô hình sẵn sàng."
        elif not shadow:
            out["reason"]="Chưa có công thức phù hợp để quan sát trên giá mới."
        if shadow:
            row=self.j.db.execute("""SELECT t,status,payload FROM signals WHERE src=? AND book='pair'
                 AND policy=? ORDER BY t DESC,rowid DESC LIMIT 1""",(self.src,shadow["id"])).fetchone()
            out["selected"]=shadow.get("preview")
            if "preview" in shadow:
                out.update(n=shadow["n"],limit=STANDARDS["monitor"])
            if row:
                out.update(last=row[0],status=row[1],active=row[1]=="open",decision=json.loads(row[2]).get("reason"))
            if not out["reason"]:
                opened=open_pair(self.j,self.src,minutes*60)
                if opened:
                    record=opened[1]
                    pending=[k for k in ("A","B") if not record.get(k,{}).get("closed")]
                    label={"A":"sổ A giữ TP/SL gốc","B":"sổ B theo chiến lược"}.get("".join(pending),"cả hai sổ")
                    origin=" của công thức trước" if opened[0]!=shadow["id"] else ""
                    out["reason"]="Lệnh ảo"+origin+" đang mở. Chờ "+label+" kết thúc."
                    if record.get("deadline"):
                        out["deadline"]=record["deadline"]//1000-record.get("offset",0)
                elif shadow.get("n",0)>=STANDARDS["monitor"]:
                    out["reason"]="Đã đủ lượt. Đang chọn công thức tiếp theo."
                else:
                    out["reason"]="Chờ nến "+info["frame"]+" tiếp theo đóng."
        return info,out

    def _task_card(self,task):
        row=dict(task,ref=self.j.task_ref(task["id"]),origin="owner" if task["owner"] else
                 "starter" if task["title"] in research.TOPICS else "model")
        if task["state"]!="waiting" or task["reason"]!=research.DRAFT_WAIT:
            return row
        m=task["minutes"]
        cutoff=self.j.get("draft_after:"+str(task["id"]),0)
        rows=self._rows(self.account or self.j.get("market_spec:"+self.src),minutes=m)
        if not cutoff or len(rows)<900 or self.info.get("conflicts"):
            return row
        train=research.split_rows(rows)[0]
        through=train[-1][0]-self.offset
        # A full rolling window advances its training edge by one per
        # complete bar. Do not promise a wall-clock time over market gaps.
        left=None
        if len(rows)==6000 and rows[-1][0]-self.offset>=cutoff:
            left=max(0,len(rows)-len(train)+1-sum(x[0]-self.offset>=cutoff for x in rows))
        row["boundary"]=dict(required=cutoff,through=through,left=left)
        return row

    def _demo_progress(self):
        """Report only the same policy's out-of-sample decisions. Preview decisions never count."""
        candidate=self.live or self.shadow
        known=bool(candidate and "preview" not in candidate and candidate.get("compatible") and
                   candidate["report"].get("eligible_history"))
        observations=candidate.get("forward",[]) if known else []
        valid=[v for v in observations if v.get("complete")]
        return dict(history=known,required=STANDARDS["forward_trades"],days_required=STANDARDS["forward_days"],
                    complete=len(valid),days=len({v["day"] for v in valid}),missing=len(observations)-len(valid),
                    selected=candidate["policy"]["style"] if known else None,proposed=bool(self.offer),
                    until=candidate.get("until") if known else None,
                    reason=(candidate["report"].get("reason") if candidate and not known else None))

    def _test_window(self,minutes=None):
        """Report exactly the independently reserved range used by the scheduler."""
        minutes=minutes or self.profile["minutes"]
        key=frames.series_key(self.src,minutes)
        data=self.account or self.j.get("market_spec:"+self.src)
        rows=self._rows(data,minutes=minutes) if minutes>1 else None
        count=self.info.get("bars",0) if rows is None else len(rows)
        latest=self.info.get("last") if rows is None else rows[-1][0] if rows else None
        reserved=self.j.db.execute("SELECT max(end) FROM windows WHERE src=?",(key,)).fetchone()[0]
        last=max(self.frames.cutover,self.j.get("last_training:"+key,0),reserved or 0)
        size=min(count,6000)
        if last and size>=900:
            needed=size-int(size*.77)-STANDARDS["embargo"]
            available=self.market.fresh_count(self.src,last,needed) if rows is None else min(needed,sum(r[0]>last for r in rows))
        else:
            needed,available=900,min(900,count)
        return dict(last=last,needed=needed,available=available,remaining=needed-available,frame=frames.name(minutes),
                    last_close=(latest+minutes*60-self.offset if latest else None),
                    ready=bool(available==needed and not self.info.get("conflicts")),size=size)

    def _light_cloud(self):
        """A warning can defer expensive training without starving an authorized Demo probe."""
        m=self.machine
        return bool(demo_learning.active(self.d) and self.router.external and self.router.link and
                    self.router.choice.get("reconnect") and m.get("memory")=="warning" and
                    m.get("thermal") in ("nominal","fair") and (m.get("ac") or m.get("battery",0)>=20))

    def _review_blocker(self):
        level,_,reason=research.resource_plan(self.machine)
        if self.machine and level=="rest" and not self._light_cloud() and demo_learning.active(self.d):
            return reason

    def _model_view(self):
        """Scheduling permission and a verified model response are distinct states."""
        state=dict(self.model)
        if self.offline or not self.settings["research"] or not state.get("ready"):
            return state
        clock=time.monotonic()
        delay=max(0,math.ceil(60-(clock-self.health.last_probe)))
        can_probe=(self.live and self.d["enabled"] and self.available_space and not self.control.broken
                   and not self.health.busy and not self._review_blocker())
        if "probe" in self.pending:
            state.update(message="Đang kiểm tra phản hồi mới của AI.",checking=True)
        elif self.router.recheck:
            if can_probe:
                msg=f"Tự kiểm tra lại sau {delay} giây." if delay else "Sắp kiểm tra kết nối AI."
            else:
                msg="Chờ lượt mới để xác minh AI. Đã bỏ phản hồi dở."
            state.update(message=msg,checking=True,retry_in=delay)
        elif self.d["enabled"] and self.live:
            issue=self.health.blocker(state,clock)
            if issue:
                if can_probe and delay and state.get("version"):
                    issue=f"Chờ kiểm tra lại phản hồi AI sau {delay} giây."
                    state["retry_in"]=delay
                state.update(message=issue,checking=True)
        return state

    def research_wait(self):
        """The research loop may be active without a running model request."""
        if self.offline or not self.settings["research"]:
            return ""
        if not self.available_space:
            return "Chờ đủ dung lượng để lưu bằng chứng."
        plan,_,reason=research.resource_plan(self.machine)
        if plan=="rest" and not self._light_cloud():
            return reason
        if self.model.get("reconnecting"):
            return self.model["message"]
        if self.router.recheck or "probe" in self.pending:
            return self._model_view().get("message","")
        if self._light_cloud():
            return "Mac báo áp lực bộ nhớ. Tạm hoãn nghiên cứu nặng, vẫn kiểm tra AI và tín hiệu Demo."
        if self.active and not self.cancel.is_set():
            return ""
        if not self.model.get("ready"):
            return self.model.get("message") or "Chờ mô hình sẵn sàng."
        if self.info.get("conflicts"):
            return "Chờ đối chiếu dữ liệu MT5."
        if self.account and self.account.get("equity",0)<=0:
            return "Chờ MT5 xác nhận vốn thực dương."
        if not self.info.get("bars") and not self.account:
            return "Chờ dữ liệu từ MT5."
        return ""

    def _research_notes(self,task,minutes,cutoff):
        # Personal references are available to on-device research only.
        if self.router.external and not self.sidecar.handles(self,"study"):
            return ""
        lessons=research.research_memory(self.j,self.src,cutoff,minutes)
        notes=self.memory.pack(task["title"],minutes=minutes,cutoff=cutoff,notes_only=True)
        signals=[micro.lesson(self.j,self.src,cutoff,self.frames.profiles[1]),economy.lesson(self.j,self.src,cutoff)]
        if self.reference.usable():
            signals.append(external_data.context(self.j,self.src,cutoff))
        return contextpack.notes("\n".join([notes.text,*signals,lessons]),task["title"],2300)

    def _tasks(self):
        if self.offline:
            return
        if self.router.external:
            self.model=self.router.status()
        else:
            if not self.router.recovery() and self.due("ollama",30):
                self.submit("model",qwen.available,self.router.choice["model"])
            if self.settings["research"] and self.model.get("ready") and self.due("ram_sample",5):
                self.model_sample.poll(self.context_worker,now())
        profile,delay,comment=research.resource_plan(self.machine)
        if self.question and self.question["retry"] and "chat" not in self.pending:
            if not self._question_valid():
                self._forget_question()
            elif (self.model["ready"] and profile!="rest" and not self.router.for_job("chat").recovery()
                  and not {"entry","outcome","bot"}.intersection(self.pending)):
                self._send_question()
        if "compare" in self.pending:
            self.now_status="Đang kiểm tra ba chế độ Ollama bằng cùng một bộ tình huống."
            if profile=="rest" or not self.settings["research"]:
                self.cancel.set()
            return
        review_ok=profile!="rest" or self._light_cloud()
        if self.d["exposure"] and self.active and not self.cancel.is_set():
            self.cancel.set()
            self.j.progress(self.active["id"],"queued","Nhường tài nguyên cho vị thế đang mở.")
        if "watch" in self.pending:
            return
        busy=providers.JOBS.intersection(self.pending)-self.sidecar.jobs.keys()
        if not self.router.external and profile=="normal":
            busy.difference_update({"chat","bot","study","explore","idea"})
        if (self.settings["research"] and self.available_space and self.model["ready"] and review_ok
                and not busy and self.due("settled_model",3)
                and self.reviews_ai.next(self,now())):
            return
        if {"entry","outcome"}.intersection(self.pending) and not self.active:
            return
        review_target=self.live or (demo_learning.active(self.d) and self.frame_book.options)
        if (self.settings["research"] and review_target and self.available_space and not self.control.broken
                and (not self.router.external or self.d["enabled"] or bool(self.offer))
                and review_ok and self.health.due(self.model,time.monotonic())):
            self.submit("probe",qwen.probe)
            if demo_learning.active(self.d):
                return
        self.plans.schedule(self,now())
        if "peer" in self.pending or "outlook" in self.pending:
            return
        if self.active:
            self.now_status="Đang nghiên cứu trên Mac."
            if (profile=="rest" or not self.settings["research"] or
                    self.sidecar.jobs and self.sidecar.blocker(self)) and not self.cancel.is_set():
                self.cancel.set()
                self.j.progress(self.active["id"],"queued","Đã giữ tiến độ. Sẽ kiểm tra lại dữ liệu khi tiếp tục.")
            return
        if self.d["exposure"] or self.d["pending"] or (self.account or {}).get("positions"):
            self.now_status="Đang ưu tiên giám sát vị thế."
            return
        if not self.settings["research"] or profile=="rest" or not self.available_space:
            self.now_status=comment if profile=="rest" else "Đã tạm dừng nghiên cứu."
            return
        if "practice" in self.pending:
            return
        if (not providers.JOBS.intersection(self.pending) and self.model["ready"]
                and self.reviews_ai.next_paper(self,now())):
            return
        if self.settings["web"] and "feed" not in self.pending and self.due("feed",max(180,delay)):
            self.feed_name=library.next_source(self.j,now())
            if self.feed_name:
                self.submit("feed",library.read_source,self.feed_name)
        if self.sidecar.handles(self,"study") and self.sidecar.blocker(self):
            self.now_status=self.sidecar.blocker(self)
            return
        if self.model["ready"] and self.due("retry_model",3):
            with self.j.db:
                self.j.db.execute("""UPDATE tasks SET state='queued' WHERE src=? AND state='waiting'
                             AND reason=? AND updated<=?""",(self.src,research.MODEL_WAIT,now()-5))
        retry=self.j.db.execute("""SELECT min(updated) FROM tasks
                  WHERE state='waiting' AND src=? AND reason=?""",(self.src,research.QWEN_WAIT)).fetchone()[0]
        if retry is not None and self.model["ready"] and now()-retry>=120:
            with self.j.db:
                self.j.db.execute("""UPDATE tasks SET state='queued' WHERE state='waiting' AND
                           src=? AND reason=? AND updated<=?""",(self.src,research.QWEN_WAIT,now()-120))
        task=self.j.next_task()
        if retry is not None and not task:
            self.now_status=research.QWEN_WAIT
            return
        data=self.j.get("market_spec:"+self.src)
        if self.account and self.account["connected"]:
            data=self.account
            facts={k:data[k] for k in ("account","symbol","server","ask","bid","minimum","maximum","step","tick_size",
                      "tick_value","point","stops","freeze","contract","utc","server_time","equity")}
            if self.due("spec",60):
                self.j.put("market_spec:"+self.src,facts)
        if data and data.get("equity",0)<=0:
            self.now_status="Chờ MT5 xác nhận vốn thực dương để nghiên cứu."
            return
        if data and not self.info.get("conflicts") and self.due("owner_review",30):
            # Wake only tasks whose own frame and causal boundary are ready.
            waiting=self.j.db.execute("""SELECT id,minutes,reason FROM tasks WHERE state='waiting'
                    AND src=? AND reason IN (?,?)""",(self.src,research.DRAFT_WAIT,"Chờ đoạn kiểm tra mới.")).fetchall()
            ends={}
            with self.j.db:
                for ident,m,reason in waiting:
                    w=self._test_window(m)
                    if w["size"]<900 or (reason!=research.DRAFT_WAIT and not w["ready"]):
                        continue
                    if reason==research.DRAFT_WAIT:
                        if m not in ends:
                            ends[m]=research.split_rows(self._rows(data,minutes=m))[0][-1][0]-self.offset
                        if self.j.get("draft_after:"+str(ident),0)>ends[m]:
                            continue
                    self.j.db.execute("UPDATE tasks SET state='queued' WHERE id=?",(ident,))
            task=self.j.next_task()
        pick=task["minutes"] if task else None
        if not task and data and self.model["ready"] and not self.info.get("conflicts"):
            pick=self.frames.pick(self,delay)
        minutes=pick or self.profile["minutes"]
        if data:
            data=dict(data,profile=self.frames.profiles[minutes])
        window=self._test_window(minutes)
        n=window["size"]
        ready=data and n>=900 and not self.info.get("conflicts")
        independent=bool(ready and window["ready"])
        if ready:
            if not task and pick:
                if (not window["last"] and not self.observed and self.account and self.account["connected"]
                        and time.monotonic()-self.timers.setdefault("first_history",time.monotonic())<12):
                    self.now_status="Đang nhận lịch sử và đối chiếu phí trước lần kiểm tra đầu tiên."
                    return
                new_test=independent and self.due("schedule",delay)
                pace=delay*5 if self.router.external else delay
                internal=not independent and not self.d["exposure"] and self.due("explore",pace)
                if new_test or internal:
                    cutoff_row=research.split_rows(self._rows(data,minutes=minutes))[0][-1]
                    title=research.topic_for(self.j,self.src,cutoff_row[0],self.offset,minutes,public=self.settings["web"])
                    self.j.task(title,owner=False,minutes=minutes)
                    self.frames.submitted(self,minutes,window)
                    task=self.j.next_task()
        elif (not task and n<900 and not self.d["enabled"] and not self.d["locks"] and
              not self.d["exposure"] and not self.d["pending"] and not (self.account or {}).get("positions")
              and not (self.account or {}).get("orders") and (not self.read_error or self.reader_missing)
              and self.model["ready"] and profile=="normal" and "feed" not in self.pending
              and (not self.router.external or "chat" not in self.pending) and self.due("draft",60)):
            # At most one outstanding pre-data draft. No invented prices or busy retry loop.
            recent=self.j.db.execute("""SELECT 1 FROM tasks WHERE src IN ('',?) AND
                   (state IN ('waiting','paused','review','running') OR t>=?) LIMIT 1""",
                   (self.src,now()-86400)).fetchone()
            if not recent:
                self.j.task(research.topic_for(self.j,self.src,minutes=minutes),owner=False,minutes=minutes)
                task=self.j.next_task()
        if not task:
            self.now_status=("Đang theo dõi mẫu mới và lưu kinh nghiệm." if ready else
                             "Đang chờ lịch sử MT5. Có thể giao chủ đề nghiên cứu.")
            return
        if ((self.router.external or profile!="normal") and {"chat","bot"}.intersection(self.pending)
                or ("model" in self.pending and not self.model["ready"])):
            self.now_status="Ưu tiên hội thoại và kiểm tra mô hình."
            return
        if ready and not self.model["ready"] and not self.j.get("seed:"+str(task["id"])):
            self.now_status="Đang chờ mô hình để tiếp tục nhiệm vụ. Giữ nguyên mẫu kiểm tra."
            return
        if not ready and (not self.model["ready"] or self.j.get("seed:"+str(task["id"]))):
            self.j.progress(task["id"],"waiting",research.INITIAL_WAIT,0)
            return
        self.active=task
        self.active_src=self.src
        self.cancel=threading.Event()
        self.j.progress(task["id"],"running","Đang chuẩn bị giả thuyết.",max(5,task["progress"]))
        rows=self._rows(data,minutes=minutes) if ready else []
        train=research.split_rows(rows)[0] if rows else []
        cutoff=min(now(),train[-1][0]-self.offset) if train else now()
        if data and ready:
            data["adaptive_lab"]=profile=="normal" and not self.d["exposure"] and not self.d["pending"]
            data["patterns"]=research.training_patterns(self.j,self.src,cutoff,minutes)
        lessons=self._research_notes(task,minutes,cutoff)
        articles=library.reading(self.j,cutoff,task["title"]) if self.settings["web"] else []
        if not ready:
            self.submit("idea",research.draft,task["title"],lessons,articles)
            return
        previous=self.j.get("seed:"+str(task["id"]))
        frozen=None
        if previous:
            seed=self.j.archive.load(previous)
            earliest=max(seed.get("earliest_training",0),seed.get("exploration",{}).get("end",0)-self.offset)
            if earliest>cutoff:
                self.j.put("draft_after:"+str(task["id"]),earliest)
                self.j.progress(task["id"],"waiting",research.DRAFT_WAIT,12)
                self.active=self.active_src=None
                return
            if seed.get("formula") and isinstance(seed.get("experiment"),str):
                frozen=(previous,seed)
            else:
                lessons=("Ý tưởng cần kiểm chứng. "+seed["hypothesis"]+"\n"+lessons)[:1900]
        def update(n,text):
            self.progress.put((task["id"],n,text))
        history_path=self.j.path if profile=="normal" and not self.d["exposure"] and not self.d["pending"] else None
        if not independent and (self.model["ready"] or frozen):
            self.submit("explore",research.explore,train,dict(data),task["title"],lessons,articles,
                        self.observed,self.cancel,update,seed=frozen,archive=self.j.archive,history_path=history_path)
            return
        selected=research.ideas(self.j,self.src,train[-1][0],minutes=minutes)
        self.submit("study",research.work,rows,dict(data),task["title"],lessons,articles,self.j.path,
                    self.observed,self.model["ready"],self.cancel,update,prior=selected,archive=self.j.archive,seed=frozen,history_path=history_path)

    def _manage(self,a,g):
        self.watch_checked=False
        try:
            self._manage_position(a,g)
        finally:
            if not self.watch_checked:
                self.watch.invalidate(self,now())

    def _voluntary_exit_allowed(self,a,g,p,plan,active,ts):
        """A paper exit is evidence only. Recheck the current ownership and opt-in at delivery."""
        from . import exit_lab
        cfg=self.watch.allowed(self,a,g,plan,p,ts)
        if not cfg or not cfg["exit"]:
            return False
        policy=self.live["policy"]
        if (plan["paper"]!=active.get("id") or self.src!=active.get("source") or
                any(active.get(k)!=plan.get(k) for k in ("strategy","ref","side","signal","bar")) or
                active.get("management")!=policy.get("management") or
                not exit_lab.allowed(policy,cfg)):
            return False
        return not policy.get("management") or bool(self.d.get("adaptations",{}).get(str(plan["profile"]["minutes"])))

    def _manage_position(self,a,g):
        if not self.d["enabled"] or not matches(self.d,a,g) or len(a["positions"])!=1 or not a["fresh"] or \
           g["pending"] or g["closing"] or g["decision"]=="-" or self.d["pending"] or a["foreign"]:
            return
        p=a["positions"][0]
        if p["id"] not in g["owned"]:
            return
        row=self.j.db.execute("SELECT payload FROM signals WHERE src=? AND book='demo' AND id=?",
                    (self.src,g["decision"])).fetchone()
        if not row:
            self.control.lock("foreign")
            self.control.persist()
            return
        plan=json.loads(row[0])
        paired=self.j.db.execute("SELECT payload FROM signals WHERE src=? AND book='pair' AND id=?",
                         (self.src,plan.get("paper"))).fetchone()
        if not paired:
            return
        active=json.loads(paired[0])
        leg=active["B"]
        last=(plan.get("protection") or [{}])[-1]
        ts=now()
        goal=None
        early=False
        enrolled=demo_frames.enabled(self.d)
        learned=active.get("management") or ((self.live or {}).get("policy") or {}).get("management")
        hard_due=enrolled and a["tick_ms"]>=active["opened"]+60000*plan["profile"]["minutes"]*STANDARDS["horizon"]
        if active.get("status")=="unknown" or hard_due:
            action,target="reduce",p["sl"]
        elif leg.get("closed"):
            if enrolled and (learned or leg.get("reason") not in ("sl","tp")):
                if (not 0<=a["tick_ms"]-leg["closed"]<=3000 or
                        not self._voluntary_exit_allowed(a,g,p,plan,active,ts)):
                    return
            action,target="reduce",p["sl"]
        elif last.get("phase")=="tighten":
            if abs(last["target"]-p["sl"])<1e-7 and abs((last.get("target_tp") or last.get("observed_tp",p["tp"]))-p["tp"])<1e-7:
                management_record(self.j,g["decision"],a,g,"confirmed",p["sl"],ts,p["tp"])
            elif ts-last["t"]>4 and "ambiguous" not in self.d["locks"]:
                self.control.lock("ambiguous")
                self.control.persist()
                self.notify("danger","Chưa đối chiếu được SL/TP mới. Không gửi lại. Kiểm tra vị thế trong MT5.")
            return
        elif leg["adjustments"] and (leg["sl"]-p["sl"])*plan["side"]>0 and not self.d["locks"]:
            if ts<=last.get("t",0) or (learned and not self._voluntary_exit_allowed(a,g,p,plan,active,ts)):
                return
            action,target="tighten",leg["sl"]
            if abs(leg["tp"]-p["tp"])>1e-7:
                goal=leg["tp"]
        else:
            self.watch_checked=True
            if not self.watch.step(self,a,g,p,plan,active,ts):
                return
            action,target,early="reduce",p["sl"],True
        try:
            self.terminal.validate_management(a,self.d,g,plan,action,target,goal)
        except Denied:
            if early:
                self.watch.delivered(self,False,ts)
            return
        if not management_record(self.j,g["decision"],a,g,action,target,ts,goal):
            if early:
                self.watch.delivered(self,False,ts)
            return
        try:
            self.terminal.manage(a,self.d,g,plan,action,target,ts,goal)
            if early:
                self.watch.delivered(self,True,ts)
                self.j.event("trade",self.watch.message)
        except Denied as exc:
            if early:
                self.watch.delivered(self,False,ts)
            self.notify("warning",str(exc))

    def advance_paper(self,a):
        rows=self.j.db.execute("""SELECT book,policy,payload FROM signals WHERE src=? AND
                book IN ('pair','watch','event','practice') AND status='open'""",(self.src,)).fetchall()
        if not rows:
            return
        # One update per policy, regardless of the number of overlapping observations.
        cursors={}
        for book,ref,raw in rows:
            first=json.loads(raw)["last"][0]
            cursors[book,ref]=min(first,cursors.get((book,ref),first))
        steps=[(book,ref,start) for (book,ref),start in cursors.items()]
        ticks=self.market.ticks(a,min(r[2] for r in steps),a["tick_ms"]+1,50000)
        values={}
        for book,ref,start in steps:
            closed=None
            if ticks and ticks[-1][0]//60000>start//60000:
                evidence=self.j.archive.load(ref)
                policy=(evidence.get("execution") or evidence["lesson"]["policy"] if evidence.get("kind")==demo_learning.MODE else
                        evidence["report"]["policy"] if "report" in evidence else
                        evidence["exploration"]["preview"]["policy"])
                period=frames.span(policy)//60
                if period not in values:
                    values[period]=self._rows(a,800,period)
                history_rows=values[period]
                if history_rows:
                    points=research.scores(policy,history_rows)
                    closed={r[0]:(r,score) for r,score in zip(history_rows[-12:],points[-12:])}
            ledger={"pair":self.forwards,"practice":self.practice,"watch":self.candidates,"event":self.event_trials}[book]
            done=ledger.update(a,ticks,closed,ref=ref)
            if done:
                if any(not p.get("learning") for p in done):
                    self.next_scan=True
                if book in ("pair","practice"):
                    self.report_due=True
                    self.j.event("paper","Đã đối chiếu hai sổ ảo.",
                            dict(result=done[-1].get("lesson",done[-1].get("reason"))))

    def _portfolio(self):
        if self.router.external:
            self.model=self.router.status()
        elif self.router.recovery():
            self.model.update(self.router.recovery())
        elif self.model.pop("reconnecting",False):
            self.model.pop("retry_in",None)
            self.model["message"]="Đang kiểm tra lại Ollama."
            self.timers.pop("ollama",None)
        a,g,d=self.account,self.guard,self.d
        self.runtime_blockers=[self.link.message] if self.link.message else []
        if not a or not a["connected"] or self.read_error:
            self.watch.invalidate(self,now())
            self.plans.clear("Cần đối chiếu lại kết nối MT5.")
            self.runtime_blockers.append("Chưa có trạng thái tài khoản mới.")
            self.reviews_ai.invalidate(self,now())
            return
        if self.j.archive.refresh_checks():
            self.next_scan=True
        if d["locks"]==["emergency"] and self.receipt.get("release") and recovery.release_stop(self,now()):
            self.alert=dict(kind="recovery",title="Đã mở lại phiên Demo theo xác nhận riêng. Giữ nguyên mốc vốn.",t=now())
        allow_preview=(not d["enabled"] and not d["locks"] and not self.control.broken and not d["exposure"]
                       and not d["pending"] and self.settings["research"] and self.available_space
                       and not self.info.get("conflicts") and self.quality.get("state")=="ok")
        if self.shadow and "preview" in self.shadow and not allow_preview:
            self.shadow=None
            self.next_scan=True
        if self.next_scan or self.due("registry",60):
            if demo_learning.active(d) and not recovery.HARD.intersection(d["locks"]):
                self.frame_book.refresh(self,now())
                grouped=demo_frames.enabled(d)
                self.live=(demo_frames.active_item(self.frame_book.active,d) if grouped else demo_learning.runtime(self.j,a,d))
                self.shadow=self.frame_book.active.get(self.profile["minutes"]) if grouped else self.live
                self.offer=None
                self.watching.clear()
            else:
                caps=d["caps"] if d["enabled"] and not d["locks"] else None
                self.live,self.shadow,self.offer=research.select(self.j,a,d.get("strategy"),watch=self.watching,approved_caps=caps)
                if not d["enabled"]:
                    self.lesson=demo_learning.choose(self.j,a,now()) if allow_preview and not self.offline else None
                    self.lesson_scope=(self.src,digest(self.profile))
                    if allow_preview:
                        self.frame_book.refresh(self,now())
            if (self.shadow is None and allow_preview and not self.j.archive.checking
                    and a["fresh"] and self.model["ready"]):
                self.shadow=research.preview(self.j,a)
            self.frames.refresh(self,allow_preview)
            dropped=self.j.get("last_retired:"+self.src)
            if dropped and self.j.get("retirement_seen:"+self.src)!=dropped["ref"]:
                self.j.put("retirement_seen:"+self.src,dropped["ref"])
                self.notify("warning","Đã ngừng dùng phiên bản suy giảm. "+dropped["reason"],
                        dict(result="Đã tìm bản còn đủ điều kiện." if self.live else "Chưa có bản thay thế đủ điều kiện."),
                        dropped["ref"])
            self.next_scan=False
            if not self.j.archive.checking and d["enabled"] and not demo_learning.active(d) and d["proof"]["accepted"] and self.live and self.live["policy"]["id"]!=d["strategy"] and \
                not a["positions"] and not a["orders"] and not d["pending"] and not d["locks"]:
                previous=d["strategy"]
                d.update(strategy=self.live["policy"]["id"],epoch=d["epoch"]+1)
                self.control.persist()
                self.notify("research","Đã chọn phiên bản có bằng chứng còn hiệu lực.",
                            dict(previous=previous,selected=d["strategy"]),self.live["id"])
        if self.settings["web"] and self.due("literature",180):
            self.latest_news=library.context(self.j,now())
        chosen=self.live if d["enabled"] and self.live else self.shadow
        if demo_frames.enabled(d):
            a=demo_frames.spec_for(a,chosen)
        material=news.combine(news.context(self.j,now()),self.calendar.context(now(),news.STAMP))
        active_news=material["titles"] if material else []
        skip=None
        self.event_check=None
        self.event_key=None if not material else self.event_key
        if material:
            stats=news.assess(self.j,self.src,chosen["id"],material["scope"],material["known"]) if chosen else None
            allowed=bool(self.settings["web"] and not material["blocked"] and stats and stats["ok"] and
                         chosen["ok"] and (not d["enabled"] or d["proof"].get("news")==news.STAMP))
            if not allowed:
                skip=material["reason"] or "Chưa kiểm chứng độc lập giai đoạn có tin."
            self.event_check=dict(event=material,stats=stats,allowed=allowed,reason=skip)
            if skip and material.get("calendar") and material.get("phase")!="unknown":
                self.event_check["cluster_end"]=economy.cluster_end(self.calendar.values,now())
            event_key=(material["id"],bool(allowed),skip)
            if self.event_key!=event_key:
                self.event_key=event_key
                self.j.event("source","Đã kiểm tra phạm vi giao dịch khi có tin.",
                    dict(publisher=material["scope"],result=skip or "Đủ mẫu riêng, vẫn kiểm tra các khóa giao dịch."))
        if self.j.archive.checking:
            self.runtime_blockers.append("Đang đối chiếu lại các mẫu tick đã lưu.")
        if not self.settings["research"]:
            self.runtime_blockers.append("AI đã dừng. Chỉ tiếp tục bảo vệ.")
        resource_issue=self._review_blocker()
        if resource_issue:
            self.runtime_blockers.append(resource_issue)
        if self.plans.batch and not self.plans.current(self,now()):
            self.plans.clear("Đã bỏ kế hoạch do hết hạn hoặc điều kiện thay đổi.")
        issue=self.health.blocker(self.model,time.monotonic())
        if issue and not self.plans.outage(self,now()):
            view=self._model_view()
            if (not view.get("ready") or view.get("checking")) and view.get("message"):
                issue=view["message"]
            self.runtime_blockers.append(issue)
        learning=demo_learning.active(d)
        if learning and not demo_learning.authorized(d,a,self.live):
            self.runtime_blockers.append("Bài học, khung hoặc tài khoản khác phiên Demo đã duyệt.")
        elif not learning and (not self.live or not self.offer or self.live["policy"]["id"]!=d["strategy"]):
            self.runtime_blockers.append("Chưa chọn được phiên bản đủ điều kiện.")
        if self.live and ((not learning and now()>=self.live["until"]) or not self._spec_valid()):
            self.runtime_blockers.append("Chiến lược hết hạn hoặc lệch quy cách, chi phí đã thử.")
        if sizing.enabled(d,self.receipt.get("sizing")) and (g or {}).get("protection")!=sizing.PROTOCOL:
            self.runtime_blockers.append("Chờ TraceGuard 23.11 xác nhận quyền tính lot trên Trial14.")
        if d["enabled"] and not demo_learning.build_allowed(self):
            changed=(d.get("proof") or {}).get("service_hash") not in (None,digest(self.router.choice))
            self.runtime_blockers.append("Mô hình đã đổi. Duyệt lại khung Demo trước khi mở mới." if changed else
                                         "Bản dựng đã thay đổi, cần kiểm chứng lại.")
        calendar_issue=self.calendar.blocker(now())
        if calendar_issue:
            self.runtime_blockers.append(calendar_issue)
        if skip:
            self.runtime_blockers.append(skip)
        if (not self.observed or not d["proof"] or self.observed["roundtrip_per_lot"]>d["proof"]["cost"] or
                costs(a,self.observed)["slip"]>d["proof"]["slippage"]):
            self.runtime_blockers.append("Chi phí chưa xác nhận hoặc cao hơn mức đã thử.")
        if d.get("settling"):
            self.runtime_blockers.append("Đang đối chiếu vị thế vừa đóng với MT5.")
        if self.quality.get("state")!="ok" or self.info.get("conflicts") or not self.available_space or self.control.broken:
            self.runtime_blockers.append(self._quality_note() if self.info.get("conflicts") or self.quality.get("state")!="ok"
                                         else "Cần xác minh khả năng lưu.")
        approved=bool(d["enabled"] and not self.runtime_blockers and chosen is self.live and
                      demo_learning.authorized(d,a,chosen))
        if d["enabled"] and matches(d,a,g):
            self.terminal.beat(a,d,g,approved,now())
            self.last_guard_sent=now()
        self.advance_paper(a)
        self._manage(a,g)
        self.frame_book.paper(self,material)
        self.frames.observe(self,material,allow_preview)
        self.observatory.tick(self,now())
        # Only the main loop may release one reviewed signal, on a fresh read of MT5.
        eligible=bool(approved and not self.next_scan and a["fresh"] and not gate(d,a,g,chosen["policy"]["id"]))
        checked=self.reviews_ai.resolve(self,eligible,now())
        if checked:
            if self.settings["manual"]:
                self.bot.offer(self,checked,chosen)
            else:
                try:
                    self._dispatch(a,g,chosen,checked)
                except Denied as exc:
                    self.reviews_ai.invalidate(self,now())
                    self.j.event("trade","Đã bỏ tín hiệu vì điều kiện mới thay đổi.",dict(reason=str(exc)))
            return
        # A just-settled leg can retire the current policy. Recompute before a new entry.
        if (not self.settings["research"] or self.next_scan or not chosen or not a["fresh"] or not self.info.get("last")
                or not self.model["ready"] and not self.plans.outage(self,now())):
            return
        if demo_frames.enabled(d):
            if approved:
                self.frame_book.scan(self,now())
            return
        # Challengers are precommitted observations, never added to either portfolio.
        watch_key=(self.src,self.info["last"],tuple(c["id"] for c in self.watching),self.event_key,chosen["id"])
        if self.last_watch!=watch_key:
            values=self._rows(a,800)
            if material and not material["blocked"] and self.settings["web"] and chosen["report"]["eligible_history"]:
                self.event_trials.signal(a,values,chosen["policy"],chosen["id"],costs(a,self.observed),
                             news=active_news,event=material)
            for c in self.watching:
                if c["id"]!=chosen["id"]:
                    self.candidates.signal(a,values,c["policy"],c["id"],costs(a,self.observed),
                        news=active_news,skip="Chưa kiểm chứng khi có tin." if active_news else None)
            self.last_watch=watch_key
        signal_key=(self.src,chosen["id"],self.info["last"])
        if self.last_signal==signal_key:
            return
        if learning and not eligible:
            return
        rows=self._rows(a,800)
        p=self.forwards.signal(a,rows,chosen["policy"],chosen["id"],costs(a,self.observed),news=active_news,
                             skip=skip,event=material,preview=chosen.get("preview"),learning=learning)
        if not p:
            return
        self.last_signal=signal_key
        if p.get("preview"):
            chosen["n"]+=1
            if chosen["n"]>=STANDARDS["monitor"]:
                self.next_scan=True
        self.report_due=True
        if p["status"]=="open" and eligible:
            self.reviews_ai.start(self,p,rows,now())

    def _dispatch(self,a,g,chosen,p,remote=False):
        d=self.d
        at=now()
        fresh=news.combine(news.context(self.j,at),self.calendar.context(at,news.STAMP))
        insist(not self.calendar.blocker(at) and fresh==p.get("event") and
               (not fresh or not fresh["blocked"] and self.event_check and self.event_check["allowed"]
                and self.event_check["event"]==fresh),"Lịch hoặc thời điểm tin đã đổi. Giữ khóa mở mới.")
        insist(not self.offline and remote==self.settings["manual"] and p["status"]=="open" and
               not p.get("preview") and not p.get("paper_only") and self.settings["research"] and chosen is self.live
               and demo_learning.authorized(d,a,chosen) and bool(p.get("learning"))==demo_learning.active(d)
               and p["strategy"]==d["strategy"] and frames.matches(chosen["policy"],a)
               and not self.info.get("conflicts") and not self.link.message and not self.runtime_blockers and chosen["id"]==p["ref"] and not self.read_error and
               not self.next_scan and not gate(d,a,g,chosen["policy"]["id"]),"Đã chặn yêu cầu mở mới.")
        try:
            note=self.reviews_ai.take(self,p,at)
            limits=None
            sl,tp=p["A"]["sl"],p["A"]["tp"]
            if not remote and note.get("allocation") and p.get("learning"):
                a=self.terminal.entry_quote(a,g,p,now(),trade_review.entry_drift(p))
                k=costs(a,self.observed)
                insist(k["slip"]<=d["proof"]["slippage"] and k["fee"]<=d["proof"]["cost"],
                       "Báo giá mới vượt chi phí đã duyệt.")
                if g.get("revision") in ADAPTIVE_REVISIONS:
                    ticks=self.market.ticks(a,a["tick_ms"]-15000,a["tick_ms"]+1,5000)
                    limits=execution.window(a,p,d["proof"]["slippage"],g["ping_us"],ticks)
                    sl,tp=execution.brackets(a,p)
            admitted=time.monotonic()
            plan=self.control.intention(a,g,d["strategy"],p["side"],sl,tp,now(),allocation=note.get("allocation"))
            plan=dict(plan)
            add_decision(self.j,a,dict(plan,execution=limits,remote=remote,learning=demo_learning.active(d),analysis=note,rationale=chosen["policy"]["style"],ref=chosen["id"],paper=p["id"],
                score=p["score"],news=p["news"],event=p.get("event"),bar=p["bar"],signal=p["signal"]))
            exporting=time.monotonic()
            self.terminal.order(a,d,plan,now(),limits)
            delivered=time.monotonic()
            self.plan_watch=(plan["id"],delivered)
            interval(self.j,plan["id"],ai_ms=note.get("ai_ms",-1),prepare_ms=(exporting-admitted)*1000,write_ms=(delivered-exporting)*1000,
                     quote_age_ms=max(0,a["quote_age"]*1000))
            self.notify("trade","Đã chuyển ý định cho EA, đang chờ đối chiếu.")
            return True
        except BeforeDelivery as exc:
            # Only this just-created plan can be retired before the first write.
            update_decision(self.j,plan["id"],"cancelled",dict(reason=str(exc)))
            self.control.response(plan["id"],"cancelled",True)
            self.notify("warning",str(exc))
        except Denied as exc:
            if not d["pending"]:
                with self.j.db:
                    self.j.db.execute("""UPDATE trade_checks SET state='blocked',updated=?
                         WHERE src=? AND id=? AND stage='entry' AND state='checked'""",(now(),self.src,p["id"]))
            self.j.event("trade","Đứng ngoài sau bước kiểm tra lệnh.",dict(reason=str(exc)))
            self.notify("warning",str(exc))
        return False

    def _close_owned(self,quit_after):
        insist(matches(self.d,self.account,self.guard) and "close" in exit_options(self.account,self.guard),
               "Vị thế hoặc quyền đóng đã đổi. Cần xác nhận lại.")
        self.control.pause(True)
        ident=self.terminal.stop(self.account,self.d,"close",now())
        self.halt_watch=(ident,time.monotonic())
        self.stop_request=dict(id=ident,action="close",ack=False,done=False,t=now())
        self.j.put("last_stop",self.stop_request)
        self.waiting_close=quit_after
        self.notify("warning","Đang chờ EA xác nhận đóng. Chưa thoát.")

    def _pause(self,paused):
        action="pause" if paused else "resume"
        if action=="resume" and self.d["enabled"]:
            spec=demo_frames.spec_for(self.account,self.live) if demo_frames.enabled(self.d) else self.account
            insist(self.settings["research"] and not self.d["locks"] and demo_learning.authorized(self.d,spec,self.live) and
                   frames.matches(self.live["policy"],spec) and not self.runtime_blockers,
                   "Chưa đủ điều kiện mở lệnh. Giữ chế độ quan sát.")
        self.control.pause(action=="pause")
        if paused:
            self.plans.clear("Đã dừng phiên tự động.")
            self.reviews_ai.invalidate(self,now())
        self.notify("notice","Đã tạm dừng mở mới." if action=="pause" else "Đã bỏ tạm dừng của chủ dự án.")

    def _rest_chat(self):
        # UI refreshes, document scans, Telegram and ticks never extend this timer.
        if "chat" in self.pending:
            return
        if self.question:
            if self.memory.active_at is None or now()-self.memory.active_at<300:
                return
            self._forget_question()
        if self.memory.rest(now()):
            self.last_pack=None
            self.query=""
            self.history_open=False

    def tick(self):
        try:
            if self.install_job and self.install_job.done():
                job,self.install_job=self.install_job,None
                self.install_status,calendar=job.result()
                if calendar:
                    self.receipt["calendar"]=calendar
                self.j.event("market",self.install_status)
            self._finished()
            self._rest_chat()
            if not self.available_space and self.due("storage_recheck",30):
                self.j.archive.check(20*1024**2)
                self.available_space=True
            self.observe()
            self._portfolio()
            self._review_notice()
            self.bot.monitor(self)
            self.recovery_cycle()
            self.adaptation.advance(self,now())
            if self.src and self.available_space and not self.control.broken and self.due("memory:"+self.src,30):
                self.lessons_audit=(self.src,experience.audit(self.j,self.src,now()))
            if (self.src and not self.offline and self.account and self.settings["research"]
                    and self.account["connected"] and self.available_space and not self.control.broken
                    and not self.d["exposure"] and not self.d["pending"] and not self.read_error
                    and not self.reviews_ai.current and research.resource_plan(self.machine)[0]!="rest"):
                if self.due("excursions",5):
                    observatory.measure(self,now())
                if self.due("research_audit:"+self.src,60):
                    self.observatory.audit(self,now())
            self._tasks()
            if not self.offline:
                self.public_calendar.tick(self,now())
                self.desk.step(self)
            if self.due("sweep",3600):
                self.j.archive.sweep()
            if self.d["exposure"] or self.d["pending"]:
                self.stop_backup.set()
            elif not self.offline and self.available_space and not self.control.broken and "backup" not in self.pending and \
                 self.j.get("checkpoint_time",0)+86400<now() and self.due("backup",300):
                self.stop_backup.clear()
                self.submit("backup",self.j.checkpoint,self.stop_backup.is_set)
            if (self.failed_check and self.account and self.account["connected"] and self.available_space and
                  not self.d["enabled"] and not self.d["locks"] and not self.control.broken):
                self.j.event("recovery","Kiểm tra lại thành công. TRACE vẫn chỉ đọc.",
                             dict(seconds=max(0,now()-self.failed_check["t"])))
                if self.alert is self.failed_check:
                    self.alert=None
                self.failed_check=None
                self.report_due=True
        except (OSError,Damaged,ValueError,RuntimeError) as exc:
            self.fail(exc)

    def fail(self,exc):
        self.read_error=True
        self.account=self.guard=None
        self.monitor=None
        self.market_status="Kiểm tra chưa hoàn tất. Đã chặn mở mới."
        self.cancel.set()
        if isinstance(exc,(OSError,Damaged)):
            self.available_space=False
        if self.d["enabled"]:
            self.control.lock("storage" if not self.available_space else "ambiguous")
            try:
                self.control.persist()
            except Exception:
                self.control.broken=True
        self.alert=dict(kind="danger",title=self.market_status,t=now())
        if not self.d["enabled"]:
            if self.failed_check:
                self.alert["t"]=self.failed_check["t"]
            self.failed_check=self.alert
        if self.due("errors",60):
            try:
                self.j.event("danger",self.market_status,{"type":type(exc).__name__,"detail":readable_error(exc),
                                                         "where":diagnostic_location(exc)})
            except Exception:
                pass

    def _deliver_stop(self):
        d,a,g=self.d,self.account,self.guard
        if not d["enabled"] or not matches(d,a,g) or not {"drawdown","emergency"}.intersection(d["locks"]):
            return
        pending=self.stop_request or {}
        emergency=pending.get("action")=="emergency"
        if emergency and pending.get("ack"):
            return
        # Refresh only the same idempotent halt, never a possibly submitted trade/close.
        if emergency and pending.get("id") and not self.due("confirm_stop",4):
            return
        nonce=pending.get("id") if emergency else None
        ident=self.terminal.stop(a,d,"emergency",now(),nonce)
        if not nonce:
            self.halt_watch=(ident,time.monotonic())
            self.stop_request=dict(id=ident,action="emergency",ack=False,done=False,t=now())
            self.j.put("last_stop",self.stop_request)
            self.notify("danger","Đã khóa mở mới. Đang chờ EA xác nhận dừng.")

    def stop_binding(self):
        if self.offline or not self.d["enabled"] or not matches(self.d,self.account,self.guard):
            return None
        return {"version":"21.1","account":self.account["account"],"symbol":self.account["symbol"],
                "session":self.d["session"]}

    def stop(self,nonce=None):
        # Do not ask the model, wait for a training task, or consume a chat confirmation.
        d=self.d
        self.confirm.pending=None
        sent=None
        self.control.lock("emergency")
        if d["enabled"]:
            try:
                a=self.account or self.j.get("market_spec:"+self.src)
                if a:
                    sent=self.terminal.stop(dict(a,environment="demo",currency="USD"),d,"emergency",now(),nonce)
            except (OSError,ValueError):
                pass
        self.halt_watch=(sent,time.monotonic()) if sent else None
        self.stop_request=dict(id=sent,ack=False,done=False,action="emergency",t=now())
        self.control.persist()
        self.j.put("last_stop",self.stop_request)
        text="Đã khóa mở mới."
        if d["enabled"]:
            text+=" Chưa xác minh đóng hết." if not sent else " Đang chờ EA xác nhận."
        else:
            text+=" Demo chưa bật, không gửi lệnh."
        self.reviews_ai.invalidate(self,now())
        self.notify("danger",text)

    def owner_task(self,title):
        insist(not chat.sensitive(title),"Không nhập thông tin đăng nhập vào nhiệm vụ.")
        task=self.j.task(title,True,self.frames.selected)
        self.task_page=0
        if self.active and self.active_src==self.src and not self.active["owner"] and not self.cancel.is_set():
            self.cancel.set()
            self.j.progress(self.active["id"],"queued","Nhường ưu tiên cho chủ dự án.")
        self.notify("task","Đã nhận chủ đề nghiên cứu.",dict(task=task))
        self.query=""
        return task

    def _remember(self,op,request):
        if op=="note":
            text=request.get("text")
            insist(isinstance(text,str) and 0<len(text.strip())<=1200 and not chat.sensitive(text),
                   "Ghi chú dài tối đa 1.200 ký tự, không chứa thông tin đăng nhập.")
            self.memory.add("note",text,request.get("kind"),request.get("minutes",0))
        elif op=="pin":
            self.memory.pin(request["id"],request["on"])
        else:
            row=self.memory.get(request["id"])
            self.memory.share(row["id"],"",digest(row))
        self.query=""
        self.last_pack=None
        self._forget_question()
        self.memory_epoch+=1
        self.confirm.pending=None

    def _chat_context(self):
        a=self.account if self.account and self.account["connected"] else None
        positions=[dict(hướng="mua" if p["side"]==0 else "bán",lot=p["volume"],giá_vào=p["entry"],
                     cắt_lỗ=p["sl"],chốt_lời=p["tp"],lãi_lỗ_thả_nổi=p["profit"],swap=p["swap"])
                   for p in (a or {}).get("positions",[]) if p["ours"] and p["gold"]]
        trades=demo_rows(self.j,self.src,limit=4)
        minutes=self.frames.selected
        primary=self.profile["minutes"]
        latest=training_review(self.j,self.src,limit=2,minutes=minutes)["recent"]
        tasks=self.j.tasks(limit=3)
        shadow=self.frame_book.active.get(minutes) or (self.shadow if minutes==primary else self.frames.entries.get(minutes,{}).get("chosen"))
        group=demo_frames.enabled(self.d)
        current=frames.span(self.live["policy"])//60 if group and self.live else primary
        window,observation=self._progress(minutes,shadow)
        return dict(học_Demo_trực_tiếp=demo_learning.active(self.d),
                    nguồn=self.market_status,trạng_thái=self.now_status,cấu_hình=self.frames.profiles[minutes],
                    khung_đang_xem=frames.name(minutes),khung_xét_Demo=frames.name(current),
                    các_khung_Demo=[frames.name(m) for m in sorted(self.frame_book.active)] if group else
                                   ([frames.name(primary)] if self.d["enabled"] else []),
                    kiểm_tra_độc_lập=window,sổ_quan_sát=observation,tiến_độ_Demo=self._demo_progress(),khóa=[self._lock_note(k) for k in self.d["locks"]],
                    nhiệm_vụ=[dict(tên=t["title"][:140],khung=frames.name(t["minutes"]),tiến_độ=t["progress"],trạng_thái=t["state"],
                                    ghi_chú=t["reason"][:180]) for t in tasks],
                    chỉ_trên_mẫu_học=[dict(ý_tưởng=v["title"],kết_quả=v.get("reason")) for v in latest],
                    có_hoạt_động_ngoài_TRACE=a.get("foreign") if a else None,
                    demo_đã_duyệt=self.d["enabled"],đang_tạm_dừng=self.d["paused"],trần_USD=self.d["caps"],
                    tài_khoản_Demo_USD=dict(đỉnh_vốn=self.d["peak"] or None,equity=a["equity"] if a else None),
                    báo_giá_XAUUSD=dict(bid=a["bid"],ask=a["ask"],utc=a["utc"])
                          if a and a["fresh"] and -1<=now()-a["utc"]<=4 else None,
                    vị_thế_AI=positions if a else None,giá_mới=a["fresh"] if a else False,
                    ghi_chú="Đóng giả định chưa gồm trượt giá, phí đóng hay biến động sau quan sát.",
                    lệnh_Demo=[{k:t.get(k) for k in ("status","side","filled","actual","slippage","remaining",
                         "commission","fee","swap","net","origin","comparison")} for t in trades],
                    kinh_nghiệm=[v["note"] for v in ledger.lessons(self.j,self.src,limit=2,minutes=minutes)],
                    nghiên_cứu=[dict(tên=r["name"],lý_do=r["reason"],mô_phỏng=r.get("B"))
                          for r in self.j.trials(self.src,limit=2,minutes=minutes)])

    def _forget_question(self):
        if self.question:
            self.question["cancel"].set()
            self.question=None

    def _question_valid(self):
        q=self.question
        return bool(q and self.chat_epoch==self.memory_epoch and self.frames.selected==self.chat_minutes
                and q["generation"]==self.router.generation and not q["cancel"].is_set()
                and self.settings["research"] and time.monotonic()<q["until"])

    def _send_question(self):
        # Only a question can be retried. Never pass a stored control through chat.interpret again.
        q=self.question
        item=self.memory.get(q["ident"])
        if item["role"]!="owner" or not self._question_valid():
            self._forget_question()
            return
        def respond(epoch,question,brief,status):
            if normalize(question).startswith("soan lenh "):
                return epoch,chat.draft(question.split(None,2)[-1])
            return epoch,qwen.answer(question,brief,status)
        text=item["text"]
        memory=self.memory.pack(text,self.router.choice["provider"],self.chat_minutes,exclude=q["ident"])
        self.last_pack=memory.stats
        self.memory.cache.clear()
        q["retry"]=False
        self.submit("chat",respond,self.chat_epoch,text,memory,self._chat_context(),
                    _guard=dict(cancel=q["cancel"],deadline=q["until"]))

    def _demo_answer(self,minutes):
        """Account facts from the local journal. Never let holdout progress stand in for an entry gate."""
        d=self.d
        name=frames.name(minutes)
        if not d["enabled"] or not self.src or self.src!=d["source"]:
            return "Chưa xác nhận phiên Demo cho tài khoản đang xem. Hãy mở Vào lệnh Demo để kiểm tra."
        learning=demo_learning.active(d)
        granted=(str(minutes) in d["proof"]["frames"] if demo_frames.enabled(d) else minutes==self.profile["minutes"])
        status=[name+" · "+("Học trực tiếp trên Demo. Kiểm định độc lập và sổ ảo không chặn phiên học vì thiếu nến."
                           if learning else "Demo theo chế độ kiểm định.")]
        if not granted:
            status.append("Khung này chưa được duyệt. AI vẫn phân tích, nghiên cứu và học từ lệnh ảo khi đang chạy. Không mở lệnh Demo trên khung này.")
        if d["paused"]:
            status.append("Đang tạm dừng mở mới.")
        if d["locks"]:
            status.extend(self._lock_note(k) for k in d["locks"])
        if d["pending"] or d["exposure"]:
            status.append("Có vị thế hoặc yêu cầu đang đối chiếu.")
        if not matches(d,self.account,self.guard) or not self.account["fresh"]:
            status.append("Chưa xác minh đủ kết nối, giá và EA.")
        if not self.settings["research"] or not self.model.get("ready"):
            status.append("AI đang dừng hoặc chưa sẵn sàng.")
        if self.runtime_blockers:
            status.append("Kiểm tra vận hành · "+str(self.runtime_blockers[0])[:250])
        if granted and learning and demo_frames.enabled(d):
            if minutes not in self.frame_book.active:
                status.append("Chưa nạp được bài học đã duyệt. Kiểm tra lại khung Demo.")
            else:
                evaluation=self.frame_book.evaluations.get(minutes)
                if evaluation:
                    status.append("Lần xét nến lúc "+time.strftime("%H:%M:%S",time.localtime(evaluation["at"]))+" · "+evaluation["reason"])
        counts={}
        since=now()-7200
        for raw,state in self.j.db.execute("""SELECT facts,state FROM trade_checks
              WHERE src=? AND stage='entry' AND updated>=?""",(self.src,since)):
            if json.loads(raw).get("minutes")==minutes:
                counts[state]=counts.get(state,0)+1
        status.append(f"Hai giờ qua trên {name} có {sum(counts.values())} tín hiệu tới bước AI, "
                      f"{counts.get('abstain',0)} lượt đứng ngoài và {counts.get('expired',0)} lượt hết hạn.")
        recent=self.reviews_ai.summary(self)["recent"].get(minutes)
        if recent and recent["at"]>=since and recent["note"]:
            status.append("Nhật ký "+time.strftime("%H:%M:%S",time.localtime(recent["at"]))+" · "+recent["note"])
        filled=0
        for raw, in self.j.db.execute("""SELECT s.payload FROM outcomes o JOIN signals s ON s.id=o.id AND s.src=o.src
                   WHERE o.src=? AND o.book='demo' AND s.book='demo' AND o.session=? AND o.filled>=?""",
                   (self.src,d["session"],since*1000)):
            if (json.loads(raw).get("profile") or {}).get("minutes",1)==minutes:
                filled+=1
        status.append(f"Sổ Demo đã đối chiếu trong hai giờ qua trên {name} ghi nhận {filled} lệnh khớp của phiên này.")
        if learning:
            status.append("AI tự tính lot theo SL và ngân sách." if sizing.enabled(d,self.receipt.get("sizing")) else "Dùng lô tối thiểu của sàn.")
            status.append("TRACE chỉ xét tín hiệu còn hạn, có phân tích AI và đủ điều kiện an toàn. Chat không ép mở lệnh.")
        return "\n".join(status)

    def _owner_protection(self,change):
        a,g,d=self.account,self.guard,self.d
        insist(not self.offline and not self.control.broken and demo_learning.allowed(a) and
               d["enabled"] and not d["gap"] and not d["pending"] and matches(d,a,g) and
               g["lock"]=="ok" and not self.read_error and a["source"]==self.src and
               -1<=now()-a["utc"]<=3 and len(a["positions"])==1,
               "Chỉ siết SL khi đã xác minh đúng vị thế XAUUSD Demo của TRACE.")
        row=self.j.db.execute("SELECT payload FROM signals WHERE src=? AND id=? AND book='demo'",
                              (self.src,g["decision"])).fetchone()
        insist(row,"Chưa thấy quyết định mở vị thế của TRACE.")
        plan=json.loads(row[0])
        last=(plan.get("protection") or [{}])[-1]
        insist(last.get("phase") not in ("tighten","reduce") and now()>last.get("t",0),
               "Chờ xác nhận yêu cầu bảo vệ trước.")
        insist(isinstance(change,dict) and set(change)=={"sl","tp"} and
               all(type(v) in (float,int) and 0<v<1e7 for v in
                   ([change["sl"]] if change["tp"] is None else [change["sl"],change["tp"]])),
               "Cần giá SL dương và TP hợp lệ.")
        self.terminal.validate_management(a,d,g,plan,"tighten",change["sl"],change["tp"])
        return plan

    def _owner_message(self,action,value):
        if action in ("help","clarify"):
            self.memory.add("ai",("Chưa rõ thông số. " if action=="clarify" else "")+chat.HELP,minutes=self.frames.selected)
            return {}
        if action=="auto_lot":
            return {"show":"approval","draftLot":value}
        if action=="watch_on" and oversight.permission(self)["mode"]=="off":
            return {"show":"approval","draftTick":True}
        if action in ("profile","providers","controls"):
            return {"show":"approval" if action=="controls" else action}
        if action=="demo_on":
            if not self.d["enabled"] or demo_frames.enabled(self.d) and not self.frame_book.active:
                return {"show":"approval"}
            if not self.d["paused"]:
                self.memory.add("ai",self._demo_answer(self.frames.selected),minutes=self.frames.selected)
                return {}
            action="resume"
        if action=="frames":
            approved=set(map(int,(self.d.get("proof") or {}).get("frames",{})))
            m=value["minutes"]
            draft=(set(frames.MINUTES) if m is None else
                   approved|{m} if value["on"] else approved-{m})
            insist(value["on"] or m in approved,"Khung này chưa được bật.")
            if draft:
                return {"show":"approval","draftFrames":sorted(draft)}
            action="pause"
        if action=="settings":
            m=value["minutes"] or self.frames.selected
            value=dict(self.frames.profiles[m],**dict(value,minutes=m))
            action="chat_profile"
        result=self.request(action,value or {})
        self.confirm.pending["chat_frame"]=self.frames.selected
        return result

    def message(self,text):
        insist(isinstance(text,str) and 0<len(text.strip())<=1500 and not chat.sensitive(text),
               "Hãy dùng nội dung ngắn và bỏ thông tin đăng nhập.")
        self._rest_chat()
        action,value=chat.interpret(text)
        target=(chat.diagnostic(text) if action=="question" and demo_learning.active(self.d)
                and not normalize(text).startswith("soan lenh ") else None)
        if target is not None:
            self.memory.add("owner",text,minutes=self.frames.selected)
            self.memory.add("ai",self._demo_answer(target or self.frames.selected),minutes=self.frames.selected)
            self.query=""
            return {}
        if action=="question" and not self.settings["research"]:
            raise Denied("AI đang dừng. Bấm ĐANG DỪNG để tiếp tục trước khi hỏi.")
        if action=="question" and (self.question or "chat" in self.pending or self.router.external and "bot" in self.pending):
            raise Denied("AI đang trả lời câu trước.")
        ident=self.memory.add("owner",text,minutes=self.frames.selected)
        self.query=""
        if action=="task":
            self.owner_task(value)
            self.memory.add("ai","Đã đưa chủ đề vào hàng đợi ưu tiên. Anh có thể xem tiến độ trong phần Nhiệm vụ.",minutes=self.frames.selected)
        elif action=="question":
            if not self.model["ready"] and not self.router.recovery():
                self.memory.add("ai","Chưa kết nối mô hình. Câu hỏi đã lưu. Các lệnh điều khiển vẫn dùng được.",minutes=self.frames.selected)
            else:
                self.chat_epoch=self.memory_epoch
                self.chat_minutes=self.frames.selected
                self.question=dict(ident=ident,cancel=threading.Event(),generation=self.router.generation,
                                   retry=True,until=time.monotonic()+900)
                if self.model["ready"]:
                    self._send_question()
        else:
            return self._owner_message(action,value)
        return {}

    def _review_risk(self,version):
        insist(self.account and self.account["connected"] and self.offer and self.live and
               (not self.d["enabled"] or self.d["locks"]),"Chưa có đề xuất chờ duyệt.")
        self.live,self.shadow,self.offer=research.select(self.j,self.account,self.d.get("strategy"),at=now(),watch=self.watching)
        insist(self.offer and version==self.offer["version"] and not self.offer.get("decision") and
               self.offer["equity"]==self.account["equity"] and now()<self.offer["until"],
               "Phạm vi, bằng chứng hoặc vốn đã đổi. Xem lại đề xuất mới nhất.")

    def _limit_estimate(self,params):
        fields=("position","total","daily")
        cap={k:params.get(k) for k in fields}
        insist(valid_caps(cap) and frames.cap_ok(self.profile,cap),"Các trần vượt cài đặt hoặc không hợp lệ.")
        insist(max(cap.values())<self.account["equity"] and
               all(cap[k]==round(cap[k],2) for k in fields),
               "Cần đủ ba trần USD hợp lệ, tối đa hai số lẻ.")
        cap={k:float(v) for k,v in cap.items()}
        result=replay_limits(self.live["report"]["costs"],self.live["forward"],self.account["equity"],cap)
        return dict(version=self.offer["version"],caps=cap,result=result)

    def _spec_valid(self):
        return self._spec_for(self.live,self.offer)

    def _spec_for(self,live,offer):
        if not live or not self.account or not self.observed:
            return False
        tested=live["report"]["costs"]
        current=costs(self.account,self.observed)
        return (current["measured"] and all(math.isclose(current[k],tested[k],rel_tol=1e-8)
                for k in ("point","tick","lot","unit","step")) and current["stops"]<=tested["stops"] and
                current["max_lot"]>=(offer or {}).get("max_volume",tested["lot"]) and
                current["fee"]<=tested["fee"]*STANDARDS["stress_multiple"] and
                current["slip"]<=tested["slip"]*STANDARDS["stress_multiple"])

    def eligible(self,learning=False,group=False):
        a,g=self.account,self.guard
        d=self.d
        reasons=[]
        if not self.settings["research"]:
            reasons.append("Bấm ĐANG DỪNG để bắt đầu nghiên cứu và quan sát.")
        if a and (not math.isfinite(a["equity"]) or a["equity"]<=0):
            reasons.append("Chờ MT5 xác nhận vốn thực dương.")
        if self.j.archive.checking:
            reasons.append("Đang đối chiếu lại các mẫu tick đã lưu.")
        if self.offline or self.control.broken or not self.available_space:
            reasons.append("Môi trường chưa thể bật Demo.")
        if self.calendar.blocker(now()):
            reasons.append(self.calendar.blocker(now()))
        if not a or not a["fresh"]:
            reasons.append("Chờ giá mới và tài khoản Demo Exness USD.")
        if not g:
            reasons.append("Chưa nhận được TraceGuard. Gắn EA vào một biểu đồ XAUUSD của tài khoản Demo.")
        elif g.get("protection")=="legacy":
            reasons.append("Cần cập nhật TraceGuard có hỗ trợ khung và TP/SL.")
        elif not g.get("enabled"):
            reasons.append("TraceGuard chỉ quan sát. Kiểm tra Allow Algo Trading và InpEnableDemo trong thuộc tính EA.")
        elif not identity(a,g) or not g.get("ready"):
            reasons.append("TraceGuard chưa sẵn sàng hoặc chưa khớp tài khoản. Kiểm tra kết nối MT5.")
        elif not g.get("history"):
            reasons.append("Đang đối chiếu lịch sử khớp với TraceGuard.")
        if g and (not d["session"] and (g["session"]!="-" or g["lock"]!="ok") or
                  d["session"] and not matches(d,a,g)):
            reasons.append("EA đang giữ phiên hoặc giới hạn khác.")
        if a and (a["foreign"] or a["orders"] or a["positions"] or d["pending"] or g and not g["flat"]):
            reasons.append("Chưa đối chiếu hết vị thế và yêu cầu.")
        if self.info.get("conflicts"):
            reasons.append(self._quality_note())
        if self.quality.get("state")!="ok":
            reasons.append("Chưa xác minh nến và chỉ báo.")
        if not self.observed or self.observed.get("receipts",0)<1:
            reasons.append("Chưa có chi phí khớp đã đối chiếu.")
        if learning:
            if g and not g.get("learning_capable"):
                reasons.append("Gắn lại TraceGuard 21.12 trên biểu đồ XAUUSD để dùng lô học tối thiểu.")
            if not demo_learning.allowed(a) or not a or a["source"]!=self.src:
                reasons.append("Học trực tiếp chỉ áp dụng cho XAUUSD trên Exness-MT5Trial14 Demo USD đã chọn.")
            if group and self._review_blocker():
                reasons.append(self._review_blocker())
            if group and self.health.blocker(self.model,time.monotonic()) and self.model.get("ready"):
                reasons.append(self._model_view().get("message") if self._model_view().get("checking")
                               else "Chờ AI xác nhận đã sẵn sàng.")
            if not group and (not self.lesson or self.lesson_scope!=(self.src,digest(self.profile))):
                reasons.append("Chưa tìm thấy mẫu học đã lưu đúng khung và cấu hình này.")
            if self.read_error or ((d["session"] or d["enabled"]) and not group) or d["exposure"] or d["gap"] or d["locks"]:
                reasons.append("Chỉ bắt đầu học trực tiếp trên phiên Demo mới đã đối chiếu.")
            if group and d["session"] and not (demo_learning.active(d) and d["proof"]["accepted"] and g and
                    g.get("learning") and matches(d,a,g) and g["lock"]=="ok" and not g["pending"] and not g["closing"]
                    and not self.reviews_ai.current and not self.reviews_ai.ticket):
                reasons.append("Chờ đối chiếu phiên học và hoàn tất tín hiệu đang phân tích.")
            if self.settings["manual"]:
                reasons.append("Đang bật chế độ xác nhận qua Telegram. Học trực tiếp dùng xác nhận phiên trên Mac.")
            if not self.model.get("ready") or not self.model.get("version") or self.router.recovery():
                reasons.append(self.model.get("message") or "Chọn AI và đợi mô hình sẵn sàng.")
        elif not self.live or not self.offer:
            reasons.append("Chưa đủ bằng chứng độc lập và đề xuất ba trần.")
        elif self.offer.get("decision"):
            reasons.append("Đề xuất đã được từ chối hoặc yêu cầu nghiên cứu lại.")
        elif now()>=self.offer["until"] or not self._spec_valid():
            reasons.append("Giới hạn hết hiệu lực hoặc quy cách, chi phí đã vượt phạm vi thử.")
        elif self.health.blocker(self.model,time.monotonic()):
            reasons.append(self.health.blocker(self.model,time.monotonic()))
        if a and (not all(a[k] for k in ("terminal_trade","can_trade","can_ea")) or a["order_mode"] & 49!=49 or a["trade_mode"]!=4):
            reasons.append("Chưa xác minh quyền đặt lệnh kèm SL và TP trên MT5.")
        if not self.receipt.get("protection"):
            reasons.append("Thiếu bằng chứng kiểm tra bảo vệ trong bản dựng.")
        if d["session"] and d["locks"] and not self.recovery_ready():
            reasons.append("Chờ điều tra và kiểm tra phục hồi sau sự cố.")
        if d["session"] and not d["locks"] and not group:
            reasons.append("Phiên đã được duyệt. Không tái đặt mốc vốn.")
        if d["locks"] and not d["session"]:
            reasons.append("Mở khóa thủ công trước khi duyệt Demo.")
        return reasons

    def can_redeliver(self):
        a,g,d=self.account,self.guard,self.d
        p=d["proof"]
        return bool(not self.offline and d["enabled"] and p and not p["accepted"] and
           not self.control.broken and self.available_space and self.receipt.get("protection")==p.get("build") and
           now()-p["permitted"]>45 and identity(a,g) and g["session"]==p["previous"] and
           g["flat"] and g["history"] and g["enabled"] and g["ready"] and not g["pending"] and
           g["last_deal_utc"]<p["approved_at"] and a["fresh"] and not a["foreign"] and not a["positions"] and
           not a["orders"] and not d["pending"] and not d["locks"] and abs(a["equity"]-d["base"])<.005 and
           a["balance"]==d["balance"] and d["source"]==key_for(a) and not d["exposure"] and
           self.live and self.live["id"]==p["evidence"] and not self.health.blocker(self.model,time.monotonic()))

    def recovery_ready(self):
        return recovery.ready(self.j,self.d,self.account,self.live)

    def investigate(self):
        insist(recovery.investigate(self.j,self.d,self.account,self.guard,self.info.get("last")),
               "Chờ đối chiếu đúng phiên và toàn bộ vị thế.")
        self.owner_task("Điều tra sự cố và kiểm chứng phục hồi trên giai đoạn mới.")

    def recovery_cycle(self):
        d,a,g=self.d,self.account,self.guard
        if not d["session"] or not recovery.HARD.intersection(d["locks"]) or self.control.broken:
            return
        recovery.begin(self.j,d,self.info.get("last"))
        if d["locks"] in (["gap"],["foreign"],["foreign","quality"],["foreign","ambiguous"]) and self.due("reconcile_gap",1):
            manual="ambiguous" in d["locks"]
            protection="foreign" in d["locks"]
            if recovery.settle_gap(self,now()):
                self.alert=dict(kind="recovery",title=("Đã đối chiếu lệnh đóng tay. Chỉ xét tín hiệu mới." if manual else
                                   "Đã xác minh lệnh TRACE đóng bằng SL/TP. Chỉ xét tín hiệu mới."
                                   if protection else "Đã đối chiếu gián đoạn MT5. Chỉ xét tín hiệu mới."),t=now())
                self.report_due=True
                return
        if not a or not g or not self.due("recovery",15):
            return
        if recovery.investigate(self.j,d,a,g,self.info.get("last")) and self.live:
            case=self.j.get("investigation:"+d["session"])
            if case and self.live.get("ok") and self.live["report"]["split"]["test_start"]>case["end"] and not self.recovery_ready():
                rec=recovery.recovery_test(self.j,d,a,g,self.live,self._rows(a,4096))
                if rec and rec["ok"]:
                    self.alert=dict(kind="recovery",title="Đã thử phục hồi. Chờ anh duyệt phiên mới.",t=now())

    def _validate_profile(self,raw,*,will_pause=False):
        try:
            values=frames.normalize(raw)
        except ValueError as exc:
            raise Denied(str(exc)) from exc
        a,d=self.account,self.d
        insist(self.src and a and a["connected"] and not self.read_error and not self.control.broken,
               "Chờ MT5 xác nhận đúng tài khoản Demo để lưu riêng cài đặt.")
        insist(not d["pending"] and not d["exposure"] and not a["positions"] and not a["orders"] and
               (not d["enabled"] or (d["paused"] or will_pause) and matches(d,a,self.guard) and self.guard["flat"] and
               not d["locks"] and not d["gap"]),
               "Chỉ đổi cấu hình khi đã dừng mở mới, tài khoản trống và không còn yêu cầu chờ.")
        insist(not values["limits"] or max(values["limits"].values())<a["equity"],
               "Từng trần rủi ro phải nhỏ hơn vốn thực hiện tại của MT5.")
        if demo_frames.enabled(d):
            # The saved frame can only be changed while flat and owner-paused. Until the
            # new lesson is approved, reopen() rejects a changed participating profile.
            return values
        if d["enabled"]:
            insist(not demo_learning.active(d) or values["minutes"]!=self.profile["minutes"] or values==self.profile,
                   "Giữ nguyên khung đã duyệt trong phiên học trực tiếp.")
            insist(frames.cap_ok(values,d["caps"]),
                   "Các trần của phiên đã duyệt cần được giữ nguyên. Hãy xem lại phiên trước khi đổi trần.")
        return values

    def _set_profile(self,values):
        minutes=values["minutes"]
        changed=self.frames.profiles[minutes]!=values
        if changed:
            self.frames.save(self.j,values)
            if self.active and self.active.get("minutes",1)==minutes and not self.cancel.is_set():
                self.cancel.set()
                self.j.progress(self.active["id"],"queued","Tính lại trên cấu hình đã chọn.",0)
        self._focus(minutes)
        if changed:
            self.next_scan=True
            self.notify("notice","Đã lưu "+frames.name(minutes)+". Giữ bằng chứng cũ riêng, không mở lệnh.")

    def _focus(self,minutes):
        insist(type(minutes) is int and minutes in frames.MINUTES,"Khung thời gian không hợp lệ.")
        self.frames.selected=minutes
        self.confirm.pending=None
        self.market_epoch+=1
        values=self.frames.profiles[minutes]
        if self.profile==values or not self.src or (self.d["enabled"] and minutes!=self.profile["minutes"]):
            return
        # Changing the observed frame never changes the approved execution frame.
        self.j.put("profile:"+self.src,values)
        self.profile=values
        if self.account:
            self.account["profile"]=values
        self.live=self.shadow=self.offer=None
        self.watching.clear()
        self.last_watch=self.last_signal=None
        self.next_scan=True
        for k in ("schedule","explore","registry"):
            self.timers.pop(k,None)

    def _review_state(self,preflight):
        """Separate availability of an offer from a complete, current readiness check."""
        if self.offline or self.d["enabled"] or not self.live or not self.offer or self.offer.get("decision"):
            return
        if not self.live["ok"] or self.offer["until"]<=now() or not self._spec_valid() or self.read_error:
            return
        stage="evidence" if preflight else "ready"
        text=("Đủ điều kiện trình duyệt Demo. Xem ba trần và xác nhận trong Giao dịch." if not preflight else
              "Đã có chiến lược và ba trần để xem xét. Còn bước kiểm tra trước khi bật Demo.")
        return dict(stage=stage,title=frames.name(self.profile["minutes"])+" · "+text,
                    tag=digest([self.src,self.live["id"],self.offer["protocol"],stage]))

    def other_reviews(self):
        # A background frame has no execution authority. The owner can switch
        # to it for a fresh account, guard, limits and model readiness check.
        if self.offline or self.d["enabled"] or self.read_error or not self.account or not self.account["connected"]:
            return []
        items=[]
        for m,row in self.frames.entries.items():
            if m==self.profile["minutes"]:
                continue
            live,offer=row.get("live"),row.get("offer")
            if (not live or not live["ok"] or not offer or offer.get("decision") or offer["until"]<=now()
                    or not frames.matches(live["policy"],dict(profile=self.frames.profiles[m]))
                    or not self._spec_for(live,offer)):
                continue
            items.append(dict(minutes=m,frame=frames.name(m),
                title="Khung "+frames.name(m)+" có đề xuất giới hạn Demo. Chọn khung này trên Mac để kiểm tra.",
                tag=digest([self.src,live["id"],offer["protocol"],"evidence"])))
        return items

    def _review_notice(self):
        """Announce evidence even while the EA is intentionally absent. Never arm it."""
        if not self.live or not self.offer or self.d["enabled"]:
            return
        review=self._review_state(self.eligible())
        if not review:
            return
        key="review_notice:"+self.src+":"+review["stage"]
        if self.j.get(key)!=review["tag"]:
            self.notify("approval",review["title"],dict(stage=review["stage"]),self.live["id"])
            self.j.put(key,review["tag"])

    def _check_manual(self,action):
        insist(not self.d["pending"] and not self.d["exposure"] and
               (not self.d["enabled"] or self.d["paused"] and matches(self.d,self.account,self.guard) and self.guard["flat"]),
               "Cần dừng mở mới và đối chiếu hết vị thế trước khi đổi chế độ.")
        if action=="manual_on":
            insist(not demo_learning.active(self.d),"Phiên học trực tiếp chỉ hỗ trợ quyết định trên Mac.")
            insist(self.bot.valid(self) and "control" in self.bot.rights,"Hãy ghép Telegram và bật quyền lệnh Demo trên Mac.")

    def _scope(self):
        return digest([reference(self.account,self.d),self.src,self.profile,self.router.choice,self.settings["research"],self.settings["manual"],self.live and self.live["id"],
                       self.offer and self.offer["protocol"],self.guard and self.guard["session"]])

    def request(self,action,params):
        labels={
           "chat_profile":"Lưu cấu hình cho lệnh mới. Nếu Demo đang bật, tạm dừng mở mới. Cần đánh giá cấu hình và duyệt lại khung đã đổi trước khi tiếp tục.",
           "protect":"Đề nghị TraceGuard siết SL cho vị thế TRACE đang mở. Mức mới chỉ có hiệu lực khi MT5 xác nhận.",
           "watch_on":"Bật lại phân tích vị thế theo quyền đã duyệt, trong hạn mức. Có thể phát sinh phí AI.",
           "watch_off":"Dừng phân tích vị thế bổ sung. Giữ TP/SL.",
           "assistant_on":"Bật Ollama hỗ trợ nghiên cứu trên máy.",
           "assistant_off":"Tắt Ollama hỗ trợ.",
           "plans_on":"Bật lại lập kế hoạch trước theo quyền đã duyệt. Có thể phát sinh phí AI.",
           "plans_off":"Dừng lập kế hoạch trước.",
           "reset_usage":"Đặt lại bộ đếm token và ước tính đang hiển thị cho mọi mô hình. Vẫn giữ hạn mức ngày và phí đã phát sinh.",
           "profile":"Áp dụng cài đặt cho tài khoản đang xem. Cần kiểm chứng đúng cấu hình trước khi mở Demo.",
           "pause":"Tạm dừng mở vị thế mới, giữ bảo vệ hiện có. AI vẫn có thể phân tích, nghiên cứu và học từ lệnh ảo.",
           "resume":"Bỏ tạm dừng do chủ dự án đặt. Các khóa an toàn khác vẫn giữ nguyên.",
           "stop":"Khóa mở mới, yêu cầu EA hủy lệnh chờ và đóng các vị thế đã xác định của AI.",
           "reset_stop":"Gỡ dừng khẩn cấp cục bộ. Demo vẫn chưa được cấp quyền.",
           "close":"Yêu cầu đóng vị thế AI đã xác định và tạm dừng mở mới.",
           "close_quit":"Đóng vị thế AI và chỉ thoát khi đã đối chiếu xong.",
           "research_off":"Dừng nghiên cứu và mở lệnh mới. Vẫn giữ bảo vệ, theo dõi MT5 và các lệnh đang mở.",
           "research_on":"Tiếp tục nghiên cứu trong hạn mức máy.",
           "web_off":"Ngừng đọc các nguồn tài liệu Internet.",
           "web_on":"Đọc tài liệu công khai từ danh sách cho phép.",
           "keep_on":"Khi cắm nguồn, giữ máy thức trong lúc nghiên cứu hoặc theo dõi vị thế. Màn hình vẫn có thể tắt.",
           "keep_off":"Bỏ yêu cầu giữ máy thức.",
           "manual_on":"Chỉ cho phép mở lệnh Demo khi anh xác nhận từng tín hiệu hợp lệ qua Telegram. Bỏ qua nếu hết hạn, mất liên kết hoặc chưa có quyền. Chưa cấp phép phiên Demo.",
           "manual_off":"Trở về tự động theo chiến lược đã duyệt. Lệnh mới sẽ không cần xác nhận riêng qua Telegram. Giữ nguyên trạng thái dừng và quyền phiên Demo.",
           "protected_quit":"Đã thấy SL và TP phía máy chủ. Thoát TRACE làm mất giám sát trên Mac nếu MT5 cũng tắt.",
           "unverified_quit":"Chưa xác minh được việc bảo vệ trên MT5. Thoát có thể làm gián đoạn giám sát.",
           "accept_proposal":"Duyệt đúng đề xuất này để chuẩn bị thực hiện. Không tự cài, huấn luyện hay thay đổi quyền.",
           "review_risk":"Nghiên cứu lại cả ba trần trên mẫu mới. Giữ nguyên quyền hiện tại.",
           "reject_risk":"Từ chối bộ giới hạn này. Không cấp quyền giao dịch.",
           "review_proposal":"Yêu cầu xem lại đề xuất. Giữ nguyên phiên bản hiện tại.",
           "reject_proposal":"Từ chối đề xuất này. Giữ lại bằng chứng thử nghiệm.",
           "share_note":"Cho phép dùng ghi chú riêng đã chọn trong ngữ cảnh hỏi đáp của dịch vụ dưới đây. Không dùng để thay đổi giao dịch. Sửa ghi chú sẽ thu hồi quyền chia sẻ.",
           "forget":"Quên tin nhắn đã chọn. Bằng chứng giao dịch và nhiệm vụ đã giao vẫn giữ nguyên.",
           "learn_frames":"Khung bỏ chọn vẫn được AI phân tích, nghiên cứu và học từ lệnh ảo, không mở lệnh MT5 Demo. Duyệt học XAUUSD bằng tiền ảo trên các khung đã chọn. AI dùng thống kê mô phỏng riêng từng khung và chỉ được mở một vị thế sau phân tích. Không đặt lại đỉnh phiên.",
           "learn_demo":"Học trực tiếp bằng tiền ảo trên Trial14. Cho AI phân tích và gửi lệnh XAUUSD khi có tín hiệu, không chờ kiểm định 5 ngày. Chưa xác nhận hiệu quả. Mọi lệnh phải có TP và SL.",
           "activate":"Cho phép AI tự quyết định giao dịch trên tài khoản Demo với ba trần bên dưới.",
           "reopen":"Duyệt phiên mới sau điều tra. Kết quả và đỉnh của phiên trước được giữ lại.",
           "redeliver":"Gửi lại đúng phê duyệt phiên hiện tại. Không đặt lại vốn hoặc gửi lệnh.",
        }
        insist(action in labels,"Yêu cầu chưa được hỗ trợ.")
        a,g,d=self.account,self.guard,self.d
        detail={}
        if action in ("close","close_quit","protected_quit"):
            self.observe()
            a,g=self.account,self.guard
            expected="close" if action=="close_quit" else action
            insist(d["enabled"] and matches(d,a,g) and expected in exit_options(a,g),
                   "Chưa xác nhận quyền bảo vệ trên vị thế AI.")
            detail["positions"]=[dict(id=r["id"],volume=r["volume"],sl=r["sl"],tp=r["tp"]) for r in a["positions"]]
        if action in ("manual_on","manual_off"):
            self._check_manual(action)
        if action in ("chat_profile","protect"):
            self.observe()
            a,g,d=self.account,self.guard,self.d
            if action=="chat_profile":
                detail["profile"]=self._validate_profile(params,will_pause=True)
                detail["previous"]=self.frames.profiles[detail["profile"]["minutes"]]
                if d["enabled"]:
                    insist(frames.cap_ok(detail["profile"],d["caps"]),
                           "Trần thấp hơn giới hạn đã duyệt. Cần xem lại phiên trong Giao dịch trước khi đổi trần.")
                insist(detail["profile"]!=detail["previous"],"Cấu hình đã ở mức yêu cầu.")
            else:
                plan=self._owner_protection(params)
                p=a["positions"][0]
                detail.update(change=params,decision=plan["id"],positions=[
                    dict(id=p["id"],volume=p["volume"],sl=p["sl"],tp=p["tp"])])
        if action in ("watch_on","watch_off","plans_on","plans_off"):
            detail["revision"]=(self.watch if action.startswith("watch") else self.plans).revision(self)
        if action=="profile":
            detail["profile"]=self._validate_profile(params)
        if action=="reset_stop":
            insist(not d["enabled"] and d["locks"]==["emergency"] and not self.control.broken,
                "Chỉ có thể bỏ khóa cục bộ khi chưa có phiên Demo.")
        if action.endswith("_proposal"):
            entry=proposals.inspect(self.j,self.src,params["id"])
            insist(entry["state"]=="pending","Đề xuất đã có quyết định.")
            detail.update(proposal=entry["id"],title=entry["title"],scope=entry["scope"],cost=entry["cost"])
        if action=="share_note":
            note=self.memory.get(params["id"])
            provider=params.get("provider")
            insist(provider in ("chatgpt",*providers.API_MODELS) and note["role"]=="note" and note["pinned"] and
                   not chat.sensitive(note["text"]),"Chỉ chia sẻ ghi chú đã ghim và bỏ thông tin riêng.")
            detail.update(message_id=note["id"],provider=provider,note=note["text"],signature=digest(note))
        if action=="forget":
            detail["message_id"]=int(params["id"])
        if action=="redeliver":
            self.observe()
            a,g,d=self.account,self.guard,self.d
            insist(self.can_redeliver(),"Chưa thể gửi lại phê duyệt phiên.")
            detail.update(caps=d["caps"],base=d["base"],ref=d["proof"]["evidence"],
                          protection=self.receipt["protection"],reviewed=True)
            if demo_learning.active(d):
                detail.update(learning=True,lot=d["proof"]["lot"])
        if action=="learn_frames":
            self.observe()
            a,g,d=self.account,self.guard,self.d
            detail,_=self.frame_book.proposal(self,params)
        if action=="learn_demo":
            self.observe()
            a,g,d=self.account,self.guard,self.d
            insist(params.get("reviewed") is True and not self.eligible(learning=True),
                   "Hãy kiểm tra lại tài khoản, EA, mô hình, dữ liệu và bài học.")
            bundle=demo_learning.prepare(self.j,a,self.observed,self.lesson)
            detail.update(base=a["equity"],caps=bundle["caps"],lot=bundle["lot"],learning=True,
                          strategy=self.lesson["policy"]["style"],ref=digest(bundle),reviewed=True,
                          training=self.lesson["training"],examples=self.lesson["examples"],
                          protection=self.receipt["protection"],boot=g["boot"])
        if action in ("review_risk","reject_risk","activate","reopen"):
            self.observe()
            a,g,d=self.account,self.guard,self.d
            self._review_risk(params.get("version"))
            detail.update(version=self.offer["version"],protocol=self.offer["protocol"],
                          ref=self.live["id"],base=a["equity"],strategy=self.offer["strategy"])
        if action in ("activate","reopen"):
            insist(not self.eligible() and (action=="reopen")==bool(d["session"]),"Chưa đủ điều kiện duyệt Demo.")
            estimate=self._limit_estimate(params)
            insist(estimate["result"]["suitable"] and estimate["result"]["max_volume"]<=a["maximum"],
                   "Ba trần vừa nhập chưa qua mô phỏng trên mẫu và quy cách hiện tại.")
            detail.update(estimate=estimate["result"])
            cap=estimate["caps"]
            insist(params.get("reviewed") is True,"Cần xem bằng chứng và xác nhận tài khoản chuyên dụng.")
            detail.update(caps=cap,base=a["equity"],ref=self.live["id"],reviewed=True,
                          protection=self.receipt["protection"],day="Giờ máy chủ MT5, gồm lãi lỗ thả nổi.")
        if action in APPROVAL_ACTIONS+("resume",):
            detail.update(profile=self.profile,model=self.router.choice["model"])
        if a:
            detail.update(account=a["account"][:8].upper(),server=a["server"],symbol=a["symbol"])
        pending=self.confirm.issue(action,self._scope(),detail)
        result={"confirm":{"nonce":pending["nonce"],"text":labels[action],"detail":detail,
                           "action":action,"expires":pending["expires"]}}
        if action in APPROVAL_ACTIONS:
            # Delivered to the native host only. The page cannot supply a second confirmation.
            result["nativeApproval"]=fresh_id()
            self.confirm.pending["native"]=result["nativeApproval"]
        return result

    def apply(self,nonce,native=None):
        if self.confirm.pending and self.confirm.pending["action"] in APPROVAL_ACTIONS+("close","close_quit","protected_quit","chat_profile","protect","resume"):
            self.observe()
        q=self.confirm.consume(nonce,self._scope())
        action,params=q["action"],q["params"]
        if action in APPROVAL_ACTIONS:
            insist(native and native==q.get("native"),"Cần xác nhận trực tiếp trong TRACE trên Mac.")
        if action=="redeliver":
            insist(self.can_redeliver() and params["caps"]==self.d["caps"] and
                   params["base"]==self.d["base"],"Phạm vi duyệt đã thay đổi.")
            self.d["proof"]["permitted"]=now()
            self.control.persist()
            self.terminal.permit(self.account,self.d,self.guard,now())
            self.notify("notice","Đã gửi lại phê duyệt cũ. Chờ EA xác nhận.")
        elif action=="stop":
            self.stop()
        elif action=="reset_stop":
            insist(not self.d["enabled"] and self.d["locks"]==["emergency"],"Trạng thái đã đổi.")
            self.d["locks"].remove("emergency")
            self.d["epoch"]+=1
            self.control.persist()
            self.stop_request=None
            self.j.put("last_stop",None)
            self.notify("notice","Đã gỡ dừng cục bộ. Demo chưa bật.")
        elif action=="reset_usage":
            self.router.usage.reset()
            self.notify("notice","Đã đặt lại bộ đếm hiển thị. Hạn mức hôm nay vẫn giữ nguyên.")
        elif action in ("manual_on","manual_off"):
            self._check_manual(action)
            self.settings["manual"]=action=="manual_on"
            self.j.put("settings",self.settings)
            self.bot.signal=self.bot.challenge=None
            self.notify("notice","Đã cập nhật chế độ xác nhận từng tín hiệu. Giữ nguyên quyền Demo.")
        elif action=="protect":
            change=params["change"]
            plan=self._owner_protection(change)
            insist(params["decision"]==plan["id"],"Quyết định gốc đã đổi.")
            ts=now()
            args=(self.account,self.guard,"tighten",change["sl"],ts,change["tp"])
            insist(management_record(self.j,plan["id"],*args),"Yêu cầu đã được ghi nhận.")
            self.terminal.manage(self.account,self.d,self.guard,plan,*args[2:])
            self.notify("notice","Đã gửi yêu cầu siết SL. Chờ đối chiếu với MT5.")
        elif action in ("watch_on","watch_off"):
            self.watch.switch(self,action=="watch_on",now(),params["revision"])
        elif action in ("plans_on","plans_off"):
            insist(self.plans.revision(self)==params["revision"],"Quyền lập kế hoạch đã đổi.")
            self.plans.switch(self,action=="plans_on")
        elif action in ("assistant_on","assistant_off"):
            self.sidecar.switch(self,action=="assistant_on")
        elif action in ("profile","chat_profile"):
            if action=="chat_profile":
                new=self._validate_profile(params["profile"],will_pause=True)
                insist(self.frames.profiles[new["minutes"]]==params["previous"],"Cấu hình vừa đổi. Kiểm tra lại.")
                if self.d["enabled"] and not self.d["paused"]:
                    self._pause(True)
            self._set_profile(self._validate_profile(params["profile"]))
        elif action in ("pause","resume"):
            self._pause(action=="pause")
        elif action in ("close","close_quit"):
            self._close_owned(action=="close_quit")
        elif action in ("protected_quit","unverified_quit"):
            if action=="protected_quit":
                insist(not self.d["pending"] and matches(self.d,self.account,self.guard) and
                       verified_protection(self.account,self.guard),"Vị thế hoặc trạng thái bảo vệ đã đổi.")
            self.exit_safe=True
        elif action in ("review_risk","reject_risk"):
            self._review_risk(params["version"])
            choice=dict(action=action,t=now(),version=params["version"])
            ref=self.j.archive.store(dict(kind="risk",offer=self.offer,decision=choice))
            self.j.put("risk_decision:"+self.src+":"+self.offer["protocol"],choice)
            self.offer["decision"]=choice
            if action=="review_risk":
                self.owner_task("Đánh giá lại ba trần rủi ro với chi phí bất lợi, khối lượng và giai đoạn mới.")
            self.notify("notice","Đã ghi yêu cầu nghiên cứu lại." if action=="review_risk" else
                        "Đã từ chối bộ giới hạn. Quyền hiện tại giữ nguyên.",dict(version=choice["version"]),ref)
        elif action.endswith("_proposal"):
            entry=proposals.inspect(self.j,self.src,params["proposal"])
            proposals.decide(self.j,entry["id"],action.split("_")[0])
            self.report_due=True
        elif action=="share_note":
            self.memory.share(params["message_id"],params["provider"],params["signature"])
            self.last_pack=None
        elif action=="forget":
            self.last_pack=None
            self._forget_question()
            self.memory_epoch+=1
            self.memory.forget(params["message_id"])
        elif action=="learn_frames":
            self.frame_book.grant(self,params,now())
        elif action=="learn_demo":
            self.authorize_learning(params)
        elif action in ("activate","reopen"):
            self.authorize(params,action)
        else:
            field,op=action.split("_")
            field="keep_awake" if field=="keep" else field
            insist(field in ("research","web","keep_awake"),"Cấu hình chưa được cấp quyền.")
            if field=="research" and op=="off" and self.d["enabled"]:
                self.control.pause(True)
            self.settings[field]=op=="on"
            if field=="research":
                if op=="on":
                    self.router.stopped.clear()
                    for timer in ("ollama","schedule","explore","draft"):
                        self.timers.pop(timer,None)
                else:
                    self.router.stopped.set()
                    self._forget_question()
                    self.router.invalidate()
                    self.reviews_ai.invalidate(self,now())
            self.next_scan=True
            self.j.put("settings",self.settings)
            if not self.settings["web"]:
                self.latest_news=[]
            if not self.settings["research"]:
                self.desk.cancel()
                if self.active and not self.cancel.is_set():
                    self.j.progress(self.active["id"],"queued","Đã giữ tiến độ. Sẽ kiểm tra lại dữ liệu khi tiếp tục.")
                self.cancel.set()
            self.notify("notice","Đã cập nhật chế độ hoạt động.")
        if "chat_frame" in q:
            note={"protect":"Đã đề nghị siết SL. Chờ MT5 xác nhận.",
                  "chat_profile":"Đã lưu cài đặt "+frames.name(params["profile"]["minutes"])+". Kiểm tra bài học và duyệt lại khung trước khi tiếp tục." if action=="chat_profile" else "",
                  "close":"Đã yêu cầu đóng vị thế TRACE. Chờ đối chiếu MT5.",
                  "pause":"Đã tạm dừng mở mới. Vẫn giữ bảo vệ vị thế.",
                  "resume":"Đã bỏ tạm dừng. TRACE vẫn kiểm tra điều kiện từng tín hiệu.",
                  "stop":"Đã yêu cầu dừng khẩn cấp. Kiểm tra phản hồi EA."}.get(action,"Đã cập nhật theo xác nhận của anh.")
            self.memory.add("ai",note,minutes=q["chat_frame"])
        return {}

    def authorize_learning(self,details):
        a,g=self.account,self.guard
        insist(not self.eligible(learning=True) and details.get("reviewed") is True
               and details["protection"]==self.receipt["protection"] and details["boot"]==g["boot"],
               "Kiểm tra lại TRACE và EA trước khi bật phiên học.")
        bundle=demo_learning.prepare(self.j,a,self.observed,self.lesson)
        insist(details["ref"]==digest(bundle) and details["caps"]==bundle["caps"] and
               details["profile"]==self.profile==a["profile"] and details["training"]==self.lesson["training"]
               and details["base"]==bundle["base"] and details["lot"]==a["minimum"]
               and details["model"]==self.router.choice["model"],
               "Bài học, giá trị tài khoản, chi phí hoặc cấu hình đã đổi. Hãy kiểm tra lại.")
        ref=self.j.archive.store(bundle)
        approval=self.j.archive.store(dict(kind=demo_learning.MODE,snapshot=ref,decision=details,t=now()))
        k=bundle["costs"]
        proof=dict(owner=True,protected=True,version=digest([details,self.receipt]),source=self.src,approval=approval,
                   strategy=self.lesson["policy"]["id"],slippage=k["slip"]*2,cost=k["fee"]*2,
                   approved_at=now(),evidence=ref,news=news.STAMP,build=self.receipt["protection"],
                   mode=demo_learning.MODE,lot=bundle["lot"])
        self.control.activate(a,g,bundle["caps"],proof,bundle["base"])
        self.live=self.shadow=demo_learning.runtime(self.j,a,self.d)
        self.offer=None
        self.next_scan=True
        self.watching.clear()
        self.last_signal=self.last_watch=None
        insist(self.live,"Không đọc lại được hồ sơ học. Chưa gửi quyền tới EA.")
        self.terminal.permit(a,self.d,g,now())
        self.stop_request=None
        self.j.put("last_stop",None)
        self.notify("notice","Đã duyệt học trực tiếp. Chờ TraceGuard xác nhận phiên Demo.",dict(lot=bundle["lot"]),ref)

    def authorize(self,details,action):
        self._review_risk(details.get("version"))
        a,g=self.account,self.guard
        insist(not self.eligible() and details.get("reviewed") and
               details["ref"]==self.live["id"] and details["base"]==a["equity"] and
               details["estimate"]==self._limit_estimate(details["caps"])["result"] and
               details["estimate"]["suitable"] and details["estimate"]["max_volume"]<=a["maximum"] and
               details["protection"]==self.receipt["protection"] and not self.offline,
               "Bằng chứng, vốn hoặc tài khoản đã đổi. Yêu cầu duyệt lại.")
        k=self.live["report"]["costs"]
        approval=self.j.archive.store(dict(kind="risk",offer=self.offer,decision=details,
                                       action=action,t=now(),limits_edited=any(details["caps"][k]!=self.offer[k] for k in details["caps"])))
        self.j.event("notice","Đã lưu đề xuất và giới hạn thực tế được duyệt.",dict(version=self.offer["version"]),approval)
        proof=dict(owner=True,protected=True,version=digest([details,self.receipt]),source=self.src,approval=approval,
                   strategy=self.live["policy"]["id"],slippage=k["slip"]*2,cost=k["fee"]*2,
                   approved_at=now(),evidence=self.live["id"],news=news.STAMP,build=self.receipt["protection"])
        if action=="reopen":
            investigation=self.j.get("recovery:"+self.d["session"])
            insist(self.recovery_ready(),"Chưa kiểm chứng phục hồi.")
            proof.update(investigation=investigation["evidence"],recovery=True,reopen=True)
        self.control.activate(a,g,details["caps"],proof,details["base"])
        self.terminal.permit(a,self.d,g,now())
        self.stop_request=None
        self.j.put("last_stop",None)
        self.notify("notice","Đã gửi phê duyệt đến EA. Chờ xác nhận phiên vốn.")

    def _choose_service(self,request):
        # Only an identical, explicitly re-confirmed service on a cold start can be
        # reconnected while the previous Demo session is idle. Changes still require pause.
        same=bool(self.router.external and not self.router.link and request.get("choice")==self.router.choice
                  and demo_learning.active(self.d) and not self.d["gap"] and not self.d["locks"]
                  and self.d["proof"].get("build")!=self.receipt.get("protection"))
        insist(not self.offline and not self.control.broken and not self.d["pending"] and not self.d["exposure"] and
               (not self.d["enabled"] or (self.d["paused"] or same) and matches(self.d,self.account,self.guard) and self.guard["flat"]),
               "Cần tạm dừng mở lệnh và chờ hết vị thế trước khi đổi mô hình.")
        insist(not providers.JOBS.intersection(self.pending),
               "Đang hoàn tất một lượt AI. Chờ kết thúc rồi chọn lại mô hình.")
        choice=request["choice"]
        if choice.get("provider")=="ollama":
            item=next((v for v in self.local_models or [] if v["name"]==choice.get("model")),None)
            insist(item or self.local_models is None and choice.get("model")==qwen.MODEL,
                   "Hãy làm mới danh sách rồi chọn một mô hình có sẵn trên Mac.")
            levels=item["efforts"] if item else self.local_efforts
            insist(choice.get("effort","default") in ["default"]+levels+([] if levels else ["off"]),
                   "Mức suy luận không có trong thông tin Ollama trên máy.")
        self.router.select(choice,request.get("link",""))
        self._forget_question()
        self.last_pack=None
        self.j.put("provider",self.router.choice)
        self.health=qwen.Health()
        self.timers.pop("ollama",None)
        self.confirm.pending=None
        self.next_scan=True
        if self.router.external:
            self.model=self.router.status()
        else:
            self.local_efforts=levels
            self.model_sample=live_context.ModelSample(choice["model"])
            self.model=dict(ready=False,name=choice["model"],message="Đang kiểm tra Ollama")
        self.notify("notice","Đã chọn mô hình "+self.model["name"]+". Giữ nguyên quyền giao dịch.")
        return dict(selectedModel=self.model["name"])

    def command(self,request):
        op=request.get("op")
        self.state_revision+=1
        if op in ("reviewOutcome","nativeChoice","frame_select","note","pin","private","edit","request","confirm","task","message","manage","compare","evidence","investigate","dismiss","simulate_caps"):
            insist(request.get("market_epoch",self.market_epoch)==self.market_epoch,
                   "MT5 đã đổi nguồn. Hãy kiểm tra lại tài khoản đang xem.")
        if op=="plans":
            insist(request.get("market_epoch")==self.market_epoch and
                   request.get("revision")==self.plans.revision(self),"Quyền lập kế hoạch đã đổi. Xem lại phiên Demo.")
            return self.plans.switch(self,request.get("enabled"))
        if op=="watch":
            insist(request.get("market_epoch",self.market_epoch)==self.market_epoch,"Phiên MT5 đã thay đổi.")
            return self.watch.switch(self,request.get("enabled"),now(),request.get("revision"))
        if op=="assistant":
            return self.sidecar.switch(self,request.get("enabled"))
        if op=="reviewOutcome":
            self.reviews_ai.requeue(self,request.get("id"),request.get("basis"))
            return {"notice":"Đã xếp lại phần phân tích kết quả. Không gửi lệnh."}
        if op=="nativeReference":
            insist(not self.offline and not self.d["enabled"] and not self.control.broken and
                   not self.d["pending"] and not self.d["exposure"] and isinstance(request.get("folder"),str),
                   "Chỉ thay đổi nguồn đối chứng khi chưa bật Demo.")
            self.desk.cancel()
            try:
                self.reference.configure(request["folder"])
            except (OSError,ValueError):
                raise Denied("Chọn TraceXAU có pages.tsv, swfx.tsv, events.tsv hoặc XAUUSD.csv hợp lệ.") from None
            self.timers.pop("reference",None)
            self.timers.pop("cross",None)
            self.j.put("compare:"+self.src,None)
            self.notify("source","Đã liên kết kho nghiên cứu Dukascopy." if self.reference.path else
                        "Đã ngừng đọc kho Dukascopy. Giữ nguyên bằng chứng đã có.")
            return {}
        if op=="nativeTelegramLink":
            self.bot.attach(self,request)
            return {}
        if op=="nativeTelegramMessage":
            self.bot.receive(self,request)
            return {}
        if op=="nativeChoice":
            return self._choose_service(request)
        if op=="get":
            return {}
        if op=="contextPanel":
            self.panel_open=request.get("open") is True
            if not self.panel_open:
                self.router.contexts.observe(None)
            return {}
        if op=="levels":
            if not self.offline and self.due("refresh_levels",2):
                self.submit("levels",qwen.catalog)
            return {}
        if op=="frame_select":
            self._focus(request.get("minutes"))
            return {}
        if op=="view":
            insist(request["view"] in ("activity","trades","reports"),"Khu vực không hợp lệ.")
            self.selected=request["view"]
            return {}
        if op=="host":
            self.machine={k:request[k] for k in ("ac","battery","thermal","memory","busy","low_power","alerts","login","working","awake")
                          if k in request}
            return {}
        if op=="message":
            return self.message(request["text"])
        if op=="simulate_caps":
            self.observe()
            self._review_risk(request.get("version"))
            return dict(estimate=self._limit_estimate(request))
        if op=="task":
            self.owner_task(request["text"])
        elif op=="manage":
            i=int(request["id"])
            action=request["value"]
            insist(action in ("paused","queued"),"Không thể xử lý nhiệm vụ.")
            row=self.j.db.execute("SELECT state,reason,progress FROM tasks WHERE id=? AND src IN ('',?)",
                                  (i,self.src)).fetchone()
            insist(row and row[0] in (("running","queued","waiting") if action=="paused" else ("paused","review")),
                   "Trạng thái nhiệm vụ đã thay đổi. Hãy xem trạng thái hiện tại.")
            if self.active and self.active["id"]==i:
                self.cancel.set()
            reason="Đã dừng theo yêu cầu." if action=="paused" else "Đã xếp hàng để tiếp tục."
            self.j.progress(i,action,reason,row[2])
            if action=="queued" and self.j.get("qwen_retries:"+str(i)):
                self.j.put("qwen_retries:"+str(i),0)
        elif op=="request":
            return self.request(request["action"],request.get("params",{}))
        elif op=="confirm":
            return self.apply(request["nonce"],request.get("nativeApproval"))
        elif op=="cancel":
            self.confirm.pending=None
        elif op=="emergency":
            self.stop(request.get("nonce"))
        elif op=="compare":
            insist(not self.router.external,"Chỉ so sánh khi đã chọn Ollama trên Mac.")
            insist(not self.offline and self.model["ready"] and self.settings["research"] and
                   self.available_space and research.resource_plan(self.machine)[0]!="rest",
                   "Chờ Ollama và tài nguyên trên Mac để so sánh.")
            insist(not self.active and not self.d["exposure"] and not self.d["pending"] and
                   not {"chat","bot","compare","probe"}.intersection(self.pending),"Đang ưu tiên công việc khác.")
            self.cancel=threading.Event()
            self.submit("compare",comparison.compare,int.from_bytes(os.urandom(4),"big"),
                         research.research_memory(self.j,self.src),self.cancel.is_set)
        elif op=="investigate":
            self.investigate()
        elif op=="search":
            self.history_open=request.get("history",True) is True
            self.query=str(request.get("text",""))[:200] if self.history_open else ""
        elif op in ("note","pin","private"):
            self._remember(op,request)
        elif op=="edit":
            self.last_pack=None
            self.confirm.pending=None
            insist(not chat.sensitive(request["text"]),"Không lưu thông tin đăng nhập.")
            self._forget_question()
            self.memory_epoch+=1
            self.memory.edit(request["id"],request["text"])
        elif op=="report":
            kind=request["period"]
            insist(kind in ("day","week","month","all"),"Kỳ báo cáo không hợp lệ.")
            self.period=kind
            self.back=max(0,min(120,int(request.get("back",0))))
            self.report_due=True
        elif op=="page":
            section=request.get("section","orders")
            number=max(0,min(1000000,int(request.get("number",0))))
            if section=="tasks":
                self.task_page=number
            elif section=="events":
                category=request.get("category",self.event_filter)
                insist(category in ("all","study","risk"),"Bộ lọc không hợp lệ.")
                self.event_page=number if category==self.event_filter else 0
                self.event_filter=category
            else:
                insist(section=="orders","Mục không hợp lệ.")
                self.trade_page=number
        elif op=="evidence":
            obj=self.j.archive.load(request["ref"])
            if obj.get("kind") in ("28C","4B"):
                obj=proposals.inspect(self.j,self.src,request["ref"])
            if "report" in obj:
                r=obj["report"]
                n=len(r.get("orders",[]))
                page=max(0,int(request.get("page",0)))
                r["orders"]=r.get("orders",[])[page*20:(page+1)*20]
                for order in r["orders"]:
                    for name in ("A","B"):
                        display_marks(order[name])
                r["pages"]=math.ceil(n/20)
                r["page"]=page
                r["browsing"]="page" in request
            return {"evidence":obj,"ref":request["ref"]}
        elif op=="dismiss":
            self.alert=None
        elif op=="quit":
            self.observe()
            if not self.d["enabled"] and not self.d["pending"] and not self.d["exposure"] and not self.control.broken:
                self.exit_safe=True
            else:
                opts=exit_options(self.account,self.guard)
                if self.d["pending"] or self.d["exposure"] or self.control.broken or not matches(self.d,self.account,self.guard):
                    opts=[o for o in opts if o!="quit"]
                if self.d["pending"] or self.control.broken or not matches(self.d,self.account,self.guard):
                    opts=[o for o in opts if o not in ("protected_quit","close")]
                if "quit" in opts:
                    self.exit_safe=True
                else:
                    return {"quit_choices":opts or ["unverified_quit"]}
        else:
            raise Denied("Thao tác không hợp lệ.")
        return {}

    def context_view(self,pack=None):
        if not self.panel_open or self.selected!="activity":
            return None
        provider=self.router.choice["provider"]
        resting=self.memory.active_at is None and self.memory.closed>0
        if pack is None:
            pack=(contextpack.compose(provider,"",[],[],[],[],0,0) if resting else
                  self.memory.pack(provider=provider,minutes=self.frames.selected))
        helpers={"peer","research"} if self.router.external and self.sidecar.enabled else set()
        lanes=(*providers.LANES.values(),"feed")
        view=self.router.contexts.view(provider,lanes,pack,resting,helpers)
        view.update(frame=self.frames.selected,stamp=now())
        if provider=="ollama":
            view["model"]=None if self.offline else self.model_sample.poll(self.context_worker,now())
            view["short_idle"]=self.model_sample.shorten(now(),self.d,self.account)
            process=self.model_sample.process
            tracker=self.router.contexts
            tracker.observe(process["pid"] if process and 0<=now()-process["stamp"]<=15 else None)
            view["process"]=tracker.measure()
        else:
            self.router.contexts.observe(None)
        return view

    def state(self):
        d=self.d
        a=self.account
        g=self.guard
        if self.report_due or not self.cached_report or (self.selected=="reports" and self.due("reports",10)):
            self.cached_report=report(self.j,self.src,self.period,self.offset,self.back)
            try:
                self.tick_summary=micro.summary(self.j,self.src,now(),self.frames.profiles[1])
                self.older_ticks=micro.hours(self.j,self.src,now(),self.frames.profiles[1])
                self.reactions=economy.memory(self.j,self.src,now())
                self.reviews=proposals.list_for_review(self.j,self.src)
            except (ValueError,OSError):
                self.tick_summary=None
                self.older_ticks=None
                self.reactions=[]
                self.reviews=[]
                self.alert=dict(kind="warning",title="Chưa đọc được bằng chứng đề xuất.",t=now())
            self.report_due=False
        machine=research.resource_plan(self.machine)
        spec=demo_frames.spec_for(a,self.live) if demo_frames.enabled(d) else a
        menu=self.frame_book.view(self)
        # A late H1 entry may be impossible while M1 still has enough time.
        # Dispatch always checks the actual frame of the approved signal.
        if (menu and menu["multi"] and self.frame_book.active and not self.reviews_ai.current
                and not self.reviews_ai.ticket and not d["pending"] and not d["exposure"]):
            available=next((c for m,c in self.frame_book.active.items() if m not in menu["blocked"]),None)
            if available:
                spec=demo_frames.spec_for(a,available)
        safety=dict(learning=demo_learning.active(d),lot=(d["proof"] or {}).get("lot"),locks=[dict(key=k,text=self._lock_note(k)) for k in d["locks"]],
                   session=(d["session"] or "")[:8],enabled=d["enabled"],caps=d["caps"],paused=d["paused"],
                   accepted=bool(d["proof"] and d["proof"].get("accepted")),redeliver=self.can_redeliver(),
                   peak=d["peak"],lifetime_peak=d["lifetime_peak"],base=d["base"],day_base=d["day_base"],
                   link=self.link.message,approved_frames=sorted(map(int,d["proof"]["frames"])) if demo_frames.enabled(d) else [],
                   pending=bool(d["pending"]),gap=bool(d["gap"]),interruption=d["gap"] or d.get("last_gap"),broken=self.control.broken,
                   reasons=(self.runtime_blockers+gate(d,spec,g,d["strategy"])) if d["enabled"] else self.eligible(),
                   stop=self.stop_request,active=bool(not self.link.message and self.settings["research"] and d["enabled"] and not gate(d,spec,g,d["strategy"]) and
                       g and not g["paused"] and self.live and not self.runtime_blockers and
                       not self.health.blocker(self.model,time.monotonic()) and not self.read_error),
                   protection_warning=self.protection_warning,
                   protected=bool(d["enabled"] and not d["pending"] and not self.control.broken and
                                   matches(d,a,g) and verified_protection(a,g)))
        rows=[]
        page=self.trade_page
        tasks=self.j.tasks(limit=7,offset=self.task_page*6)
        active=self.j.tasks("active",limit=1)
        events=self.j.events(46,offset=self.event_page*45,category=self.event_filter)
        if self.selected=="trades":
            batch=self.j.db.execute("""SELECT id,book,payload FROM signals
                  WHERE src=? AND book IN ('demo','pair')
                  AND NOT EXISTS(SELECT 1 FROM manual_exits x WHERE x.src=signals.src AND x.id=signals.id)
                  ORDER BY t DESC,rowid DESC LIMIT 31 OFFSET ?""",
                  (self.src,page*30)).fetchall()
            actual={r["id"]:r for r in demo_rows(self.j,self.src,ids={i for i,b,_ in batch if b=="demo"})}
            for ident,book,raw in batch:
                item=actual.get(ident) or json.loads(raw)
                item["book"]=book
                item["model_check"]=trade_review.detail(self.j,self.src,ident,"outcome" if book=="demo" else "entry")
                if book=="demo" and item.get("paper"):
                    item["path"]=observatory.path(self.j,self.src,ident,now())
                    item["watch_reviews"]=self.watch.history(self,ident)
                    item["entry_check"]=trade_review.detail(self.j,self.src,item["paper"],"entry")
                display_marks(item)
                rows.append(item)
        window,observation=self._progress()
        preflight=self.eligible()
        learning=None
        if demo_learning.allowed(a) and not self.offline and not d["enabled"] and not d["session"]:
            selected=self.lesson if self.lesson_scope==(self.src,digest(self.profile)) else None
            learning=dict(reasons=self.eligible(learning=True),examples=selected["examples"] if selected else None,
                          style=selected["policy"]["style"] if selected else None,lot=a["minimum"])
        review=self._review_state(preflight)
        resting=self.memory.active_at is None and self.memory.closed>0
        provider=self.router.choice["provider"]
        if resting:
            pack=contextpack.compose(provider,"",[],[],[],[],0,0)
        else:
            pack=self.memory.pack(provider=provider,minutes=self.frames.selected)
        key=(self.src,self.j.db.execute("SELECT max(rowid) FROM ideas WHERE src=?",(self.src,)).fetchone()[0])
        if key!=self.learned_key:
            self.learned=training_review(self.j,self.src,limit=12)["recent"]
            self.learned_key=key
        return dict(view=self.selected,offline=self.offline,now=now(),revision=self.state_revision,account=status_reference(a,g),monitor=self.monitor,
                    mt5_setup=self.install_status,installing=self.install_job is not None,market=self.market_status,guard=self.guard_status,ping_us=(g or {}).get("ping_us"),info=self.info,quality=self.quality,observed=self.observed,
                    service=self.router.choice,local_models=self.local_models,efforts=dict(ollama=self.local_efforts,deepseek=providers.DEEP_EFFORTS),
                    plans=self.plans.view(self,now()),study_lab=self.observatory.view(self,now()),
                    panel=self.observatory.panel(self,now()),
                    usage=(usage:=self.router.usage.view(now())),assistant=self.sidecar.view(self,usage),
                    ai_busy=bool(providers.JOBS.intersection(self.pending)),
                    test_window=window,observation=observation,profile=self.profile,frames=self.frames.views(self),
                    viewed_minutes=self.frames.selected,checking=self.j.archive.checking,market_epoch=self.market_epoch,
                    reader_gap=self.j.get("reader_gap:"+self.src) or self.j.get("last_reader_gap:"+self.src),
                    learning=learning,frame_demo=menu,preflight=preflight,review=review,other_reviews=self.other_reviews(),demo_progress=self._demo_progress(),safety=safety,receipt=self.receipt,model=self._model_view(),settings=self.settings,offer=self.offer,
                    machine=dict(self.machine,profile=machine[0],reason=machine[2],light_cloud=self._light_cloud()),activity=self.now_status,
                    quota=QUOTA,used=self.j.archive.usage(),events=events[:45],
                    event_page=self.event_page,more_events=len(events)>45,event_filter=self.event_filter,
                    task_page=self.task_page,more_tasks=len(tasks)>6,current_task=active[0] if active else None,
                    backup=self.j.get("checkpoint_time"),saving="backup" in self.pending,
                    tasks=[self._task_card(t) for t in tasks[:6]],
                    research_wait=self.research_wait(),
                    watching=[dict(id=c["id"],style=c["policy"]["style"],n=len(c["forward"]),
                                  days=len({s["day"] for s in c["forward"]}),until=c["until"],
                                  missing=sum(not s["complete"] for s in c["forward"])) for c in self.watching],
                    trials=self.j.trials(self.src,limit=10),messages=self.memory.find(self.query,view="chat",active=not self.history_open),
                    chat_resting=resting,history_open=self.history_open,chat_blocks=self.memory.blocks(self.frames.selected),
                    ai_streams=sorted({providers.LANES[k] for k in self.pending if k in providers.LANES}),
                    memories=self.memory.find(self.query,view="notes"),pinned=self.memory.find(self.query,view="pinned",active=not self.history_open),
                    query=self.query,chat_busy=bool(self.question or "chat" in self.pending or self.router.external and "bot" in self.pending),summary=pack.text,
                    context_panel=self.context_view(pack),context=pack.stats,last_context=self.last_pack,learned=self.learned,
                    event_check=self.event_check if a else None,calendar=self.calendar.status(now()),
                    public_calendar=self.public_calendar.view(self),
                    feeds=library.health(self.j,self.feed_name if "feed" in self.pending else None),
                    papers=[dict(publisher=x["publisher"],title=x["title"],published=x["published"],known=x["known"],
                            url=x["url"]) for x in self.latest_news[:6]],
                    model_reviews=self.reviews_ai.summary(self),report=self.cached_report,orders=rows[:30],page=page,more=len(rows)>30,
                    alert=None if self.alert and self.alert["kind"]=="approval" else self.alert,exit_safe=self.exit_safe,waiting_close=self.waiting_close,
                    recovery=self.recovery_ready() if d["enabled"] else False,
                    reference=self.reference.view(),cross=self.j.get("compare:"+self.src) if self.reference.usable() else None,
                    adaptation=self.adaptation.view(self),oversight=self.watch.view(self),experience=self.lessons_audit[1] if self.lessons_audit and self.lessons_audit[0]==self.src else None,
                    tick_learning=self.reflex.view(self.account),scalping=self.tick_summary,older_ticks=self.older_ticks,reactions=self.reactions,workshop=evolution.status(self.j,self.src),desk=self.desk.kind,reviews=self.reviews,model_comparison=self.j.get("qwen_comparison"),comparing="compare" in self.pending,
                    selected_strategy=self.live["policy"]["style"] if self.live else None,
                    preview=(dict(id=self.shadow["id"],n=self.shadow["n"],limit=STANDARDS["monitor"])
                             if self.shadow and "preview" in self.shadow else None),
                    paper_strategy=self.shadow["policy"]["style"] if self.shadow else None)

    def close(self):
        self.public_calendar.close()
        self.desk.close()
        self.adaptation.close()
        self.sidecar.close()
        self.router.shutdown()
        self.cancel.set()
        self.stop_backup.set()
        for pool in self.model_workers.values():
            pool.shutdown(wait=False,cancel_futures=True)
        self.worker.shutdown(wait=False,cancel_futures=True)
        self.feed_worker.shutdown(wait=False,cancel_futures=True)
        self.context_worker.shutdown(wait=False,cancel_futures=True)
        self.storage_worker.shutdown(wait=False,cancel_futures=True)
        if self.d["enabled"]:
            try:
                if self.account:
                    self.terminal.beat(self.account,self.d,self.guard,False,now())
                self.control.disconnect()
            except Exception:
                pass
        if not self.control.broken and self.available_space:
            self.reflex.flush(self.j)
        self.market.close()
        self.memory.close()
        self.j.close()
