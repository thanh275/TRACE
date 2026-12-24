"""Manual exits belong to execution safety only. Never use a live account here."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import test_settlement
from test_safety import NOW,PROOF
from engine import ledger,recovery,safety,terminal
from engine.market import FrameError


class OwnerExit(unittest.TestCase):
    def setUp(self):
        f=self.f=test_settlement.Closing()
        self.addCleanup(f.doCleanups)
        f.setUp()
        f.g.update(revision="23.21")
        f.confirm.update(revision="23.21")
        f.rows[1][13:15]=[0,"DEAL_REASON_CLIENT"]

    def excluded(self):
        f=self.f
        src=f.d["source"]
        ledger.refresh(f.j,src)
        self.assertEqual(terminal.demo_rows(f.j,src),[])
        self.assertEqual(ledger.lessons(f.j,src),[])
        for sql in ["SELECT count(*) FROM outcomes WHERE book='demo'",
                    "SELECT count(*) FROM trade_checks WHERE stage='outcome'"]:
            self.assertEqual(f.j.db.execute(sql).fetchone()[0],0)
        self.assertEqual(f.j.db.execute("SELECT count(*) FROM fills").fetchone()[0],len(f.rows))

    def test_desktop_stale_reader_then_restart(self):
        f=self.f
        f.ingest(2)
        f.ctrl.observe(f.a,f.g)
        self.assertTrue(f.d.get("settling"))
        ctrl=safety.Safety(f.j)
        ctrl.observe(f.flat,f.confirm)
        self.assertEqual(ctrl.data.get("settled"),f.g["decision"])
        self.assertFalse(safety.gate(ctrl.data,f.flat,f.confirm,PROOF["strategy"]))
        self.assertEqual(ctrl.data["balance"],f.flat["balance"])
        self.excluded()

    def test_mobile_reader_first(self):
        f=self.f
        f.rows[1][13:15]=[1,"DEAL_REASON_MOBILE"]
        f.ctrl.observe(f.flat,f.confirm)
        self.assertTrue(f.d.get("settling"))
        f.ingest(2)
        f.ctrl.observe(f.flat,f.confirm)
        self.assertFalse(f.d["locks"] or f.d.get("settling"))
        self.excluded()

    def test_web_partial_then_tp(self):
        f=self.f
        f.rows[1][13:15]=[2,"DEAL_REASON_WEB"]
        f.rows[1][7]=.005
        f.ingest(2)
        f.ctrl.observe(dict(f.a,positions=[dict(f.p,volume=.005)]),f.held)
        self.assertTrue(safety.gate(f.d,f.a,f.held,PROOF["strategy"]))
        self.assertFalse(f.d["locks"])
        f.rows.append(["deal",73,703,91,NOW*1000,1,0,.005,2495,2.5,0,0,0,5,"DEAL_REASON_TP","-"])
        f.ingest(3)
        f.ctrl.observe(f.flat,f.confirm)
        self.assertEqual(f.d.get("settled"),f.g["decision"])
        self.excluded()

    def test_invalid_manual_receipts_rollback(self):
        f=self.f
        for index,value in [(3,92),(5,2),(6,1),(7,.02),(13,1),(15,f.g["decision"])]:
            original=f.rows[1][index]
            f.rows[1][index]=value
            with self.assertRaises(FrameError,msg=str(index)):
                f.ingest(2)
            f.rows[1][index]=original
            self.assertEqual(f.j.db.execute("SELECT count(*) FROM fills").fetchone()[0],1)

    def test_legacy_lock_requires_bound_evidence_and_ack(self):
        f=self.f
        g=dict(f.confirm,lock="foreign",paused=True)
        f.ctrl.observe(f.flat,g)
        with patch("engine.recovery.now",return_value=NOW+1):
            recovery.begin(f.j,f.d,NOW-60)
        for delta in range(2,15):
            f.ctrl.observe(dict(f.flat,observed=NOW+delta,utc=NOW+delta),dict(g,utc=NOW+delta,beat=NOW+delta))
        with patch("engine.recovery.now",return_value=NOW+14):
            recovery.begin(f.j,f.d,NOW-60)
        self.assertEqual(f.d["locks"],["foreign","ambiguous"])
        f.ingest(2)
        f.ctrl.observe(f.flat,g)
        app=SimpleNamespace(account=f.flat,guard=g,d=f.d,j=f.j,terminal=f.term,control=f.ctrl,
            offline=False,available_space=True,settings={"research":True},frames=SimpleNamespace(profiles={}),
            info={"conflicts":0},quality={"state":"ok"},link=SimpleNamespace(message=""),last_snapshot=NOW+15)
        with patch("engine.demo_learning.build_allowed",return_value=True),patch("engine.demo_frames.reopen",return_value={5:True}):
            for n in (15,16,17):
                t=NOW+n
                f.flat.update(utc=t,observed=t,tick_ms=t*1000,server_time=t)
                g.update(utc=t,beat=t,lock="ok" if n==17 else "foreign")
                app.last_snapshot=t
                if n==15:
                    for obj,changes in [(g,dict(order=777,revision="23.18",drawdown=True,lock="emergency")),
                                        (f.d,dict(locks=["foreign","ambiguous","cash"],settled="-",gap={"start":t}))]:
                        for k,v in changes.items():
                            with patch.dict(obj,{k:v}):
                                self.assertFalse(recovery.settle_gap(app,t))
                                self.assertIsNone(app.gap_sample,k)
                self.assertEqual(recovery.settle_gap(app,t),n==17)
                self.assertEqual((f.home/"manual.tsv").exists(),n>=16)
                self.assertEqual(f.d["locks"],[] if n==17 else ["foreign","ambiguous"])
        self.excluded()
