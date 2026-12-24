"""Causal numeric primitives. Time i means the close of bar i, never the next quote.

All incomplete windows are seeded on the left. Training and review exclude warmup.
Volume is quote activity at this broker. High/low channels exclude the current bar.
"""
import math
from statistics import fmean
from collections import deque

AVERAGES=("sma","ema","smma","lwma","dema","tema","hma","kama","zlema","alma","vidya")


def ratio(a,b,neutral=0.):
    return a/b if abs(b)>1e-10 else neutral


def lag(x,n=1):
    return [x[0]]*min(n,len(x))+x[:-n]


def delta(x,n=1):
    return [a-b for a,b in zip(x,lag(x,n))]


def running(x,n):
    out=[]
    total=0.
    for i,v in enumerate(x):
        total+=v
        if i>=n:
            total-=x[i-n]
        out.append(total)
    return out


def smooth(x,alpha):
    value=x[0]
    out=[]
    for v in x:
        value+=alpha*(v-value)
        out.append(value)
    return out


def efficiency(x,n):
    return [min(1.,abs(ratio(a,b))) for a,b in zip(delta(x,n),running(list(map(abs,delta(x))),n))]


def ma(kind,x,n):
    if kind not in AVERAGES or not x or type(n) is not int or not 1<=n<=200:
        raise ValueError("Chu kỳ MA từ 1 đến 200.")
    if n==1:
        return x[:]
    if kind=="sma":
        return [v/min(i+1,n) for i,v in enumerate(running(x,n))]
    if kind=="smma":
        return smooth(x,1/n)
    if kind=="lwma":
        weighted=total=0.
        out=[]
        for i,v in enumerate(x):
            size=min(i+1,n)
            if i>=n:
                weighted-=total
                total-=x[i-n]
            total+=v
            weighted+=size*v
            out.append(2*weighted/(size*(size+1)))
        return out
    if kind=="hma":
        mid=[2*a-b for a,b in zip(ma("lwma",x,n//2),ma("lwma",x,n))]
        return ma("lwma",mid,max(1,round(math.sqrt(n))))
    if kind=="alma":
        weights=[math.exp(-.5*((i-.85*(n-1))/(n/6))**2) for i in range(n)]
        normal=[math.fsum(weights[-j:]) for j in range(1,n+1)]
        return [math.fsum(a*b for a,b in zip(weights[-min(n,i+1):],x[max(0,i-n+1):i+1]))
                /normal[min(n,i+1)-1] for i in range(len(x))]
    if kind in ("vidya","kama"):
        out=[]
        value=x[0]
        for v,er in zip(x,efficiency(x,n)):
            alpha=(er*(2/3-2/31)+2/31)**2 if kind=="kama" else 2*er/(n+1)
            value+=alpha*(v-value)
            out.append(value)
        return out
    alpha=2/(n+1)
    if kind=="zlema":
        return smooth([2*a-b for a,b in zip(x,lag(x,(n-1)//2))],alpha)
    one=smooth(x,alpha)
    if kind=="ema":
        return one
    two=smooth(one,alpha)
    if kind=="dema":
        return [2*a-b for a,b in zip(one,two)]
    return [3*(a-b)+c for a,b,c in zip(one,two,smooth(two,alpha))]


def extremes(x,n,upper=True):
    q=deque()
    out=[]
    for i,v in enumerate(x):
        if q and q[0]<=i-n:
            q.popleft()
        while q and (v>=x[q[-1]] if upper else v<=x[q[-1]]):
            q.pop()
        q.append(i)
        out.append(x[q[0]])
    return out


def diff(x,y):
    return [a-b for a,b in zip(x,y)]


def relative(x,y,k=1.,neutral=0.):
    return [k*ratio(a,b,neutral) for a,b in zip(x,y)]


def mid(x,y):
    return [(a+b)/2 for a,b in zip(x,y)]


def oscillator(gain,loss):
    return [100*ratio(a,a+b,.5) for a,b in zip(gain,loss)]


def catalog(rows):
    if not rows:
        return {}
    o,h,l,c,v,spread=([r[i] for r in rows] for i in range(1,7))
    median=mid(h,l)
    typ=[(a+b+d)/3 for a,b,d in zip(h,l,c)]
    ch=delta(c)
    tr=[max(x,p)-min(y,p) for x,y,p in zip(h,l,lag(c))]
    atr=ma("sma",tr,14)
    rng=diff(h,l)
    body=diff(c,o)
    base=dict(median=median,typical=typ,weighted=mid(median,c),tr=tr,atr14=atr,
              candle_body=body,upper_wick=[a-max(b,d) for a,b,d in zip(h,o,c)],
              lower_wick=[min(a,b)-d for a,b,d in zip(o,c,l)],gap=diff(o,lag(c)),
              body_ratio=relative(body,rng),tick_ratio=relative(v,lag(ma("sma",v,20))),
              spread_ratio=relative(spread,lag(ma("sma",spread,20))),
              atr_ratio=relative(atr,lag(ma("sma",atr,20))),efficiency=efficiency(c,10))
    for k in AVERAGES:
        base[k+"20"]=ma(k,c,20)
    ema=base["ema20"]
    macd=diff(ma("ema",c,12),ma("ema",c,26))
    signal=ma("sma",macd,9)
    hist=diff(macd,signal)
    dev=diff(c,base["sma20"])
    sigma=[math.sqrt(fmean((p-avg)**2 for p in c[max(0,i-19):i+1])) for i,avg in enumerate(base["sma20"])]
    base.update(macd_line=macd,macd_signal=signal,macd_hist=hist,macd_atr=relative(macd,atr),
        macd_hist_atr=relative(hist,atr),ema_slope_atr=relative(delta(ema,3),atr),
        band_z=relative(dev,sigma),sigma20=sigma,band_width=relative(sigma,base["sma20"],4),
        band_pct=[.5+.25*ratio(a,b) for a,b in zip(dev,sigma)],
        keltner_z=relative(diff(c,ema),atr),momentum=delta(c,12),roc=relative(delta(c,12),lag(c,12),100))
    high14=extremes(h,14)
    low14=extremes(l,14,False)
    stoch=relative(diff(c,low14),diff(high14,low14),100,.5)
    upper=lag(extremes(h,20))
    lower=lag(extremes(l,20,False))
    up,down=delta(h),[-z for z in delta(l)]
    wilder=lambda x:smooth(x,1/14)
    smooth_tr=wilder(tr)
    pos=relative(wilder([max(a,0) if a>b else 0 for a,b in zip(up,down)]),smooth_tr,100)
    neg=relative(wilder([max(b,0) if b>a else 0 for a,b in zip(up,down)]),smooth_tr,100)
    tmean=ma("sma",typ,20)
    mad=[fmean(abs(z-avg) for z in typ[max(0,i-19):i+1]) for i,avg in enumerate(tmean)]
    base.update(wilder_rsi=oscillator(wilder([max(a,0) for a in ch]),wilder([max(-a,0) for a in ch])),
         stochastic=stoch,stoch_d=ma("sma",stoch,3),williams=[s-100 for s in stoch],
         cci=relative(diff(typ,tmean),mad,1/.015),plus_di=pos,minus_di=neg,
         adx=wilder([100*ratio(abs(a-b),a+b) for a,b in zip(pos,neg)]),
         donchian_high=upper,donchian_low=lower,
         channel_pos=relative(diff(c,lower),diff(upper,lower),1,.5),
         tenkan=mid(extremes(h,9),extremes(l,9,False)),
         kijun=mid(extremes(h,26),extremes(l,26,False)))
    mf=[q*t for q,t in zip(v,typ)]
    tdiff=delta(typ)
    money=[ratio((a-b)-(d-a),d-b)*q for a,b,d,q in zip(c,l,h,v)]
    triple=ma("ema",ma("ema",ma("ema",c,15),15),15)
    base.update(
        obv=running([q*((m>0)-(m<0)) for q,m in zip(v,ch)],len(c)),
        mfi=oscillator(running([q if m>0 else 0 for q,m in zip(mf,tdiff)],14),
                       running([q if m<0 else 0 for q,m in zip(mf,tdiff)],14)),
        ad_line=running(money,len(c)),cmf=relative(running(money,20),running(v,20)),
        force=ma("ema",[a*b for a,b in zip(v,ch)],13),trix=relative(delta(triple),lag(triple),100),
        awesome=diff(ma("sma",median,5),ma("sma",median,34)),
        bull_power=diff(h,ma("ema",c,13)),bear_power=diff(l,ma("ema",c,13)),
        inside=[float(x<u and y>d) for x,y,u,d in zip(h,l,lag(h),lag(l))],
        engulf=[float(a*b<0 and max(t,z)>=max(u,w) and min(t,z)<=min(u,w))
                for a,b,t,z,u,w in zip(body,lag(body),o,c,lag(o),lag(c))],
        doji=[float(abs(a)<=b*.1) for a,b in zip(body,rng)])
    # Entropy of the recent sign process. Flat bars are their own class.
    counts=[running([float((m>0)-(m<0)==direction) for m in ch],20) for direction in (-1,0,1)]
    base["entropy"]=[-sum(p*math.log2(p) for p in (n/min(i+1,20) for n in ns) if p)
                     for i,ns in enumerate(zip(*counts))]
    return base


def regime(rows,news=False):
    """Tags, not probabilities. Uses only the latest closed window."""
    if len(rows)<60 or rows[-1][9]<=0:
        return dict(state="unknown",strength=0.)
    r=rows[-60:]
    c=[a[4] for a in r]
    atr=r[-1][9]
    spread=fmean(a[6] for a in r[-21:-1])
    vol=ratio(atr,fmean(a[9] for a in r[-21:-1]),1.)
    move=c[-1]-c[-11]
    er=ratio(abs(move),sum(abs(c[i]-c[i-1]) for i in range(-10,0)))
    high=max(a[2] for a in r[-21:-1])
    low=min(a[3] for a in r[-21:-1])
    bar=r[-1]
    if news:
        state="news"
    elif bar[6]>max(1,2.5*spread):
        state="spread"
    elif bar[2]-bar[3]>3*atr or vol>1.8:
        state="shock"
    elif (bar[2]>high and c[-1]<high or bar[3]<low and c[-1]>low):
        state="fake"
    elif vol<.65:
        state="squeeze"
    elif c[-1]>high or c[-1]<low:
        state="break"
    elif er>.5 and abs(move)>=2*atr:
        state="up" if move>0 else "down"
    elif abs(c[-11]-c[-21])>=3*atr and er<.35:
        state="fading"
    elif vol>1.25:
        state="expanding"
    elif high-low<3*atr:
        state="quiet"
    elif high-low>8*atr:
        state="wide"
    elif er<.2:
        state="noise"
    else:
        state="range"
    return dict(state=state,strength=round(er,4),vol=round(min(100,vol),4))
