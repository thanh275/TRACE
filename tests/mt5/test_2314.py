import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from engine import provision as setup, trade_review, sizing
from engine.safeio import digest
from engine.terminal import Terminal,Denied
from sample import frame


class Setup(unittest.TestCase):
    def setUp(self):
        box=tempfile.TemporaryDirectory()
        self.addCleanup(box.cleanup)
        self.home=Path(box.name).resolve()
        self.root=self.home/"terminal"
        self.root.mkdir()
        self.hashes={}
        for n in setup.SOURCES:
            (self.root/n).write_bytes(n.encode())
            self.hashes["terminal/"+n]=digest(n.encode())
        self.targets={}
        for name,kind in dict(setup.PROGRAMS,TraceHistory="Scripts").items():
            p=self.home/"MQL5"/kind/(name+".ex5")
            p.parent.mkdir(parents=True,exist_ok=True)
            self.targets[name]=p
            self.hashes["terminal/"+p.name]=digest(b"bundle")
        self.builds={n:n.encode() for n in self.targets}
        for name,value in [("running",False),("compile_set",self.builds),("invoke",None)]:
            mock=patch.object(setup,name,return_value=value)
            setattr(self,name,mock.start())
            self.addCleanup(mock.stop)

    def run_setup(self):
        return setup.ensure(self.home,self.home,self.home,self.hashes)

    def test_first_launch_and_repeat(self):
        _,sha=self.run_setup()
        for n,p in self.targets.items():
            self.assertEqual(p.read_bytes(),self.builds[n])
        self.assertEqual(sha,setup.local_calendar(self.home,self.hashes))
        self.assertIn("/config:",self.invoke.call_args.args[-1])
        config=(self.home/"TraceHistory.ini").read_text()
        self.assertIn("Script=TraceHistory",config)
        self.assertNotIn("Expert",config)
        self.running.return_value=True
        self.assertEqual(self.run_setup()[1],sha)
        self.invoke.assert_called_once()
        self.compile_set.assert_called_once()
        self.hashes["terminal/TraceCalendar.mq5"]="new"
        self.assertIsNone(setup.local_calendar(self.home,self.hashes))
        self.assertIsNone(self.run_setup()[1])

    def test_running_terminal_and_conflict(self):
        self.running.return_value=True
        guard=self.targets["TraceGuard"]
        guard.write_bytes(b"owner")
        self.assertIsNone(self.run_setup()[1])
        self.assertEqual(guard.read_bytes(),b"owner")
        self.compile_set.assert_not_called()
        guard.unlink()
        self.run_setup()
        self.invoke.assert_not_called()

    def test_damaged_source_and_symlink(self):
        (self.root/"TraceReader.mq5").write_bytes(b"changed")
        with self.assertRaises(ValueError): self.run_setup()
        self.compile_set.assert_not_called()
        self.targets["TraceGuard"].symlink_to(self.home/"absent")
        with self.assertRaises(ValueError): self.run_setup()
        self.assertFalse((self.home/"absent").exists())

    def test_failed_compiler_installs_nothing(self):
        self.compile_set.side_effect=ValueError()
        with self.assertRaises(ValueError): self.run_setup()
        self.assertFalse(any(p.exists() for p in self.targets.values()))
        self.invoke.assert_not_called()

    def test_no_overwrite_even_when_racing(self):
        p=self.targets["TraceGuard"]
        p.write_bytes(b"existing")
        with self.assertRaises(FileExistsError): setup.exclusive(p,b"other")
        self.assertEqual(p.read_bytes(),b"existing")


class Review(unittest.TestCase):
    def test_subgroups(self):
        paper=dict(n=5,wins=0,losses=5,consistent=dict(n=2,wins=0,losses=2),abstain=dict(n=3,wins=0,losses=3))
        facts=dict(memory=dict(lessons=dict(paper=paper)))
        text=trade_review.lesson_note(facts,"Giá đang chậm lại. Nhóm consistent thua 5/5.")
        self.assertNotIn("5/5",text)
        self.assertIn("Đồng thuận 2 (0 lãi, 2 lỗ)",text)
        self.assertIn("Đứng ngoài 3",text)
        self.assertIn("Giá đang chậm lại",text)

    def test_quote_scope_clock_and_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp).resolve()
            t=Terminal(folder)
            a=dict(bid=2500,ask=2500.1,account="a",symbol="XAUUSD",tick_ms=120000,
                   server_time=120,utc=120,fresh=True,profile=dict(minutes=1))
            g=dict(session="s",revision="23.14",boot=100)
            p=dict(signal=60,bid=2500,ask=2500.1)
            def read(bid,session="s",stamp=121000):
                frame(folder,"entry_quote",["entry_quote","21.1","a","XAUUSD",session,100,121,stamp,bid,bid+.1])
                return t.entry_quote(a,g,p,121,.5)
            self.assertEqual(read(2500.2)["bid"],2500.2)
            self.assertIs(read(2500.2,"other"),a)
            self.assertIs(read(2500.2,stamp=119000),a)
            with self.assertRaises(Denied):read(2500.51)
            with self.assertRaises(Denied):read(2500.2,stamp=141000)
            a["fresh"]=False
            with self.assertRaises(Denied):read(2500.2)

    def test_budget_hint_covers_adverse_change_but_never_raises_share(self):
        a=dict(minimum=.01,step=.01,maximum=100,equity=10000,contract=100,free=9000,leverage=100,
               ask=2500,bid=2499.9,tick_size=.01,tick_value=1,profile=dict(limits=None))
        d=dict(day_base=10000,peak=10000,proof=dict(slippage=.04,cost=0),caps=dict(position=100,total=100,daily=200))
        p=dict(side=1,atr=4,A=dict(sl=2494.2,tp=2508,entry=2500))
        adj=dict(weight=.25)
        floor=sizing.minimum_share(a,d,p,adj)
        buffered=sizing.minimum_share(a,d,p,adj,trade_review.entry_drift(p))
        self.assertEqual((floor,buffered),(24,28))
        with self.assertRaisesRegex(Denied,"Ngân sách AI"):
            sizing.calculate(a,d,2500.5,2494.2,dict(adj,share=floor))
        self.assertEqual(sizing.calculate(a,d,2500.5,2494.2,dict(adj,share=buffered))["volume"],.01)
