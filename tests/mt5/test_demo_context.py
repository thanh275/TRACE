"""Synthetic samples only. No provider, real terminal or file in the user's home."""
import json
import math
import unittest
from unittest.mock import patch
from engine import demo_context as dc, frames, trade_review, replay
from engine.safeio import digest
from sample import series


def policy(m):
    p=dict(profile=dict(frames.defaults(),minutes=m),take=2.5,stop=1.6)
    return dict(p,id=digest(p)[:20])


class DemoContext(unittest.TestCase):
    def test_frame_sizing_respects_configuration_grid_cost_and_direction(self):
        k=dict(stops=.1,tick=.01)
        distances=[]
        for m in frames.MINUTES:
            original=policy(m)
            scaled=dc.execution(original)
            self.assertEqual(original,policy(m))
            self.assertEqual(scaled["id"],digest({k:v for k,v in scaled.items() if k!="id"})[:20])
            for side in (-1,1):
                sl,tp=replay.protection(side,2500,.08,2,scaled,k,.03)
                self.assertGreater((tp-2500)*side,0)
                self.assertGreater((2500-sl)*side,0)
            distances.append((abs(2500-sl),abs(2500-tp)))
            original["profile"].update(stop=2,rr=3)
            sl,tp=replay.protection(1,2500,.08,2,dc.execution(original),k,.03)
            self.assertAlmostEqual(2500-sl,4)
            self.assertAlmostEqual(tp-2500,12)
            sl,_=replay.protection(1,2500,.08,.001,scaled,k,.03)
            self.assertGreater(2500-sl,.1+.08)
        for left,right in zip(distances,distances[1:]):
            self.assertLess(left[0],right[0])
            self.assertLess(left[1],right[1])

    def test_indicators_use_only_closed_normalized_values(self):
        rows=[list(x) for x in series(200,1690000020)]
        facts=dc.indicators(rows)
        self.assertEqual(set(facts),{"macd_atr","macd_hist_atr","band_z","ema_slope_atr","tick_activity","atr_ratio"})
        self.assertTrue(all(math.isfinite(v) for v in facts.values()))
        for r in rows:
            for i in (1,2,3,4,8):
                r[i]+=1234
        self.assertEqual(facts,dc.indicators(rows))
        for r in rows:
            r[1:5]=[4812.5]*4
            r[5]=0
            r[8]=4812.5
            r[9]=0
        self.assertIsNone(dc.indicators(rows))
        self.assertIsNone(dc.indicators(rows[-10:]))

    def test_reversal_evaluation_with_no_history_can_choose_small_share(self):
        facts=dict(learning=True,setup="reversal",auto_size=True,minimum_share=10,
                   feedback={"n":0},allocation=dict(weight=.25),memory=dict(lessons={"declined":{"wins":2}}))
        response='{"verdict":"consistent","share":12,"note":"Giá hồi từ biên, thử nhỏ."}'
        with patch("engine.qwen.respond",return_value=(response,{})) as api:
            result=trade_review.analyze("entry",facts)
        self.assertEqual(result["allocation"]["share"],12)
        text=api.call_args[0][0]
        self.assertIn("reversal",text)
        self.assertIn("momentum",text)
        self.assertIn("Không cộng",text)
        self.assertIn("thử nhỏ",text)
        self.assertNotIn("Nếu mâu thuẫn hoặc thiếu cơ sở",text)

    def test_entry_prompt_distinguishes_missing_demo_from_training(self):
        facts=dict(learning=True,feedback=dict(n=0,wins=0,mean_r=None,last_r=[]),
                   training={"same_side":{"n":49},"total":104})
        with patch("engine.qwen.respond",return_value=('{"verdict":"abstain","note":"Tín hiệu còn yếu."}',{})) as api:
            self.assertEqual(trade_review.analyze("entry",facts)["verdict"],"abstain")
        prompt=api.call_args[0][0]
        self.assertIn("n=0",prompt)
        self.assertIn("mô phỏng",prompt)
        self.assertIn("không tự động",prompt)
        self.assertIn("abstain",prompt)
        self.assertEqual(json.loads(prompt.split("\n")[-1]),facts)
