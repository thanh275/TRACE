"""End-to-end application harness. The dedicated test app has an isolated exchange and home."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import threading
from concurrent.futures import ThreadPoolExecutor
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/"apps/mt5"),str(ROOT/"tests/mt5")]
from engine.app import App
from engine import comparison,proposals,history
from engine.research import work
from engine.terminal import add_decision
from engine.replay import costs
from engine.safeio import plain
from sample import frame,account,bars,ACCOUNT,aligned
from test_terminal import status,deals

def prepare(folder):
    exchange=folder/"exchange"
    exchange.mkdir()
    (folder/"isolated-test").touch()
    return exchange


def fill(folder,exchange):
    t=int(time.time())
    account(exchange,t,balance=9750,equity=9750)
    bars(exchange,1800,t)
    status(exchange,ts=t,enabled=0)
    deals(exchange,"-",[],ts=t)
    frame(exchange,"ticks",["ticks","21.1",ACCOUNT,"XAUUSD","recorded",t*1000-100,t*1000],[[t*1000,0,2499.8,2500,6]])
    x=App(folder/"test",exchange,offline=True)
    x.tick()
    usage=x.router.usage
    sample=usage.reserve({"provider":"deepseek","model":"deepseek-flash","calls":10,"budget":1},"chat",250,32,t)
    usage.finish(sample,180,20,50)
    x.j.reader_status(False,t-48,"Bộ đọc mẫu đã ngắt.")
    x.j.reader_status(True,t-15)
    x.j.event("failure","Dữ liệu tạm thời bị thay thế.",dict(type="ValueError",where="safeio.read_bytes · dòng 41"))
    task=x.owner_task("So sánh động lượng khi biên độ thu hẹp")
    x.active=x.j.next_task()
    assert x.active["id"]==task
    x.active_src=x.src
    def prototype(*args):
        return dict(title="Sự thay đổi động lượng sau co hẹp",formula="delta(close,3)/atr",
            hypothesis="Đo độ bền của biến động sau một chuỗi nến hẹp.",check=dict(metric="correlation",bars=3,margin=12),
            experiment="return bars.map((b,i)=>i<3?0:(b[4]-bars[i-3][4])/b[9]);")
    rows=x.market.slice(x.account)
    r=work(rows,x.account,"Mẫu cách ly","",[],x.j.path,None,True,threading.Event(),lambda *args:None,prototype)
    assert r[1]["lab"]["equivalent"] and r[0]["checks"]
    x.finish_study(r)
    ref=x.j.trials(x.src)[0]["id"]
    paper=x.forwards.signal(x.account,rows,r[0]["policy"],ref,costs(x.account),score=.8)
    x.forwards.update(x.account,[(t*1000+1000,0,2506.,2506.2,6)])
    # Record two fictitious executions directly in the isolated evidence store.
    sid,ident="af"*16,"bb"*10
    add_decision(x.j,x.account,dict(id=ident,session=sid,strategy=r[0]["choice"],created=t-20,price=2500,
       sl=2498,tp=2504,side=1,volume=.02,state="filled",paper=paper["id"],rationale="Mẫu đối chiếu",ref=ref,
       score=.8,news=["Tin mẫu"],protection=[dict(phase="tighten",t=t-5,target=2499,volume=.02)]))
    deals(exchange,sid,[["deal",78,12,48,(t-11)*1000,0,0,.02,2500.1,0,-.07,0,0,3,"DEAL_REASON_EXPERT",ident],
        ["deal",79,13,48,(t-4)*1000,1,1,.02,2504,7.8,-.07,0,0,5,"DEAL_REASON_TP","-"]],ts=t)
    x.terminal.ingest(x.j,x.account,dict(x.guard,session=sid))
    deals(exchange,"-",[],ts=t)
    def fixture(prompt,schema,cap):
        return json.dumps({k:"N" for k in schema["required"]}),dict(tokens=90,elapsed=1.2,version="test")
    check=comparison.compare(51279,"",lambda:False,fixture)
    key=x.j.archive.store(check)
    proposals.from_comparison(x.j,key)
    x.j.put("qwen_comparison",dict(ref=key,started=t,scores=[v["correct"] for v in check["variants"]],n=check["n"]))
    from engine import learning,evolution,micro
    from test_micro import ticks
    train=learning.split_rows(rows)[0]
    job=evolution.next_job(x.j,x.src,{1:train[-1][0]})
    k=costs(dict(x.account,profile=x.frames.profiles[1]))
    revision=evolution.examine(job,train,k,lambda:False)
    assert revision["check"]["equivalent"]
    assert evolution.save(x.j,x.src,revision,train)
    fast=micro.study(list(ticks(7200)),k,lambda:False)
    micro.persist(x.j,x.src,dict(fast,costs=k,verified=60,minutes=60),t)

    x.close()
    (folder/"full").touch()


def draft(folder,exchange):
    from engine.providers import config
    x=App(folder/"test",exchange,offline=True)
    # A saved choice is sufficient to exercise the helper switch. No key, link or live service.
    x.j.put("provider",config("deepseek","deepseek-v4-pro",20,1))
    t=int(time.time())
    try:
        for i in range(9):
            k=x.j.task("Ý tưởng "+str(i),False)
            x.j.progress(k,"done","Thử nghiệm mẫu",100)
        for i in range(51):
            x.j.event("task","Nhiệm vụ "+str(i))
        ident=x.j.task("Suy xét biến động vàng",False)
        x.j.progress(ident,"waiting","Chờ 900 nến đóng từ MT5.",12)
        item=dict(title="Phác thảo ban đầu",hypothesis="Co hẹp biên độ có thể xảy ra trước đảo chiều.",
            note="Giả thuyết chưa được kiểm chứng.",formula="close-open",experiment="return bars.map(b=>b[4]-b[1]);",
            next="Tìm hiểu biến động sau tin.",falsify="Loại nếu kết quả kém đối chứng.",earliest_training=t,
            sources=[dict(publisher="Fed",title="Bài đọc mẫu",known=t,published=t-600,url="https://www.federalreserve.gov/")])
        key=x.j.archive.store(item)
        x.j.put("seed:"+str(ident),key)
        x.j.event("idea","Đề xuất ý tưởng.",{},key)
        result=dict(item,title="Đã kiểm tra trên mẫu học",lab=dict(count=500,deployable=False),
            exploration=dict(reason="Chưa đủ bằng chứng",n=500,start=t-30000,end=t,
            results=[dict(style="Phương pháp mẫu",n=5,net=4,drawdown=2)],costs=dict(basis="Chi phí ước tính")))
        result["history"]=history.train([list(aligned(1300))],"close-open",
                costs(dict(equity=5279.25,ask=2500.2,bid=2500,point=.01,tick_size=.01,tick_value=1,minimum=.01,maximum=100.,step=.01,stops=10)),
                x.j.archive,threading.Event(),lambda *_:None)
        from engine.research import save_idea
        result["exploration"].update(valid=True,score=0.4,scope="training",deployable=False)
        result["exploration"]["results"].append(dict(novel=True,style="Công thức mới",n=3,net=-2.1,drawdown=3,unknown=1))
        ref=save_idea(x.j,x.src,ident,result)
        x.j.event("idea","Mẫu nội bộ.",{},ref)
    finally:
        x.close()
    (folder/"draft").touch()


def calendar_frame(folder,at):
    frame(folder,"calendar",["calendar","21.1",ACCOUNT,at,0,at-86400,at+7*86400,"USD"],
          [[1,10,at+7200,0,0,3,1,"example","Example","-","-","-","-",0,0]])


def review(folder,exchange):
    from unittest.mock import patch
    t=int(time.time())
    anchor=t//86400*86400+36000
    sample=list(aligned(2700,anchor-9*86400-2700*60))
    def write_feed(at):
        account(exchange,at,ask=2500.04,bid=2500)
        bars(exchange,1500,at)
        status(exchange,ts=at,enabled=0)
        deals(exchange,"-",[],ts=at)
        frame(exchange,"fees",["fees","21.1",ACCOUNT,"XAUUSD",at,at,5,.1,7,0])
        calendar_frame(exchange,at)
    write_feed(t)
    x=App(folder/"test",exchange,offline=True)
    x.observe()
    x.profile["adaptive"]=False  # This fixture intentionally lacks intra-bar quotes.
    x.j.put("profile:"+x.src,x.profile)
    r,p=work(sample,x.account,"Mẫu giới hạn","",[],x.j.path,x.observed,False,threading.Event(),lambda *_:None)
    assert r["eligible_history"]
    i=x.j.task("Đối chiếu trần rủi ro")
    with patch("engine.journal.now",return_value=anchor-8*86400):
        ref=x.j.record_trial(x.src,i,r,p)
    x.j.progress(i,"done","Đã thử bằng mẫu",100)
    for n in range(60):
        start=anchor-(7-n//12)*86400+(n%12)*900
        entry=list(sample[-1])
        entry[0]=start-60
        a=dict(x.account,tick_ms=start*1000,utc=start,server_time=start)
        x.forwards.signal(a,[entry],r["policy"],ref,costs(a,x.observed),score=.9)
        x.forwards.update(a,[(start*1000+1000,0,2510,2510.04,6)])
    x._portfolio()
    assert x.offer and not x.d["enabled"]
    x.close()
    write_feed(int(time.time()))
    (folder/"review").touch()


def review_frames(folder,stop):
    # Keep the isolated, non-trading quote fresh while the real UI reviews its evidence.
    # Prices, bars and volume stay fixed, even when the test crosses a minute boundary.
    assert folder.parent==plain(ROOT/".work/mt5") and (folder/"isolated-test").is_file()
    assert (folder/"review").is_file()
    out=plain(folder/"exchange")
    stage=plain(folder/"review-frames")
    stage.mkdir()
    while not stop.wait(.6):
        at=int(time.time())
        account(stage,at,ask=2500.04,bid=2500)
        status(stage,ts=at,enabled=0)
        deals(stage,"-",[],ts=at)
        frame(stage,"fees",["fees","21.1",ACCOUNT,"XAUUSD",at,at,5,.1,7,0])
        calendar_frame(stage,at)
        for name in ("status.tsv","account.tsv","guard.tsv","deals.tsv","fees.tsv","calendar.tsv"):
            plain(stage/name).replace(plain(out/name))


def run(full):
    base=plain(ROOT/".work/mt5")
    d=Path(tempfile.mkdtemp(dir=base,prefix="screen-"))
    exchange=prepare(d)
    if full=="draft":
        draft(d,exchange)
    elif full=="review":
        review(d,exchange)
    elif full:
        fill(d,exchange)
    exe=base/"TRACE-MT5-QA.app/Contents/MacOS/TRACE"
    print("Fixture",d.name,full if isinstance(full,str) else "full" if full else "empty",flush=True)
    stop=threading.Event()
    with ThreadPoolExecutor(max_workers=1) as pool:
        producer=pool.submit(review_frames,d,stop) if full=="review" else None
        try:
            p=subprocess.run([str(exe)],env={"PATH":"/usr/bin:/bin","HOME":str(Path.home()),"TRACE_QA_FIXTURE":str(d)},
                    stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=60,text=True,check=False)
        finally:
            stop.set()
            if producer:
                producer.result(timeout=3)
    if p.returncode or "Native UI OK" not in p.stdout:
        print("Exit",p.returncode)
        print("\n".join(s[:260] for s in p.stderr.splitlines() if "QA failed" in s))
        sys.exit(p.returncode or 2)
    print(p.stdout.strip())
    assert not any((exchange/(name+".tsv")).exists() for name in ["permit","intent","halt","run","manage"])
    print("No order paths written")

if __name__=="__main__":
    if len(sys.argv)==1 or "empty" in sys.argv:
        run(False)
    if len(sys.argv)==1 or "full" in sys.argv:
        run(True)
    if len(sys.argv)==1 or "review" in sys.argv:
        run("review")
    if len(sys.argv)==1 or "draft" in sys.argv:
        run("draft")
