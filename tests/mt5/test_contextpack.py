"""Provider-neutral compression never grants authority over the account."""
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from engine import contextpack,qwen,providers,chat,research,frames
from engine.journal import Memory,Journal
from engine.safeio import digest


class Packing(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
        self.mem=Memory(self.root,"gold")
        self.addCleanup(self.mem.close)

    def test_recall_old_session_pins_and_rebuild_on_forget(self):
        m=self.mem
        old=m.add("owner","Ưu tiên đối chiếu xu hướng khi thanh khoản mỏng.")
        pin=m.add("note","Luôn ghi rõ loại dữ liệu.","preference")
        secret=m.add("owner","Chỉ hỏi trên M30",minutes=30)
        for n in range(130):
            m.add("ai","Ví dụ "+str(n)+" "+"nội dung dài. "*150,minutes=5)
        p=m.pack("thanh khoan mong","ollama",5)
        self.assertIn("thanh khoản mỏng",p.text)
        self.assertIn("loại dữ liệu",p.text)
        self.assertIn("Ví dụ 129",p.text)
        self.assertNotIn("M30",p.text)
        self.assertTrue(p.stats["compressed"])
        self.assertGreater(p.stats["before"],p.stats["after"]*30)
        self.assertLessEqual(len(p.text),2450)
        m.edit(old,"Thay đổi hoàn toàn.")
        self.assertNotIn("thanh khoản",m.pack("thanh khoan mong","ollama",5).text)
        m.forget(pin)
        self.assertFalse(m.find("loại dữ liệu"))
        self.assertFalse(m.db.execute("SELECT 1 FROM terms WHERE id=?",(pin,)).fetchone())
        self.assertNotIn("loại dữ liệu",m.pack("loại dữ liệu","ollama",5).text)
        self.assertIn("Chỉ hỏi",m.pack(minutes=30).text)
        m.bind("new")
        self.assertFalse(m.find())
        self.assertFalse(m.pack(minutes=30).text)
        with self.assertRaises(ValueError):
            m.edit(secret,"Không được đổi")
        m.forget(secret)
        m.bind("gold")
        self.assertIn("M30",m.get(secret)["text"])

    def test_matching_middle_survives_long_pins_and_recent_corrections(self):
        m=self.mem
        m.add("owner","từ đầu "*120+"bẫy thanh khoản"+" đến cuối"*100)
        for i in range(26):
            m.add("note",str(i)+" "+"ghi chú dài "*65,"preference")
            m.add("ai","Lượt "+str(i)+" "+"thử nghiệm "*120)
        m.add("owner","Điều chỉnh mới nhất")
        p=m.pack("bẫy thanh khoản","ollama",5)
        self.assertIn("Ghi nhớ",p.text)
        self.assertIn("bẫy thanh khoản",p.text)
        self.assertIn("Điều chỉnh mới nhất",p.text)
        self.assertGreaterEqual(p.stats["matched"],1)
        self.assertLessEqual(len(p.text),2450)
        self.assertLessEqual(len(p.text.encode()),4900)

    def test_notes_do_not_cross_provider_or_causal_boundary(self):
        m=self.mem
        i=m.add("note","Chỉ nhắc biến động.","lesson",5)
        private=m.add("owner","Không đưa tin này lên dịch vụ.")
        m.pin(private,True)
        with self.assertRaises(ValueError):
            m.share(private,"chatgpt",digest(m.get(private)))
        for provider in ("deepseek","chatgpt"):
            m.share(i,provider,digest(m.get(i)))
            p=m.pack("Biến động",provider,5)
            self.assertIn("biến động",p.text)
            self.assertNotIn("lên dịch vụ",p.text)
            self.assertFalse(m.pack(provider=provider,minutes=15).text)
            self.assertFalse(m.pack(provider=provider,minutes=5,cutoff=1,notes_only=True).text)
            other="deepseek" if provider=="chatgpt" else "chatgpt"
            self.assertFalse(m.pack(provider=other,minutes=5).text)
            self.assertFalse(contextpack.for_question(p,other))
            self.assertFalse(contextpack.for_question(p.text,provider))
            signature=digest(m.get(i))
            m.edit(i,"Chỉ nhắc biến động. Đã sửa.")
            with self.assertRaises(ValueError):
                m.share(i,provider,signature)
            self.assertFalse(m.pack(provider=provider,minutes=5).text)
        m.share(i,"chatgpt",digest(m.get(i)))
        m.pin(i,False)
        self.assertFalse(m.pack(provider="chatgpt",minutes=5).text)

    def test_migrate_legacy_chat_and_technical_limits(self):
        root=self.root/"previous"
        root.mkdir()
        db=sqlite3.connect(root/"conversation.sqlite")
        db.execute("CREATE TABLE messages(id INTEGER PRIMARY KEY AUTOINCREMENT,t INTEGER,role TEXT,body TEXT,search TEXT)")
        db.execute("INSERT INTO messages VALUES(1,5,'owner','Nến cũ','nen cu')")
        db.commit()
        db.close()
        m=Memory(root,"legacy")
        self.addCleanup(m.close)
        self.assertEqual(m.find("nến")[0]["text"],"Nến cũ")
        self.assertTrue(m.db.execute("SELECT 1 FROM terms WHERE id=1").fetchone())
        self.assertFalse(m.pack(provider="deepseek").text)
        m.bind("another")
        self.assertFalse(m.find())
        self.assertTrue(chat.sensitive("123456789:"+"z"*35))
        with self.assertRaises(ValueError):
            m.add("note","123456789:"+"z"*35,"lesson")
        with patch("engine.qwen.respond",return_value=("OK",{})) as respond:
            qwen.answer("điểm kết thúc","x"*10000,{"vị_thế_AI":["abc"*900]*100})
            body=respond.call_args.args[0]
            self.assertLess(len(body),13500)
            self.assertIn("điểm kết thúc",body)
            self.assertIn("đã_rút_gọn",body)

    def test_prior_counts_never_include_future_or_other_accounts(self):
        j=Journal(self.root)
        self.addCleanup(j.close)
        for n,(src,m,clock) in enumerate([("gold",5,100),("silver",5,100),("gold",1,100),("gold",5,200)]):
            item=dict(title=str(n),exploration=dict(end=50,scope="training",deployable=False,valid=True,score=1,
                   costs=dict(profile=dict(frames.defaults(),minutes=m)),
                   results=[dict(style="Công thức mới",novel=True,n=3,unknown=0,net=20)]))
            with patch("engine.research.now",return_value=clock):
                research.save_idea(j,src,n,item)
        counts=research.training_patterns(j,"gold",130,5)
        self.assertEqual(counts["attempts"],1)
        self.assertEqual(counts["positive"],1)
        self.assertEqual(research.training_patterns(j,"gold",210,5)["attempts"],2)
        self.assertEqual(research.training_patterns(j,"gold",210,30)["attempts"],0)
