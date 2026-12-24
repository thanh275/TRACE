"""Independent evaluation. All money in USD, prices from MT5. No execution dependencies."""
from math import ceil, floor, isfinite, sqrt
from statistics import fmean, pstdev
from .learning import split_rows, scores, population, ENGINE_VERSION, GAP
from .safeio import digest
from . import hypothesis, quotes, frames, exit_lab
from .safety import choose_volume, valid_caps

# Locked engineering screens, independent of the three limits reserved for owner approval.
STANDARDS=dict(version=10,protection="adaptive-grid-first-quote-v2",drawdown="floating-bar-bound-v2",prediction_min=hypothesis.MIN_PAIRS,quotes="MT5-verified-bars-packed-v3",quote_limit=quotes.maximum(),warmup=120,horizon=8,delivery_seconds=3,embargo=GAP,minimum_test_trades=24,
               forward_trades=60,forward_days=5,stress_multiple=2,confidence_z=1.96,
               monitor=20,minimum_recent=18,decline_r=-3,scope="XAUUSD-MT5-closed",execution="next-open",news="no-news-features")


def before_rollover(stamp,seconds=60):
    return stamp%86400+STANDARDS["horizon"]*seconds+STANDARDS["delivery_seconds"]<86400


def costs(a, observed=None):
    """Explicit estimates, never silently treat a missing fee or missing swap as zero."""
    spread=max(a["ask"]-a["bid"],a["point"])
    unit=a["tick_value"]/a["tick_size"]
    rate=(observed or {}).get("roundtrip_per_lot")
    measured=rate is not None and isfinite(rate) and rate>=0 and bool(observed.get("receipts"))
    # Reserve one full current spread for unknown non-spread costs in each round trip.
    fee=rate if measured else spread*unit
    return dict(**({"profile":frames.normalize(a["profile"])} if a.get("profile") else {}),capital=a.get("equity"),point=a["point"],tick=a["tick_size"],unit=unit,lot=a["minimum"],spread=spread,
                step=a["step"],max_lot=a["maximum"],stops=max(a["stops"],a.get("freeze",0))*a["point"],
                slip=max(a["tick_size"],.15*spread),fee=fee,measured=measured,
                basis="Đã đối chiếu chi phí khứ hồi" if measured else
                      "Ước tính phí khứ hồi bằng một spread hiện tại, trượt mỗi chiều ít nhất một bước giá.",
                swap="Không chủ động giữ qua ngày. Khoảng thiếu hoặc qua ngày được đánh dấu.")


def protection(side,entry,spread,atr,policy,k,slip):
    """Use the same price grid and distance from the closing quote in both simulations."""
    tick=k["tick"]
    prefs=policy.get("profile",{})
    distance=max((prefs.get("stop") or policy["stop"])*atr,k["stops"]+spread+tick+2*slip)
    sl=round(round((entry-side*distance)/tick)*tick,8)
    tp=round(round((entry+side*max(policy["take"]*atr,k["stops"]+tick))/tick)*tick,8)
    if prefs.get("rr"):
        planned=entry+side*max(abs(entry-sl)*prefs["rr"],k["stops"]+tick)
        tp=round(side*ceil(side*planned/tick-1e-10)*tick,8)
    return sl,tp


def record_extreme(marks,value):
    """Keep the running high and its following minimum, coalescing monotone rises."""
    high,low=marks[-1]
    if value>high:
        if len(marks)>1 and high==low:
            marks[-1]=[value,value]
        else:
            marks.append([value,value])
    elif value<low:
        marks[-1][1]=value


def barrier(side,px,sl,tp):
    if side*(px-sl)<=0:
        return "sl"
    if side*(px-tp)>=0:
        return "tp"
    return ""


def decide_exit(side,bar,sl,tp,spread,ticks=(),complete=False,stress=1.,observe=None):
    """Return the first *observable* exit. One OHLC range cannot order two crossings."""
    if ticks and complete:
        # A verified ask path can disagree with a fixed spread added to the Bid candle.
        for _,_,bid,ask,_ in ticks:
            value=bid if side>0 else bid+(ask-bid)*stress
            if side*(value-sl)<=0:
                return "sl",value
            if side*(value-tp)>=0:
                return "tp",tp
            if observe is not None:
                observe(value)
        return "",None
    op,hi,lo=bar[1:4]
    if side<0:
        op+=spread
        hi+=spread
        lo+=spread
    if side*(op-sl)<=0:
        return "sl",op
    if side*(op-tp)>=0:
        return "tp",tp
    hit_sl=lo<=sl if side>0 else hi>=sl
    hit_tp=hi>=tp if side>0 else lo<=tp
    if hit_sl and hit_tp:
        return "unclear",None
    if hit_sl:
        return "sl",sl
    if hit_tp:
        return "tp",tp
    return "",None


