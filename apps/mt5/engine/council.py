"""Offline factor discovery. Only the sealed numeric recipe can score live bars.

No agent-provided source is executed. The final voter is learned entirely inside
training and remains frozen during subsequent checks. Fold scores are diagnostics.
"""
import math
import random
import threading
from statistics import fmean
from . import frames, indicators as iq
from .safeio import digest

VERSION="panel/1"
FEATURES={
    "formula":"tanh(raw)",
    "trend":"ema_gap_atr",
    "revert":"-band_z",
    "breakout":"2*(channel_pos-0.5)",
    "momentum":"delta(close,3)/atr",
    "strength":"(plus_di-minus_di)*adx/500",
    "stoch":"(50-stochastic)/25",
    "flow":"cmf*4",
    "volume":"body_ratio*tick_ratio",
    "squeeze":"(channel_pos-0.5)*choose(atr_ratio<0.85,3,0)",
    "failed":"choose(high>donchian_high,choose(close<donchian_high,-1,0),choose(low<donchian_low,choose(close>donchian_low,1,0),0))",
    "structure":"(tenkan-kijun)/atr",
    "pullback":"sign(ema_slope_atr)*choose(abs(band_z)<1,1,0)",
    "wicks":"(lower_wick-upper_wick)/atr",
    "noise":"delta(close,5)*efficiency/atr",
    "pressure":"(mfi-50)/25",
    "reversal":"-body_ratio*range_atr",
    "slope":"ema_slope_atr",
    "histogram":"macd_hist_atr*5",
    "confluence":"(rsi-50)/25+cmf",
    "impulse":"(engulf+0.5)*body_ratio",
    "gap":"-gap/atr",
    "shock":"-body_ratio*choose(atr_ratio>1.2,2,0)",
}


def similarity(a,b):
    """Redundancy is unsigned: a negative copy is also a duplicate."""
    if len(a)!=len(b) or not a:
        raise ValueError("Hai dãy tín hiệu không cùng mẫu.")
    x,y=fmean(a),fmean(b)
    aa=sum((v-x)**2 for v in a)
    bb=sum((v-y)**2 for v in b)
    if min(aa,bb)<1e-12:
        return float(max(aa,bb)<1e-12)
    return min(1.,abs(sum((u-x)*(v-y) for u,v in zip(a,b)))/math.sqrt(aa*bb))


def vote(values,weights):
    mass=sum(weights)
    if mass<=0:
        return 0.
    value=sum(x*w for x,w in zip(values,weights))/mass
    # Near-cancelling signals can explicitly return WAIT.
    return max(-1.,min(1.,value)) if abs(value)>.08 else 0.


def proposals(seed):
    pool=dict(FEATURES)
    rng=random.Random(int(seed[:12],16))
    types=list(iq.AVERAGES)
    rng.shuffle(types)
    for i,kind in enumerate(types):
        price=rng.choice(("close","median","open","typical","weighted"))
        fast=rng.choice((5,8,9,12,13,16,21))
        slow=rng.choice((26,34,40,50,55,65))
        other=rng.choice((kind,"ema","sma"))
        one=f"{kind}({price},{fast})"
        two=f"{other}({price},{slow})"
        anchor=f"ema({price},89)"
        pool[f"ma_{i}"]=((f"({price}-{one})/atr",f"({one}-{two})/atr",
                         f"({one}-{two}+0.5*({two}-{anchor}))/atr")[i%3])
    return pool


def compute(rows,source,recipes):
    from .learning import formula
    # One catalogue per batch. A submitted formula never supplies a named column.
    data=iq.catalog(rows)
    data["raw"]=formula(source,rows,columns=data)
    return {name:[math.tanh(x) for x in formula(expr,rows,columns=data)] for name,expr in recipes.items()}


def states(rows):
    return [iq.regime(rows[max(0,i-59):i+1])["state"] for i in range(len(rows))]


