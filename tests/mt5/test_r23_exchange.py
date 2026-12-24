"""True router + host mailbox protocol, fake providers and synthetic grants only."""
import json
import threading
import time
import unittest
from unittest.mock import patch
from engine import frames, providers, meter
import test_r23_plans as setup


class Exchange(unittest.TestCase):
    setUpClass=classmethod(setup.Future.setUpClass.__func__)
    setUp=setup.Future.setUp
    feed=setup.Future.feed
    grant=setup.Future.grant

    def start(self,helper=False):
        x=self.grant(helper=helper,minutes=frames.MINUTES)
        stamp=self.t-30
        a=x.account
        a.update(tick_ms=a["tick_ms"]-30000,utc=stamp,server_time=a["server_time"]-30)
        for m,rows in self.bars.items():
            self.bars[m]=rows[:-1]
        self.clock.return_value=stamp
        x.calendar.received=stamp
        packet=threading.Event()
        push=x.router.outbox.put
        def hook(job):
            push(job)
            packet.set()
        def local(route,payload,**_):
            self.local_query=payload["messages"][-1]["content"]
            content=self.answer(payload["format"]["properties"])
            return dict(message=dict(content=content),done=True,prompt_eval_count=50,eval_count=12)
        with patch("engine.qwen.available",return_value=dict(ready=True,version="mac",efforts=["off"])), \
                patch("engine.qwen.local",side_effect=local),patch.object(x.router.outbox,"put",hook):
            x._tasks()
            self.assertIn("outlook",x.pending)
            self.assertTrue(packet.wait(2),repr(x.pending["outlook"]))
            if helper:
                x.pending["peer"].result(2)
        self.payload=x.router.next_job()
        self.assertTrue(self.payload)
        return x

    def answer(self,fields):
        return json.dumps({k:dict(direction="wait",strength="normal",note="Kiểm tra kế hoạch theo nến.")
                         for k in fields})

    def complete(self,x,**fields):
        x.router.deliver(self.payload["id"],fields)
        x.pending["outlook"].exception(2)
        x._finished()
        self.assertFalse(x.router.next_job())
        self.assertFalse((self.folder/"intent.tsv").exists())

    def test_both_models_receive_all_five_frames_once_with_distinct_accounting(self):
        x=self.start(True)
        query=self.payload["prompt"]
        self.assertEqual(self.local_query,query.rsplit("\nChỉ trả",1)[0])
        labels=set(json.loads(query.splitlines()[-1])["properties"])
        self.assertEqual(labels,set(map(frames.name,frames.MINUTES)))
        for secret in [x.account["account"],x.src,x.d["session"]]:
            self.assertNotIn(secret,query)
        self.complete(x,text=self.answer(labels),usage=dict(input=123,output=32,hit=1))
        self.assertTrue(x.plans.batch["primary"])
        self.assertTrue(x.plans.batch["peer"])
        self.assertEqual(10,x.j.db.execute("SELECT count(*) FROM forecasts").fetchone()[0])
        jobs=x.router.usage.view(int(time.time()))["by_job"]
        measured={v["kind"]:v["tokens"] for v in jobs}
        self.assertEqual(measured["outlook"],155)
        self.assertEqual(measured["assistant_peer"],62)
        self.assertFalse(x.router.hold)

    def test_expired_reply_cannot_hide_a_billing_hold(self):
        x=self.start()
        x.plans.cancel.set()
        self.complete(x,error="billing")
        self.assertEqual(x.router.hold,providers.ERRORS["billing"])
        self.assertFalse(x.plans.batch["primary"])
        self.assertFalse(x.plans.outage(x,self.t))

    def test_dispatched_timeout_unknown_is_not_resent_and_cannot_open_backup(self):
        x=self.start()
        self.complete(x,error="timeout")
        self.assertTrue(x.router.recovery())
        self.assertFalse(x.plans.outage(x,self.t))
        self.assertFalse(x.router.lost_transport)
        self.assertFalse(x.plans.batch["primary"])
        self.assertIsNone(x.router.next_job())

    def test_late_healthy_completion_cannot_extend_the_previous_grant_or_model_check(self):
        x=self.start()
        x.health.checked=-1000
        self.clock.return_value=self.t
        names=json.loads(self.payload["prompt"].splitlines()[-1])["properties"]
        self.complete(x,text=self.answer(names),usage=dict(input=50,output=6,hit=0))
        self.assertFalse(x.plans.batch["primary"])
        self.assertEqual(-1000,x.health.checked)

    def test_plan_cannot_use_the_last_approved_request_or_the_spending_reserve(self):
        x=self.app
        use=x.router.usage
        at=int(time.time())
        for policy in [dict(setup.REMOTE,calls=1),dict(setup.REMOTE,budget=.01)]:
            with self.assertRaises(meter.WatchLimit):
                use.reserve(policy,"outlook",15000,8192,at)
        self.assertFalse(use.view(at)["by_job"])