def summarize(trades,basis):
    net=draw=fee=max_fraction=0.
    worst=None
    bankrupt=False
    peak=basis
    wins=losses=missing=estimated_minutes=0
    ratios=[]
    for t in trades:
        if t["status"]!="closed":
            missing+=1
            continue
        p=t["pnl"]
        estimated_minutes+=t.get("estimated_minutes",0)
        # The sequence of highs and following lows also preserves a drawdown from
        # an earlier trade. The net result only enters settled capital once.
        start=basis+net
        for high,low in t.get("marks",((p,p),)):
            peak=max(peak,start+high)
            trough=start+low
            draw=max(draw,peak-trough)
            max_fraction=max(max_fraction,(peak-trough)/max(peak,1e-9))
            bankrupt=bankrupt or trough<=0
        net+=p
        fee+=t["cost"]
        worst=p if worst is None else min(worst,p)
        ratios.append(t["r"])
        wins+=int(p>0)
        losses+=int(p<0)
    n=len(ratios)
    avg=fmean(ratios) if n else 0.
    floor_r=avg-STANDARDS["confidence_z"]*pstdev(ratios)/sqrt(n) if n>1 else None
    return dict(net=round(net,4),fees=round(fee,4),estimated_minutes=estimated_minutes,drawdown=round(draw,4),drawdown_pct=round(100*max_fraction,4),
                worst=round(worst,4) if worst is not None else None,wins=wins,losses=losses,trades=n,unknown=missing,bankrupt=bankrupt,
                mean_r=round(avg,5),lower_r=round(floor_r,5) if floor_r is not None else None)


def active_exit(side,entry,stop,tp,prev,score,threshold,tick,stops,spread):
    """Common B rule. Never widen a stop. Inputs belong to the preceding closed bar."""
    if side*score < -threshold:
        return "reverse",stop
    if side*(prev[4]-entry)>prev[9]:
        target=prev[4]-side*max(1.25*prev[9],stops+spread)
        target=round(round(target/tick)*tick,8)
        if side*(target-stop)>0 and side*(tp-target)>0:
            return "tighten",target
    return "",stop


def adjust_at_open(side,px,entry,stop,tp,prev,score,threshold,k,spread,rule=None,age=0):
    """The opening price first tests server-side protection, then the previous closed signal."""
    reason=barrier(side,px,stop,tp)
    if reason:
        return reason,stop
    if rule is None:
        action,target=active_exit(side,entry,stop,tp,prev,score,threshold,k["tick"],k["stops"],spread)
    else:
        action,target=exit_lab.adjust(rule,age,side,entry,stop,tp,prev,score,k["tick"],k["stops"]+spread)
    if action=="tighten" and min(side*(px-target),side*(tp-px))<=k["stops"]+1e-10:
        # A stopped-out or frozen amendment cannot replace a confirmed SL.
        return "",stop
    return action,target


def ratchet(side,price,entry,sl,tp,base_sl,base_tp,k,spread):
    """Advance in price steps on the closing quote. Only a tighter SL permits any TP change."""
    tick=k["tick"]
    risk=abs(entry-base_sl)
    reward=abs(base_tp-entry)
    if min(risk,reward,tick)<=0 or barrier(side,price,sl,tp):
        return sl,tp
    gain=side*(price-entry)
    clearance=k["stops"]+tick
    if min(side*(tp-price),side*(price-sl))<=clearance:
        return sl,tp
    steps=floor((gain+1e-10)/(.25*risk))
    if -.75*risk<gain<=-.4*risk:
        lock=-.75*risk
        take=min(.65*reward,side*(tp-entry))
    elif steps>=3:
        lock=steps*.25*risk-max(.65*risk,spread+clearance)
        take=min(reward+.75*risk,reward+lock*.45) if lock>0 else side*(tp-entry)
    else:
        return sl,tp
    target=round(side*floor((entry*side+lock)/tick+1e-9)*tick,8)
    goal=round(side*ceil((entry*side+take)/tick-1e-9)*tick,8)
    if ((target-sl)*side<max(.12*risk,tick)-1e-8 or (price-target)*side<=k["stops"]+1e-10
        or (goal-price)*side<=k["stops"]+1e-10 or (goal-entry)*side<=0 or
        ((goal-tp)*side>0 and (target-entry)*side<=0) or min(target,goal)<=0):
        return sl,tp
    return target,goal