def outcomes(rows,k):
    from .learning import label
    points=[]
    for i in range(120,len(rows)-4,4):
        y=label(rows,i)
        atr=rows[i][9]
        if y is None or atr<=0 or rows[i][0]//86400!=rows[i+4][0]//86400:
            continue
        spread=rows[i+1][6]*k["point"] or k["spread"]
        cost=(spread+2*k["slip"]+k["fee"]/k["unit"])/atr
        points.append((i,y,cost))
    return points


def utility(score,y,fee):
    # Bounded direction quality, in ATR. This screen does not claim fill performance.
    return score*y-abs(score)*fee


def fit_member(values,labels,states,recent):
    if recent:
        labels=labels[-max(16,len(labels)//2):]
    returns=[utility(values[i],y,fee) for i,y,fee in labels]
    avg=fmean(returns) if returns else 0.
    sd=math.sqrt(fmean([(v-avg)**2 for v in returns])) if returns else 1.
    global_edge=avg-.5*sd/math.sqrt(max(1,len(returns)))
    grouped={}
    for (i,_,_),v in zip(labels,returns):
        grouped.setdefault(states[i],[]).append(v)
    # Shrink sparse regime estimates toward the pooled estimate.
    return global_edge,{s:round(max(.2,min(2.,1+2*sum(x-avg for x in a)/(len(a)+12))),5)
                        for s,a in grouped.items() if len(a)>=3}


def weights(members,state):
    return [m["weight"]*m["by_state"].get(state,1.) for m in members.values()]


def blend(members,cols,state,i):
    return vote([cols[key][i] for key in members],weights(members,state))


def assemble(cols,labels,tags,recent):
    scored={k:fit_member(a,labels,tags,recent) for k,a in cols.items()}
    chosen={}
    samples={}
    for name in sorted(scored,key=lambda k:(-scored[k][0],k)):
        edge,group=scored[name]
        x=[cols[name][i] for i,_,_ in labels]
        if not x or max(map(abs,x))<1e-6:
            continue
        redundancy=max((similarity(x,y) for y in samples.values()),default=0.)
        if redundancy>=.86 or (edge<=0 and len(chosen)>=2):
            continue
        chosen[name]=dict(weight=round((1-redundancy)*max(.01,min(2,.1+edge)),6),by_state=group)
        samples[name]=x
        if len(chosen)>=7:
            break
    return chosen


def train(rows,source,k,cancelled=lambda:False,*,exits_enabled=True):
    from .learning import fit_policy
    if cancelled() or len(rows)<320:
        return None
    labels=outcomes(rows,k)
    if len(labels)<32:
        return None
    tags=states(rows)
    recipes=proposals(digest([VERSION,source,rows[0][0],frames.span(k)]))
    cols=compute(rows,source,recipes)
    if cancelled():
        return None
    # Parent choice uses only an early prefix. Children combine two different
    # measurement families, with a gate learned before any forward fold.
    early=labels[:len(labels)//3]
    parents=assemble(cols,early,tags,False)
    for n,(a,b) in enumerate(zip(parents,list(parents)[1:])):
        expr=f"tanh({recipes[a]})+tanh({recipes[b]})"
        if len(expr)>500:
            continue
        key=f"cross_{n}"
        recipes[key]=expr
        cols[key]=[math.tanh(x+y) for x,y in zip(cols[a],cols[b])]
    folds=[]
    evidence={False:[],True:[]}
    for i in range(2,5):
        if cancelled():
            return None
        hold=labels[len(labels)*i//5:len(labels)*(i+1)//5]
        train=[x for x in labels if x[0]+4<hold[0][0]]
        if not train:
            continue
        for recent in (False,True):
            members=assemble(cols,train,tags,recent)
            score=fmean(utility(blend(members,cols,tags[t],t),y,fee) for t,y,fee in hold)
            evidence[recent].append(score)
        folds.append(dict(fit_end=rows[train[-1][0]+4][0],check_start=rows[hold[0][0]][0],
                    check_end=rows[hold[-1][0]+4][0],full=round(evidence[False][-1],6),
                    recent=round(evidence[True][-1],6)))
    recent=sum(evidence[True])>sum(evidence[False])
    members=assemble(cols,labels,tags,recent)
    if len(members)<2:
        return None
    def quality(part):
        return fmean(utility(blend(part,cols,tags[t],t),y,fee) for t,y,fee in labels)
    all_score=quality(members)
    without={key:round(all_score-quality({k:v for k,v in members.items() if k!=key}),6) for key in members}
    for name,v in members.items():
        v["expr"]=recipes[name]
    p=fit_policy("factor",rows,source,profile=k.get("profile"),style="Hội đồng theo trạng thái")
    p.update(kind="council",members=dict(sorted(members.items())),recipe=VERSION)
    p["id"]=digest({k:v for k,v in p.items() if k!="id"})[:20]
    exits=None
    if exits_enabled and k.get("profile",{}).get("adaptive"):
        from . import exit_lab
        exits=exit_lab.discover(p,rows,k,cancelled)
        if not exits:
            return None
        p=exit_lab.bind(p,exits["selected"])
    # Count generated variants by construction, without counting derived crosses twice.
    sizes=[1+i%3 for i,_ in enumerate(iq.AVERAGES)]
    search=dict(no_ma=len(FEATURES)-1,single=sizes.count(1),pair=sizes.count(2),multi=sizes.count(3))
    return p,dict(scope="training",exits=exits,windows=folds,without=without,tried=len(cols),recent=recent,
                choice="recent" if recent else "full",catalog=len(iq.catalog(rows[-120:])),averages=len(iq.AVERAGES),
                search=search,recipes={k:v["expr"] for k,v in members.items()},
                members=list(members),chosen=p["id"],sample=digest(rows),screen=round(all_score,6))


def verified(p,rows,k,record):
    if not record or p.get("recipe")!=VERSION or record.get("chosen")!=p.get("id"):
        return False
    return _verify(digest([p,record,k,rows]),p,rows,k,record)


# Cache success using only the complete immutable input fingerprint, never a UI flag.
def _verify(key,p,rows,k,record):
    if key in _verified:
        return True
    result=train(rows,p["source"],k)
    if result and result==(p,record):
        if len(_verified)>64:
            _verified.clear()
        _verified.add(key)
        return True
    return False


_verified=set()
_memo=threading.local()


def series(p,rows,detail=False):
    members=p["members"]
    if p["recipe"]!=VERSION or not 2<=len(members)<=7:
        raise ValueError("Không nhận diện được hội đồng.")
    # The execution loop, comparison book and UI can ask for the same 800 bars.
    # Isolate workers, fingerprint the entire sample, and expose only fresh outputs.
    recent=getattr(_memo,"recent",None)
    if recent is None:
        recent=_memo.recent={}
    key=digest([VERSION,p,list(members),rows]) if len(rows)<=800 else None
    item=recent.get(key)
    if item is None:
        cols=compute(rows,p["source"],{name:v["expr"] for name,v in members.items()})
        item=dict(cols=cols)
        if key:
            if len(recent)>=6:
                recent.pop(next(iter(recent)))
            recent[key]=item
    cols=item["cols"]
    if detail:
        context=iq.regime(rows)
        w=weights(members,context["state"])
        opinions=[dict(method=key,vote=round(cols[key][-1],5),weight=round(x/sum(w),4))
                  for key,x in zip(members,w)]
        return dict(regime=context,opinions=opinions,score=round(blend(members,cols,context["state"],-1),6))
    if "scores" not in item:
        item["scores"]=tuple(blend(members,cols,s,i) for i,s in enumerate(states(rows)))
    return list(item["scores"])


def inspect(p,rows):
    return series(p,rows,True)
