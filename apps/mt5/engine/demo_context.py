"""Compact evidence for one learning signal. Never supplies market instructions or raw prices."""
from math import isfinite
from statistics import fmean, pstdev
from . import frames, replay
from .safeio import digest

# Relative distances for the same volatility. A high-volatility M1 may still need
# a larger stop than a quiet M5. Broker geometry and user overrides take priority.
SCALE={1:.75,5:.875,15:1.,30:1.125,60:1.25}


def execution(original):
    policy=dict(original)
    profile=frames.normalize(policy["profile"])
    scale=SCALE[profile["minutes"]]
    if profile["stop"] is None:
        policy["stop"]=round(original["stop"]*scale,6)
    if profile["rr"] is None:
        policy["take"]=round(original["take"]*scale,6)
    policy["id"]=digest({k:v for k,v in policy.items() if k!="id"})[:20]
    return policy


def indicators(rows):
    """MACD(12,26,9 SMA), Bollinger position in sigma, slope, volume and ATR ratios."""
    if len(rows)<120:
        return None
    rows=rows[-180:]
    atr=rows[-1][9]
    if not isfinite(atr) or atr<=0:
        return None
    fast=slow=rows[0][4]
    macd=[]
    for row in rows:
        fast+=2*(row[4]-fast)/13
        slow+=2*(row[4]-slow)/27
        macd.append(fast-slow)
    close=[r[4] for r in rows[-20:]]
    sigma=pstdev(close)
    activity=fmean(r[5] for r in rows[-21:-1])
    mean_atr=fmean(r[9] for r in rows[-21:-1])
    data=dict(macd_atr=macd[-1]/atr,macd_hist_atr=(macd[-1]-fmean(macd[-9:]))/atr,
              band_z=(close[-1]-fmean(close))/sigma if sigma else None,
              ema_slope_atr=(rows[-1][8]-rows[-4][8])/atr,
              tick_activity=rows[-1][5]/activity if activity else None,
              atr_ratio=atr/mean_atr if mean_atr>0 else None)
    if any(v is not None and not isfinite(v) for v in data.values()):
        return None
    return {key:round(max(-1000,min(1000,value)),4) if value is not None else None for key,value in data.items()}


def side_stats(result,side):
    legs=[v["B"] for v in result["orders"] if v["side"]==side]
    values=[r["r"] for r in legs if r["status"]=="closed"]
    if not all(type(v) in (int,float) and isfinite(v) and abs(v)<=1000 for v in values):
        raise ValueError("Không thể xác nhận tỷ lệ của mẫu học.")
    return dict(n=len(values),unknown=len(legs)-len(values),wins=sum(v>0 for v in values),
                mean_r=round(fmean(values),4) if values else None)


def reproduce(j,lesson,policy):
    """Only replay the internal partition using archived fees, never present prices or the holdout."""
    x=j.archive.load(lesson["training"])["exploration"]
    v=x["preview"]
    original=lesson["policy"]
    if not (v["policy"]==original and x["data"]==v["sample"]==lesson["sample"]
            and policy in (original,execution(original)) and frames.matches(policy,x["costs"])):
        raise ValueError("Bài học hoặc cấu hình khác hồ sơ gốc.")
    rows=j.archive.load(v["sample"])
    internal=rows[v["training"]+replay.STANDARDS["embargo"]:]
    if not internal or internal[0][0]<=original["trained"] or internal[-1][0]!=lesson["through"]:
        raise ValueError("Không xác nhận được ranh giới mẫu học.")
    expected=next(r for r in x["results"] if r["id"]==original["id"] and r["novel"])
    baseline=replay.simulate(original,internal,x["costs"],include=True)
    if not (expected["n"]==lesson["examples"] and
            all(baseline["B"][k]==expected[out] for k,out in (("trades","n"),("net","net"),
                    ("unknown","unknown"),("drawdown","drawdown"))) and
            round(replay.objective(baseline),5)==expected["objective"]):
        raise ValueError("Kết quả phát lại không khớp với mẫu học.")
    fitted=baseline if policy==original else replay.simulate(policy,internal,x["costs"],include=True)
    stressed=replay.simulate(policy,internal,x["costs"],include=True,
                             stress=replay.STANDARDS["stress_multiple"],delay=1)
    return {str(side):dict(total=int(expected["n"]),same_side=side_stats(baseline,side),
                    adjusted=side_stats(fitted,side),stressed=side_stats(stressed,side),
                    cost_multiple=replay.STANDARDS["stress_multiple"],delay_bars=1,
                    simulated=True,independent=False) for side in (-1,1)}


def rank(side,score,policy,ind,spread_atr,body=0):
    """Priority for a single review, never a new direction. No profit forecast."""
    power=min(3,abs(score)/policy["threshold"])
    alignment=sum((ind[k] or 0)*side>0 for k in ("macd_atr","macd_hist_atr","ema_slope_atr"))
    if side*body<0:
        # Counter-candle setups seek an extreme and a turn, not a fully aligned trend.
        alignment=sum(((ind.get("band_z") or 0)*side<=-1,
                       (ind.get("macd_hist_atr") or 0)*side>0,
                       (ind.get("ema_slope_atr") or 0)*side>0))
    return round(power*(1+alignment/18)/(1+max(0,spread_atr)),6)