def changes_valid(item,side,k):
    sl=item["original_sl"]
    tp=item.get("original_tp",item["tp"])
    initial=tp
    previous=-1
    for row in item.get("adjustments",[]):
        if len(row) not in (2,3) or row[0]<previous or (row[1]-sl)*side<=0:
            return False
        previous=row[0]
        goal=row[2] if len(row)==3 else tp
        if (min(row[1],goal)<=0 or (goal-row[1])*side<=0 or (goal-item["entry"])*side<=0 or
            ((goal-tp)*side>0 and (row[1]-item["entry"])*side<=0) or
            (goal-initial)*side>.75*abs(item["entry"]-item["original_sl"])+k["tick"]+1e-7 or
            any(abs(v/k["tick"]-round(v/k["tick"]))>1e-6 for v in (row[1],goal))):
            return False
        sl,tp=row[1],goal
    return sl==item.get("last_sl",item.get("sl")) and tp==item["tp"]


def _exit(rows,idx,side,entry,sl,tp,plan,signals,policy,k,stress,tick_map=None):
    stop=sl
    slip=k["slip"]*stress
    fee=k["fee"]*k["lot"]*stress
    risk=(abs(entry-sl)+slip)*k["unit"]*k["lot"]+fee
    initial=rows[idx][0]
    width=frames.span(policy)
    out=dict(entry=entry,opened=initial,original_sl=sl,original_tp=tp,tp=tp,exit=None,reason="horizon",status="closed",
             pnl=None,risk=risk,r=0,cost=round(fee+2*slip*k["unit"]*k["lot"],5),adjustments=[])
    out["verified_minutes"]=0
    marks=out["marks"]=[[0.,0.]]
    def observe(mark):
        pnl=(mark-side*slip-entry)*side*k["unit"]*k["lot"]-fee
        record_extreme(marks,round(pnl,5))
    last=idx+STANDARDS["horizon"]-1
    exit_price=None
    for j in range(idx,last+1):
        b=rows[j]
        if b[0]-initial!=(j-idx)*width or b[0]//86400!=initial//86400:
            out.update(status="unknown",reason="gap_or_swap")
            break
        path=(tick_map or {}).get(b[0])
        if path:
            out["verified_minutes"]+=1
        spread=((path[0][3]-path[0][2]) if path else (b[6]*k["point"] or k["spread"]))*stress
        first=b[1]+(spread if side<0 else 0)
        adaptive=plan=="B" and k.get("profile",{}).get("adaptive") is True
        if plan=="B" and j>idx and k.get("profile",{}).get("adaptive") is not False:
            action,target=adjust_at_open(side,first,entry,stop,tp,rows[j-1],signals[j-1],
                                         policy["threshold"],k,spread,policy.get("management"),j-idx)
            if action in ("reverse","sl","tp","time"):
                exit_price=tp if action=="tp" else first
                out["reason"]=action
                break
            if action=="tighten":
                stop=target
                step=[path[0][0]/1000 if path else b[0],stop]
                next_tp=exit_lab.goal(policy.get("management"),side,first,entry,sl,out["original_tp"],tp,stop,k)
                if next_tp!=tp:
                    tp=next_tp
                    step.append(tp)
                out["adjustments"].append(step)
        if adaptive and path:
            reason,price="",None
            for n,(ms,_,bid,ask,_) in enumerate(path):
                quote=bid if side>0 else bid+(ask-bid)*stress
                reason=barrier(side,quote,stop,tp)
                if reason:
                    price=tp if reason=="tp" else quote
                    break
                observe(quote)
                if j==idx and n==0:
                    continue
                next_sl,next_tp=ratchet(side,quote,entry,stop,tp,sl,out["original_tp"],k,(ask-bid)*stress)
                if next_sl!=stop:
                    stop,tp=next_sl,next_tp
                    out["adjustments"].append([ms/1000,stop,tp])
        else:
            reason,price=decide_exit(side,b,stop,tp,spread,path,bool(path),stress,observe)
        if not path and reason!="unclear" and not barrier(side,first,stop,tp):
            # OHLC cannot order intrabar extremes. Bound peak-to-trough on the adverse
            # ordering under the stated spread, without inferring which barrier filled.
            shift=spread if side<0 else 0
            observe(min(tp,b[2]) if side>0 else max(tp,b[3]+shift))
            observe(max(stop,b[3]) if side>0 else min(stop,b[2]+shift))
        if reason:
            out["reason"]=reason
            if price is None:
                out["status"]="unknown"
            else:
                exit_price=price
            break
        if j==last:
            if path:
                spread=(path[-1][3]-path[-1][2])*stress
            exit_price=b[4]+(spread if side<0 else 0)
    out.update(closed=rows[j][0],last_sl=stop,tp=tp,estimated_minutes=j-idx+1-out["verified_minutes"])
    if exit_price is not None:
        observe(exit_price)
        out["exit"]=exit_price-side*slip
        pnl=(out["exit"]-entry)*side*k["unit"]*k["lot"]-fee
        out.update(pnl=round(pnl,5),r=round(pnl/risk,6))
    return out


