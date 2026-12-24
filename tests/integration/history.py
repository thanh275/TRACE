import json,tempfile,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from research.history_check import Scope,load_segment,compare

gold=Scope('Exness','quote','XAUUSD','ticks')
spot=Scope('Binance','spot','BTCUSDT','trade')
origin=1735689600123000
def row(scope,key,offset,unit='us'):
    r=dict(source=scope.source,symbol=scope.symbol,channel=scope.channel,product=scope.product,id=key,unit=unit,timestamp=(origin+offset)//(1000 if unit=='ms' else 1))
    if scope==gold:r.update(bid='100.05',ask='100.10')
    else:r.update(p='50000.12500000',q='0.00000001',m=False)
    return r
def reject(fn,*args):
    try:fn(*args)
    except (ValueError,UnicodeError):return
    raise AssertionError('Invalid sample accepted')
with tempfile.TemporaryDirectory() as d:
    def read(scope,rows,unit='us'):
        f=Path(d)/'synthetic.jsonl'
        f.write_text(''.join(json.dumps(r)+'\n' for r in rows))
        return load_segment(scope,unit,origin,origin+10000,f)
    a,b,c=(row(gold,'q'+str(j),j*1000) for j in range(3))
    left=read(gold,[a,b,b]);right=read(gold,[b,c])
    result=compare(left,right)
    assert result==compare(read(gold,[a,b,b]),read(gold,[b,c]))
    assert (result['common_ids'],result['duplicates'],result['unique'])==(1,1,3)
    assert result['volume'] is None and result['knowledge_time'] is None
    print('Synthetic gold shared ID and duplicate: 3 unique, no invented volume or knowledge time')
    for update in (dict(symbol='XAUUSDm'),dict(bid='105'),dict(ask='NaN'),dict(channel='trade'),dict(timestamp=origin+10000),dict(unit='ms'),dict(timestamp=origin//1000),dict(id=''),dict(ask='0'),dict(extra='invalid')):
        reject(read,gold,[a,dict(b,**update)])
    reject(read,Scope('Exness','quote','XAUUSDm','ticks'),[dict(a,symbol='XAUUSDm')])
    reject(compare,left,read(gold,[c]))
    reject(compare,left,read(gold,[dict(b,bid='99')]))
    reject(read,gold,[a,dict(a,ask='101')])
    reject(read,gold,[])
    x=row(spot,'t1',0,'ms');y=row(spot,'t1',0);z=dict(row(spot,'t2',372),m=True,q='0.00000002')
    l=read(spot,[x],'ms');r=read(spot,[y,z])
    t=compare(l,r)
    assert r.events['t2'].time_us==origin+372 and l.events['t1']==r.events['t1']
    assert t['unique']==2 and t['volume']==dict(buy='1E-8',sell='2E-8',delta='-1E-8')
    reject(compare,left,r)
    reject(read,spot,[dict(z,m='false')])
    print('Synthetic Spot ms/us normalisation and +372 us precision: OK, buy 1 sat, sell 2 sat')
    print('17 rejection cases: scope, suffix, timestamps, malformed prices, empty/missing overlap, conflict, side')
