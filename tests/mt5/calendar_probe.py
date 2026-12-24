"""Exercise the shipped service logic against deterministic MT5 calls and the production decoder."""
import io
from pathlib import Path
import re
import subprocess
import sys

root=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(root/"apps/mt5")]
from engine import economy, news
from engine.market import decode, FrameError

src=root/"apps/mt5/terminal"
work=root/".work/mt5"
work.mkdir(parents=True,exist_ok=True)
target=work/"calendar-body.hpp"
fixture=root/"tests/mt5/calendar_stub.cpp"
exe=work/"calendar-probe"
for p in (src/"TraceCommon.mqh",src/"TraceCalendar.mq5",target,fixture,exe):
    assert p==p.resolve() and (not p.exists() or p.stat().st_nlink==1)
s=(src/"TraceCommon.mqh").read_text()+"\n"+(src/"TraceCalendar.mq5").read_text()
assert not re.search(r"(?i)OrderSend|CTrade|WebRequest|#import|TRADE_ACTION_|SocketCreate",s)
s=re.sub(r'^#property.*$|^#include "TraceCommon.mqh"$',"",s,flags=re.M)
s=re.sub(r"\buchar data\[\],key\[\],(\w+)\[\];",r"vector<uchar> data,key,\1;",s)
s=re.sub(r"\b(MqlCalendarValue|string) (\w+)\[\];",r"vector<\1> \2;",s)
s=re.sub(r"\(string\)(\w+(?:\(ACCOUNT_LOGIN\))?)",r"toText(\1)",s)
s=re.sub(r'^(#define TRACE_(?:DIR|VERSION)) ("[^"]*")',r"\1 string(\2)",s,flags=re.M)
assert "[]" not in s and "(string)" not in s
target.write_text(s)
subprocess.run(["xcrun","clang++","-std=c++17","-Wall","-Werror","-I",work,fixture,"-o",exe],check=True)
cases=["offline","real","foreign","busy","no_request","expired","timeout","failed","delay","lookup",
       "empty","live_only","exposure","future","normal","invalid","split","split_lost"]
for scenario in cases:
    data=subprocess.run([exe,scenario],check=True,timeout=3,stdout=subprocess.PIPE).stdout
    if scenario in ("offline","real","busy"):
        assert not data,scenario
        continue
    stream=io.BytesIO(data)
    packets={}
    while True:
        line=stream.readline()
        if not line:
            break
        name,n=line.decode().split()
        packets[name]=stream.read(int(n))
    state,empty=decode(packets.pop("calendar_state"),"calendar_state")
    assert not empty and len(state)==7 and int(state[6])<=4000
    failures={"foreign":"identity","invalid":"identity","no_request":"idle","expired":"idle","timeout":"query",
              "failed":"query","delay":"late","lookup":"event","split_lost":"query"}
    if scenario in failures:
        assert state[4]==failures[scenario] and not packets,scenario
        if scenario in ("timeout","split_lost"):
            assert state[5]=="5401"
        continue
    assert ("calendar_past" in packets)==(scenario=="normal"),scenario
    assert state[4]==("past_ready" if scenario=="normal" else "empty" if scenario=="empty" else "ready")
    assert int(state[6])==int(scenario!="empty")
    head,_=decode(packets["calendar"],"calendar")
    now=1765152100
    account=dict(account=head[2],server_time=now,utc=now)
    if scenario=="empty":
        try:
            economy.parse(packets["calendar"],account,now)
        except FrameError:
            continue
        raise AssertionError("Empty calendar was accepted")
    values=economy.parse(packets["calendar"],account,now)["values"]
    assert len(values)==1 and values[0]["actual"] is None and values[0]["forecast"]==1.8
    assert values[0]["revised"]==-.1 and values[0]["title"]=="Consumer Price Index"
    event=economy.live_context([dict(values[0],known=now,changed=False)],now,news.STAMP)
    assert event["phase"]=="before" and not event["blocked"]
    if scenario=="normal":
        old=economy.parse(packets["calendar_past"],account,now,True)["values"]
        assert len(old)==1 and old[0]["history"] and old[0]["actual"]==1.55
print("MT5 calendar service to Python simulation OK",len(cases),"cases")
