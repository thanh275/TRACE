"""Demo learning uses the actual app loop, synthetic MT5 files and a stub model. Never the user account."""
import json
import threading
import time
import unittest
from unittest.mock import patch
from engine import research,forward,demo_learning
from engine.safety import Denied
from sample import account,frame,ACCOUNT
import test_session as session


class LearningSession(unittest.TestCase):
    setUpClass=classmethod(session.Session.setUpClass.__func__)
    reviewed_signal=session.Session.reviewed_signal

    def feed(self,session_id="-",proof=None,**kw):
        kw.setdefault("server","Exness-MT5Trial14")
        session.Session.feed(self,session_id,proof,**kw)
        target=self.folder/"guard.tsv"
        marker="learn-v1" if session_id!="-" else "brackets-v3"
        target.write_bytes(target.read_bytes().replace(b"brackets-v2",marker.encode()))
        self.app.observe()

    def setUp(self):
        session.Session.setUp(self)
        x=self.app
        x.router.choice["model"]="fixture"
        def proposal(*args):
            return dict(title="Học Demo",formula="close-open",hypothesis="Biến động nến",
                        experiment="return bars.map(b=>b[4]-b[1]);")
        train=self.historical[-1500:]
        result=research.explore(train,x.account,"Mẫu","",[],x.observed,threading.Event(),lambda *_:None,
                                proposer=proposal,archive=x.j.archive)
        with patch("engine.research.now",return_value=self.t-10):
            self.training=research.save_idea(x.j,x.src,7,result)
        x.next_scan=True
        x._portfolio()
        self.assertIsNone(x.live)
        self.assertTrue(x.eligible())

    def request(self):
        return self.app.request("learn_demo",dict(reviewed=True))

    def activate(self):
        x=self.app
        q=self.request()
        self.assertFalse((self.folder/"permit.tsv").exists())
        x.apply(q["confirm"]["nonce"],q["nativeApproval"])
        self.assertTrue((self.folder/"permit.tsv").read_text().strip().endswith("\tlearn"))
        self.assertFalse(x.d["proof"]["accepted"])
        self.assertFalse((self.folder/"intent.tsv").exists())
        self.feed(x.d["session"],x.d["proof"]["version"])
        self.assertTrue(x.d["proof"]["accepted"])
        self.assertFalse(x.d["locks"])

    def test_learning_never_grants_itself_or_promotes_a_trial(self):
        x=self.app
        self.assertEqual(x.eligible(learning=True),[])
        self.assertFalse(x.d["enabled"])
        with self.assertRaises(Denied):
            x.request("learn_demo",{})
        q=self.request()
        with self.assertRaises(Denied):
            x.apply(q["confirm"]["nonce"])
        with self.assertRaises(Denied):
            x.apply(q["confirm"]["nonce"],q["nativeApproval"])
        self.assertFalse(x.d["enabled"])
        self.assertFalse((self.folder/"permit.tsv").exists())
        self.assertFalse(x.j.trials(x.src))
        self.assertIsNone(x.offer)

    def test_learning_requires_trial14_flat_guard_and_fresh_data_at_confirmation(self):
        x=self.app
        q=self.request()
        (self.folder/"guard.tsv").unlink()
        with self.assertRaises(Denied):
            x.apply(q["confirm"]["nonce"],q["nativeApproval"])
        self.assertFalse(x.d["enabled"])
        self.feed()
        q=self.request()
        self.feed(server="Exness-MT5Trial17")
        with self.assertRaises(Denied):
            x.apply(q["confirm"]["nonce"],q["nativeApproval"])
        with self.assertRaises(Denied):
            self.request()
        self.assertFalse((self.folder/"permit.tsv").exists())

    def test_approval_preserves_the_decimal_spread_and_rejects_a_real_change(self):
        x=self.app
        def quote(ask):
            account(self.folder,self.t,server="Exness-MT5Trial14",terminal_trade=1,
                    bid=2500.22,ask=ask)
        q=self.request()
        quote(2500.27)
        with self.assertRaises(Denied):
            x.apply(q["confirm"]["nonce"],q["nativeApproval"])
        self.assertFalse((self.folder/"permit.tsv").exists())
        self.feed()
        q=self.request()
        quote(2500.26)
        x.apply(q["confirm"]["nonce"],q["nativeApproval"])
        self.assertTrue(x.d["enabled"])
        self.assertFalse((self.folder/"intent.tsv").exists())

    def test_paid_research_cutoff_auto_probes_without_replaying_or_releasing(self):
        from engine import providers,qwen
        x=self.app
        self.activate()
        x.machine={"ac":True}
        x.router.select(providers.config("deepseek","deepseek-v4-pro",9,1,"max",reconnect=True),"c"*32)
        x.model=x.router.status()
        x.health.success(x.model["version"],time.monotonic())
        def job():
            for _ in range(100):
                packet=x.router.next_job()
                if packet:
                    return packet
                time.sleep(.005)
            self.fail("Thiếu yêu cầu kiểm tra độc lập.")
        x.submit("explore",qwen.respond,"Câu hỏi nghiên cứu không lặp lại.")
        request=job()
        x.router.deliver(request["id"],dict(error="length",usage=dict(input=82,output=8192)))
        with self.assertRaises(providers.ServiceError):
            x.pending["explore"].result(1)
        x._finished()
        self.feed(x.d["session"],x.d["proof"]["version"])
        x.guard["paused"]=1
        x._portfolio()
        self.assertNotIn("Thiếu xác nhận của EA đúng phiên.",x.state()["safety"]["reasons"])
        self.assertTrue(x.runtime_blockers)
        self.assertIsNone(x.router.next_job())
        x._tasks()
        new=job()
        self.assertNotEqual(new["prompt"],request["prompt"])
        self.assertIn("probe",x.pending)
        self.assertTrue(x.state()["model"]["checking"])
        self.assertIn("kiểm tra phản hồi mới",x.state()["model"]["message"])
        self.assertIn("giới hạn đầu ra",x.alert["title"])
        x.router.deliver(new["id"],dict(text="Sẵn sàng",usage=dict(input=17,output=4)))
        x.pending["probe"].result(1)
        x._finished()
        x._portfolio()
        self.assertFalse(x.runtime_blockers)
        self.assertTrue((self.folder/"run.tsv").read_text().split("\t")[5]=="run")
        self.assertFalse((self.folder/"intent.tsv").exists())
        self.assertEqual(x.router.usage.view(int(time.time()))["tokens"],8295)
        self.assertIsNone(x.alert)
        self.assertFalse(x.state()["model"].get("checking"))
        self.assertFalse(x.router.recheck)

    def test_model_can_abstain_no_automatic_entry(self):
        self.activate()
        x=self.app
        with patch("engine.forward.scores",return_value=[.85]):
            self.reviewed_signal("abstain")
        self.assertFalse((self.folder/"intent.tsv").exists())
        self.assertFalse(x.live["ok"])
        self.assertIsNone(x.offer)
        self.assertFalse(x.state()["demo_progress"]["history"])
        self.assertTrue(x.state()["safety"]["learning"])
        self.assertFalse(x.d["pending"])

    def test_lesson_minimum_lot_has_stop_target_and_is_reviewed_once(self):
        self.activate()
        x=self.app
        with patch("engine.forward.scores",return_value=[.85]):
            self.reviewed_signal()
        data=(self.folder/"intent.tsv").read_text()
        values=data.strip().split("\t")
        self.assertEqual(float(values[9]),x.account["minimum"])
        self.assertLess(float(values[11]),float(values[10]))
        self.assertGreater(float(values[12]),float(values[10]))
        x._portfolio()
        self.assertEqual((self.folder/"intent.tsv").read_text(),data)
        self.assertEqual(x.j.db.execute("SELECT count(*) FROM signals WHERE book='demo'").fetchone()[0],1)
        plan=json.loads(x.j.db.execute("SELECT payload FROM signals WHERE book='demo'").fetchone()[0])
        self.assertTrue(plan["learning"])
        self.assertEqual(plan["analysis"]["verdict"],"consistent")
        self.assertNotEqual(x.live["id"],self.training)
        self.assertFalse(x.j.trials(x.src))
        self.assertEqual(forward.assess(x.j,x.src,x.live["id"]),[])
        self.assertFalse(x.live["ok"])
        self.assertFalse(x.state()["safety"]["active"])
        with self.assertRaises(Denied):
            self.request()

    def test_unavailable_calendar_blocks_both_modes_even_during_review(self):
        x=self.app
        def health(step,err):
            frame(self.folder,"calendar_state",["calendar_state","21.1",ACCOUNT,self.t,step,err,0])
            x.observe()
        health("query",5401)
        with self.assertRaises(Denied):
            self.request()
        self.assertTrue(x.eligible())
        health("ready",0)
        self.activate()
        with patch("engine.forward.scores",return_value=[.85]):
            self.reviewed_signal(before_release=lambda:health("write",5001))
        self.assertFalse((self.folder/"intent.tsv").exists())
        self.assertTrue(x.runtime_blockers)

    def test_stop_stale_review_and_changed_account_never_send(self):
        self.activate()
        x=self.app
        with patch("engine.forward.scores",return_value=[.85]):
            self.reviewed_signal(before_release=lambda:x.command({"op":"emergency"}))
        self.assertFalse((self.folder/"intent.tsv").exists())
        self.assertIn("emergency",x.d["locks"])

    def test_one_step_after_previous_outcome_uses_only_own_numeric_summary(self):
        x=self.app
        from engine import trade_review
        with x.j.db:
            for idx,other in enumerate([False,True]):
                d=dict(id="old"+str(idx),side=1,risk=2,profile=x.profile,price=1234,sl=1232)
                trade_review.settle(x.j,"other" if other else x.src,d,"closed",90 if other else 1,.2,0,0,
                                    "DEAL_REASON_TP",self.t-1)
        facts=demo_learning.feedback(x.j,x.src,1,1)
        self.assertEqual(facts["n"],1)
        self.assertEqual(facts["mean_r"],.5)
        self.assertFalse(any(v in json.dumps(facts) for v in ("1234","old","other",x.src)))
