"""Current context measurements, with no external side effects."""
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from engine import providers, contextpack, qwen, live_context
from engine.app import App


class ContextPanel(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name).resolve()
        self.app=App(root/"state",root/"bridge",offline=True)
        self.addCleanup(self.app.close)
        self.app.command({"op":"contextPanel","open":True})
        self.router=self.app.router

    def snapshot(self):
        return self.app.state()["context_panel"]

    def test_compression_rest_recall(self):
        m=self.app.memory
        for n in range(25):
            m.add("owner","Kiểm tra độ lệch số "+str(n)+" trên khung này "*35,minutes=1)
        state=self.app.state()
        chat=state["context_panel"]["rows"]["chat"]
        self.assertEqual(chat["tokens"],state["context"]["after"])
        self.assertLess(chat["tokens"],state["context"]["before"])
        self.assertEqual(chat["bytes"],len(state["summary"].encode()))
        self.assertTrue(chat["compressed"])
        m.active_at=int(time.time())-301
        self.app._rest_chat()
        self.assertTrue(m.pack("Đọc lại",minutes=1).text)
        self.app.command({"op":"search","history":True})
        chat=self.snapshot()["rows"]["chat"]
        self.assertTrue(chat["resting"])
        self.assertEqual((chat["tokens"],chat["bytes"]),(0,0))

    def test_concurrent_lanes_and_release_after_error(self):
        stream=self.router.contexts
        self.assertIs(stream,self.router.for_job("watch").contexts)
        self.assertIs(stream,self.app.sidecar.router.contexts)
        with stream.hold("ollama","chat","câu riêng tư"):
            with self.assertRaises(ValueError):
                with stream.hold("ollama","watch","a"*300):
                    info=self.snapshot()
                    self.assertNotIn("câu riêng tư",str(info))
                    self.assertEqual(info["rows"]["watch"]["tokens"],100)
                    self.assertEqual(info["rows"]["chat"]["tokens"],contextpack.approx("câu riêng tư"))
                    self.assertEqual(info["rows"]["research"]["bytes"],0)
                    raise ValueError
            self.assertEqual(self.snapshot()["rows"]["watch"]["bytes"],0)
        self.assertFalse(any(r["tokens"] for r in self.snapshot()["rows"].values()))

    def test_local_request_boundary(self):
        def fake(route,payload,timeout):
            expected=sum(len(r["content"].encode()) for r in payload["messages"])
            self.assertEqual(self.snapshot()["rows"]["research"]["bytes"],expected)
            return dict(message={"content":"ok"},done=True,prompt_eval_count=9876,eval_count=8)
        with patch("engine.qwen.available",return_value=dict(ready=True,version="X")),patch("engine.qwen.local",side_effect=fake):
            self.router.for_job("study").run("study",qwen.respond,"câu hỏi")
        self.assertEqual(self.snapshot()["rows"]["research"]["tokens"],0)
        self.assertGreater(self.app.state()["usage"]["tokens"],0)
        self.assertEqual(self.snapshot()["rows"]["research"]["last"]["tokens"],9876)

    def test_cloud_request_and_switch(self):
        for provider in ("chatgpt","deepseek"):
            self.router.choice["provider"]=provider
            self.router.link="0"*32
            def check(kind,choice,job,start):
                panel=self.snapshot()
                self.assertNotIn("model",panel)
                self.assertNotIn("bytes",str(panel))
                self.assertNotIn("0"*32,str(panel))
                self.assertEqual(panel["rows"]["entry"]["tokens"],10)
                self.assertEqual(panel["rows"]["chat"]["tokens"],0)
                return "ok",{}
            with patch.object(self.router,"_attempt",side_effect=check):
                self.router.run("entry",self.router.ask,"entry","x"*15,"y"*15,None,100)
            self.assertEqual(self.snapshot()["rows"]["entry"]["tokens"],0)

    def test_totals_current_separate_from_last(self):
        registry=self.router.contexts
        with registry.hold("ollama","research","z"*330) as report:
            with registry.hold("ollama","watch","abc"):
                v=self.snapshot()
                self.assertEqual(v["total"],111)
                self.assertEqual(v["heap"],sum(row["heap"] for row in v["rows"].values()))
                self.assertGreater(v["heap"],333)
            report["input_tokens"]=84
        v=self.snapshot()
        self.assertEqual((v["total"],v["heap"]),(0,0))
        self.assertEqual(v["rows"]["research"]["last"]["tokens"],84)
        self.assertFalse(v["rows"]["research"]["last"]["estimated"])
        self.assertTrue(v["rows"]["watch"]["last"]["estimated"])
        with registry.hold("ollama","research","next"):
            self.assertEqual(self.snapshot()["rows"]["research"]["last"]["tokens"],84)
        self.router.invalidate()
        self.assertIsNone(self.snapshot()["rows"]["research"]["last"])

    def test_shared_prompt_not_double_counted(self):
        import sys
        text="one shared prompt"*60
        with self.router.contexts.hold("ollama","research",text),self.router.contexts.hold("ollama","watch",text):
            v=self.snapshot()
            self.assertEqual(v["heap"],sys.getsizeof(text))
            self.assertEqual(v["rows"]["shared"]["heap"],v["heap"])

    def test_footprint_reconciles_while_inputs_return_to_zero(self):
        a=self.router.contexts
        with patch("engine.live_context.footprint",side_effect=[1000,1100,1600,1400,1300,1250,1500]):
            a.observe(9)
            self.assertEqual(a.measure()["physical"],1000)
            with a.hold("ollama","research","item"):
                with a.hold("ollama","entry","other"):
                    pass
            current=a.measure()
            again=a.measure()
        self.assertEqual(current["changes"],{"idle":50,"research":400,"overlap":-200})
        self.assertEqual(current["base"]+sum(current["changes"].values()),current["physical"])
        self.assertEqual(again["base"]+sum(again["changes"].values()),1500)
        self.assertEqual(self.snapshot()["total"],0)

    def test_measurement_reset_on_missing_sample_or_new_process(self):
        a=self.router.contexts
        with patch("engine.live_context.footprint",side_effect=[200,220,None,340,360,400]):
            a.observe(7)
            a.measure()
            self.assertEqual(a.measure()["changes"]["idle"],20)
            self.assertIsNone(a.measure())
            self.assertEqual(a.measure()["base"],340)
            a.observe(99)
            self.assertEqual(a.measure()["base"],360)
            a.observe(None)
            self.assertIsNone(a.measure())
            a.observe(99)
            self.assertEqual(a.measure()["base"],400)

    def test_process_window(self):
        a=self.router.contexts
        a.observe(55)
        with patch("engine.live_context.footprint",side_effect=[5000,9000,5500]):
            with a.hold("ollama","entry","test"):
                a.sample()
        # Offline app snapshots detach the runner. Keep this PID attached for the follow-up.
        info=a.view("ollama",["entry"],None,True,set())["rows"]["entry"]["last"]["window"]
        self.assertEqual((info["before"],info["peak"],info["end"]),(5000,9000,5500))
        self.assertFalse(info["overlap"])
        a.observe(55)
        with patch("engine.live_context.footprint",return_value=5150),patch("engine.live_context.time.monotonic",return_value=time.monotonic()+2.1):
            a.sample()
        self.assertEqual(self.snapshot()["rows"]["entry"]["last"]["window"]["after"],5150)
        self.assertEqual(self.snapshot()["heap"],0)

    def test_overlap_change_and_unavailable(self):
        a=self.router.contexts
        a.observe(55)
        with patch("engine.live_context.footprint",return_value=5000):
            with a.hold("ollama","entry","a"),a.hold("ollama","watch","b"):
                a.sample()
            for key in ("entry","watch"):
                self.assertTrue(self.snapshot()["rows"][key]["last"]["window"]["overlap"])
            with a.hold("ollama","entry","other"):
                a.observe(56)
            self.assertIsNone(self.snapshot()["rows"]["entry"]["last"]["window"])
        with patch("engine.live_context.footprint",return_value=None):
            with a.hold("ollama","entry","c"):
                pass
        self.assertIsNone(self.snapshot()["rows"]["entry"]["last"]["window"])

    def test_cloud_no_memory_or_history_crossover(self):
        a=self.router.contexts
        self.router.choice["provider"]="deepseek"
        with a.hold("deepseek","chat","1234567") as report:
            report["input_tokens"]=5
        view=self.snapshot()
        self.assertEqual(view["rows"]["chat"]["last"]["tokens"],5)
        self.assertNotIn("heap",str(view))
        self.assertNotIn("window",str(view))
        self.router.choice["provider"]="chatgpt"
        self.assertIsNone(self.snapshot()["rows"]["chat"]["last"])

    def test_idle_and_disabled(self):
        self.app.command({"op":"contextPanel","open":False})
        self.assertIsNone(self.snapshot())
        with patch("engine.qwen.local") as f:
            self.app.command({"op":"contextPanel","open":True})
            self.snapshot()
            f.assert_not_called()

    def test_background_idle_only_with_fresh_large_sample_and_flat_reader(self):
        model=self.app.model_sample
        model.soft_limit=100
        a=dict(fresh=True,positions=[],orders=[])
        d=dict(enabled=True,paused=True,exposure=False,pending=None)
        model.record(100,{"models":[dict(name=providers.LOCAL,size=101)]})
        self.assertTrue(model.shorten(101,d,a))
        for k,v in (("paused",False),("exposure",True),("pending",{"x":1})):
            self.assertFalse(model.shorten(101,{**d,k:v},a))
        self.assertFalse(model.shorten(101,d,dict(a,positions=[1])))
        self.assertFalse(model.shorten(116,d,a))
        model.record(105,None)
        self.assertIsNone(model.unloaded)
        model.record(110,{"models":[dict(name=providers.LOCAL,size=101)]})
        model.record(115,{"models":[]})
        self.assertEqual(model.view(115)["unloaded"],115)
        self.assertFalse(model.shorten(115,d,a))

    def test_local_idle_never_forces_unload_or_shortens_entry(self):
        sent=[]
        def fake(route,payload,timeout):
            sent.append((route,payload["keep_alive"]))
            return dict(message={"content":"ok"},done=True,prompt_eval_count=9,eval_count=8)
        with patch("engine.qwen.available",return_value=dict(ready=True,version="X")),patch("engine.qwen.local",side_effect=fake):
            for kind in ("idea","entry","chat"):
                self.router.for_job(kind).run_guarded(kind,{"short_idle":True},qwen.respond,"mẫu")
        self.assertEqual(sent,[("chat","15s"),("chat","3m"),("chat","3m")])

    def test_idle_active_demo_waits_for_flat_reader_and_observed_removal(self):
        from engine.market import key_for
        a=dict(fresh=True,connected=True,foreign=False,environment="demo",currency="USD",
               server="Exness-MT5Trial14",account="test",symbol="XAUUSD",positions=[],orders=[])
        a["source"]=key_for(a)
        d=dict(enabled=True,paused=False,pending=None,exposure=False,source=a["source"])
        model=live_context.ModelSample()
        model.soft_limit=100
        item=dict(model=providers.LOCAL,size=101,expires_at="2026-01-01T08:00:00.113145921+08:00")
        model.record(100,dict(models=[item]))
        self.assertEqual(model.view(101)["expires"],1767225600)
        self.assertTrue(model.shorten(101,d,a))
        for key,value in (("foreign",True),("connected",False),("fresh",False),("orders",[1]),
                          ("positions",[1]),("environment","real")):
            self.assertFalse(model.shorten(101,d,dict(a,**{key:value})))
        for key in ("pending","exposure","settling","gap"):
            self.assertFalse(model.shorten(101,dict(d,**{key:True}),a))
        model.record(105,dict(models=[dict(item,expires_at="invalid")]))
        self.assertIsNone(model.view(105)["expires"])
        self.assertIsNone(model.unloaded)
        model.record(110,dict(models=[]))
        self.assertEqual((model.unloaded,model.view(110)["last_size"]),(110,101))
        self.assertFalse(model.shorten(110,d,a))

    def test_model_size_is_not_context(self):
        model=live_context.ModelSample()
        model.record(100,{"models":[dict(name=providers.LOCAL,size=70000000000,context_length=262144,size_vram=70000000000)]})
        self.assertEqual(model.view(101)["bytes"],70000000000)
        self.assertIsNone(model.view(121))
        model.record(110,{"models":[]})
        self.assertEqual(model.view(110)["bytes"],0)
        model.record(115,{"models":[dict(model=providers.LOCAL,size=-1)]})
        self.assertIsNone(model.view(115))
        model.record(120,None)
        self.assertIsNone(model.view(120))
