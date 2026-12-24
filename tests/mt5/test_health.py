import unittest
from engine import qwen

class Watchdog(unittest.TestCase):
    def setUp(self):
        self.watch=qwen.Health()
        self.info=dict(name=qwen.MODEL,version="a"*64,ready=True)

    def test_13_catalog_not_inference(self):
        w=self.watch
        self.assertTrue(w.blocker(self.info,100))
        w.success(self.info["version"],100)
        self.assertIsNone(w.blocker(self.info,101))
        self.assertTrue(w.blocker(dict(self.info,version="b"*64),101))
        self.assertTrue(w.blocker(dict(self.info,ready=False),101))
        self.assertTrue(w.blocker(self.info,1000))

    def test_13_slow_chat_and_recovery(self):
        w=self.watch
        w.success(self.info["version"],100)
        w.start("chat",110)
        self.assertIsNone(w.blocker(self.info,111))
        self.assertTrue(w.blocker(self.info,141))
        w.finish("chat",False,142)
        self.assertTrue(w.blocker(self.info,145))
        w.success(self.info["version"],151)
        self.assertIsNone(w.blocker(self.info,152))
        w.start("model",152)
        self.assertTrue(w.blocker(self.info,160))

    def test_13_no_probe_spam(self):
        w=self.watch
        self.assertTrue(w.due(self.info,100))
        w.start("probe",101)
        self.assertFalse(w.due(self.info,111))
        w.finish("probe",False,112)
        self.assertFalse(w.due(self.info,113))
        self.assertTrue(w.due(self.info,180))
        w.success(self.info["version"],190)
        self.assertFalse(w.due(self.info,210))
        self.assertTrue(w.due(self.info,900))
