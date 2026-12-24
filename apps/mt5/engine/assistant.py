"""An opt-in local research lane. No trading authority, remote fallback or independent budget."""
from concurrent.futures import ThreadPoolExecutor
import time
from . import providers, research
from .journal import now
from .safety import insist


class Local:
    RESEARCH=frozenset(("study","idea","explore"))

    def __init__(self,app):
        self.enabled=app.j.get("assistant",False) is True
        self.router=providers.Router(app.home,usage=app.router.usage)
        self.router.contexts=app.router.contexts
        self.router.assistant=True
        self.router.delays=()  # schedule retries between jobs, never hold a worker for retry
        self.pool=ThreadPoolExecutor(1,thread_name_prefix="local-research")
        self.jobs={}
        self.retry=0
        self.last=app.j.get("assistant:last",0)

    def switch(self,app,on):
        insist(type(on) is bool and not app.control.broken,"Cần chọn bật hoặc tắt Ollama hỗ trợ.")
        insist(not on or app.router.external,"Ollama đang là AI chính trên máy.")
        if self.enabled!=on:
            app.j.put("assistant",on)
            self.enabled=on
            self.router.invalidate()
            self.retry=0
            self.router.retry_due=self.router.failures=0
            if self.jobs:
                app.cancel.set()
            app.j.event("notice","Đã bật Ollama hỗ trợ nghiên cứu trên Mac." if on else
                        "Đã tắt Ollama hỗ trợ. Lượt đang xử lý sẽ bị bỏ qua.")
        return {"assistant":on}

    def handles(self,app,kind):
        return self.enabled and app.router.external and kind in self.RESEARCH

    def blocker(self,app):
        if not self.enabled:
            return ""
        if not app.router.external:
            return "Ollama đang là AI chính."
        if not app.settings["research"] or app.offline:
            return "Đã tạm dừng nghiên cứu."
        if not app.router.link or app.router.hold:
            return "Chờ xác nhận AI chính."
        if app.d["pending"] or app.d["exposure"] or (app.account or {}).get("positions"):
            return "Ưu tiên bảo vệ vị thế."
        if app.d.get("settling") or app.d.get("gap") or not app.available_space:
            return "Chờ đối chiếu tài khoản và lưu trữ."
        level,_,why=research.resource_plan(app.machine)
        if level!="normal":
            return why
        delay=max(self.retry,self.router.retry_due)-time.monotonic()
        if delay>0:
            return f"Chờ thử lại Ollama sau {int(delay)+1} giây. Giữ việc trên Mac."
        return ""

    def start(self,app,name,fn,args,kwargs):
        insist(not self.jobs and not self.blocker(app),"Chưa đến lượt nghiên cứu trên Mac.")
        guard=kwargs.pop("_guard",None)
        scope=dict(generation=self.router.generation,**(guard or dict(cancel=app.cancel)))
        self.jobs[name]=scope
        app.pending[name]=self.pool.submit(self.router.run_guarded,name,scope,fn,*args,**kwargs)

    def valid(self,scope):
        return self.enabled and self.router._valid(scope)

    def settled(self,app,ok):
        while not self.router.events.empty():
            self.router.events.get_nowait()
        if ok:
            self.last=now()
            app.j.put("assistant:last",self.last)
            self.retry=0
        else:
            self.retry=time.monotonic()+120
            app.j.event("notice","Ollama chưa hoàn tất. Giữ việc trên Mac, không chuyển sang AI trực tuyến.")

    def view(self,app,usage):
        rows=[v for v in usage["by_job"] if v["kind"].startswith("assistant_") and v["provider"]=="ollama"]
        reason=self.blocker(app)
        return dict(enabled=self.enabled,model=providers.LOCAL,busy=bool(self.jobs),last=self.last,
                    tokens=sum(r["tokens"] for r in rows),completed=sum(r["counted"] for r in rows),
                    message=reason or ("Đang nghiên cứu trên Mac." if self.jobs else
                        "Chờ nhiệm vụ nghiên cứu." if self.enabled else "Đang tắt."))

    def close(self):
        self.router.shutdown()
        self.pool.shutdown(wait=False,cancel_futures=True)
