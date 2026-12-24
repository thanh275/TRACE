"""Reconcile only the completed Trial14 round trip. All files are temporary."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from engine import recovery
from engine.market import Market
from test_safety import NOW
import test_settlement


class Reconnect(unittest.TestCase):
    def setUp(self):
        f=test_settlement.Closing()
        self.addCleanup(f.doCleanups)
        f.setUp()
        d=f.d
        d["last_gap"]=dict(start=NOW-15,end=NOW-13,exposure=True,uncertain=True,continuous=False)
        f.ctrl.lock("gap")
        f.ctrl.persist()
        with patch("engine.recovery.now",return_value=NOW-13):
            self.case=recovery.begin(f.j,d,NOW-40)
        f.ingest(2)
        self.minute=NOW-40
        self.src=d["source"]
        self.market=market=Market(f.home/"quotes.sqlite")
        self.addCleanup(market.close)
        market.db.execute("INSERT INTO bars VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                          (self.src,self.minute,2500,2500,2498,2498,4,1,1,1,1))
        for i,price in enumerate([2500,2499,2499,2498]):
            market.db.execute("INSERT INTO ticks VALUES(?,?,?,?,?,?)",
                              (self.src,(self.minute+5+i*12)*1000,0,price,price+.2,6))
        self.t=NOW+25
        g=dict(f.confirm,revision="23.17",lock="gap",paused=True,continuous_since=NOW-14,liquidate=True)
        self.app=SimpleNamespace(account=f.flat,guard=g,d=d,src=self.src,control=f.ctrl,market=market,
                j=f.j,terminal=f.term,offline=False,available_space=True,receipt={},settings={"research":True},
                frames=SimpleNamespace(profiles={}),info={"conflicts":0},quality={"state":"ok"},
                link=SimpleNamespace(message=""),due=lambda *args:True)
        self.advance(0)
        f.ctrl.observe(f.flat,g)
        self.assertEqual(d['locks'],['gap'])
        for name,value in [('demo_learning.build_allowed',True),('demo_frames.reopen',{5:True})]:
            helper=patch('engine.'+name,return_value=value)
            helper.start()
            self.addCleanup(helper.stop)
        self.path=f.home/'gap.tsv'

    def advance(self,n):
        self.t+=n
        self.app.account.update(observed=self.t,utc=self.t,server_time=self.t,tick_ms=self.t*1000)
        self.app.guard.update(utc=self.t,beat=self.t)
        self.app.last_snapshot=self.t

    def step(self):
        return recovery.settle_gap(self.app,self.t)

    def test_two_samples_then_ea_ack_then_resume(self):
        self.assertFalse(self.step())
        self.assertFalse(self.path.exists())
        self.advance(1)
        self.assertFalse(self.step())
        self.assertTrue(self.path.exists())
        self.assertEqual(self.app.d['locks'],['gap'])
        self.app.guard.update(lock='ok',liquidate=False)
        self.advance(1)
        self.assertTrue(self.step())
        self.assertEqual(self.app.d['locks'],[])
        self.assertEqual(self.app.d['resolved_gap'],self.case['id'])
        self.assertEqual(self.app.d['peak'],10003)
        self.assertFalse(self.app.d['last_gap']['uncertain'])
        self.assertFalse(self.step())
        self.app.control.lock("gap")
        self.assertNotEqual(recovery.begin(self.app.j,self.app.d,NOW)['id'],self.case['id'])

    def test_incomplete_minute_waits_and_requests_repair(self):
        self.market.db.execute("DELETE FROM ticks WHERE bid=2498")
        self.assertFalse(self.step())
        self.advance(2)
        self.assertFalse(self.step())
        self.assertFalse(self.path.exists())
        self.assertTrue((self.path.parent/'past.run').is_file())

    def test_pause_other_lock_or_wrong_session_cannot_issue(self):
        app=self.app
        for collection,changes in [(app.d,dict(locks=['gap','emergency'],pending={'id':'x'},paused=True)),
                (app.account,dict(positions=[{}],orders=[{}],foreign=True,balance=1,connected=False)),
                (app.guard,dict(revision='23.16',pending=True,closing=True,owned=[91],cash_changed=True,
                    drawdown=True,position=29,lock='sl',history=False,session='bad',ready=False,foreign=True))]:
            for k,v in changes.items():
                old=collection[k]
                collection[k]=v
                for _ in range(2):
                    self.advance(1)
                    self.assertFalse(self.step(),k)
                    self.assertFalse(self.path.exists(),k)
                collection[k]=old

    def test_price_excursion_prevents_release(self):
        self.market.db.execute("UPDATE ticks SET ask=5600 WHERE bid=2499")
        for _ in range(3):
            self.advance(1)
            self.assertFalse(self.step())
        self.assertFalse(self.path.exists())

    def test_changed_boot_needs_new_evidence(self):
        self.step()
        self.advance(1)
        self.app.guard['boot']+=1
        self.step()
        self.assertFalse(self.path.exists())

    def test_exception_cannot_cover_mismatched_ohlc(self):
        self.market.db.execute("DELETE FROM ticks WHERE bid=2498")
        self.app.receipt.update(build_time=self.t,gap_release=recovery.gap_scope(self.app.d,self.case))
        self.step()
        self.advance(11)
        self.step()
        self.advance(1)
        self.step()
        self.assertFalse(self.path.exists())

    def test_missing_row_consent_is_case_specific_and_never_invents_a_tick(self):
        self.market.db.execute("DELETE FROM ticks WHERE bid=2499 AND t=?",((self.minute+17)*1000,))
        self.app.receipt.update(build_time=self.t,gap_release='0'*64)
        self.step()
        self.advance(11)
        self.step()
        self.advance(1)
        self.step()
        self.assertFalse(self.path.exists())
        self.app.receipt.update(gap_release=recovery.gap_scope(self.app.d,self.case))
        self.step()
        self.advance(1)
        self.step()
        self.assertTrue(self.path.exists())
        self.assertEqual(self.market.db.execute('select count(*) from ticks').fetchone()[0],3)
        self.app.guard.update(lock="ok",liquidate=False)
        self.advance(1)
        self.assertTrue(self.step())
        self.assertTrue(self.app.d["last_gap"]["owner_exception"])

    def test_actual_reader_backfill_without_flag_conflict(self):
        from sample import frame
        rows=self.market.ticks(self.app.account,0,2**62)
        self.market.db.execute("DELETE FROM ticks")
        self.step()
        head=["ticks","21.1",self.app.account["account"],"XAUUSD","recorded",
              self.minute*1000,(self.minute+60)*1000-1]
        frame(self.path.parent,"past",head,rows)
        self.advance(1)
        self.assertFalse(self.step())
        self.assertEqual(self.market.ticks(self.app.account,0,2**62),rows)
        self.assertFalse(self.path.exists())

    def test_drop_between_app_polls_invalidates_plan(self):
        from engine.mt5_link import DemoLink
        from unittest.mock import Mock
        app=self.app
        app.plans=Mock()
        app.watch=Mock()
        app.reviews_ai=Mock()
        app.frame_book=SimpleNamespace(notes={})
        app.read_error=False
        app.timers={}
        link=DemoLink()
        link.observe(app,self.t)
        self.advance(1)
        app.guard["continuous_since"]=self.t
        link.observe(app,self.t)
        self.assertTrue(link.message)
        app.plans.clear.assert_called_once()
        app.reviews_ai.invalidate.assert_called_once()
