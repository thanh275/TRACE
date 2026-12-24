import unittest
from engine.lab import trial, discovery, LabError
from sample import series
from time import monotonic


class LabChecks(unittest.TestCase):
    def setUp(self):
        self.rows=list(series(180))

    def test_scope_and_discovery(self):
        code="return bars.map(row=>row[4]-row[1]);"
        data=discovery(code,self.rows)
        self.assertTrue(data["positive"] and data["negative"])
        self.assertFalse(data["deployable"])
        self.assertEqual(trial("return bars.map(b=>typeof process==='undefined' && typeof fetch==='undefined' && typeof require==='undefined' ? 1 : 0);",self.rows),[1]*180)
        for x in ("return require('fs');","return bars.map(()=>NaN);","return [0];","return fetch('x')","broken ;( "):
            with self.subTest(x=x), self.assertRaises(LabError):
                trial(x,self.rows)

    def test_09_bound(self):
        started=monotonic()
        with self.assertRaises(LabError):
            trial("while (true) {}", self.rows,timeout=.15)
        self.assertLess(monotonic()-started,1.5)
        with self.assertRaises(LabError):
            trial(" "*20000+"return [];",self.rows)

    def test_10_future(self):
        with self.assertRaises(LabError):
            discovery("return bars.map(b=>bars[bars.length-1][4]-b[4]);",self.rows)

    def test_no_cross_experiment_state(self):
        trial("globalThis.cache=42;return bars.map(b=>1);",self.rows)
        self.assertEqual(trial("return bars.map(b=>globalThis.cache||0);",self.rows)[0],0)

    def test_slow_start_large_stdin(self):
        from engine.lab import LAB
        from pathlib import Path
        import tempfile
        import sys
        with tempfile.TemporaryDirectory() as temp:
            launcher=Path(temp).resolve()/"slow-start"
            launcher.write_text("#!"+sys.executable+" -I\nimport os,time\ntime.sleep(.11)\n"+
                          "path="+repr(str(LAB))+"\nos.execv(path,[path])\n")
            launcher.chmod(0o700)
            rows=list(series(3000))
            self.assertEqual(len(trial("return bars.map(b=>b[4]);",rows,timeout=1.5,binary=launcher)),3000)
            with self.assertRaisesRegex(LabError,"hủy"):
                trial("while(true){}",rows,cancelled=lambda:True)
