"""Check every knowledge-time boundary both ways against a separate quote accumulator."""
import json,subprocess,tempfile
from pathlib import Path
from decimal import Decimal
from test_core_path import core_path
core=core_path()
gold=json.loads(Path('tests/fixtures/gold.json').read_text())
with tempfile.TemporaryDirectory() as d,subprocess.Popen([core,d],stdin=-1,stdout=-1,text=True) as proc:
    def send(op,**data):
        print(json.dumps({'v':1,'gen':1,'op':op,**data}),file=proc.stdin,flush=True)
        r=json.loads(proc.stdout.readline())
        assert 'error' not in r,r
        return r
    m=send('open',gen=0,id='L')['meta']
    assert m['ticks']==sorted(r[2] for r in gold['rows'])
    points=[]
    active=[]
    for i,(eid,t,k,bid,ask) in enumerate(gold['rows']):
        x=float((Decimal(bid)+Decimal(ask))/2)
        if t//1000==len(active):
            active.append(dict(time=t//1000,o=x,c=x,l=x,h=x,ids=[eid]))
        else:
            bar=active[-1]
            active[-1]=dict(time=t//1000,o=bar['o'],c=x,l=min(bar['l'],x),h=max(bar['h'],x),ids=bar['ids']+[eid])
        points.append((k,active.copy()))
    for direction in (1,-1):
        for i in range(len(points))[::direction]:
            at,bars=points[i]
            frame=send('view',at=at,basis='mid')['frame']
            assert frame['bars']==bars and frame['count']==i+1 and frame['volume'] is None,(at,i)
        print('Forward' if direction==1 else 'Reverse',len(points),'checkpoints, all known OHLC and event IDs matched')
    assert send('view',at=0,basis='mid')['frame']['count']==0
    send('quit')
