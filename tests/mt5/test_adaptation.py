"""Prospective validation on synthetic candles. Never connects to MT5 or a model."""
import json
import threading
import unittest
from copy import deepcopy
from unittest.mock import patch
from engine import adaptation as learn, demo_frames, demo_learning, learning, research, frames, replay
from engine.safeio import digest
from engine.safety import Denied
from sample import aligned
import test_oversight as fixture


def trend(n,start):
    return [[start+i*60,2000.+i,2001.03+i,1999.96+i,2001.+i,150,4,70,1996.+i,1.07] for i in range(n)]


class Compare(unittest.TestCase):
    def setUp(self):
        self.t=1800000000//86400*86400
        train=list(aligned(600,self.t-1500*60))
        p=frames.defaults()
        self.up=learning.fit_policy("factor",train,"1",profile=p)
        self.down=learning.fit_policy("factor",train,"-1",profile=p)
        self.k=dict(profile=p,capital=10000,measured=True,fee=7,slip=.01,spread=.04,
                    tick=.01,point=.01,unit=100,lot=.01,stops=.01)
        self.rows=trend(learn.SIZE,self.t)

    def run_window(self,**kw):
        return learn.evaluate(self.down,self.up,self.k,self.rows,self.t,1,**kw)

    def test_strictly_future_fixed_validation_and_stress(self):
        w=self.run_window()
        self.assertTrue(w["promote"],w)
        self.assertEqual(w["sample"],digest(self.rows))
        self.assertGreaterEqual(w["normal"]["new"]["trades"],24)
        self.assertEqual(w["normal"]["wins"],learn.BLOCKS)
        self.assertFalse(learn.evaluate(self.up,self.down,self.k,self.rows,self.t,1)["promote"])
        self.assertIsNone(self.run_window(cancelled=lambda:True))
        with self.assertRaises(ValueError):
            learn.evaluate(self.down,self.up,self.k,self.rows,self.t+60,1)
        with self.assertRaises(ValueError):
            learn.evaluate(self.down,self.up,self.k,self.rows[:-1],self.t,1)
        with self.assertRaises(ValueError):
            learn.evaluate(self.down,self.up,dict(self.k,measured=False),self.rows,self.t,1)

    def test_no_cherry_pick_overlap_or_cost_change(self):
        w=self.run_window()
        for k,v in [("wins",0),("wins",learn.BLOCKS-5)]:
            r=deepcopy(w)
            r["stress"][k]=v
            self.assertFalse(learn.passes(r))
        for key in ("unknown","bankrupt","drawdown_pct"):
            r=deepcopy(w)
            r["normal"]["new"][key]=100
            self.assertFalse(learn.passes(r))
        self.assertFalse(learn.passes(dict(w,number=200)))
        self.rows[70][0]=self.rows[69][0]
        with self.assertRaises(ValueError):
            self.run_window()


