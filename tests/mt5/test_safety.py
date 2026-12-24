import copy
from pathlib import Path
import tempfile
import unittest
from engine.market import Bridge
from engine.journal import Journal
from engine.safety import (Safety, Denied, risk_for, choose_volume, reference, gate,
                           guard_actions, exit_options, registry_choice, Confirmations)
from sample import account

NOW=1765152100
CAPS={"position":34.0,"total":40.0,"daily":85.0}
PROOF={"owner":True,"protected":True,"strategy":"1e"*10,"version":"ab"*32,
       "cost":8,"slippage":.12,"news":False}


class Scenario(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp=Path(temp.name).resolve()
        account(self.temp,now=NOW,terminal_trade=1)
        self.a=Bridge(self.temp).read_account(NOW)
        self.j=Journal(self.temp)
        self.addCleanup(self.j.close)
        self.s=Safety(self.j)
        self.guard=dict(connected=True,account=self.a["account"],symbol="XAUUSD",ready=True,unique=True,
                        enabled=True,owned=[],utc=NOW,paused=False,beat=NOW,history=True,flat=True,lock="ok",session="-",peak=0,day_key=NOW//86400,day_base=10000)
        self.proof=dict(PROOF,source=self.a["source"])
        self.s.activate(self.a,self.guard,CAPS,self.proof,10000)
        self.guard.update(session=self.s.data["session"],proof=self.proof["version"])
        self.s.observe(self.a,self.guard)
        self.pos=dict(ticket=78,id=77,ours=True,gold=True,side=0,volume=.1,entry=2488.,sl=2487.,tp=2512.,profit=0,swap=0)

    def test_01_accounts_and_double_writer(self):
        self.assertEqual(gate(self.s.data,self.a,self.guard,self.proof["strategy"]),[])
        for a,g in ((dict(self.a,environment="real"),self.guard),(dict(self.a,server="Exness-MT5Trial2"),self.guard),
                   (self.a, dict(self.guard,unique=False)),(dict(self.a,symbol="XAUUSDm"),self.guard),
                   (self.a,dict(self.guard,session="old"))):
            with self.subTest(a=a["symbol"],g=g["unique"]):
                self.assertTrue(gate(self.s.data,a,g,self.proof["strategy"]))
                self.assertFalse(guard_actions(self.s.data,a,g,emergency=True))

    def test_02_pending_and_partial(self):
        plan=self.s.intention(self.a,self.guard,self.proof["strategy"],1,2498,2503,NOW)
        self.assertGreater(plan["volume"],0)
        self.assertEqual(self.j.control()["pending"]["id"],plan["id"])
        with self.assertRaises(Denied):
            self.s.intention(self.a,self.guard,self.proof["strategy"],1,2498,2503,NOW)
        self.s.response(plan["id"],"partial")
        self.assertTrue(self.s.data["pending"])
        self.s.response(plan["id"],"accepted")
        self.assertTrue(self.s.data["pending"])
        self.s.response(plan["id"],"filled",reconciled=True)
        self.assertFalse(self.s.data["pending"])

    def test_03_orders_and_race(self):
        with self.assertRaises(Denied):
            self.s.intention(self.a,self.guard,self.proof["strategy"],1,2498,2503,NOW,order_type="limit")
        self.a["orders"]=[dict(ticket=17,ours=1,gold=1,volume=.03),dict(ticket=18,ours=0,gold=1,volume=.03)]
        self.guard["orders"]=[17]
        self.assertEqual([x["ticket"] for x in guard_actions(self.s.data,self.a,self.guard)],[17])
        self.a.update(orders=[],positions=[dict(self.pos,sl=0)])
        self.guard["owned"]=[77]
        self.assertEqual(guard_actions(self.s.data,self.a,self.guard)[0]["action"],"close")

    def test_04_never_reassign_open(self):
        for m in ["hedging","netting"]:
            self.a.update(positions=[self.pos],margin_mode=m)
            self.assertTrue(gate(self.s.data,self.a,self.guard,"new"))
            self.assertFalse(guard_actions(self.s.data,self.a,self.guard,emergency=True))

    def test_05_unprotected_and_partial_close(self):
        self.a["positions"]=[dict(self.pos,sl=0)]
        self.guard["owned"]=[77]
        self.s.observe(self.a,self.guard)
        self.assertIn("sl",self.s.data["locks"])
        self.assertFalse(guard_actions(self.s.data,dict(self.a,terminal_trade=0),self.guard))
        self.a["positions"][0]["volume"]=.02
        self.assertEqual(guard_actions(self.s.data,self.a,self.guard)[0]["volume"],.02)

    def test_06_gap_three_branches(self):
        self.s.disconnect()
        self.s.observe(self.a,self.guard)
        self.assertFalse(self.s.data["gap"])
        self.assertNotIn("gap",self.s.data["locks"])
        self.a["positions"]=[self.pos]
        self.guard["owned"]=[77]
        self.s.observe(self.a,self.guard)
        self.s.disconnect()
        self.a["positions"]=[]
        self.s.observe(self.a,self.guard)
        self.assertIn("gap",self.s.data["locks"])
        self.s.observe(dict(self.a,equity=7000),self.guard)
        self.assertIn("drawdown",self.s.data["locks"])

    def test_07_caps_preflight(self):
        caps=dict(CAPS,total=None)
        with self.assertRaises(Denied):
            self.s.activate(self.a,self.guard,caps,self.proof,10000)
        for a in (dict(self.a,free=.01),dict(self.a,trade_mode=1),dict(self.a,fresh=False)):
            with self.assertRaises(Denied):
                self.s.intention(a,self.guard,self.proof["strategy"],1,2498,2503,NOW)
        self.s.observe(dict(self.a,equity=9915),self.guard)
        self.assertIn("day",self.s.data["locks"])
        tomorrow=dict(self.a,equity=9915,server_time=NOW+86400)
        self.s.observe(tomorrow,self.guard)
        self.assertIn("day",self.s.data["locks"])
        self.assertEqual(self.s.data["day"],NOW//86400)
        self.s.observe(tomorrow,dict(self.guard,day_key=NOW//86400+1,day_base=9915))
        self.assertNotIn("day",self.s.data["locks"])
        self.assertEqual(self.s.data["day_base"],9915)
        self.assertEqual(choose_volume(3,.01,.01,10,320),0)
        self.assertAlmostEqual(risk_for(.1,2500,2498,100,.15,8),22.3)

    def test_08_threshold_persist_owner_new_session(self):
        high=dict(self.a,equity=12000)
        self.s.observe(high,self.guard)
        self.s.observe(dict(self.a,equity=8400),self.guard)
        restored=Safety(self.j)
        self.assertIn("drawdown",restored.data["locks"])
        restored.observe(dict(self.a,equity=10050,server_time=NOW+86400),self.guard)
        self.assertIn("drawdown",restored.data["locks"])
        self.assertEqual(restored.data["peak"],12000)
        with self.assertRaises(Denied):
            restored.activate(self.a,self.guard,CAPS,self.proof,10000)
        previous=restored.data["session"]
        proof=dict(self.proof,investigation="cc"*32,recovery=True,reopen=True)
        restored.activate(self.a,self.guard,CAPS,proof,10000)
        self.assertNotEqual(previous,restored.data["session"])
        self.assertEqual(restored.data["peak"],10000)
        self.assertEqual(restored.data["lifetime_peak"],12000)
        self.assertTrue(self.j.get("capital:"+previous))

    def test_12_registry(self):
        entries=[dict(id="new",ok=True,compatible=True,until=NOW+1,declined=True),
                 dict(id="old",ok=True,compatible=True,until=NOW+1,declined=False)]
        self.assertEqual(registry_choice(entries,NOW),"old")
        entries[1]["compatible"]=False
        self.assertIsNone(registry_choice(entries,NOW))
        self.assertIsNone(registry_choice(entries,NOW+2))

    def test_13_no_heartbeat(self):
        self.guard.update(utc=NOW-30)
        self.assertTrue(gate(self.s.data,self.a,self.guard,self.proof["strategy"]))

    def test_05_show_close_confirmation_shortfall(self):
        from engine.safety import protection_warning
        a=dict(self.a,positions=[self.pos])
        g=dict(self.guard,owned=[77],flat=False,closing=True,retcode=10010)
        d=self.s.data
        self.assertIn("một phần",protection_warning(d,a,g))
        self.assertIn("10006",protection_warning(d,a,dict(g,retcode=10006)))
        self.assertIn("chưa có quyền",protection_warning(d,a,dict(g,enabled=False)))
        self.assertIn("không gửi lại",protection_warning(d,a,dict(g,retcode=0)))
        self.assertIn("Chưa xác minh",protection_warning(dict(d,exposure=True),a,None))
        self.assertFalse(protection_warning(d,self.a,self.guard))
        self.assertFalse(protection_warning(dict(d,enabled=False),a,g))
        self.assertFalse(protection_warning(d,self.a,dict(g,flat=True)))

    def test_14_protected_exit_must_have_current_evidence(self):
        self.a["positions"]=[self.pos]
        self.guard.update(owned=[77],flat=False)
        for change in (dict(history=False),dict(ready=False),dict(lock="sl"),dict(closing=True),
                       dict(pending=True),dict(liquidate=True),dict(enabled=False),dict(flat=True)):
            self.assertNotIn("protected_quit",exit_options(self.a,dict(self.guard,**change)),change)
        self.assertNotIn("protected_quit",exit_options(dict(self.a,positions=[]),self.guard))
        self.assertNotIn("protected_quit",exit_options(dict(self.a,can_ea=0),self.guard))

    def test_14_exit_and_pause(self):
        self.a["positions"]=[self.pos]
        self.guard.update(owned=[77],flat=False)
        self.assertEqual(set(exit_options(self.a,self.guard)),{"close","background","protected_quit"})
        self.assertNotIn("protected_quit",exit_options(dict(self.a,positions=[dict(self.pos,sl=0)]),self.guard))
        self.assertNotIn("background",exit_options(self.a,None))
        self.s.pause(True)
        self.assertTrue(Safety(self.j).data["paused"])
        self.s.halt()
        self.s.pause(False)
        self.assertIn("emergency",self.s.data["locks"])

    def test_15_single_use_confirmation(self):
        c=Confirmations()
        scope=reference(self.a,self.s.data)
        q=c.issue("close",scope,{},NOW)
        with self.assertRaises(Denied):
            c.consume(q["nonce"],"other",NOW)
        q=c.issue("close",scope,{},NOW)
        self.assertEqual(c.consume(q["nonce"],scope,NOW)["action"],"close")
        with self.assertRaises(Denied):
            c.consume(q["nonce"],scope,NOW)
        q=c.issue("close",scope,{},NOW)
        with self.assertRaises(Denied):
            c.consume(q["nonce"],scope,NOW+70)

    def test_06_demand_continuous_ea_evidence(self):
        pos=dict(self.pos)
        self.a["positions"]=[pos]
        self.guard.update(owned=[pos["id"]],flat=False,peak=12000,boot=NOW-100,continuous_since=NOW-100)
        self.s.observe(self.a,self.guard)
        self.s.disconnect()
        a=dict(self.a,observed=NOW+15,utc=NOW+15,equity=10800)
        g=dict(self.guard,utc=NOW+15,peak=12300)
        self.s.observe(a,g)
        self.assertFalse(self.s.data["gap"])
        self.assertNotIn("gap",self.s.data["locks"])
        self.assertEqual(self.s.data["peak"],12300)
        self.s.disconnect()
        self.s.observe(dict(a,observed=NOW+50),dict(g,utc=NOW+50,continuous_since=NOW+20))
        self.assertIn("gap",self.s.data["locks"])

    def test_02_no_foreign_lock_while_owned_fill_arrives(self):
        p=self.s.intention(self.a,self.guard,self.proof["strategy"],1,2498,2503,NOW)
        self.a["positions"]=[dict(self.pos)]
        g=dict(self.guard,decision=p["id"],pending=True,flat=False)
        self.s.observe(self.a,g)
        self.assertNotIn("foreign",self.s.data["locks"])
        self.assertTrue(gate(self.s.data,self.a,g,self.proof["strategy"]))
        self.s.observe(self.a,dict(g,pending=False))
        self.assertIn("foreign",self.s.data["locks"])

    def test_13_guard_must_observe_run_permission(self):
        for guard in [dict(self.guard,paused=True),dict(self.guard,beat=NOW-4)]:
            self.assertTrue(gate(self.s.data,self.a,guard,self.proof["strategy"]))

    def test_06_peak_survives_partial_observation(self):
        self.s.observe(dict(self.a,equity=12000,positions=[self.pos]),None)
        self.assertEqual(self.j.control()["peak"],12000)
        self.assertTrue(self.j.control()["gap"]["exposure"])
        self.s.observe(dict(self.a,equity=8400),dict(self.guard,history=False))
        self.assertIn("drawdown",self.j.control()["locks"])
        self.s.observe(dict(self.a,equity=10700),self.guard)
        self.assertIn("gap",self.j.control()["locks"])
        self.assertIn("drawdown",self.j.control()["locks"])
        self.assertEqual(self.j.control()["peak"],12000)

    def test_06_ignore_wrong_account_and_late_transfer(self):
        for a in [dict(self.a,account="ba"*16),dict(self.a,environment="real"),dict(self.a,utc=NOW-10)]:
            self.s.observe(dict(a,equity=1),None)
        self.assertNotIn("drawdown",self.j.control()["locks"])
        self.s.observe(dict(self.a,balance=21000,equity=21200),None)
        self.s.observe(dict(self.a,balance=10000,equity=10000),dict(self.guard,history=False))
        self.assertEqual(self.s.data["peak"],10000)
        self.s.observe(self.a,dict(self.guard,cash_changed=True))
        self.assertIn("cash",self.s.data["locks"])
        self.assertNotIn("drawdown",self.s.data["locks"])
        self.assertEqual(self.s.data["peak"],10000)

    def test_07_tp_support(self):
        self.assertTrue(gate(self.s.data,dict(self.a,order_mode=17),self.guard,self.proof["strategy"]))
