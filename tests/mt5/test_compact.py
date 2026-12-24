import copy
import unittest
from unittest.mock import patch
from engine import compact, learning, lab
from sample import aligned


class IsolatedTraining(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bars=list(aligned(760,1800000000))

    def test_lab_fit_matches_independent_math_and_respects_cutoff(self):
        source="close-open"
        p,trace=compact.train(self.bars[:500],source,None,lambda:False)
        self.assertEqual(p["kind"],"compact")
        self.assertEqual(p["trained"],self.bars[499][0])
        self.assertEqual(p["dataset"],trace["sample"])
        self.assertGreater(trace["labels"],300)
        self.assertTrue(compact.verified(p,self.bars[:500],trace))
        self.assertFalse(compact.verified(p,self.bars[:499],trace))
        self.assertEqual(learning.scores(p,self.bars)[:510],learning.scores(p,self.bars[:510]))
        self.assertTrue(any(abs(x)>.01 for x in learning.scores(p,self.bars)))
        other=copy.deepcopy(p)
        other["weights"][0]+=1
        self.assertFalse(compact.verified(other,self.bars[:500],trace))
        self.assertNotIn("experiment",p)
        with patch("engine.lab.trial",side_effect=AssertionError("Live signal called lab")):
            self.assertTrue(compact.verified(p,self.bars[:500],trace))

    def test_cancel_and_invalid_numeric_output_are_rejected(self):
        with self.assertRaises(lab.LabError):
            compact.train(self.bars,"close-open",None,lambda:True)
        with patch("engine.lab.trial",return_value=[.2]*len(self.bars)):
            with self.assertRaises(lab.LabError):
                compact.train(self.bars,"close-open",None,lambda:False)
