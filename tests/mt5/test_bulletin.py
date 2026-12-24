"""Synthetic public releases only. No downloads and no trade commands."""
import tempfile
import unittest
from pathlib import Path
from engine import macro,bulletin
from test_macro import NOW, FED, utc, bea

LABEL="Personal Income and Outlays, September 2026"
PATH="/news/2026/personal-income-and-outlays-september-2026"
KEY="press:"+PATH
PAGE=bea().replace(b"Personal Income and Outlays, August 2026",
    ('<a href="'+PATH+'">'+LABEL+'</a>').encode())
DATA=('''<h1>News Release</h1><h1>'''+LABEL+'''</h1>
<div class="field field--name-field-release-date original">EMBARGOED UNTIL RELEASE AT 8:30 a.m. EDT, Thursday, October 1, 2026</div>
<div class="field field--name-body main"><p>From the preceding month, the <a>PCE price index</a> for September
 increased 0.2 percent. Excluding food and energy, the PCE price index increased 0.3 percent.</p>
 <p>From one year ago, the PCE price index increased 2.0 percent.</p></div>''').encode()


class Published(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.home=Path(t.name).resolve()
        self.archive=macro.Archive(self.home)
        self.addCleanup(self.archive.close)
        self.db=self.archive.db

    def test_report_links_and_source_restrictions(self):
        self.assertEqual(macro.source(KEY),(macro.BEA,PATH))
        for bad in ["press:https://example.org/a","press:/news/2026/personal-income-and-outlays-../a",
                  KEY+"?url=example",KEY+"#a","press:/news/2026/other","press:/news/2015/gdp-old-data",
                  "press://www.bea.gov"+PATH,"press:/news/2026/gdp-/bad","press:/news/2026/gdp-%2F"]:
            self.assertRaises(ValueError,macro.source,bad)
        self.assertRaises(ValueError,self.archive.ingest,KEY,DATA,NOW)
        self.archive.ingest("bea",PAGE.replace(PATH.encode(),b"https://example.org"+PATH.encode()),NOW)
        self.assertFalse(bulletin.pending(self.db,NOW))
        self.archive.ingest("bea",PAGE,NOW+1)
        self.assertEqual(bulletin.pending(self.db,NOW+1),[KEY])
        self.archive.failure(KEY,403,NOW+2)
        self.assertFalse(self.archive.due("bea",NOW+2*macro.DAY))
        self.assertTrue(self.archive.due("meetings",NOW+2*macro.DAY))

    def test_policy_boundaries_from_fraction_not_change(self):
        self.archive.ingest("fed:20250917a",FED,NOW)
        records=list(bulletin.results(self.db,NOW).values())
        self.assertEqual(len(records),1)
        self.assertEqual((records[0]["low"],records[0]["high"]),(4,4.25))
        self.assertIsNone(bulletin.rate_range("The investor expected a target range for the federal funds rate at 2 to 3 percent."))
        self.assertIsNone(bulletin.rate_range(FED.decode().replace("4-1/4","3")))
        self.assertIsNone(bulletin.rate_range(FED.decode()+FED.decode().replace("4-1/4","4-1/2")))
        self.assertEqual(bulletin.rate_range(FED.decode().replace("4-1/4","4‑1/4"))["high"],4.25)
        self.assertEqual(self.archive.status(NOW)["figures"],{"BEA":0,"Fed":1})
        self.assertEqual(bulletin.results(self.db,NOW-1),{})

    def test_never_count_two_vintages_or_promote_early(self):
        self.archive.ingest("bea",PAGE,NOW)
        self.assertEqual(self.archive.status(NOW)["unread"],1)
        self.assertEqual(self.archive.ingest(KEY,DATA,NOW+1),1)
        self.assertEqual(self.archive.ingest(KEY,DATA,NOW+2),0)
        self.assertFalse(bulletin.results(self.db,NOW))
        values=lambda t:list(bulletin.results(self.db,t).values())
        edited=DATA.replace(b"increased 0.2",b"decreased 0.4")
        self.assertEqual(self.archive.ingest(KEY,edited,NOW+3),1)
        self.assertEqual(values(NOW+2)[0]["value"],.2)
        self.assertEqual(values(NOW+3)[0]["value"],-.4)
        self.assertEqual(self.archive.status(NOW+4)["unread"],0)
        self.assertEqual(self.archive.status(NOW+4)["figures"]["BEA"],1)
        self.assertEqual(self.db.execute("SELECT count(*) FROM published").fetchone()[0],2)
        # If BEA changes the release date, the earlier reading may not follow it.
        self.archive.ingest("bea",PAGE.replace(b"October 1",b"October 2"),NOW+5)
        self.assertEqual(values(NOW+5),[])
        self.assertEqual(values(NOW+4)[0]["known"],NOW+3)
        self.assertFalse((self.home/"market.sqlite").exists())
        self.assertFalse((self.home/"journal.sqlite").exists())

    def test_wrong_period_title_embargo_clock_and_bound_are_not_numbers(self):
        self.archive.ingest("bea",PAGE,NOW)
        for old,new in [(b"8:30",b"8:31"),(b"EDT",b"EST"),(b"Thursday",b"Monday"),
                     (b"for September",b"for August"),(b"September 2026",b"September 2025"),
                     (b"0.2 percent",b"less than 0.2 percent"),(b"preceding month",b"prior year")]:
            self.assertRaises(ValueError,self.archive.ingest,KEY,DATA.replace(old,new),NOW+2)
        self.assertEqual(bulletin.results(self.db,NOW+2),{})
        self.assertFalse(bulletin.pending(self.db,utc("2026-10-01T12:29")))

    def test_units_directions_and_periods(self):
        import datetime
        pub=datetime.datetime(2026,11,25)
        gdp="Real gross domestic product (GDP) decreased at an annual rate of 1.5 percent in the third quarter of 2026."
        title="GDP (Second Estimate) and Corporate Profits, 3rd Quarter 2026"
        value=bulletin.headline(gdp,"GDP",title,pub)
        self.assertEqual((value["edition"],value["value"],value["period"]),("second",-1.5,"2026-Q3"))
        self.assertRaises(ValueError,bulletin.headline,gdp,"GDP",title.replace("3rd","1st"),pub)
        trade="The goods and services deficit was $31.7 billion in October, compared with $9.2 billion in September."
        title="U.S. International Trade in Goods and Services, October 2026"
        self.assertEqual(bulletin.headline(trade,"TRADE",title,pub)["value"],-31.7)
        self.assertEqual(bulletin.headline(trade.replace("deficit","surplus"),"TRADE",title,pub)["value"],31.7)
        self.assertRaises(ValueError,bulletin.headline,trade,"TRADE",title.replace("October","September"),pub)
        self.assertRaises(ValueError,bulletin.headline,DATA.decode(),"PCE",LABEL.replace("September","August and September"),pub)

    def test_ignore_future_events_and_dual_article_types(self):
        self.archive.ingest("bea",PAGE,utc("2026-09-01T11:00"))
        self.assertFalse(bulletin.pending(self.db,NOW))
        self.archive.ingest("bea",PAGE,NOW)
        self.assertTrue(bulletin.pending(self.db,NOW))
        self.assertIsNone(bulletin.report_link(PAGE.decode(),dict(title="Annual Update",kind="TRADE")))
        self.assertIsNone(bulletin.report_link(PAGE.decode(),dict(title="GDP",kind="GDP",when=NOW)))
