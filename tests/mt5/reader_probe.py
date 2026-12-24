"""Execute the reader logic against a deterministic fake MT5, then use the real decoder."""
import io,re,subprocess,sys,tempfile
from pathlib import Path

root=Path(__file__).resolve().parents[2]
work=root/".work/mt5"
src=root/"apps/mt5/terminal"
sys.path.insert(0,str(root/"apps/mt5"))
from engine.market import Bridge,Market,decode,compare_indicators,FrameError,MonitorOnly

assert work==work.resolve() and src==src.resolve()
work.mkdir(parents=True,exist_ok=True)
for p in (work/"reader-body.hpp",work/"reader-probe",src/"TraceReader.mq5",src/"TraceCommon.mqh"):
    assert p.resolve()==p
common=(src/"TraceCommon.mqh").read_text()
service=(src/"TraceReader.mq5").read_text()
s=common+"\n"+re.sub(r'^#property.*$|^#include "TraceCommon.mqh"$',"",service,flags=re.M)
assert not re.search(r"(?i)OrderSend|CTrade|WebRequest|#import|TRADE_ACTION_|SocketCreate",s)
s=s.replace("input string ","string ")
s=re.sub(r"\buchar data\[\],key\[\],(\w+)\[\];",r"vector<uchar> data,key,\1;",s)
s=re.sub(r"\b(double|MqlRates|MqlTick|ulong|string) ((?:\w+\[\],?)+);",
        lambda m:"vector<"+m[1]+"> "+m[2].replace("[]","")+";",s)
s=re.sub(r"\(string\)((?:\(int\))?\w+(?:\(ACCOUNT_LOGIN\))?)",r"toText(\1)",s)
s=re.sub(r'^(#define TRACE_(?:DIR|VERSION)) ("[^"]*")',r"\1 string(\2)",s,flags=re.M)
assert "[]" not in s and "(string)" not in s
(work/"reader-body.hpp").write_text(s)
subprocess.run(["xcrun","clang++","-std=c++17","-O1","-Wall","-Werror","-I",str(work),"-I",str(src),
                str(root/"tests/mt5/reader_stub.cpp"),"-o",str(work/"reader-probe")],check=True)
cases={"real":"monitor","other_demo":"monitor","offline":"offline","indicators":"indicators","no_request":"standby",
        "expired":"standby","no_quote":"quote","ambiguous_gold":"symbol"}
for name in ("past_ok","past_stale","past_other","past_large","past_future","past_exposed","normal","short_first","short_second","suffix","position","paid","monthly_fee","incomplete","repeat","ack","bad_ack"):
    cases[name]="ready"
for scenario,expected in cases.items():
    with tempfile.TemporaryDirectory() as td:
        folder=Path(td).resolve()
        result=subprocess.run([str(work/"reader-probe"),scenario],stdout=subprocess.PIPE,check=True,timeout=4)
        stream=io.BytesIO(result.stdout)
        while True:
            line=stream.readline()
            if not line:
                break
            name,size=line.decode().split()
            assert name in {"status","account","bars","history","ticks","fees","past"}
            data=stream.read(int(size))
            assert len(data)==int(size)
            (folder/(name+".tsv")).write_bytes(data)
        t=1765152100+(scenario in ("repeat","ack","bad_ack"))
        b=Bridge(folder)
        h,_=decode(b.frame("status"),"status")
        assert h[3]==expected,scenario
        if expected!="ready":
            assert not (folder/"account.tsv").exists()
            if expected in ("monitor","symbol","quote","indicators"):
                try:
                    b.read_account(t)
                    raise AssertionError("Monitor became a trading feed")
                except MonitorOnly as exc:
                    assert exc.view["environment"]==("real" if scenario=="real" else "demo")
                    assert exc.view["reason"]==expected
                    if expected=="monitor":
                        assert exc.view["currency"]=="EUR" and exc.view["server"]=="Other Broker"
                        assert list(folder.iterdir())==[folder/"status.tsv"]
                    assert b"11111" not in b.frame("status")
            continue
        a=b.read_account(t)
        assert a["symbol"]==("XAUUSDm" if scenario=="suffix" else "XAUUSD") and a["fresh"],scenario
        assert (len(a["positions"])==1)==(scenario in ("position","past_exposed"))
        assert (folder/"past.tsv").exists()==(scenario=="past_ok"),scenario
        assert b"\t11111\t" not in b.frame("account")
        rate=b.fee_sample(a)
        assert (rate is not None)==(scenario=="paid")
        if rate:
            assert rate["roundtrip_per_lot"]==7.0 and rate["receipts"]==1
        m=Market(folder/"market.sqlite")
        counts=m.sync(b,a)
        expected_n={"short_first":930+4096,"short_second":4096+560}.get(scenario,8192)
        assert counts==dict(bars=expected_n,ticks=4),(scenario,counts)
        assert m.info(a)["first"]==t-t%60-60*expected_n,scenario
        assert m.sync(b,a)==dict(bars=0,ticks=0)
        assert m.info(a)["gaps"]==0
        if scenario=="past_ok":
            live=(folder/"ticks.ack").read_bytes()
            assert m.past_page(b,a,t)=="requested"
            assert m.past_page(b,a,t+1)=="stored"
            assert m.info(a)["ticks"]==8
            assert (folder/"ticks.ack").read_bytes()==live
        if scenario=="past_exposed":
            assert m.past_page(b,a,t)=="idle"
            assert not (folder/"past.run").exists()
        if scenario in ("repeat","ack","bad_ack"):
            assert m.info(a)["tick_last"]==(t if scenario=="ack" else t-1)*1000
        assert compare_indicators(m.slice(a),a["point"])["state"]=="ok"
        m.close()
print("Reader to SQLite simulation OK",len(cases),"cases, 8192 closed bars, tick groups and fees")
