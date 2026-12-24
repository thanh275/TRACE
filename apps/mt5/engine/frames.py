"""Closed MT5 timeframes. Broker time, never round a missing or forming minute into a complete bar."""
from itertools import groupby
from math import isfinite

MINUTES=(1,5,15,30,60)
KEYS=("position","total","daily")


def defaults():
    return dict(minutes=1,rr=None,stop=None,limits=None,adaptive=True)


def normalize(value):
    def numeric(v,lo,hi):
        return type(v) in (int,float) and lo<=v<=hi and isfinite(v) and round(v,2)==v
    if not isinstance(value,dict) or set(value)!=set(defaults()):
        raise ValueError("Cần đủ các mục cài đặt.")
    frame=value["minutes"]
    sl,rr,limits=value["stop"],value["rr"],value["limits"]
    if type(frame) is not int or frame not in MINUTES or type(value["adaptive"]) is not bool:
        raise ValueError("Khung thời gian hoặc chế độ quản lý không hợp lệ.")
    if (rr is not None and not numeric(rr,.1,20)) or (sl is not None and not numeric(sl,.5,6)):
        raise ValueError("RR từ 0,1 đến 20. Khoảng SL từ 0,5 đến 6 ATR. Tối đa hai số lẻ.")
    if limits is not None:
        if (not isinstance(limits,dict) or set(limits)!=set(KEYS) or
            not all(numeric(x,.01,float("inf")) for x in limits.values()) or
            limits["position"]>min(limits["total"],limits["daily"])):
            raise ValueError("Nhập đủ ba trần USD dương, tối đa hai số lẻ. Từng lệnh không vượt tổng và lỗ ngày.")
        limits={k:float(limits[k]) for k in KEYS}
    return dict(minutes=frame,rr=float(rr) if rr else None,stop=float(sl) if sl else None,
                limits=limits,adaptive=value["adaptive"])


def name(minutes):
    return "H1" if minutes==60 else "M"+str(minutes)


def series_key(src,minutes):
    """Separate test windows and selection state. Preserve the original M1 keys."""
    if type(minutes) is not int or minutes not in MINUTES:
        raise ValueError("Khung thời gian không hỗ trợ.")
    return src if minutes==1 else src+":"+name(minutes)


def seconds(row):
    if len(row)<=10:
        return 60
    if len(row)!=11 or type(row[10]) is not int or row[10] not in MINUTES[1:]:
        raise ValueError("Khung nến không hợp lệ.")
    return 60*row[10]


def span(item):
    profile=item.get("profile") or {}
    return profile.get("minutes",1)*60


def end(split,policy):
    return split["end"]+span(policy)-60


def prompt(spec,topic):
    p=spec.get("profile")
    if not p:
        return topic
    rr=str(p["rr"]) if p["rr"] else "theo biến động"
    sl=str(p["stop"])+" ATR" if p["stop"] else "theo chiến lược"
    mode="điều chỉnh SL/TP" if p["adaptive"] else "giữ SL/TP ban đầu"
    return f"Khung {name(p['minutes'])} trên nến đã đóng, RR {rr}, SL {sl}, {mode}. "+topic


def matches(policy,spec):
    return policy.get("profile")==spec.get("profile")


def cap_ok(profile,cap):
    limits=(profile or {}).get("limits")
    return not limits or all(cap[k]<=limits[k] for k in KEYS)


def compose(rows,minutes):
    if type(minutes) is not int or minutes not in MINUTES:
        raise ValueError("Khung thời gian không hỗ trợ.")
    if minutes==1:
        return rows
    size=minutes*60
    out=[]
    up=down=total=0.
    tr=[]
    for group,parts in groupby(rows,key=lambda r:r[0]//size):
        bars=list(parts)
        t=group*size
        if len(bars)!=minutes or any(b[0]!=t+60*i for i,b in enumerate(bars)):
            continue
        op=bars[0][1]
        hi=max(b[2] for b in bars)
        lo=min(b[3] for b in bars)
        close=bars[-1][4]
        volume=sum(b[5] for b in bars)
        if not out:
            ema=prev=close
        diff=close-prev
        ema+=(close-ema)*2/21
        up=(up*13+max(diff,0))/14
        down=(down*13+max(-diff,0))/14
        rsi=100*up/(up+down) if up+down else 50.
        tr.append(max(hi,prev)-min(lo,prev))
        total+=tr[-1]
        if len(tr)>14:
            total-=tr.pop(0)
        prev=close
        # Use the first observed spread for an opening quote fallback. Never average away OHLC extremes.
        out.append([t,op,hi,lo,close,volume,bars[0][6],rsi,ema,total/len(tr),minutes])
    return out


class Series:
    """Bound work to one rebuild per completed bucket or historical correction, per account."""
    def __init__(self,market):
        self.market=market
        self.cached={}

    def get(self,a,info,minutes,n=6000):
        if minutes==1:
            return self.market.slice(a,n)
        last=info.get("last") or 0
        if not last:
            return []
        until=(last+60)//(60*minutes)*(60*minutes)
        # A changed gap count or historical insertion also invalidates the cache.
        key=(a.get("source"),a.get("account"),a.get("symbol"),until,info.get("first"),
             info.get("gaps"),info.get("bars",0)-(last+60-until)//60)
        entry=self.cached.get(minutes)
        if not entry or key!=entry[0]:
            raw=self.market.slice(a,(6400*minutes),before=until)
            values=compose(raw,minutes)[-6000:]
            self.cached[minutes]=(key,values)
        return self.cached[minutes][1][-n:]