def capital_for(k,basis=None):
    # A historical replay uses its frozen equity, never the account seen at replay time.
    value=k.get("capital") if basis is None else basis
    if type(value) not in (int,float) or not isfinite(value) or value<=0:
        raise ValueError("Chờ MT5 xác nhận vốn thực dương để mô phỏng.")
    return value


def simulate(policy,rows,k,*,include=False,stress=1.,delay=0,basis=None,tick_map=None,_fixed_scores=None):
    basis=capital_for(k,basis)
    width=frames.span(policy)
    sig=scores(policy,rows) if _fixed_scores is None else _fixed_scores
    orders=[]
    dropped=0
    history={"A":[],"B":[]}
    idx=STANDARDS["warmup"]
    capital=[basis,basis]
    while idx+1+delay+STANDARDS["horizon"]<=len(rows) and min(capital)>0:
        i=idx+1+delay
        side=int(sig[idx]>=policy["threshold"])-int(sig[idx]<=-policy["threshold"])
        if side==0 or rows[i][0]-rows[idx][0]!=(1+delay)*width or not before_rollover(rows[i][0],width):
            dropped+=1
            idx+=1
            continue
        row=rows[i]
        path=(tick_map or {}).get(row[0])
        spread=((path[0][3]-path[0][2]) if path else (row[6]*k["point"] or k["spread"]))*stress
        entry=row[1]+(spread if side>0 else 0)+side*k["slip"]*stress
        atr=rows[idx][9]
        sl,tp=protection(side,entry,spread,atr,policy,k,k["slip"]*stress)
        limits=(policy.get("profile") or {}).get("limits")
        loss=((abs(entry-sl)+k["slip"]*stress)*k["unit"]+k["fee"]*stress)*k["lot"]
        if (limits and loss>limits["position"]) or ("capital" in k and loss>=min(capital)):
            dropped+=1
            idx+=1
            continue
        record={"signal":rows[idx][0],"score":round(sig[idx],6),"side":side,"lot":k["lot"],
                "strategy":policy["id"],"spread":round(spread,8),"modelled":True,"entry_quoted":bool(path)}
        for book_no,book in enumerate(("A","B")):
            result=_exit(rows,i,side,entry,sl,tp,book,sig,policy,k,stress,tick_map)
            history[book].append(result)
            record[book]=result
            if result["pnl"] is not None:
                capital[book_no]+=result["pnl"]
        if include:
            orders.append(record)
        # No double use of capital. Entries are aligned and non-overlapping.
        idx=i+STANDARDS["horizon"]-1
    return dict(A=summarize(history["A"],basis),B=summarize(history["B"],basis),orders=orders,
                skipped=dropped,opportunities=dropped+len(history["A"]),basis=basis)


def objective(s):
    b=s["B"]
    if not b["trades"]:
        return -1e12
    return b["net"]-b["drawdown"]-b["unknown"]*max(.1,abs(b["worst"]))


