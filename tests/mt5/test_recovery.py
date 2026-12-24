import unittest
import tempfile
from pathlib import Path
from engine.journal import Journal
from engine.safety import Safety
from engine import recovery
from engine.replay import costs,STANDARDS
from engine.learning import fit_policy
from engine.terminal import Terminal
from sample import series,account
from test_terminal import status
from test_safety import NOW,PROOF,CAPS
from test_replay import positive_sample


class Recovery(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir=Path(t.name).resolve()
        self.j=Journal(self.dir)
        self.addCleanup(self.j.close)
        self.s=Safety(self.j)
        account(self.dir,now=NOW,terminal_trade=1)
        status(self.dir,ts=NOW)
        terminal=Terminal(self.dir)
        self.a=terminal.read_account(NOW)
        self.g=terminal.read_guard(self.a)
        self.s.activate(self.a,self.g,CAPS,dict(PROOF,source=self.a["source"]),10000)
        self.g.update(session=self.s.data["session"],proof=PROOF["version"])
        self.a["equity"]=6900
        self.s.observe(self.a,self.g)
        self.d=self.s.data
        report,ledger=positive_sample()
        self.rows=list(series(1200,1735689600+12*86400))
        self.end=report["split"]["start"]-60
        self.policy=report["policy"]
        self.live=dict(id="bb"*32,policy=self.policy,report=report,forward=ledger)

    def test_after_incident(self):
        self.assertIn("drawdown",self.d["locks"])
        self.assertFalse(recovery.investigate(self.j,self.d,self.a,dict(self.g,flat=False),self.end))
        self.assertTrue(recovery.investigate(self.j,self.d,self.a,self.g,self.end))
        record=recovery.recovery_test(self.j,self.d,self.a,self.g,self.live,self.rows)
        self.assertTrue(record["ok"])
        self.assertTrue(recovery.ready(self.j,self.d,self.a,self.live))
        self.assertFalse(recovery.ready(self.j,self.d,dict(self.a,equity=6950),self.live))
        self.assertIn("drawdown",Safety(self.j).data["locks"])
        self.j.archive.path(record["evidence"]).unlink()
        self.assertFalse(recovery.ready(self.j,self.d,self.a,self.live))

    def test_08_no_repeat_evidence(self):
        self.assertTrue(recovery.investigate(self.j,self.d,self.a,self.g,self.end))
        self.live["report"]["split"]["test_start"]=self.end
        self.assertIsNone(recovery.recovery_test(self.j,self.d,self.a,self.g,self.live,self.rows))
        self.assertFalse(recovery.ready(self.j,self.d,self.a,self.live))
        self.assertEqual(self.s.data["peak"],10000)

    def test_recovery_never_assumes_zero_swap(self):
        self.assertTrue(recovery.investigate(self.j,self.d,self.a,self.g,self.end))
        overnight=list(series(1800,1735689600+12*86400))
        # A surprise jump to the next day while already exposed must still be unknown.
        for b in overnight[123:]:
            b[0]+=86400
        result=recovery.recovery_test(self.j,self.d,self.a,self.g,self.live,overnight)
        self.assertGreater(self.j.archive.load(result["evidence"])["A"]["unknown"],0)
        self.assertFalse(result["ok"])
        self.assertFalse(recovery.ready(self.j,self.d,self.a,self.live))

    def test_08_failed_rehearsal_requires_unused_bars(self):
        self.assertTrue(recovery.investigate(self.j,self.d,self.a,self.g,self.end))
        broken=list(series(1200,1735689600+12*86400))
        for b in broken[123:]:
            b[0]+=86400
        one=recovery.recovery_test(self.j,self.d,self.a,self.g,self.live,broken)
        self.assertFalse(one["ok"])
        self.assertIsNone(recovery.recovery_test(self.j,self.d,self.a,self.g,self.live,broken))
        self.assertEqual(self.j.db.execute("SELECT count(*) FROM windows").fetchone()[0],1)
        post=list(series(1200,1735689600+15*86400))
        two=recovery.recovery_test(self.j,self.d,self.a,self.g,self.live,post)
        self.assertTrue(two["ok"])
        result=self.j.archive.load(two["evidence"])
        self.assertGreater(result["start"],one["end"])
        self.assertEqual(self.j.db.execute("SELECT count(*) FROM windows").fetchone()[0],2)
        self.assertTrue(self.j.verify_backup(self.j.checkpoint(),drill=True))
        self.assertTrue(recovery.ready(self.j,self.d,self.a,self.live))
        self.j.archive.path(result["frozen"]).write_bytes(b"changed")
        self.assertFalse(recovery.ready(self.j,self.d,self.a,self.live))
        self.assertIn("drawdown",self.d["locks"])

    def test_10_rehearsal_excludes_forward_observations_and_active_holdouts(self):
        self.assertTrue(recovery.investigate(self.j,self.d,self.a,self.g,self.end))
        stale=list(series(1200,1735689600+7*86400))
        self.assertIsNone(recovery.recovery_test(self.j,self.d,self.a,self.g,self.live,stale))
        self.assertTrue(self.j.reserve(self.d["source"],self.rows[0][0],self.rows[-1][0],"older"))
        self.assertIsNone(recovery.recovery_test(self.j,self.d,self.a,self.g,self.live,self.rows))
        self.assertFalse(recovery.ready(self.j,self.d,self.a,self.live))
