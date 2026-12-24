"""Provider bridge. Only the signed native host handles network credentials."""
from contextvars import ContextVar
import queue
import re
import threading
import time
import uuid
from .safeio import canonical
from .meter import Meter, Limit, WatchLimit, API_MODELS
from . import chat, live_context

LOCAL="qwen3.8:27b-mlx"
JOBS={"bot","chat","study","explore","idea","probe","compare","improve","entry","outcome","watch","outlook","practice"}
# Logical isolation does not require extra copies of the model. The owner thread
# selects a lane, then the worker owns the context variables for that job.
LANES={"chat":"chat","bot":"telegram","study":"research","explore":"research","idea":"research",
       "improve":"research","practice":"research","compare":"compare","entry":"entry","watch":"watch",
       "outcome":"outcome","outlook":"plan","peer":"peer","probe":"probe"}

SCOPE=ContextVar("trace_request",default=None)
CURRENT=ContextVar("trace_model",default=None)
ERRORS={
    "throttled":"Chạm giới hạn tốc độ. Chờ dịch vụ sẵn sàng.",
    "offline":"Không kết nối được dịch vụ AI.",
    "quota":"Đã chạm hạn mức dịch vụ. Xem mức sử dụng rồi chọn lại.",
    "billing":"Dịch vụ báo hết số dư. Kiểm tra tài khoản API.",
    "login":"Hãy đăng nhập lại hoặc kiểm tra khóa trong Chọn AI.",
    "permission":"Tài khoản hoặc gói hiện tại chưa cấp quyền. Kiểm tra trong Chọn AI.",
    "model":"Mô hình hoặc định dạng yêu cầu chưa được hỗ trợ.",
    "timeout":"DeepSeek quá thời gian chờ. Chưa rõ phí. Đã giữ dự phòng, không tự gửi lại.",
    "interrupted":"Phản hồi bị ngắt. Chưa rõ phí. Không tự gửi lại.",
    "invalid":"Chưa xác nhận được nội dung hoặc số token. Không tự gửi lại.",
    "cancelled":"Đã dừng lần gọi AI.",
    "unavailable":"Nhà cung cấp chưa sẵn sàng. Chọn lại khi muốn tiếp tục.",
}


class ServiceError(ValueError):
    pass


class WatchDeferred(ServiceError):
    """No dispatch. The owner reserved this budget for other work."""


class SignalWithdrawn(ServiceError):
    """The signal expired before dispatch or while a complete reply was in flight."""


class Incomplete(ServiceError):
    """A billed reply ended without usable content. Never replay this prompt."""


class ConnectionLost(ServiceError):
    """Only inference transport failures may be retried."""
    pass


def active():
    return CURRENT.get()


def remote():
    return bool(active() and active()[0].external)


REASONING=("none","minimal","low","medium","high","xhigh","max")
DEEP_EFFORTS=("off","low","high","max")


def local_name(model):
    # Registry and network endpoints are deliberately outside the local picker.
    return bool(isinstance(model,str) and len(model)<=160 and
                re.fullmatch(r"(?:[a-zA-Z0-9][a-zA-Z0-9_.-]*/){0,2}[a-zA-Z0-9][a-zA-Z0-9_.-]*:[a-zA-Z0-9][a-zA-Z0-9_.-]*",model)
                and not model.lower().endswith((":cloud","-cloud")))


def config(provider,model,calls=0,budget=0,effort=None,reconnect=None):
    # Old sessions did not include consent to resubmit charged calls.
    if reconnect is not None and type(reconnect) is not bool:
        raise ServiceError("Cần xác nhận cách kết nối lại.")
    flags={} if reconnect is None else dict(reconnect=reconnect)
    if effort is None:
        effort="off" if provider in ("ollama","deepseek") else "default"
    levels={"deepseek":DEEP_EFFORTS,"ollama":("off","on")+REASONING,"chatgpt":REASONING}
    if not isinstance(effort,str) or effort not in ("default",)+levels.get(provider,()):
        raise ServiceError("Mức suy luận không được hỗ trợ. Vui lòng chọn lại mô hình.")
    if provider=="ollama" and local_name(model):
        return dict(provider=provider,model=model,calls=0,budget=0,effort=effort,**flags)
    if (provider not in ("chatgpt",*API_MODELS) or not isinstance(model,str)
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}",model)
            or type(calls) is not int or not 1<=calls<=10000):
        raise ServiceError("Chọn mô hình hợp lệ và nhập số lượt tối đa mỗi ngày.")
    if provider in API_MODELS and (model not in API_MODELS[provider] or type(budget) not in (int,float)
           or not .01<=budget<=10000 or round(budget,2)!=budget):
        raise ServiceError("Cần ngân sách API mỗi ngày từ 0,01 USD và mô hình đã biết giá.")
    return dict(provider=provider,model=model,effort=effort,calls=calls,budget=budget if provider in API_MODELS else 0,**flags)


