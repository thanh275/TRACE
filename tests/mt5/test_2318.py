"""Independent Demo tickets and broker protection. Synthetic account only."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from engine import recovery, safety
from test_safety import NOW, PROOF
import test_settlement


class SeparateBooks(unittest.TestCase):
    def setUp(self):
        f=test_settlement.Closing()
        self.addCleanup(f.doCleanups)
        f.setUp()
        self.f=f
        self.g=dict(f.confirm,revision="23.18")
        self.external=dict(f.p,ours=False,ticket=202,id=200,profit=2.2,swap=-.1,sl=0,tp=0)
        self.order=dict(ticket=203,ours=False,gold=True)
        self.a=dict(f.flat,orders=[self.order],positions=[self.external],foreign=True,equity=10003.5)

    def test_mixed_close_and_entry(self):
        f=self.f
        f.ingest(2)
        a=safety.trace_book(self.a,self.g)
        self.assertTrue(self.a['foreign'])
        self.assertEqual((a['foreign'],a['positions'],a['orders']),(False,[],[]))
        self.assertEqual((a['equity'],a['free']),(10003.5,self.a['free']))
        f.ctrl.observe(a,self.g)
        self.assertEqual(f.d.get('settled'),self.g["decision"])
        self.assertFalse(safety.gate(f.d,a,self.g,PROOF["strategy"]))

    def test_only_trace_is_managed(self):
        g=dict(self.g,flat=False,owned=[91])
        a=safety.trace_book(dict(self.a,positions=[self.external,self.f.p]),g)
        self.assertEqual(a["positions"],[self.f.p])
        self.assertEqual([x["ticket"] for x in safety.guard_actions(self.f.d,a,g,emergency=True)],[93])
        self.assertTrue(safety.gate(self.f.d,a,g,PROOF["strategy"]))

    def test_fail_closed_for_overlap_old_ea_and_netting(self):
        for a,g in [(dict(self.a,margin_mode="netting"),self.g),(self.a,dict(self.g,revision="23.17")),
                    (dict(self.a,positions=[dict(self.external,id=91)]),self.g),
                    (dict(self.a,orders=[dict(self.order,ticket=701)]),self.g)]:
            self.assertTrue(safety.trace_book(a,g)["foreign"])

    def test_new_protocol_does_not_hide_a_trace_ticket(self):
        a=safety.trace_book(dict(self.a,positions=[dict(self.external,ours=True)]),self.g)
        self.f.ctrl.observe(a,self.g)
        self.assertIn("foreign",self.f.d["locks"])

    def prepare(self):
        f=self.f
        f.rows[1][-3:-1]=[4,"DEAL_REASON_SL"]
        f.ingest(2)
        f.ctrl.lock('foreign')
        with patch("engine.recovery.now",return_value=NOW):
            recovery.begin(f.j,f.d,NOW-60)
        self.g.update(paused=True,lock='foreign')
        f.ctrl.observe(f.flat,self.g)
        app=SimpleNamespace(account=f.flat,guard=self.g,d=f.d,j=f.j,terminal=f.term,control=f.ctrl,
            offline=False,available_space=True,settings={"research":True},frames=SimpleNamespace(profiles={}),
            info={"conflicts":0},quality={"state":"ok"},link=SimpleNamespace(message=""),last_snapshot=NOW+1)
        for name,value in [('demo_learning.build_allowed',True),('demo_frames.reopen',{5:True})]:
            helper=patch('engine.'+name,return_value=value)
            helper.start()
            self.addCleanup(helper.stop)
        return app

    def test_reclassify_only_after_ea_confirmation(self):
        app=self.prepare()
        for n in (1,2,3):
            t=NOW+n
            app.account.update(utc=t,observed=t,tick_ms=t*1000,server_time=t)
            app.guard.update(utc=t,beat=t,lock="ok" if n==3 else "foreign")
            app.last_snapshot=t
            self.assertEqual(recovery.settle_gap(app,t),n==3)
            self.assertEqual((self.f.home/'protect.tsv').exists(),n>=2)
            self.assertEqual(app.d['locks'],[] if n==3 else ['foreign'])

    def test_protection_proof_requires_a_matching_cash_change(self):
        app=self.prepare()
        case=app.j.get("incident:"+app.d["session"])
        record=app.j.archive.load(case["id"])
        v=record["orders"][0]
        first,last=v["fills"]
        first["price"],last["price"]=2500.003,2501.596
        v["net"]=last["profit"]=-1.60
        app.account["balance"]=record["balance"]-1.60
        with patch.object(app.j.archive,"load",return_value=record),patch.object(recovery,"demo_rows",return_value=[v]):
            self.assertTrue(recovery._closed_trade(app,case,True))
            for obj,changes in [(last,dict(reason=3,origin="DEAL_REASON_EXPERT",profit=-1.59,price=2501.594)),
                                (record,dict(balance=record["balance"]+.01,unresolved=1,gap={"uncertain":True}))]:
                for k,value in changes.items():
                    with patch.dict(obj,{k:value}):
                        self.assertIsNone(recovery._closed_trade(app,case,True),k)

    def test_conflicts_block_release(self):
        app=self.prepare()
        for obj,changes in [(app.guard,dict(position=95,order=700,revision="23.17",foreign=True,day_key=0,
                                      pending=True,drawdown=True,liquidate=True,lock="emergency")),
                           (app.account,dict(balance=1,margin_mode="netting",foreign=True,orders=[{}])),
                           (app.d,dict(locks=['foreign','cash'],paused=True,exposure=True))]:
            for k,v in changes.items():
                with patch.dict(obj,{k:v}):
                    self.assertFalse(recovery.settle_gap(app,NOW+1))
                    self.assertIsNone(app.gap_sample,k)
