import json
import unittest
import threading
import tempfile
import time
from pathlib import Path
from engine.app import App
from engine.chat import interpret
from engine.safety import Denied
from engine.research import resource_plan,work
from engine.reports import report,bounds
from engine.safeio import canonical
from test_terminal import status,deals
from sample import frame,account,bars,series,ACCOUNT


class Integration(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d=Path(self.tmp.name).resolve()
        self.e=self.d/"bridge"
        self.e.mkdir()
        self.home=self.d/"state"
        self.a=App(self.home,self.e,offline=True)
        self.addCleanup(lambda:self.a.close())
        self.t=int(time.time())

    def setup_feed(self):
        account(self.e,self.t)
        bars(self.e,1400,self.t)
        status(self.e,ts=self.t,enabled=0)
        deals(self.e,"-",[],ts=self.t)
        t=self.t*1000
        frame(self.e,"ticks",["ticks","21.1",ACCOUNT,"XAUUSD","recorded",t-2,t],[[t,0,2499.8,2500,6]])
        self.a.tick()

    def test_connected_and_no_send(self):
        self.setup_feed()
        state=self.a.state()
        self.assertEqual(state["info"]["bars"],1400)
        self.assertEqual(state["info"]["ticks"],1)
        self.assertEqual(state["account"]["alias"],ACCOUNT[:8].upper())
        self.assertFalse(state["safety"]["active"])
        self.assertNotIn(ACCOUNT,canonical(state))
        with self.assertRaises(Denied):
            self.a.request("activate",dict(reviewed=True,position=10,total=10,daily=50))
        self.assertFalse((self.e/"permit.tsv").exists())
        self.assertFalse((self.e/"intent.tsv").exists())

    def test_15_conversation_and_confirmations(self):
        self.setup_feed()
        self.assertEqual(interpret("Nếu đóng bây giờ thì sao?")[0],"question")
        self.assertEqual(interpret("Đóng toàn bộ vị thế của AI.")[0],"close")
        self.assertEqual(interpret("“Đóng toàn bộ vị thế của AI”")[0],"question")
        self.assertEqual(interpret("Không dừng khẩn cấp")[0],"question")
        self.a.command({"op":"message","text":"Nếu đóng bây giờ thì sao?"})
        self.assertFalse(self.a.d["locks"])
        p=self.a.command({"op":"message","text":"Tạm dừng giao dịch"})["confirm"]
        self.assertFalse(self.a.d["paused"])
        self.a.command({"op":"confirm","nonce":p["nonce"]})
        self.assertTrue(self.a.d["paused"])
        with self.assertRaises(Denied):
            self.a.command({"op":"confirm","nonce":p["nonce"]})
        self.a.command({"op":"message","text":"Nghiên cứu dài hạn về vàng"})
        self.assertEqual(self.a.state()["tasks"][0]["owner"],1)
        self.a.command({"op":"search","text":"DAI HAN"})
        self.assertEqual(len(self.a.state()["messages"]),1)
        self.assertFalse((self.e/"halt.tsv").exists())

    def test_owner_commands(self):
        for text,action in (("Bạn hãy tắt vào lệnh Demo giúp tôi","pause"),
                            ("Bật lại Vào lệnh DEMO","demo_on"),
                            ("Siết SL lệnh đang mở 3620,25 và TP 3630","protect"),
                            ("Bật vào lệnh Demo M5","frames"),
                            ("Tắt tự điều chỉnh TP/SL M15","settings"),
                            ("Nâng RR lên 2,5 cho M5","settings"),
                            ("Đặt TP 3R và SL 1,5 ATR M1","settings"),
                            ("Bật theo dõi tick","watch_on")):
            self.assertEqual(interpret(text)[0],action,text)
        for text in ("Đừng bật vào lệnh Demo", "Có nên đặt RR 2?", "Nếu tắt Demo",
                     "Tắt Demo rồi bật Demo","“Tắt vào lệnh”","Tắt Demo\nbật Demo",
                     "Tăng RR thêm 2", "Đặt SL 2500", "Đặt RR 2 cho M10"):
            self.assertIn(interpret(text)[0],("question","clarify"),text)

    def test_draft_never_becomes_action(self):
        from engine import chat
        from unittest.mock import patch
        self.setup_feed()
        with patch("engine.qwen.respond",return_value=('{"command":"Tắt Demo"}',{})):
            result=chat.draft("dừng mở mới")
        self.assertEqual(result,chat.DRAFT+"Tắt Demo")
        self.assertIsNone(self.a.confirm.pending)
        self.assertFalse(self.a.d["paused"])
        for raw in ('{"command":"Đóng lệnh TRACE"}','{"command":"Giao việc mới"}','not-json'):
            with patch("engine.qwen.respond",return_value=(raw,{})):
                self.assertNotIn(chat.DRAFT,chat.draft("..."))

    def test_chat_settings_only_after_review(self):
        self.setup_feed()
        x=self.a
        q=x.message("Nâng RR lên 2,5 cho M5")["confirm"]
        self.assertIsNone(x.frames.profiles[5]["rr"])
        x.command({"op":"cancel"})
        with self.assertRaises(Denied):x.apply(q["nonce"])
        q=x.message("Đặt TP 3R và SL 1,5 ATR M5")["confirm"]
        x.apply(q["nonce"])
        self.assertEqual(x.frames.profiles[5]["rr"],3)
        self.assertEqual(x.frames.profiles[5]["stop"],1.5)
        self.assertIsNone(x.frames.profiles[1]["rr"])
        with self.assertRaises(Denied):x.apply(q["nonce"])
        with self.assertRaises(Denied):x.message("Đặt RR 21 M5")
        self.assertFalse((self.e/"intent.tsv").exists())

    def test_13_stop_no_model_required(self):
        self.a.tick()
        self.a.submit("chat",lambda:(time.sleep(.35),"x"))
        start=time.monotonic()
        self.a.command({"op":"emergency"})
        self.assertLess(time.monotonic()-start,.2)
        self.assertIn("emergency",self.a.d["locks"])
        self.a.close()
        self.a=App(self.home,self.e,offline=True)
        self.assertIn("emergency",self.a.d["locks"])
        p=self.a.command({"op":"request","action":"reset_stop"})["confirm"]
        self.a.command({"op":"confirm","nonce":p["nonce"]})
        self.assertFalse(self.a.d["enabled"])
        self.assertFalse(self.a.d["locks"])

    def test_research_pipeline(self):
        self.setup_feed()
        task=self.a.owner_task("Xem xét sức mạnh sau biến động.")
        self.a.active=self.a.j.next_task()
        self.assertEqual(self.a.active["id"],task)
        self.a.active_src=self.a.src
        def model(topic,stats,mem,news):
            self.assertEqual(stats["count"],770)
            return dict(title="Sức mạnh",hypothesis="Xem xét động lượng",formula="delta(close,3)/atr",
                experiment="return bars.map((b,i)=>i<3?0:(b[4]-bars[i-3][4])/b[9]);",next="biên độ")
        result=work(self.a.market.slice(self.a.account),self.a.account,"Ý tưởng","",[],self.a.j.path,
                    None,True,threading.Event(),lambda *_:None,proposer=model)
        self.a.finish_study(result)
        self.a.tick()
        s=self.a.state()
        self.assertEqual(len(s["trials"]),1)
        self.assertEqual(s["tasks"][0]["state"],"done")
        self.assertIsNone(s["offer"])
        detail=self.a.command({"op":"evidence","ref":s["trials"][0]["id"]})["evidence"]
        self.assertTrue(detail["experiment"]["lab"]["equivalent"])
        self.assertEqual(len(detail["report"]["comparisons"]),7)
        self.assertFalse(detail["report"]["eligible_history"])
        self.assertFalse(detail["experiment"]["lab"]["deployable"])
        self.assertIsNone(s["report"]["demo"]["net"])
        self.assertEqual(s["report"]["experiments"],1)
        self.assertFalse((self.e/"intent.tsv").exists())

    def test_report_and_machine(self):
        self.setup_feed()
        self.assertEqual(resource_plan({"ac":False,"battery":10})[0],"rest")
        self.assertEqual(resource_plan({"thermal":"critical"})[0],"rest")
        self.assertEqual(resource_plan({"memory":"warning"})[0],"rest")
        self.assertEqual(resource_plan({"busy":True})[0],"light")
        for kind in ["day","week","month","all"]:
            self.a.command({"op":"report","period":kind})
            r=self.a.state()["report"]
            self.assertTrue(r["start"]<=self.t<r["end"])
            self.assertEqual(set(r["books"]),{"A","B"})
            self.assertEqual(r["equity"]["peak"],10000)
        self.assertEqual(bounds("month",1704067200,0,1)[:2],(1701388800,1704067200))

    def test_quit_only_when_safe(self):
        self.a.command({"op":"quit"})
        self.assertTrue(self.a.exit_safe)

    def test_13_14_machine_and_resume_race(self):
        from concurrent.futures import Future
        x=self.a
        self.assertEqual(resource_plan({})[0],"rest")
        self.assertEqual(resource_plan(dict(ac=False,battery=12,busy=True))[0],"rest")
        task=x.owner_task("Thử khi tài nguyên sẵn sàng")
        x.active=x.j.next_task()
        x.active_src=x.src
        x.j.progress(task,"running","Chạy",30)
        f=Future()
        x.pending["study"]=f
        f.set_result(None)
        q=x.request("research_off",{})
        x.apply(q["confirm"]["nonce"])
        x._finished()
        self.assertIsNone(x.active)
        self.assertEqual(x.j.next_task()["id"],task)
        x.command(dict(op="manage",id=task,value="paused"))
        self.assertFalse(x.j.next_task())
        x.close()
        self.a=App(self.home,self.e,offline=True)
        self.assertFalse(self.a.settings["research"])
        self.assertEqual(self.a.j.tasks()[0]["state"],"paused")

    def test_15_chat_about_closing_is_read_only(self):
        from unittest.mock import patch
        account(self.e,self.t,rows=[["position",92123456,123454321,1,1,0,.01,2499.,2498.,2501.,.8,-.12,self.t-1]])
        self.a.tick()
        x=self.a
        x.model.update(ready=True)
        with patch("engine.qwen.answer",return_value="Đang xem tình huống giả định.") as answer:
            x.message("Nếu đóng bây giờ thì sao?")
            x.pending["chat"].result(timeout=1)
            x._finished()
            facts=answer.call_args.args[2]
        self.assertEqual(facts["vị_thế_AI"][0]["lãi_lỗ_thả_nổi"],.8)
        self.assertEqual(facts["vị_thế_AI"][0]["swap"],-.12)
        for private in (ACCOUNT,"92123456","123454321","Exness-MT5Trial1"):
            self.assertNotIn(private,canonical(facts))
        self.assertNotIn("giả định",__import__("engine.research",fromlist=["research_memory"]).research_memory(x.j,x.src))
        self.assertFalse(x.confirm.pending)
        self.assertFalse((self.e/"halt.tsv").exists())

    def test_15_forgotten_in_flight_answer_is_discarded(self):
        from concurrent.futures import Future
        x=self.a
        ident=x.memory.add("owner","Câu hỏi cần quên")
        x.chat_epoch=x.memory_epoch
        f=Future()
        x.pending["chat"]=f
        q=x.request("forget",dict(id=ident))
        x.apply(q["confirm"]["nonce"])
        f.set_result((x.chat_epoch,"Phản hồi cho câu hỏi cần quên."))
        x._finished()
        self.assertFalse(x.memory.find("cần quên"))
        self.assertFalse(x.memory.brief())

    def test_terminal_switch_suspends_old_work_and_drops_approval(self):
        x=self.a
        task=x.owner_task("Giao trước lúc kết nối")
        self.setup_feed()
        old=x.src
        x.active=x.j.next_task()
        self.assertEqual(x.active["id"],task)
        x.active_src=old
        x.j.progress(task,"running","Đang kiểm tra",50)
        x.j.event("warning","Chỉ tài khoản cũ")
        nonce=x.request("pause",{})["confirm"]["nonce"]
        x.task_page=x.event_page=2
        x.event_filter="risk"
        account(self.e,self.t,account="ae"*16)
        x.tick()
        s=x.state()
        self.assertEqual(s["account"]["alias"],"AE"*4)
        self.assertNotEqual(x.src,old)
        self.assertTrue(x.cancel.is_set())
        self.assertIsNone(s["current_task"])
        self.assertFalse(s["tasks"])
        self.assertNotIn("Chỉ tài khoản cũ",canonical(s["events"]))
        self.assertEqual((s["task_page"],s["event_page"],s["event_filter"]),(0,0,"all"))
        self.assertEqual((s["info"]["bars"],s["info"]["ticks"]),(0,0))
        self.assertFalse(s["safety"]["active"])
        with self.assertRaises(Denied):
            x.apply(nonce)
        with self.assertRaises(ValueError):
            x.j.progress(task,"queued","",0)
        other=x.owner_task("Chỉ cho tài khoản sau")
        account(self.e,self.t)
        x.tick()
        self.assertEqual(x.src,old)
        self.assertEqual(x.state()["tasks"][0]["state"],"review")
        self.assertNotIn(other,[t["id"] for t in x.state()["tasks"]])

    def test_unverified_ea_session_cannot_supply_deals(self):
        from unittest.mock import patch
        self.setup_feed()
        sid="de"*16
        status(self.e,session=sid,ts=self.t)
        deals(self.e,sid,[],ts=self.t)
        with patch.object(self.a.terminal,"ingest",side_effect=AssertionError("Unexpected access")):
            self.a.tick()
        self.assertFalse(self.a.guard["history"])
        self.assertIn("chưa được xác nhận",self.a.guard_status)
        self.assertFalse(self.a.state()["safety"]["enabled"])

    def test_activity_history_filter_before_paginating(self):
        x=self.a
        self.setup_feed()
        running=x.j.task("Đang chạy",False)
        x.j.progress(running,"running","Đã có tiến độ",90)
        x.j.event("warning","Sự kiện cũ")
        for i in range(52):
            x.j.task("Nhiệm vụ "+str(i))
            x.j.event("task","Sự kiện "+str(i))
        s=x.state()
        self.assertTrue(s["more_tasks"] and s["more_events"])
        self.assertEqual(len(s["tasks"]),6)
        self.assertEqual(s["tasks"][0]["id"],running)
        x.command(dict(op="page",section="tasks",number=1))
        x.command(dict(op="page",section="events",number=1))
        s2=x.state()
        self.assertEqual(s2["current_task"]["id"],running)
        self.assertFalse({t["id"] for t in s["tasks"]}&{t["id"] for t in s2["tasks"]})
        self.assertIn("Sự kiện cũ",canonical(s2["events"]))
        x.command(dict(op="page",section="events",category="risk",number=1))
        s3=x.state()
        self.assertEqual(s3["event_page"],0)
        self.assertEqual([item["title"] for item in s3["events"]],["Sự kiện cũ"])
        with self.assertRaises(Denied):
            x.command(dict(op="page",section="events",category="invalid"))
        x.owner_task("Ưu tiên ngay")
        self.assertEqual(x.state()["task_page"],0)

    def test_draft_before_mt5_is_bounded_and_cannot_leak_news_backwards(self):
        from unittest.mock import patch
        from engine import library,research
        x=self.a
        x.offline=False
        x.command(dict(op="host",ac=True,battery=100))
        x.model.update(ready=True)
        x.timers.update(ollama=time.monotonic(),feed=time.monotonic())
        x.observe()
        library.save_articles(x.j,[dict(publisher="Fed",url="https://www.federalreserve.gov/item",
           published=self.t-60,known=self.t,title="Meeting",description="",usable=True,read_only=True)])
        with patch("engine.qwen.propose",return_value=dict(title="Một ý tưởng",hypothesis="Chưa chạy",formula="close-open")) as ask:
            x._tasks()
            self.assertIn("idea",x.pending)
            x.pending["idea"].result(timeout=1)
            x._finished()
            self.assertEqual(ask.call_args.args[3],["Meeting"])
            s=x.state()
            self.assertEqual(s["tasks"][0]["state"],"waiting")
            self.assertFalse(s["tasks"][0]["owner"])
            ref=s["tasks"][0]["ref"]
            self.assertEqual(x.j.archive.load(ref)["earliest_training"],self.t)
            x.timers.pop("draft",None)
            x._tasks()
            self.assertEqual(ask.call_count,1)
            self.assertFalse(x.pending)
            account(self.e,self.t)
            bars(self.e,1200,self.t)
            x.observe()
            x._tasks()
            self.assertEqual(x.j.tasks()[0]["reason"],research.DRAFT_WAIT)
            self.assertFalse(x.j.trials(x.src))
            self.assertFalse(x.active)
            self.assertFalse(x.pending)
        for name in ("intent","permit","run","manage","halt"):
            self.assertFalse((self.e/(name+".tsv")).exists())

    def test_no_auto_draft_on_low_battery_or_wrong_account(self):
        x=self.a
        x.offline=False
        x.timers.update(ollama=time.monotonic(),feed=time.monotonic())
        x.model.update(ready=True)
        x.machine=dict(ac=False,battery=6)
        x._tasks()
        self.assertFalse(x.pending)
        x.machine=dict(ac=True,battery=95)
        frame(self.e,"status",["status","21.1",self.t,"wrong_account"])
        x.observe()
        x._tasks()
        self.assertFalse(x.pending)
        self.assertFalse(x.j.tasks())

    def test_first_identified_source_measures_exact_pending_draft_without_requery(self):
        from unittest.mock import patch
        from engine import hypothesis
        x=self.a
        x.offline=False
        x.settings.update(web=False,research=True)
        x.machine=dict(ac=True,battery=93)
        x.model.update(ready=True,version="new")
        x.timers.update(ollama=time.monotonic())
        x.observe()
        seed=dict(title="Mẫu phác thảo",hypothesis="Xem động lượng từng nến",formula="close-open",
                  experiment="return bars.map(b=>b[4]-b[1]);",check=dict(metric="hit_rate",bars=2,margin=5),
                  metrics={"version":"historical"},next="Xem độ co hẹp")
        with patch("engine.qwen.propose",return_value=seed.copy()) as initial:
            x._tasks()
            x.pending["idea"].result(timeout=2)
            x._finished()
            task=x.state()["tasks"][0]
            self.assertEqual(task["state"],"waiting")
            self.assertTrue(task["ref"])
            self.assertEqual(initial.call_count,1)
        x.health.checked=-1e12
        account(self.e,self.t)
        bars(self.e,1400,self.t)
        x.observe()
        with patch("engine.qwen.respond",side_effect=AssertionError("No second inference")) as live:
            x._tasks()
            self.assertIn("study",x.pending)
            x.pending["study"].result(timeout=5)
            x._finished()
            live.assert_not_called()
        row=x.j.trials(x.src)[0]
        saved=x.j.archive.load(row["id"])
        self.assertEqual(saved["experiment"]["seed"],task["ref"])
        self.assertEqual(saved["report"]["checks"][0]["check"],seed["check"])
        self.assertTrue(saved["experiment"]["lab"]["equivalent"])
        self.assertTrue(saved["report"]["independent"])
        self.assertEqual(x.health.checked,-1e12)
        self.assertEqual(saved["report"]["measurements"][0]["minimum"],.55)
        self.assertIn("hit_rate",row["forecasts"][0])
        self.assertEqual(x.j.tasks()[0]["state"],"done")
        self.assertEqual(hypothesis.bind(seed)["formula"],saved["report"]["checks"][0]["formula"])
        self.assertFalse(any((self.e/(k+".tsv")).exists() for k in ("intent","permit","run","halt","manage")))

    def test_frame_profile_persists_without_grant_and_is_per_account(self):
        x=self.a
        self.setup_feed()
        initial=x.market_epoch
        p=dict(x.profile,minutes=5,rr=2,stop=2,limits=dict(position=10,total=20,daily=50))
        q=x.request("profile",p)
        self.assertEqual(x.profile["minutes"],1)
        x.apply(q["confirm"]["nonce"])
        self.assertEqual(x.profile,p)
        self.assertEqual(x.account["profile"],p)
        self.assertEqual(x.state()["test_window"]["frame"],"M5")
        self.assertTrue(275<=x.state()["test_window"]["available"]<=280)
        self.assertFalse(x.d["enabled"])
        self.assertEqual(x.j.get("profile:"+x.src),p)
        with self.assertRaises(Denied):
            x.command(dict(op="request",market_epoch=initial,action="profile",params=p))
        x._new_source(dict(x.account,source="other"))
        self.assertEqual(x.profile["minutes"],1)
        self.assertIsNone(x.profile["limits"])
        self.assertFalse((self.e/"intent.tsv").exists())

    def test_progress_explains_an_older_open_pair_until_settled(self):
        self.setup_feed()
        x=self.a
        x.settings["research"]=True
        x.model["ready"]=True
        x.shadow=dict(id="next",preview=self.t,n=0)
        item=dict(status="open",A={"closed":None},B={"closed":self.t*1000},offset=3600,
                  deadline=(self.t+3600+180)*1000)
        with x.j.db:
            x.j.db.execute("INSERT INTO signals VALUES(?,?,?,?,?,?,?)",
                ("old",x.src,self.t-60,"previous","pair","open",canonical(item)))
        status=x._progress()[1]
        self.assertEqual(status["n"],0)
        self.assertIn("trước",status["reason"])
        self.assertIn("sổ A",status["reason"])
        self.assertEqual(status["deadline"],self.t+180)
        with x.j.db:
            x.j.db.execute("UPDATE signals SET status='closed' WHERE id='old'")
        status=x._progress()[1]
        self.assertNotIn("deadline",status)
        self.assertIn("nến M1",status["reason"])

    def test_test_window_counts_only_new_candles_of_this_source(self):
        x=self.a
        self.setup_feed()
        initial=x.state()["test_window"]
        self.assertTrue(initial["ready"])
        sec=self.t//60*60
        self.assertTrue(x.j.reserve("other",sec-4800,sec,"other"))
        self.assertTrue(x.state()["test_window"]["ready"])
        self.assertTrue(x.j.reserve(x.src,sec-6000,sec-60,"old"))
        self.assertFalse(x.state()["test_window"]["ready"])
        self.assertEqual(x.state()["test_window"]["available"],0)
        x.j.put("last_training:"+x.src,sec-60000)
        a=x.account
        for start in [sec-60*6800,sec-60*4200]:
            with x.market.db:
                rows=[tuple(r) for r in series(2600,start=start)]
                x.market._insert(x.src,"bars",rows,self.t)
        x.info=x.market.info(a)
        progress=x.state()["test_window"]
        self.assertEqual(progress["needed"],1368)
        self.assertEqual(progress["available"],0)
        # Missing overnight bars do not count, neither do duplicates.
        with x.market.db:
            rows=[tuple(r) for r in series(1368,start=sec+9000)]
            x.market._insert(x.src,"bars",rows[:-1],self.t)
            x.market._insert(x.src,"bars",rows[-10:-1],self.t)
        x.info=x.market.info(a)
        progress=x.state()["test_window"]
        self.assertEqual((progress["ready"],progress["available"],progress["remaining"]),(False,1367,1))
        self.assertEqual(x._chat_context()["kiểm_tra_độc_lập"],progress)
        with x.market.db:
            x.market._insert(x.src,"bars",rows[-1:],self.t)
        x.info=x.market.info(a)
        self.assertTrue(x.state()["test_window"]["ready"])
        x.info["conflicts"]=1
        self.assertFalse(x.state()["test_window"]["ready"])

    def test_first_auto_study_allows_brief_fee_and_history_sync(self):
        from unittest.mock import patch
        self.setup_feed()
        x=self.a
        x.offline=False
        x.settings.update(web=False)
        x.model.update(ready=True)
        x.machine=dict(ac=True,battery=98)
        x.timers["ollama"]=time.monotonic()
        with patch.object(x,"submit") as job:
            x._tasks()
            self.assertFalse(job.called)
            self.assertFalse(x.j.tasks())
            self.assertIn("phí",x.now_status)
            x.observed={"roundtrip_per_lot":3,"receipts":1}
            x._tasks()
            self.assertEqual(job.call_args.args[0],"study")
            self.assertEqual(job.call_args.args[8],x.observed)

    def test_first_auto_study_never_waits_indefinitely_for_receipts(self):
        from unittest.mock import patch
        self.setup_feed()
        x=self.a
        x.offline=False
        x.settings.update(web=False)
        x.model.update(ready=True)
        x.machine=dict(ac=True,battery=98)
        x.timers.update(ollama=time.monotonic(),first_history=time.monotonic()-20)
        with patch.object(x,"submit") as job:
            x._tasks()
            self.assertEqual(job.call_args.args[0],"study")
            self.assertIsNone(job.call_args.args[8])

    def test_10_unavailable_model_preserves_holdout_and_owner_task(self):
        from unittest.mock import patch
        from engine import qwen
        self.setup_feed()
        x=self.a
        x.offline=False
        x.settings.update(web=False)
        x.machine=dict(ac=True,battery=90)
        x.timers["ollama"]=time.monotonic()
        owner=x.owner_task("Tìm một cách mới trên mẫu học")
        x.model.update(ready=False)
        x._tasks()
        self.assertFalse(x.pending)
        self.assertEqual(x.j.next_task()["id"],owner)
        x.model.update(ready=True)
        with patch("engine.qwen.experiment",side_effect=qwen.ModelUnavailable("Qwen bận.")) as ask:
            for attempt in range(3):
                x._tasks()
                self.assertIn("study",x.pending)
                with self.assertRaises(qwen.ModelUnavailable):
                    x.pending["study"].result(timeout=3)
                x._finished()
                self.assertEqual(x.j.tasks()[0]["state"],"waiting" if attempt<2 else "review")
                self.assertFalse(x.j.trials(x.src))
                self.assertFalse(x.j.db.execute("SELECT 1 FROM windows").fetchone())
                if attempt<2:
                    x._tasks()
                    self.assertFalse(x.pending)
                    with x.j.db:
                        x.j.db.execute("UPDATE tasks SET updated=updated-181 WHERE id=?",(owner,))
            self.assertEqual(ask.call_count,3)
        x.command(dict(op="manage",id=owner,value="queued"))
        self.assertEqual(x.j.next_task()["id"],owner)
        self.assertFalse(x.d["enabled"])

    def test_10_unusable_proposal_does_not_spend_a_test_on_only_controls(self):
        self.setup_feed()
        x=self.a
        i=x.owner_task("Đo dao động sau tin")
        x.active=x.j.next_task()
        x.active_src=x.src
        result=work(x.market.slice(x.account),x.account,"Lỗi","",[],x.j.path,None,True,
                    threading.Event(),lambda *_:None,proposer=lambda *_:dict(title="Chưa đạt",
                    hypothesis="Thử",formula="0",experiment="return bars.map(()=>0);",next="Thử cách khác"))
        x.finish_study(result)
        self.assertEqual(x.j.tasks()[0]["state"],"review")
        self.assertFalse(x.j.trials(x.src))
        self.assertFalse(x.j.db.execute("SELECT 1 FROM windows").fetchone())
        stored=x.j.archive.load(x.j.task_ref(i))
        self.assertFalse(stored["formula_valid"])
        self.assertFalse(stored["exploration"]["deployable"])
        self.assertEqual(len(stored["attempts"]),2)
        context=x._chat_context()
        self.assertEqual(context["chỉ_trên_mẫu_học"][0]["ý_tưởng"],"Chưa đạt")
        self.assertEqual(context["nhiệm_vụ"][0]["tên"],"Đo dao động sau tin")
        self.assertNotIn("return bars",json.dumps(context))
        self.assertFalse((self.e/"intent.tsv").exists())

    def test_read_only_loss_recovery_journaled_once_across_restart(self):
        from unittest.mock import patch
        self.setup_feed()
        frame(self.e,"status",["status","21.1",self.t,"offline"])
        self.a.observe()
        self.a.observe()
        gap=self.a.state()["reader_gap"]
        self.assertEqual(gap["reason"],"MT5 mất kết nối.")
        self.assertNotIn("end",gap)
        self.a.close()
        self.a=App(self.home,self.e,offline=True)
        end=gap["start"]+19
        account(self.e,end)
        with patch("engine.app.now",return_value=end):
            self.a.observe()
            self.a.observe()
        state=self.a.state()
        self.assertEqual(state["reader_gap"]["seconds"],19)
        self.assertFalse(state["reader_gap"]["switched"])
        titles=[e["title"] for e in state["events"]]
        self.assertEqual(titles.count("Gián đoạn đọc MT5."),1)
        self.assertEqual(titles.count("Đã nhận lại dữ liệu MT5."),1)
        self.assertFalse(state["safety"]["gap"])
        self.assertFalse(state["safety"]["active"])

    def test_read_only_switch_during_loss_never_claims_recovery_or_applies_stale_task(self):
        self.setup_feed()
        x=self.a
        prior=x.state()["market_epoch"]
        old=x.src
        frame(self.e,"status",["status","21.1",self.t,"offline"])
        x.observe()
        x.timers.update(spec=31,period=31,explore=31,schedule=31,ollama=31)
        account(self.e,self.t,account="11"*16)
        x.observe()
        self.assertIsNone(x.state()["reader_gap"])
        self.assertTrue(x.j.get("last_reader_gap:"+old)["switched"])
        self.assertNotIn("spec",x.timers)
        self.assertNotIn("schedule",x.timers)
        self.assertEqual(x.timers["ollama"],31)
        with self.assertRaises(Denied):
            x.command(dict(op="task",text="Công việc của tài khoản cũ",market_epoch=prior))
        self.assertIsNone(x.j.next_task())
        account(self.e,self.t)
        x.observe()
        self.assertTrue(x.state()["reader_gap"]["switched"])
        self.assertNotIn("Đã nhận lại dữ liệu MT5.",canonical(x.j.events()))

    def test_failed_check_has_private_diagnostic_and_recovers_without_silencing_lock(self):
        from engine.safeio import read_bytes
        self.setup_feed()
        x=self.a
        try:
            read_bytes(self.e/"account.tsv",1)
        except ValueError as exc:
            x.fail(exc)
        event=x.j.events()[0]
        self.assertIn("safeio.read_bytes",event["body"]["where"])
        self.assertNotIn(str(self.e),canonical(event))
        self.assertNotIn(ACCOUNT,canonical(event))
        self.assertNotIn("dung lượng",canonical(event))
        self.assertTrue(x.read_error)
        x.tick()
        self.assertIsNone(x.failed_check)
        self.assertIsNone(x.alert)
        self.assertIn("vẫn chỉ đọc",x.j.events()[0]["title"])
        x.fail(ValueError("private"))
        x.notify("danger","Cảnh báo khác.")
        x.tick()
        self.assertEqual(x.alert["title"],"Cảnh báo khác.")
        self.assertFalse((self.e/"intent.tsv").exists())

    def test_exploratory_pair_never_approves_or_contacts_the_terminal(self):
        from engine import research
        from sample import aligned
        from unittest.mock import patch
        x=self.a
        x.model["ready"]=True
        start=(self.t//86400)*86400+36059
        base=start-start%60-1800*60
        def feed(i,price=2500.):
            t=start+i
            account(self.e,t,bid=price,ask=price+.03)
            n=(t-t%60-base)//60
            frame(self.e,"bars",["bars","21.1",ACCOUNT,"XAUUSD","M1",base+n*60,t],aligned(n,base))
            frame(self.e,"ticks",["ticks","21.1",ACCOUNT,"XAUUSD","recorded",t*1000,t*1000],
                  [[t*1000,0,price,price+.03,6]])
            with patch("engine.app.now",return_value=t):
                x.tick()
        feed(0)
        def proposer(*args):
            return dict(title="Sổ thử",formula="close-open",hypothesis="Nến đóng",
                        experiment="return bars.map(b=>b[4]-b[1]);")
        rows=research.split_rows(x.market.slice(x.account))[0]
        result=research.explore(rows,x.account,"Mẫu","",[],None,x.cancel,lambda *_:None,
                                proposer=proposer,archive=x.j.archive)
        ref=research.save_idea(x.j,x.src,9,result)
        x.next_scan=True
        x._portfolio()
        self.assertEqual(x.state()["preview"]["id"],ref)
        self.assertFalse(x.j.db.execute("SELECT 1 FROM signals").fetchone())
        with patch("engine.forward.scores",return_value=[.8]):
            feed(60)
        self.assertEqual(x.state()["preview"]["n"],1)
        feed(62,2515.)
        x.selected="trades"
        state=x.state()
        first=state["orders"][-1]
        self.assertEqual(first["ref"],ref)
        self.assertTrue(first["preview"])
        self.assertEqual(first["status"],"closed")
        self.assertIsNone(x.live)
        self.assertIsNone(x.offer)
        self.assertFalse(x.watching)
        self.assertFalse(state["safety"]["active"])
        self.assertFalse(x.j.trials(x.src))
        self.assertFalse(x.j.db.execute("SELECT 1 FROM windows").fetchone())
        self.assertFalse(x.j.db.execute("SELECT 1 FROM signals WHERE book!='pair'").fetchone())
        self.assertFalse(any((self.e/f).exists() for f in ("intent.tsv","permit.tsv","manage.tsv","run.tsv")))
        x.settings["research"]=False
        x._portfolio()
        self.assertIsNone(x.state()["preview"])
