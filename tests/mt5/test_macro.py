"""US release archive tests use only synthetic data, UTC and isolated databases."""
from pathlib import Path
from unittest.mock import patch
import datetime as dt
import sqlite3
import tempfile
import unittest
from engine import macro

def utc(s):
    return int(dt.datetime.fromisoformat(s).replace(tzinfo=dt.timezone.utc).timestamp())

NOW=utc("2026-12-22T17:00")
FED=b"""<p class="article__time">September 17, 2025</p><h3 class="title">Federal Reserve issues FOMC statement</h3>
<p class="releaseTime">For release at 2:00 p.m. EDT</p><p>The Committee decided to lower the target range
 for the federal funds rate by 1/4 percentage point to 4 to 4-1/4 percent.</p>"""
def bea(day="10",extra=""):
    def tr(month,num,title):
        return f"""<tr class="scheduled-releases-type-press">
        <td class="scheduled-date no-wrap"><div class="release-date">{month} {num}</div>
        <small class="text-muted">8:30 AM</small></td>
        <td class="release-title extra">{title}</td></tr>"""
    return ('<table id="release-schedule-table"><tr><th>Year 2026</th></tr>'+
        tr("January",day,"Gross Domestic Product, fourth quarter")+
        tr("October","1","Personal Income and Outlays, August 2026")+extra+"</table>").encode()

ICS=b"""BEGIN:VCALENDAR\r
BEGIN:VEVENT\r
UID:sample-1\r
DTSTART;TZID=America/New_York:20260112T083000\r
SUMMARY:Consumer Price Index for\r
  December 2025\r
END:VEVENT\r
END:VCALENDAR\r
"""

