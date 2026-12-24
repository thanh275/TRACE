from pathlib import Path
import tempfile
import threading
import time
import unittest
from engine.app import App
from engine import frames, learning, micro, research
from engine.safeio import canonical
from sample import ACCOUNT, account, bars
from test_terminal import status, deals


class DeskTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.exchange=self.root/"exchange"
        self.exchange.mkdir()
        self.app=x=App(self.root/"test",self.exchange,offline=True)
        self.addCleanup(x.close)
        t=int(time.time())
        account(self.exchange,t)
        bars(self.exchange,1700,t)
        status(self.exchange,ts=t,enabled=0)
        deals(self.exchange,"-",[],ts=t)
        x.tick()
        x.machine={"ac":True,"busy":False}
        x.settings["research"]=True
        self.d=x.desk

    def complete(self,name):
        d=self.d
        self.assertEqual(d.kind,name)
        d.future.result(timeout=10)
        d.finish(self.app)
        self.assertIsNone(d.future)

    def step(self):
        self.app.timers.pop("desk",None)
        self.d.step(self.app)

    def test_workshop_runs_without_calling_model_or_enabling_trading(self):
        x=self.app
        train=learning.split_rows(x._rows(x.account,minutes=1))[0]
        def propose(*_):
            return dict(title="Training sample",formula="close-open",hypothesis="training",
                        experiment="return bars.map(b=>b[4]-b[1]);",next="more")
        result=research.explore(train,dict(x.account,profile=x.frames.profiles[1]),"trial","",[],
                     None,threading.Event(),lambda *_:None,proposer=propose)
        ref=research.save_idea(x.j,x.src,1,result)
        self.step()
        self.complete("ticks")
        self.step()
        self.complete("formula")
        s=x.state()
        self.assertEqual(len(s["workshop"]["rows"]),1)
        version=s["workshop"]["rows"][0]["ref"]
        self.assertNotEqual(ref,version)
        item=x.command(dict(op="evidence",ref=version))["evidence"]
        self.assertFalse(item["deployable"])
        self.assertTrue(item["check"]["equivalent"])
        self.assertEqual(item["origin"],ref)
        self.assertNotIn(ACCOUNT,canonical(s))
        self.assertFalse(s["safety"]["enabled"])
        self.assertFalse(x.j.trials(x.src))
        self.assertFalse((self.exchange/"intent.tsv").exists())
        self.step()
        self.complete("past")

    def test_complete_after_cancel_profile_change_or_source_change_is_discarded(self):
        x=self.app
        self.d.src=x.src
        def result(cancelled):
            return dict(costs=dict(profile=frames.defaults()),action="watch",start=100,end=200)
        for reason in ("stopped","profile","source","position","enabled","memory","battery"):
            with self.subTest(reason=reason):
                self.d.submit("ticks",None,result)
                self.d.future.result(timeout=2)
                if reason=="stopped":
                    x.settings["research"]=False
                if reason=="profile":
                    x.frames.profiles[1]=dict(frames.defaults(),rr=2.)
                if reason=="source":
                    self.d.src="other"
                if reason=="position":
                    x.account["positions"]=[{}]
                if reason=="enabled":
                    x.d["enabled"]=True
                if reason=="memory":
                    x.machine["memory"]="warning"
                if reason=="battery":
                    x.machine["ac"]=False
                x.timers["desk"]=time.monotonic()
                self.d.step(x)
                self.assertIsNone(self.d.future)
                self.assertIsNone(micro.summary(x.j,x.src,int(time.time())))
                x.settings["research"]=True
                x.frames.profiles[1]=frames.defaults()
                x.account["positions"]=[]
                x.d["enabled"]=False
                x.machine={"ac":True}

    def test_local_folder_not_exposed_and_unlink_stops_reading(self):
        x=self.app
        path=self.root/"TraceXAU"
        path.mkdir()
        (path/"swfx.tsv").write_text("1735732801000\t1735732800000\t55\n")
        x.reference.configure(str(path))
        self.step()
        self.complete("reference")
        s=x.state()
        self.assertEqual(s["reference"]["sentiment"],1)
        self.assertNotIn(str(path),canonical(s))
        self.assertFalse(x.j.trials(x.src))
        x.reference.configure("")
        self.step()
        self.assertNotEqual(self.d.kind,"reference")
        self.assertFalse(x.state()["reference"]["enabled"])
