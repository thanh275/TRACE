"""Training, repeatability, cluster and leave-one-out checks without touching a real account."""
import copy
import math
import threading
import unittest
from engine import learning, research, frames, replay, demo_context
from engine.safeio import digest
from sample import aligned
import test_research as old


class Panel(unittest.TestCase):
    setUp=old.Research.setUp

    def fit(self):
        self.assertTrue(hasattr(learning,"council"))
        self.rows=list(aligned(620,1761566400))
        self.k["profile"]=frames.defaults()
        return learning.council.train(self.rows,"(close-open)/atr",self.k)

    def test_duplicate_and_negated_members_do_not_multiply_conviction(self):
        self.assertTrue(hasattr(learning,"council"))
        c=learning.council
        values=[.7,-.1,.7,.9,-.6]
        self.assertAlmostEqual(1,c.similarity(values,[-z for z in values]))
        self.assertAlmostEqual(1,c.similarity([1]*12,[-1]*12))
        self.assertAlmostEqual(0,c.similarity([1,1,-1,-1],[1,-1,-1,1]))
        self.assertEqual(0,c.vote([.99,-.99],[1,1]))
        self.assertEqual(0,c.vote([0.,.8],[0.,0.]))

    def test_walk_forward_uses_only_training_and_can_abstain(self):
        p,r=self.fit()
        self.assertGreaterEqual(r["tried"],24)
        self.assertGreaterEqual(len(r["windows"]),2)
        self.assertTrue(all(w["fit_end"]<w["check_start"]<=w["check_end"]<=self.rows[-1][0] for w in r["windows"]))
        self.assertEqual(set(p["members"]),set(r["without"]))
        self.assertGreaterEqual(len(p["members"]),2)
        self.assertLessEqual(len(p["members"]),8)
        self.assertTrue(learning.council.verified(p,self.rows,self.k,r))
        mod=copy.deepcopy(p)
        mod["members"][next(iter(p["members"]))]["weight"]+=.2
        mod["id"]=digest({k:v for k,v in mod.items() if k!="id"})[:20]
        self.assertFalse(learning.council.verified(mod,self.rows,self.k,r))
        future=list(aligned(350,self.rows[-1][0]+60))
        x=learning.scores(p,future)
        self.assertTrue(all(math.isfinite(v) and abs(v)<=1 for v in x))
        self.assertGreater(max(map(abs,x)),.05)
        self.assertEqual(x[:180],learning.scores(p,future[:180]))
        info=learning.council.inspect(p,future)
        self.assertEqual(len(p["members"]),len(info["opinions"]))
        self.assertAlmostEqual(x[-1],info["score"],places=5)
        self.assertFalse("close" in info)
        with self.assertRaises(ValueError):
            learning.scores(p,[row+[5] for row in future])
        self.assertIsNone(learning.council.train(self.rows,"1",self.k,lambda:True))

    def test_research_enters_sealed_demo_library_and_keeps_external_js_out(self):
        self.a.update(profile=frames.defaults(),adaptive_lab=True)
        def idea(*_):
            return dict(title="Nến",hypothesis="Thử",formula="close-open",experiment="return bars.map(b=>b[4]-b[1]);")
        result=research.explore(list(aligned(1450)),self.a,"Thử","",[],None,threading.Event(),
                                lambda *_:None,proposer=idea,archive=self.j.archive)
        self.assertTrue(result.get("council"))
        self.assertTrue(any(x["style"].startswith("Hội đồng") for x in result["exploration"]["results"]))
        self.assertEqual("training",result["council"]["scope"])
        self.assertNotIn("experiment",str(result["council"]))
        ref=research.save_idea(self.j,self.a["source"],7,result)
        v=research.preview_policy(self.j,self.a["source"],ref)
        self.assertEqual(v["id"],result["exploration"]["preview"]["policy"]["id"])
        self.assertFalse(result["exploration"]["deployable"])

    def test_rank_counts_related_momentum_once(self):
        i=dict(macd_atr=.5,macd_hist_atr=.2,ema_slope_atr=.1)
        full=demo_context.rank(1,.7,dict(threshold=.5),i,0)
        neutral=demo_context.rank(1,.7,dict(threshold=.5),{k:0 for k in i},0)
        self.assertGreater(full,neutral)
        self.assertLess(full/neutral,1.2)

    def test_independent_protocol_freezes_panel_before_validation_and_preserves_old_receipts(self):
        rows=list(aligned(1900,1761566400))
        self.a["profile"]=frames.defaults()
        called=[]
        frozen=replay.evaluate(rows,self.a,["close-open"],lambda *a:True)
        self.assertTrue(replay.consistent(frozen))
        self.assertFalse("panel" in frozen["costs"])
        self.a["adaptive_lab"]=True
        new=replay.evaluate(rows,self.a,["close-open"],lambda *a:called.append(a) or True)
        self.assertTrue(replay.consistent(new))
        self.assertEqual(new["costs"]["panel"],learning.council.VERSION)
        self.assertEqual(1,sum(r["kind"]=="council" for r in new["comparisons"]))
        self.assertFalse(new["policy"].get("management"))
        self.assertEqual(called[0][2],new["protocol_hash"])
        self.assertEqual(1,len(called))
        tampered=copy.deepcopy(new)
        tampered["costs"]["panel"]="other"
        self.assertFalse(replay.consistent(tampered))
        changed=copy.deepcopy(rows)
        changed[-3][2]+=8
        again=replay.evaluate(changed,self.a,["close-open"],lambda *a:False)
        self.assertEqual(new["candidate_ids"],again["candidate_ids"])
        self.assertEqual(new["comparisons"],again["comparisons"])
        self.assertFalse(again["orders"])
        self.assertFalse(again["independent"])

    def test_preserve_moving_average_sources_and_families_in_evidence(self):
        self.a.update(profile=frames.defaults(),adaptive_lab=True)
        def idea(*_):
            return dict(title="Thử SMA",hypothesis="Thử nguồn",formula="sma(close,2)-close",
                        experiment="return bars.map((b,i)=>(bars[Math.max(0,i-1)][4]-b[4])/2);")
        result=research.explore(list(aligned(1450)),self.a,"Thử","",[],None,threading.Event(),
                                lambda *_:None,proposer=idea,archive=self.j.archive)
        profile=result["council"]
        self.assertEqual(profile["catalog"],64)
        self.assertEqual(profile["averages"],11)
        self.assertTrue(any("close" in expr for expr in profile["recipes"].values()))
        self.assertTrue(all(not key.startswith("_") for key in profile["recipes"]))
        self.assertEqual(set(profile["recipes"]),set(profile["members"]))
        self.assertIn(profile["choice"],("full","recent"))
        self.assertTrue(all(k in profile["search"] for k in ("no_ma","single","pair","multi")))

    def test_repeated_scores_reuse_only_identical_input_and_never_share_mutable_output(self):
        from unittest.mock import patch
        p,_=self.fit()
        c=learning.council
        rows=copy.deepcopy(self.rows[-317:])
        with patch.object(c,"compute",wraps=c.compute) as compute:
            result=learning.scores(p,rows)
            result[-1]=999
            view=c.inspect(p,rows)
            view["opinions"][0]["weight"]=999
            self.assertLessEqual(abs(learning.scores(p,rows)[-1]),1)
            self.assertLessEqual(c.inspect(p,rows)["opinions"][0]["weight"],1)
            self.assertEqual(compute.call_count,1)
            rows[40][5]+=1
            learning.scores(p,rows)
            self.assertEqual(compute.call_count,2)
            for i in range(9):
                rows[40][5]+=1
                learning.scores(p,rows)
            self.assertLessEqual(len(c._memo.recent),6)

    def test_changed_isolation_labels_cannot_enter_preview_or_the_panel(self):
        from unittest.mock import patch
        rows=list(aligned(1450))
        self.a.update(profile=frames.defaults(),adaptive_lab=True)
        data=dict(title="Nến",hypothesis="Kiểm định cấu trúc",formula="close-open",
                  formula_valid=True,lab=dict(equivalent=True,scope="other",deployable=True))
        with patch("engine.qwen.experiment",return_value=data):
            out=research.explore(rows,self.a,"Thử","",[],None,threading.Event(),
                         lambda *_:None,archive=self.j.archive)
        self.assertNotIn("council",out.keys())
        self.assertNotIn("preview",out["exploration"].keys())
