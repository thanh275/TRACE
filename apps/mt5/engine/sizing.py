"""Trial14 only. AI chooses a share of remaining risk, never an unchecked wire volume."""
from decimal import Decimal, ROUND_FLOOR
from . import demo_learning
from .safety import amount, choose_volume, insist, risk_for

PROTOCOL="learn-size-v1"


def enabled(d,scope=None):
    proof=d.get("proof") or {}
    if not (demo_learning.active(d) and proof.get("frames") and proof.get("owner") is True
            and proof.get("accepted") and proof.get("protected") is True):
        return False
    if "auto_lot" in proof:
        return proof["auto_lot"] is True
    return bool(scope and scope==demo_learning.resume_scope(d))


def adjustment(facts):
    """Apply downside evidence once. Never promote simulated returns to a winning track record."""
    indicators=facts["indicators"]
    feedback=facts["feedback"]
    recent=feedback["last_r"]
    losses=0
    for r in recent:
        if r>=0:
            break
        losses+=1
    # Slowly remove the cold-start discount as comparable, reconciled trades accumulate.
    n=feedback["n"]
    weight=(n+4)/(n+12)
    factors={"experience":weight,"losses":1/(1+losses),
             "returns":1/(1+max(0,-(feedback["mean_r"] or 0)))}
    stress=facts["training"]["stressed"].get("mean_r")
    if stress is None or stress<0:
        factors["stress"]=.75
    activity=indicators.get("tick_activity")
    atr=indicators.get("atr_ratio")
    if not amount(activity) or activity<.5 or not amount(atr) or atr>1.5:
        factors["market"]=.75
    factor=1
    for v in factors.values():
        factor*=v
    return dict(samples=n,losses=losses,weight=round(factor,6))


def quote(a,entry,each,room,peak,allocation):
    """Independent from virtual books. Floor to the broker grid, including the margin boundary."""
    share=allocation.get("share")
    weight=allocation.get("weight")
    insist(type(share) is int and 1<=share<=100 and amount(weight) and weight<=1 and
           all(amount(v) for v in (entry,each,room,peak,a["minimum"],a["step"],a["maximum"],
                                   a["equity"],a["contract"],a["leverage"],a["free"])),
           "Thiếu dữ liệu tính lot hoặc tỷ lệ AI không hợp lệ.")
    # Spread the remaining drawdown headroom over 30 risk units. Existing USD limits always win.
    available=(a["equity"]-.70*peak)/30
    budget=min(room,available)*weight*share/100
    budget=float(Decimal(str(budget)).quantize(Decimal(".01"),rounding=ROUND_FLOOR))
    margin=entry*a["contract"]/a["leverage"]
    max_margin=choose_volume(a["free"],a["minimum"],a["step"],a["maximum"],margin)
    if max_margin*margin>=a["free"]:
        max_margin=round(max_margin-a["step"],8)
    volume=choose_volume(budget,a["minimum"],a["step"],max_margin,each)
    insist(max_margin>=a["minimum"],"Không đủ ký quỹ cho lô tối thiểu. Đứng ngoài.")
    insist(volume and volume*each<=budget+1e-8,
           f"Ngân sách AI {budget:.2f} USD ({share}%) chưa đủ cho {a['minimum']:g} lot ở giá mới "
           f"({each*a['minimum']:.3f} USD gồm dự phòng). Đứng ngoài.")
    return dict(allocation,budget=budget,volume=volume,per_lot=each)


def calculate(a,d,entry,sl,allocation):
    proof=d["proof"]
    caps=d["caps"]
    local=a["profile"]["limits"] or caps
    loss=max(0,d["day_base"]-a["equity"])
    room=min(min(c["position"],c["total"],c["daily"]-loss) for c in (caps,local))
    # Reserve both entry and exit slippage. The spread is in the executable side of the quote.
    each=risk_for(1,entry,sl,a["tick_value"]/a["tick_size"],2*proof["slippage"],proof["cost"])
    return quote(a,entry,each,room,d["peak"],allocation)


def minimum_share(a,d,p,adjusted,adverse=0):
    """Only send the model a normalized floor. Never send account, capital or raw prices."""
    from .safety import Denied
    entry=a["ask" if p["side"]>0 else "bid"]+p["side"]*adverse
    low,high=1,101
    while low<high:
        mid=(low+high)//2
        try:
            calculate(a,d,entry,p["A"]["sl"],dict(adjusted,share=mid))
            high=mid
        except Denied:
            low=mid+1
    return low if low<=100 else None
