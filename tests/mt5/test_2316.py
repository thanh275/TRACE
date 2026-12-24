"""Offline, no account or service access."""
import sqlite3
import unittest
from types import SimpleNamespace
from engine import execution,ledger,observatory,terminal
from engine.safety import Denied


class Execution(unittest.TestCase):
    def setUp(self):
        self.a=dict(bid=100.,ask=100.14,tick_ms=20000,tick_size=.001)
        self.p=dict(bid=100.,ask=100.14,side=-1,atr=3.,A=dict(entry=100.,sl=102.,tp=96.))
        self.ticks=[(t,0,100.+.25*(i%2),100.14+.25*(i%2),0) for i,t in enumerate(range(18000,20001,60))]

    def test_improvement_bounded_by_setup(self):
        b=execution.window(self.a,self.p,.042,60000,self.ticks)
        self.assertEqual((b["adverse"],b["favorable"]),(.042,.32))
        near=dict(self.a,bid=100.49,ask=100.63)
        b=execution.window(near,self.p,.042,60000,self.ticks)
        self.assertEqual((b["adverse"],b["favorable"]),(.01,.01))
        with self.assertRaises(Denied):
            execution.window(dict(near,ask=100.65),self.p,.042,60000,self.ticks)

    def test_missing_or_old_ticks(self):
        for ping,ticks in [(0,self.ticks),(60000,self.ticks[:15]),(60000,[]),(60000,self.ticks[-3:])]:
            b=execution.window(self.a,self.p,.042,ping,ticks)
            self.assertEqual(b["favorable"],.042)
            self.assertIsNone(b["move90"])

    def test_both_sides_no_stop_widening(self):
        a=dict(self.a,bid=100.2,ask=100.34)
        self.assertEqual(execution.brackets(a,self.p),(102.,96.))
        buy=dict(self.p,side=1,A=dict(entry=100.14,sl=98.14,tp=104.14))
        self.assertEqual(execution.brackets(a,buy),(98.34,104.34))
        self.assertEqual(buy["A"]["sl"],98.14)
        with self.assertRaises(Denied):
            execution.brackets(dict(a,ask=102.01),self.p)

    def test_signed_quote_is_not_fill(self):
        g=dict(revision="23.16",order=0,position=0,retcode=0,result="rejected",checked_price=100.2,ea_ms=5)
        for side in (1,-1):
            info=terminal.response_details(g,dict(price=100.,side=side))
            self.assertEqual(info["signed_drift"],.2*side)
            self.assertNotIn("send_ms",info)

    def test_only_settled_misses_known_before_decision(self):
        j=SimpleNamespace(get=lambda key:1,db=sqlite3.connect(":memory:"))
        self.addCleanup(j.db.close)
        ledger.install(j)
        observatory.install(j)
        j.db.execute("INSERT INTO trade_checks(src,id,stage,state,updated) VALUES('x','p','entry','checked',10)")
        j.db.execute("""INSERT INTO shadows(src,id,kind,paper,minute,side,state,known,ended,risk,net)
                      VALUES('x','s','current','p',5,-1,'closed',80,70000,2,-1)""")
        j.db.execute("""INSERT INTO outcomes(src,id,book,paper,status,known)
                      VALUES('x','d','demo','p','rejected',90000)""")
        self.assertIsNone(observatory.memory(j,'x',5,-1,90))
        m=observatory.memory(j,'x',5,-1,91)
        self.assertEqual((m["execution_misses"],m["mean_r"],m["simulated"]),(1,-.5,True))
        j.db.execute("UPDATE outcomes SET status='filled'")
        self.assertIsNone(observatory.memory(j,'x',5,-1,92))
