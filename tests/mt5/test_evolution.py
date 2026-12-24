from pathlib import Path
import tempfile
import unittest
from engine import evolution as e, frames, proposals, research
from engine.learning import formula
from engine.market import Bridge
from engine.journal import Journal
from engine.replay import costs
from engine.safeio import digest
from sample import account, aligned


class Workshop(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.j=Journal(self.root/"test")
        self.addCleanup(self.j.close)
        account(self.root)
        self.a=Bridge(self.root).read_account()
        self.src=self.a["source"]
        self.k=costs(dict(self.a,profile=frames.defaults()))
        self.rows=list(aligned(600))
        self.end=self.rows[-1][0]
        self.js="return bars.map(b=>b[4]-b[1]);"
        self.item=dict(title="Test training",experiment=self.js,formula="open-close",formula_valid=True,
             lab=dict(equivalent=False,scope="training",deployable=False,diagnostic=dict(n=95,aligned=65,mean_atr=.1)),
             exploration=dict(start=self.rows[0][0],end=self.end,valid=True,costs=self.k,score=1,scope="training",
                              deployable=False))

    def idea(self,extra=None):
        return research.save_idea(self.j,self.src,1,dict(self.item,**(extra or {})))

    def test_migration_preserves_owner_choices_and_is_idempotent(self):
        ref=self.idea()
        ignored=self.idea(dict(experiment=self.js+" "))
        with self.j.db:
            for i,(kind,state,obj) in enumerate((("28C","pending",ref),("28C","reject",ignored),("4B","pending",ref))):
                sig=digest(self.j.archive.load(obj)["experiment"])
                self.j.db.execute("INSERT INTO proposals VALUES(?,?,?,?,?,?,?,?)",
                      (str(i),self.src,10,kind,obj,sig,state,None if state=="pending" else 12))
        e.install(self.j)
        e.install(self.j)
        self.assertEqual(e.status(self.j,self.src)["counts"],dict(queued=1))
        self.assertEqual(self.j.db.execute("SELECT state,decided FROM proposals ORDER BY id").fetchall(),
                         [("auto",None),("reject",12),("pending",None)])
        proposals.from_sandbox(self.j,self.src,ignored)
        self.assertEqual(e.status(self.j,self.src)["counts"],dict(queued=1))
        self.assertFalse(research.ideas(self.j,self.src,self.end))
        self.assertIsNone(self.j.control())

    def test_repair_and_recheck_never_deploy(self):
        ref=self.idea()
        self.assertFalse(research.ideas(self.j,self.src,self.end))
        proposals.from_sandbox(self.j,self.src,ref)
        proposals.from_sandbox(self.j,self.src,ref)
        self.assertFalse(proposals.list_for_review(self.j,self.src))
        self.assertIsNone(e.next_job(self.j,self.src,{5:self.end}))
        self.assertIsNone(e.next_job(self.j,self.src,{1:self.end-60}))
        self.assertIsNone(e.next_job(self.j,"other",{1:self.end}))
        job=e.next_job(self.j,self.src,{1:self.end})
        self.assertEqual(job["origin"],ref)
        result=e.examine(job,self.rows,self.k,lambda:False)
        self.assertTrue(result["check"]["equivalent"])
        self.assertEqual(formula(result["formula"],self.rows),formula("close-open",self.rows))
        self.assertFalse(result["deployable"])
        self.assertEqual(len(result["stats"]),3)
        self.assertIsNone(e.save(self.j,"other",result,self.rows))
        self.assertIsNone(e.save(self.j,self.src,result,self.rows[:-1]))
        first=e.save(self.j,self.src,result,self.rows)
        self.assertIsNone(e.save(self.j,self.src,result,self.rows))
        self.assertEqual(self.j.archive.load(result["sample"]),self.rows)
        self.assertIsNone(e.next_job(self.j,self.src,{1:self.end+499*60}))
        next_job=e.next_job(self.j,self.src,{1:self.end+500*60})
        self.assertEqual(next_job["latest"],first)
        self.assertFalse(e.shortlist(self.j,self.src,1,self.end-60,5))
        self.assertFalse(e.shortlist(self.j,"other",1,self.end,5))
        if result["state"]=="candidate":
            self.assertEqual(research.ideas(self.j,self.src,self.end)[0]["ref"],first)
        newer=list(aligned(600,self.rows[0][0]+500*60))
        revision=dict(result,previous=first,boundary=newer[-1][0],sample=digest(newer),state="watch")
        second=e.save(self.j,self.src,revision,newer)
        self.assertEqual(self.j.archive.load(second)["previous"],first)
        self.assertEqual(self.j.archive.load(first)["sample"],digest(self.rows))
        self.assertFalse(research.ideas(self.j,self.src,newer[-1][0]))
        self.assertFalse(self.j.trials(self.src))
        self.assertEqual(self.j.db.execute("SELECT count(*) FROM windows").fetchone()[0],0)
        self.assertIsNone(self.j.control())

    def test_noncausal_constant_and_tampered_inputs_stay_isolated(self):
        for index,js in enumerate(("return bars.map(()=>1);","return bars.map((b,i)=>i===bars.length-1?0:b[4]-b[1]);")):
            item=dict(self.item,experiment=js,formula="close-open")
            job=dict(origin="f"*64,item=item,src=self.src,latest=None,minutes=1)
            result=e.examine(job,self.rows,self.k,lambda:False)
            self.assertEqual(result["state"],"excluded",index)
            self.assertNotIn("formula",result)
        ref=self.idea()
        proposals.from_sandbox(self.j,self.src,ref)
        with self.j.db:
            self.j.db.execute("UPDATE workshop SET signature='invalid'")
        self.assertIsNone(e.next_job(self.j,self.src,{1:self.end}))
        self.assertEqual(e.status(self.j,self.src)["counts"],dict(excluded=1))

    def test_adopt_ideas_once_by_source_with_no_approval(self):
        self.idea()
        self.idea(dict(title="Already seen"))
        self.idea(dict(experiment="return bars.map(b=>b[2]);",lab={}))
        self.assertFalse(e.adopt(self.j,"other"))
        self.assertEqual(e.adopt(self.j,self.src,1),1)
        e.adopt(self.j,self.src,5)
        self.assertFalse(e.adopt(self.j,self.src))
        self.assertEqual(e.status(self.j,self.src)["counts"],{"queued":1})
        self.assertFalse(proposals.list_for_review(self.j,self.src))
        self.assertFalse(self.j.control())

    def test_cancelled_and_wrong_frame(self):
        job=dict(origin="a"*64,item=self.item,src=self.src,latest=None,minutes=1)
        self.assertIsNone(e.examine(job,self.rows,self.k,lambda:True))
        with self.assertRaises(ValueError):
            e.examine(dict(job,minutes=5),self.rows,self.k,lambda:False)
