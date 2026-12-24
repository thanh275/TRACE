"""Offline IPC tests for the exact Rust helper shipped inside the M3 bundle."""
import json
import os
import subprocess
import time
from pathlib import Path
from contextlib import contextmanager

bundle = Path(os.environ.get("TRACE_M3_BUNDLE","dist/M3-Build2/TRACE-M3.app"))/"Contents/MacOS"
binary = bundle/"trace-market-core"
assert not binary.samefile(bundle/("TRACE-M3" if (bundle/"TRACE-M3").exists() else "TRACE")), "Case-insensitive filename collision"

@contextmanager
def core(mask=7):
    p = subprocess.Popen([binary],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
    def send(cmd, obj=None):
        line = cmd + (" "+json.dumps(obj,separators=(",",":")) if obj is not None else "")
        p.stdin.write(line+"\n")
        p.stdin.flush()
        if cmd=="poll":
            return json.loads(p.stdout.readline())
    try:
        send("init",dict(mask=mask,tick="0.01"))
        yield send
    finally:
        p.stdin.close()
        assert p.wait(timeout=3)==0
        p.stdout.close()

def ms(): return time.time_ns()//1_000_000
def event(channel,**fields):return dict(stream="btcusdt@"+channel,data={"s":"BTCUSDT",**fields})
def ticker(u=103,b="100",size="3",a="101",qty="2"):
    return event("bookTicker",u=u,b=b,B=size,a=a,A=qty)
def diff(lo=100, hi=103, bids=None, asks=None):
    return event("depth@100ms",e="depthUpdate",E=ms(),U=lo,u=hi,b=bids or [],a=asks or [])
def trade(seq,side,qty="0.01000000"):
    return event("trade",e="trade",T=ms(),p="101",q=qty,m=side,t=seq)
def snap(seq=102):
    return dict(lastUpdateId=seq,bids=[[str(i),"1"] for i in range(100,80,-1)],
                asks=[[str(i),"2"] for i in range(101,121)])
def start(send):
    send("event",diff(bids=[["100","3"]]))
    assert send("poll")["need"]
    send("snap",snap())

for mask in range(1,8):
    with core(mask) as send:
        if mask&1:send("event",trade(1,False))
        if mask&2:send("event",ticker())
        if mask&4:start(send)
        state=send("poll")
        assert state["mask"]==mask and state["ready"]
        assert bool(state["quote"])==bool(mask&2)
        assert bool(state["bids"])==bool(mask&4)
        assert state["stats"]["trades"]==int(bool(mask&1))
        assert state["stats"]["matched"]==int(mask&6==6)
        send("reset")
        state=send("poll")
        assert not state["ready"] and not state["bids"] and not state["quote"]
print("PASS seven independent channel selections and resets")

with core(4) as send:
    send("event",diff(100,101))
    send("event",diff(102,104,bids=[["100","3"]]))
    send("snap",snap(99))
    assert send("poll")["need"]
    send("snap",snap(102))
    state=send("poll")
    assert state["stats"]["old"]==1 and state["bids"][0]==[10000000000,300000000]
    send("event",diff(105,106,bids=[["100","0"],["99","5"],["10","9"]],asks=[["101","0"],["103","1"]]))
    state=send("poll")
    assert state["bids"][0]==[9900000000,500000000] and state["asks"][0][0]==10200000000
    assert len(state["bids"])==len(state["asks"])==10
    send("event",diff(110,112))
    before=send("poll")
    assert not before["ready"] and not before["bids"] and before["need"] and before["stats"]["gaps"]==1
    send("snap",snap(111))
    after=send("poll")
    assert after["ready"] and after["stats"]["gaps"]==1 and after["stats"]["snapshots"]==3
    send("event",diff(113,114,bids=[["102","1"]]))
    assert send("poll")["need"]
    send("snap",snap(114))
    assert not send("poll")["ready"]
    send("event",diff(115,116))
    assert send("poll")["ready"]
print("PASS snapshot too old, buffered overlap, stale, delete, replace, gap, crossed book, recovery")

with core(6) as send:
    start(send)
    send("event",ticker())
    send("event",ticker())
    send("event",ticker(104,size="9"))
    send("event",diff(104,104))
    send("event",ticker(107))
    state=send("poll")["stats"]
    assert state["matched"]==1 and state["mismatch"]==1 and state["old"]==1
    send("event",ticker(107,size="8"))
    assert send("poll")["fault"]=="CONFLICT"
print("PASS exact-ID cross-check, out-of-phase updates, mismatch and conflicting duplicate")

with core(1) as send:
    one=trade(900,False,"0.08")
    send("event",one);send("event",one)
    send("reset")
    two=trade(904,True,"0.064")
    send("event",two)
    history=[dict(id=e["data"]["t"],time=e["data"]["T"],price="101.00",
                  qty=e["data"]["q"],isBuyerMaker=e["data"]["m"]) for e in (one,two)]
    send("history",history)
    state=send("poll")
    assert state["ready"] and state["stats"]["duplicates"]==1 and state["stats"]["missing"]==3
    assert state["stats"]["overlap"]==2 and int(state["buy"])-int(state["sell"])==1600000
    mid=[dict(history[0],id=i,qty="0.01",isBuyerMaker=(i==902)) for i in range(901,904)]
    full=history[:1]+mid+history[1:]
    for broken in [full[1:],full[:-1],full[:2]+full[3:],
                   full[:1]+[dict(mid[0],time=history[-1]["time"]+1)]+full[2:]]:
        send("repair",broken)
        assert send("poll")["stats"]["repaired"]==0
    send("repair",full)
    send("repair",full)
    after=send("poll")
    assert after["stats"]["repaired"]==3 and after["stats"]["missing"]==3
    assert after["stats"]["gap_count"]==1 and after["stats"]["trades"]==2
    assert after["buy"]==state["buy"] and after["sell"]==state["sell"]
    assert int(after["extraBuy"])==2000000 and int(after["extraSell"])==1000000
    print("PASS full, partial, timestamp, boundary and idempotent repair, live volume invariant")
    history[1]["isBuyerMaker"]=False
    send("history",history)
    assert send("poll")["fault"]=="HISTORY_CONFLICT"
print("PASS trade deduplication, gap remains visible, quantity delta, overlap and REST conflict")

cases=[
    (0,"poll",None,"ID"),(8,"poll",None,"MASK"),(2,"event",trade(1,True),"CHANNEL"),
    (1,"event",ticker(),"CHANNEL"),(2,"event",diff(),"CHANNEL"),
    (1,"event",event("aggTrade"),"CHANNEL"),(1,"event",event("trade",s="ETHUSDT"),"SYMBOL"),
    (1,"event",event("trade",e="trade",t=1,T=ms()*1000),"TIME_UNIT"),
    (4,"event",diff(120,119),"RANGE"),(2,"snap",snap(),"UNSOLICITED"),
    (2,"event",ticker(b="101"),"CROSS"),(2,"event",ticker(b="100.001"),"TICK"),
    (2,"event",ticker(size="0"),"ZERO"),(2,"event",ticker(size="1e2"),"DECIMAL"),
    (2,"event",ticker(qty="-1"),"DECIMAL"),(2,"event",ticker(a="100.000000001"),"DECIMAL"),
    (2,"event",ticker(b="x"),"DECIMAL"), (4,"event",event("depth@100ms",E=ms()-60000,e="depthUpdate"),"STALE")]
for mask,cmd,obj,fault in cases:
    with core(mask) as send:
        send(cmd,obj)
        r=send("poll")
        assert r["fault"]==fault and not r["ready"] and r["stats"]["invalid"]==1, (mask,fault,r)
print("PASS",len(cases),"negative scope, clock, unit, price and size cases")

# Each synthetic step checks the three channels, no wall-clock delay or network.
# This exercises volume and reconnection correctness, not elapsed-time stability.
with core(7) as send:
    count=36000
    for i in range(count):
        seq=100000+i
        if i==1200:
            send("reset")
            state=send("poll")
            assert not state["ready"] and not state["quote"] and not state["bids"]
        size=str(1+i%5)
        item=trade(seq+(2 if i>=1200 else 0),bool(i%2))
        send("event",item)
        send("event",ticker(seq,size=size))
        send("event",diff(seq-1,seq,bids=[["100",size]]))
        if i in (0,1200):
            send("snap",snap(seq-1))
        if i==1199:
            left=item["data"]["T"]
        if i==1200:
            rows=[dict(id=k,time=left if k<101202 else item["data"]["T"],price="101",
                       qty="0.01",isBuyerMaker=bool(k%2)) for k in range(101199,101203)]
            send("repair",rows)
            send("repair",rows)
        if i%1000==0 or i==1200:
            assert send("poll")["ready"]
    f=send("poll")
    s=f["stats"]
    assert s["matched"]==s["quotes"]==s["depth"]==s["trades"]==count
    assert s["missing"]==s["repaired"]==2 and s["snapshots"]==2
    assert not (s["mismatch"] or s["gaps"] or s["invalid"])
    assert int(f["buy"])==int(f["sell"])==count*500000
    assert int(f["extraBuy"])==int(f["extraSell"])==1000000
    print("PASS 108000 synthetic events, one reconnect, two missing IDs repaired once, no network")
