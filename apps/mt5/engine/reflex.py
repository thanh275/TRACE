"""Causal four-quote forecasts. The online model is evidence only, never an order source."""
import math
import time

HORIZON=4
GAP=10000
KEY="tick-learner:1:"


def fresh():
    return dict(cursor=None,weights=[0.]*7,queue=[],seen=0,scored=0,hit=0,ties=0,
                gaps=0,loss=0.,base_loss=0.,recent=.25,slow=.25,forecast=.5,
                momentum=0.,trend=0.,speed=0.,movement=0.,spread=0.,noise=0.,mid=None,run=0)


def clip(v):
    return max(-1.,min(1.,v))


def step(s,row,tick):
    t,k,bid,ask,_=row
    mid=(bid+ask)*.5
    width=max(0.,ask-bid)
    dt=t-s["cursor"][0] if s["cursor"] else 0
    if dt>GAP:
        s.update(queue=[],mid=None,run=0,momentum=0.,trend=0.,speed=0.,movement=0.,spread=0.,noise=0.)
        s["gaps"]+=1
    q=s["queue"]
    w=s["weights"]
    # Score the frozen forecast before learning, including flat outcomes. Ignore long horizons.
    if len(q)==HORIZON:
        at,prev,features,prob=q.pop(0)
        if t-at<=GAP:
            y=1. if mid>prev else 0. if mid<prev else .5
            error=y-prob
            s["hit"]+=int((prob-.5)*(y-.5)>0)
            s["ties"]+=int(y==.5)
            s["scored"]+=1
            s["loss"]+=error*error
            s["base_loss"]+=(y-.5)**2
            s["recent"]+=.02*(error*error-s["recent"])
            s["slow"]+=.001*(error*error-s["slow"])
            for i,f in enumerate(features):
                w[i]=max(-3.,min(3.,.9995*w[i]+.025*error*f))
    diff=mid-s["mid"] if s["mid"] is not None else 0.
    if s["run"]==0:
        s["movement"]=tick
        s["noise"]=tick
        s["spread"]=max(tick,width)
        s["speed"]=250.
    s["mid"]=mid
    s["run"]+=1
    for name,value,alpha in (("momentum",diff,.3),("trend",diff,.07),("movement",abs(diff),.25),
                             ("noise",abs(diff),.025),("spread",width,.04),("speed",dt,.06)):
        s[name]+=alpha*(value-s[name])
    scale=max(tick,s["noise"])
    x=[1.,clip(diff/(2*scale)),clip(s["momentum"]/scale),clip(s["trend"]/scale),
       clip(width/max(tick,s["spread"])-1),clip(1-dt/max(1,s["speed"])),clip(s["movement"]/scale-1)]
    p=1/(1+math.exp(-sum(a*b for a,b in zip(x,w))))
    q.append((t,mid,x,p))
    s.update(cursor=[t,k],forecast=p,seen=s["seen"]+1)


class Stream:
    def __init__(self):
        self.src=None
        self.s=None
        self.pending=False
        self.saved=0.
        self.snapshot=dict(fresh=False,seen=0)

    def flush(self,j):
        if self.src and self.s and self.pending:
            j.put(KEY+self.src,self.s)
            self.pending=False
            self.saved=time.monotonic()

    def advance(self,app,a,batch=512):
        if self.src!=app.src:
            self.flush(app.j)
            self.src=app.src
            self.s=app.j.get(KEY+self.src) or fresh()
            self.snapshot=dict(fresh=False,seen=0)
        s=self.s
        if (not app.settings["research"] or app.info.get("conflicts") or not self.src or
                not a.get("connected") or not a.get("tick_ms") or app.control.broken):
            self.snapshot=dict(self.snapshot,fresh=False)
            return self.snapshot
        until=a["tick_ms"]
        # On first use warm up only the preceding minute. Later read all committed ticks
        # after the watermark. Historical backfills never displace a live forecast.
        t,k=s["cursor"] or [until-60000,-1]
        data=app.market.db.execute("""SELECT t,k,bid,ask,flags FROM ticks
            WHERE src=? AND (t,k)>(?,?) AND t<=? ORDER BY t,k LIMIT ?""",
            (self.src,t,k,until,batch+1)).fetchall()
        tick=max(1e-9,a.get("tick_size") or a.get("point") or .001)
        for row in data[:batch]:
            step(s,row,tick)
        if data:
            self.pending=True
            if time.monotonic()-self.saved>=15:
                self.flush(app.j)
        n=s["scored"]
        lag=until-s["cursor"][0] if s["cursor"] else None
        regime=("shock" if s["movement"]>max(tick,s["noise"])*1.8 else
                "trend" if abs(s["trend"])>.35*max(tick,s["noise"]) else "range")
        self.snapshot=dict(cursor=s["cursor"],horizon=HORIZON,seen=s["seen"],gaps=s["gaps"],scored=n,
            forecast=round(s["forecast"],5),hit=s["hit"],ties=s["ties"],regime=regime,
            brier=round(s["loss"]/n,5) if n else None,baseline=round(s["base_loss"]/n,5) if n else None,
            drift=n>=250 and s["recent"]-s["slow"]>.055,lag=lag,backlog=len(data)>batch,
            momentum=round(clip(s["momentum"]/max(tick,s["noise"])),4),
            fresh=bool(a.get("fresh") and len(data)<=batch and lag==0))
        # A direction is only a hint if that very forecast series beats a neutral forecast.
        self.snapshot["supported"]=bool(n>=64 and s["run"]>=16 and not self.snapshot["drift"] and
            self.snapshot["brier"]<self.snapshot["baseline"])
        return self.snapshot

    def view(self,a):
        v=self.snapshot
        return dict(v,fresh=bool(v["fresh"] and a and a.get("fresh") and a.get("connected") and
                a.get("tick_ms")==v["cursor"][0] and a.get("source",self.src)==self.src))

    def facts(self,a):
        v=self.view(a)
        if v["fresh"] and self.s["run"]>=16 and v["scored"]>=32:
            direction=dict(p_up=v["forecast"]) if v.get("supported") else {}
            return dict(**direction,quotes=v["horizon"],state=v["regime"],shift=v["drift"],
                        impulse=v["momentum"],n=v["scored"],brier=v["brier"],neutral=v["baseline"])
