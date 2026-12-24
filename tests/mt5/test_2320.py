"""MT5 login changes, isolated from the Demo order path."""
import unittest
from unittest import mock
from sample import account, frame, ACCOUNT
import test_app


class AccountSwitch(unittest.TestCase):
    def setUp(self):
        f=self.f=test_app.Integration()
        self.addCleanup(f.doCleanups)
        f.setUp()
        self.app=f.a

    def monitor(self,mode="real",**changes):
        fields=dict(time=self.f.t,state="monitor",mode=mode,alias="ab"*16,
                    server="Other Broker – 台北",currency="JPY",positions=2,orders=1)
        fields.update(changes)
        frame(self.f.e,"status",["status","21.1",*fields.values()])

    def test_demo_real_demo_does_not_reuse_old_files(self):
        f=self.f
        f.setup_feed()
        a=self.app
        src=a.src
        self.monitor()
        a.observe()
        view=a.state()
        self.assertIsNone(view["account"])
        self.assertIsNone(a.guard)
        self.assertEqual(view["monitor"],dict(environment="real",alias="ABABABAB",
            server="Other Broker – 台北",currency="JPY",positions=2,orders=1,utc=f.t,reason="monitor"))
        self.assertFalse(view["safety"]["active"])
        self.assertEqual(src,a.src)
        account(f.e,f.t)
        a.observe()
        self.assertIsNone(a.state()["monitor"])
        self.assertEqual(a.account["source"],src)
        self.assertFalse(any((f.e/name).exists() for name in ("permit.tsv","intent.tsv","manage.tsv")))

    def test_unknown_invalid_or_stale_cannot_reuse_login(self):
        for bad in [dict(mode="contest"),dict(alias=ACCOUNT+"1"),dict(positions=-1),
                    dict(server="bad\tname"),dict(time=self.f.t-6),dict(time=self.f.t+5)]:
            self.monitor("demo")
            self.app.observe()
            self.assertEqual(self.app.monitor["environment"],"demo")
            self.monitor(**bad)
            self.app.observe()
            self.assertIsNone(self.app.monitor)
            self.assertIsNone(self.app.account)

    def test_ready_must_match_reader_identity(self):
        f=self.f
        account(f.e,f.t)
        for uid in ("ab"*16,ACCOUNT):
            frame(f.e,"status",["status","21.1",f.t,"ready",uid])
            self.app.observe()
            self.assertEqual(self.app.account is not None,uid==ACCOUNT)

    def test_other_demo_cannot_inherit_approval(self):
        from engine.market import MonitorOnly
        f=self.f
        account(f.e,f.t)
        a=self.app.terminal.read_account(f.t)
        with mock.patch.dict(self.app.d,enabled=True,source="other"):
            with self.assertRaises(MonitorOnly) as ex:
                self.app._new_source(a)
            self.assertEqual(ex.exception.view["reason"],"switch")
            self.assertEqual(self.app.d["source"],"other")
