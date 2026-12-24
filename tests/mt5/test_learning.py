import unittest
import json
import math
from engine.learning import formula, fit_policy, scores, ModelError, split_rows, population, label
from sample import series


class LearningChecks(unittest.TestCase):
    def setUp(self):
        self.rows=list(series(1800))

    def test_invented_feature(self):
        source="a=mean(close, 9)-mean(close, 31)\nb=zscore(volume, 14)\ntanh(a/(atr+0.01))*(1+abs(b))"
        a=formula(source,self.rows)
        self.assertGreater(max(a),1)
        self.assertLess(min(a),-1)
        self.assertEqual(a[:723],formula(source,self.rows[:723]))

    def test_formula_bounds(self):
        for text in ("foo","open('demo')","a=1","close[-1]","mean(close, -5)","lag(close,0)",
                     "close.value","lead(close,1)","10**100","x=close\nx=close\nx","1e333","abs(1,2)",
                     "mean(close,2.5)","close=123\nclose","1+2j","lag(close, 999999)"):
            with self.subTest(source=text),self.assertRaises(ModelError):
                formula(text,self.rows)

    def test_ml_rl_are_frozen_and_causal(self):
        train,val,hold=split_rows(self.rows)
        self.assertLess(train[-1][0]+60*6,val[0][0])
        self.assertLess(val[-1][0]+60*6,hold[0][0])
        for kind in ("factor","ridge","q"):
            p=fit_policy(kind,train,"(close-ema)/(atr+0.01)")
            restored=json.loads(json.dumps(p))
            self.assertEqual(scores(restored,val)[:168],scores(p,val[:168]))
            self.assertTrue(all(math.isfinite(x) for x in scores(restored,val)))
            self.assertTrue(all(abs(x)<=1 for x in scores(p,val)))
        self.assertEqual(len({x["id"] for x in population(train)}),len(population(train)))

    def test_10_split_and_label_gap(self):
        with self.assertRaises(ModelError):
            split_rows(self.rows[:40])
        gap=self.rows[:20]+self.rows[60:]
        self.assertIsNone(label(gap,19))
        self.assertIsNotNone(label(gap,15))
        with self.assertRaises(ModelError):
            split_rows(self.rows[:40]+self.rows)

    def test_unsupported_operation_explains_the_available_math(self):
        for text,hint in [("count(close>open,4)","mean"),("std(close,300)","120"),
                          ("delta(close,t)","120"),("close[-1]","lag"),("log(close,3)","tham số")]:
            with self.subTest(source=text),self.assertRaisesRegex(ModelError,hint):
                formula(text,self.rows)

    def test_profile_feature_names_equal_closed_bar_math_and_local_names_win(self):
        from engine.qwen import training_summary
        stats=training_summary(self.rows)
        for key,expanded in (("range","high-low"),("range_atr","(high-low)/atr"),("ema_gap_atr","(close-ema)/atr")):
            series=formula(key,self.rows)
            self.assertEqual(series,formula(expanded,self.rows))
            self.assertEqual(series[:900],formula(key,self.rows[:900]))
            if key!="range":
                self.assertEqual(stats["quantiles"][key],[round(sorted(series)[round((len(series)-1)*p/100)],5)
                                                      for p in (10,50,90)])
        self.assertEqual(formula("range=close-open\nrange",self.rows),formula("close-open",self.rows))
        self.assertEqual(formula("choose(range_atr<1,1,-1)",self.rows),
                         formula("choose(range/atr<1,1,-1)",self.rows))
        for text in ("next_price","samples","aligned","future_close","range_atr(close)"):
            with self.assertRaises(ModelError):
                formula(text,self.rows)
