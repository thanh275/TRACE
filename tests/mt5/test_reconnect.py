import unittest
import time
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from engine import providers,qwen

LINK="b"*32
OK=dict(text="Đã phân tích.",usage=dict(input=63,output=8,hit=0))


class Reconnect(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home=Path(temp.name).resolve()
        self.r=providers.Router(self.home)
        self.p=ThreadPoolExecutor(2)
        self.addCleanup(self.p.shutdown)
        self.addCleanup(self.r.shutdown)
        self.r.delays=(.025,.025)
        self.deep=providers.config("deepseek","deepseek-v4-pro",20,1,"max",reconnect=True)
        self.r.select(self.deep,LINK)

    def start(self,**options):
        return self.p.submit(self.r.run_guarded,"chat",options,qwen.respond,"Trả lời ngắn gọn.")

    def job(self):
        for _ in range(300):
            data=self.r.next_job()
            if data:return data
            time.sleep(.005)
        self.fail("missing dispatch")

    def answer(self,reply):
        job=self.job()
        self.r.deliver(job["id"],reply)
        return job

    def view(self):
        return self.r.usage.view(int(time.time()))

    def test_retry_same_input_once_with_new_attempt_and_hold_uncertain_cost(self):
        task=self.start()
        first=self.answer(dict(error="timeout"))
        again=self.job()
        self.assertNotEqual(first.pop("id"),again["id"])
        self.r.deliver("invalid",OK)
        self.assertEqual(first,{k:v for k,v in again.items() if k!="id"})
        self.assertFalse(self.r.status()["ready"])
        self.r.deliver(again["id"],OK)
        text,metrics=task.result(2)
        self.assertEqual(text,OK["text"])
        self.assertEqual(metrics["attempts"],2)
        self.assertTrue(self.r.status()["ready"])
        self.assertEqual(self.view()["unknown"],1)
        self.assertEqual(self.view()["today"]["deepseek"]["calls"],2)
        self.assertGreater(self.view()["today"]["deepseek"]["reserved"],self.view()["cost"])
        self.assertIsNone(self.r.next_job())

    def test_never_exceeds_calls_or_budget_on_uncertain_network_failure(self):
        for change in (dict(calls=1),dict(budget=.09)):
            with self.subTest(change=change):
                self.r.select(dict(self.deep,**change),LINK)
                t=self.start()
                initial=self.answer(dict(error="interrupted"))
                self.assertRaises(providers.ServiceError,t.result,2)
                self.assertFalse(self.r.status()["ready"])
                self.assertIsNone(self.r.next_job())
                self.r.deliver(initial["id"],OK)
                self.assertFalse(self.r.status()["ready"])

    def test_cancel_and_expire_before_disconnect_does_not_resend(self):
        for by in ("stop","deadline","source","cancel"):
            self.r.stopped.clear()
            self.r.select(self.deep,LINK)
            self.r.delays=(.5,)
            flag=threading.Event()
            t=self.start(cancel=flag,deadline=time.monotonic()+(.1 if by=="deadline" else 30))
            self.answer(dict(error="offline",unsent=True))
            if by=="stop":self.r.stopped.set()
            if by=="source":self.r.invalidate()
            if by=="cancel":flag.set()
            self.assertRaises(providers.ServiceError,t.result,1)
            self.assertIsNone(self.r.next_job())
            self.assertEqual(self.view()["today"]["deepseek"]["calls"],0)

    def test_no_retry_for_billing_auth_schema_quota_or_if_declined(self):
        for err in ("login","quota","invalid","permission","billing","model","interrupted"):
            self.r.select(dict(self.deep,reconnect=err!="interrupted"),LINK)
            t=self.start()
            self.answer(dict(error=err))
            self.assertRaises(providers.ServiceError,t.result,1)
            self.assertIsNone(self.r.next_job())
            self.assertFalse(self.r.status()["ready"])

    def test_counted_invalid_backoff_accepts_a_new_query_never_replays_the_old_prompt(self):
        old=self.start()
        sent=self.answer(dict(error="invalid",usage=dict(input=23,output=8)))
        self.assertRaises(providers.ServiceError,old.result,1)
        self.assertIsNone(self.r.next_job())
        self.assertTrue(self.r.status()["reconnecting"])
        with patch("engine.providers.time.monotonic",return_value=time.monotonic()+150):
            new=self.p.submit(self.r.run,"probe",qwen.probe)
            check=self.answer(OK)
            self.assertNotEqual(check["prompt"],sent["prompt"])
            self.assertTrue(new.result(1))
        self.assertEqual(self.view()["today"]["deepseek"]["calls"],2)
        self.assertTrue(self.r.status()["ready"])
        self.assertTrue(self.r.status()["tested"])

    def test_chatgpt_outage_backoff_recovers_and_ignores_late_replies(self):
        self.r.select(providers.config("chatgpt","fixture",5,reconnect=True),LINK)
        t=self.start()
        first=self.answer(dict(error="offline",unsent=True))
        self.answer(dict(error="unavailable"))
        self.answer(dict(error="unavailable"))
        self.assertRaises(providers.ConnectionLost,t.result,2)
        status=self.r.status()
        self.assertFalse(status["ready"])
        self.assertTrue(status["reconnecting"])
        self.assertGreater(status["retry_in"],0)
        self.r.deliver(first["id"],OK)
        self.assertIsNone(self.r.next_job())
        self.assertFalse(self.r.status()["ready"])
        with patch("engine.providers.time.monotonic",return_value=time.monotonic()+150):
            self.assertTrue(self.r.status()["ready"])
            t=self.start()
            self.answer(OK)
            self.assertEqual(t.result(1)[0],OK["text"])
        self.assertTrue(self.r.status()["tested"])
        self.assertEqual(self.view()["today"]["chatgpt"]["calls"],3)

    def test_cancelled_entry_before_dispatch_never_spends_or_leaves_the_queue(self):
        for waiting in (True,False):
            flag=threading.Event()
            if waiting:
                with self.r.line:
                    task=self.p.submit(self.r.run_guarded,"entry",dict(cancel=flag),qwen.respond,"Kiểm tra giá.")
                    flag.set()
                    self.assertRaises(providers.SignalWithdrawn,task.result,1)
            else:
                task=self.p.submit(self.r.run_guarded,"entry",dict(cancel=flag),qwen.respond,"Kiểm tra giá.")
                for _ in range(200):
                    if not self.r.outbox.empty():break
                    time.sleep(.005)
                self.assertFalse(self.r.outbox.empty())
                flag.set()
                self.assertIsNone(self.r.next_job())
                self.assertRaises(providers.SignalWithdrawn,task.result,1)
            self.assertFalse(self.r.tested)
            self.assertIsNone(self.r.next_job())
            self.assertEqual(self.view()["today"]["deepseek"]["calls"],0)

    def test_withdrawal_only_for_clean_reply_in_same_entry_session(self):
        for reason in ("price","deadline","generation","stop","chat"):
            with self.subTest(reason=reason):
                self.r.stopped.clear()
                self.r.select(self.deep,LINK)
                flag=threading.Event()
                guard=dict(cancel=flag,deadline=time.monotonic()+30)
                kind="chat" if reason=="chat" else "entry"
                task=self.p.submit(self.r.run_guarded,kind,guard,qwen.respond,"Kiểm tra.")
                payload=self.job()
                if reason=="generation":self.r.invalidate()
                if reason=="stop":self.r.stopped.set()
                if reason=="deadline":
                    with self.r.lock:
                        self.r.guards[payload["id"]]["deadline"]=time.monotonic()-1
                else:
                    flag.set()
                self.r.deliver(payload["id"],OK)
                error=task.exception(timeout=2)
                self.assertIs(type(error),providers.SignalWithdrawn if reason in ("price","deadline") else providers.ServiceError)
                self.assertFalse(self.r.tested)
                self.assertIsNone(self.r.next_job())
                self.assertTrue(self.r.events.empty())
        self.assertEqual(self.view()["tokens"],5*71)

    def test_price_expiry_never_conceals_transport_or_accounting_failure(self):
        for reason in ("offline","invalid","login","usage","length","partial"):
            with self.subTest(reason=reason):
                self.r.select(self.deep,LINK)
                self.r.tested=True
                flag=threading.Event()
                task=self.p.submit(self.r.run_guarded,"entry",dict(cancel=flag),qwen.respond,"Giá mới.")
                job=self.job()
                flag.set()
                data={"offline":dict(error="offline",unsent=True),
                      "invalid":dict(error="invalid",usage=OK["usage"]),
                      "login":dict(error="login"),"usage":dict(text="Không có số liệu."),
                      "length":dict(error="length",usage=OK["usage"]),
                      "partial":dict(error="length")}[reason]
                self.r.deliver(job["id"],data)
                error=task.exception(timeout=2)
                self.assertIsInstance(error,providers.ServiceError)
                self.assertNotIsInstance(error,providers.SignalWithdrawn)
                self.assertIsNone(self.r.next_job())
                if reason in ("usage","login","partial"):
                    self.assertTrue(self.r.hold)
                else:
                    self.assertFalse(self.r.tested)
        self.assertEqual(self.view()["tokens"],2*71)
        self.assertEqual(self.view()["unknown"],3)
        self.assertEqual(self.view()["today"]["deepseek"]["calls"],5)

    def test_ollama_rechecks_local_model_before_resending(self):
        self.r.select(providers.config("ollama",providers.LOCAL),LINK)
        response=dict(message=dict(content="Kết quả"),done=True,prompt_eval_count=25,eval_count=3)
        with patch.object(qwen,"available",return_value=dict(ready=True,version="v-test")) as check, \
             patch.object(qwen,"local",side_effect=[qwen.Disconnected("mất mạng"),response]) as local:
            text,metrics=self.start().result(2)
            self.assertEqual(local.call_count,2)
            self.assertGreaterEqual(check.call_count,2)
            self.assertEqual(text,"Kết quả")
            self.assertEqual(metrics["attempts"],2)
            self.assertEqual(self.view()["tokens"],28)

    def test_config_and_restart_preserve_limits_without_starting_a_paid_session(self):
        self.assertRaises(providers.ServiceError,providers.config,"chatgpt","fixture",30,reconnect="true")
        new=providers.Router(self.home,self.deep)
        self.assertTrue(new.choice["reconnect"])
        self.assertFalse(new.status()["ready"])
        self.assertRaises(providers.ServiceError,new.run,"chat",qwen.respond,"hỏi")
        self.assertIsNone(new.next_job())
