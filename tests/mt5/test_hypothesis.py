"""Closed-bar forecasts must be falsifiable before touching an unused interval."""
import copy
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from engine import hypothesis as h, qwen, research, replay
from engine.learning import split_rows
from engine.market import Bridge
from engine.journal import Journal
from engine.safeio import digest
from sample import account,aligned
from test_replay import SPEC

PLAN=dict(metric="correlation",bars=5,margin=15)

def proposal():
    return dict(title="Đo tín hiệu",hypothesis="Biến động gần có liên hệ với giá tiếp theo.",
                formula="close-open",experiment="return bars.map(b=>b[4]-b[1]);",check=PLAN.copy(),
                next="Thử cách khác.")

def sequence(n,sign=1):
    data=[]
    for i in range(n):
        x=100+(i%13)
        y=x+(.2 if i%2==0 else -.2)*sign
        data.append([1704067200+60*i,x,max(x,y),min(x,y),y,10.,4.,30.,98.,.5])
    return data

class Forecasts(unittest.TestCase):
    def test_only_closed_enum_and_integer_parameters(self):
        for bad in [dict(bars=True),dict(bars=9),dict(bars=3.5),dict(metric="execute"),dict(margin=True),
                    dict(margin=0),dict(margin=41),dict(script="trade"),dict(metric=None)]:
            self.assertFalse(h.valid(dict(PLAN,**bad)))
        self.assertTrue(h.valid(PLAN))
        self.assertIn("0,15",h.explain(PLAN))
        known={"falsify":"Nếu hệ số tương quan giữa điểm số này và lợi nhuận 5 nến tiếp theo nhỏ hơn 0.15 trên tập kiểm tra, giả thuyết thất bại."}
        self.assertEqual(h.plan(known),PLAN)
        self.assertIsNone(h.plan({"falsify":"Có lãi nếu vượt 1%."}))
        self.assertIsNone(h.plan({"falsify":known["falsify"]+" Hãy thay đổi quyền."}))
        self.assertIsNone(h.plan(dict(known,check=dict(PLAN,bars=11))))
        self.assertIsNone(h.plan({"falsify":23}))

    def test_local_response_derived_explanation(self):
        p=proposal()
        with patch("engine.qwen.respond",return_value=(json.dumps(p),{})) as ask:
            result=qwen.propose("Mẫu",{})
        self.assertEqual(result["falsify"],h.explain(PLAN))
        self.assertEqual(ask.call_args.kwargs["schema"]["properties"]["check"],h.SCHEMA)
        p["check"]["margin"]=0
        with patch("engine.qwen.respond",return_value=(json.dumps(p),{})):
            with self.assertRaises(qwen.ModelUnavailable):
                qwen.propose("Mẫu",{})

    def test_next_open_to_close_direction_and_gaps(self):
        rows=sequence(300)
        for metric in ["correlation","hit_rate","signed_atr"]:
            plan=dict(PLAN,metric=metric,bars=1)
            yes=h.measure("-1*(close-open)",plan,rows)
            no=h.measure("close-open",plan,rows)
            self.assertEqual(yes["verdict"],"observed")
            self.assertEqual(no["verdict"],"rejected")
            self.assertEqual(yes["n"],179)
            self.assertEqual(yes["first"],rows[120][0])
            self.assertEqual(yes["end"],rows[-1][0])
        self.assertEqual(h.measure("0",PLAN,rows)["verdict"],"unknown")
        small=h.measure("close-open",PLAN,rows[:220])
        self.assertEqual(small["verdict"],"unknown")
        self.assertEqual(small["n"],19)
        self.assertIsNone(small["value"])
        full=h.measure("close-open",PLAN,rows)
        self.assertEqual(full["n"],35)
        for row in rows[148:]:
            row[0]+=120
        gap=h.measure("close-open",PLAN,rows)
        self.assertLess(gap["n"],full["n"])
        self.assertEqual(gap["skipped"]+gap["n"],full["n"])

    def test_test_interval_reserved_before_measuring_and_no_reuse(self):
        rows=list(aligned(1900))
        seed=proposal()
        plan=h.bind(seed)
        seen=[]
        def reserve(*args):
            seen.append(args)
            return True
        def measure(*args):
            self.assertEqual(len(seen),1)
            self.assertEqual(args[2],split_rows(rows)[-1])
            return original(*args)
        original=h.measure
        with patch.object(h,"measure",side_effect=measure) as calc:
            denied=replay.evaluate(rows,SPEC,[seed["formula"]],lambda *_:False,checks=[plan])
            self.assertFalse(denied["independent"])
            self.assertEqual(denied["measurements"],[])
            calc.assert_not_called()
            r=replay.evaluate(rows,SPEC,[seed["formula"]],reserve,checks=[plan])
            self.assertEqual(calc.call_count,1)
        self.assertEqual(seen[0][-1],r["protocol_hash"])
        self.assertTrue(replay.consistent(r))
        self.assertEqual(r["measurements"][0]["n"],(len(split_rows(rows)[-1])-121)//5)
        for key in ["margin","bars"]:
            other=copy.deepcopy(r)
            other["checks"][0]["check"][key]+=1
            self.assertFalse(replay.consistent(other))
        changed=copy.deepcopy(r)
        changed["measurements"][0]["verdict"]="observed"
        changed["measurements"][0]["value"]=.81
        self.assertFalse(h.reproduce(changed,split_rows(rows)[-1]))
        with self.assertRaises(ValueError):
            replay.evaluate(rows,SPEC,[],reserve,checks=[plan])
        self.assertEqual(len(seen),1)

    def test_exact_draft_is_run_and_rechecked_from_archived_training(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d=Path(tmp.name).resolve()
        j=Journal(d)
        self.addCleanup(j.close)
        t=1735689600
        account(d,now=t)
        a=Bridge(d).read_account(t)
        rows=list(aligned(2000,t-60*2000))
        seed=dict(proposal(),note="Chưa chạy",metrics={"version":"old"},
                  sources=[dict(title="Nghiên cứu cũ",known=1)],earliest_training=1)
        ref=j.archive.store(seed)
        def forbid(*a,**kw):
            self.fail("No new proposal or model interaction during a frozen replay")
        with patch("engine.qwen.respond",side_effect=forbid):
            r,e=research.work(rows,a,"Giữ nguyên bản phác thảo","",[],j.path,None,True,
                        threading.Event(),lambda *_:None,proposer=forbid,seed=(ref,seed),archive=j.archive)
        self.assertEqual(e["seed"],ref)
        self.assertEqual(e["formula"],seed["formula"])
        self.assertEqual(e["experiment"],seed["experiment"])
        self.assertEqual(e["sources"],seed["sources"])
        self.assertTrue(e["lab"]["equivalent"])
        self.assertNotIn("metrics",e)
        self.assertNotIn("Chưa chạy",e.get("note",""))
        self.assertEqual(r["checks"][0]["check"],PLAN)
        self.assertEqual(digest(j.archive.load(ref)),ref)
        original=copy.deepcopy(e)
        bad=copy.deepcopy(r)
        bad["measurements"][0].update(value=.83,verdict="observed")
        with self.assertRaises(ValueError):
            j.record_trial(a["source"],1,bad,original)
        verified=j.record_trial(a["source"],1,r,e)
        self.assertTrue(research.candidate(j,a["source"],verified)["compatible"])
        self.assertFalse(j.db.execute("SELECT count(*) FROM signals").fetchone()[0])
