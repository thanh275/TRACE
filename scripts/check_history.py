"""Read-only integrity check for completed TRACE M1 and tiered Exness history."""
from pathlib import Path
from datetime import datetime, timezone
from math import isfinite
import sqlite3,json,os
db=sqlite3.connect('file:'+os.path.expanduser('~/Library/Application Support/local.trace.lab/M2/state.sqlite')+'?mode=ro',uri=True)
tabs=json.loads(db.execute("select v from kv where k='workspace-v1'").fetchone()[0])['config']['tabs']

def utc(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat() if t else '-'
for venue, symbol in [('Binance','BTCUSDT'), ('Exness','XAUUSD')]:
    tab = next(t for t in tabs if t['symbol']==symbol and t['venue']==venue)
    root = Path('runtime/markets') / venue / symbol
    d = tab['download']
    assert d['done'] and not d.get('error') and d['rows']==sum(s['rows'] for s in d['segments'])
    print(symbol,'history',d['rows'],'quarantined',d.get('rejected',0))
    for seg in d['segments']:
        step = seg['step']
        ext = {60:'m1',300:'m5',900:'m15',3600:'h1'}[step]
        first = last = prev = gaps = count = extra = 0
        for path in sorted(root.glob('*.'+ext), key=lambda p:int(p.stem.split('-')[-1])):
            for row in json.loads(path.read_bytes()):
                t,o,h,l,c = row[:5]
                assert t%step==0 and t>prev and all(map(isfinite,row)) and 0<l<=min(o,c)<=max(o,c)<=h, (path.name,t)
                if venue=='Binance':
                    assert 0<=row[6]<=row[5], (path.name,t)
                if prev and t-prev>step:
                    gaps+=1
                prev = t
                if t<seg['end']:
                    count+=1
                    first=first or t
                    last=t
                else:
                    extra+=1
        print(ext,utc(first),utc(last),count,'gaps',gaps,'extra',extra,'latest',utc(prev))
        assert (first,last,count)==(seg['first'],seg['last'],seg['rows'])
