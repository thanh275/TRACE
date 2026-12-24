"""Earlier M1 training only. No MT5 account or trade terminal is used."""
import tempfile
import threading
import unittest
from pathlib import Path
from engine import history,research
from engine.journal import Journal
from engine.learning import split_rows
from engine.market import Bridge,Market
from engine.replay import costs
from engine.snapshots import objects
from engine.safeio import digest
from sample import aligned,account


class EarlierWeeks(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d=Path(tmp.name).resolve()
        self.j=Journal(self.d)
        self.addCleanup(self.j.close)
        self.db=Market(self.d/"market.sqlite")
        self.addCleanup(self.db.close)
        self.start=1736121600
        self.cutoff=self.start+4*604800
        self.t=self.cutoff+120000
        account(self.d,self.t)
        self.a=Bridge(self.d).read_account(self.t)
        self.src=self.a["source"]
        self.rows=list(aligned(1800,self.cutoff))
        self.cancel=threading.Event()
        with self.db.db:
            for i in range(5):
                bars=list(map(tuple,aligned(1200,self.start+i*604800)))
                self.db._insert(self.src,"bars",bars,self.t)
                self.db._insert("another","bars",bars[:10],self.t)
    def test_hourly_blocks_are_large_enough_and_cannot_see_the_current_week(self):
        from engine import frames
        from sample import series
        start=self.cutoff-8*history.WEEK
        with self.db.db:
            for i in range(8):
                bars=list(map(tuple,series(4800,start+i*history.WEEK)))
                self.db._insert("hourly","bars",bars,self.t)
            self.db._insert("hourly","bars",list(map(tuple,series(1600,self.cutoff))),self.t)
        for minutes,expected in [(60,1),(30,2),(15,4),(5,8)]:
            groups=history.windows(self.j.path,"hourly",self.cutoff+90,self.cancel,minutes)
            self.assertEqual(len(groups),expected)
            self.assertTrue(all(len(g)>=500 and g[-1][0]+minutes*60<=self.cutoff for g in groups))
            self.assertTrue(all(frames.seconds(g[0])==minutes*60 for g in groups))
        groups=history.windows(self.j.path,"hourly",self.cutoff,self.cancel,60)
        pricing=costs(dict(self.a,profile=dict(frames.defaults(),minutes=60)))
        result=history.train(groups,"close-open",pricing,self.j.archive,self.cancel,lambda *_:None)
        self.assertEqual(result["block_weeks"],8)
        self.assertFalse(result["deployable"])
        self.assertEqual(result["count"],640)

    def test_earlier_weeks_only_and_reproducible(self):
        groups=history.windows(self.j.path,self.src,self.cutoff,self.cancel)
        self.assertEqual(list(map(len,groups)),[1200]*4)
        self.assertTrue(groups[-1][-1][0]<self.cutoff)
        self.assertEqual(len(history.windows(self.j.path,self.src,self.cutoff+60,self.cancel)),4)
        self.assertFalse(history.windows(self.j.path,"another",self.cutoff,self.cancel))
        used=[]
        def propose(topic,stats,lessons,articles):
            used.append(lessons)
            return dict(title="Mô phỏng",hypothesis="Dấu nến",formula="close-open",
                        experiment="return bars.map(b=>b[4]-b[1]);",next="Khác")
        sample=split_rows(self.rows)[0]
        result=research.explore(sample,self.a,"Mẫu","",[],None,self.cancel,lambda *_:None,
                                 proposer=propose,archive=self.j.archive,history_path=self.j.path)
        w=result["history"]
        self.assertFalse(w["deployable"])
        self.assertEqual(w["count"],4800)
        self.assertLess(w["end"],sample[0][0])
        self.assertIn("4800",used[0])
        self.assertNotIn(self.src,used[0])
        self.assertEqual(len(w["summary"]),4)
        for fold in w["weeks"]:
            self.assertGreater(fold["test"]-fold["through"],12*60)
            self.assertLess(fold["end"],sample[0][0])
            self.assertEqual(len(fold["results"]),4)
            self.assertEqual(digest(self.j.archive.load(fold["ref"])),fold["ref"])
            self.assertEqual(len(self.j.archive.load(fold["ref"])),fold["n"])
        ref=research.save_idea(self.j,self.src,2,result)
        sealed=result["exploration"]["preview"]
        self.assertEqual(sealed["sample"],digest(sample))
        self.assertEqual(self.j.archive.load(sealed["sample"]),sample)
        self.assertEqual(set(objects(self.j.db)),{ref,sealed["sample"]}|{week["ref"] for week in w["weeks"]})
        self.assertTrue(self.j.verify_backup(self.j.checkpoint(),drill=True))
        self.assertIn(ref,set(objects(self.j.db)))
        self.assertFalse(self.j.db.execute("select 1 from windows").fetchone())
        self.assertFalse(self.j.db.execute("select 1 from signals").fetchone())

    def test_earlier_results_are_separate_from_held_out_ranking(self):
        def candidate(*args):
            return dict(title="Mẫu",hypothesis="Kiểm tra",formula="close-open",
                        experiment="return bars.map(b=>b[4]-b[1]);")
        r,e=research.work(self.rows,self.a,"X","",[],self.j.path,None,True,self.cancel,lambda *_:None,
                proposer=candidate,archive=self.j.archive,history_path=self.j.path)
        self.assertTrue(r["independent"])
        self.assertEqual(e["history"]["count"],4800)
        self.assertLess(e["history"]["end"],r["split"]["start"])
        self.assertNotIn("history",r)
        self.j.record_trial(self.src,1,r,e)
        self.assertEqual(len(set(objects(self.j.db))),6)
        self.assertEqual(self.j.db.execute("select count(*) from windows").fetchone()[0],1)
        self.assertFalse(r["eligible_history"])

    def test_no_history_after_cancel_or_unavailable_data(self):
        self.assertFalse(history.windows(self.d/"other"/"journal.sqlite",self.src,self.cutoff,self.cancel))
        weeks=history.windows(self.j.path,self.src,self.cutoff,self.cancel)
        self.cancel.set()
        self.assertFalse(history.windows(self.j.path,self.src,self.cutoff,self.cancel))
        self.assertFalse(history.train(weeks,"close-open",costs(self.a),self.j.archive,self.cancel,lambda *_:None))
        self.assertFalse(list(self.j.archive.objects.glob("*/*.z")))

    def test_next_idea_must_be_unused_and_already_observed(self):
        j=self.j
        j.put("last_src",self.src)
        old=self.cutoff
        def save(title,end,known):
            r=dict(title=title,formula="close-open",next=title,sources=[dict(known=known)],
                   exploration=dict(end=end,valid=True,score=1))
            research.save_idea(j,self.src,99,r)
        save("Cùng một câu hỏi",old-1,old-1)
        j.task("Cùng một câu hỏi",False)
        save("Kiểm tra dao động theo thời gian",old-1,old-2)
        save("Chưa biết tin",old-1,old+1)
        save("Chưa có nến",old+1,old-1)
        j.put("topic_number",1)
        self.assertEqual(research.topic_for(j,self.src,old),"Kiểm tra dao động theo thời gian")
        j.put("topic_number",3)
        self.assertIn(research.topic_for(j,self.src,old-86400),research.TOPICS)
