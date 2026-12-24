"""Broker volume correction after terminal reload, isolated in a temporary book."""
import unittest
from engine import recovery
from engine.market import Market,conflict_summary
from engine.safeio import canonical,digest
from sample import frame
import test_2318
from test_safety import NOW
from unittest.mock import patch


class Correction(unittest.TestCase):
    def setUp(self):
        c=test_2318.SeparateBooks()
        self.addCleanup(c.doCleanups)
        c.setUp()
        app=self.app=c.prepare()
        self.home=c.f.home
        self.src=app.d["source"]
        self.t=NOW-100
        m=app.market=Market(self.home/"quotes.sqlite")
        self.addCleanup(m.close)
        self.bar=[self.t,2500.,2500.,2498.,2498.,4,1,48.,2499.,2.]
        self.rows=[((self.t+i)*1000,0,float(price),price+.2,6) for i,price in enumerate((2500,2499,2499,2498))]
        with m.db:
            m._insert(self.src,"bars",[tuple(self.bar[:5]+[2]+self.bar[6:])],NOW)
            m._insert(self.src,"ticks",self.rows[:2]+self.rows[3:],NOW)
            m._insert(self.src,"bars",[tuple(self.bar)],NOW+1)
        app.info={"conflicts":1}
        app.control.lock("quality")
        with patch("engine.recovery.now",return_value=NOW+2):
            self.case=recovery.begin(app.j,app.d,NOW-40)
        app.receipt={"volume_review":digest([self.case["id"],self.src,canonical(self.bar)])}
        self.header=["ticks","21.1",self.app.account["account"],"XAUUSD","recorded",
                     self.t*1000,(self.t+60)*1000-1]
        frame(self.home,"bars",["bars","21.1",self.app.account["account"],"XAUUSD","M1",self.t+60,1],[self.bar])

    def step(self,n,rows=None):
        app=self.app
        t=NOW+n
        app.account.update(utc=t,observed=t,server_time=t,tick_ms=t*1000)
        app.guard.update(utc=t,beat=t)
        app.last_snapshot=t
        if rows:
            frame(self.home,"past",self.header,rows)
        return recovery.settle_gap(app,t)

    def test_separate_proofs(self):
        app=self.app
        self.assertFalse(self.step(3))
        self.assertTrue((self.home/"past.run").exists())
        self.assertFalse(self.step(4,self.rows))
        self.assertFalse(self.step(5))
        self.assertEqual(conflict_summary(app.market.db,self.src)[0],1)
        self.assertFalse(self.step(6,self.rows))
        self.assertEqual(conflict_summary(app.market.db,self.src)[0],0)
        self.assertEqual(app.market.slice(app.account,1)[0][5],4)
        self.assertFalse(self.step(7))
        self.assertTrue((self.home/"protect.tsv").exists())
        self.assertEqual(app.d["locks"],["foreign","quality"])
        app.guard["lock"]="ok"
        self.assertTrue(self.step(8))
        self.assertFalse(app.d["locks"])
        self.assertEqual(app.d["resolved_close"],self.case["id"])
        app.market.db.execute("UPDATE ticks SET ask=ask+1")
        self.assertEqual(conflict_summary(app.market.db,self.src)[0],1)

    def test_never_modify_existing_tick(self):
        other=list(self.rows)
        other[0]=(*self.rows[0][:3],2501.,6)
        for n,rows in [(3,None),(4,other),(5,None),(6,other)]:
            self.assertFalse(self.step(n,rows))
        self.assertEqual(self.app.market.slice(self.app.account,1)[0][5],2)
        self.assertFalse((self.home/"protect.tsv").exists())

    def test_require_current_grant(self):
        self.app.receipt["volume_review"]="wrong"
        self.assertFalse(self.step(3))
        self.assertFalse((self.home/"past.run").exists())
        self.assertIsNone(self.app.gap_sample)

    def test_both_answers_must_match(self):
        self.step(3)
        self.step(4,self.rows)
        self.step(5)
        other=list(self.rows)
        other[2]=(*self.rows[2][:3],2500.,6)
        self.assertFalse(self.step(6,other))
        self.assertEqual(conflict_summary(self.app.market.db,self.src)[0],1)
