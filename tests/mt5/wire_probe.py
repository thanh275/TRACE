"""Controller -> synthetic MT5 in RAM -> real parser, journal and reports. No broker or network."""
from pathlib import Path
import json
import subprocess
import sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path[:0]=[str(ROOT/"apps/mt5"),str(HERE)]
from engine.safeio import APP_HOME,EXCHANGE,plain,read_bytes,atomic
from engine.market import decode
from engine.terminal import demo_rows
from engine.reports import report
from sample import frame,account
import test_session


class Wire:
    def __init__(self):
        case=self.case=test_session.Session()
        case.setUpClass()
        self.case.feed=self.feed
        exe=plain(ROOT/".work/mt5/guard-probe")
        self.child=subprocess.Popen([str(exe),"wire"],cwd=exe.parent,stdin=subprocess.PIPE,stdout=subprocess.PIPE)
        self.sent=self.closed=0
        self.learn=False
        self.fresh_bar=False
        self.bid=2500.0

    def close(self):
        self.case.doCleanups()
        self.child.stdin.close()
        try:
            if self.child.wait(timeout=4):
                raise RuntimeError("Simulated terminal failed")
        finally:
            self.child.stdout.close()
            if self.child.poll() is None:
                self.child.kill()
                self.child.wait()

    def feed(self,mode="ok"):
        x=self.case
        folder=plain(x.folder)
        assert folder.parent==Path(x.tmp.name).resolve() and folder.name=="mailbox"
        assert folder!=EXCHANGE and x.app.home!=APP_HOME and x.app.terminal.folder==folder
        stamp=x.clock.return_value
        if self.learn and mode=="ok":mode="learn"
        self.child.stdin.write(f"{stamp} {mode}\n".encode())
        for name in ("permit","run","intent","manage","halt"):
            f=folder/(name+".tsv")
            data=read_bytes(f,2048).rstrip(b"\r\n") if f.exists() else b""
            assert b"\n" not in data
            self.child.stdin.write(data+b"\n")
        self.child.stdin.flush()
        line=self.child.stdout.readline(256)
        assert len(line.split())==10,"No simulated guard response"
        n,d,sent,closed,volume,sl,tp,entry,equity,allowed=line.split()
        self.sent,self.closed=int(sent),int(closed)
        assert 0<int(n)<10000 and 0<int(d)<10000
        g=self.child.stdout.read(int(n))
        deals=self.child.stdout.read(int(d))
        owner=decode(g,"guard")[0][3]
        atomic(folder/"guard.tsv",g)
        atomic(folder/"deals.tsv",deals)
        t=x.t if self.fresh_bar else x.t-60
        positions=[["position",501,500,1,1,1,float(volume),float(entry),float(sl),float(tp),0,0,x.t*1000]] if float(volume)>0 else []
        if mode in ("improve","adverse"):
            self.bid=2498.92 if mode=="improve" else 2500.50
            frame(folder,"ticks",["ticks","21.1",owner,"XAUUSD","recorded",stamp*1000-100,stamp*1000],
                    [[stamp*1000,0,self.bid,self.bid+.04,6]])
        account(folder,stamp,account=owner,server="Exness-MT5Trial14" if self.learn else "Exness-MT5TrialTest",terminal_trade=int(allowed),
                ask=self.bid+.04,bid=self.bid,equity=float(equity),rows=positions)
        frame(folder,"bars",["bars","21.1",owner,"XAUUSD","M1",t,stamp],
              x.recent if self.fresh_bar else x.recent[:-1])
        frame(folder,"fees",["fees","21.1",owner,"XAUUSD",stamp,stamp,5,.1,7,0])
        frame(folder,"calendar",["calendar","21.1",owner,stamp,0,stamp-86400,stamp+7*86400,"USD"],
              [[1,10,x.t+7200,0,0,3,1,"example","Example","-","-","-","-",0,0]])
        x.app.timers.pop("deals",None)
        x.app.observe()

    def step(self,mode="ok",seconds=1):
        self.case.clock.return_value+=seconds
        self.feed(mode)

    def run(self,scenario):
        dynamic=scenario=="learn_size"
        all_frames=dynamic or scenario=="learn_frames"
        period={"learn_size":60,"learn_frames":60,"frame_m5":5,"frame_m15":15,"frame_m30":30,"frame_h1":60}.get(scenario,1)
        multi=period>1
        if multi:
            from sample import aligned
            # Keep the last minute back until after the approval handshake.
            if period>5:
                self.case.t=self.case.t//86400*86400+12*3600
            n=800*period
            total=n+{5:23,15:20,30:5,60:10}[period]
            minutes=list(aligned(total,self.case.t-total*60))[-n:]
            self.case.recent=minutes[-4000:]
        self.learn=dynamic or scenario in ("learn","learn_frames")
        self.case.setUp()
        x=self.case.app
        adjust=scenario in ("improve","adverse")
        if adjust or multi:
            from test_quotes import path_for
            self.case.historical=[list(b) for b in self.case.historical]
            for i,b in enumerate(self.case.historical):
                b[5]=4
                if multi:
                    b[0]=self.case.t-6*86400-(len(self.case.historical)-i)*60*period
                    b.append(period)
            with x.market.db:
                if multi and len(minutes)>4000:
                    x.market._insert(x.src,"bars",[tuple(b) for b in minutes[:-4000]],self.case.t)
                x.market.db.executemany("INSERT INTO ticks VALUES(?,?,?,?,?,?)",
                        [(x.src,*q) for b in self.case.historical for q in path_for(b,b[4]>b[1])])
            if multi:
                q=x.request("profile",dict(x.profile,minutes=period,adaptive=True,rr=1.4,stop=.5 if dynamic else None))
                x.apply(q["confirm"]["nonce"])
                assert not x.d["enabled"] and x.profile["minutes"]==period
                if all_frames:
                    x._focus(1)
                    assert x.profile["minutes"]==1
            else:
                x.profile.update(adaptive=True,rr=1.4)
        if self.learn:
            from engine import research,demo_learning
            import threading
            from unittest.mock import patch
            def proposer(*args):
                return dict(title="Tín hiệu học Demo",formula="close-open",hypothesis="Nến đã đóng",
                            experiment="return bars.map(b=>b[4]-b[1]);")
            from engine import frames
            for m in (frames.MINUTES if all_frames else (1,)):
                spec=dict(x.account,profile=x.frames.profiles[m])
                data=self.case.historical[-1500:]
                if all_frames:
                    data=list(aligned(1200))
                    for idx,row in enumerate(data):
                        row[0]=self.case.t-120*86400-(len(data)-idx)*60*m
                        if m>1:
                            row.append(m)
                exercise=research.explore(data,spec,"Mẫu","",[],x.observed,threading.Event(),lambda *_:None,
                                           proposer=proposer,archive=x.j.archive)
                with patch("engine.research.now",return_value=self.case.t-3):
                    research.save_idea(x.j,x.src,m,exercise)
            x.next_scan=True
            x._portfolio()
            assert not x.live and not x.offer and x.eligible() and not x.eligible(learning=True)
            if all_frames:
                menu=x.state()["frame_demo"]
                q=x.request("learn_frames",dict(minutes=list(frames.MINUTES),reviewed=True,revision=menu["revision"]))
            else:
                q=x.request("learn_demo",dict(reviewed=True))
        else:
            terms=self.case.qualify()
            q=x.request("activate",dict(terms,reviewed=True))
        assert self.sent==self.closed==0 and not x.d["enabled"]
        assert not (self.case.folder/"permit.tsv").exists()
        assert q["confirm"]["detail"]["profile"]==x.profile
        assert q["confirm"]["detail"]["model"]==x.router.choice["model"]
        x.apply(q["confirm"]["nonce"],q["nativeApproval"])
        self.step()
        assert x.d["proof"]["accepted"] and not x.d["pending"] and x.guard["paused"]
        if dynamic:
            # Emulate a bundle containing the owner's consent for this existing session only.
            assert x.d["proof"].pop("auto_lot") is False  # 2310 predates the toggle.
            scope=demo_learning.resume_scope(x.d)
            x.control.persist()
            x.receipt["sizing"]=x.control.size_scope=x.terminal.size_scope=scope
            assert x.state()["frame_demo"]["auto_lot"]
        x._portfolio()
        assert self.sent==0 and not (self.case.folder/"intent.tsv").exists()
        self.fresh_bar=True
        self.step()
        assert x.guard["history"] and not x.guard["paused"] and x.guard["flat"]
        if all_frames:
            # A single Trial14 session and one EA. The focused tab stays M1, H1 wins.
            def select(policy,rows):
                return [-policy["threshold"]*(2.5 if frames.span(policy)==3600 else 1.01)]
            with patch("engine.demo_frames.scores",side_effect=select):
                self.case.reviewed_signal(share=85 if dynamic else None)
            assert len(x.frame_book.active)==5 and x.profile["minutes"]==1
            assert x.j.db.execute("SELECT count(*) FROM trade_checks WHERE stage='entry'").fetchone()[0]==1
        else:
            self.case.reviewed_signal()
        assert x.d["pending"] and x.d["pending"]["side"]==-1
        if multi:
            order_fields=read_bytes(self.case.folder/"intent.tsv",2048).strip().split(b"\t")
            assert len(order_fields)==(21 if dynamic else 15) and float(order_fields[13])==period and float(order_fields[14])==1.4
            assert x.d["pending"]["profile"]==x.frames.profiles[period]
            paper=json.loads(x.j.db.execute("SELECT payload FROM signals WHERE book='pair' AND status='open'").fetchone()[0])
            assert len(x._rows(x.account,800,period))==800 and x._rows(x.account,800,period)[-1][10]==period
            assert paper["signal"]+period*60==self.case.t and paper["deadline"]-paper["opened"]==period*480000
        volume=x.d["pending"]["volume"]
        if self.learn:
            assert x.guard["learning"] and (volume>x.account["minimum"] if dynamic else volume==x.account["minimum"]) and not x.live["ok"] and not x.offer
        if dynamic:
            plan=x.d["pending"]
            assert plan["sizing"]["share"]==85 and plan["risk"]<=float(order_fields[17])
            assert order_fields[15]==b"learn-size-v1" and order_fields[16].decode()==x.d["proof"]["version"]
        self.step(scenario if scenario in ("partial","reject") else "ok",seconds=4 if scenario=="expired" else 1)
        if scenario in ("reject","expired"):
            self.step()
            assert not self.sent and not self.closed and not x.d["pending"]
            row=demo_rows(x.j,x.src)[0]
            assert row["status"]=="rejected"
            assert row["history"][-1]["gate"]==("expired" if scenario=="expired" else "margin")
            return
        assert self.sent==1 and not self.closed
        assert not x.d["pending"] and x.guard["owned"]==[500] and x.account["positions"][0]["sl"]>0
        opened=demo_rows(x.j,x.src)
        assert len(opened)==1 and opened[0]["filled"]==volume/(2 if scenario=="partial" else 1)
        self.step()
        assert self.sent==1 and self.closed==0
        if adjust:
            before=x.account["positions"][0]
            assert before["tp"]<before["entry"]<before["sl"]
            assert before["entry"]-before["tp"]>=1.4*(before["sl"]-before["entry"])-1e-8
            self.step(scenario)
            x._portfolio()
            manage=read_bytes(self.case.folder/"manage.tsv",2048).strip().split(b"\t")
            assert len(manage)==16 and manage[11]==b"tighten"
            self.step(scenario)
            x._portfolio()
            after=x.account["positions"][0]
            assert after["sl"]<before["sl"] and after["tp"]<before["entry"]
            if scenario=="improve":
                assert after["tp"]<before["tp"] and after["sl"]<before["entry"]
            else:
                assert after["tp"]>before["tp"] and after["sl"]>before["entry"]
            edits=demo_rows(x.j,x.src)[0]["protection"]
            assert [e["phase"] for e in edits]==["tighten","confirmed"]
            assert edits[-1]["target_tp"]==after["tp"] and edits[-1]["target"]==after["sl"]
        if scenario in ("lost_sl","lost_tp"):
            self.step(scenario)
        elif scenario=="threshold":
            self.step("threshold")
        elif scenario=="chat":
            q=x.message("Đóng toàn bộ vị thế của AI.")
            assert q["confirm"]["action"]=="close" and not (self.case.folder/"halt.tsv").exists()
            x.apply(q["confirm"]["nonce"])
            assert not x.stop_request["done"] and x.d["paused"]
            self.step()
        else:
            if scenario=="offline":
                self.step("offline")
                assert not x.state()["safety"]["protected"]
            x.stop()
            assert x.stop_request and not x.stop_request.get("done")
            if scenario in ("offline","denied"):
                self.step(scenario)
                assert self.closed==0 and x.account["positions"] and not x.stop_request.get("done")
                assert x.protection_warning and not x.state()["safety"]["active"]
            self.step()
        assert self.sent==1 and self.closed==1
        self.step()
        self.step()
        assert self.sent==1 and self.closed==1
        assert x.guard["flat"] and x.guard["history"] and not x.account["positions"]
        records=demo_rows(x.j,x.src)
        assert len(records)==1 and records[0]["status"]=="closed" and len(records[0]["fills"])==2
        r=report(x.j,x.src,"all")
        assert r["demo"]["trades"]==1 and r["demo"]["open"]==0 and r["demo"]["unknown"]==0
        assert abs(r["demo"]["net"]+opened[0]["filled"]*7)<.001
        assert not x.state()["safety"]["active"]
        if scenario=="threshold":
            assert "drawdown" in x.d["locks"]
        elif scenario in ("lost_sl","lost_tp"):
            assert "sl" in x.d["locks"]
        elif scenario=="chat":
            assert x.d["paused"] and x.stop_request["ack"] and x.stop_request["done"]
        else:
            assert "emergency" in x.d["locks"] and x.stop_request["ack"] and x.stop_request["done"]
        assert x.j.control()["locks"]==x.d["locks"]
        if self.learn:
            assert records[0]["learning"] and records[0]["analysis"]["verdict"]=="consistent"
            assert demo_learning.feedback(x.j,x.src,period,-1)["n"]==1
            if all_frames:
                assert records[0]["profile"]["minutes"]==60 and demo_learning.feedback(x.j,x.src,1,-1)["n"]==0
            assert not x.j.trials(x.src) and not x.j.db.execute("SELECT 1 FROM windows").fetchone()


if __name__=="__main__":
    cases=sys.argv[1:] or ["learn","learn_frames","learn_size","normal","partial","reject","lost_sl","lost_tp","frame_m5","frame_m15","frame_m30","frame_h1","improve","adverse","threshold","offline","denied","chat","expired"]
    for case in cases:
        link=Wire()
        try:
            link.run(case)
        finally:
            link.close()
    print(json.dumps(dict(scope="simulated-terminal",cases=cases)))
