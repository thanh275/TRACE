"""Prospective shadow decisions are never executable or independent validation."""
import json
import unittest
from unittest.mock import patch
import test_demo_frames as fixture
from engine import observatory as evidence, forward


class Metrics(unittest.TestCase):
    def test_risk_experiments_are_separate_and_never_approve(self):
        rows=[dict(start=100+i*30,end=200+i*30,side=1 if i%2==0 else -1,risk=3,net=1.5,
                   minute=1,key=str(i),rank=1,low=-.7,limit=9,day=100) for i in range(10)]
        trial=evidence.portfolios(rows,9)
        self.assertEqual(1,trial["limit"])
        self.assertIsNone(trial["suggested"])
        self.assertTrue(trial["research"])
        self.assertTrue(all(row["peak"]<=9 for row in trial["trials"]))
        counts={(row["slots"],row["mix"]):row["n"] for row in trial["trials"]}
        self.assertGreater(counts[2,"mixed"],counts[1,"single"])
        self.assertGreater(counts[2,"mixed"],counts[2,"same"])
        self.assertLessEqual(max(v["peak"] for v in evidence.portfolios(rows,4)["trials"]),4)
        self.assertFalse(evidence.portfolios([],5)["suggested"])

    def test_excursions_have_executable_side_and_missing_path_is_unknown(self):
        path=[(u,0,p,p+.1,1) for u,p in [(1000,100),(1100,99),(1200,102),(1300,100)]]
        self.assertEqual(evidence.excursions(path,1,100,2,1000,1300),dict(mfe=1.,mae=-.5,ticks=4))
        self.assertEqual(evidence.excursions(path,-1,100,2,1000,1300),dict(mfe=.45,mae=-1.05,ticks=4))
        for rows in ([],path[::-1],path+[(20000,0,103,104,0)]):
            self.assertIsNone(evidence.excursions(rows,1,100,2,1000,20000))
        self.assertIsNone(evidence.excursions(path,1,100,0,1000,1300))

    def test_counterfactual_comparison_requires_matching_pairs(self):
        self.assertIsNone(evidence.compare([])["gain"])
        report=evidence.compare([(1.,.5),(.3,.4),(None,.5),(-.5,None)])
        self.assertEqual(2,report["n"])
        self.assertEqual(.2,report["gain"])
        self.assertFalse(report["supported"])
        self.assertTrue(evidence.compare([(1.,.5)]*32)["supported"])
        self.assertFalse(evidence.compare([(1.,1.5)]*32)["supported"])


