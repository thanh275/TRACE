import tempfile
import unittest
from pathlib import Path
from engine import proposals,lab
from engine.journal import Journal
from engine.safety import Denied
from sample import aligned

class Reviews(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.j=Journal(Path(tmp.name).resolve())
        self.addCleanup(self.j.close)

    def test_scoped_proposal(self):
        comparison=dict(comparison=True,n=12,model="Qwen",version="test",deployable=False,
                     variants=[dict(correct=11,errors=["c2"])],tests=[dict(id="c2",group="Thời điểm tin")])
        ref=self.j.archive.store(comparison)
        proposal=proposals.from_comparison(self.j,ref)
        self.assertEqual(proposal,proposals.from_comparison(self.j,ref))
        items=proposals.list_for_review(self.j,"")
        self.assertEqual(len(items),1)
        self.assertEqual(items[0]["kind"],"4B")
        self.assertFalse(items[0]["executed"])
        with self.assertRaises(Denied):
            proposals.decide(self.j,proposal,"approve_all")
        proposals.decide(self.j,proposal,"accept")
        with self.assertRaises(Denied):
            proposals.decide(self.j,proposal,"accept")
        self.assertIsNone(self.j.control())
        self.assertFalse(proposals.list_for_review(self.j,"")[0]["executed"])

    def test_non_equivalent_code_measured_but_never_loaded(self):
        rows=list(aligned(600))
        js="return bars.map(b=>b[4]-b[1]);"
        d=lab.discovery(js,rows,formula_values=[r[1]-r[4] for r in rows])
        self.assertFalse(d["equivalent"])
        self.assertGreater(d["diagnostic"]["n"],80)
        self.assertFalse(d["deployable"])
        self.assertNotIn("outputs",d)
        ref=self.j.archive.store(dict(title="Phương pháp học",experiment=js,lab=d))
        code=proposals.from_sandbox(self.j,"source",ref)
        self.assertTrue(code)
        self.assertFalse(proposals.list_for_review(self.j,"other"))
        record=proposals.inspect(self.j,"source",code)
        self.assertEqual(record["kind"],"28C")
        self.assertEqual(record["state"],"auto")
        self.assertFalse(proposals.list_for_review(self.j,"source"))
        with self.assertRaises(Denied):
            proposals.decide(self.j,code,"reject")
        self.assertEqual(proposals.from_sandbox(self.j,"source",ref),code)
        self.assertEqual(proposals.inspect(self.j,"source",code)["state"],"auto")

    def test_no_suggestion_for_equivalent_or_unchecked_code(self):
        ref=self.j.archive.store(dict(title="T",experiment="return []",lab={"equivalent":True}))
        self.assertIsNone(proposals.from_sandbox(self.j,"source",ref))
        with self.assertRaises(Denied):
            proposals.inspect(self.j,"source","ab"*32)
