"""Independent XAUUSD paper books. No terminal, execution permit or order writer lives here."""
import time
from . import frames, research, demo_learning
from .replay import STANDARDS, costs
from .journal import now


class Timeframes:
    def __init__(self,j,src,primary):
        self.src=src
        self.selected=primary["minutes"]
        self.profiles={}
        self.entries={}
        self.cursor=j.get("round_robin:"+src,self.selected)
        self.last_job=None
        self.checked={}
        for minutes in frames.MINUTES:
            cfg=j.get(self.key(minutes),dict(frames.defaults(),minutes=minutes))
            self.profiles[minutes]=frames.normalize(cfg)
            if self.profiles[minutes]["minutes"]!=minutes:
                raise ValueError("Sai khung cài đặt đã lưu.")
        self.profiles[self.selected]=primary
        # A pre-upgrade holdout was shared by the entire account. Never reuse it
        # as an independent result merely because the new views are available.
        if src and j.get("frame_cutover:"+src) is None:
            end=j.db.execute("SELECT max(end) FROM windows WHERE src=?",(src,)).fetchone()[0]
            j.put("frame_cutover:"+src,max(end or 0,j.get("last_training:"+src,0)))
        self.cutover=j.get("frame_cutover:"+src,0)

    def key(self,minutes):
        return "frame_profile:"+frames.series_key(self.src,minutes)

    def save(self,j,profile):
        minutes=profile["minutes"]
        j.put(self.key(minutes),profile)
        self.profiles[minutes]=profile
        self.entries.pop(minutes,None)
        self.checked.pop(minutes,None)

    def order(self):
        periods=frames.MINUTES
        start=periods.index(self.cursor) if self.cursor in periods else 0
        return periods[start:]+periods[:start]

    def scheduled(self,j,minutes):
        self.cursor=frames.MINUTES[(frames.MINUTES.index(minutes)+1)%len(frames.MINUTES)]
        self.last_job=time.monotonic()
        j.put("round_robin:"+self.src,self.cursor)

    def pick(self,app,delay):
        """One model queue. Rotate over frames that have enough complete candles."""
        if self.last_job is not None and time.monotonic()-self.last_job<delay:
            return None
        for minutes in self.order():
            w=app._test_window(minutes)
            if w["size"]<900:
                continue
            if not w["ready"] and app.d["exposure"]:
                continue
            # Stop spending compute when an entire research interval is unchanged.
            key=(w["last_close"],w["ready"],self.profiles[minutes])
            if self.checked.get(minutes)==key:
                continue
            return minutes
        return None

    def submitted(self,app,minutes,window):
        self.checked[minutes]=(window["last_close"],window["ready"],self.profiles[minutes])
        self.scheduled(app.j,minutes)

    def refresh(self,app,allow_preview):
        """Keep even the four background selections tied to the exact frame and account."""
        a=app.account
        for minutes,profile in self.profiles.items():
            if minutes==app.profile["minutes"]:
                continue
            source=dict(a,profile=profile)
            watch=[]
            live,chosen,offer=research.select(app.j,source,watch=watch)
            if (not chosen and allow_preview and a["fresh"] and app.model["ready"]
                    and not app.j.archive.checking):
                chosen=research.preview(app.j,source)
            previous=self.entries.get(minutes,{})
            self.entries[minutes]=dict(chosen=chosen,live=live,offer=offer,watch=watch,
                                       last=previous.get("last"),event=previous.get("event"))

    def observe(self,app,material,allow_preview):
        """Evaluate closed bars using the same precommitted rules. Always paper-only."""
        a=app.account
        if (not app.settings["research"] or app.next_scan or not a["fresh"] or not app.info.get("last")
                or not app.model["ready"] or not app.available_space or app.control.broken
                or app.info.get("conflicts") or app.quality.get("state")!="ok" or app.d["locks"]):
            return
        news=material["titles"] if material else []
        for minutes,entry in tuple(self.entries.items()):
            chosen=entry["chosen"]
            if demo_learning.paper_only(app.d,minutes) or minutes==app.profile["minutes"] or minutes in app.frame_book.active or not chosen or ("preview" in chosen and not allow_preview):
                continue
            rows=app._rows(a,800,minutes)
            if not rows:
                continue
            signature=(rows[-1][0],chosen["id"],material and material["id"],tuple(c["id"] for c in entry["watch"]))
            if signature==entry["last"]:
                continue
            spec=dict(a,profile=self.profiles[minutes])
            k=costs(spec,app.observed)
            skip="Chưa kiểm chứng khi có tin." if material else None
            if material and not material["blocked"] and app.settings["web"] and chosen["report"]["eligible_history"]:
                app.event_trials.signal(spec,rows,chosen["policy"],chosen["id"],k,news=news,event=material)
            for c in entry["watch"]:
                if c["id"]!=chosen["id"]:
                    app.candidates.signal(spec,rows,c["policy"],c["id"],k,news=news,skip=skip)
            decision=app.forwards.signal(spec,rows,chosen["policy"],chosen["id"],k,news=news,skip=skip,
                                         event=material,preview=chosen.get("preview"))
            entry["last"]=signature
            if decision:
                app.report_due=True
                if decision.get("preview"):
                    chosen["n"]+=1
                    if chosen["n"]>=STANDARDS["monitor"]:
                        app.next_scan=True

    def views(self,app):
        output=[]
        for minutes,profile in self.profiles.items():
            main=minutes==app.profile["minutes"]
            e=self.entries.get(minutes,{})
            shadow=app.frame_book.active.get(minutes) or (app.shadow if main else e.get("chosen"))
            window,observation=app._progress(minutes,shadow)
            data=app.account or app.j.get("market_spec:"+app.src)
            bars=app._rows(data,1,minutes) if data and app.info.get("last") else []
            last=bars[-1] if bars else None
            insight=None
            if last and window["size"]>=21 and app.settings["research"] and not app.info.get("conflicts"):
                insight=dict(rsi=round(last[7],1),atr=round(last[9],3),
                             ema="trên" if last[4]>last[8] else "dưới" if last[4]<last[8] else "bằng")
            offer=app.offer if main else e.get("offer")
            preview=(dict(id=shadow["id"],n=shadow["n"],limit=STANDARDS["monitor"])
                     if shadow and "preview" in shadow else None)
            output.append(dict(minutes=minutes,paper_only=demo_learning.paper_only(app.d,minutes),profile=profile,test_window=window,observation=observation,
                               insight=insight,preview=preview,main=main,
                               proposed=bool(offer and not offer.get("decision") and offer["until"]>now()),
                               paper_strategy=shadow["policy"]["style"] if shadow else None,
                               busy=bool(app.active and app.active.get("minutes",1)==minutes and not app.cancel.is_set())))
        return output