class Observe(unittest.TestCase):
    setUpClass=classmethod(fixture.FrameLearning.setUpClass.__func__)
    setUp=fixture.FrameLearning.setUp
    feed=fixture.FrameLearning.feed
    choose=fixture.FrameLearning.choose
    approve=fixture.FrameLearning.approve

    def book(self):
        self.approve([1,5])
        x=self.app
        x.machine=dict(ac=True,thermal="nominal")
        x.next_scan=False
        x.runtime_blockers=[]
        return x.observatory

    def test_busy_signals_are_replayed_only_in_shadow_and_excluded_on_gap(self):
        obs=self.book()
        x=self.app
        with patch("engine.observatory.scores",return_value=[.95]),patch("engine.qwen.respond") as model:
            obs.sample(x,self.t,"position")
            obs.sample(x,self.t,"position")
            model.assert_not_called()
        self.assertFalse((self.folder/"intent.tsv").exists())
        self.assertFalse(x.j.db.execute("SELECT 1 FROM signals WHERE book='demo'").fetchone())
        self.assertFalse(x.j.db.execute("SELECT 1 FROM outcomes WHERE book='B'").fetchone())
        report=obs.report(x,self.t+1)
        self.assertEqual(report["open"],2)
        self.assertFalse(evidence.memory(x.j,x.src,1,1,self.t+1))
        tick=x.account["tick_ms"]+16001
        obs.advance(x,self.t+17,[(tick,0,2510.,2510.1,0)])
        report=obs.report(x,self.t+18)
        self.assertEqual(report["unknown"],2)
        self.assertFalse(report["matched"])
        self.assertFalse(evidence.memory(x.j,x.src,1,1,self.t+18))

    def test_tick_results_visible_only_after_known_cutoff(self):
        obs=self.book()
        x=self.app
        with patch("engine.observatory.scores",return_value=[.95]):
            obs.sample(x,self.t,"competing")
        tick=x.account["tick_ms"]+400
        obs.advance(x,self.t+2,[(tick,0,2540.,2540.1,0)])
        self.assertFalse(evidence.memory(x.j,x.src,1,1,self.t+2))
        result=evidence.memory(x.j,x.src,1,1,self.t+3)
        self.assertTrue(result["simulated"])
        self.assertEqual(1,result["n"])
        self.assertGreater(result["mean_r"],0)
        self.assertFalse(evidence.memory(x.j,"other",1,1,self.t+3))
        self.assertFalse(evidence.memory(x.j,x.src,1,-1,self.t+3))
        self.assertFalse(evidence.memory(x.j,x.src,15,1,self.t+3))
        report=obs.report(x,self.t+3)
        self.assertEqual(report["missed"]["competing"]["n"],2)
        self.assertEqual(report["matched"],2)
        self.assertEqual(0,report["compare"]["r22"]["n"])
        self.assertFalse(forward.history(x.j,x.src))
        self.assertNotIn("2500.",json.dumps(report))

    def test_live_loop_captures_conflict_and_ignores_foreign_positions(self):
        obs=self.book()
        x=self.app
        with patch("engine.observatory.scores",return_value=[.94]),patch("engine.demo_frames.scores",return_value=[.94]),patch(
                "engine.qwen.respond",return_value=('{"verdict":"abstain","note":"Hai hướng chưa đủ rõ."}',dict(version="v1"))):
            x._portfolio()
            x.pending["entry"].result(3)
            x._finished()
            x._portfolio()
        obs.advance(x,self.t+2,[(x.account["tick_ms"]+50,0,2580.,2580.1,0)])
        report=obs.report(x,self.t+3)
        self.assertEqual({"abstain","competing"},set(report["missed"]))
        self.assertFalse((self.folder/"intent.tsv").exists())
        x.account["foreign"]=True
        x.account["positions"]=[dict(id=2)]
        self.assertFalse(obs.can_sample(x))

    def test_research_pause_and_calendar_are_not_training_opportunities(self):
        obs=self.book()
        x=self.app
        x.settings["research"]=False
        self.assertFalse(obs.can_sample(x))
        x.settings["research"]=True
        x.calendar.received=0
        with patch("engine.observatory.scores",return_value=[.99]):
            obs.sample(x,self.t,"late")
        self.assertEqual(obs.report(x,self.t+5)["open"],0)

    def test_frozen_control_is_immutable_and_histories_are_bounded(self):
        obs=self.book()
        x=self.app
        obs.pin(x.j,x.d)
        frozen=x.j.get("r22control:"+x.src)
        self.assertEqual(set(frozen),{"1","5"})
        with patch("engine.observatory.scores",return_value=[.95]):
            obs.sample(x,self.t,"competing")
        tick=x.account["tick_ms"]+400
        obs.advance(x,self.t+2,[(tick,0,2540.,2540.1,0)])
        self.assertEqual(2,obs.report(x,self.t+3)["compare"]["r22"]["n"])
        self.assertEqual(0,obs.report(x,self.t+3)["compare"]["r22"]["gain"])
        # Both frames closed on the same tick. Keep both descriptive samples but count
        # the interval only once in the conservative support screen.
        self.assertEqual(1,obs.report(x,self.t+3)["compare"]["r22"]["separate"])
        report=obs.audit(x,self.t+3)
        self.assertEqual(len(report["criteria"]),10)
        self.assertEqual(2,report["matched"])
        self.assertEqual([],report["models"])
        self.assertFalse(report["drift"])
        obs.audit(x,self.t+12)
        self.assertEqual(1,x.j.db.execute("SELECT count(*) FROM lab_reports").fetchone()[0])
        self.assertEqual(1,len(obs.view(x,self.t+13)["history"]))
        self.assertEqual(frozen,x.j.get("r22control:"+x.src))
        self.assertFalse((self.folder/"intent.tsv").exists())

    def test_council_is_numeric_and_no_lookahead_in_feedback(self):
        obs=self.book()
        x=self.app
        c=x.frame_book.active[1]
        context=obs.context(x,c,self.bars[1],self.t)
        self.assertGreaterEqual(len(context["opinions"]),4)
        self.assertAlmostEqual(1.,sum(k["weight"] for k in context["opinions"]),places=3)
        self.assertNotIn(c["id"],json.dumps(context))
        self.assertNotIn("2500.",json.dumps(context))
        with patch("engine.observatory.scores",return_value=[.9]):
            obs.sample(x,self.t,"position")
        tick=x.account["tick_ms"]+400
        obs.advance(x,self.t+2,[(tick,0,2540.,2540.1,0)])
        self.assertFalse(evidence.experience_at(x.j,x.src,c["id"],1,context["regime"]["state"],self.t+2))
        self.assertTrue(evidence.experience_at(x.j,x.src,c["id"],1,context["regime"]["state"],self.t+3))

    def test_versioned_peers_use_only_known_and_covered_opportunities(self):
        obs=self.book()
        x=self.app
        c=x.frame_book.active[1]
        for who,side in (("deepseek",1),("ollama",0)):
            x.j.db.execute("INSERT INTO forecasts VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (x.src,c["id"],1,self.t,who,"v",self.t-30,self.t-15,side,0,"ok","{}",None,None,15,50))
        with patch("engine.observatory.scores",return_value=[.91]):
            obs.sample(x,self.t,"late")
        obs.advance(x,self.t+2,[(x.account["tick_ms"]+50,0,2540.,2540.1,0)])
        before=obs.audit(x,self.t+2)
        self.assertFalse(any(u["measured"] for u in before["models"]))
        result=obs.audit(x,self.t+3)
        model={v["model"]:v for v in result["models"]}
        self.assertEqual(1,model["deepseek"]["wins"])
        self.assertEqual(1,model["ollama"]["missed"])
        self.assertEqual(1,result["compare"]["ollama"]["n"])
        self.assertLess(result["compare"]["ollama"]["gain"],0)
        self.assertEqual(0,result["compare"]["deepseek"]["gain"])
        self.assertEqual(0,result["compare"]["memory"]["n"])


class DemoExcursions(unittest.TestCase):
    def test_realized_execution_uses_only_confirmed_fill_identity_and_ticks(self):
        import test_ledger as fixture
        from types import SimpleNamespace
        from engine.terminal import add_decision
        from test_terminal import deals
        fixture.Ledger.setUp(self)
        j=self.j
        evidence.install(j)
        p=dict(id=self.id,strategy=self.policy,session=self.g["session"],price=2500,side=1,risk=2,
               volume=.02,state="prepared",created=self.utc-16,sl=2498,tp=2506,offset=self.offset)
        add_decision(j,self.a,p)
        t=self.day*1000
        f=[["deal",101,41,48,t,0,0,.02,2500.,0,-.07,0,0,3,"DEAL_REASON_EXPERT",self.id],
           ["deal",102,42,48,t+2000,1,1,.02,2501.,2,-.07,0,0,5,"DEAL_REASON_TP","-"]]
        deals(self.home,self.g["session"],f,self.day+8)
        with patch("engine.ledger.now",return_value=self.utc+12):
            self.bridge.ingest(j,self.a,self.g)
        ticks=[(t,0,2499.,2499.1,1),(t+1000,0,2502.,2502.1,1),(t+2000,0,2501.,2501.1,1)]
        x=SimpleNamespace(j=j,src=self.src,account=self.a,market=SimpleNamespace(ticks=lambda *a:ticks))
        evidence.measure(x,self.utc+12)
        self.assertIsNone(evidence.path(j,self.src,self.id,self.utc+12))
        evidence.measure(x,self.utc+13)
        self.assertEqual(evidence.path(j,self.src,self.id,self.utc+14),dict(mae=-.5,mfe=1.,ticks=3))
        self.assertIsNone(evidence.path(j,"other",self.id,self.utc+14))
        j.db.execute("UPDATE outcomes SET status='unknown' WHERE book='demo'")
        self.assertIsNone(evidence.path(j,self.src,self.id,self.utc+14))
