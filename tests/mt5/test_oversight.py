import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from engine import oversight as watch, providers, meter, qwen, safety

REMOTE=providers.config("deepseek","deepseek-v4-pro",50,2)
LOCAL=providers.config("ollama",providers.LOCAL)
RULE=dict(mode="tick",calls=3,usd=.50,exit=True,adapt=False)
STAMP=1800000000


class Permissions(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name).resolve()
        self.usage=meter.Meter(self.root)

    def test_off_until_native_approval_and_finite_limits(self):
        self.assertEqual(watch.normalize(None,REMOTE),watch.OFF)
        self.assertEqual(watch.normalize(RULE,REMOTE),RULE)
        for p in (dict(mode="bad"),dict(mode="off"),dict(calls=True),dict(calls=0),dict(calls=51),
                  dict(usd=2.01),dict(usd=float("nan")),dict(exit=1),dict(assistant=True)):
            with self.assertRaises(safety.Denied):
                watch.normalize(dict(RULE,**p),REMOTE)
        self.assertEqual(watch.normalize(dict(RULE,usd=0),LOCAL)["mode"],"tick")

    def test_watch_pending_unknown_and_resets_cannot_release_caps(self):
        reserve=lambda t:self.usage.reserve(REMOTE,"watch",400,1024,t,watch=RULE)
        a=reserve(STAMP)
        self.usage.finish(a)
        b=reserve(STAMP+1)
        self.usage.finish(b,3,2,0)
        self.usage.reset()
        c=reserve(STAMP+2)
        with self.assertRaises(meter.WatchLimit):
            reserve(STAMP+3)
        info=self.usage.watch(REMOTE,STAMP+3)
        self.assertEqual(info["hour"],3)
        self.assertGreater(info["day_usd"],0)
        self.usage.finish(c,unsent=True)
        reserve(STAMP+4)
        reserve(STAMP+3601)
        self.usage.reserve(REMOTE,"entry",300,2048,STAMP+3602)
        with self.assertRaises(meter.WatchLimit):
            self.usage.reserve(REMOTE,"watch",100000,1024,STAMP+7200,watch=dict(RULE,usd=.01))

    def test_watch_budget_isolated_from_primary_health_and_cannot_be_bypassed(self):
        rt=providers.Router(self.root,usage=self.usage)
        rt.select(REMOTE,"a"*32)
        rt.tested=True
        for scope in ({},{"watch":dict(RULE,usd=.01)}):
            with self.assertRaises(providers.WatchDeferred):
                rt.run_guarded("watch",scope,qwen.respond,"X"*11000)
            self.assertTrue(rt.status()["ready"])
            self.assertTrue(rt.tested)
            self.assertFalse(rt.next_job())

    def test_input_to_model_contains_no_commands_or_absolute_prices(self):
        facts=dict(side=1,minutes=5,move_r=-.39,remaining_sl_r=.61,remaining_tp_r=1.72,reversal=True)
        with patch("engine.qwen.respond",return_value=('{"verdict":"invalidated","note":"Đã đảo chiều rõ ràng."}',
                       dict(version="v",tokens=8))) as respond:
            self.assertEqual(watch.analyze(facts)["verdict"],"invalidated")
            self.assertIn("move_r",respond.call_args[0][0])
        for text in ('{"verdict":"buy","note":"Không biết"}','{"verdict":"invalidated","note":"ok"}',
                     '{"verdict":"hold","note":"Chờ thêm dữ liệu.","lot":1}'):
            with patch("engine.qwen.respond",return_value=(text,dict(version="v"))):
                with self.assertRaises(qwen.ModelUnavailable):
                    watch.analyze(facts)

import json
import test_demo_frames as fixture
from engine import demo_frames
from engine.terminal import update_decision


