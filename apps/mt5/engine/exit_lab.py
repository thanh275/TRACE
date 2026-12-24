"""Bounded grammar for management experiments, no execution authority."""
import math
import random
from .safeio import digest

FIELDS={"arm","trail","protect","bars","reverse"}


def valid(r):
    return (isinstance(r,dict) and set(r) in (FIELDS,FIELDS|{"goal"}) and type(r["protect"]) is bool and
            type(r["bars"]) is int and 2<=r["bars"]<=8 and
            all(type(r[k]) in (int,float) and math.isfinite(r[k]) for k in ("arm","trail","reverse"))
            and type(r.get("goal",0)) in (int,float) and -.5<=r.get("goal",0)<=.75
            and .2<=r["arm"]<=3 and .25<=r["trail"]<=3 and .2<=r["reverse"]<=1)


def allowed(policy,permissions):
    r=policy.get("management")
    return r is None or (valid(r) and policy.get("profile",{}).get("adaptive") is True
            and permissions.get("exit") is True and permissions.get("adapt") is True)


def adjust(rule,age,side,entry,stop,tp,prev,score,tick,clearance):
    if not valid(rule):
        raise ValueError("Quy tắc quản lý chưa hợp lệ.")
    if age>=rule["bars"]:
        return "time",stop
    if side*score < -rule["reverse"]:
        return "reverse",stop
    if prev[9]<=0 or side*(prev[4]-entry)<rule["arm"]*prev[9]:
        return "",stop
    raw=side*prev[4]-max(rule["trail"]*prev[9],clearance)
    if rule["protect"]:
        raw=max(raw,side*entry)
    target=round(side*math.floor(raw/tick+1e-9)*tick,8)
    if target>0 and side*(target-stop)>0 and side*(tp-target)>0:
        return "tighten",target
    return "",stop


def goal(rule,side,price,entry,base_sl,base_tp,tp,stop,k):
    """Called only alongside a strictly tighter stop, at the next executable open."""
    if not valid(rule) or not rule.get("goal"):
        return tp
    risk=abs(entry-base_sl)
    tick=k["tick"]
    target=round(side*math.floor((side*base_tp+rule["goal"]*risk)/tick+1e-9)*tick,8)
    if (min(stop,target)<=0 or side*(target-price)<=k["stops"]+1e-10 or
            side*(target-entry)<=0 or side*(target-stop)<=0 or
            (side*(target-tp)>0 and side*(stop-entry)<=0) or
            side*(target-base_tp)>.75*risk+1e-8):
        return tp
    return target


def bind(p,rule):
    if rule is None:
        return p
    if not valid(rule):
        raise ValueError("Sai phạm vi quản lý.")
    out=dict(p,management=rule)
    out["id"]=digest({k:v for k,v in out.items() if k!="id"})[:20]
    return out


def discover(p,rows,k,cancelled=lambda:False):
    """Generate parameterized exits. Compare on identical entry clocks and fixed sizes."""
    from . import replay, learning
    rng=random.Random(int(p["dataset"][:12],16))
    rules=[None]
    for mode in range(5):
        rules.append(dict(arm=round(rng.uniform(.25,1.75),2),trail=round(rng.uniform(.45,2.1),2),
                          protect=bool(mode%2),bars=rng.randint(3,8),reverse=round(rng.uniform(.3,.95),2),
                          goal=(-.5,-.25,0.,.25,.5)[mode]))
    scores=learning.scores(p,rows)
    records=[]
    for rule in rules:
        if cancelled():
            return None
        trial=bind(p,rule)
        normal=replay.simulate(trial,rows,k,_fixed_scores=scores)
        stress=replay.simulate(trial,rows,k,stress=2.,delay=1,_fixed_scores=scores)
        b=normal["B"]
        records.append(dict(rule=rule,n=b["trades"],net=b["net"],draw=b["drawdown"],
                    unknown=b["unknown"]+stress["B"]["unknown"],base=round(replay.objective(normal),5),
                    adverse=round(replay.objective(stress),5)))
    base=records[0]
    choices=[r for r in records[1:] if r["n"]>=8 and not r["unknown"] and r["draw"]<=base["draw"]
             and r["base"]>max(0,base["base"]) and r["adverse"]>max(0,base["adverse"])]
    selected=max(choices,key=lambda r:min(r["base"],r["adverse"]),default=base)
    return dict(variants=records,selected=selected["rule"],scope="training")
