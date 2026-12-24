import base64
from contextlib import closing
import datetime as dt
import gzip
import os
import tempfile
import unittest
from pathlib import Path

from engine import frames, hypothesis, micro, replay, reference as r
from engine.market import Bridge, Market
from engine.safeio import digest
from sample import account
from test_micro import ticks, START

HOUR=r.HOUR
AT=START+5*HOUR


def never():
    return False


def hour_sample(hour,limit=7200):
    return [(t-hour,bid,ask,2.,1.) for t,_,bid,ask,_ in ticks(limit,hour)]


class LicensedReference(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.folder=self.root/"TraceXAU"
        self.folder.mkdir()
        self.home=self.root/"isolated"
        self.home.mkdir()
        account(self.root,ask=2500.02,bid=2500)
        self.a=Bridge(self.root).read_account()
        self.src=self.a["source"]
        self.k=replay.costs(dict(self.a,profile=frames.defaults()),dict(receipts=1,roundtrip_per_lot=2))

    def ingest(self,cancelled=never):
        return r.ingest(self.home,self.folder,AT,cancelled)

    def add_page(self,hour=START,records=None):
        page=r.pack(hour,AT,hour_sample(hour) if records is None else records)
        (self.folder/(str(hour)+".xau.gz")).write_bytes(page)
        with (self.folder/"pages.tsv").open("a") as f:
            f.write(f"{hour}\t{len(page)}\n")
        return page

    def add_event(self,kind,t,seen,info="info"):
        with (self.folder/"events.tsv").open("a") as f:
            fields=("id", "CPI · Gold",info,"test licence")
            f.write("\t".join((kind,str(seen),str(t),*(base64.b64encode(s.encode()).decode() for s in fields)))+"\n")

    def test_link_only_approved_local_files(self):
        link=r.Link(self.home)
        self.assertFalse(link.view()["enabled"])
        with self.assertRaises(ValueError):
            link.configure(str(self.folder))
        self.add_page(START,[])
        link.configure(str(self.folder))
        self.assertEqual(r.Link(self.home).path,self.folder)
        self.assertNotIn(str(self.folder),str(link.view()))
        self.assertFalse(link.usable())
        link.status=self.ingest()
        self.assertTrue(link.usable())
        self.assertEqual(link.status["empty"],1)
        self.assertEqual(link.status["ticks"],0)
        link.configure("")
        self.assertIsNone(r.Link(self.home).path)
        self.assertTrue((self.home/r.DATABASE).is_file())
        self.assertFalse((self.home/"market.sqlite").exists())
        (self.root/"second").mkdir()
        alias=self.root/"second"/"TraceXAU"
        alias.symlink_to(self.folder)
        with self.assertRaises(ValueError):
            link.configure(str(alias))
        (self.folder/"swfx.tsv").symlink_to(self.folder/"pages.tsv")
        self.assertEqual(self.ingest()["errors"],["swfx.tsv"])

    def test_resume_after_partial_file_and_replacement(self):
        one=[(0,2000,2000.02,0,0)]
        self.add_page(START,one)
        self.assertIsNone(self.ingest(lambda:True))
        self.assertEqual(self.ingest()["ticks"],1)
        self.assertEqual(self.ingest()["loaded"],0)
        idx=self.folder/"pages.tsv"
        idx.write_bytes(idx.read_bytes()+b"1234")
        self.assertFalse(self.ingest()["errors"])
        idx.write_bytes(b"x"*128)
        self.assertEqual(self.ingest()["errors"],["pages.tsv"])
        self.assertEqual(self.ingest()["ticks"],1)

    def test_csv_timezone_resume_and_conflicts(self):
        file=self.folder/"XAUUSD.csv"
        ts=lambda h:dt.datetime.fromtimestamp(h/1000,dt.timezone.utc).strftime("%d.%m.%Y %H:%M:%S")
        file.write_text("Gmt time,Ask,Bid,AskVolume,BidVolume\n"+
                      ts(START)+".001,2200.5,2200,1,2\n"+ts(START+2*HOUR)+".002,2201,2200.7,2,3\n")
        self.assertEqual(self.ingest()["ticks"],1)
        state=self.ingest()
        self.assertEqual((state["first"],state["last"],state["missing"]),(START,START+2*HOUR,1))
        self.assertEqual(self.ingest()["loaded"],0)
        self.add_page(START,[(1,2200,2200.5,2,1)])
        self.assertEqual(self.ingest()["conflicts"],0)
        self.add_page(START,[(1,2200,2200.7,2,1)])
        state=self.ingest()
        self.assertEqual((state["ticks"],state["conflicts"]),(2,1))
        with closing(r.open_db(self.home)) as db:
            marks=r.bars(db,AT//1000,point=.01)
            self.assertEqual(marks[0][6],50)
        with self.assertRaises(ValueError):
            r.compare(self.home,self.src,marks,self.k,None,0,[],never)
        with self.assertRaises(ValueError):
            r.walk(self.home,AT//1000,self.k,never)

    def test_labelled_bid_first_and_explicit_offset(self):
        file=self.folder/"XAUUSD.csv"
        stamp=dt.datetime.fromtimestamp(START/1000+7*3600,dt.timezone.utc).strftime("%d.%m.%Y %H:%M:%S")
        header="\ufeffLocal time;Bid;Ask;Bid Volume;Ask Volume\n"
        lines="".join(stamp+f".00{m} GMT+07:00;2300;2300.5;2;1\n" for m in range(6))
        file.write_text(header+lines)
        state=self.ingest()
        self.assertEqual((state["ticks"],state["first"],state["errors"]),(6,START,[]))
        with closing(r.open_db(self.home)) as db:
            self.assertEqual(db.execute("SELECT t,c,spread FROM minutes").fetchone(),(START//1000,2300,.5))
        self.assertEqual(self.ingest()["loaded"],0)
        file.write_text(header.replace("Bid;Ask","Ask;Bid")+lines)
        self.assertEqual(self.ingest()["errors"],["XAUUSD.csv"])

    def test_ambiguous_clocks_and_duplicate_price_columns_rejected(self):
        stamp="01.02.2025 08:00:00.123"
        base=r.tick_ms(stamp,False)
        self.assertEqual(r.tick_ms(stamp+" GMT-0500",True),base+5*HOUR)
        self.assertEqual(r.tick_ms(stamp+" UTC+05:30",True),base-11*HOUR//2)
        for local,suffix in [(True,""),(False," GMT+0700"),(True," GMT+1460"),(True," GMT+1500"),
                            (True," GMT+1401"),(True," UTC+0261"),(True," EET"),(True," CEST")]:
            self.assertRaises(ValueError,r.tick_ms,stamp+suffix,local)
        self.assertRaises(ValueError,r.csv_schema,b"Gmt time,Ask,Ask,AskVolume,BidVolume\n")
        self.assertRaises(ValueError,r.csv_schema,b"Time,Bid,Ask,AskVolume,BidVolume\n")

    def test_invalid_input_not_committed_or_used(self):
        path=self.folder/"XAUUSD.csv"
        path.write_text("Gmt time,Ask,Bid,AskVolume,BidVolume\n01.01.2025 12:00:00.001,1,20,1,1\n")
        self.assertEqual(self.ingest()["errors"],["XAUUSD.csv"])
        self.assertEqual(self.ingest()["hours"],0)
        self.add_page(START,[])
        os.link(self.folder/(str(START)+".xau.gz"),self.root/"linked")
        self.assertIn("pages.tsv",self.ingest()["errors"])
        self.assertEqual(self.ingest()["hours"],0)

    def test_reject_future_truncation_bad_order_and_extra_member(self):
        a=(5,2088.,2089.,1,1)
        good=r.pack(START,AT,[a,a])
        quotes=r.decode_page(good,START,AT)[1]
        self.assertEqual([v[1] for v in quotes],[0,1])
        for blob in (good+good,good[:-1],r.pack(START,AT,[a,(4,*a[1:])]),
                     r.pack(START,AT,[(0,2200,2100,1,1)]),r.pack(START,AT,[(0,float("nan"),2200,1,1)]),
                     r.pack(START,AT+5000,[a]),r.pack(START,AT,[(HOUR,*a[1:])]),gzip.compress(b"A"*(r.LIMIT+1))):
            with self.assertRaises(ValueError):
                r.decode_page(blob,START,AT)

    def test_sentiment_and_news_known_only_at_receipt(self):
        for i in range(3):
            self.add_page(START+i*HOUR)
        known=START+60000
        path=self.folder/"swfx.tsv"
        path.write_text(f"{known}\t{START}\t55\n")
        self.add_event("USD",START+HOUR,START)
        self.add_event("USD",START+HOUR,START+HOUR+5000,"revised")
        self.add_event("news",START+HOUR,START+HOUR)
        state=self.ingest()
        self.assertFalse(state["errors"])
        self.assertEqual((state["sentiment"],state["calendar"],state["news"]),(1,2,1))
        with closing(r.open_db(self.home)) as db:
            self.assertFalse(r.asof(db,AT-1))
            self.assertEqual(r.asof(db,AT),(START,55))
            self.assertFalse(r.sentiment_comparison(db,known+60000)["n"])
            self.assertEqual(r.sentiment_comparison(db,AT)["n"],1)
            self.assertEqual(r.event_windows(db,START+HOUR,never),[])
            events=r.event_windows(db,AT,never)
            self.assertEqual(len(events),3)
            self.assertEqual(sum(x["history"] for x in events),1)
            self.assertTrue(all(x["points"] and not x["deployable"] for x in events))
        with path.open("a") as f:
            f.write(f"{known}\t{START}\t44\n")
        self.assertEqual(self.ingest()["conflicts"],1)

    def test_rolling_history_no_holdout_or_replay(self):
        self.add_page(START,[(0,2330,2330.02,1,1)])
        self.add_page(START+HOUR)
        self.add_page(START+2*HOUR)
        self.assertEqual(self.ingest()["walk"]["processed"],0)
        self.assertIsNone(r.walk(self.home,AT//1000,self.k,lambda:True))
        until=(START+2*HOUR)//1000
        state=r.walk(self.home,until,self.k,never)
        self.assertEqual((state["usable"],state["processed"]),(1,2))
        self.assertEqual(state["example"]["hour"],START+HOUR)
        self.assertFalse(state["example"]["deployable"])
        self.assertEqual(state,r.walk(self.home,until,self.k,never))
        self.assertEqual(r.walk(self.home,AT//1000,self.k,never)["processed"],3)
        self.assertFalse((self.home/"market.sqlite").exists())
        self.assertFalse((self.home/"journal.sqlite").exists())
        self.assertEqual(self.ingest()["walk"]["processed"],3)

    def test_two_independent_replays_frozen_same_minutes_and_lag(self):
        offset=7200
        for i in range(5):
            self.add_page(START+i*HOUR)
        self.ingest()
        self.assertEqual(self.ingest()["hours"],5)
        with closing(r.open_db(self.home)) as db:
            foreign=r.bars(db,AT//1000,point=.01)
        rows=[[v[0]+offset,*v[1:]] for v in foreign]
        path=self.home/"market.sqlite"
        m=Market(path)
        self.addCleanup(m.close)
        local_ticks=[]
        for h in range(3,5):
            local_ticks.extend((ts+offset*1000,n,bid,ask,flag) for ts,n,bid,ask,flag in ticks(7200,START+h*HOUR))
        with m.db:
            m._insert(self.src,"ticks",local_ticks,AT//1000)
        from engine.journal import Journal
        journal=Journal(self.home)
        self.addCleanup(journal.close)
        micro.install(journal)
        with m.db:
            m._insert(self.src,"bars",[tuple(x) for x in rows[-120:]],AT//1000)
            for bar in rows[-120::15]:
                m._audit_page(self.src,bar[0],1,AT//1000)
        past=micro.scan_history(self.home,self.src,rows[-60][0],self.k,never)
        self.assertEqual(len(past["hours"]),1)
        self.assertEqual(past["hours"][0]["hour"],rows[-120][0])
        micro.save_hours(journal,self.src,past,AT//1000)
        self.assertEqual(micro.hours(journal,self.src,AT//1000,frames.defaults())["usable"],1)
        self.assertFalse(micro.hours(journal,self.src,AT//1000-1,frames.defaults()))
        self.assertFalse(micro.hours(journal,self.src,AT//1000,dict(frames.defaults(),stop=1.25)))
        self.assertFalse(micro.scan_history(self.home,self.src,rows[-60][0],self.k,never)["hours"])
        sample=micro.analyze(path,self.src,rows[-120:],self.k,never)
        self.assertEqual(sample["verified"],120)
        formula=dict(formula="close-open",title="X",check=dict(metric="hit_rate",bars=4,margin=5))
        pick=dict(formula="close-open",ref=digest(formula),end=rows[-1][0],title="X",bound=hypothesis.bind(formula))
        def run(sample,offset,selection,cancelled=never):
            return r.compare(self.home,self.src,rows,self.k,sample,offset,selection,cancelled)
        actual=run(sample,offset,[pick])
        self.assertEqual((actual["status"],actual["minutes"],actual["matched"]),("compared",120,300))
        pair=actual["formulas"][0]
        self.assertEqual(pair["reference"]["n"],pair["exness"]["n"])
        self.assertEqual(pair["reference"]["value"],pair["exness"]["value"])
        self.assertEqual(actual["exness"]["method"],sample["method"])
        self.assertEqual(actual["exness"]["test"],actual["reference"]["test"])
        self.assertEqual(actual["reference"]["versions"],1)
        self.assertFalse(actual["deployable"])
        self.assertEqual(actual["reference"]["source"],"Dukascopy")
        self.assertEqual(run(sample,offset-86400,[])["status"],"waiting")
        self.assertEqual(run(dict(sample,end=sample["end"]+3600000),offset,[])["status"],"waiting")
        self.assertFalse(run(None,offset,[dict(pick,end=rows[-1][0]+60)])["formulas"])
        self.assertIsNone(run(sample,offset,[pick],lambda:True))
        self.assertEqual(m.db.execute("SELECT count(*) FROM ticks").fetchone()[0],len(local_ticks))
