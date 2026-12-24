"""Temporal ordering, delayed labels, restarts and stale data, without an external service."""
import json
from pathlib import Path
import tempfile
import unittest
from engine import reflex
from engine.app import App

BASE=1800000000000


def rows(n,sign=1,t=BASE):
    for i in range(n):
        b=2000+sign*.037*i
        yield t+i//2*150,i%2,b,b+.08,6


class Ticks(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root=Path(folder.name).resolve()
        self.x=App(root/"home",root/"test",offline=True)
        self.addCleanup(self.x.close)
        self.x.src="src"
        self.a=dict(tick_ms=BASE+20000,fresh=True,connected=True,tick_size=.01)

    def commit(self,items,src="src"):
        with self.x.market.db as db:
            db.executemany("INSERT OR IGNORE INTO ticks VALUES(?,?,?,?,?,?)",[(src,*v) for v in items])

    def test_one_prediction_per_tick_delayed_learning_including_same_millisecond(self):
        self.commit(list(rows(75)))
        self.commit(list(rows(91,-1)),"other")
        self.a["tick_ms"]=BASE+150
        r=self.x.reflex
        v=r.advance(self.x,self.a)
        self.assertEqual((v["seen"],v["scored"]),(4,0))
        self.assertEqual(v["cursor"],[BASE+150,1])
        self.a["tick_ms"]=BASE+450
        v=r.advance(self.x,self.a)
        self.assertEqual((v["seen"],v["scored"]),(8,4))
        self.assertEqual(v["forecast"],r.advance(self.x,self.a)["forecast"])
        self.a["tick_ms"]=BASE+5550
        v=r.advance(self.x,self.a)
        self.assertEqual(v["seen"],75)
        self.assertGreater(v["forecast"],.55)
        self.assertEqual(v["horizon"],4)
        self.assertTrue(v["fresh"])
        packet=r.facts(self.a)
        self.assertTrue(0<=packet["p_up"]<=1)
        self.assertFalse({"ask","bid","cursor","src","tick_ms"}.intersection(packet))
        json.dumps(packet,allow_nan=False)

    def test_restart_partial_batches_and_replaying_are_equivalent(self):
        self.commit(list(rows(160)))
        r=self.x.reflex
        self.a["tick_ms"]=BASE+79*150
        self.assertFalse(r.advance(self.x,self.a,batch=11)["fresh"])
        self.assertFalse(r.facts(self.a))
        r.flush(self.x.j)
        r=reflex.Stream()
        for i in range(14):
            v=r.advance(self.x,self.a,batch=11)
        self.assertEqual((v["seen"],v["scored"]),(160,156))
        self.assertTrue(v["fresh"])
        self.x.src="independent"
        self.commit(list(rows(160)),"independent")
        self.assertEqual(v,r.advance(self.x,self.a))

    def test_gap_is_never_a_forward_label_and_never_claim_freshness_when_stopped(self):
        self.commit(list(rows(4)))
        self.x.reflex.advance(self.x,self.a)
        self.a["tick_ms"]=BASE+200001
        self.commit(list(rows(2,-1,BASE+200000)))
        v=self.x.reflex.advance(self.x,self.a)
        self.assertEqual((v["seen"],v["scored"],v["gaps"]),(6,0,1))
        self.assertFalse(self.x.reflex.facts(dict(self.a,fresh=False)))
        self.assertFalse(self.x.reflex.facts(dict(self.a,tick_ms=BASE+300000)))
        self.x.info={"conflicts":3}
        self.assertFalse(self.x.reflex.advance(self.x,self.a)["fresh"])
        self.assertFalse(self.x.reflex.facts(self.a))

    def test_resumes_after_paused_research_and_uses_no_model_or_future_tick(self):
        self.commit(list(rows(65)))
        self.a["tick_ms"]=BASE+750
        self.x.settings["research"]=False
        self.assertFalse(self.x.reflex.advance(self.x,self.a)["fresh"])
        self.x.settings["research"]=True
        self.assertEqual(self.x.reflex.advance(self.x,self.a)["seen"],12)
        self.assertFalse(self.x.router.next_job())
        self.assertEqual(self.x.router.usage.view(BASE//1000)["tokens"],0)

    def test_direction_withheld_when_no_better_than_neutral_or_drifting(self):
        self.commit(list(rows(300)))
        self.a["tick_ms"]=BASE+149*150
        r=self.x.reflex
        self.assertTrue(r.advance(self.x,self.a)["supported"])
        self.assertIn("p_up",r.facts(self.a))
        r.s["recent"]=.99
        self.assertTrue(r.advance(self.x,self.a)["drift"])
        self.assertNotIn("p_up",r.facts(self.a))
        r.s.update(recent=.25,slow=.25,loss=100.)
        self.assertFalse(r.advance(self.x,self.a)["supported"])
        self.assertNotIn("p_up",r.facts(self.a))
        self.assertIn("impulse",r.facts(self.a))
