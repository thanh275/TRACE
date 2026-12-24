"""Slow, cancellable research jobs. The controller alone commits results to its journal."""
import threading
from concurrent.futures import ThreadPoolExecutor
from . import evolution, research, economy, micro, reference
from .journal import QUOTA, RESERVE
import shutil
from .journal import now
from .safeio import digest
from .learning import split_rows
from .replay import costs


class Desk:
    def __init__(self):
        self.worker=ThreadPoolExecutor(1,thread_name_prefix="workshop")
        self.stop=threading.Event()
        self.future=None
        self.src=""
        self.job=None
        self.kind=""

    def cancel(self):
        self.stop.set()
        if self.future:
            self.future.cancel()

    def close(self):
        self.cancel()
        self.worker.shutdown(wait=False,cancel_futures=True)

    def submit(self,kind,data,fn,*args):
        if self.future:
            return
        self.stop=threading.Event()
        self.job=data
        self.kind=kind
        self.future=self.worker.submit(fn,*args,self.stop.is_set)

    def finish(self,app):
        if not self.future or not self.future.done():
            return
        future,self.future=self.future,None
        data,self.job=self.job,None
        kind,self.kind=self.kind,""
        if self.stop.is_set() or self.src!=app.src:
            return
        try:
            result=future.result()
            if result is None:
                return
            evidence=result.get("costs",{})
            if evidence.get("profile") and kind in ("formula","ticks","cross","past"):
                profile=evidence["profile"]
                if app.frames.profiles.get(profile["minutes"])!=profile:
                    return
            if kind in ("reference","cross","history") and data!=app.reference.path:
                return
            if kind=="reference":
                app.reference.status=result
            if kind=="history":
                app.reference.status["walk"]=result
            if kind=="cross":
                ref=app.j.archive.store(result)
                item=dict(known=now(),ref=ref,matched=result["matched"],status=result["status"],
                          n=len(result["formulas"]),sentiment=result["sentiment"]["n"])
                if result["status"]=="compared":
                    with app.j.db:
                        app.j.db.execute("INSERT OR IGNORE INTO comparisons VALUES(?,?,?,?)",
                                     (ref,app.src,item["known"],result["minutes"]))
                app.j.put("compare:"+app.src,item)
                app.j.event("research","Đối chiếu riêng Exness và Dukascopy.",dict(minutes=item["matched"]),ref)
            if kind=="formula":
                evolution.save(app.j,app.src,result,data)
            if kind=="past":
                micro.save_hours(app.j,app.src,result,now())
                if len(result["hours"])<2:
                    self.past_due=now()+120
            if kind=="ticks":
                micro.persist(app.j,app.src,result,now())
                app.timers.pop("cross",None)
            if kind=="reaction":
                economy.remember(app.j,app.src,result,now())
            app.report_due=True
        except Exception as exc:
            if kind in ("reference","cross","history"):
                app.reference.status=dict(error="Không đọc được kho đối chứng. Kiểm tra lại quyền và dữ liệu.")
            if app.due("desk_error:"+kind,300):
                app.j.event("source","Giữ nguyên bằng chứng. Chưa hoàn tất lượt nghiên cứu phụ.",
                            dict(stage=kind,error=type(exc).__name__))

    def formula(self,app,a):
        if app.due("formula",6):
            if app.due("workshop_migration",30):
                evolution.adopt(app.j,app.src)
            todo=app.j.db.execute("""SELECT DISTINCT minutes FROM workshop
                      WHERE src=? AND state!='excluded'""",(app.src,)).fetchall()
            trains={}
            for (m,) in todo:
                rows=app._rows(a,minutes=m)
                if len(rows)>=900:
                    trains[m]=split_rows(rows)[0]
            job=evolution.next_job(app.j,app.src,{m:v[-1][0] for m,v in trains.items()})
            if job:
                m=job["minutes"]
                k=costs(dict(a,profile=app.frames.profiles[m]),app.observed)
                self.submit("formula",trains[m],evolution.examine,job,trains[m],k)
                return True
        return False

    def step(self,app):
        if self.src!=app.src:
            self.cancel()
            self.src=app.src
        a=app.account
        demo=app.d["enabled"]
        # While trading is enabled only the isolated formula workshop may run.
        # Any open position, signal, primary job or reconciliation takes priority.
        free=not demo or (app.live and not app.d.get("settling") and not app.d.get("gap")
                and not app.runtime_blockers and not app.active and not app.adaptation.worker_active()
                and not app.confirm.pending and not app.pending and not app.bot.signal and not app.reviews_ai.current
                and not app.reviews_ai.ticket and app.guard and app.guard.get("flat") and not app.guard.get("foreign")
                and not app.guard.get("pending") and not app.guard.get("owned") and not app.guard.get("orders")
                and app.guard.get("lock")=="ok" and a and a.get("fresh") and not a.get("foreign")
                and (not self.future or self.kind=="formula"))
        safe=(free and a and a.get("connected") and not app.read_error and not app.control.broken
              and not app.d["pending"] and not app.d["exposure"] and not app.d["locks"]
              and not a["positions"] and not a["orders"] and app.settings["research"]
              and not app.info.get("conflicts") and app.available_space and
              a.get("equity",0)>0 and research.resource_plan(app.machine)[0]=="normal")
        if not safe:
            self.cancel()
        self.finish(app)
        if not safe or self.future or not app.due("desk",3):
            return
        if demo:
            if app.info.get("bars",0)>=900:
                self.formula(app,a)
            return
        folder=app.reference.path
        if folder and app.due("reference",10 if app.reference.status.get("loaded") else 30):
            # Enough space even for five full hours plus SQLite and WAL overhead.
            reserve=200*1024**2
            if (app.j.archive.usage()+reserve+RESERVE<QUOTA and
                shutil.disk_usage(app.home).free>reserve+RESERVE):
                self.submit("reference",folder,reference.ingest,app.home,folder,now()*1000)
                return
            app.reference.status=dict(error="Tạm dừng nhập để bảo toàn dung lượng.")
        if app.info.get("bars",0)<900:
            return
        path=app.home/"market.sqlite"
        if app.due("ticks",90):
            profile=app.frames.profiles[1]
            rows=split_rows(app._rows(a,minutes=1))[0][-120:]
            last=app.j.db.execute("SELECT max(last) FROM tick_studies WHERE src=? AND profile=?",
                                  (app.src,digest(profile))).fetchone()[0]
            if not last or rows[0][0]*1000>last:
                k=costs(dict(a,profile=profile),app.observed)
                self.submit("ticks",None,micro.analyze,path,app.src,rows,k)
                return
        if (app.reference.usable() and app.reference.status.get("ticks") and
            app.due("cross",300)):
            rows=split_rows(app._rows(a,minutes=1))[0][-1200:]
            item=micro.summary(app.j,app.src,now(),app.frames.profiles[1])
            study=app.j.archive.load(item["ref"]) if item else None
            k=costs(dict(a,profile=app.frames.profiles[1]),app.observed)
            if study and (study["costs"]!=k or study["end"]>(rows[-1][0]+60)*1000):
                if study["costs"]["profile"]!=k["profile"] or study["end"]>(rows[-1][0]+60)*1000:
                    study=None
                else:
                    k=study["costs"]
            picks=research.ideas(app.j,app.src,rows[-1][0],minutes=1)
            self.submit("cross",folder,reference.compare,app.home,app.src,rows,k,study,app.offset,picks)
            return
        if app.due("reaction",10):
            first=max((app.info.get("tick_first") or 0)//1000,app.info.get("first") or 0)
            item=economy.pending(app.j,app.src,first,app.info.get("last"),app.offset,app.settings["web"])
            if item:
                t=item["server"]
                rows=[r for r in app.market.slice(a,123,before=t+3660) if r[0]>=t-3720]
                self.submit("reaction",None,micro.study_event,path,app.src,rows,item)
                return
        if self.formula(app,a):
            return
        if now()>=getattr(self,"past_due",0) and app.due("past_study",24):
            cutoff=split_rows(app._rows(a,minutes=1))[0][-120][0]
            k=costs(dict(a,profile=app.frames.profiles[1]),app.observed)
            self.submit("past",None,micro.scan_history,app.home,app.src,cutoff,k)
            return
        status=app.reference.status
        if (app.reference.usable() and status.get("ticks")
              and status["hours"]-status["empty"]>status["walk"]["processed"] and app.due("legacy_reference",8)):
            cutoff=split_rows(app._rows(a,minutes=1))[0][-1][0]+60-app.offset
            k=costs(dict(a,profile=app.frames.profiles[1]),app.observed)
            self.submit("history",folder,reference.walk,app.home,cutoff,k)
