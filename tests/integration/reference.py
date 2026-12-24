"""Independent Decimal evaluation directly from the source quotes, by prefix."""
import json,subprocess,math
from decimal import Decimal as D,getcontext
from pathlib import Path
getcontext().prec=40
raw=json.loads(Path('tests/fixtures/gold.json').read_text())
def avg(a):return sum(a,D(0))/len(a)
def wma(a):return avg([2*(i+1)*v for i,v in enumerate(a)])/(len(a)+1)
def weighted(a,p,wilder=False):
    # Evaluate the geometric series, not the recursive JS implementation.
    decay=D(p-1)/D(p if wilder else p+1)
    factor=D(1)
    total=D(0)
    for x in reversed(a[p:]):
        total+=factor*x
        factor*=decay
    return factor*avg(a[:p])+(1-decay)*total

def reference(rows,n):
    H,L,C=zip(*rows)
    a=C[-n:]
    ma=avg(a)
    ema=weighted(C,n)
    std=(avg([x*x for x in a])-ma**2).sqrt()
    h=max(H[-n:])
    l=min(L[-n:])
    atr=weighted([max(H[i],C[i-1])-min(L[i],C[i-1]) for i in range(1,len(rows))],n,True)
    delta=[b-a for a,b in zip(C,C[1:])]
    absolute=weighted(list(map(abs,delta)),n,True)
    rsi=50*(1+weighted(delta,n,True)/absolute) if absolute else D(50)
    tp=[avg(row) for row in rows[-n:]]
    mad=avg([abs(x-avg(tp)) for x in tp])
    cci=(tp[-1]-avg(tp))/(D('.015')*mad)
    k=[100*(C[i-1]-min(L[i-n:i]))/(max(H[i-n:i])-min(L[i-n:i])) for i in range(len(C)-2,len(C)+1)]
    hull=wma([2*wma(C[i-n//2:i])-wma(C[i-n:i]) for i in range(len(C)-round(math.sqrt(n))+1,len(C)+1)])
    macd=[weighted(C[:i],12)-weighted(C[:i],26) for i in range(26,len(C)+1)]
    signal=weighted(macd,n)
    return dict(SMA=[ma],EMA=[ema],WMA=[wma(a)],HMA=[hull],BB=[ma,ma+2*std,ma-2*std],
        KC=[ema,ema+2*atr,ema-2*atr],DC=[h,l],RSI=[rsi],ATR=[atr],STD=[std],
        CCI=[cci],MOM=[C[-1]-C[-1-n]],ROC=[100*(C[-1]-C[-1-n])/C[-1-n]],
        MACD=[macd[-1],signal,macd[-1]-signal],STOCH=[k[-1],avg(k)],**{'W%R':[100*(C[-1]-h)/(h-l)]})
def additional(rows,buy,sell,n):
    # Synthetic side volumes for formula tests only. Never assign them to a quote feed.
    H,L,C=zip(*rows)
    ema=lambda a:[weighted(a[:i],n) for i in range(n,len(a)+1)]
    first=ema(C)
    second=ema(first)
    third=ema(second)
    delta=[b-a for a,b in zip(C,C[1:])]
    vol=[a+b for a,b in zip(buy,sell)]
    v=sum(vol[-n:])
    tp=list(map(avg,rows))
    rising=sum(tp[i]*vol[i] for i in range(len(C)-n,len(C)) if tp[i]>tp[i-1])
    falling=sum(tp[i]*vol[i] for i in range(len(C)-n,len(C)) if tp[i]<tp[i-1])
    weighted_price=sum(a*b for a,b in zip(C[-n:],vol[-n:]))
    close_flow=sum(w*((c-l)-(h-c))/(h-l) for (h,l,c),w in zip(rows[-n:],vol[-n:]) if h!=l)
    return dict(DEMA=[2*first[-1]-second[-1]],TEMA=[3*(first[-1]-second[-1])+third[-1]],
        TRIX=[100*(third[-1]-third[-2])/third[-2]],CMO=[100*sum(delta[-n:])/sum(map(abs,delta[-n:]))],
        VWMA=[weighted_price/v],DELTA=[sum(buy[-n:])-sum(sell[-n:])],CVD=[sum(buy)-sum(sell)],
        OBV=[sum(w if d>0 else -w if d<0 else 0 for w,d in zip(vol[1:],delta))],
        CMF=[close_flow/v],MFI=[100*rising/(rising+falling)])

js="""
import ts from 'typescript'
import {readFileSync} from 'node:fs'
import vm from 'node:vm'
const ctx=vm.createContext({})
vm.runInContext(ts.transpile(readFileSync('apps/desktop/src/indicators.ts','utf8'),{target:ts.ScriptTarget.ES2021}),ctx)
const tests=JSON.parse(readFileSync(0,'utf8'))
console.log(JSON.stringify(tests.map(({rows,period,keys})=>Object.fromEntries(keys.map(k=>[k,ctx.calc({k,n:period},rows).map(a=>a.at(-1))])))))
"""
want=[]
tests=[]
for basis in ['mid','bid','ask']:
    groups={}
    for _,event,known,bid,ask in raw['rows']:
        assert event<=known<=300000
        groups.setdefault(event//1000,[]).append((event,{'bid':D(bid),'ask':D(ask),'mid':(D(bid)+D(ask))/2}[basis]))
    candles=[]
    for t in range(300):
        prices=[x for _,x in sorted(groups[t])]
        candles.append([max(prices),min(prices),prices[-1]])
    for pos in (60,150,300):
        for period in (9,14,20):
            target=reference(candles[:pos],period)
            buy=[D((17*i+5)%41)/1000 for i in range(pos)]
            sell=[D((7*i+3)%23)/1000 for i in range(pos)]
            target.update(additional(candles[:pos],buy,sell,period))
            want.append(target)
            tests.append(dict(rows=[dict(h=float(h),l=float(l),c=float(c),buy=float(a),sell=float(b)) for (h,l,c),a,b in zip(candles[:pos],buy,sell)],period=period,keys=list(target)))
actual=json.loads(subprocess.check_output(['node','--input-type=module','-e',js],input=json.dumps(tests).encode()))
assert len(actual)==len(want)==27
errors={}
for i,(a,b) in enumerate(zip(actual,want)):
    assert a.keys()==b.keys() and len(a)==26
    for key,values in b.items():
        assert len(values)==len(a[key])
        for x,y in zip(a[key],values):
            err=abs(D(str(x))-y)
            assert err<D('1e-8'),(i,key,x,y,err)
            errors.setdefault(key,[]).append(err)
for k,values in errors.items():print(f'{k:6} {len(values):3d} values | max abs error {max(values):.3E}')
print('Matched',sum(map(len,errors.values())),'values, synthetic side volumes for formula tests only, 3 bases x 3 horizons x 3 periods')
