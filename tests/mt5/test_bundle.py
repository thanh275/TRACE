"""Package updates in temporary directories only, never the installed application."""
import fcntl
import plistlib
import runpy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
build=runpy.run_path(str(ROOT/"scripts/mt5-bundle.py"))
replace=build["replace_app"]
stopped=build["stopped_engine"]


class Release(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=ROOT/".work/mt5")
        self.addCleanup(self.tmp.cleanup)
        self.dir=Path(self.tmp.name)
        assert self.dir.resolve()==self.dir
        patcher=patch.dict(replace.__globals__,WORK=self.dir)
        patcher.start()
        self.addCleanup(patcher.stop)

    def fixture(self,name,version,identity="example.trace.test"):
        bundle=self.dir/(name+".app")
        info=bundle/"Contents"/"Info.plist"
        info.parent.mkdir(parents=True)
        info.write_bytes(plistlib.dumps(dict(CFBundleIdentifier=identity)))
        (bundle/"build").write_text(version)
        return bundle

    def test_running_engine_prevents_replacement(self):
        lock=self.dir/"instance.lock"
        with lock.open("xb") as active:
            fcntl.flock(active,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with self.assertRaisesRegex(SystemExit,"đang hoạt động"):
                with stopped(lock):
                    self.fail("Should not enter update")
        with stopped(lock):
            self.assertTrue(lock.exists())
        link=self.dir/"not_a_lock"
        link.symlink_to(lock)
        with self.assertRaises(SystemExit):
            with stopped(link):
                self.fail("Should reject link")

    def test_only_replace_validated_bundle_and_preserve_last(self):
        app=self.fixture("ready","new")
        old=self.fixture("active","old")
        other=self.fixture("unrelated","unrelated","example.other")
        with self.assertRaises(SystemExit):
            replace(app,other,"example.trace.test")
        self.assertEqual((other/"build").read_text(),"unrelated")
        replace(app,old,"example.trace.test")
        self.assertEqual((old/"build").read_text(),"new")
        self.assertEqual((self.dir/"active-previous.app"/"build").read_text(),"old")

    def test_rename_error_rolls_back(self):
        app=self.fixture("staged","new")
        old=self.fixture("active","old")
        original=Path.rename
        def rename(p,dest):
            if p==app:
                raise OSError("simulated interruption")
            return original(p,dest)
        with patch.object(Path,"rename",rename),self.assertRaises(OSError):
            replace(app,old,"example.trace.test")
        self.assertEqual((old/"build").read_text(),"old")
        self.assertEqual((app/"build").read_text(),"new")
