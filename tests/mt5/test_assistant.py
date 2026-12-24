import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from engine import providers, qwen
from engine.app import App
from engine.safety import Denied


class Assistant(unittest.TestCase):
    def setUp(self):
        root=tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        home=Path(root.name).resolve()
        self.app=x=App(home/"home",home/"mail")
        self.addCleanup(x.close)
        x.router.select(providers.config("deepseek","deepseek-v4-pro",45,5),"b"*32)
        x.model=x.router.status()
        x.machine=dict(ac=True,thermal="nominal",memory="normal")
        x.health.success("main",time.monotonic())

    def switch(self,on=True):
        return self.app.command(dict(op="assistant",enabled=on))

    def start(self):
        x=self.app
        x.j.task("Kiểm tra mô hình phụ",owner=True,minutes=1)
        x.active=x.j.next_task()
        x.active_src=x.src
        x.j.progress(x.active["id"],"running","Đang thử.",20)
        return x.active["id"]

    def test_choice_is_explicit_and_local_never_takes_entry_or_chat(self):
        x=self.app
        self.assertFalse(x.state()["assistant"]["enabled"])
        with self.assertRaises(Denied):
            self.switch("true")
        self.assertFalse(x.sidecar.handles(x,"explore"))
        self.switch()
        for name in ("entry","outcome","watch","chat","bot","probe","compare","model","improve"):
            self.assertFalse(x.sidecar.handles(x,name))
        for name in ("explore","study","idea"):
            self.assertTrue(x.sidecar.handles(x,name))
        x.router.select(providers.config("ollama",providers.LOCAL),"")
        self.assertFalse(x.sidecar.handles(x,"explore"))
        self.assertTrue(x.j.get("assistant"))
        self.switch(False)
        self.assertFalse(x.j.get("assistant"))

    def test_meter_and_health_are_separate(self):
        x=self.app
        self.switch()
        job=self.start()
        before=x.health.checked
        def work():
            text,metrics=qwen.respond("ý tưởng")
            return dict(title="Mẫu",hypothesis=text,metrics=metrics)
        with patch("engine.qwen.available",return_value=dict(version="local",ready=True)), \
                patch("engine.qwen.local",return_value=dict(done=True,message=dict(content="ý tưởng"),
                      prompt_eval_count=72,eval_count=12)) as call:
            x.submit("idea",work)
            self.assertNotIn("idea",x.health.busy)
            x.pending["idea"].result(2)
            x._finished()
            self.assertEqual(call.call_args.args[0],"chat")
        self.assertTrue(x.j.get("seed:"+str(job)))
        self.assertFalse(x.router.tested)
        self.assertEqual((x.health.version,x.health.checked),("main",before))
        status=x.state()
        self.assertEqual(status["usage"]["cost"],0)
        self.assertEqual(status["usage"]["by_job"][0]["kind"],"assistant_idea")
        self.assertEqual(status["assistant"]["tokens"],84)
        self.assertEqual(status["assistant"]["completed"],1)
        self.assertFalse(x.router.next_job())

    def test_failed_local_work_cannot_trigger_paid_recovery(self):
        x=self.app
        self.switch()
        job=self.start()
        def fail():
            raise qwen.ModelUnavailable("fixture")
        x.submit("explore",fail)
        with self.assertRaises(qwen.ModelUnavailable):
            x.pending["explore"].result(2)
        x._finished()
        self.assertIsNone(x.active)
        self.assertEqual(x.j.next_task()["id"],job)
        self.assertTrue(x.sidecar.blocker(x))
        self.assertFalse(x.router.next_job())
        self.assertTrue(x.router.status()["ready"])
        self.assertEqual(x.state()["usage"]["tokens"],0)

    def test_cancel_and_immediate_restart_discard_late_idea(self):
        x=self.app
        self.switch()
        job=self.start()
        wait=threading.Event()
        def late():
            wait.wait(2)
            return dict(title="Phản hồi cũ",hypothesis="Cũ")
        x.submit("idea",late)
        self.switch(False)
        self.switch(True)
        wait.set()
        x.pending["idea"].result(3)
        x._finished()
        self.assertFalse(x.j.get("seed:"+str(job)))
        self.assertEqual(x.j.next_task()["id"],job)

    def test_priority_and_pressure(self):
        x=self.app
        self.switch()
        self.assertFalse(x.sidecar.blocker(x))
        for prop in ("exposure","pending"):
            with patch.dict(x.d,{prop:True}):
                self.assertTrue(x.sidecar.blocker(x))
        for fields in (dict(ac=False),dict(busy=True),dict(memory="warning"),
                       dict(low_power=True),dict(thermal="serious")):
            with patch.dict(x.machine,fields):
                self.assertTrue(x.sidecar.blocker(x))
        x.router.hold="Chờ bật lại"
        self.assertTrue(x.sidecar.blocker(x))

    def test_private_training_references_reach_only_the_local_worker(self):
        x=self.app
        self.switch()
        self.start()
        note="Mẫu huấn luyện riêng"
        with patch("engine.research.research_memory",return_value=note), \
             patch("engine.micro.lesson",return_value=""),patch("engine.economy.lesson",return_value=""):
            self.assertIn(note,x._research_notes(x.active,1,0))
            self.switch(False)
            self.assertEqual("",x._research_notes(x.active,1,0))

    def test_local_instruction_and_no_remote_leak_after_switch(self):
        x=self.app
        self.switch()
        note="Chỉ trên máy"
        with patch("engine.qwen.respond",return_value=("{}",{})) as call:
            for route in (x.sidecar.router,x.router):
                with self.assertRaises(qwen.ModelUnavailable):
                    route.run("study",qwen.propose,"Mục tiêu",{},note,[])
                prompt=call.call_args[0][0]
                self.assertEqual(note in prompt,route.assistant)
                self.assertEqual("Bài thử trên Mac" in prompt,route.assistant)