def evaluate(rows,spec,invention,reserve,*,observed=None,baseline=None,tick_map=None,checks=()):
    """Select on validation, atomically retire the test window BEFORE observing outcomes."""
    sources=invention if isinstance(invention,(tuple,list)) else [invention]
    formulas=list(dict.fromkeys(s for s in sources if s))[:3]
    k=costs(spec,observed)
    if spec.get("adaptive_lab") is True and formulas:
        from . import council
        k["panel"]=council.VERSION
    return _evaluate(rows,k,formulas,reserve,capital_for(k,baseline),tick_map,checks)


def _evaluate(rows,k,formulas,reserve,baseline,tick_map,checks):
    train,val,hold=split_rows(rows)
    proof=quotes.describe(tick_map or {},val,hold)
    width=frames.span(k)
    if any(frames.seconds(r)!=width or (width>60 and r[0]%width) for r in rows):
        raise ValueError("Mẫu không khớp khung kiểm tra.")
    pool=population(train,formulas,k.get("profile"))
    if "panel" in k:
        from . import council
        if k["panel"]!=council.VERSION or not formulas:
            raise ValueError("Không nhận diện phiên bản kiểm chứng.")
        # Only the training prefix is visible. This lane has no consent for invented exits.
        fitted=council.train(train,formulas[0],k,exits_enabled=False)
        if fitted:
            pool.append(fitted[0])
    checks=list(checks)
    if not hypothesis.verify_plans(checks,[p["source"] for p in pool]):
        raise ValueError("Phép đo không thuộc đợt nghiên cứu này.")
    comparisons=[]
    for p in pool:
        s=simulate(p,val,k,basis=baseline,tick_map=tick_map)
        comparisons.append(dict(id=p["id"],name=p["style"],kind=p["kind"],formula=p["source"],
                                objective=round(objective(s),5),validation=s["B"]))
    winner=pool[max(range(len(pool)),key=lambda j:comparisons[j]["objective"])]
    split=dict(start=train[0][0],train_end=train[-1][0],validation_start=val[0][0],validation_end=val[-1][0],
               test_start=hold[0][0],end=hold[-1][0],n=len(rows))
    manifest=dict(protocol=dict(STANDARDS),split=split,data=digest(rows),quotes=proof,costs=k,basis=baseline,checks=checks,
                  formulas=formulas,candidate_ids=[p["id"] for p in pool],choice=winner["id"])
    summary=dict(**manifest,comparisons=comparisons,measurements=[],policy=winner,protocol_hash=digest(manifest),
                 independent=False,eligible_history=False,baseline={"flat":0},orders=[])
    if not reserve(hold[0][0],frames.end(split,winner),summary["protocol_hash"]):
        summary["reason"]="Giai đoạn đã ảnh hưởng lựa chọn. Chờ một đoạn mới để kiểm tra kín."
        return summary
    summary["measurements"]=hypothesis.measure_all(checks,hold)
    actual=simulate(winner,hold,k,include=True,basis=baseline,tick_map=tick_map)
    adverse=simulate(winner,hold,k,stress=STANDARDS["stress_multiple"],delay=1,basis=baseline,tick_map=tick_map)
    simple=simulate(pool[0],hold,k,basis=baseline,tick_map=tick_map)
    summary.update(independent=True,A=actual["A"],B=actual["B"],skipped=actual["skipped"],
                   orders=actual["orders"],stress=adverse["B"],baseline={"flat":0,"trend":simple["A"]})
    b=summary["B"]
    reasons=[]
    if not hypothesis.direct_forecast_ok(summary):
        reasons.append("dự báo gốc chưa đạt phép đo đã chốt")
    if b["trades"]<STANDARDS["minimum_test_trades"]:
        reasons.append("mẫu kiểm tra nhỏ")
    if b["unknown"] or summary["A"]["unknown"]:
        reasons.append("thiếu thứ tự thoát, swap hoặc giá")
    if b["net"]<=max(0,simple["A"]["net"]) or (b["lower_r"] or 0)<=0:
        reasons.append("chưa vượt đối chứng ổn định")
    if adverse["B"]["net"]<=0 or adverse["B"]["unknown"]:
        reasons.append("chưa đạt khi tăng chi phí và trễ một nến")
    if any(s["bankrupt"] or s["drawdown_pct"]>=30 for s in (actual["A"],b,adverse["B"])):
        reasons.append("chạm ngưỡng dừng khi thử")
    if k.get("profile",{}).get("adaptive") and (b["estimated_minutes"] or adverse["B"]["estimated_minutes"]):
        reasons.append("chưa đủ tick để chứng minh quá trình dời TP/SL")
    if not k["measured"]:
        reasons.append("chi phí chưa đối chiếu")
    summary.update(eligible_history=not reasons,reason=" · ".join(reasons) or "Đủ điều kiện theo dõi bằng hai sổ ảo.")
    return summary