class MonitoredTrade(unittest.TestCase):
    setUpClass=classmethod(fixture.FrameLearning.setUpClass.__func__)
    feed=fixture.FrameLearning.feed
    setUp=fixture.FrameLearning.setUp

    def allow(self,**changes):
        x=self.app
        self.cfg=dict(RULE,usd=0)
        self.cfg.update(changes)
        params=dict(minutes=[1],reviewed=True,revision=x.state()["frame_demo"]["revision"],extras=self.cfg)
        q=x.request("learn_frames",params)
        self.assertEqual(q["confirm"]["detail"]["extras"],self.cfg)
        x.apply(q["confirm"]["nonce"],q["nativeApproval"])
        self.feed(x.d["session"],x.d["proof"]["version"])
        self.assertEqual(x.d["proof"]["extras"],self.cfg)
        return x

    def opened(self,**changes):
        x=self.allow(**changes)
        with patch("engine.demo_frames.scores",return_value=[9.]),patch("engine.qwen.respond",
             return_value=('{"verdict":"consistent","note":"Tín hiệu theo mẫu giả lập."}',dict(version="v1"))):
            x._portfolio()
            x.pending["entry"].result(3)
            x._finished()
            x._portfolio()
        d=json.loads(x.j.db.execute("SELECT payload FROM signals WHERE book='demo'").fetchone()[0])
        update_decision(x.j,d["id"],"filled",dict(position=91,order=71))
        x.d.update(pending=None,exposure=True)
        self.p=dict(side=0,sl=d["sl"],tp=d["tp"],ours=True,gold=True,entry=d["price"],
                    volume=d["volume"],ticket=92,id=91)
        self.dist=self.p["entry"]-self.p["sl"]
        x.guard.update(owned=[91],decision=d["id"],result="filled",order=71,position=91,flat=False,paused=0)
        self.mark(-.55)
        x.machine=dict(ac=True,thermal="nominal")
        self.bars[1]=[list(r) for r in self.bars[1]]
        self.bars[1][-1][2:5]=[self.p["entry"]+.1,self.p["entry"]-.02,self.p["entry"]]
        self.bars[1][-1][7]=43
        self.bars[1][-1][8]=self.p["entry"]+.2
        x.account.update(positions=[self.p])
        return x

    def mark(self,move):
        price=self.p["entry"]+move*self.dist
        a=self.app.account
        a.update(bid=price,ask=price+.04,tick_ms=a["tick_ms"]+50)
        self.app.reflex.snapshot=dict(fresh=True,seen=300,scored=296,cursor=[a["tick_ms"],1],
                            regime="range",momentum=-.6,drift=False,horizon=4,forecast=.4,brier=.21,baseline=.25)
        self.app.reflex.s=dict(run=300)

    def answer(self,x,verdict="invalidated"):
        with patch("engine.qwen.respond",return_value=(json.dumps(dict(verdict=verdict,
            note="Giá đã đảo chiều trong bài thử.")),dict(version="v1"))) as bot:
            x._manage(x.account,x.guard)
            self.assertIn("watch",x.pending,x.watch.message)
            x.pending["watch"].result(3)
            x._finished()
            self.assertNotIn(x.account["account"],bot.call_args[0][0])
            self.assertNotIn(x.d["session"],bot.call_args[0][0])
            self.assertFalse((self.folder/"manage.tsv").exists())

    def test_chat_tighten_requires_unchanged_position(self):
        x=self.opened()
        self.mark(.35)
        dest=self.folder/"manage.tsv"
        target=round(self.p["sl"]+x.account["tick_size"],6)
        cmd=f"Siết SL lệnh đang mở {target}"
        with patch.object(x,"observe"):
            q=x.message(cmd)["confirm"]
            self.assertFalse(dest.exists())
            self.p["ticket"]+=1
            with self.assertRaises(safety.Denied):x.apply(q["nonce"])
            self.p["ticket"]-=1
            with self.assertRaises(safety.Denied):x.message(f"Siết SL lệnh đang mở {round(target-1,6)}")
            self.assertFalse(dest.exists())
            q=x.message(cmd)["confirm"]
            x.apply(q["nonce"])
            self.assertIn("tighten",dest.read_text())
            with self.assertRaises(safety.Denied):x.message(cmd)
            with self.assertRaises(safety.Denied):x.apply(q["nonce"])

    def test_owner_seal_must_match(self):
        x=self.allow(adapt=True)
        self.assertTrue(demo_frames.reopen(x.j,x.account,x.d,x.frames.profiles))
        x.d["proof"]["extras"]["calls"]+=1
        self.assertFalse(demo_frames.reopen(x.j,x.account,x.d,x.frames.profiles))

    def test_early_exit_once_uses_existing_guard_path(self):
        x=self.opened()
        self.answer(x)
        x._manage(x.account,x.guard)
        path=self.folder/"manage.tsv"
        self.assertIn("reduce",path.read_text())
        path.unlink()
        x._manage(x.account,x.guard)
        self.assertFalse(path.exists())
        self.assertEqual(x.watch.view(x)["last"]["state"],"requested")

    def test_stale_reversed_market_expiry_and_changed_ticket_fail_closed(self):
        x=self.opened()
        self.answer(x)
        self.mark(.2)
        x._manage(x.account,x.guard)
        self.assertFalse((self.folder/"manage.tsv").exists())
        self.mark(-.5)
        self.answer(x)
        self.p["ticket"]+=1
        x._manage(x.account,x.guard)
        self.assertFalse((self.folder/"manage.tsv").exists())
        self.mark(-.5)
        self.answer(x)
        self.clock.return_value+=watch.TTL+1
        x._manage(x.account,x.guard)
        self.assertFalse((self.folder/"manage.tsv").exists())

    def test_kill_switch_invalidates_running_review_and_foreign_never_reviewed(self):
        x=self.opened()
        self.answer(x)
        registered=x.watch.view(x)
        x.command(dict(op="watch",enabled=False,revision=registered["revision"]))
        with self.assertRaises(safety.Denied):
            x.command(dict(op="watch",enabled=True,revision=registered["revision"]))
        x.command(dict(op="watch",enabled=True,revision=x.watch.view(x)["revision"]))
        x._manage(x.account,x.guard)
        self.assertFalse((self.folder/"manage.tsv").exists())
        self.mark(-.6)
        x.account["foreign"]=True
        x._manage(x.account,x.guard)
        self.assertNotIn("watch",x.pending)

    def test_observe_only_and_coalescing_do_not_generate_orders(self):
        x=self.opened(exit=False)
        self.answer(x)
        x._manage(x.account,x.guard)
        self.assertFalse((self.folder/"manage.tsv").exists())
        self.assertNotIn("watch",x.pending)
        self.assertEqual(x.watch.view(x)["last"]["state"],"advisory")

    def test_eyes_off_blocks_cloud_and_safety_is_independent(self):
        x=self.opened(mode="off",calls=0,exit=False)
        x._manage(x.account,x.guard)
        self.assertNotIn("watch",x.pending)
        with self.assertRaises(safety.Denied):
            x.command(dict(op="watch",enabled=True))

    def test_expired_heartbeat_and_wrong_match_never_dispatch_model(self):
        x=self.opened()
        for change in (dict(beat=self.clock.return_value-8),dict(paused=1),dict(order=66),dict(day_key=-1)):
            with self.subTest(keys=list(change)),patch.dict(x.guard,change),patch.object(x,"submit") as send:
                self.mark(-.53)
                x._manage(x.account,x.guard)
                send.assert_not_called()
