"""App-side session release and independent local inference. No live services."""
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from engine import providers, qwen, contextpack
from engine.app import App
from engine.journal import Memory

class Streams(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()

    def test_nap_and_recall(self):
        m=Memory(self.root,"A")
        self.addCleanup(m.close)
        with patch("engine.journal.now",return_value=1000):
            i=m.add("owner","hỏi về tín hiệu thanh khoản",minutes=5)
            m.add("ai","Phản hồi về thanh khoản",minutes=5)
            m.add("owner","riêng H1",minutes=60)
        m.pack(minutes=5)
        self.assertFalse(m.rest(1299))
        self.assertTrue(m.rest(1300))
        self.assertFalse(m.cache)
        self.assertFalse(m.rest(1400))
        self.assertEqual(len(m.find()),3)
        self.assertEqual(m.pack("xin chào",minutes=5).text,"")
        self.assertNotIn("thanh khoản",m.pack("thanh khoản",minutes=5).text)
        self.assertEqual(m.pack("đọc lại tin nhắn trước","deepseek",5).text,"")
        p=m.pack("Hãy đọc lại các tin nhắn trước đó",minutes=5)
        self.assertIn("thanh khoản",p.text)
        self.assertNotIn("riêng H1",p.text)
        self.assertTrue(p.stats["recall"])
        self.assertEqual(m.blocks(5),1)
        m.bind("B")
        self.assertEqual(m.blocks(5),0)
        self.assertEqual(m.pack("đọc lại",minutes=5).text,"")
        m.bind("A")
        m.edit(i,"sửa chính xác")
        self.assertNotIn("hỏi về tín hiệu",m.pack("đọc lại tin nhắn",minutes=5).text)
        m.forget(i)
        self.assertNotIn("sửa chính xác",m.pack("đọc lại",minutes=5).text)
        self.assertNotIn("sửa chính xác",str(m.db.execute("SELECT summary FROM chat_blocks").fetchall()))

    def test_session_boundary_survives_restart(self):
        m=Memory(self.root,"A")
        with patch("engine.journal.now",return_value=1000):
            m.add("owner","lần trước")
        m.close()
        m=Memory(self.root,"A")
        self.addCleanup(m.close)
        self.assertTrue(m.rest(1400))
        m.add("owner","lần mới")
        self.assertNotIn("lần trước",m.pack().text)
        self.assertIn("lần mới",m.pack().text)
        self.assertIn("lần trước",m.pack("đọc lại lần trước").text)
        m.add("note","kiến thức",kind="lesson")
        self.assertNotIn("lần mới",m.pack("đọc lại",notes_only=True).text)
        self.assertFalse(m.pack("đọc lại",provider="chatgpt").text)

    def test_ui_does_not_refill_idle_pack(self):
        x=App(self.root/"state",self.root/"bridge",offline=True)
        self.addCleanup(x.close)
        with patch("engine.journal.now",return_value=int(time.time())-302):
            x.memory.add("owner","hỏi lại sau")
        x.last_pack={"after":1}
        x.tick()
        for _ in range(2):
            state=x.state()
            self.assertTrue(state["chat_resting"])
            self.assertFalse(state["messages"])
            self.assertFalse(state["summary"])
            self.assertFalse(state["last_context"])
        x.command({"op":"search","history":True})
        self.assertEqual(x.state()["messages"][0]["text"],"hỏi lại sau")
        x.command({"op":"search","history":False})
        self.assertFalse(x.state()["messages"])
        self.assertFalse(x.memory.cache)

    def test_local_chat_research_and_watch_can_overlap(self):
        x=App(self.root/"state",self.root/"bridge",offline=True)
        self.addCleanup(x.close)
        joined=threading.Barrier(3,timeout=3)
        def stub(query,*args):
            self.assertEqual(providers.active()[1],query)
            joined.wait()
            return query,{}
        with patch("engine.qwen._on_mac",side_effect=stub):
            for job in ("chat","explore","watch"):
                x.submit(job,qwen.respond,job)
            try:
                for job in ("chat","explore","watch"):
                    self.assertEqual(x.pending[job].result(timeout=4)[0],job)
            finally:
                x.pending.clear()
        self.assertIsNone(providers.active())

    def test_archive_is_not_a_control_or_a_cloud_prompt(self):
        x=App(self.root/"state",self.root/"bridge",offline=True)
        self.addCleanup(x.close)
        x.frames.selected=5
        with patch("engine.journal.now",return_value=int(time.time())-600):
            x.memory.add("owner","Dừng khẩn cấp",minutes=5)
        x._rest_chat()
        x.model=dict(ready=True,version="fixture")
        with patch("engine.qwen.answer",return_value="Nội dung tóm tắt.") as answer:
            x.message("Đọc lại tin nhắn trước của tôi")
            x.pending["chat"].result(2)
            x._finished()
            self.assertIn("Dừng khẩn cấp",answer.call_args.args[1].text)
        self.assertFalse(x.d["locks"])
        self.assertFalse(x.memory.pack("đọc lại",provider="deepseek",minutes=5).text)
        self.assertFalse(x.memory.pack("không cần đọc lại",minutes=5).stats["recall"])

    def test_recall_bound_and_session_lifecycle(self):
        m=Memory(self.root,"A")
        self.addCleanup(m.close)
        for n in range(2):
            with patch("engine.journal.now",return_value=n*600):
                for i in range(40):
                    m.add("owner",("lũy kế " if i==8 else "kiểm tra ")+str(i)+" "+"vàng "*500,minutes=1)
            self.assertTrue(m.rest(n*600+300))
        self.assertEqual(m.blocks(1),2)
        self.assertEqual(len(m.find(count=200)),80)
        p=m.pack("Đọc lại về lũy kế",minutes=1)
        self.assertIn("lũy kế",p.text)
        self.assertLessEqual(len(p.text),2450)
        self.assertLessEqual(len(p.text.encode()),4900)
        self.assertFalse(m.cache)

    def test_isolated_failure_and_generation(self):
        r=providers.Router(self.root)
        c=r.for_job("chat")
        c.retry_due=time.monotonic()+60
        self.assertFalse(r.recovery())
        self.assertFalse(r.for_job("study").recovery())
        self.assertNotEqual(r.for_job("watch"),r.for_job("outcome"))
        self.assertNotEqual(r.for_job("bot"),r.for_job("chat"))
        self.assertIs(c.usage,r.usage)
        old=c.generation
        r.invalidate()
        with self.assertRaises(providers.ServiceError):
            c.run_guarded("chat",dict(generation=old),c.check)
        r.select(providers.config("deepseek","deepseek-v4-pro",10,1),"c"*32)
        self.assertIs(r.for_job("chat"),r.for_job("watch"))
        self.assertTrue(r.external)
        r.shutdown()

    def test_quote_not_equity(self):
        snapshot=dict(tài_khoản_Demo_USD=dict(equity=9925.45),
                      báo_giá_XAUUSD=dict(bid=2500.25,ask=2500.35,utc=int(time.time())))
        with patch("engine.qwen.respond",side_effect=AssertionError("unexpected inference")):
            answer=qwen.answer("Giá vàng sao lại như vậy?", "",snapshot)
            self.assertIn("2500.25",answer)
            self.assertIn("2500.35",answer)
            self.assertNotIn("9925",answer)
            snapshot["báo_giá_XAUUSD"]["utc"]-=60
            self.assertNotIn("2500",qwen.answer("Giá vàng bao nhiêu?","",snapshot))