def consistent(report):
    """Rebuild the precommitted protocol and model identity, including the winning index."""
    try:
        r=report
        p,s=r["policy"],r["split"]
        q=r["quotes"]
        if not frames.matches(p,r["costs"]) or ("profile" in p and frames.normalize(p["profile"])!=p["profile"]):
            return False
        limit=quotes.maximum() if quotes.block_keys(q) else quotes.MAX_QUOTES
        if not (0<=q["validation"]+q["test"]<=q["count"]<=limit and
                0<=q["validation"]<=int(.77*s["n"])-int(.55*s["n"])-GAP and
                0<=q["test"]<=s["n"]-int(.77*s["n"])-GAP and
                ((not q["count"] and q["ref"] is None) or (q["count"] and len(q["ref"])==64))):
            return False
        keys=("protocol","split","data","quotes","costs","basis","candidate_ids","choice","checks","formulas")
        pool=r["comparisons"]
        from . import council
        extended="panel" in r["costs"]
        panels=[v for v in pool if v["kind"]=="council"]
        if ((extended and (r["costs"]["panel"]!=council.VERSION or not r["formulas"]))
                or len(panels)>int(extended) or p.get("management") is not None
                or panels and (pool[-1]!=panels[0] or panels[0]["formula"]!=r["formulas"][0])):
            return False
        if (not isinstance(r["formulas"],list) or len(r["formulas"])>3 or
            not all(isinstance(v,str) and v for v in r["formulas"]) or
            not hypothesis.verify_plans(r["checks"],[v["formula"] for v in pool]) or
            len(r["measurements"])!=(len(r["checks"]) if r["independent"] else 0)):
            return False
        if not (r["protocol"]==STANDARDS and r["protocol_hash"]==digest({k:r[k] for k in keys}) and
                r["basis"]>0 and p["version"]==ENGINE_VERSION and
                r["choice"]==p["id"]==digest({k:v for k,v in p.items() if k!="id"})[:20] and
                p["trained"]==s["train_end"] and 900<=s["n"]<=6000 and
                s["start"]<s["train_end"]<s["validation_start"]<s["validation_end"]<s["test_start"]<s["end"] and
                min(s["validation_start"]-s["train_end"],s["test_start"]-s["validation_end"])>GAP*frames.span(p) and
                r["candidate_ids"]==[c["id"] for c in pool] and 4<=len(pool)<=13+len(panels) and
                len(r["candidate_ids"])==len(set(r["candidate_ids"])) and
                all(round(objective({"B":c["validation"]}),5)==c["objective"] for c in pool)):
            return False
        winner=max(pool,key=lambda c:c["objective"])
        return (winner["id"],winner["kind"],winner["formula"])==(p["id"],p["kind"],p["source"])
    except (TypeError,ValueError,KeyError,ArithmeticError,AttributeError):
        return False


