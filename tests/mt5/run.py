"""Run from project root with /usr/bin/python3 -ISB tests/mt5/run.py."""
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "apps" / "mt5"))
suite = unittest.defaultTestLoader.discover(str(HERE), pattern="test_" + (sys.argv[1] if len(sys.argv)>1 else "*") + ".py")
if suite.countTestCases() == 0:
    sys.exit("No tests discovered")
r = unittest.TextTestRunner(verbosity=1).run(suite)
sys.exit(0 if r.wasSuccessful() else 1)
