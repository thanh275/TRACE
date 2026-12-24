"""Closing races with a real Journal and synthetic MT5 packets, never a running account."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from engine import demo_learning, recovery
from engine.journal import Journal
from engine.safety import Safety, gate
from engine.terminal import Terminal, add_decision
from sample import account
from test_terminal import deals, status
from test_safety import CAPS, PROOF, NOW


class Closing(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home=Path(temp.name).resolve()
        self.j=Journal(self.home)
        self.addCleanup(self.j.close)
        self.ctrl=Safety(self.j)
        account(self.home,now=NOW,terminal_trade=1,server="Exness-MT5Trial14")
        status(self.home)
        self.term=Terminal(self.home)
        a=self.term.read_account(NOW)
        g=self.term.read_guard(a)
        proof=dict(PROOF,source=a['source'],approved_at=NOW-60,lot=.01,mode=demo_learning.MODE,
                   build="1883c986c9eedbd1ae3fdfded320bcab9c25b279952aed95f26d9a1a85126287")
        self.ctrl.activate(a,g,CAPS,proof,10000)
        self.d=self.ctrl.data
        session=self.d['session']
        key='ab'*10
        self.g=dict(g,proof=PROOF['version'],session=session,decision=key,result="filled",
                    order=701,position=91,learning=True,learning_capable=True,boot=NOW-80,
                    continuous_since=NOW-70,last_deal_utc=NOW,peak=10003)
        self.p=dict(ticket=93,id=91,ours=True,gold=True,side=1,volume=.01,entry=2500,sl=2503,tp=2495)
        self.a=dict(a,positions=[self.p])
        self.flat=dict(a,balance=10001.4,equity=10001.4,utc=NOW+1,observed=NOW+1)
        self.confirm=dict(self.g,utc=NOW+1,beat=NOW+1)
        self.ctrl.observe(a,dict(self.g,decision="-",result="-",order=0,position=0,last_deal_utc=0))
        plan=dict(id=key,price=2500,sl=2503,tp=2495,session=session,side=-1,strategy=proof['strategy'],
                  volume=.01,created=NOW-30,state='filled',learning=True,risk=3,
                  protection=[dict(phase='reduce',t=NOW,ticket=93,volume=.01)],
                  history=[dict(position=91,order=701,state="filled")])
        add_decision(self.j,a,plan)
        self.rows=[["deal",71,701,91,(NOW-30)*1000,0,1,.01,2500,0,0,0,0,3,"DEAL_REASON_EXPERT",key],
                   ["deal",72,702,91,NOW*1000,1,0,.01,2498.6,1.4,0,0,0,3,"DEAL_REASON_EXPERT","-"]]
        self.ingest(1)
        self.held=dict(self.g,flat=False,owned=[91],last_deal_utc=NOW-30)
        self.ctrl.observe(self.a,self.held)
        self.assertFalse(self.d['locks'])

    def ingest(self,n):
        deals(self.home,self.d['session'],self.rows[:n])
        self.term.ingest(self.j,self.a,self.g)

    def test_guard_leads_then_reader_catches_up(self):
        self.ingest(2)
        self.ctrl.observe(self.a,self.g)
        self.assertFalse(self.d["locks"])
        self.assertTrue(gate(self.d,self.a,self.g,PROOF["strategy"]))
        self.assertTrue(self.d.get("settling"))
        self.ctrl=Safety(self.j)
        self.ctrl.observe(self.flat,self.confirm)
        self.assertFalse(self.ctrl.data.get("settling"))
        self.assertFalse(gate(self.ctrl.data,self.flat,self.confirm,PROOF["strategy"]))
        self.assertEqual(self.ctrl.data["peak"],10003)

    def test_guard_flat_without_exit_never_allows_new_order(self):
        self.ctrl.observe(self.a,self.g)
        self.ctrl.observe(self.flat,self.confirm)
        self.assertTrue(gate(self.d,self.flat,self.confirm,PROOF['strategy']))
        self.ingest(2)
        self.ctrl.observe(self.flat,self.confirm)
        self.assertFalse(gate(self.d,self.flat,self.confirm,PROOF['strategy']))

    def test_absent_fill_does_not_expire_into_permission(self):
        self.ctrl.observe(self.a,self.g)
        for seconds in range(1,21):
            a=dict(self.flat,observed=NOW+seconds,utc=NOW+seconds)
            g=dict(self.g,utc=NOW+seconds,beat=NOW+seconds)
            self.ctrl.observe(a,g)
            self.assertTrue(gate(self.d,a,g,PROOF['strategy']))
        self.assertIn("ambiguous",self.d['locks'])

    def test_reader_leads_and_both_lead_history(self):
        self.ctrl.observe(self.flat,self.held)
        self.ctrl.observe(self.flat,self.confirm)
        self.assertTrue(gate(self.d,self.flat,self.confirm,PROOF['strategy']))
        self.ingest(2)
        self.ctrl.observe(self.flat,self.confirm)
        self.assertFalse(gate(self.d,self.flat,self.confirm,PROOF['strategy']))

    def test_different_position_stays_locked(self):
        self.ingest(2)
        self.ctrl.observe(dict(self.a,positions=[dict(self.p,id=92)]),self.g)
        self.ctrl.observe(self.flat,self.confirm)
        self.assertIn("foreign",self.d["locks"])

    def test_external_during_settlement_stays_locked(self):
        self.ingest(2)
        self.ctrl.observe(self.a,self.g)
        self.ctrl.observe(dict(self.a,positions=[dict(self.p,ours=False)],foreign=True),self.g)
        self.ctrl.observe(self.flat,self.confirm)
        self.assertIn("foreign",self.d["locks"])

    def legacy(self):
        self.ingest(2)
        self.ctrl.lock("foreign")
        self.ctrl.persist()
        with patch("engine.recovery.now",return_value=NOW):
            recovery.begin(self.j,self.d,NOW-60)
        self.ctrl.observe(self.flat,self.confirm)
        recovery.investigate(self.j,self.d,self.flat,self.confirm,NOW)
        self.after=dict(self.flat,utc=NOW+3,observed=NOW+3)
        self.later=dict(self.confirm,utc=NOW+3,beat=NOW+3)

    def flag_case(self):
        from engine.market import Market
        from sample import aligned
        self.legacy()
        self.assertFalse(recovery.settle_legacy(self.ctrl,self.flat,self.confirm))
        self.assertTrue(recovery.settle_legacy(self.ctrl,self.after,self.later))
        d=self.d
        boundary=NOW//60*60+120
        at=boundary+104
        self.after.update(utc=at+40,observed=at+40,server_time=at+40)
        self.later.update(beat=at+40,utc=at+40,paused=True)
        d.update(paused=True)
        decision=dict(prior_session=d["session"],base=d["base"],caps=d["caps"],source=d["source"],
                      protection=recovery.OPEN_MINUTE_BUILD,boot=self.g["boot"],reviewed=True)
        d["proof"].update(build=recovery.OPEN_MINUTE_BUILD,accepted=True,
                          frame_approval=self.j.archive.store(dict(t=NOW+15,decision=decision)))
        self.ctrl.lock("quality")
        self.ctrl.persist()
        with patch("engine.recovery.now",return_value=at):
            recovery.begin(self.j,d,boundary)
            self.assertTrue(recovery.investigate(self.j,d,self.after,self.later,boundary))
        m=Market(self.home/"test.sqlite")
        self.addCleanup(m.close)
        rows=list(aligned(801,boundary-799*60))
        row=rows[-1]
        row[5]=4
        ticks=[(row[0]*1000+i,0,x,x+.1,6) for i,x in enumerate(row[1:5])]
        with m.db:
            m._insert(d["source"],"bars",list(map(tuple,rows)),at+40)
            m._insert(d["source"],"ticks",ticks,at+40)
            m._insert(d["source"],"ticks",[(*ticks[1][:4],134)],at-1)
        return m

    def test_recovered_minute_never_clears_separate_emergency(self):
        m=self.flag_case()
        a,g=self.after,self.later
        minute=a["utc"]//60*60-60
        self.ctrl.lock("emergency")
        self.ctrl.persist()
        g.update(ack="a"*32,lock="emergency",liquidate=True)
        self.j.put("last_stop",dict(id=g["ack"],t=a["utc"],action="emergency",done=True,ack=True))
        self.j.put("last_src",self.d["source"])
        with patch("engine.journal.now",return_value=minute+60):
            self.j.event("danger","Còn 1 khác biệt về tick hoặc nến M1 chưa xác minh với MT5.")
        with patch("engine.recovery.now",return_value=a["utc"]):
            self.assertTrue(recovery.investigate(self.j,self.d,a,g,minute))
        self.assertIsNone(recovery._stopped_tick_proof(self.j,self.d,a,dict(g,ack="b"*32),m))
        self.assertFalse(recovery.settle_flag(self.ctrl,a,g,m))
        self.assertTrue(recovery.settle_flag(self.ctrl,dict(a,utc=a["utc"]+1,observed=a["utc"]+1,server_time=a["utc"]+1),
                        dict(g,utc=g["utc"]+1,beat=g["beat"]+1),m))
        after=Safety(self.j).data
        self.assertEqual(after["locks"],["emergency"])
        self.assertTrue(after["paused"])
        self.assertTrue(gate(after,a,g,after["strategy"]))

    def test_flag_recovery_only_once_while_paused(self):
        m=self.flag_case()
        a,g=self.after,self.later
        before=dict(self.d)
        self.assertFalse(recovery.settle_flag(self.ctrl,a,g,m))
        self.assertFalse(recovery.settle_flag(self.ctrl,a,g,m))
        self.assertTrue(recovery.settle_flag(self.ctrl,dict(a,utc=a["utc"]+1,observed=a["utc"]+1,server_time=a["utc"]+1),
                       dict(g,utc=g["utc"]+1,beat=g["beat"]+1),m))
        saved=Safety(self.j).data
        self.assertEqual(saved["locks"],[])
        self.assertTrue(saved["paused"])
        for k in ("caps","base","balance","peak","proof","session"):
            self.assertEqual(saved[k],before[k])
        self.ctrl.lock("quality")
        self.assertIsNone(recovery._flag_proof(self.j,self.d,a,g,m))

    def test_flag_does_not_clear_changed_evidence_or_exposure(self):
        m=self.flag_case()
        def proof(a=self.after,g=self.later,**changes):
            return recovery._flag_proof(self.j,dict(self.d,**changes),a,g,m)
        self.assertTrue(proof())
        for change in (dict(locks=["quality","gap"]),dict(paused=False),dict(pending={"id":"x"}),
                       dict(exposure=True),dict(peak=1),dict(last_gap={"uncertain":True})):
            self.assertFalse(proof(**change))
        for change in (dict(orders=[1]),dict(fresh=False),dict(positions=[1]),dict(foreign=True)):
            self.assertFalse(proof(a=dict(self.after,**change)))
        for change in (dict(history=False),dict(paused=False),dict(lock="cash"),dict(pending=True)):
            self.assertFalse(proof(g=dict(self.later,**change)))
        m.db.execute("BEGIN")
        m.db.execute("UPDATE bars SET rsi=rsi+4 WHERE t=(SELECT max(t) FROM bars)")
        self.assertFalse(proof())
        m.db.rollback()
        self.assertTrue(proof())
        m.db.execute("UPDATE ticks SET ask=ask+.1")
        self.assertFalse(proof())

    def test_legacy_repair_requires_two_independent_observations(self):
        self.legacy()
        self.assertTrue(hasattr(recovery,'settle_legacy'))
        for _ in range(2):
            self.assertFalse(recovery.settle_legacy(self.ctrl,self.flat,self.confirm))
        self.assertIn("foreign",self.d["locks"])
        before=(self.d['peak'],self.d['base'],self.d['caps'],self.d['proof'],self.d['session'])
        self.assertTrue(recovery.settle_legacy(self.ctrl,self.after,self.later))
        saved=Safety(self.j).data
        self.assertEqual(saved['locks'],[])
        self.assertEqual(before,tuple(saved[k] for k in ('peak','base','caps','proof','session')))
        self.ctrl.lock('foreign')
        self.assertFalse(recovery.settle_legacy(self.ctrl,self.after,self.later))
        self.assertIn("foreign",self.d["locks"])

    def test_legacy_wrong_account_partial_extra_lock_gap_or_unexpected_balance(self):
        self.legacy()
        self.assertTrue(hasattr(recovery,'settle_legacy'))
        for a,g in [(dict(self.after,foreign=True),self.later),(dict(self.after,balance=10005),self.later),
              (self.after,dict(self.later,continuous_since=NOW+1)),(self.after,dict(self.later,position=92)),
              (self.after,dict(self.later,foreign=True)),(self.after,dict(self.later,session="cd"*16)),
              (self.after,dict(self.later,last_deal_utc=NOW+1)),(self.after,dict(self.later,pending=True)),
              (self.after,dict(self.later,history=False)),(self.after,dict(self.later,closing=True)),
              (self.after,dict(self.later,lock='gap'))]:
            self.assertFalse(recovery.settle_legacy(self.ctrl,self.flat,self.confirm))
            self.assertFalse(recovery.settle_legacy(self.ctrl,a,g))
            self.assertIn('foreign',self.d['locks'])
        self.ctrl.lock('drawdown')
        self.assertFalse(recovery.settle_legacy(self.ctrl,self.flat,self.confirm))
        self.assertFalse(recovery.settle_legacy(self.ctrl,self.after,self.later))
        self.assertEqual(self.d['locks'],['foreign','drawdown'])

    def test_server_tp_and_legacy_missing_note_are_correlated_by_position(self):
        self.rows[1][13:15]=[5,"DEAL_REASON_TP"]
        self.ingest(2)
        self.ctrl.observe(self.a,self.g)
        self.ctrl.observe(self.flat,self.confirm)
        self.assertFalse(gate(self.d,self.flat,self.confirm,PROOF['strategy']))

    def test_legacy_does_not_infer_expert_from_profit(self):
        self.rows[1][13:15]=[5,"DEAL_REASON_TP"]
        self.legacy()
        self.assertFalse(recovery.settle_legacy(self.ctrl,self.flat,self.confirm))
        self.assertFalse(recovery.settle_legacy(self.ctrl,self.after,self.later))
        self.assertIn('foreign',self.d['locks'])

    def test_legacy_missing_entry_evidence_keeps_lock(self):
        self.legacy()
        with self.j.db:
            self.j.db.execute("DELETE FROM fills WHERE deal='71'")
        self.assertFalse(recovery.settle_legacy(self.ctrl,self.flat,self.confirm))
        self.assertFalse(recovery.settle_legacy(self.ctrl,self.after,self.later))
        self.assertIn('foreign',self.d['locks'])

    def test_inconsistent_guard_cannot_reopen_while_ledger_partial(self):
        self.ingest(2)
        inconsistent=dict(self.g,owned=[91])
        self.ctrl.observe(self.flat,inconsistent)
        self.assertTrue(gate(self.d,self.flat,inconsistent,PROOF["strategy"]))
        self.term.beat(self.flat,self.d,inconsistent,True,NOW)
        self.assertIn("\tpause\t",(self.home/"run.tsv").read_text())

    def test_live_clock_phasing_does_not_move_the_baseline_forever(self):
        self.legacy()
        for account_offset,guard,heartbeat in ((0,0,0),(0,1,0),(1,1,0)):
            ax=dict(self.flat,utc=NOW+account_offset,observed=NOW+guard)
            gx=dict(self.confirm,utc=NOW+guard,beat=NOW+heartbeat)
            self.assertFalse(recovery.settle_legacy(self.ctrl,ax,gx))
        self.assertTrue(recovery.settle_legacy(self.ctrl,self.flat,self.confirm))
        self.assertEqual(self.d["locks"],[])
