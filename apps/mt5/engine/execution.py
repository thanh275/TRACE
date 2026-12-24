"""Price one already approved Demo idea. The shadow trade stays immutable."""
from bisect import bisect_right
from math import ceil, floor, isfinite

from .safety import insist
from .trade_review import entry_drift


def window(a,p,slip,ping_us,ticks):
    """Use recent same-side moves over one ping. Never raise adverse tolerance."""
    step=a["tick_size"]
    spread=a["ask"]-a["bid"]
    remaining=entry_drift(p)-max(abs(a[k]-p[k]) for k in ("bid","ask"))
    insist(remaining>=-1e-8 and 0<=spread and slip>0,"Báo giá ngoài phạm vi đã xét.")
    moves=[]
    if 0<ping_us<=1000000:
        horizon=ceil(ping_us/1000)
        index=3 if p["side"]==1 else 2
        times=[row[0] for row in ticks]
        for i,t in enumerate(times):
            j=bisect_right(times,t-horizon,0,i)-1
            if j>=0 and t-times[j]<=2*horizon and a["tick_ms"]-15000<=times[j]<=t<=a["tick_ms"]:
                change=abs(ticks[i][index]-ticks[j][index])
                if isfinite(change):
                    moves.append(change)
        if not times or a["tick_ms"]-times[-1]>1000:
            moves.clear()
    observed=sorted(moves)[ceil(.9*len(moves))-1] if len(moves)>=8 else None
    band=slip if observed is None else max(slip,min(p["atr"]/4,observed+spread/2))
    def grid(n):
        return round(max(0,floor(n/step+1e-7))*step,8)
    return dict(adverse=grid(min(slip,remaining)),favorable=grid(min(band,remaining)),
                spread=round(spread,8),ping_ms=ping_us/1000 if ping_us>0 else None,
                samples=len(moves),move90=observed)


def brackets(a,p):
    """Re-anchor original distances to the executable side, never loosen the stop."""
    side,leg=p["side"],p["A"]
    px=a["ask" if side==1 else "bid"]
    mark=a["bid" if side==1 else "ask"]
    step=a["tick_size"]
    risk=side*(leg["entry"]-leg["sl"])
    reward=side*(leg["tp"]-leg["entry"])
    insist(min(risk,reward,side*(mark-leg["sl"]),side*(leg["tp"]-mark),side*(leg["tp"]-px))>0,
           "Giá đã chạm hoặc vượt vùng bảo vệ ban đầu.")
    stop=max(side*leg["sl"],side*px-risk)
    target=max(side*leg["tp"],side*px+reward)
    return tuple(round(side*ceil(v/step-1e-7)*step,8) for v in (stop,target))
