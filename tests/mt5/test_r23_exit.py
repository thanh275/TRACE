import unittest
from engine import replay, learning, frames
from sample import aligned
from engine.safeio import digest
from test_adaptation import trend


class ExitRules(unittest.TestCase):
    def setUp(self):
        self.k=dict(profile=frames.defaults(),capital=10000,measured=True,fee=7,slip=.01,spread=.04,
                    tick=.01,point=.01,unit=100,lot=.01,stops=.01)
        self.rule=dict(arm=.5,trail=.75,protect=True,bars=3,reverse=.4)
        self.t=1800000000//86400*86400
        self.rows=trend(600,self.t)

    def test_causal_adjustment_cannot_loosen_or_cross_quote(self):
        self.assertTrue(hasattr(replay,"exit_lab"))
        prev=[0,0,0,0,101,1,1,1,1,1]
        for side in (-1,1):
            prev[4]=100+side
            def step(mark,stop,age,side=side):
                return replay.adjust_at_open(side,mark,100,stop,100+3*side,prev,.9*side,.4,
                                      self.k,.01,self.rule,age)
            self.assertEqual(step(100+side,100-side,1),("tighten",100+.25*side))
            self.assertEqual(step(100+side,100+.8*side,2),("",100+.8*side))
            self.assertEqual(step(100+.1*side,100-side,1),("",100-side))
            self.assertEqual(step(100+.1*side,100-side,3),("time",100-side))
            self.assertEqual(step(100+4*side,100-side,3),("tp",100-side))

    def test_separate_management_variants_share_entry_and_never_affect_book_a(self):
        p=learning.fit_policy("factor",self.rows[:250],"1",profile=frames.defaults(),take=9,stop=4)
        other=dict(p,management=self.rule)
        other["id"]=digest({k:v for k,v in other.items() if k!="id"})[:20]
        a,b=[replay.simulate(choice,self.rows[250:],self.k,include=True) for choice in (p,other)]
        self.assertEqual(a["A"],b["A"])
        self.assertEqual(a["orders"][0]["B"]["entry"],b["orders"][0]["B"]["entry"])
        self.assertEqual(b["orders"][0]["B"]["reason"],"time")
        self.assertLess(b["orders"][0]["B"]["closed"],a["orders"][0]["B"]["closed"])
        self.assertTrue(all(replay.changes_valid(x["B"],x["side"],self.k) for x in b["orders"]))

    def test_generated_exit_requires_early_permission_and_approved_adaptation(self):
        self.assertTrue(hasattr(replay,"exit_lab"))
        x=replay.exit_lab
        p=learning.fit_policy("factor",self.rows[:250],"1",profile=frames.defaults())
        z=x.discover(p,self.rows,self.k)
        self.assertGreaterEqual(len(z["variants"]),4)
        self.assertTrue(all(v["rule"] is None or x.valid(v["rule"]) for v in z["variants"]))
        self.assertEqual(z,x.discover(p,self.rows,self.k))
        for tamper in [dict(arm=True),dict(bars=10),dict(trail=-1),dict(code="bad")]:
            self.assertFalse(x.valid(dict(self.rule,**tamper)))
        for exit_ok in (True,False):
            for enabled in (True,False):
                self.assertEqual(x.allowed(dict(p,management=self.rule),{"exit":exit_ok,"adapt":enabled}),
                                 exit_ok and enabled)
        self.assertTrue(x.allowed(p,{}))

    def test_proposed_targets_only_move_with_protection_and_keep_the_limit(self):
        for side in (-1,1):
            def aim(benefit,sl=0.,price=1.,side=side):
                return replay.exit_lab.goal(dict(self.rule,goal=benefit),side,100+price*side,100,
                        100-side,100+2*side,100+2*side,100+side*sl,self.k)
            self.assertEqual(aim(.5,.25),100+side*2.5)
            self.assertEqual(aim(.5),100+side*2)
            self.assertEqual(aim(-.25,-.25),100+side*1.75)
            self.assertEqual(aim(-.25,-.25,1.8),100+side*2)
        for invalid in (1.,-.8,True,float("nan")):
            self.assertFalse(replay.exit_lab.valid(dict(self.rule,goal=invalid)))
        self.assertTrue(replay.exit_lab.valid(dict(self.rule,goal=.25)))


import json
import test_oversight as fixture


class LiveExit(unittest.TestCase):
    setUpClass=classmethod(fixture.MonitoredTrade.setUpClass.__func__)
    setUp=fixture.MonitoredTrade.setUp
    feed=fixture.MonitoredTrade.feed
    allow=fixture.MonitoredTrade.allow
    opened=fixture.MonitoredTrade.opened
    mark=fixture.MonitoredTrade.mark

    def change(self,x,reason,**updates):
        pair=json.loads(x.j.db.execute("SELECT payload FROM signals WHERE book='pair'").fetchone()[0])
        pair["B"].update(closed=x.account["tick_ms"],reason=reason)
        pair.update(updates)
        with x.j.db:
            x.j.db.execute("UPDATE signals SET payload=? WHERE id=?",(json.dumps(pair),pair["id"]))
        return pair

    def test_revocation_blocks_learned_exit_and_preserves_hard_deadline(self):
        x=self.opened(adapt=True)
        x.command(dict(op="watch",enabled=False,revision=x.watch.view(x)["revision"]))
        pair=self.change(x,"time",management=dict(arm=.5,trail=.75,protect=True,bars=3,reverse=.4))
        x._manage(x.account,x.guard)
        path=self.folder/"manage.tsv"
        self.assertFalse(path.exists())
        x.account["tick_ms"]=pair["deadline"]
        x._manage(x.account,x.guard)
        self.assertIn("reduce",path.read_text())

    def test_no_early_reverse_without_permission_and_protection_on_unknown(self):
        x=self.opened(exit=False)
        self.change(x,"reverse")
        x._manage(x.account,x.guard)
        path=self.folder/"manage.tsv"
        self.assertFalse(path.exists())
        self.change(x,None,status="unknown")
        x._manage(x.account,x.guard)
        self.assertIn("reduce",path.read_text())

    def test_revoked_or_mismatched_rule_never_drives_a_voluntary_exit(self):
        x=self.opened(adapt=True)
        self.change(x,"reverse",management=dict(arm=.5,trail=.75,protect=True,bars=3,reverse=.4))
        x._manage(x.account,x.guard)
        path=self.folder/"manage.tsv"
        self.assertFalse(path.exists())
        self.change(x,"reverse",management=None)
        x._manage(x.account,x.guard)
        self.assertIn("reduce",path.read_text())

    def test_fresh_grant_cannot_inherit_the_previous_adapted_exit(self):
        from engine import demo_frames
        from unittest.mock import patch
        x=self.allow(adapt=True)
        old=x.live
        adapted=dict(old,training="0"*64,id="a"*64,
                     policy=dict(old["policy"],management=dict(arm=.5,trail=.75,protect=True,bars=3,reverse=.4)))
        x.frame_book.keys.clear()
        with patch.object(demo_frames,"reopen",return_value={1:adapted}):
            x.frame_book.refresh(x,self.t)
        self.assertIn(1,x.frame_book.options)
        self.assertEqual(old["training"],x.frame_book.options[1]["training"])
        self.assertFalse(x.frame_book.options[1]["policy"].get("management"))