class Router:
    def __init__(self,home,last=None,*,usage=None):
        self.usage=usage if usage is not None else Meter(home)
        self.assistant=False
        self.choice=config(**last) if last else config("ollama",LOCAL)
        self.hold="Xác nhận lại dịch vụ trong Chọn AI sau khi mở TRACE." if self.external else ""
        self.link=""
        self.lock=threading.Lock()
        self.line=threading.Lock()
        self.lanes={}
        self.contexts=live_context.Active()
        self.generation=0
        self.delays=(3,12)
        self.retrying=self.failures=self.retry_due=self.interruptions=0
        self.budget_day=None
        self.recheck=""
        self.events=queue.Queue()
        self.guards={}
        self.sent=set()
        self.calls={}
        self.outbox=queue.Queue()
        self.stopped=threading.Event()
        self.tested=False
        self.lost_transport=False

    @property
    def external(self):
        return self.choice["provider"]!="ollama"

    def select(self,value,link):
        chosen=config(**value)
        if chosen["provider"]!="ollama" and not re.fullmatch(r"[a-f0-9]{32}",link):
            raise ServiceError("Cần xác nhận trên Mac.")
        with self.lock:
            if self.calls:
                raise ServiceError("Chờ hoàn tất lần gọi đang diễn ra.")
            self.invalidate()
            self.retrying=self.failures=self.retry_due=0
            self.budget_day=None
            self.recheck=""
            self.choice=chosen
            self.hold=""
            self.link=link
            self.tested=False
            self.lost_transport=False

    def for_job(self,kind):
        # Paid providers retain one serialized transport and one authority.
        # Keep the primary router for the time-critical decision and probe.
        if self.external or kind in ("entry","probe","outlook") or self.assistant:
            return self
        key=LANES[kind]
        if key not in self.lanes:
            worker=Router(None,usage=self.usage)
            # Inherit the selected local configuration, including its reasoning setting.
            worker.contexts=self.contexts
            worker.choice=dict(self.choice)
            worker.generation=self.generation
            worker.delays=self.delays
            worker.stopped=self.stopped
            self.lanes[key]=worker
        return self.lanes[key]

    def invalidate(self):
        # An interrupted scope must stay cancelled even after a fast stop/start.
        self.generation+=1
        if not self.assistant:
            self.contexts.reset()
        for worker in self.lanes.values():
            worker.generation=self.generation
        self.lanes.clear()

    def _same_session(self,scope):
        return bool(scope and not self.stopped.is_set() and self.generation==scope["generation"])

    def _valid(self,scope):
        return bool(self._same_session(scope)
                    and (not scope.get("cancel") or not scope["cancel"].is_set())
                    and (not scope.get("deadline") or time.monotonic()<scope["deadline"]))

    def check(self,*,entry_safe=False):
        scope=SCOPE.get()
        if not self._valid(scope):
            # A withdrawn price setup is not evidence of either health or a disconnection.
            if (entry_safe and active()==(self,"entry") and self._same_session(scope)
                    and not self.hold and not self.retrying):
                raise SignalWithdrawn("Tín hiệu đã hết hiệu lực.")
            raise ServiceError(ERRORS["cancelled"])

    def recovery(self):
        remaining=max(0,int(self.retry_due-time.monotonic()+.999))
        if self.retrying or remaining:
            msg=(f"Mất kết nối. Tự thử lại sau {remaining} giây." if remaining else
                 f"Đang kết nối lại, lần {self.retrying}.")
            if self.recheck=="discarded" and remaining:
                msg=f"Phản hồi thiếu. Tự kiểm tra kết nối sau {remaining} giây."
            return dict(reconnecting=True,retry_in=remaining,ready=False,message=msg)
        return {}

    def status(self):
        name=self.choice["model"]
        provider=self.choice["provider"]
        if self.budget_day is not None and int(time.time())//86400>self.budget_day:
            self.budget_day=None
            self.hold=""
        data=dict(name=name,provider=provider,title={"deepseek":"DeepSeek","chatgpt":"ChatGPT","openai":"OpenAI API",
                      "claude":"Claude API","gemini":"Gemini API","ollama":"Ollama"}[provider],
                  ready=not self.hold and bool(self.link),version=provider+"/"+name,
                  tested=self.tested,needs_owner=bool(self.hold and self.budget_day is None),message=self.hold or ("Đã phản hồi" if self.tested else "Chờ lượt đầu"))
        if not self.hold:
            data.update(self.recovery())
        return data

    def run(self,kind,fn,*args,**kwargs):
        return self.run_guarded(kind,{},fn,*args,**kwargs)

    def run_guarded(self,kind,options,fn,*args,**kwargs):
        token=SCOPE.set({"generation":self.generation,**options})
        label=CURRENT.set((self,kind))
        try:
            return fn(*args,**kwargs)
        finally:
            CURRENT.reset(label)
            SCOPE.reset(token)

    def recover(self,request):
        """Serialize inference, including accounting, independently of MT5 and the UI."""
        while not self.line.acquire(timeout=.1):
            self.check(entry_safe=True)
        try:
            self.check(entry_safe=True)
            if self.hold:
                raise ServiceError(self.hold)
            if self.retry_due>time.monotonic():
                raise ConnectionLost("Đang chờ kết nối lại.")
            enabled=not self.external or self.choice.get("reconnect",False)
            kind=active()[1]
            for attempt in range(len(self.delays)+1):
                self.check(entry_safe=attempt==0)
                try:
                    result,metrics=request()
                except ConnectionLost as exc:
                    self.tested=False
                    self.interruptions+=1
                    self.lost_transport=str(exc) in (ERRORS["offline"],ERRORS["unavailable"])
                    self.check()
                    if not enabled:
                        self.hold=str(exc)
                        raise ServiceError(self.hold) from exc
                    if kind in ("watch","outlook") or attempt==len(self.delays):
                        self.failures=min(5,self.failures+1)
                        delay=min(900,60*2**(self.failures-1))
                        self.retry_due=time.monotonic()+delay
                        self.events.put(("waiting",kind,delay))
                        raise ConnectionLost(f"Chưa kết nối được AI. Tự thử lại sau {delay} giây.") from exc
                    delay=self.delays[attempt]
                    if str(exc)==ERRORS["throttled"]:
                        delay=max(delay,15*(attempt+1))
                    self.retrying=attempt+1
                    self.retry_due=time.monotonic()+delay
                    self.events.put(("retry",kind,delay))
                    while time.monotonic()<self.retry_due:
                        self.check()
                        self.stopped.wait(min(.1,max(0,self.retry_due-time.monotonic())))
                    continue
                self.check(entry_safe=attempt==0)
                if attempt or self.failures or self.recheck:
                    self.events.put(("connected",kind,attempt+1))
                self.tested=True
                self.lost_transport=False
                self.recheck=""
                self.failures=self.retry_due=0
                return result,dict(metrics,attempts=attempt+1)
        finally:
            if self.retrying and not self.failures:
                self.retry_due=0
            self.retrying=0
            self.line.release()

    def next_job(self):
        with self.lock:
            while not self.outbox.empty():
                payload=self.outbox.get_nowait()
                ident=payload["id"]
                slot=self.calls.get(ident)
                if slot and not slot.full():
                    if not self._valid(self.guards.get(ident)) or self.hold:
                        slot.put_nowait(dict(error="cancelled",unsent=True))
                    else:
                        self.sent.add(ident)
                        return payload
        return None

    def deliver(self,ident,data):
        with self.lock:
            worker=self.calls.get(ident)
            if worker and not worker.full() and ident in self.sent and isinstance(data,dict):
                worker.put_nowait(data)

    def ask(self,kind,instructions,prompt,schema,cap):
        if self.hold or self.stopped.is_set() or not self.link:
            raise ServiceError(self.hold or ERRORS["cancelled"])
        if kind not in JOBS or kind=="compare" or chat.sensitive(prompt):
            raise ServiceError("Không gửi nội dung riêng tư hoặc bài thử cục bộ ra dịch vụ ngoài.")
        if schema:
            prompt+="\nChỉ trả một đối tượng JSON đúng cấu trúc, không có khối Markdown.\n"+canonical(schema)
        if len(prompt)>24000:
            raise ServiceError("Dữ liệu vượt phạm vi đã xác nhận.")
        choice=dict(self.choice)
        effort=choice["effort"]
        maximum=max(1024,cap*3)
        if effort not in ("off","none","default") or (effort=="default" and choice["provider"]=="deepseek"):
            maximum=8192 if effort in ("high","xhigh","max","default") else 4096
        job=dict(link=self.link,provider=choice["provider"],model=choice["model"],instructions=instructions,
                 prompt=prompt,json=bool(schema),maximum=maximum,effort=effort)
        start=time.monotonic()
        with self.contexts.hold(choice["provider"],LANES[kind],instructions,prompt) as report:
            answer,metrics=self.recover(lambda:self._attempt(kind,choice,dict(job,id=uuid.uuid4().hex),start))
            report["input_tokens"]=metrics.get("input_tokens")
            return answer,metrics

    def _attempt(self,kind,choice,job,start):
        self.check(entry_safe=True)
        stamp=int(time.time())
        try:
            kwargs=dict(watch=SCOPE.get().get("watch")) if kind=="watch" else {}
            ident=self.usage.reserve(choice,kind,len(canonical(job).encode()),job["maximum"],stamp,**kwargs)
        except WatchLimit as exc:
            raise WatchDeferred(str(exc)) from exc
        except Limit as exc:
            self.hold=str(exc)
            if choice.get("reconnect"):
                self.budget_day=stamp//86400
            raise ServiceError(self.hold) from exc
        slot=queue.Queue(maxsize=1)
        with self.lock:
            self.guards[job["id"]]=SCOPE.get()
            self.calls[job["id"]]=slot
            self.outbox.put(job)
        try:
            try:
                reply=slot.get(timeout=240 if choice["provider"]=="deepseek" else 130)
            except queue.Empty:
                reply=dict(error="timeout" if choice["provider"]=="deepseek" else "interrupted")
        finally:
            with self.lock:
                key=job["id"]
                self.calls.pop(key,None)
                self.guards.pop(key,None)
                sent=key in self.sent
                if not sent:
                    reply=dict(error="offline",unsent=True)
                self.sent.discard(key)
        error=reply.get("error")
        usage=reply.get("usage")
        usage=usage if isinstance(usage,dict) else {}
        counted=self.usage.finish(ident,usage.get("input"),usage.get("output"),usage.get("hit"),
                                  unsent=bool(error and reply.get("unsent") is True))
        # Always settle usage. Classify dispatched errors even after the signal,
        # watch or plan expires in the same session. recover() discards any late success.
        unsent=not sent or (error=="cancelled" and reply.get("unsent") is True)
        if unsent or kind not in ("entry","outlook","watch") or not self._same_session(SCOPE.get()):
            self.check(entry_safe=unsent)
        self.lost_transport=False
        text=reply.get("text")
        # The endpoint explicitly finished a billed, truncated completion. Discard all
        # text. No retransmission, no change to the owner's effort, quota or budget.
        if error=="length" and counted and choice["provider"]=="deepseek":
            self.tested=False
            warning="DeepSeek chạm giới hạn đầu ra. Đã tính token và bỏ câu trả lời dở."
            if choice.get("reconnect"):
                self.recheck="truncated"
                self.events.put(("truncated",kind,0))
            else:
                self.hold=warning+" Chọn lại trong Chọn AI."
            raise Incomplete(warning)
        if error=="invalid" and counted and choice.get("reconnect") and not text:
            # A known bill and unusable response are separate from missing usage.
            # Only future work is eligible after backoff. Never replay this input.
            self.tested=False
            self.failures=min(5,self.failures+1)
            delay=min(900,60*2**(self.failures-1))
            self.retry_due=time.monotonic()+delay
            self.recheck="discarded"
            self.events.put(("discarded",kind,delay))
            raise Incomplete("AI đã tính token nhưng phản hồi không hợp lệ. Đã bỏ kết quả, chờ kiểm tra lại.")
        if error in ("interrupted","timeout","offline","unavailable","throttled") and not counted:
            raise ConnectionLost(ERRORS[error])
        if (error or not counted or not isinstance(text,str) or not text.strip() or len(text)>16000 or
                "<think>" in text or "</think>" in text or chat.sensitive(text)):
            reason=ERRORS.get(error,ERRORS["invalid"])
            if error!="cancelled":
                self.hold=reason
            raise ServiceError(reason)
        return text.strip(),dict(model=choice["model"],provider=choice["provider"],version=self.status()["version"],
                  effort=choice["effort"],tokens=usage["output"],input_tokens=usage["input"],
                  elapsed=round(time.monotonic()-start,3))

    def shutdown(self):
        self.stopped.set()
        self.invalidate()
        with self.lock:
            for key,worker in self.calls.items():
                if not worker.full():
                    worker.put_nowait(dict(error="interrupted",unsent=key not in self.sent))
