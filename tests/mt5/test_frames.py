import unittest
import math
from sample import series
from engine import frames, quotes, replay, learning, market, qwen
from test_replay import SPEC


class Frames(unittest.TestCase):
    def test_no_blending_future_or_missing_minutes(self):
        data=list(series(12004,1735689600))
        for period in frames.MINUTES:
            bars=frames.compose(data,period)
            self.assertEqual(len(bars),len(data)//period)
            self.assertEqual(frames.seconds(bars[-1]),period*60)
            if period==1:
                self.assertEqual(bars,data)
                continue
            first=data[:period]
            self.assertEqual(list(bars[0][:6]),[first[0][0],first[0][1],max(b[2] for b in first),
                  min(b[3] for b in first),first[-1][4],sum(b[5] for b in first)])
            drop=frames.compose(data[:2]+data[3:],period)
            self.assertEqual(drop[0][0],data[period][0])
            self.assertEqual(bars[:30],frames.compose(data[:30*period+1],period))
            if len(bars)>=256:
                self.assertEqual(market.compare_indicators(bars,.01)["state"],"ok")
        self.assertEqual(frames.compose(data[1:6],5),[])
        self.assertEqual(frames.compose([data[0],data[1],data[1],data[3],data[4]],5),[])

    def test_configuration_is_canonical(self):
        p=frames.defaults()
        for key,v in (("minutes",True),("minutes",2.1),("minutes",240),("rr",0),("rr",True),("rr",math.nan),
                      ("stop",7),("adaptive",0),("extra",9),("limits",dict(position=2,total=3,daily=1))):
            with self.assertRaises(ValueError):
                frames.normalize(dict(p,**{key:v}))
        limits=dict(position=15,total=30,daily=100)
        self.assertEqual(frames.normalize(dict(p,limits=limits))["limits"],limits)

    def test_labels_and_training_use_selected_horizon(self):
        m5=frames.compose(list(series(9000,1735689600)),5)
        spec=dict(SPEC,profile=dict(frames.defaults(),minutes=5,rr=2.,stop=1.25))
        self.assertTrue(learning.label(m5,1) is not None)
        self.assertIsNone(learning.label(m5[:2]+m5[3:],0))
        stats=qwen.training_summary(m5)
        self.assertEqual(stats["timeframe"],"M5")
        self.assertTrue(stats["samples"])
        sealed=[]
        r=replay.evaluate(m5,spec,None,lambda *x:sealed.append(x) or True)
        self.assertTrue(replay.consistent(r))
        self.assertEqual(sealed[0][1],m5[-1][0]+240)
        self.assertEqual(r["policy"]["profile"],spec["profile"])
        self.assertTrue(r["comparisons"])
        self.assertTrue(r["orders"])
        for o in r["orders"]:
            a=o["A"]
            self.assertEqual(o["signal"]+300,a["opened"])
            self.assertGreaterEqual(abs(a["tp"]-a["entry"])+1e-7,2*abs(a["entry"]-a["original_sl"]))
        r["policy"]["profile"]["minutes"]=1
        self.assertFalse(replay.consistent(r))

    def test_both_directions_only_protect_never_loosen(self):
        k=replay.costs(SPEC)
        for side in (-1,1):
            sl=100-side*2
            tp=100+side*4
            for gain in [-.5,.8,1.2,1.45,1.65,.1,-.9,3]:
                px=100+side*gain*2
                new,goal=replay.ratchet(side,px,100,sl,tp,100-side*2,100+side*4,k,.05)
                self.assertGreaterEqual((new-sl)*side,0)
                if gain==-.5:
                    self.assertGreater((tp-goal)*side,0)
                if goal!=tp:
                    self.assertGreater((new-sl)*side,0)
                    self.assertGreater((goal-px)*side,k["stops"])
                    self.assertGreater((px-new)*side,k["stops"])
                if (goal-tp)*side>0:
                    self.assertGreater((new-100)*side,0)
                sl,tp=new,goal
            self.assertGreater((sl-100)*side,0)
            self.assertGreater((tp-100)*side,4)

    def test_long_tick_offsets_are_bound_to_period(self):
        b=[1735689600,10,14,8,11,4,2,50,10,1,5]
        seq=[(b[0]*1000+offset,0,v,v+.1,1) for offset,v in zip((0,70000,190000,299999),(10,14,8,11))]
        self.assertTrue(quotes.complete(b,seq))
        self.assertFalse(quotes.complete(b[:10],seq))
        proof=quotes.describe({b[0]:seq},[],[b])
        packed=quotes.payload({b[0]:seq})
        self.assertTrue(quotes.verify(packed,proof,[],[b]))
        self.assertFalse(quotes.verify(packed,proof,[],[b[:10]]))