def checked_history(report):
    """An eligible flag on its own never permits a candidate to advance."""
    try:
        r=report
        if (r.get("independent") is not True or r.get("eligible_history") is not True or
            not consistent(r) or not hypothesis.direct_forecast_ok(r)):
            return False
        a,b,stress,k=r["A"],r["B"],r["stress"],r["costs"]
        if k.get("profile",{}).get("adaptive") and (b["estimated_minutes"] or stress["estimated_minutes"]):
            return False
        if not (k["measured"] is True and k["fee"]>=0 and min(k["unit"],k["lot"],k["slip"],k["tick"])>0 and
                len(r["orders"])>=STANDARDS["minimum_test_trades"] and
                all(not v["bankrupt"] and not v["unknown"] and v["drawdown_pct"]<30 for v in (a,b,stress)) and
                b["net"]>max(0,r["baseline"]["trend"]["net"]) and (b["lower_r"] or 0)>0 and stress["net"]>0):
            return False
        width=frames.span(r["policy"])
        last=r["split"]["test_start"]+(STANDARDS["warmup"]-1)*width
        for order in r["orders"]:
            t=order["signal"]
            if not (last<t and before_rollover(t+width,width) and order["strategy"]==r["choice"] and order["lot"]==k["lot"] and
                    order["side"] in (-1,1) and all(order["A"][x]==order["B"][x] for x in
                    ("entry","original_sl","original_tp","risk","opened"))):
                return False
            last=t+(STANDARDS["horizon"]-1)*width
            for side in ("A","B"):
                item=order[side]
                pnl=(item["exit"]-item["entry"])*order["side"]*k["unit"]*k["lot"]-k["fee"]*k["lot"]
                risk=(abs(item["entry"]-item["original_sl"])+k["slip"])*k["unit"]*k["lot"]+k["fee"]*k["lot"]
                if not (changes_valid(item,order["side"],k) and item["status"]=="closed" and item["risk"]==risk>0 and valid_marks(item.get("marks"),item["pnl"]) and
                        item["verified_minutes"]+item["estimated_minutes"]==1+(item["closed"]-item["opened"])//width and
                        all(abs(v/k["tick"]-round(v/k["tick"]))<1e-6 for v in (item["original_sl"],item["last_sl"],item["tp"])) and
                        item["pnl"]==round(pnl,5) and item["r"]==round(pnl/risk,6) and
                        t+width==item["opened"]<=item["closed"]<=min(t+STANDARDS["horizon"]*width,r["split"]["end"])):
                    return False
        return all(summarize([o[key] for o in r["orders"]],r["basis"])==r[key] for key in ("A","B"))
    except (TypeError,ValueError,KeyError,ArithmeticError,AttributeError):
        return False


def reproduce(report,rows,tick_map):
    """Recreate a prospective candidate using only the sealed data and frozen assumptions.

    Rechecking the existing receipt cannot create an independent trial. No database,
    terminal, model or external reservation function is available on this path.
    """
    try:
        if not checked_history(report):
            return False
        split=report["split"]
        def same_window(start,end,stamp):
            return (start,end,stamp)==(split["test_start"],frames.end(split,report["policy"]),report["protocol_hash"])
        again=_evaluate(rows,report["costs"],report["formulas"],same_window,report["basis"],
                        tick_map,report["checks"])
        return digest(again)==digest(report)
    except (KeyError,TypeError,ValueError,ArithmeticError,IndexError):
        return False


def valid_marks(marks,pnl):
    try:
        if not marks or marks[0][0]!=0 or not isfinite(pnl):
            return False
        last=-1.
        for high,low in marks:
            if not (isfinite(high) and isfinite(low) and last<high and low<=high):
                return False
            last=high
        return low<=pnl<=high
    except (IndexError,ValueError,KeyError,TypeError,OverflowError):
        return False


