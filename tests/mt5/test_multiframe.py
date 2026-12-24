"""Run independent paper frames, account boundaries, controls and scheduling in a temporary home."""
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from engine import frames,learning,research
from engine.app import App
from engine.safety import Denied
from sample import account,series


class Multi(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        home=Path(self.tmp.name).resolve()
        self.home,self.e=home/"home",home/"exchange"
        self.e.mkdir()
        self.a=App(self.home,self.e,offline=True)
        self.addCleanup(lambda:self.a.close())
        self.t=int(time.time())
        account(self.e,self.t,equity=25000,balance=24999)
        self.a.observe()
        self.a.settings.update(web=False,research=True)
        self.a.machine=dict(ac=True,battery=90)
        self.a.model.update(ready=True)
        self.a.timers.update(ollama=time.monotonic(),first_history=time.monotonic()-20)

    def load(self,n=60000):
        x=self.a
        t=self.t//86400*86400+12*3600
        x.account.update(tick_ms=t*1000,server_time=t,utc=self.t)
        data=list(series(n,t-n*60))
        with x.market.db:
            x.market._insert(x.src,"bars",[tuple(r) for r in data],self.t)
        x.info=x.market.info(x.account)
        x.quality={"state":"ok"}
        return t

    def test_legacy_frames_migrate_from_saved_proof_including_m1(self):
        from engine.journal import Journal
        import sqlite3
        root=self.home/"legacy"
        root.mkdir()
        db=sqlite3.connect(root/"journal.sqlite")
        db.executescript("""
            CREATE TABLE kv(k TEXT PRIMARY KEY,v TEXT);
            CREATE TABLE tasks(id INTEGER PRIMARY KEY,t INTEGER,owner INTEGER,title TEXT,state TEXT,reason TEXT,
                               progress INTEGER,updated INTEGER,src TEXT NOT NULL DEFAULT '');
            CREATE TABLE ideas(ref TEXT PRIMARY KEY,src TEXT,task INTEGER,t INTEGER,boundary INTEGER,
                               formula TEXT,score REAL,valid INTEGER);
            INSERT INTO tasks VALUES(1,1,0,'M1','done','',100,1,'gold');
            INSERT INTO tasks VALUES(2,2,0,'M30','done','',100,2,'gold');
            INSERT INTO tasks VALUES(3,3,1,'wait','waiting','',12,3,'gold');
        """)
        from engine.journal import Archive
        records=Archive(root)
        with db:
            db.execute("INSERT INTO kv VALUES('last_src',?)",(json.dumps("gold"),))
            db.execute("INSERT INTO kv VALUES('profile:gold',?)",(json.dumps(dict(frames.defaults(),minutes=5)),))
            for ident,m in [(1,1),(2,30)]:
                evidence=records.store(dict(exploration=dict(costs=dict(profile=dict(frames.defaults(),minutes=m)))))
                db.execute("INSERT INTO ideas VALUES(?,?,?,?,?,?,?,?)",(evidence,"gold",ident,10,10,"test",1,1))
        db.close()
        for _ in range(2):
            j=Journal(root)
            try:
                periods=j.db.execute("SELECT minutes,progress FROM tasks ORDER BY id").fetchall()
                self.assertEqual(periods,[(1,100),(30,100),(5,12)])
                self.assertEqual(j.db.execute("PRAGMA quick_check").fetchone(),("ok",))
                self.assertEqual(j.db.execute("SELECT minutes FROM ideas ORDER BY task").fetchall(),[(1,),(30,)])
            finally:
                j.close()

    def test_frame_settings_and_tasks_survive_restart(self):
        x=self.a
        for i,minutes in enumerate(frames.MINUTES):
            x.command(dict(op="frame_select",minutes=minutes))
            p=dict(frames.defaults(),minutes=minutes,rr=i+1,stop=1+.25*i,
                   limits=dict(position=5+i,total=20,daily=15000),adaptive=i%2==0)
            q=x.request("profile",p)
            x.apply(q["confirm"]["nonce"])
            x.owner_task(str(minutes))
            self.assertEqual(x.profile,p)
            self.assertFalse(x.d["enabled"])
        state=x.state()
        self.assertEqual([i["profile"]["rr"] for i in state["frames"]],[1,2,3,4,5])
        self.assertTrue(all(int(t["title"])==t["minutes"] for t in state["tasks"]))
        with self.assertRaises(Denied):
            x._validate_profile(dict(p,limits=dict(position=5,total=20,daily=25000)))
        x.close()
        self.a=App(self.home,self.e,offline=True)
        self.a.observe()
        self.assertEqual(self.a.frames.profiles[15]["rr"],3)
        self.assertEqual(self.a.frames.profiles[30]["limits"]["position"],8)
        self.assertFalse(self.a.d["enabled"])
        account(self.e,self.t,account="b1"*16)
        self.a.observe()
        self.assertTrue(all(f["rr"] is None for f in self.a.frames.profiles.values()))
        self.assertFalse(self.a.j.tasks())

    def test_rotation_ignores_view_and_never_reuses_a_test(self):
        x=self.a
        end=self.load()
        x.offline=False
        observed=[]
        with patch.object(x,"submit") as send:
            for i in range(5):
                x.timers.pop("schedule",None)
                x.frames.last_job=None
                send.reset_mock()
                x._tasks()
                job=send.call_args.args
                self.assertEqual(job[0],"study")
                m=job[3]["profile"]["minutes"]
                observed.append(m)
                self.assertEqual(frames.seconds(job[2][-1]),60*m)
                self.assertEqual(job[3]["equity"],25000)
                x.command(dict(op="frame_select",minutes=30))
                self.assertFalse(x.cancel.is_set())
                self.assertEqual(x.active["minutes"],m)
                x.j.progress(x.active["id"],"done","Mẫu",100)
                x.active=None
                key=frames.series_key(x.src,m)
                self.assertTrue(x.j.reserve(key,end-100000,end-60,str(m)))
                self.assertFalse(x._test_window(m)["ready"])
                self.assertFalse(research.reserve_window(x.j.path,key,end-60,end,"next"))
            self.assertEqual(observed,list(frames.MINUTES))
        self.assertTrue(all(not f["test_window"]["ready"] for f in x.state()["frames"]))
        self.assertTrue(all(f["insight"] for f in x.state()["frames"]))
        self.assertFalse((self.e/"intent.tsv").exists())

    def test_five_paper_positions_never_grant_demo(self):
        x=self.a
        t=self.load()
        def selection(j,a,*args,**kwargs):
            m=a["profile"]["minutes"]
            rows=x._rows(a,800,m)
            p=learning.fit_policy("factor",rows,profile=a["profile"])
            return None,dict(id="sample"+str(m),policy=p,report=dict(eligible_history=False),ok=False),None
        x.next_scan=True
        with patch("engine.research.select",side_effect=selection),patch("engine.forward.scores",return_value=[1.]):
            x._portfolio()
            x._portfolio()
        records=[json.loads(r[0]) for r in x.j.db.execute("SELECT payload FROM signals WHERE book='pair'")]
        self.assertEqual(len(records),5)
        self.assertEqual({d["costs"]["profile"]["minutes"] for d in records},set(frames.MINUTES))
        self.assertTrue(all(d["status"]=="open" and d["A"]["sl"] and d["B"]["tp"] for d in records))
        from engine.reports import report
        books=report(x.j,x.src,period="all")["frame_books"]
        self.assertEqual([(b["minutes"],b["A"]["open"],b["B"]["open"]) for b in books],
                         [(m,1,1) for m in frames.MINUTES])
        for record in records:
            m=frames.span(record["costs"])//60
            self.assertEqual(record["signal"]+60*m,t)
            info=x.state()["frames"][frames.MINUTES.index(m)]
            self.assertEqual(info["observation"]["deadline"],record["deadline"]//1000-record["offset"])
        self.assertFalse(x.d["enabled"])
        self.assertFalse((self.e/"intent.tsv").exists())

    def test_task_pause_and_stale_button(self):
        x=self.a
        task=x.j.task(research.TOPICS[0],False,15)
        x.j.progress(task,"waiting",research.DRAFT_WAIT,12)
        self.assertEqual(x.state()["tasks"][0]["origin"],"starter")
        x.command(dict(op="manage",id=task,value="paused"))
        self.assertEqual((x.j.tasks()[0]["state"],x.j.tasks()[0]["progress"]),("paused",12))
        x.command(dict(op="manage",id=task,value="queued"))
        self.assertEqual(x.j.next_task()["minutes"],15)
        x.j.progress(task,"done","Đã xong",100)
        for action in ("paused","queued"):
            with self.assertRaises(Denied):
                x.command(dict(op="manage",id=task,value=action))
        self.assertEqual(x.j.tasks()[0]["progress"],100)

    def test_training_wait_explains_boundary_without_looking_ahead(self):
        x=self.a
        self.load(6000)
        task=x.j.task(research.TOPICS[0],False,1)
        x.j.progress(task,"waiting",research.DRAFT_WAIT,12)
        rows=x._rows(x.account)
        boundary=rows[3299][0]-x.offset
        x.j.put("draft_after:"+str(task),boundary+61*60)
        card=x.state()["tasks"][0]
        self.assertEqual(card["boundary"],dict(through=boundary,required=boundary+61*60,left=61))
        self.assertEqual(card["state"],"waiting")
        x.j.put("draft_after:"+str(task),rows[-1][0]-x.offset+60)
        self.assertIsNone(x.state()["tasks"][0]["boundary"]["left"])
        x.command(dict(op="manage",id=task,value="paused"))
        self.assertNotIn("boundary",x.state()["tasks"][0])

    def test_global_stop_preserves_active_progress_and_cancels_late_updates(self):
        x=self.a
        ident=x.j.task("Học mẫu",True,5)
        x.active=x.j.next_task()
        x.active_src=x.src
        x.j.progress(ident,"running","Đang tính",42)
        x.progress.put((ident,71,"Đang lưu"))
        q=x.request("research_off",{})
        x.apply(q["confirm"]["nonce"])
        x._finished()
        state=x.state()
        self.assertIsNone(state["current_task"])
        self.assertFalse(state["settings"]["research"])
        self.assertEqual(state["tasks"][0]["progress"],42)
        self.assertEqual(state["tasks"][0]["state"],"queued")
        x.settings.update(research=True)
        x.offline=False
        x.machine["thermal"]="serious"
        self.assertIn("nhiệt độ",x.research_wait())
        x.offline=True

    def test_view_never_changes_an_approved_frame(self):
        x=self.a
        x.d.update(enabled=True,paused=False)
        x.command(dict(op="frame_select",minutes=60))
        self.assertEqual(x.profile["minutes"],1)
        self.assertEqual(x.frames.selected,60)
        context=x._chat_context()
        self.assertEqual((context["khung_đang_xem"],context["khung_xét_Demo"]),("H1","M1"))
        self.assertEqual(context["kiểm_tra_độc_lập"]["frame"],"H1")
        self.assertFalse((self.e/"intent.tsv").exists())
