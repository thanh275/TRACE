"""Disconnected model, outcome reconciliation and restart. No external model or terminal."""
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from engine import ledger,providers,qwen,trade_review as tr
from engine.app import App
from engine.safety import Denied

TEXT='{"verdict":"reviewed","note":"Cần kiểm tra phần chi phí."}'
REPLY=(TEXT,dict(model="sample",version="v1",attempts=2))


class Outcome(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.home=Path(d.name).resolve()
        self.open()
        self.addCleanup(lambda:self.app.close())
        self.src=self.app.src="fixture-source"
        self.app.j.put("last_src",self.src)
        self.stamp=int(time.time())
        self.plan=dict(id="case42",side=1,created=self.stamp-7,price=2784.314,sl=2783.314,risk=2,
                       strategy="private-strategy",profile=dict(minutes=15),session="private-session")

    def open(self):
        self.app=App(self.home/"app",self.home/"mail")
        self.app.machine=dict(ac=True)
        self.app.settings["web"]=False
        if not self.app.router.external:
            self.app.model=dict(name=qwen.MODEL,version="v1",ready=True)

    def reopen(self):
        self.app.close()
        self.open()
        self.assertEqual(self.app.src,self.src)

    def settle(self,net=1.2,book="demo",status="closed"):
        with self.app.j.db:
            ledger.save(self.app.j,self.src,self.plan,book,self.stamp*1000-1000,self.stamp*1000,status,
                        net,.2,0,.02,.1,None,True,"DEAL_REASON_TP")

    def record(self):
        return tr.detail(self.app.j,self.src,self.plan["id"],"outcome")

    def send(self,reply=REPLY,delay=0):
        with patch("engine.qwen.respond",return_value=reply) as call:
            self.assertTrue(self.app.reviews_ai.next(self.app,self.stamp+delay))
            self.assertFalse(self.app.reviews_ai.next(self.app,self.stamp+delay))
            self.app.pending["outcome"].result(timeout=1)
            self.app._finished()
        return call.call_args.args[0]

    def test_persistent_per_demo_only_private_projection_and_no_duplicates(self):
        self.settle(book="B")
        self.settle(status="partial",net=None)
        self.assertIsNone(self.record())
        self.settle()
        self.reopen()
        self.assertEqual(self.record()["state"],"queued")
        prompt=self.send()
        for key in ("2784.314",self.plan["id"],self.plan["strategy"],self.plan["session"],self.src):
            self.assertNotIn(key,prompt)
        self.assertIn('"net_r":0.6',prompt)
        self.assertEqual(self.record()["result"]["attempts"],2)
        self.settle()
        self.reopen()
        self.assertEqual(self.record()["state"],"done")
        self.assertFalse(self.app.reviews_ai.next(self.app,self.stamp+99))
        self.assertFalse(self.app.d["enabled"])

    def test_correction_cannot_take_result_of_previous_fill(self):
        self.settle()
        a=self.app
        with patch("engine.qwen.respond",return_value=REPLY):
            a.reviews_ai.next(a,self.stamp)
            a.pending["outcome"].result(timeout=1)
            self.settle(-5)
            a._finished()
        self.assertEqual(self.record()["state"],"queued")
        self.assertFalse(self.record()["result"])
        self.assertIn('"net_r":-2.5',self.send())
        self.settle(None,status="unknown")
        self.assertEqual(self.record()["state"],"unsettled")
        self.assertFalse(a.reviews_ai.next(a,self.stamp+999))

    def test_journal_after_network_failure_and_cold_start(self):
        self.settle()
        a=self.app
        with patch("engine.qwen.respond",side_effect=providers.ConnectionLost("offline")):
            self.assertTrue(a.reviews_ai.next(a,self.stamp))
            self.assertRaises(providers.ConnectionLost,a.pending["outcome"].result,timeout=1)
            a._finished()
        self.assertEqual(self.record()["state"],"waiting")
        self.reopen()
        self.assertFalse(self.app.reviews_ai.next(self.app,self.stamp+15))
        self.send(delay=65)
        self.assertEqual(self.record()["state"],"done")
        self.assertEqual(self.record()["tries"],2)

    def test_cold_entry_is_never_reconstituted_and_outcome_needs_session(self):
        self.settle()
        with self.app.j.db:
            self.app.j.db.execute("UPDATE trade_checks SET state='checking'")
            self.app.j.db.execute("""INSERT INTO trade_checks VALUES(?,?,'entry','dummy','ready',0,1,0,'{}',NULL)""",
                                   (self.src,"cold"))
        choice=providers.config("deepseek","deepseek-flash",30,5,reconnect=True)
        self.app.j.put("provider",choice)
        self.reopen()
        self.assertEqual(tr.detail(self.app.j,self.src,"cold","entry")["state"],"expired")
        self.assertIsNone(self.app.reviews_ai.ticket)
        self.assertEqual(self.record()["state"],"uncertain")
        self.assertFalse(self.app.router.status()["ready"])
        self.app._tasks()
        self.assertNotIn("outcome",self.app.pending)
        self.assertIsNone(self.app.router.next_job())

    def test_schema_failure_waits_for_deliberate_requeue(self):
        self.settle()
        a=self.app
        with patch("engine.qwen.respond",return_value=('{"verdict":"reviewed","note":"n","trade":true}',{})):
            a.reviews_ai.next(a,self.stamp)
            self.assertRaises(qwen.ModelUnavailable,a.pending["outcome"].result,timeout=1)
            a._finished()
        self.assertEqual(self.record()["state"],"review")
        self.assertFalse(a.reviews_ai.next(a,self.stamp+3600))
        request=dict(op="reviewOutcome",id=self.plan["id"],basis=self.record()["basis"])
        self.assertRaises(Denied,a.command,dict(request,basis="wrong"))
        a.command(request)
        self.assertRaises(Denied,a.command,request)
        self.send()
        self.assertEqual(self.record()["state"],"done")

    def test_shortage_and_lost_session_are_not_order_commands(self):
        for text in ('{"verdict":"consistent","note":"x"}',
                     '{"verdict":"consistent","note":"Tôi gửi lệnh","send":true}',
                     '{"verdict":"buy","note":"Không đúng giao thức"}'):
            with patch("engine.qwen.respond",return_value=(text,{})):
                self.assertRaises(qwen.ModelUnavailable,tr.analyze,"entry",dict(side=1))
        self.assertFalse(any((self.home/"mail"/f).exists() for f in ("intent.tsv","permit.tsv","manage.tsv")))

    def test_question_retries_only_in_its_own_live_context(self):
        app=self.app
        app.memory.bind(app.src)
        app.timers["ollama"]=time.monotonic()
        with patch("engine.qwen.answer",side_effect=providers.ConnectionLost("offline")):
            app.message("Mô hình còn đang học gì?")
            self.assertRaises(providers.ConnectionLost,app.pending["chat"].result,timeout=1)
            app._finished()
        self.assertTrue(app.question["retry"])
        with patch("engine.qwen.answer",return_value="Đã kết nối.") as mock:
            app.settings["web"]=False
            app._tasks()
            app.pending["chat"].result(timeout=1)
            app._finished()
            self.assertEqual(mock.call_count,1)
            self.assertIsNone(app.question)
        self.assertEqual(app.memory.find()[-1]["text"],"Đã kết nối.")
        self.assertFalse(app.d["enabled"])

    def test_trace_only_postmortem_preserves_the_actual_numeric_context(self):
        self.plan["paper"]="private-paper"
        with self.app.j.db as db:
            db.execute("""INSERT INTO trade_checks VALUES(?,?,'entry','k','checked',0,1,?,?,NULL)""",
                       (self.src,self.plan["paper"],self.stamp-8,'{"side":1,"minutes":15,"rsi":0.456,"extra":"private-content"}'))
        self.settle()
        prompt=self.send(delay=5)
        self.assertIn('"rsi":0.456',prompt)
        self.assertNotIn("private",prompt)
        self.assertEqual(self.record()["result"]["critique"]["initial"]["rsi"],.456)
