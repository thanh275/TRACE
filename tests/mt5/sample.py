"""Fictitious deterministic paths. This file is excluded from the application."""
from pathlib import Path
import math
from time import time

ACCOUNT = "0c" * 16

def frame(folder, name, header, rows=()):
    rows = list(rows)
    lines = [header, *rows, ["end", len(rows)]]
    p = Path(folder) / (name + ".tsv")
    p.write_bytes(("\r\n".join("\t".join(map(str,row)) for row in lines)+"\r\n").encode())
    return p


def account(folder, now=None, **changes):
    now = int(now or time())
    items = dict(kind="account",version="21.1",utc=now,server_time=now,account=ACCOUNT,server="Exness-MT5Trial1",
        environment="demo",currency="USD",symbol="XAUUSD",margin_mode="hedging",
        balance=10000,equity=10000,free=10000,tick_ms=now*1000,bid=2499.8,ask=2500.0,
        point=0.01,tick_size=0.01,tick_value=1,contract=100,minimum=0.01,step=0.01,maximum=100,stops=10,
        freeze=0,trade_mode=4,swap_mode=1,swap_long=-10,swap_short=2,leverage=100,
        can_trade=1,terminal_trade=0,can_ea=1,order_mode=127,server_quote=now,build=5000)
    rows = changes.pop("rows", [])
    assert not (changes.keys()-items.keys())
    items.update(changes)
    frame(folder,"status",["status","21.1",now,"ready"])
    return frame(folder,"account",items.values(),rows)


def series(n=700,start=1699999980):
    price = 2500
    for i in range(n):
        close = round(price + .65*math.sin(i*.21)+.34*math.cos(i*.37)+.02, 2)
        yield [start+60*i,price,max(price,close)+.16,min(price,close)-.19,close,145+i%55,14+i%3,
               50+39*math.sin(i*.21),price,.86]
        price=close


def bars(folder,n=700,now=None):
    now=int(now or time())
    ref=now-now%60
    return frame(folder,"bars",["bars","21.1",ACCOUNT,"XAUUSD","M1",ref,now],series(n,ref-60*n))

def aligned(n=4200,start=1699999980):
    """An intentionally predictable toy cycle with independently accumulated MT5-like series."""
    prev=ema=2500.
    up=down=0.
    tr=[]
    for i in range(n):
        close=round(prev+.82*math.sin(i*.14)+.15*math.cos(i*.47),2)
        lo,hi=min(prev,close)-.05,max(prev,close)+.05
        ema=(19*ema+2*close)/21
        up=(13*up+max(close-prev,0))/14
        down=(13*down+max(prev-close,0))/14
        tr.append(hi-lo)
        osc=100-100/(1+up/down) if down else 100.
        tr=tr[-14:]
        yield [start+60*i,prev,hi,lo,close,150+i%15,4,osc,ema,sum(tr)/len(tr)]
        prev=close
