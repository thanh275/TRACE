import unittest
from unittest.mock import patch
from engine import sizing, trade_review, qwen
from engine.safety import Denied

class SizeTests(unittest.TestCase):
    def setUp(self):
        self.a=dict(minimum=.01,maximum=100,step=.01,equity=10000,free=9000,contract=100,leverage=100)
        self.f=dict(learning=True,auto_size=True,indicators=dict(tick_activity=1.,atr_ratio=1.),
                    training=dict(stressed=dict(mean_r=.12)),feedback=dict(n=0,last_r=[],mean_r=None))
        self.f["allocation"]=sizing.adjustment(self.f)

    def test_budget_stop_grid_margin(self):
        calc=lambda loss,room=25:sizing.quote(self.a,2500,loss,room,10000,dict(weight=1,share=100))
        self.assertEqual(calc(100)["volume"],.25)
        self.assertEqual(calc(580)["volume"],.04)
        self.assertEqual(calc(1160)["volume"],.02)
        self.assertEqual(calc(580,6)["volume"],.01)
        self.a["free"]=65
        self.assertEqual(calc(100)["volume"],.02)
        with self.assertRaises(Denied):calc(2501)
        for bad in (0,-1,True,float("nan"),float("inf")):
            with self.assertRaises(Denied):calc(bad)

    def test_inference_only_reduces(self):
        initial=sizing.adjustment(self.f)["weight"]
        with patch.dict(self.f["feedback"],dict(n=2,last_r=[-1,-1],mean_r=-1)):
            self.assertLess(sizing.adjustment(self.f)["weight"],initial)
        self.assertLess(sizing.quote(self.a,2500,100,100,11000,dict(weight=1,share=100))["volume"],1)
        for key,v in (("tick_activity",.3),("atr_ratio",1.8),("tick_activity",None)):
            with patch.dict(self.f["indicators"],{key:v}):
                self.assertLess(sizing.adjustment(self.f)["weight"],initial)
        for share in (0,True,1.5,101):
            with self.assertRaises(Denied):sizing.quote(self.a,2500,100,100,10000,dict(weight=1,share=share))

    def test_model_cannot_name_volume(self):
        def response(payload):
            with patch("engine.qwen.respond",return_value=(payload,{})):
                return trade_review.analyze("entry",self.f)
        base='{"verdict":"consistent","note":"Kiểm tra mẫu thử."'
        for suffix in ('}',',"share":0}',',"share":true}',',"share":101}',',"share":50,"lot":3}'):
            with self.assertRaises(qwen.ModelUnavailable):response(base+suffix)
        self.assertEqual(response(base+',"share":35}')["allocation"]["share"],35)
        self.f["training"]["stressed"]["mean_r"]=-.1
        self.assertLess(sizing.adjustment(self.f)["weight"],self.f["allocation"]["weight"])

    def test_minimum_share_never_rounded_up_to_a_trade(self):
        a=dict(self.a,ask=2500,bid=2499.90,tick_size=.01,tick_value=1,profile=dict(limits=None))
        d=dict(day_base=10000,peak=10000,proof=dict(slippage=.1,cost=5),
               caps=dict(position=100,total=100,daily=250))
        p=dict(side=1,A=dict(sl=2490))
        adj=dict(weight=.5)
        self.assertEqual(sizing.minimum_share(a,d,p,adj),21)
        with self.assertRaises(Denied):
            sizing.calculate(a,d,2500,2490,dict(adj,share=20))
        self.assertEqual(sizing.calculate(a,d,2500,2490,dict(adj,share=21))["volume"],.01)
        self.assertIsNone(sizing.minimum_share(a,d,p,dict(weight=.05)))
        a["profile"]["limits"]=dict(position=5,total=10,daily=20)
        self.assertIsNone(sizing.minimum_share(a,d,p,adj))
