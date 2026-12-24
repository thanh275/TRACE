"""Hand-checked causal indicator and regime fixtures."""
import math
import unittest
from engine import learning


def tape(n,sign=1):
    rows=[]
    for i in range(n):
        v=1000+sign*i
        rows.append([1700000040+i*60,v-.25,v+1,v-1,v,15,2,50,v,2])
    return rows


class Indicators(unittest.TestCase):
    def test_adaptive_weighted_and_standard_averages_in_sandbox_language(self):
        data=tape(241)
        for name,want in (("sma",1238),("lwma",1238+2/3),("ema",1238),
                          ("smma",1236),("dema",1240),("tema",1240),("kama",1238.75)):
            with self.subTest(name=name):
                self.assertAlmostEqual(want,learning.formula(name+"(close,5)",data)[-1],6)
        self.assertAlmostEqual(2,learning.formula("ema(close,5)-ema(close,9)",data)[-1],6)
        self.assertEqual(1,learning.formula("kama(typical,10)>sma(median,20)",data)[-1])
        for bad in ["hma(close,0)","sma(close,201)","kama(close,close)","tema(close,-8)"]:
            with self.assertRaises(learning.ModelError):
                learning.formula(bad,data)

    def test_full_catalogue_causal_even_on_extreme_future_ticks(self):
        self.assertTrue(hasattr(learning,"indicators"))
        a=tape(231)
        b=a+tape(10,-1)
        b[-1][4]=999999
        old=learning.indicators.catalog(a)
        new=learning.indicators.catalog(b)
        self.assertGreaterEqual(len(old),50)
        for k,col in old.items():
            self.assertEqual(len(col),231,k)
            self.assertEqual(col,new[k][:231],k)
            self.assertAlmostEqual(col[-1],learning.formula(k,a)[-1],msg=k)
        self.assertAlmostEqual(old["donchian_high"][-1],1230)
        self.assertAlmostEqual(old["stochastic"][-1],100*14/15)
        self.assertAlmostEqual(old["adx"][-1],100,places=4)
        self.assertEqual(old["obv"][-1],230*15)
        self.assertEqual(old["tick_ratio"][-1],1)
        self.assertEqual(old["efficiency"][-1],1)
        self.assertEqual(old["atr_ratio"][-1],1)
        self.assertAlmostEqual(old["roc"][-1],100*12/1218)
        self.assertAlmostEqual(old["williams"][-1],-100/15)

    def test_regime_distinguishes_noise_spike_and_unusual_spread(self):
        self.assertTrue(hasattr(learning,"indicators"))
        detect=learning.indicators.regime
        self.assertEqual(detect(tape(200))["state"],"up")
        self.assertEqual(detect(tape(200,-1))["state"],"down")
        self.assertEqual(detect(tape(18))["state"],"unknown")
        r=tape(200,0)
        self.assertIn(detect(r)["state"],("range","quiet"))
        r[-1][6]=20
        self.assertEqual(detect(r)["state"],"spread")
        r[-1][6]=2
        r[-1][2]+=50
        self.assertEqual(detect(r)["state"],"shock")
        r=tape(200,0)
        for b in r:
            b[1:5]=[1000.]*4
            b[5]=b[9]=0
        self.assertTrue(all(math.isfinite(v) for vs in learning.indicators.catalog(r).values() for v in vs))

    def test_published_wilder_rsi_and_macd_agree_with_reader_independent_columns(self):
        from sample import aligned
        from engine.demo_context import indicators
        self.assertTrue(hasattr(learning,"indicators"))
        r=list(aligned(800))
        lib=learning.indicators.catalog(r)
        for expected,key in ((r[-1][7],"wilder_rsi"),(r[-1][8],"ema20"),(r[-1][9],"atr14")):
            self.assertAlmostEqual(expected,lib[key][-1],5)
        for key in ("macd_atr","macd_hist_atr","ema_slope_atr","band_z"):
            self.assertAlmostEqual(indicators(r)[key],lib[key][-1],3)
