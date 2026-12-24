import json
import tempfile
import unittest
from pathlib import Path
from engine import experience
from engine.app import App
from engine.safeio import canonical
from engine.trade_review import settle

NOW=1800000000
FACTS=dict(minutes=5,side=1,ema_gap_atr=.9,range_atr=1.2,body_atr=.7,rsi=.6,spread_atr=.08,
           strength=1.5,move_3_atr=1.3,event=False)


class Memory(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root=Path(folder.name).resolve()
        self.x=x=App(root/"app",root/"test",offline=True)
        self.addCleanup(x.close)
        self.j=x.j
        self.src=x.src="local"
        self.i=0

    def example(self,r,when=None,*,state="checked",facts=FACTS,a=1,b=.8,measured=True):
        self.i+=1
        t=when or NOW-2000+self.i
        key=str(self.i)
        with self.j.db as db:
            db.execute("""INSERT OR REPLACE INTO trade_checks VALUES(?,?,'entry','basis',?,0,1,?,?,?)""",
                       (self.src,key,state,t-100,canonical(facts),canonical(dict(verdict="abstain" if state=="abstain" else "consistent"))))
            for name,amount in (("A",a),("B",b),("demo",r)):
                if amount is None:
                    continue
                ident="d"+key if name=="demo" else key
                db.execute("""INSERT INTO outcomes(src,id,book,policy,created,filled,ended,status,net,risk,measured,known,paper)
                      VALUES(?,?,?,'model',?,?,?,'closed',?,1,?,?,?)""",(self.src,ident,name,
                      (t-100)*1000,(t-99)*1000,(t-5)*1000,amount,int(measured),t*1000,key if name=="demo" else None))
                if name=="demo":
                    d=dict(id=ident,side=facts["side"],risk=1,profile=dict(minutes=facts["minutes"]))
                    settle(self.j,self.src,d,"closed",r,0,0,0,"DEAL_REASON_EXPERT",t)
        return key

    def test_closed_matched_known_only_and_no_prompt_leak(self):
        self.example(1.4)
        self.example(-1,when=NOW)
        self.example(9,when=NOW+1)
        self.example(None,state="abstain",a=-1,b=-.9)
        self.example(None,state="abstain",a=1,b=1,measured=False)
        self.example(None,state="expired")
        self.example(None,state="abstain",a=None)
        self.example(.7,facts=dict(FACTS,side=-1))
        self.example(.9,facts=dict(FACTS,minutes=15))
        packet=experience.recall(self.j,self.src,FACTS,NOW)
        self.assertEqual(packet["demo"]["n"],1)
        self.assertEqual(packet["demo"]["mean_r"],1.4)
        self.assertEqual(packet["declined_sim"]["n"],1)
        self.assertEqual(packet["declined_sim"]["mean_r"],-.9)
        self.assertNotIn('"id"',json.dumps(packet,allow_nan=False))
        self.assertFalse(experience.recall(self.j,"other",FACTS,NOW))

    def test_rollback_correction_of_demo_and_both_paper_books(self):
        key=self.example(-.2)
        x=experience.audit(self.j,self.src,NOW)
        self.assertEqual(x["matched"],1)
        self.assertAlmostEqual(x["demo_r"],-.2)
        self.assertAlmostEqual(x["demo_minus_b"],-1.)
        with self.j.db as db:
            db.execute("UPDATE outcomes SET status='unknown' WHERE book='demo' AND paper=?",(key,))
        self.assertFalse(experience.recall(self.j,self.src,FACTS,NOW))
        x=experience.audit(self.j,self.src,NOW)
        self.assertEqual(x["matched"],0)
        self.assertEqual(x["pairs"],1)

    def test_lessons_isolate_outcomes_and_drop_overlapping_or_future_signals(self):
        self.example(None,NOW-900,state="abstain",b=1)
        self.example(None,NOW-899,state="abstain",b=2)
        self.example(None,NOW-700,state="expired",b=-.8)
        self.example(-.6,NOW-500)
        self.example(None,NOW-300,state="abstain",facts=dict(FACTS,body_atr=-.6))
        self.example(None,NOW-100,state="abstain",measured=False)
        self.example(None,NOW+30,state="abstain")
        f=dict(FACTS,setup="momentum")
        feedback,memory=experience.context(self.j,self.src,f,NOW)
        self.assertEqual(feedback["n"],1)
        self.assertEqual(memory["lessons"]["declined"]["wins"],1)
        self.assertEqual(memory["lessons"]["expired"]["losses"],1)
        self.assertEqual(memory["lessons"]["demo"]["losses"],1)
        self.assertEqual(memory["lessons"]["declined"]["n"],1)
        self.assertEqual(experience.setup(dict(FACTS,side=-1)),"reversal")
        self.assertEqual(experience.setup(dict(FACTS,body_atr=0)),"neutral")

    def test_reversal_decay_and_restoration_are_auditable(self):
        for _ in range(12):
            self.example(.75)
        def state(t):
            return experience.audit(self.j,self.src,t)["rules"][0]["state"]
        self.assertEqual(state(NOW),"active")
        self.assertEqual(state(NOW),"active")
        for _ in range(4):
            self.example(-1.)
        self.assertEqual(state(NOW),"suspended")
        self.assertFalse(experience.recall(self.j,self.src,FACTS,NOW))
        for _ in range(6):
            self.example(.8)
        self.assertEqual(state(NOW),"active")
        self.assertEqual(state(NOW+60*86400),"stale")
        self.assertFalse(experience.recall(self.j,self.src,FACTS,NOW+60*86400))
        self.assertEqual(len(experience.audit(self.j,self.src,NOW+60*86400)["changes"]),4)

    def test_similarity_uses_regime_and_negative_examples(self):
        for _ in range(8):
            self.example(.5)
        self.example(-1.)
        self.example(-.3)
        self.example(4,facts=dict(FACTS,ema_gap_atr=-4))
        p=experience.recall(self.j,self.src,FACTS,NOW)
        self.assertLessEqual(p["demo"]["n"],8)
        self.assertLess(p["demo"]["worst_r"],0)
        self.assertEqual(p["demo"]["loss_streak"],2)
        self.assertLess(p["demo"]["mean_r"],.5)
        self.assertFalse(experience.recall(self.j,self.src,dict(FACTS,event=True),NOW))

    def test_foregone_value_never_includes_expiries_or_unpaired_legs(self):
        self.example(None,state="expired",b=55)
        self.example(None,state="abstain",b=.5)
        self.example(None,state="abstain",b=-1)
        self.example(None,state="abstain",b=None)
        self.example(.1,b=-1)
        data=experience.audit(self.j,self.src,NOW)
        self.assertEqual((data["expired"],data["declined"],data["avoided"],data["missed"]),(1,2,1,1))
        self.assertAlmostEqual(data["declined_r"],-.5)
        self.assertEqual(data["matched"],1)

    def test_same_side_facts_do_not_reintroduce_retired_or_unmeasured_evidence(self):
        for _ in range(10):
            self.example(.6)
        for _ in range(4):
            self.example(-.6)
        self.example(12,facts=dict(FACTS,ema_gap_atr=-1.),when=NOW-35*86400)
        self.example(13,facts=dict(FACTS,ema_gap_atr=-1.),when=NOW+10)
        self.example(14,facts=dict(FACTS,ema_gap_atr=-1.),measured=False)
        feedback,near=experience.context(self.j,self.src,FACTS,NOW)
        self.assertEqual(feedback["n"],0)
        self.assertNotIn("demo",near)
        self.example(-.8,facts=dict(FACTS,ema_gap_atr=-.7))
        feedback,near=experience.context(self.j,self.src,FACTS,NOW)
        self.assertEqual(feedback["last_r"],[-.8])
        self.assertNotIn("demo",near)

    def test_only_numeric_entry_and_completed_alternatives_reach_review(self):
        k=self.example(-1,facts=dict(FACTS,note="private",memory=dict(demo=dict(loss_streak=2))))
        self.example(None,state="abstain")
        d="d"+k
        outcome=dict(minutes=5,side=1)
        audit=experience.critique(self.j,self.src,d,outcome,NOW)
        self.assertEqual(audit["initial"]["strength"],1.5)
        self.assertEqual(audit["prior_losses"],2)
        self.assertEqual(audit["paper_r"],dict(hold=1,managed=.8))
        self.assertNotIn("private",canonical(audit))
        self.assertFalse(experience.critique(self.j,"other",d,outcome,NOW))
        self.assertFalse(experience.critique(self.j,self.src,d,dict(outcome,side=-1),NOW))
        with self.j.db as db:
            db.execute("UPDATE outcomes SET known=? WHERE book='B'",((NOW+1)*1000,))
        self.assertNotIn("paper_r",experience.critique(self.j,self.src,d,outcome,NOW))
