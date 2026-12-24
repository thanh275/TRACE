import json
import unittest
from engine import comparison

class Compare(unittest.TestCase):
    def test_fixed_cases_and_tools(self):
        seed=2108
        cases=comparison.cases(seed)
        self.assertTrue(len(cases)>=10)
        self.assertNotEqual(cases,comparison.cases(seed+1))
        trace=[]
        def respond(query,schema,cap):
            sample=json.loads(query.split("\n")[-1])
            self.assertNotIn("key",query)
            trace.append(sample)
            key={v:k for k,v in comparison.LABELS.items()}
            return json.dumps({r["id"]:key[r["answer"]] for r in cases}),dict(version="v1",tokens=50,elapsed=.5)
        report=comparison.compare(seed,"Giữ mức dừng theo đỉnh.",lambda:False,respond)
        self.assertFalse(report["deployable"])
        self.assertEqual(len(trace),3)
        self.assertTrue(all(x["cases"]==trace[0]["cases"] for x in trace))
        self.assertFalse(trace[0]["memory"])
        self.assertTrue(trace[1]["memory"])
        self.assertFalse(trace[1]["tools"])
        self.assertTrue(trace[2]["tools"])
        self.assertTrue(all(x["correct"]==len(cases) for x in report["variants"]))

    def test_partial_never_passes(self):
        with self.assertRaises(ValueError):
            comparison.compare(1,"",lambda:False,lambda *a,**k:("{}",{"version":"v1"}))
        self.assertIsNone(comparison.compare(2,"",lambda:True))
