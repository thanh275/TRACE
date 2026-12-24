"""R23. Independent observations on a fictitious Trial14, no network or terminal."""
import json
import unittest
from unittest.mock import patch
from engine import demo_frames, forward, replay, frames, safety
import test_demo_frames as base


class Signals(unittest.TestCase):
    setUpClass=classmethod(base.FrameLearning.setUpClass.__func__)
    setUp=base.FrameLearning.setUp
    feed=base.FrameLearning.feed
    approve=base.FrameLearning.approve
    choose=base.FrameLearning.choose

    def prior(self):
        self.approve([1])
        x=self.app
        a=demo_frames.spec_for(x.account,x.frame_book.active[1])
        c=x.frame_book.active[1]
        rows=self.bars[1][:-1]
        a=dict(a,utc=a["utc"]-60,tick_ms=a["tick_ms"]-60000,server_time=a["server_time"]-60)
        first=x.forwards.signal(a,rows,c["policy"],c["id"],replay.costs(a,x.observed),score=.97,learning=True)
        self.assertEqual("open",first["status"])
        return first

    def test_previous_learning_simulation_does_not_own_the_next_bar(self):
        old=self.prior()
        x=self.app
        answer=('{"verdict":"consistent","note":"Tín hiệu phù hợp khi kiểm thử."}',dict(version="v1"))
        with patch("engine.demo_frames.scores",return_value=[.93]),patch("engine.qwen.respond",return_value=answer):
            x._portfolio()
            self.assertIsNotNone(x.reviews_ai.current)
            cur=x.reviews_ai.current["p"]
            self.assertNotEqual(cur["id"],old["id"])
            x.pending["entry"].result(timeout=2)
            x._finished()
            x._portfolio()
        self.assertTrue((self.folder/"intent.tsv").exists())
        query=x.j.db.execute
        dispatched=json.loads(query("SELECT payload FROM signals WHERE book='demo'").fetchone()[0])
        self.assertEqual(dispatched["paper"],cur["id"])
        self.assertEqual(2,query("SELECT COUNT(*) FROM signals WHERE book='pair' AND status='open'").fetchone()[0])
        self.assertEqual(0,len(forward.assess(x.j,x.src,cur["ref"])))
        x._portfolio()
        self.assertEqual(1,query("SELECT COUNT(*) FROM signals WHERE book='demo'").fetchone()[0])

    def test_identical_bar_and_non_learning_portfolio_still_excluded(self):
        self.prior()
        x=self.app
        c=x.frame_book.active[1]
        a=demo_frames.spec_for(x.account,c)
        args=(a,self.bars[1],c["policy"],c["id"],replay.costs(a,x.observed))
        self.assertIsNone(x.forwards.signal(*args,score=.7))
        self.assertIsNotNone(x.forwards.signal(*args,score=.7,learning=True))
        self.assertIsNone(x.forwards.signal(*args,score=.7,learning=True))

    def test_unrelated_paper_exit_cannot_revoke_current_approval(self):
        old=self.prior()
        x=self.app
        with patch("engine.demo_frames.scores",return_value=[.91]),patch("engine.qwen.respond",
                return_value=('{"verdict":"consistent","note":"Đã xem xét tín hiệu giả."}',dict(version="v1"))):
            x._portfolio()
            self.assertIsNotNone(x.reviews_ai.current)
            # End the earlier pair without changing the newly reviewed quote.
            x.j.db.execute("UPDATE signals SET status='unknown' WHERE id=?",(old['id'],))
            self.assertTrue(x.reviews_ai.valid(x,x.reviews_ai.current,self.t))
            x.account["bid"]-=100
            self.assertFalse(x.reviews_ai.valid(x,x.reviews_ai.current,self.t))
            x.pending["entry"].result(timeout=2)
            x._finished()
            x._portfolio()
            self.assertFalse((self.folder/"intent.tsv").exists())
