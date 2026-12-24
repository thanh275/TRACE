"""Opt-in integration test using the installed Qwen, packaged sandbox and artificial M1.
Does not start an MT5 terminal, contact news sources or use production storage.
"""
import json
import sys
import tempfile
import time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
assert sys.argv[1:] in ([],["--qa"])
BUNDLE=ROOT/(".work/mt5/TRACE-MT5-QA.app" if sys.argv[1:] else "dist/MT5/TRACE.app")
RES=BUNDLE/"Contents/Resources"
assert RES.resolve()==RES and (RES/"acceptance.json").is_file()
sys.path[:0]=[str(RES),str(ROOT/"tests/mt5")]
from engine.main import App,receipt
from engine.safeio import canonical,APP_HOME,EXCHANGE
from engine import qwen,lab,hypothesis
from sample import aligned,frame,account,ACCOUNT


def cycle(root):
    start=time.monotonic()
    exchange=root/"simulated-reader"
    home=root/"private"
    exchange.mkdir()
    assert root not in (APP_HOME,EXCHANGE) and home!=APP_HOME and exchange!=EXCHANGE
    proof=receipt()
    assert proof and lab.LAB==RES.parent/"MacOS"/"trace-lab"
    n=2700
    t=int(time.time())
    end=t//60*60
    rows=list(aligned(n,end-60*n))
    frame(exchange,"bars",["bars","21.1",ACCOUNT,"XAUUSD","M1",end,t],rows)
    x=App(home,exchange,proof=proof)
    try:
        x.settings.update(web=False,research=True)
        x.command(dict(op="host",ac=True,battery=100,thermal="nominal",memory="normal",busy=False))
        x.model=qwen.available()
        assert x.model["ready"] and x.model["name"]==qwen.MODEL
        x.timers["ollama"]=time.monotonic()
        who=x.owner_task("Dùng độ dịch chuyển của giá đóng trong ba nến chia cho ATR để thử một dấu hiệu mới trên mẫu giả lập. So sánh với xu hướng.")
        def refresh():
            stamp=int(time.time())
            account(exchange,stamp,terminal_trade=0,ask=2500.04,bid=2500)
            frame(exchange,"ticks",["ticks","21.1",ACCOUNT,"XAUUSD","recorded",stamp*1000-50,stamp*1000],
                  [[stamp*1000,0,2500,2500.04,6]])
        refresh()
        # Required chronology proof for a known set of complete test minutes.
        past=[]
        for b in rows[-90:]:
            for i in range(b[5]):
                px=b[i+1] if i<3 else b[4]
                past.append([b[0]*1000+i*100,0,px,round(px+.04,6),6])
        frame(exchange,"ticks",["ticks","21.1",ACCOUNT,"XAUUSD","recorded",past[0][0],past[-1][0]],past)
        x.tick()
        assert "study" in x.pending and x.account["source"]==x.src
        duration=[]
        while "study" in x.pending:
            assert time.monotonic()-start<260
            if x.pending["study"].done():
                x._finished()
                break
            refresh()
            before=time.monotonic()
            x.observe()
            x._portfolio()
            duration.append(time.monotonic()-before)
            assert not x.d["enabled"] and all(k not in x.pending for k in ("feed","compare"))
            time.sleep(.25)
        # This isolated harness drives the worker manually. Keep AI on for the chat phase.
        state=x.state()
        assert state["quality"]["state"]=="ok" and state["tasks"][0]["id"]==who
        assert state["tasks"][0]["state"]=="done" and state["report"]["experiments"]==1
        trial=state["trials"][0]["id"]
        info=x.j.archive.load(trial)
        report=info["report"]
        exp=info["experiment"]
        assert report["independent"] and not report["eligible_history"] and not report["costs"]["measured"]
        summary=exp["training_profile"]
        expected=qwen.training_summary(rows[:int(n*.55)])
        expected["prior_training"]=dict(attempts=0,no_signal=0,positive=0,negative=0,uncertain=0)
        assert summary==expected and len(summary["samples"])==9
        assert report["costs"]["capital"]==x.account["equity"] and len(state["frames"])==5
        assert summary["through"]==report["split"]["train_end"]<report["split"]["validation_start"]
        assert x.j.archive.load(report["data"])==rows
        assert report["quotes"]["count"]==len(past) and report["quotes"]["test"]==90
        assert len(x.j.archive.load(report["quotes"]["ref"]))==90
        assert hypothesis.valid(exp.get("check"))
        if exp.get("formula_valid"):
            assert len(report["checks"])==len(report["measurements"])==1
            assert report["measurements"][0]["n"]>=hypothesis.MIN_PAIRS
            assert report["measurements"][0]["deployable"] is False
        summary=dict(check=exp.get("check"),measurements=[(m["n"],m["verdict"]) for m in report["measurements"]],
                     verified_ticks=len(past),verified_minutes=90,model=qwen.MODEL,n=n,trained=int(n*.55),form=bool(exp.get("formula_valid")),
                     sandbox=exp.get("lab",{}).get("count",0),equivalent=exp.get("lab",{}).get("equivalent"),
                     attempts=len(exp.get("attempts",[])),methods=len(report["comparisons"]),
                     errors=[x["errors"] for x in exp.get("attempts",[])],
                     protected=not state["safety"]["enabled"],heartbeat_samples=len(duration),
                     max_heartbeat_ms=round(1000*max(duration),1),seconds=round(time.monotonic()-start,2))
        print(canonical(summary),flush=True)
        assert exp.get("metrics") and not exp.get("lab",{}).get("deployable")
        for i in range(16):
            x.memory.add("owner","Thử nghiệm "+str(i)+" · "+"Dữ liệu tổng hợp, chỉ minh họa. "*20,minutes=1)
        x.memory.add("note","Ưu tiên trả lời ngắn về XAUUSD.","preference",1)
        x.message("Tóm tắt đang nghiên cứu gì, trạng thái Demo và điều còn thiếu. Chỉ dựa trên dữ liệu mẫu.")
        assert x.last_pack["compressed"] and x.last_pack["provider"]=="ollama"
        print("Local context estimate",x.last_pack["before"],"to",x.last_pack["after"],"tokens",flush=True)
        x.pending["chat"].result(timeout=115)
        x._finished()
        chat=x.memory.find()
        assert chat[-1]["role"]=="ai" and len(chat[-1]["text"])>20 and ACCOUNT not in chat[-1]["text"]
        assert not x.confirm.pending and not x.d["pending"] and not x.d["enabled"]
        meter=x.state()["usage"]
        assert meter["tokens"]>0 and not meter["pending"] and not meter["unknown"] and not meter["cost"]
        assert all(m["provider"]=="ollama" and m["input"]>0 and m["output"]>0 for m in meter["by_model"])
        print("Local meter OK",meter["tokens"],"tokens, 0 API USD",flush=True)
        saved=x.j.checkpoint()
        assert x.j.verify_backup(saved,drill=True)
    finally:
        x.close()
    other=App(home,exchange,offline=True,proof=proof)
    try:
        assert other.j.trials(other.src)[0]["id"]==trial and len(other.memory.find())==len(chat)==19 and len(other.memory.find(view="pinned"))==1
        assert other.state()["usage"]["tokens"]==meter["tokens"]
        assert not other.d["enabled"] and not other.offer
        assert not any((exchange/(name+".tsv")).exists() for name in ("intent","run","permit","manage","halt"))
        print(canonical(dict(memory=len(chat),reply_chars=len(chat[-1]["text"]),recovered=True,
                             archived_objects=saved["objects"],order_files=0)),flush=True)
    finally:
        other.close()
    return 0 if summary["form"] and summary["sandbox"] else 2


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as d:
        sys.exit(cycle(Path(d).resolve()))
