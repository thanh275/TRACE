import tempfile
from pathlib import Path
from unittest.mock import patch
import unittest

from engine import ledger,research
from engine.forward import Forward
from engine.journal import Journal
from engine.learning import fit_policy
from engine.replay import costs
from engine.reports import report,equity_metric,equity_summary
from engine.terminal import Terminal,add_decision,update_decision
from sample import account,series
from test_terminal import deals,status


class Ledger(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home=Path(temp.name).resolve()
        self.j=Journal(self.home)
        self.addCleanup(lambda:self.j.close())
        self.day=1735689600
        self.offset=7200
        self.utc=self.day-self.offset+10
        self.bridge=Terminal(self.home)
        account(self.home,self.utc,server_time=self.day+10,tick_ms=(self.day+10)*1000)
        status(self.home,ts=self.utc)
        self.a=self.bridge.read_account(self.utc)
        self.src=self.a["source"]
        self.g=dict(self.bridge.read_guard(self.a),session="bd"*16)
        self.id="fe"*10
        self.policy="6b"*10

    def test_cross_day_receipts_and_known_cutoff(self):
        p=dict(id=self.id,strategy=self.policy,session=self.g["session"],price=2500,side=1,
               volume=.02,state="prepared",created=self.utc-16,sl=2498,tp=2506)
        add_decision(self.j,self.a,p)
        f=[["deal",101,41,48,(self.day-5)*1000,0,0,.02,2500.1,0,-.07,0,0,3,"DEAL_REASON_EXPERT",self.id],
           ["deal",102,42,48,(self.day+2)*1000,1,1,.01,2501.1,1,-.03,0,-.1,5,"DEAL_REASON_TP","-"]]
        def ingest():
            deals(self.home,self.g["session"],f,self.day+8)
            self.bridge.ingest(self.j,self.a,self.g)
        ingest()
        self.assertEqual(report(self.j,self.src,"all")["demo"]["open"],1)
        f.append(["deal",103,44,48,(self.day+5)*1000,1,1,.01,2503.1,3,-.04,-.02,0,5,"DEAL_REASON_TP","-"])
        with patch("engine.ledger.now",return_value=self.utc+20):
            ingest()
        today=report(self.j,self.src,"day",self.offset,stamp=self.utc)
        prior=report(self.j,self.src,"day",self.offset,1,self.utc)
        self.assertEqual(prior["demo"]["trades"],0)
        self.assertEqual(prior["demo"]["open"],1)
        self.assertIsNone(prior["demo"]["net"])
        self.assertEqual(today["demo"]["trades"],1)
        self.assertEqual(today["demo"]["open"],0)
        self.assertEqual(today["demo"]["net"],3.74)
        self.assertEqual(today["demo"]["cost"],.16)
        self.assertEqual(today["demo"]["swap"],-.1)
        self.assertEqual(today["lessons"][0]["slip"],.1)
        self.assertEqual(ledger.lessons(self.j,self.src,cutoff=self.utc+19),[])
        self.assertEqual(ledger.lessons(self.j,"other"),[])
        self.assertEqual(research.research_memory(self.j,self.src,cutoff=self.utc+19),"")
        known=research.research_memory(self.j,self.src,cutoff=self.utc+21)
        self.assertIn("3.74",known)
        for private in (self.src,self.id,self.a["account"],self.a["server"],self.g["session"]):
            self.assertNotIn(private,known)
        self.j.close()
        self.j=Journal(self.home)
        self.assertEqual(known,research.research_memory(self.j,self.src,cutoff=self.utc+21))
        update_decision(self.j,self.id,"filled",dict(position=48))
        self.assertEqual(known,research.research_memory(self.j,self.src,cutoff=self.utc+21))

    def test_one_book_has_closed_before_a_gap(self):
        t=self.day+3600
        rows=list(series(640,t-60*640))
        p=fit_policy("factor",rows[:320])
        a=dict(self.a,tick_ms=(t+58)*1000,utc=t+58-self.offset,server_time=t+58)
        k=costs(a,{"receipts":2,"roundtrip_per_lot":7})
        book=Forward(self.j)
        sample=book.signal(a,rows,p,"ee"*32,k,score=1)
        self.assertTrue(sample)
        data=[((t+61)*1000,0,2500.,2500.2,6)]
        book.update(a,data,{t:(rows[-1],-1)})
        r=report(self.j,self.src,"all")
        self.assertEqual(r["books"]["A"]["open"],1)
        self.assertEqual(r["books"]["B"]["trades"],1)
        self.assertEqual(r["books"]["B"]["open"],0)
        book.update(a,[((t+100)*1000,0,2500.,2500.2,6)])
        r=report(self.j,self.src,"all")
        self.assertEqual(r["books"]["A"]["unknown"],1)
        self.assertEqual(r["books"]["A"]["open"],0)
        self.assertEqual(r["books"]["B"]["trades"],1)
        self.assertEqual(r["books"]["B"]["unknown"],0)
        self.assertEqual(r["lessons"][0]["pairs"],0)

    def test_drop_does_not_use_a_later_high(self):
        for t,v in ((60,10000),(63,7000),(65,20000),(113,15600)):
            equity_metric(self.j,self.src,t,v)
        summary=equity_summary(self.j,self.src,0,180)
        self.assertEqual(summary["max_loss"],4400)
        self.assertEqual(summary["max_pct"],30)
        self.assertEqual(summary["peak"],20000)

    def test_isolated_incidents(self):
        self.j.put("last_src",self.src)
        self.j.event("warning","Phiên 1")
        self.j.put("last_src","other")
        self.j.event("warning","Phiên 2")
        self.j.event("storage","Đã lưu")
        self.assertEqual(report(self.j,self.src,"all")["incident_count"],1)
        self.assertEqual(report(self.j,"other","all")["incidents"][0]["title"],"Phiên 2")
