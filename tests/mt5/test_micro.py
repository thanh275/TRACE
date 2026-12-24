import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from engine import micro, frames, replay
from engine.journal import Journal
from engine.market import Bridge
from sample import account

START=1735732800000


def ticks(n,begin=START):
    for i in range(n):
        bid=round(2500+.6*math.sin(i*.027)+.03*math.sin(i*.003),3)
        yield (begin+i*500,0,bid,bid+.02,6)


class Scalping(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path=Path(d.name).resolve()
        self.j=Journal(self.path/"home")
        self.addCleanup(self.j.close)
        micro.install(self.j)
        account(self.path,ask=2500.02,bid=2500,equity=254.16)
        self.a=Bridge(self.path).read_account()
        self.k=replay.costs(dict(self.a,profile=frames.defaults()),dict(receipts=2,roundtrip_per_lot=2))
        self.ticks=list(ticks(4500))

    def test_windows_do_not_look_ahead_or_impute_an_exit(self):
        prices=self.ticks
        marks=micro.observations(prices)
        self.assertTrue(marks)
        self.assertEqual(micro.observations(prices[:400]),[m for m in marks if m[0]<400])
        self.assertEqual(len({prices[m[0]][0]//1000 for m in marks}),len(marks))
        mark=(24,1.,.02,.02,10,.1,.1,(1,0,0,0,0))
        def run(series,k):
            return micro.score(series,[q[0] for q in series],[mark],k,0,15)
        self.assertEqual(run(prices,self.k)["n"],1)
        gap=run(prices[:26]+prices[50:],self.k)
        self.assertEqual((gap["unknown"],gap["n"]),(1,0))
        skipped=run(prices,dict(self.k,capital=.1))
        self.assertEqual(skipped["skipped"],1)
        limits=dict(position=.1,total=.2,daily=.3)
        self.assertEqual(run(prices,dict(self.k,profile=dict(frames.defaults(),limits=limits)))["skipped"],1)
        self.assertEqual(run(prices,dict(self.k,profile=dict(frames.defaults(),limits=dict(limits,position=2,total=2))))["skipped"],1)

    def test_frozen_evaluation_no_retuning(self):
        r=micro.study(self.ticks,self.k,lambda:False)
        self.assertEqual(r["versions"],25)
        self.assertFalse(r["deployable"])
        self.assertEqual(r["scope"],"training")
        f=dict(method=r["method"],cut=r["cut"],seconds=r["seconds"])
        x=micro.study(self.ticks,self.k,lambda:False,frozen=f)
        self.assertEqual(x["versions"],1)
        for key in ("test","adverse","train","method","seconds","cut","action"):
            self.assertEqual(x[key],r[key])
        changed=[q if q[0]<r["cut"] else (q[0],0,3000,3000.02,6) for q in self.ticks]
        candidate=micro.study(changed,self.k,lambda:False)
        self.assertEqual(candidate["train"],r["train"])
        self.assertEqual(candidate["action"],"abstain")
        self.assertIsNone(micro.study(self.ticks,self.k,lambda:True))
        self.assertIsNone(micro.study(self.ticks[:200],self.k,lambda:False))

    def test_history_lesson_and_incomplete_coverage(self):
        def path(*_):
            return {START//1000:self.ticks}
        with patch("engine.micro.read_window",side_effect=path):
            r=micro.analyze(self.path,self.a["source"],[[START//1000],[START//1000+60]],self.k,lambda:False)
        self.assertEqual((r["action"],r["verified"],r["minutes"]),("abstain",1,2))
        src=self.a["source"]
        at=START//1000+5000
        ref=micro.persist(self.j,src,r,at)
        self.assertEqual(ref,micro.persist(self.j,src,r,at+1))
        self.assertEqual(self.j.db.execute("SELECT count(*) FROM tick_studies").fetchone()[0],1)
        self.assertIsNone(micro.summary(self.j,"other",at))
        self.assertFalse(micro.lesson(self.j,src,at-1))
        self.assertIn("đứng ngoài",micro.lesson(self.j,src,at))
        self.assertFalse(self.j.control())

    def test_news_measurement_uses_last_known_price(self):
        event=START+600000
        points=micro.reaction(self.ticks,event)
        self.assertEqual([x["seconds"] for x in points],[-300,1,5,30,60,300,900])
        self.assertEqual(points[1]["move"],round(self.ticks[1202][2]-self.ticks[1199][2],6))
        self.assertFalse(micro.reaction(self.ticks,START))
        self.assertFalse(micro.reaction(self.ticks[:1150]+self.ticks[1200:],event))
        stale=micro.reaction(self.ticks[:1200]+self.ticks[1220:],event)
        self.assertFalse(any(x["seconds"] in (1,5) for x in stale))
        self.assertEqual(next(x for x in stale if x["seconds"]==30)["gaps"],1)
