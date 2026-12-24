import tempfile
import unittest
from pathlib import Path
from engine.journal import Journal, Memory, Archive, Damaged, QUOTA
from engine.safeio import atomic


class StoreChecks(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir=Path(t.name).resolve()
        self.j=Journal(self.dir)
        self.addCleanup(self.j.close)

    def test_10_single_use(self):
        self.assertTrue(self.j.reserve("X",1,10,"one"))
        self.assertFalse(self.j.reserve("X",1,10,"two"))
        self.assertFalse(self.j.reserve("X",10,21,"three"))
        self.assertTrue(self.j.reserve("X",11,21,"four"))
        self.assertTrue(self.j.reserve("Y",1,10,"one"))

    def test_15_forget_does_not_touch_evidence(self):
        mem=Memory(self.dir)
        self.addCleanup(mem.close)
        ident=mem.add("owner","Thử theo dõi vàng")
        self.j.event("notice","Đã thử",{"id":1})
        self.assertEqual(len(mem.find("VÀNG")),1)
        mem.edit(ident,"Nghiên cứu vàng")
        self.assertNotIn("Thử",mem.brief())
        mem.forget(ident)
        self.assertEqual(mem.find("vàng"),[])
        self.assertNotIn("vàng",mem.brief())
        self.assertEqual(self.j.events()[0]["title"],"Đã thử")

    def test_08_damaged_fence(self):
        self.j.save_control({"peak":12345,"locked":True})
        self.assertTrue(self.j.control()["locked"])
        p=self.dir/"safety.json"
        p.write_bytes(b'{"peak":1}')
        with self.assertRaises(Damaged):
            self.j.control()
        with self.assertRaises(Damaged):
            self.j.save_control({"peak":0,"locked":False})

    def test_16_archive(self):
        a=Archive(self.dir)
        blob={"hello":"dữ liệu"*4000}
        key=a.store(blob)
        self.assertEqual(a.store(blob),key)
        self.assertEqual(a.load(key),blob)
        self.assertEqual(a.quota,10**12)
        outside=self.dir/"other"
        outside.write_bytes(b'x')
        scratch=a.scratch/"data.part"
        scratch.write_bytes(b'x'*100)
        link=a.scratch/"link.part"
        link.symlink_to(outside)
        a.sweep(max_age=-1)
        self.assertFalse(scratch.exists())
        self.assertTrue(outside.exists())
        self.assertEqual(a.load(key),blob)
        with self.assertRaises((OSError,ValueError)):
            Archive(self.dir,quota=100).store(blob)
        with self.assertRaises(ValueError):
            a.load("../../secret")

    def test_13_budget_refresh_never_blocks_order_thread(self):
        import threading,time
        from concurrent.futures import ThreadPoolExecutor
        from unittest.mock import patch
        a=Archive(self.dir)
        a.store({"old":True})
        # First measurement only. Normal periodic scans must work even if I/O stalls.
        start=a.usage(True)
        entered=threading.Event()
        release=threading.Event()
        def slow():
            entered.set()
            release.wait(timeout=2)
            return prior
        prior=a.measure_tree()
        with ThreadPoolExecutor(1) as pool, patch.object(a,"measure_tree",side_effect=slow):
            a.scan_with(pool)
            a._clock=time.monotonic()-31
            try:
                current=a.usage()
                self.assertTrue(entered.wait(timeout=1))
                self.assertEqual(current,start)
                self.assertFalse(a._scan.done())
                a.check(1024)
                r=a.store({"new":True})
                extra=a.path(r).stat().st_size
                (self.dir/"market.sqlite").write_bytes(b"x"*10000)
                self.assertGreaterEqual(a.usage(),start+extra+10000)
                a._clock=time.monotonic()-95
                with self.assertRaises(OSError):
                    a.check()
            finally:
                release.set()
            self.assertEqual(a._scan.result(timeout=1),prior)
            self.assertGreaterEqual(a.usage(),start+extra+10000)
            a.check()

    def test_16_restore_preserves_locks(self):
        self.j.save_control({"pause":True,"halt":True,"peak":100})
        receipt=self.j.checkpoint()
        self.assertTrue(self.j.verify_backup(receipt))
        self.j.save_control({"pause":True,"halt":True,"peak":110})
        self.assertFalse(self.j.can_restore(receipt))
        self.assertEqual(self.j.control()["peak"],110)

    def test_26_owner_first(self):
        low=self.j.task("Tự học",owner=False)
        high=self.j.task("Nghiên cứu khác",owner=True)
        self.assertEqual(self.j.next_task()["id"],high)
        self.j.progress(high,"waiting","Thiếu chuỗi mới",40)
        self.assertEqual(self.j.next_task()["id"],low)

    def test_16_immutable_snapshot_survives_lost_primary_objects(self):
        from engine.safety import Safety
        from engine.snapshots import Snapshots
        from engine.safeio import digest, canonical
        import json
        s=Safety(self.j)
        s.data.update(peak=12000.,lifetime_peak=12000.,paused=True)
        s.lock("drawdown")
        s.persist()
        k=self.j.archive.store({"evidence":"article-unchanged"})
        self.j.db.execute("INSERT INTO articles VALUES(?,?,?,?,?,?,?)",("1",12,11,"source","title",k,"example"))
        k2=self.j.archive.store({"evidence":"incident"})
        self.j.event("incident","Lý do khóa",{},k2)
        r=self.j.checkpoint()
        self.assertEqual(r["objects"],2)
        first=list((self.dir/"backups"/"pages").glob("*/*.z"))
        self.assertTrue(first)
        self.j.checkpoint()
        self.assertEqual(first,list((self.dir/"backups"/"pages").glob("*/*.z")))
        self.j.archive.path(k).unlink()
        self.j.archive.path(k2).unlink()
        self.assertTrue(self.j.verify_backup(r,drill=True))
        self.assertTrue(self.j.can_restore(r))
        self.assertFalse(self.j.archive.path(k).exists())
        self.assertEqual(self.j.control()["locks"],["drawdown"])
        self.assertFalse(list(self.j.archive.scratch.iterdir()))
        # A divergent copy with the same sequence number must never be eligible.
        f=self.j.get("safety")
        f["data"].update(peak=14000.)
        f["hash"]=digest([f["seq"],f["data"]])
        self.j.put("safety",f)
        atomic(self.j.fence,canonical(f))
        self.assertFalse(self.j.can_restore(r))
        self.assertFalse(self.j.verify_backup(dict(r,file="../wrong")))
        self.assertFalse(self.j.verify_backup(dict(r,seq=r["seq"]+1)))
        snaps=Snapshots(self.dir,QUOTA)
        snaps.mirror.path(k).write_bytes(b"damaged")
        self.assertFalse(self.j.verify_backup(r,drill=True))
        self.assertEqual(self.j.control()["peak"],14000.)

    def test_16_worker_and_interrupted_snapshot(self):
        from concurrent.futures import ThreadPoolExecutor
        n=self.j.task("Giữ tiến độ")
        self.j.progress(n,"running","Đang xử lý",40)
        with ThreadPoolExecutor(1) as pool:
            r=pool.submit(self.j.checkpoint).result(timeout=5)
            self.assertTrue(self.j.verify_backup(r,drill=True))
            self.assertEqual(self.j.tasks()[0]["state"],"running")
            with self.assertRaises(InterruptedError):
                pool.submit(self.j.checkpoint,lambda:True).result(timeout=3)
        obj=next((self.dir/"backups"/"pages").glob("*/*.z"))
        obj.write_bytes(b"damaged")
        self.assertFalse(self.j.verify_backup(r))
        self.assertFalse(list(self.j.archive.scratch.iterdir()))
        self.assertEqual(self.j.tasks()[0]["progress"],40)