def validate_evidence(report,forward=()):
    """Historical ranking alone cannot grant permission. All forward signals must be distinct."""
    try:
        if not checked_history(report) or len(forward)<STANDARDS["forward_trades"]:
            return False
        last=report["split"]["end"]
        days=set()
        vals=[]
        for t in forward:
            if not (t.get("complete") is True and t["strategy"]==report["choice"] and t["signal"]>last and
                    t["signal"]%frames.span(report["policy"])==0 and t["risk"]>0 and isfinite(t["risk"]) and
                    valid_marks(t.get("marks"),t["pnl"]) and
                    t["day"]==(t["signal"]+frames.span(report["policy"]))//86400):
                return False
            last=t["signal"]
            days.add(t["day"])
            vals.append(t["pnl"]/t["risk"])
        return len(days)>=STANDARDS["forward_days"] and \
            fmean(vals)>STANDARDS["confidence_z"]*pstdev(vals)/sqrt(len(vals)) and sum(vals[-20:])>0
    except (TypeError,ValueError,KeyError,ArithmeticError,AttributeError):
        return False


LIMIT_STRESS_R=.15


def replay_limits(k,forward,equity,caps):
    """Rescale a verified, chronological, single-position B book. No order side effects."""
    if not (valid_caps(caps) and isfinite(equity) and equity>max(caps.values())):
        raise ValueError("Giới hạn hoặc cơ sở vốn không hợp lệ.")
    per,total,daily=(caps[x] for x in ("position","total","daily"))
    capital=peak=day_base=equity
    drawdown=max_pct=0.
    filled=hits=overruns=blocked=0
    day=worst_day=minimum=worst_trade=None
    worst=maximum=0.
    stopped=day_lock=False
    for item in forward:
        if stopped:
            break
        if item["day"]!=day:
            day,day_base,day_lock=item["day"],capital,False
        if day_lock:
            blocked+=1
            continue
        room=min(per,total,daily-max(0.,day_base-capital),capital-.7*peak)
        risk=item["risk"]
        volume=choose_volume(room,k["lot"],k["step"],k["max_lot"],risk/k["lot"])
        if not volume:
            continue
        if not valid_marks(item.get("marks"),item["pnl"]):
            raise ValueError("Thiếu diễn biến vị thế trên sổ ảo.")
        filled+=1
        minimum=volume if minimum is None else min(minimum,volume)
        maximum=max(maximum,volume)
        scale=volume/k["lot"]
        extra=LIMIT_STRESS_R*risk
        # Include open P/L, fee and an adverse reserve from entry. The running peak is
        # observed before the following low, so a later high cannot worsen an earlier drop.
        for high,low in item["marks"]:
            peak=max(peak,capital+(high-extra)*scale)
            trough=capital+(low-extra)*scale
            drawdown=max(drawdown,peak-trough)
            max_pct=max(max_pct,100*(peak-trough)/peak)
            if worst_day is None or trough-day_base<worst:
                worst_day,worst=day*86400,trough-day_base
            if not day_lock and day_base-trough>=daily-.000001:
                day_lock=True
                hits+=1
            if round(100*trough)*10<=round(100*peak)*7:
                stopped=True
                break
        pnl=trough-capital if stopped else (item["pnl"]-extra)*scale
        capital+=pnl
        worst_trade=pnl if worst_trade is None else min(worst_trade,pnl)
        overruns+=int(pnl < -per-.000001)
    net=round(capital-equity,2)
    return dict(position=per,total=total,daily=daily,pct=round(100*per/equity,6),net=net,
                drawdown=round(drawdown,2),max_pct=round(max_pct,5),worst_day=round(worst,2),
                worst_day_start=worst_day,hits=hits,overruns=overruns,min_volume=minimum,max_volume=maximum,
                filled=filled,missed=len(forward)-filled,blocked_day=blocked,stopped=stopped,
                worst_trade=round(worst_trade,2) if worst_trade is not None else None,
                suitable=bool(filled and not stopped and net>0))


def limits_study(report,forward,equity):
    """A recommendation is withheld when all stressed alternatives fail."""
    if not validate_evidence(report,forward) or not isfinite(equity) or equity<=0:
        return None
    days={t["day"] for t in forward}
    lot_floor=max(t["risk"] for t in forward)
    k=report["costs"]
    options=[]
    for fraction in (.0005,.001,.002,.0035,.005):
        per=round(equity*fraction,2)
        if per<lot_floor:
            continue
        for daily in (2,3,4):
            # Only one open position is allowed, so the proposed total equals the position limit.
            caps=dict(position=per,total=per,daily=round(daily*per,2))
            if frames.cap_ok(k.get("profile"),caps):
                options.append(replay_limits(k,forward,equity,caps))
    limits=(k.get("profile") or {}).get("limits")
    if limits and max(limits.values())<equity and limits["position"]>=lot_floor and not any(
            all(o[key]==limits[key] for key in frames.KEYS) for o in options):
        options.append(replay_limits(k,forward,equity,limits))
    viable=[o for o in options if o["suitable"]]
    if not viable:
        return None
    best=max(viable,key=lambda o:o["net"]-2*o["drawdown"]+min(0,o["worst_day"]))
    study=dict(**best,options=options,equity=equity,days=len(days),observations=len(forward),
                start=forward[0]["signal"],end=forward[-1]["signal"],strategy=report["choice"],
                minimum=k["lot"],step=k["step"],fee=k["fee"],slip=k["slip"],lot_floor=round(lot_floor,4),
                approved=False,protocol=report["protocol_hash"],day="MT5",additional_stress_r=LIMIT_STRESS_R,
                risk_version=2,forward_hash=digest(forward))
    return dict(study,version=digest(study))