class Chain(unittest.TestCase):
    setUpClass=classmethod(fixture.MonitoredTrade.setUpClass.__func__)
    setUp=fixture.MonitoredTrade.setUp
    feed=fixture.MonitoredTrade.feed
    allow=fixture.MonitoredTrade.allow

    def setup_chain(self,adapt=True):
        x=self.allow(adapt=adapt,mode="off",exit=False,calls=0)
        x.machine=dict(ac=True,thermal="nominal")
        x.next_scan=False
        x.runtime_blockers=[]
        x.account["profile"]=x.frames.profiles[1]
        def idea(*_):
            return dict(title="Mẫu giả",formula="open-close",hypothesis="Đảo chiều",
                        experiment="return bars.map(b=>b[1]-b[4]);")
        data=list(aligned(1500,self.t-140*86400))
        candidate=research.explore(data,x.account,"Kiểm chứng","",[],x.observed,threading.Event(),
                              lambda *_:None,proposer=idea,archive=x.j.archive)
        with patch("engine.research.now",return_value=self.t-1):
            self.key=research.save_idea(x.j,x.src,12,candidate)
        return x

    def test_denied_when_no_scope_pending_foreign_pause_or_ongoing_review(self):
        x=self.setup_chain(False)
        self.assertFalse(learn.ready(x))
        self.assertFalse(x.adaptation.view(x)["authorized"])
        self.assertIsNone(learn.freeze(x,1,self.t))
        self.assertTrue(x.live)
        self.assertFalse(x.d.get("adaptations"))

    def test_frozen_before_future_cannot_be_replaced_or_substituted(self):
        x=self.setup_chain()
        self.assertTrue(learn.ready(x))
        self.assertTrue(x.adaptation.view(x)["authorized"])
        for k,v in (("locks",["foreign"]),("pending",{"id":"pending"}),("exposure",True),("paused",True)):
            with patch.dict(x.d,{k:v}):
                self.assertFalse(learn.ready(x))
        with patch.object(x.reviews_ai,"current",{}):
            self.assertFalse(learn.ready(x))
        with patch.dict(x.account,{"positions":[{"ours":False}]}):
            self.assertFalse(learn.ready(x))
        job=learn.freeze(x,1,self.t)
        self.assertGreater(job["start"],x.account["server_time"])
        self.assertIsNone(learn.freeze(x,1,self.t+1))
        self.assertIsNone(learn.window(job,self.bars[1],self.t))
        self.assertEqual(job["new"]["training"],self.key)
        self.assertEqual(job["base"],x.d["proof"]["frames"]["1"])
        self.assertEqual(job["new"]["profile"],job["base"]["profile"])
        bad=deepcopy(job)
        bad["new"]["stop"]+=1
        self.assertFalse(learn.bound(x,bad))
        self.assertFalse(x.d.get("adaptations"))

    def pass_mock(self,x,job):
        rows=trend(learn.SIZE,job["start"])
        self.bars[1]=rows
        now=rows[-1][0]+60
        self.clock.return_value=now
        x.account.update(utc=now,observed=now,tick_ms=now*1000,server_time=now)
        x.guard.update(utc=now,beat=now,day_key=now//86400)
        x.d["day"]=now//86400
        down=learning.fit_policy("factor",list(aligned(500,self.t-1000*60)),"-1",profile=x.account["profile"])
        up=learning.fit_policy("factor",list(aligned(500,self.t-1000*60)),"1",profile=x.account["profile"])
        good=learn.evaluate(down,up,job["costs"],rows,job["start"],1)
        self.assertTrue(good["promote"])
        return now,rows,good

    def test_scope_verified_at_promotion_and_reopen_then_roll_back_once(self):
        x=self.setup_chain()
        saved=deepcopy(x.d["proof"])
        old=x.d["strategy"]
        job=learn.freeze(x,1,self.t)
        now,rows,good=self.pass_mock(x,job)
        # A forged result for an unrelated strategy cannot pass the independent replay.
        self.assertFalse(learn.commit(x,job,rows,good,now))
        self.assertEqual(x.d["strategy"],old)
        with patch("engine.adaptation.evaluate",return_value=good):
            with patch.dict(x.d,{"pending":{"id":"other"}}):
                self.assertFalse(learn.commit(x,job,rows,good,now))
            self.assertTrue(learn.commit(x,job,rows,good,now))
            self.assertEqual(x.d["proof"],saved)
            self.assertNotEqual(x.d["strategy"],old)
            self.assertTrue(demo_learning.authorized(x.d,x.account,x.live))
            self.assertTrue(demo_frames.reopen(x.j,x.account,x.d,x.frames.profiles))
            corrupt=deepcopy(x.d)
            corrupt["adaptations"]["1"]["evidence"]="0"*64
            self.assertFalse(demo_frames.reopen(x.j,x.account,corrupt,x.frames.profiles))
            self.assertFalse(learn.commit(x,job,rows,good,now))
            with x.j.db as db:
                for i in range(4):
                    db.execute("""INSERT INTO outcomes(src,id,book,ref,known,ended,status,net,risk,measured)
                                  VALUES(?,?,'demo',?,?,?,'closed',-1,1,1)""",
                               (x.src,str(i),x.live["id"],(now+i+1)*1000,(now+i+1)*1000))
            with patch.dict(x.account,{"positions":[dict(ours=True)]}):
                self.assertFalse(learn.restore(x,1,now+5))
            x.next_scan=False
            self.assertEqual(x.adaptation.view(x)["active"],["1"])
            x.calendar.received=now+5
            with patch("engine.demo_frames.scores",return_value=[9.]) as scores:
                x.frame_book.scan(x,now+5)
                scores.assert_not_called()
            self.assertEqual(x.adaptation.view(x)["recent"][0]["state"],"restored")
            self.assertEqual(x.d["strategy"],old)
            self.assertFalse(x.d["adaptations"])
            self.assertEqual(x.d["proof"],saved)
            self.assertTrue(demo_learning.authorized(x.d,x.account,x.live))
            self.assertFalse(learn.restore(x,1,now+7))
            self.assertFalse((self.folder/"intent.tsv").exists())

    def test_no_promotion_of_unverified_holdout_or_revised_bar(self):
        x=self.setup_chain()
        job=learn.freeze(x,1,self.t)
        now,rows,good=self.pass_mock(x,job)
        altered=deepcopy(rows)
        altered[400][4]+=.01
        self.bars[1]=altered
        with patch("engine.adaptation.evaluate",return_value=good):
            self.assertFalse(learn.commit(x,job,rows,good,now))
        self.assertFalse(x.d.get("adaptations"))

    def test_live_loop_freezes_waits_and_decides_the_same_window_after_restart(self):
        x=self.setup_chain()
        x.adaptation.advance(x,self.t)
        self.assertEqual(x.adaptation.view(x)["recent"][0]["state"],"frozen")
        job=x.j.archive.load(x.j.db.execute("SELECT id FROM strategy_tests").fetchone()[0])
        self.assertFalse(x.adaptation.worker_active())
        now,rows,_=self.pass_mock(x,job)
        old=x.d["strategy"]
        x.adaptation.close()
        x.adaptation=learn.Runner()
        x.timers.clear()
        x.adaptation.advance(x,now)
        self.assertTrue(x.adaptation.worker_active())
        x.adaptation.future.result(timeout=5)
        x.adaptation.advance(x,now)
        self.assertIn(x.adaptation.view(x)["recent"][0]["state"],("active","rejected"))
        self.assertEqual(x.j.db.execute("SELECT count(*) FROM strategy_tests").fetchone()[0],1)
        self.assertEqual(x.d["strategy"]!=old,bool(x.d.get("adaptations")))
        self.assertFalse((self.folder/"intent.tsv").exists())

    def test_cancel_on_pressure_or_position(self):
        x=self.setup_chain()
        x.machine["memory"]="warning"
        x.adaptation.advance(x,self.t)
        self.assertFalse(x.adaptation.view(x)["recent"])
        x.machine["memory"]="normal"
        x.timers.clear()
        x.adaptation.advance(x,self.t)
        self.assertTrue(x.adaptation.view(x)["recent"])
        self.assertFalse((self.folder/"intent.tsv").exists())

    def test_demo_workshop_only_when_flat_and_does_not_get_a_live_policy(self):
        x=self.setup_chain()
        start=x.d["strategy"]
        x.info.update(bars=1200)
        series=list(aligned(1200,self.t-1400*60))
        x._rows=lambda a,n=6000,minutes=1: [r+[minutes] for r in series[-n:]]
        x.timers.clear()
        with patch("engine.desk.evolution.next_job",return_value=None) as pick, \
                patch.object(x.desk,"submit") as job:
            x.desk.step(x)
            self.assertTrue(pick.called)
            self.assertFalse(job.called)
            for changes in (dict(exposure=True),dict(pending={"id":"p"}),dict(locks=["foreign"])):
                x.timers.clear()
                pick.reset_mock()
                with patch.dict(x.d,changes):
                    x.desk.step(x)
                self.assertFalse(pick.called)
            self.assertFalse(x.router.next_job())
            self.assertFalse(job.called)
            self.assertEqual(x.d["strategy"],start)
