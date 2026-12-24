"""Future instructions on synthetic accounts, sealed approvals and offline execution fences."""
import json
import time
import unittest
from unittest.mock import patch
from engine import safety, oversight, providers, qwen, meter, indicators
import test_demo_frames as fixture

REMOTE=providers.config("deepseek","deepseek-v4-pro",100,5,reconnect=True)
RULES=dict(oversight.OFF,plans=True,backup_ai=True)


class Permissions(unittest.TestCase):
    def test_exact_bounds_and_legacy_approval(self):
        self.assertEqual(oversight.normalize(oversight.OFF,REMOTE),oversight.OFF)
        self.assertEqual(oversight.normalize(RULES,REMOTE),RULES)
        for change in (dict(plans=1),dict(backup_ai=1),dict(plans=False),dict(evil=True)):
            with self.assertRaises(safety.Denied):
                oversight.normalize(dict(RULES,**change),REMOTE)
        with self.assertRaises(safety.Denied):
            oversight.normalize(RULES,providers.config("ollama",providers.LOCAL))

    def test_ambiguous_plans_never_become_permissions(self):
        from engine import planning
        good=dict(direction="buy",strength="strong",note="Cần xác nhận động lượng.")
        for body in [dict(good,lot=100),dict(good,direction="BUY"),dict(good,note=""),dict(good,strength=[])]:
            with self.subTest(body=body),self.assertRaises(qwen.ModelUnavailable),patch("engine.qwen.respond",
                    return_value=(json.dumps({"M1":body}),dict(version="real"))):
                planning.analyze({"M1":{"score":1}})
        with patch("engine.qwen.respond",return_value=(json.dumps({"M1":good}),dict(version="v"))) as api:
            self.assertEqual(planning.analyze({"M1":{"score":1}})["choices"]["M1"],good)
            self.assertNotIn("lot",api.call_args.args[0].split("\n")[-1])


