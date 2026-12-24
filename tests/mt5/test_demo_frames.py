"""Exercise the signed user flow on fictitious quotes. No live folders or network."""
import json
import time
import threading
import unittest
from unittest.mock import patch
from engine import frames, demo_learning, demo_frames, providers, research, safety, trade_review
from engine.safeio import digest
import test_demo_learning as legacy
from sample import aligned


class FrameLearning(unittest.TestCase):
    feed=legacy.LearningSession.feed
    request=legacy.LearningSession.request
    activate=legacy.LearningSession.activate

    @classmethod
    def setUpClass(cls):
        legacy.LearningSession.setUpClass.__func__(cls)
        cls.t=cls.t//86400*86400+12*3600
        cls.recent=list(aligned(800,cls.t-800*60))
        cls.historical=list(aligned(2700,cls.t-6*86400-2700*60))

    def setUp(self):
        legacy.LearningSession.setUp(self)
        x=self.app
        self.bars={1:self.recent}
        def proposal(*args):
            return dict(title="Khung giả",formula="close-open",hypothesis="Độ dốc",
                        experiment="return bars.map(b=>b[4]-b[1]);")
        for m in frames.MINUTES[1:]:
            data=list(aligned(1200))
            for i,row in enumerate(data):
                row[0]=self.t//(60*m)*(60*m)-(1200-i)*60*m
                row.append(m)
            self.bars[m]=data[-800:]
            train=[list(r) for r in data]
            for row in train:
                row[0]-=120*86400
            spec=dict(x.account,profile=x.frames.profiles[m])
            result=research.explore(train,spec,"Giả","",[],x.observed,threading.Event(),lambda *_:None,
                              proposer=proposal,archive=x.j.archive)
            self.assertTrue(result["exploration"]["valid"])
            with patch("engine.research.now",return_value=self.t-10):
                research.save_idea(x.j,x.src,m,result)
        x._rows=lambda a,n=6000,minutes=None:self.bars[minutes or x.profile["minutes"]][-n:]
        x.next_scan=True
        x._portfolio()

    def choose(self,minutes=frames.MINUTES):
        x=self.app
        menu=x.state()["frame_demo"]
        return x.request("learn_frames",dict(minutes=list(minutes),reviewed=True,revision=menu["revision"]))

    def approve(self,minutes=frames.MINUTES):
        x=self.app
        q=self.choose(minutes)
        x.apply(q["confirm"]["nonce"],q["nativeApproval"])
        self.feed(x.d["session"],x.d["proof"]["version"])
        self.assertEqual([int(k) for k in x.d["proof"]["frames"]],list(minutes))
        self.assertTrue(x.d["proof"]["accepted"])

    def test_chat_learning_answer_and_reviewed_profile(self):
        self.approve()
        x=self.app
        x._focus(5)
        x.message("Tại sao bạn không vào lệnh Demo thử ? chưa có tín hiệu hay sao ?")
        answer=x.memory.find()[-1]["text"]
        self.assertIn("M5",answer)
        self.assertIn("không chặn",answer)
        self.assertNotIn("chat",x.pending)
        self.assertEqual(x.message("Tắt Demo M5")["draftFrames"],[1,15,30,60])
        self.assertTrue(x.message("Bật theo dõi tick")["draftTick"])
        self.assertFalse(x.d["paused"])
        old=x.d["base"],x.d["session"],x.d["proof"]["frame_approval"]
        confirm=x.message("Đặt RR 2,45 M5")["confirm"]
        self.assertFalse(x.d["paused"])
        x.apply(confirm["nonce"])
        self.assertTrue(x.d["paused"])
        self.assertEqual(x.frames.profiles[5]["rr"],2.45)
        self.assertEqual(old,(x.d["base"],x.d["session"],x.d["proof"]["frame_approval"]))
        self.assertFalse(demo_frames.reopen(x.j,x.account,x.d,x.frames.profiles))
        self.assertFalse((self.folder/"intent.tsv").exists())

    def test_size_permission_is_explicit_archived_and_reversible(self):
        from engine import sizing
        x=self.app
        self.approve()
        self.assertFalse(x.state()["frame_demo"]["auto_lot"])
        self.assertTrue(x.message("Bật AI chọn lot")["draftLot"])
        def change(on):
            return x.request("learn_frames",dict(minutes=list(frames.MINUTES),reviewed=True,
                revision=x.state()["frame_demo"]["revision"],auto_lot=on))
        with self.assertRaises(safety.Denied):
            change(True)
        path=self.folder/"guard.tsv"
        path.write_bytes(path.read_bytes().replace(b"learn-v1",b"learn-size-v1"))
        x.observe()
        before=x.d["session"],x.d["base"],x.d["peak"]
        q=change(True)
        self.assertTrue(q["confirm"]["detail"]["auto_lot"])
        self.assertFalse(sizing.enabled(x.d))
        x.apply(q["confirm"]["nonce"],q["nativeApproval"])
        self.assertTrue(sizing.enabled(x.d))
        with patch.dict(x.d["proof"],{"auto_lot":False}):
            self.assertFalse(demo_frames.reopen(x.j,x.account,x.d,x.frames.profiles))
        self.assertFalse(x.message("Tắt AI chọn lot")["draftLot"])
        q=change(False)
        x.apply(q["confirm"]["nonce"],q["nativeApproval"])
        self.assertFalse(sizing.enabled(x.d))
        self.assertEqual(before,(x.d["session"],x.d["base"],x.d["peak"]))
        self.assertFalse((self.folder/"intent.tsv").exists())

    def test_chat_pause_resume_and_stop(self):
        self.approve()
        x=self.app
        x.apply(x.message("Tắt vào lệnh Demo")["confirm"]["nonce"])
        self.assertTrue(x.d["paused"])
        x._portfolio()  # Refresh preflight after the first EA acknowledgement.
        x.apply(x.message("Bật Demo")["confirm"]["nonce"])
        self.assertFalse(x.d["paused"])
        x.apply(x.message("Tắt Demo")["confirm"]["nonce"])
        restore=x.message("Bật Demo")["confirm"]
        x.stop()
        with self.assertRaises(safety.Denied):
            x.apply(restore["nonce"])
        self.assertIn("emergency",x.d["locks"])
        self.assertFalse((self.folder/"intent.tsv").exists())

    def test_handover_binds_previous_session_and_keeps_owner_pause(self):
        x=self.app
        self.approve()
        scope=demo_learning.resume_scope(x.d)
        x.receipt=dict(x.receipt,protection="5a"*32,resume=scope)
        self.assertTrue(demo_learning.build_allowed(x))
        book=demo_frames.reopen(x.j,x.account,x.d,x.frames.profiles)
        self.assertEqual(sorted(book),list(frames.MINUTES))
        x.next_scan=True
        with patch("engine.demo_frames.scores",return_value=[0.]):
            x._portfolio()
        self.assertIn("\trun\t",(self.folder/"run.tsv").read_text())
        self.assertFalse(x.state()["frame_demo"]["upgrade"])
        self.assertEqual(scope,demo_learning.resume_scope(x.d))
        self.assertFalse((self.folder/"intent.tsv").exists())
        for obj,key,bad in ((x.receipt,"resume",None),(x.d,"session","changed"),(x.d,"caps",{}),
                            (x.d["proof"],"accepted",False),(x.d["proof"],"lot",.02),
                            (x.account,"environment","real"),(x.account,"account","changed"),
                            (x.router.choice,"model","different")):
            with patch.dict(obj,{key:bad}):
                self.assertFalse(demo_learning.build_allowed(x),key)
        x.control.pause(True)
        x._portfolio()
        self.assertIn("\tpause\t",(self.folder/"run.tsv").read_text())

    def outage(self):
        from sample import frame
        self.clock.return_value+=1
        frame(self.folder,"status",["status","21.1",self.clock.return_value,"offline"])
        self.app.observe()
        self.app._portfolio()

    def recover(self):
        from sample import frame
        def snapshot(folder,name,header,rows=()):
            if name=="guard":
                header[24]=self.t-2  # Same EA process throughout the outage.
            return frame(folder,name,header,rows)
        self.clock.return_value+=2
        with patch("test_terminal.frame",side_effect=snapshot):
            self.feed(self.app.d["session"],self.app.d["proof"]["version"])

    def test_reconnect_keeps_grant_waits_for_fresh_pair_then_runs_without_replay(self):
        x=self.app
        self.approve()
        before=digest([x.d[k] for k in ("proof","session","epoch","caps","base")])
        self.outage()
        self.assertTrue(x.state()["safety"]["link"])
        self.assertTrue(x.d["gap"])
        self.assertEqual(x.state()["safety"]["approved_frames"],list(frames.MINUTES))
        self.outage()
        self.assertEqual(int((self.folder/"reader.run").read_text()),self.clock.return_value)
        with patch("engine.demo_frames.scores",return_value=[0.]) as score:
            self.recover()
            x._portfolio()
            self.assertIn("\tpause\t",(self.folder/"run.tsv").read_text())
            x.observe()
            x._portfolio()
            self.assertFalse(score.called)
            self.recover()
            x._portfolio()
            self.assertIn("\trun\t",(self.folder/"run.tsv").read_text())
            self.assertTrue(score.called)
            self.assertFalse(x.state()["safety"]["link"])
        self.assertTrue(x.state()["safety"]["active"])
        self.assertEqual(before,digest([x.d[k] for k in ("proof","session","epoch","caps","base")]))
        self.assertFalse((self.folder/"intent.tsv").exists())
        self.assertNotEqual((x.alert or {}).get("title"),"MT5 mất kết nối.")

    def test_recovery_never_undoes_owner_pause_or_emergency(self):
        x=self.app
        self.approve()
        x._pause(True)
        self.outage()
        self.recover()
        self.recover()
        x._portfolio()
        self.assertTrue(x.d["paused"])
        self.assertIn("\tpause\t",(self.folder/"run.tsv").read_text())
        x.control.halt()
        self.outage()
        self.recover()
        self.recover()
        x._portfolio()
        self.assertIn("emergency",x.d["locks"])
        self.assertFalse(x.state()["safety"]["active"])

    def test_silent_gap_rechecks_without_resetting_view(self):
        x=self.app
        self.approve()
        epoch=x.market_epoch
        self.clock.return_value+=9
        self.recover()
        self.assertTrue(x.link.message)
        self.recover()
        self.recover()
        self.assertFalse(x.link.message)
        self.assertEqual(x.market_epoch,epoch)
        self.assertFalse(x.d["locks"])

    def test_guard_only_drop_cancels_review_and_waits_for_matching_account(self):
        x=self.app
        self.approve([5])
        with patch("engine.demo_frames.scores",return_value=[1.]),patch("engine.qwen.respond",
                return_value=('{"verdict":"consistent","note":"Hợp lệ trong mẫu giả."}',dict(version="v1"))):
            x._portfolio()
            x.pending["entry"].result(timeout=2)
        q=x.reviews_ai.current
        (self.folder/"guard.tsv").unlink()
        x.observe()
        self.assertTrue(q["cancel"].is_set())
        x._finished()
        self.feed(server="Exness-MT5Trial17")
        x._portfolio()
        self.assertFalse(x.state()["safety"]["active"])
        self.recover()
        self.recover()
        x._portfolio()
        self.assertFalse(x.reviews_ai.current)
        self.assertFalse((self.folder/"intent.tsv").exists())
        self.assertFalse(x.d["locks"])

    def test_frame_diagnostics_use_executed_policy_and_latest_closed_signal(self):
        x=self.app
        self.approve([5,30])
        with patch("engine.demo_frames.scores",return_value=[.12345]):
            x._portfolio()
        guide=x.state()["frame_demo"]["diagnostics"]
        self.assertEqual(set(guide),{5,30})
        self.assertEqual(guide[5]["score"],.12345)
        self.assertEqual(guide[5]["threshold"],x.frame_book.active[5]["policy"]["threshold"])
        self.assertEqual(guide[5]["style"],x.frame_book.active[5]["policy"]["style"])
        self.assertIn("dưới",guide[5]["reason"])
        from engine.learning import moving_averages
        self.assertEqual(moving_averages(dict(kind="factor",source="close-open")),[])
        self.assertEqual(moving_averages(dict(kind="ridge",source="close-open",weights=[0,1,.2,0,0,0,0,0])),["EMA 20"])
        self.assertEqual(moving_averages(dict(kind="q",source="ema(close,8)-ema(close,34)")),["EMA 8","EMA 34"])
        self.assertEqual(moving_averages(dict(kind="council",source="ema(close,13)",members={
            "a":dict(expr="sma(close,5)-ema(close,89)"),"b":dict(expr="ema_gap_atr")})),["EMA 20","EMA 89","SMA 5"])

    def test_all_require_native_approval_and_exact_profiles(self):
        x=self.app
        menu=x.state()["frame_demo"]
        self.assertEqual(len(menu["choices"]),5)
        self.assertFalse(menu["approved"])
        for malformed in ([],[True],[5,5],[10],[1,2,5],[1,60.0]):
            with self.assertRaises(safety.Denied):
                self.choose(malformed)
        q=self.choose()
        with self.assertRaises(safety.Denied):
            x.apply(q["confirm"]["nonce"])
        self.assertFalse((self.folder/"permit.tsv").exists())
        q=self.choose()
        x.frames.profiles[15]["rr"]=1.8
        with self.assertRaises(safety.Denied):
            x.apply(q["confirm"]["nonce"],q["nativeApproval"])
        self.assertFalse(x.d["enabled"])

    def test_change_from_2112_retains_session_and_approved_peak(self):
        x=self.app
        self.activate()
        x.receipt=dict(x.receipt,protection="5a"*32)
        x.d["peak"]=x.d["lifetime_peak"]=12000.
        x.control.persist()
        x._portfolio()
        self.assertTrue(x.runtime_blockers)
        prior={k:x.d[k] for k in ("session","base","day_base","peak","lifetime_peak","caps")}
        previous=(self.folder/"permit.tsv").read_bytes()
        binding=x.d["proof"]["version"]
        self.approve()
        self.assertEqual(binding,x.d["proof"]["version"])
        self.assertEqual(prior,{k:x.d[k] for k in prior})
        self.assertEqual(previous,(self.folder/"permit.tsv").read_bytes())
        self.assertFalse((self.folder/"intent.tsv").exists())
        self.assertEqual(x.receipt["protection"],x.d["proof"]["build"])
        self.assertEqual(x.state()["frame_demo"]["approved"],list(frames.MINUTES))
        self.assertFalse(x.d["locks"])

    def test_one_analysis_at_a_time_and_correct_frame_protection(self):
        x=self.app
        self.approve()
        response='{"verdict":"consistent","note":"Tín hiệu phù hợp trong tình huống giả."}'
        def evaluate(policy,rows):
            return [.93 if policy["profile"]["minutes"]==15 else .45]*len(rows)
        with patch("engine.demo_frames.scores",side_effect=evaluate),patch("engine.qwen.respond",
             return_value=(response,dict(model="fixture",version="v1"))) as api:
            x._portfolio()
            self.assertFalse((self.folder/"intent.tsv").exists())
            x.pending["entry"].result(timeout=2)
            x._finished()
            x._portfolio()
            self.assertEqual(api.call_count,1)
            f=json.loads(api.call_args[0][0].split("\n")[-1])
            self.assertEqual(f["minutes"],15)
            self.assertEqual(f["feedback"]["n"],0)
            self.assertTrue(f["training"]["simulated"])
            self.assertFalse(f["training"]["independent"])
            self.assertGreater(f["training"]["total"],0)
            self.assertIn("macd_hist_atr",f["indicators"])
            self.assertFalse(any(k in api.call_args[0][0] for k in (x.src,x.account["account"],"2500.04","close-open")))
        packet=(self.folder/"intent.tsv").read_text().strip().split("\t")
        self.assertEqual(packet[13],"15")
        self.assertEqual(float(packet[9]),x.account["minimum"])
        row=json.loads(x.j.db.execute("SELECT payload FROM signals WHERE book='demo'").fetchone()[0])
        self.assertEqual(row["profile"]["minutes"],15)
        self.assertLess(row["sl"],row["price"])
        self.assertGreater(row["tp"],row["price"])
        self.assertEqual(x.j.db.execute("SELECT count(*) FROM trade_checks WHERE stage='entry'").fetchone()[0],1)
        self.assertEqual(x.j.db.execute("SELECT count(*) FROM signals WHERE book='pair'").fetchone()[0],5)
        self.assertFalse(x.j.trials(x.src))
        self.assertEqual(x.state()["frame_demo"]["current"],15)
        self.assertEqual(row["strategy"],x.d["strategy"])
        with self.assertRaises(safety.Denied):
            self.choose([1])

    def test_opposing_close_scores_fail_closed_and_are_never_requeued(self):
        x=self.app
        self.approve([5,15])
        def cross(policy,rows):
            return [(-1 if policy["profile"]["minutes"]==15 else 1)*policy["threshold"]*1.5]
        with patch("engine.demo_frames.scores",side_effect=cross),patch("engine.demo_context.rank",side_effect=[1.5,1.41]), \
                patch("engine.qwen.respond") as api:
            x._portfolio()
            self.assertIsNone(x.reviews_ai.current)
            self.assertFalse(api.called)
            x.frame_book.last.clear()
            x._portfolio()
            self.assertFalse(api.called)
        rows=x.j.db.execute("SELECT payload FROM signals WHERE book='pair'").fetchall()
        self.assertEqual(len(rows),2)
        for raw, in rows:
            p=json.loads(raw)
            self.assertIn("trái hướng",p["reason"])
            self.assertEqual(p["status"],"skipped")
        self.assertFalse((self.folder/"intent.tsv").exists())

    def test_paper_ledgers_never_enter_execution_queue_even_if_primary_or_last(self):
        x=self.app
        self.approve([5])
        with patch("engine.demo_frames.scores",return_value=[0]),patch("engine.forward.scores",return_value=[1.]),patch("engine.qwen.respond") as api:
            x._portfolio()
            x._portfolio()
            def virtual():
                return [json.loads(v) for v, in x.j.db.execute("SELECT payload FROM signals WHERE book='practice'")]
            data=virtual()
            self.assertEqual(sorted(p["costs"]["profile"]["minutes"] for p in data),[1,15,30,60])
            self.assertTrue(all(p.get("paper_only") and p["status"]=="open" for p in data))
            p=data[0]
            x.reviews_ai.start(x,p,[],self.t)
            self.assertIsNone(x.reviews_ai.current)
            x._pause(True)
            x._portfolio()
            self.assertEqual(len(virtual()),5)
            self.assertEqual(set(x.j.db.execute("SELECT DISTINCT book FROM outcomes")),{("practice_A",),("practice_B",)})
            self.assertFalse(api.called)
            self.assertFalse((self.folder/"intent.tsv").exists())
            self.assertFalse(x.j.db.execute("SELECT 1 FROM trade_checks").fetchone())
            self.assertTrue(all(v["paper_only"] for v in x.frames.views(x)))
            from engine import experience
            p=next(item for item in virtual() if item["costs"]["profile"]["minutes"]==1)
            with x.j.db:
                x.j.db.execute("INSERT INTO practice_reviews VALUES(?,?,?,?,?,?,?)",
                               (x.src,p["id"],1,p["created"],"abstain","Không thuận.",p["created"]))
            ts=p["opened"]+1000
            px=p["B"]["sl"]-2
            x.practice.update(x.account,[(ts,0,px,px+.2,6)])
            self.assertEqual(x.frame_book.practice_view(x)[1]["losses"],1)
            clock=max(int(time.time()),(ts//1000-p["offset"]))+60
            facts=dict(minutes=1,side=1,body_atr=p["body_side"],spread_atr=.1,
                       ema_gap_atr=.4,move_3_atr=.2,range_atr=1.4,rsi=.6,strength=1.2)
            facts["setup"]=experience.setup(facts)
            feedback,memory=experience.context(x.j,x.src,facts,clock)
            self.assertEqual(feedback["n"],0)
            self.assertEqual(memory["lessons"]["paper"]["losses"],1)
            self.assertEqual(memory["lessons"]["paper"]["abstain"]["losses"],1)
            with x.j.db:
                x.j.db.execute("UPDATE practice_reviews SET finished=?",(clock+1,))
            _,later=experience.context(x.j,x.src,facts,clock)
            self.assertNotIn("abstain",later["lessons"]["paper"])
            self.assertFalse(x.j.db.execute("SELECT 1 FROM outcomes WHERE book='demo'").fetchone())

    def test_unchecked_frame_keeps_ai_research_and_its_owner_queue(self):
        x=self.app
        self.approve()
        old=x.j.task("Mẫu một phút",True,1)
        x.active=x.j.next_task()
        x.active_src=x.src
        x.cancel=threading.Event()
        self.approve([5,60])
        self.assertFalse(x.cancel.is_set())
        self.assertEqual(x.j.next_task()["id"],old)
        x.active=None
        x.frames.cursor=1
        with patch.object(x,"_test_window",return_value=dict(size=1200,ready=True,last_close=1)):
            self.assertEqual(x.frames.pick(x,0),1)
        self.assertEqual([v["minutes"] for v in x.frames.views(x) if v["paper_only"]],[1,15,30])
        x._focus(15)
        task=x.owner_task("Học từ những lần đảo chiều")
        self.assertEqual(x.j.db.execute("SELECT minutes FROM tasks WHERE id=?",(task,)).fetchone()[0],15)
        x._pause(True)
        x.frames.cursor=15
        with patch.object(x,"_test_window",return_value=dict(size=1200,ready=True,last_close=1)):
            self.assertEqual(x.frames.pick(x,0),15)
        self.assertFalse((self.folder/"intent.tsv").exists())

    def test_virtual_ai_cannot_authorize_even_after_reenable(self):
        x=self.app
        self.approve([5,15,30,60])
        with patch("engine.demo_frames.scores",return_value=[0]),patch("engine.forward.scores",return_value=[1.]):
            x._portfolio()
        r=x.reviews_ai
        self.assertEqual(list(r.paper_queue),[1])
        t=r.paper_queue[1][0]
        with patch("engine.qwen.respond",return_value=('{"verdict":"consistent","note":"Tín hiệu giả lập hợp lệ."}',{})) as api:
            self.assertTrue(r.next_paper(x,t))
            self.assertFalse(r.next_paper(x,t))
            x.pending["practice"].result(3)
            prompt=api.call_args[0][0]
            self.assertIn("Chỉ nghiên cứu tín hiệu giả lập",prompt)
            self.assertIn('"paper_only":true',prompt)
            self.assertNotIn("auto_size",prompt)
            self.assertNotIn(x.d["session"],prompt)
            self.approve()
            x._finished()
            self.assertEqual(api.call_count,1)
        self.assertEqual(x.frame_book.practice_view(x)[1]["review"]["state"],"consistent")
        self.assertFalse(r.current or r.ticket)
        self.assertIsNone(r.resolve(x,True,t+1))
        self.assertFalse(x.j.db.execute("SELECT 1 FROM trade_checks").fetchone())
        self.assertFalse((self.folder/"intent.tsv").exists())

    def test_paper_ai_all_periods_and_priority(self):
        x=self.app
        self.approve()
        x._pause(True)
        with patch("engine.forward.scores",return_value=[1.]):
            x._portfolio()
        r=x.reviews_ai
        self.assertEqual(sorted(r.paper_queue),list(frames.MINUTES))
        t=r.paper_queue[1][0]
        with patch.dict(x.settings,research=False):
            self.assertFalse(r.next_paper(x,t))
        with patch.object(r,"current",{"busy":True}):
            self.assertFalse(r.next_paper(x,t))
        with patch("engine.qwen.respond",return_value=('{"verdict":"abstain","note":"Nhiễu nên đứng ngoài."}',{})) as api:
            for _ in frames.MINUTES:
                self.assertTrue(r.next_paper(x,t))
                x.pending["practice"].result(3)
                x._finished()
            self.assertFalse(r.next_paper(x,t))
            self.assertEqual(api.call_count,5)
        self.assertTrue(all(item["review"]["state"]=="abstain" for item in x.frame_book.practice_view(x).values()))
        self.assertFalse(x.j.db.execute("SELECT 1 FROM trade_checks").fetchone())
        self.assertFalse((self.folder/"intent.tsv").exists())

    def test_exact_owner_selection_cold_reopen_and_sealed_evidence(self):
        import copy
        x=self.app
        self.approve([5,60])
        d=safety.Safety(x.j).data
        book=demo_frames.reopen(x.j,x.account,d,x.frames.profiles)
        self.assertEqual(sorted(book),[5,60])
        c=book[5]
        self.assertTrue(demo_learning.authorized(d,demo_frames.spec_for(x.account,c),c))
        self.assertFalse(demo_learning.authorized(d,x.account,c))
        self.assertFalse(demo_learning.authorized(d,demo_frames.spec_for(x.account,book[60]),book[60]))
        for field,value in (("environment","real"),("server","Exness-MT5Trial17"),("minimum",.02)):
            self.assertFalse(demo_frames.reopen(x.j,dict(x.account,**{field:value}),d,x.frames.profiles))
        for key in ("strategy","training","ref","examples","stop","take"):
            changed=copy.deepcopy(d)
            changed["proof"]["frames"]["5"][key]=None
            self.assertFalse(demo_frames.reopen(x.j,x.account,changed,x.frames.profiles))
        for key in ("news","version","owner","protected","build","frame_approval"):
            changed=copy.deepcopy(d)
            changed["proof"][key]=False
            self.assertFalse(demo_frames.reopen(x.j,x.account,changed,x.frames.profiles))
        x.frames.profiles[60]["rr"]=1.7
        self.assertFalse(demo_frames.reopen(x.j,x.account,d,x.frames.profiles))
        self.assertFalse((self.folder/"intent.tsv").exists())

    def test_owner_pause_and_profile_change_cannot_silently_modify_permission(self):
        x=self.app
        self.approve([5])
        x._pause(True)
        x._portfolio()
        self.assertFalse(x.reviews_ai.current)
        self.approve([5,15])
        self.assertTrue(x.d["paused"])
        old_break=x.d["proof"]["frame_approval"]
        x._set_profile(x._validate_profile(dict(x.frames.profiles[5],rr=2.0)))
        x._portfolio()
        self.assertFalse(x.live)
        self.assertTrue(x.state()["frame_demo"]["upgrade"])
        self.assertEqual(old_break,x.d["proof"]["frame_approval"])
        with self.assertRaises(safety.Denied):
            x._pause(False)
        with self.assertRaises(safety.Denied):
            self.choose([5])
        self.approve([15])
        self.assertTrue(x.d["paused"])
        self.assertFalse((self.folder/"intent.tsv").exists())

    def test_stale_response_and_owner_stop_never_dispatch_an_old_signal(self):
        x=self.app
        self.approve([15])
        with patch("engine.demo_frames.scores",return_value=[1.]),patch("engine.qwen.respond",
                return_value=('{"verdict":"consistent","note":"Hợp lệ trong mẫu giả."}',dict(version="v1"))):
            x._portfolio()
            x.pending["entry"].result(timeout=2)
        x._finished()
        x._focus(60)
        self.assertEqual(x.frames.selected,60)
        self.assertEqual(x.live["policy"]["profile"]["minutes"],15)
        self.clock.return_value+=46
        x._portfolio()
        self.assertFalse(x.reviews_ai.current)
        self.assertIsNone(x.reviews_ai.ticket)
        self.assertFalse(x.d["pending"])
        self.assertEqual(x.reviews_ai.summary(x)["recent"][15]["state"],"expired")
        self.assertFalse((self.folder/"intent.tsv").exists())

    def test_limits_cover_every_frame_and_the_whole_account(self):
        x=self.app
        self.approve([5,30])
        c=x.frame_book.active[5]
        a=demo_frames.spec_for(x.account,c)
        d=x.d
        strategy=c["policy"]["id"]
        plan=x.control.plan(a,x.guard,strategy,1,2499.,2503.,self.t)
        self.assertEqual(5,plan["profile"]["minutes"])
        with self.assertRaises(safety.Denied):
            x.control.plan(x.account,x.guard,strategy,1,2499.,2503.,self.t)
        # Exercise the planner's second (per-frame) ceiling on a synthetic policy.
        limits=dict(position=.05,total=1.,daily=1.)
        cap=dict(a["profile"],limits=limits)
        d["proof"]["frames"]["5"]["profile"]=cap
        with self.assertRaises(safety.Denied):
            x.control.plan(dict(a,profile=cap),x.guard,strategy,1,2499.,2503.,self.t)
        d["proof"]["frames"]["5"]["profile"]=a["profile"]
        d["caps"]=dict(limits)
        with self.assertRaises(safety.Denied):
            x.control.plan(a,x.guard,strategy,1,2499.,2503.,self.t)
        self.assertFalse((self.folder/"intent.tsv").exists())

    def test_missing_bars_and_disconnected_calendar_never_create_a_ticket(self):
        x=self.app
        self.approve([5,30,60])
        self.bars[5]=self.bars[5][:-1]
        self.bars[30]=self.bars[30][-7:]
        self.bars[60]=[]
        with patch("engine.qwen.respond") as api:
            x._portfolio()
            self.assertFalse(api.called)
            self.assertFalse(x.reviews_ai.current)
            with patch.object(x.calendar,"blocker",return_value="Chờ kiểm tra lịch."):
                x._portfolio()
                self.assertIn("Chờ kiểm tra lịch.",x.runtime_blockers)
                self.assertRaises(safety.Denied,self.choose,[1])
            self.assertFalse(api.called)
        self.assertFalse((self.folder/"intent.tsv").exists())

    def cloud_job(self):
        for _ in range(200):
            q=self.app.router.next_job()
            if q:return q
            time.sleep(.005)
        self.fail("Thiếu yêu cầu giả lập.")

    def test_owner_release_targets_one_stop_only_after_guard_ack(self):
        from engine import recovery
        x=self.app
        self.approve()
        a,g,d=x.account,x.guard,x.d
        t=a["utc"]
        x.control.halt()
        x.control.pause(True)
        prior=demo_learning.resume_scope(d)
        stop=dict(id="1"*32,t=t-1,action="emergency",ack=True,done=True)
        x.stop_request=stop
        x.j.put("last_stop",stop)
        g.update(ack=stop["id"],lock="emergency",paused=True,liquidate=True,beat=t,utc=t,
                 day_base=d["day_base"],peak=d["peak"],last_deal_utc=t-10)
        with patch("engine.recovery.now",return_value=t):
            self.assertTrue(recovery.investigate(x.j,d,a,g,t-60))
        x.receipt=dict(x.receipt,protection="ab"*32,resume=prior,build_time=t)
        path=self.folder/"release.tsv"
        self.assertFalse(recovery.release_stop(x,t))
        x.receipt["release"]=recovery.release_scope(d,stop)
        g["ack"]="2"*32
        self.assertFalse(recovery.release_stop(x,t))
        self.assertFalse(path.exists())
        g["ack"]=stop["id"]
        self.assertFalse(recovery.release_stop(x,t))
        self.assertTrue(path.exists())
        self.assertTrue(d["paused"])
        g.update(lock="ok",liquidate=False,utc=t+1)
        self.assertFalse(recovery.release_stop(x,t+1))
        a["utc"]=t+1
        self.assertTrue(recovery.release_stop(x,t+1))
        self.assertEqual(d["locks"],[])
        self.assertFalse(d["paused"])
        self.assertEqual(prior,demo_learning.resume_scope(d))
        self.assertFalse((self.folder/"intent.tsv").exists())
        x.control.halt()
        x.control.pause(True)
        self.assertFalse(recovery.release_stop(x,t+2))
        self.assertEqual(d["locks"],["emergency"])

    def test_local_change_requires_new_frame_consent(self):
        x=self.app
        self.approve()
        x.router.select(providers.config("ollama","other:test"),"")
        x._portfolio()
        self.assertTrue(x.state()["frame_demo"]["upgrade"])
        self.assertTrue(any("Mô hình đã đổi" in s for s in x.runtime_blockers))
        self.assertNotIn("entry",x.pending)

    def test_busy_cloud_does_not_spend_a_bar_or_start_a_paper_pair(self):
        x=self.app
        self.approve()
        x.router.select(providers.config("deepseek","deepseek-v4-pro",8,1,"max",reconnect=True),"b"*32)
        x.model=x.router.status()
        x.health.success(x.model["version"],time.monotonic())
        epoch=x.d["epoch"]
        def count():
            return x.j.db.execute("SELECT count(*) FROM signals WHERE book='pair'").fetchone()[0]
        with patch("engine.demo_frames.scores",return_value=[1.]),patch("engine.qwen.respond",
                return_value=('{"verdict":"abstain","note":"Chưa đủ dữ liệu."}',dict(version=x.model["version"]))) as api:
            with x.router.line:
                x._portfolio()
                self.assertNotIn("entry",x.pending)
                self.assertFalse(x.frame_book.last)
                self.assertFalse(api.called)
                self.assertEqual(x.d["epoch"],epoch)
                self.assertEqual(count(),0)
                self.assertIn("lượt",x.state()["frame_demo"]["waiting"])
            x._portfolio()
            x.pending["entry"].result(timeout=2)
            x._finished()
            x._portfolio()
            self.assertEqual(api.call_count,1)
            self.assertEqual(count(),5)
            self.assertFalse(x.state()["frame_demo"]["waiting"])
            self.assertFalse((self.folder/"intent.tsv").exists())

    def test_expired_entry_with_actual_outage_waits_for_fresh_probe(self):
        x=self.app
        self.approve([5])
        x.router.select(providers.config("deepseek","deepseek-v4-pro",8,1,"max",reconnect=True),"b"*32)
        x.machine=dict(ac=True,thermal="fair",memory="warning")
        x.model=x.router.status()
        x.health.success(x.model["version"],time.monotonic())
        with patch("engine.demo_frames.scores",return_value=[1.]):
            x._portfolio()
        sent=self.cloud_job()
        x.account["ask"]+=1
        x.account["bid"]+=1
        x._portfolio()
        self.assertIsNone(x.reviews_ai.current)
        x.router.deliver(sent["id"],dict(error="offline",unsent=True))
        error=x.pending["entry"].exception(timeout=2)
        self.assertIsInstance(error,providers.ServiceError)
        self.assertNotIsInstance(error,providers.SignalWithdrawn)
        x._finished()
        x._portfolio()
        self.assertTrue(x.runtime_blockers)
        self.assertEqual(x.reviews_ai.summary(x)["recent"][5]["state"],"expired")
        self.assertFalse(x.router.next_job())
        x._tasks()
        probe=self.cloud_job()
        self.assertIn("probe",x.pending)
        self.assertNotEqual(sent["prompt"],probe["prompt"])
        x.router.deliver(sent["id"],dict(text="Đến muộn",usage=dict(input=99,output=42)))
        self.assertFalse(x.pending["probe"].done())
        x.router.deliver(probe["id"],dict(text="Sẵn sàng",usage=dict(input=23,output=4)))
        x.pending["probe"].result(timeout=2)
        x._finished()
        x._portfolio()
        self.assertFalse(x.runtime_blockers)
        self.assertFalse((self.folder/"intent.tsv").exists())
        self.assertFalse(x.d["pending"])
        self.assertEqual(x.router.usage.view(int(time.time()))["tokens"],27)

    def test_mild_memory_pressure_rechecks_paid_cloud_only_under_owner_terms(self):
        x=self.app
        self.approve([1,5])
        x.router.select(providers.config("deepseek","deepseek-v4-pro",8,1,"max",reconnect=True),"b"*32)
        x.machine=dict(ac=True,thermal="fair",memory="warning")
        x.model=x.router.status()
        x.health.success(x.model["version"],time.monotonic())
        with patch("engine.demo_frames.scores",return_value=[1.]):
            x._portfolio()
        pending=self.cloud_job()
        self.assertIn("entry",x.pending)
        checked=x.health.checked
        # Price moved and the signal expired before its network response.
        x.account["ask"]+=1
        x.account["bid"]+=1
        x._portfolio()
        self.assertIsNone(x.reviews_ai.current)
        expired=x.j.db.execute("SELECT id FROM trade_checks WHERE stage='entry' AND state='expired'").fetchone()[0]
        check=trade_review.detail(x.j,x.src,expired,"entry")
        self.assertIn("Giá",check["expired_reason"])
        self.assertIn("Giá",x.reviews_ai.summary(x)["recent"][check["sample"]["minutes"]]["note"])
        x.router.deliver(pending["id"],dict(text='{"verdict":"consistent","note":"Trễ."}',
                                         usage=dict(input=814,output=1124)))
        self.assertRaises(providers.ServiceError,x.pending["entry"].result,1)
        x._finished()
        self.assertFalse((self.folder/"intent.tsv").exists())
        self.assertEqual(x.health.checked,checked)
        self.assertNotIn("entry",x.health.busy)
        self.assertFalse(x.reviews_ai.ticket)
        x._tasks()
        self.assertNotIn("probe",x.pending)
        self.assertEqual(x.router.usage.view(int(time.time()))["tokens"],1938)
        # A genuinely stale check still requires a new probe, with a visible wait.
        x.health.checked=-1e12
        # Crossing a binary exponent used to round 18 s of remaining time to 19.
        with patch("engine.app.time.monotonic",return_value=65534.002):
            x.health.last_probe=time.monotonic()-42
            x._portfolio()
            self.assertTrue(x.runtime_blockers)
            self.assertEqual(x._model_view()["retry_in"],18)
            self.assertIn(x._model_view()["message"],x.runtime_blockers)
            # The scheduler must read the same clock as last_probe, regardless of system uptime.
            x._tasks()
            self.assertNotIn("probe",x.pending)
        x.health.last_probe=-1e12
        self.assertTrue(x.state()["machine"]["light_cloud"])
        self.assertIn("nghiên cứu nặng",x.research_wait())
        for m in (dict(memory="critical"),dict(thermal="serious"),dict(thermal="critical"),
                  dict(ac=False,battery=17)):
            with patch.dict(x.machine,m):
                x._tasks()
                self.assertNotIn("probe",x.pending)
                self.assertTrue(x._review_blocker())
                self.assertIsNone(x.router.next_job())
        with patch.dict(x.router.choice,reconnect=False):
            x._tasks()
            self.assertFalse(x._light_cloud())
            self.assertIsNone(x.router.next_job())
        x._tasks()
        probe=self.cloud_job()
        self.assertNotEqual(probe["id"],pending["id"])
        self.assertNotEqual(probe["prompt"],pending["prompt"])
        self.assertIn("probe",x.pending)
        self.assertFalse({"explore","study","idea"}.intersection(x.pending))
        x.router.deliver(probe["id"],dict(text="Sẵn sàng",usage=dict(input=21,output=4)))
        x.pending["probe"].result(timeout=1)
        x._finished()
        x._portfolio()
        self.assertFalse(x.runtime_blockers)
        self.assertFalse(x.d["pending"])
        self.assertFalse((self.folder/"intent.tsv").exists())
        self.assertEqual(x.router.usage.view(int(time.time()))["tokens"],1963)
        self.assertTrue((self.folder/"run.tsv").read_text().split("\t")[5]=="run")

    def test_owner_reconfirms_identical_service_only_on_idle_build_change(self):
        from engine import providers
        x=self.app
        self.activate()
        choice=providers.config("deepseek","deepseek-v4-pro",10,1,"max",reconnect=True)
        x.router.choice=choice
        x.router.link=""
        q=dict(choice=choice,link="c"*32)
        with self.assertRaises(safety.Denied):
            x._choose_service(q)
        x.receipt=dict(x.receipt,protection="cb"*32)
        with self.assertRaises(safety.Denied):
            x._choose_service(dict(q,choice=dict(choice,budget=2.0)))
        x._choose_service(q)
        self.assertFalse(x.router.status()["tested"])
        self.assertIsNone(x.router.next_job())
        x._portfolio()
        self.assertTrue(x.runtime_blockers)
        with self.assertRaises(safety.Denied):
            self.choose([1,5])
        self.assertFalse((self.folder/"intent.tsv").exists())