class PublicArchive(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.home=Path(t.name).resolve()
        self.store=macro.Archive(self.home)
        self.addCleanup(self.store.close)

    def test_fed_time_action_and_origin(self):
        key="fed:20250917a"
        rows=macro.parse(key,FED,NOW)
        row=rows[0]
        self.assertEqual((row["when"],row["kind"],row["action"]),(utc("2025-09-17T18:00"),"FOMC","lower"))
        self.assertTrue(row["released"])
        self.assertEqual(macro.source(key)[0],"www.federalreserve.gov")
        for invalid in [FED.replace(b"EDT",b"EST"),FED.replace(b"FOMC statement",b"speech"),
                        FED.replace(b"17, 2025",b"18, 2025"),FED.replace(b"2:00",b"22:00")]:
            with self.assertRaises(ValueError):
                macro.parse(key,invalid,NOW)
        with self.assertRaises(ValueError):
            macro.parse(key,FED,utc("2025-09-17T17:30"))

    def test_schedule_separates_timezone_and_announcement(self):
        rows=macro.parse("bea",bea(),NOW)
        self.assertEqual([r["when"] for r in rows],[utc("2026-01-10T13:30"),utc("2026-10-01T12:30")])
        self.assertFalse(any(r["released"] for r in rows))
        self.assertEqual([r["kind"] for r in rows],["GDP","PCE"])
        for bad in [bea().replace(b"8:30 AM",b""),bea().replace(b"January",b"Month"),
                    bea().replace(b"2026",b"2022"),bea()+bea(),b""]:
            self.assertRaises(ValueError,macro.parse,"bea",bad,NOW)

    def test_revision_does_not_rewrite_history_or_expose_earlier(self):
        db=self.store
        self.assertEqual(db.ingest("bea",bea(),NOW),2)
        self.assertEqual(db.ingest("bea",bea(),NOW+1),0)
        self.assertEqual(db.ingest("bea",bea("11"),NOW+2),1)
        self.assertEqual(db.events(NOW-1),[])
        self.assertEqual(db.events(NOW+1)[0]["when"],utc("2026-01-10T13:30"))
        self.assertEqual(db.events(NOW+2)[0]["when"],utc("2026-01-11T13:30"))
        self.assertEqual(db.status(NOW+3)["revisions"],1)
        self.assertRaises(ValueError,db.ingest,"bea",bea("15"),NOW)
        self.assertEqual(len(db.events(NOW+5)),2)
        self.assertFalse((self.home/"journal.sqlite").exists())

    def test_bls_unfold_and_dst_are_strict(self):
        r=macro.parse("bls",ICS,NOW)[0]
        self.assertEqual((r["when"],r["kind"]),(utc("2026-01-12T13:30"),"CPI"))
        for blob in (ICS.replace(b"America/New_York",b"Europe/Berlin"),
                ICS.replace(b"20260112T083000",b"20260308T023000"),ICS.replace(b"20260112T083000",b"20261101T013000"),
                ICS.replace(b"END:VCALENDAR",b""),ICS.replace(b"UID:",b"RRULE:COUNT=3\r\nUID:")):
            self.assertRaises(ValueError,macro.parse,"bls",blob,NOW)

    def test_remote_address_is_never_an_input_url(self):
        for key in ("https://localhost/a","fed:20250917a?key=abc","fed:20250231a","bea:../../bad"):
            with self.assertRaises(ValueError):
                macro.source(key)
        raw=b"""<a href="https://elsewhere/news">HTML</a>
        <a href="/newsevents/pressreleases/monetary20250917a.htm">HTML</a>
        <a href="/newsevents/pressreleases/monetary20250917a1.htm">Implementation</a>
        <a href="/newsevents/pressreleases/monetary20250917b.htm">Statement on other policy</a>"""
        self.assertEqual(macro.links(raw,NOW),["fed:20250917a"])
        self.assertRaises(ValueError,macro.links,b"<html>Denied</html>",NOW)

    def test_denied_source_stops_and_does_not_erase_records(self):
        db=self.store
        db.ingest("bls",ICS,NOW)
        db.failure("bls",403,NOW+1)
        self.assertFalse(db.due("bls",NOW+86400*45))
        self.assertEqual(len(db.events(NOW+2)),1)
        self.assertEqual(db.status(NOW+2)["feeds"]["bls"]["error"],403)


    def sample_bars(self,stamp,zone):
        self.store.ingest("fed:20250917a",FED,NOW)
        for name in ("market","reference","journal"):
            db=sqlite3.connect(self.home/(name+".sqlite"))
            self.addCleanup(db.close)
            with db:
                if name=="market":
                    db.execute("CREATE TABLE bars(src TEXT,t INTEGER,c REAL)")
                    db.executemany("INSERT INTO bars VALUES('demo',?,?)",
                                   [(stamp+zone+60*i,2000+i) for i in range(-61,60)])
                if name=="reference":
                    db.execute("CREATE TABLE minutes(t INTEGER,c REAL)")
                    db.execute("CREATE TABLE disputes(channel TEXT)")
                    db.executemany("INSERT INTO minutes VALUES(?,?)",
                                   [(stamp+60*i,2000+2*i) for i in range(-61,60)])
                if name=="journal":
                    db.execute("""CREATE TABLE releases(src TEXT,uid TEXT,seq INTEGER,scheduled INTEGER,
                                  stamp INTEGER,exact INTEGER,code TEXT,title TEXT)""")
                    db.execute("INSERT INTO releases VALUES('demo','a',1,?,?,1,'fomc-statement','')",(stamp,NOW))
            setattr(self,name,db)

    def test_real_time_boundaries_with_broker_offset(self):
        t,zone=utc("2025-09-17T18:00"),7200
        self.sample_bars(t,zone)
        report=lambda end=3600,at=NOW,ref=True:macro.measure(self.home,"demo",t+zone+end,zone,at,ref)
        self.assertEqual(report(at=NOW-1)["eligible"],0)
        self.assertEqual(report(3599)["eligible"],0)
        self.assertEqual(report()["paired"],1)
        self.assertEqual(report()["same_time"],1)
        self.assertFalse(report()["deployable"])
        item=report()["items"][0]
        self.assertEqual(item["exness"],dict(before=60,m5=5,m15=15,h1=60))
        self.assertEqual(item["dukascopy"]["m15"],30)
        self.assertIsNone(report(ref=False)["items"][0]["dukascopy"])
        with self.journal:
            self.journal.execute("INSERT INTO releases VALUES('demo','a',2,?,?,1,'fomc-statement','')",(t+60,NOW+1))
        self.assertEqual(report()["same_time"],1)
        self.assertEqual(report(at=NOW+1)["same_time"],0)
        with self.reference:
            self.reference.execute("INSERT INTO disputes VALUES('ticks')")
        self.assertFalse(report()["has_reference"])
        self.assertEqual(report()["paired"],0)
        with self.market:
            self.market.execute("DELETE FROM bars WHERE t=?",(t+zone+600,))
        self.assertEqual(report()["complete"],0)
        self.assertIsNone(macro.measure(self.home,"demo",t+zone+3600,zone,NOW,False,lambda:True))
        self.assertIsNone(macro.measure(self.home,"other",t+zone+3600,zone,NOW))
        self.assertRaises(ValueError,macro.measure,self.home,"demo",t+zone+3600,zone+1,NOW)

    def test_one_snapshot_for_overlapping_releases(self):
        t=utc("2026-01-12T13:30")
        self.sample_bars(t,0)
        self.store.ingest("bls",ICS,NOW)
        self.store.ingest("bea",bea("12"),NOW)
        summary=macro.measure(self.home,"demo",t+3600,0,NOW)
        self.assertEqual((summary["eligible"],summary["complete"],summary["overlap"]),(1,1,1))
        self.assertEqual(summary["groups"],{})
        self.assertEqual(summary["items"][0]["qty"],2)
        self.assertEqual(summary["items"][0]["series"],"overlap")

    def test_worker_consent_revocation_and_failure(self):
        from concurrent.futures import Future
        from types import SimpleNamespace as Obj
        from unittest.mock import Mock
        a=Obj(home=self.home,offline=False,settings=dict(web=False,research=True),
            machine={"ac":True},available_space=True,account=dict(connected=True),read_error=None,
            info=dict(bars=1000),d=dict(enabled=False,pending=False,exposure=[],locks=[]),
            src="demo",offset=0,control=Obj(broken=False),reference=Obj(usable=lambda:False),
            j=Obj(archive=Mock()),feed_worker=Mock(),_rows=lambda *args,**k:[[i*60] for i in range(1000)])
        m=macro.Monitor()
        self.addCleanup(m.close)
        with patch("engine.safeio.APP_HOME",self.home):
            m.tick(a,NOW)
            self.assertIsNone(m.store)
            a.settings["web"]=True
            a.feed_worker.submit.return_value=Future()
            m.tick(a,NOW)
            a.feed_worker.submit.assert_called_once_with(macro.download,"bea")
            first=m.future
            a.settings["research"]=False
            m.tick(a,NOW+1)
            self.assertTrue(first.cancelled())
            self.assertFalse(m.view(a)["active"])
            a.settings["research"]=True
            a.feed_worker.submit.return_value=Future()
            m.tick(a,NOW+60)
            m.future.set_result((200,bea()))
            a.feed_worker.submit.return_value=Future()
            m.tick(a,NOW+61)
            self.assertEqual(m.view(a)["total"],2)
            self.assertEqual(a.feed_worker.submit.call_args.args[:4],(macro.measure,self.home,"demo",550*60))
            m.future.set_result({"complete":1})
            m.tick(a,NOW+62)
            self.assertEqual(m.view(a)["report"]["complete"],1)
            a.src="other"
            self.assertIsNone(m.view(a)["report"])
            a.d["enabled"]=True
            m.tick(a,NOW+63)
            self.assertFalse(m.view(a)["active"])
            a.d["enabled"]=False
            with patch.object(m.store,"pick",side_effect=OSError("storage")) as fail:
                m.tick(a,NOW+121)
                m.tick(a,NOW+122)
                fail.assert_called_once()
                self.assertTrue(m.view(a)["warning"])
            m.close()
            m.store=None
            with patch.object(macro,"Archive",side_effect=OSError("storage")) as init:
                m.tick(a,NOW+421)
                m.tick(a,NOW+422)
                init.assert_called_once()