class Future(unittest.TestCase):
    setUpClass=classmethod(fixture.FrameLearning.setUpClass.__func__)
    setUp=fixture.FrameLearning.setUp
    feed=fixture.FrameLearning.feed

    def grant(self,backup=True,helper=True,minutes=(1,)):
        x=self.app
        x.router.select(REMOTE,"b"*32)
        x.router.tested=True
        x.machine=dict(ac=True,thermal="nominal")
        x.model=x.router.status()
        x.health.success(x.model["version"],time.monotonic())
        if helper:
            x.sidecar.switch(x,True)
        self.assertTrue(hasattr(x,"plans"))
        params=dict(minutes=list(minutes),reviewed=True,revision=x.state()["frame_demo"]["revision"],
                    extras=dict(RULES,backup_ai=backup))
        q=x.request("learn_frames",params)
        x.apply(q["confirm"]["nonce"],q["nativeApproval"])
        self.feed(x.d["session"],x.d["proof"]["version"])
        self.assertTrue(oversight.permission(x)["plans"])
        x.next_scan=False
        x.runtime_blockers=[]
        x.event_check=None
        return x

    def prepare(self,direction="buy",local="buy",helper=True):
        x=self.grant(helper=helper)
        a=x.account
        stamp=self.t-30
        old=dict(a)
        a.update(tick_ms=a["tick_ms"]-30000,utc=stamp,server_time=a["server_time"]-30)
        full=self.bars[1]
        self.bars[1]=full[:-1]
        self.clock.return_value=stamp
        x.calendar.received=stamp
        def answer(query,**kw):
            router,name=providers.active()
            choice=direction if router.external else local
            version=x.model["version"] if router.external else "mac"
            body=dict(direction=choice,strength="normal",note="Tín hiệu kiểm tra có điều kiện.")
            return json.dumps(dict(M1=body)),dict(version=version)
        with patch("engine.qwen.respond",side_effect=answer) as model:
            x.plans.schedule(x,stamp)
            self.assertIn("outlook",x.pending)
            for name in ("outlook","peer"):
                if name in x.pending:
                    x.pending[name].result(3)
            x._finished()
            prompts=[a.args[0] for a in model.call_args_list]
            self.assertEqual(2 if helper else 1,len(prompts))
            self.assertEqual(1,len(set(prompts)))
            self.assertFalse(any(v in prompts[0] for v in (x.src,a["account"],"2500.04","close-open")))
            x.plans.schedule(x,stamp)
            self.assertNotIn("outlook",x.pending)
        self.assertFalse((self.folder/"intent.tsv").exists())
        self.clock.return_value=self.t
        x.calendar.received=self.t
        self.bars[1]=list(full)
        x.account=old
        pulse=dict(impulse=.72,state="trend",shift=False,n=180,quotes=4,brier=.14,neutral=.23,p_up=.65)
        mock=patch.object(x.reflex,"facts",return_value=pulse)
        mock.start()
        self.addCleanup(mock.stop)
        return x

    def run_tick(self,x):
        with patch("engine.demo_frames.scores",return_value=[.99]),patch("engine.qwen.respond",
                    return_value=('{"verdict":"abstain","note":"Cần thêm xác nhận."}',dict(version=x.model["version"]))):
            x._portfolio()
            pending="entry" in x.pending
            if pending:
                x.pending["entry"].result(3)
            x._finished()
            x._portfolio()
        return pending

    def disconnect(self,x):
        x.router.retry_due=time.monotonic()+40
        x.router.failures=1
        x.router.tested=False
        x.router.lost_transport=True

    def test_completed_plan_survives_confirmed_transport_outage_once(self):
        x=self.prepare()
        self.disconnect(x)
        self.assertFalse(self.run_tick(x))
        self.assertTrue((self.folder/"intent.tsv").exists(),x.plans.message)
        records=x.j.db.execute("SELECT payload FROM signals WHERE book='demo'").fetchall()
        self.assertEqual(1,len(records))
        d=json.loads(records[0][0])
        self.assertEqual(d["analysis"]["route"],"deepseek")
        self.assertEqual(1,d["side"])
        self.assertLess(d["sl"],d["price"])
        self.assertGreater(d["tp"],d["price"])
        self.assertEqual(x.account["minimum"],d["volume"])
        x._portfolio()
        self.assertEqual(1,x.j.db.execute("SELECT count(*) FROM signals WHERE book='demo'").fetchone()[0])

    def test_plan_without_helper_can_trigger_without_second_api_call(self):
        x=self.prepare(helper=False)
        self.assertFalse(self.run_tick(x))
        self.assertTrue((self.folder/"intent.tsv").exists(),x.plans.message)

    def test_split_decision_requires_fresh_primary_review(self):
        x=self.prepare(local="sell")
        self.assertTrue(self.run_tick(x))
        self.assertFalse((self.folder/"intent.tsv").exists())

    def test_standing_aside_is_a_decision_and_does_not_spend_more(self):
        x=self.prepare(direction="wait",local="wait")
        self.assertFalse(self.run_tick(x))
        self.assertFalse((self.folder/"intent.tsv").exists())
        self.assertEqual("abstain",x.j.db.execute("select state from trade_checks where stage='entry'").fetchone()[0])

    def test_tampered_owner_grant_and_model_change_never_take_over(self):
        x=self.prepare()
        self.disconnect(x)
        x.d["proof"]["extras"]["adapt"]=True
        self.assertFalse(x.plans.outage(x,self.t))
        self.run_tick(x)
        self.assertFalse((self.folder/"intent.tsv").exists())

    def test_billing_errors_are_not_transport_outages(self):
        x=self.prepare()
        x.router.hold=providers.ERRORS["billing"]
        self.assertFalse(self.run_tick(x))
        self.assertFalse((self.folder/"intent.tsv").exists())

    def test_changed_regime_or_gap_cannot_activate_cached_plan(self):
        x=self.prepare()
        self.disconnect(x)
        self.bars[1][-1]=list(self.bars[1][-1])
        self.bars[1][-1][2]+=30
        self.assertEqual(indicators.regime(self.bars[1])["state"],"shock")
        self.assertFalse(self.run_tick(x))
        self.assertFalse((self.folder/"intent.tsv").exists())

    def test_pause_clears_outlook_and_unqualified_local_cannot_create_one(self):
        x=self.prepare()
        x._pause(True)
        self.disconnect(x)
        self.assertFalse(x.plans.outage(x,self.t))
        self.assertFalse(x.plans.view(x,self.t)["ready"])
        self.assertFalse(x.plans.qualified(x,1,"mac",self.t))
        self.assertFalse((self.folder/"intent.tsv").exists())

    def test_wait_for_tick_and_recheck_without_remote_replay(self):
        x=self.prepare()
        pulse=x.reflex.facts.return_value
        pulse.update(impulse=-.5,p_up=.41)
        with patch("engine.demo_frames.scores",return_value=[.99]):
            self.assertFalse(self.run_tick(x))
            self.assertTrue(x.reviews_ai.current)
            self.assertFalse((self.folder/"intent.tsv").exists())
            pulse.update(impulse=.8,p_up=.76)
            x.account["tick_ms"]+=80
            x._portfolio()
            self.assertTrue((self.folder/"intent.tsv").exists())

    def test_reversed_pulse_after_ready_cancels_execution(self):
        x=self.prepare()
        with patch("engine.demo_frames.scores",return_value=[.99]):
            x._portfolio()
            self.assertTrue(x.reviews_ai.current)
            x.reflex.facts.return_value.update(impulse=-.2,p_up=.41)
            x.account["tick_ms"]+=100
            x._portfolio()
            self.assertFalse((self.folder/"intent.tsv").exists())
            self.assertFalse(x.reviews_ai.current)
            x.reflex.facts.return_value.update(impulse=.6,p_up=.65)
            x._portfolio()
            self.assertFalse((self.folder/"intent.tsv").exists())

    def test_expired_restarted_changed_and_disarmed_never_replay(self):
        from engine.planning import Plans
        x=self.prepare()
        self.assertTrue(x.plans.view(x,self.t)["ready"])
        self.assertFalse(x.plans.view(x,self.t+15)["ready"])
        self.assertFalse(Plans(x.j).view(x,self.t)["ready"])
        self.assertEqual(x.plans.switch(x,False),dict(plans_enabled=False))
        self.assertFalse(Plans(x.j).permissions(x))
        x.plans.switch(x,True)
        self.assertFalse(x.plans.view(x,self.t)["ready"])
        self.assertFalse((self.folder/"intent.tsv").exists())

    def test_no_plan_for_missing_calendar_and_gap_is_sticky(self):
        x=self.prepare()
        x.calendar.received=0
        x._portfolio()
        self.assertIsNone(x.plans.batch)
        x.calendar.received=self.t
        self.assertFalse(x.plans.view(x,self.t)["ready"])

    def test_fallback_requires_prior_earned_nonoverlap_and_same_local_version(self):
        x=self.prepare()
        self.disconnect(x)
        x.plans.batch["primary"]=None
        c=x.frame_book.active[1]
        def qualified():
            return x.plans.qualified(x,1,"mac",self.t)
        import engine.ledger as ledger
        self.assertFalse(qualified())
        with x.j.db:
            for i in range(24):
                t=self.t-500*(i+1)
                key="prior"+str(i)
                p=dict(id=key,strategy=c["policy"]["id"],ref=c["id"],created=t,risk=1,side=1)
                x.j.db.execute("INSERT INTO forecasts VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (x.src,c["id"],1,t,"ollama","mac",t-20,t-5,1,0,"ok","{}",key,"match",15,240))
                x.j.db.execute("INSERT INTO signals VALUES(?,?,?,?,?,?,?)",
                  (key,x.src,t,c["id"],"pair","closed",json.dumps(p)))
                with patch("engine.ledger.now",return_value=t+250):
                    ledger.save(x.j,x.src,p,"B",t*1000,(t+240)*1000,"closed",.4,.1,None,.01,None,None,True,"tp")
            self.assertTrue(qualified())
            self.assertFalse(x.plans.qualified(x,1,"different",self.t))
            x.j.db.execute("UPDATE outcomes SET known=? WHERE id='prior0'",(self.t*1000,))
            self.assertFalse(qualified())
            x.j.db.execute("UPDATE outcomes SET known=?,ended=? WHERE id='prior0'",((self.t-150)*1000, (self.t-170)*1000))
        self.assertFalse(self.run_tick(x))
        self.assertTrue((self.folder/"intent.tsv").exists())
        p=json.loads(x.j.db.execute("SELECT payload FROM signals WHERE book='demo'").fetchone()[0])
        self.assertEqual(p["analysis"]["route"],"ollama")
        self.assertEqual(p["analysis"]["origin"],"mac")

    def test_toggle_has_scoped_revision_no_stale_click_or_silent_approval(self):
        x=self.grant()
        v=x.state()["plans"]
        self.assertTrue(v["permitted"] and v["on"])
        params=dict(op="plans",enabled=False,market_epoch=x.market_epoch,revision=v["revision"])
        for change in (dict(revision=""),dict(market_epoch=x.market_epoch+1),dict(enabled="false")):
            with self.assertRaises(safety.Denied):
                x.command(dict(params,**change))
        x.command(params)
        state=x.state()["plans"]
        self.assertTrue(state["permitted"])
        self.assertFalse(state["on"])
        with self.assertRaises(safety.Denied):
            x.command(dict(params,enabled=True))
        x.command(dict(params,revision=state["revision"],enabled=True))
        self.assertTrue(x.state()["plans"]["on"])
        with self.assertRaises(safety.Denied):
            x.command(params)

    def test_peer_cannot_substitute_without_exact_native_approval(self):
        x=self.grant(backup=False)
        self.assertFalse(x.state()["plans"]["backup"])
        self.assertFalse(x.plans.qualified(x,1,"mac",self.t))
        self.assertEqual(1,len(x.state()["plans"]["frames"]))
        self.assertFalse(x.state()["plans"]["frames"][0]["qualified"])

    def test_monitoring_does_not_bypass_warmup_or_trigger_extra_cloud_call(self):
        x=self.prepare()
        d=x.state()
        self.assertIn("panel",d)
        self.assertEqual("advisory",d["panel"]["scope"])
        self.assertIn("opinions",d["panel"])
        self.assertTrue(d["plans"]["ready"])
        self.assertFalse(d["plans"]["backup_ready"])
        self.assertEqual(0,len(x.pending))
        self.assertNotIn("2500.",json.dumps(d["panel"]))
