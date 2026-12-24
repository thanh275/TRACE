import json
import tempfile
import unittest
from pathlib import Path
from engine import economy, news
from engine.journal import Journal
from engine.market import Bridge, FrameError
from sample import ACCOUNT,account,frame
from test_safety import NOW


class CalendarTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.j=Journal(self.root/"home")
        self.addCleanup(self.j.close)
        self.bridge=Bridge(self.root)
        self.c=economy.Calendar(self.j,self.bridge,{})
        account(self.root,NOW,server_time=NOW+7200)
        self.a=self.bridge.read_account(NOW)
        self.announcement=NOW+300
        self.row=[123,20,self.announcement+7200,0,0,3,1,"cpi","CPI","-",2500000,0,-1200,1,0]

    def feed(self,ts=NOW,rows=None,**kw):
        frame(self.root,"calendar",["calendar","21.1",ACCOUNT,ts,7200,ts+7200-86400,ts+7200+604800,"USD"],
              rows if rows is not None else [self.row])
        self.c.sync(dict(self.a,**kw),ts,False)

    def test_calendar_heartbeat_is_not_a_valid_calendar(self):
        def heartbeat(stage,err=0,account=ACCOUNT,stamp=NOW):
            frame(self.root,"calendar_state",["calendar_state","21.1",account,stamp,stage,err,0],[])
            self.c.sync(self.a,NOW,False)
        heartbeat("reading")
        self.assertIn("đang đọc",self.c.blocker(NOW))
        heartbeat("query",5401)
        self.assertIn("5401",self.c.blocker(NOW))
        heartbeat("ready")
        self.assertTrue(self.c.blocker(NOW))
        self.feed()
        self.assertFalse(self.c.blocker(NOW))
        heartbeat("past_query",5401)
        self.assertFalse(self.c.blocker(NOW))
        self.assertIn("5401",self.c.status(NOW)["service"]["message"])
        heartbeat("query",5401)
        self.assertTrue(self.c.blocker(NOW))
        self.assertIsNone(self.c.context(NOW,news.STAMP))
        heartbeat("ready")
        self.assertFalse(self.c.blocker(NOW))
        for bad in (dict(account="ab"*16),dict(stamp=NOW-90),dict(stamp=NOW+9)):
            heartbeat("ready",**bad)
            self.assertTrue(self.c.blocker(NOW))
        heartbeat("made_up")
        self.assertTrue(self.c.blocker(NOW))
        self.assertNotIn("made_up",self.c.blocker(NOW))
        self.assertEqual(self.c.count,1)

    def test_live_timeout_visible_while_retrying_never_supplies_news(self):
        def status(step,at,err=0):
            frame(self.root,"calendar_state",["calendar_state","21.1",ACCOUNT,at,step,err,0],[])
            self.c.sync(self.a,at,False)
        status("reading",NOW)
        self.assertFalse(self.c.retrying_timeout(NOW))
        status("query",NOW+1,5401)
        status("reading",NOW+2)
        self.assertIn("5401",self.c.blocker(NOW+3))
        self.assertTrue(self.c.retrying_timeout(NOW+3))
        self.assertFalse(self.c.retrying_timeout(NOW+100))
        self.assertIsNone(self.c.context(NOW+3,news.STAMP))
        status("write",NOW+4,5004)
        self.assertFalse(self.c.retrying_timeout(NOW+4))
        status("query",NOW+5,5401)
        status("ready",NOW+6)
        self.feed(NOW+6)
        self.assertFalse(self.c.retrying_timeout(NOW+6))
        self.assertFalse(self.c.blocker(NOW+6))
        status("query",NOW+7,5401)
        self.c.reset("other")
        self.assertFalse(self.c.retrying_timeout(NOW+7))

    def test_asof_change_replay_and_first_actual(self):
        self.feed()
        self.feed()
        v=self.c.values[0]
        self.assertEqual((v["actual"],v["previous"],v["forecast"],v["revised"]),(None,0,2.5,-.0012))
        self.assertEqual(self.c.count,1)
        before=self.c.context(NOW,news.STAMP)
        self.assertEqual(before["scope"],"USD/20/before")
        self.assertFalse(before["blocked"])
        self.assertFalse(news.timed(before,self.announcement))
        self.assertIsNone(self.c.context(NOW+76,news.STAMP))
        self.row[9]=3500000
        self.feed(self.announcement+3)
        during=self.c.context(self.announcement+4,news.STAMP)
        self.assertFalse(during["blocked"])
        self.assertEqual(during["scope"],"USD/20/during")
        self.assertNotEqual(before["id"],during["id"])
        self.assertTrue(news.timed(during,self.announcement+30))
        self.assertFalse(news.timed(during,self.announcement+300))
        self.feed(self.announcement+302)
        self.assertEqual(self.c.context(self.announcement+303,news.STAMP)["phase"],"after")
        self.row[9]=3700000
        self.feed(self.announcement+309)
        self.assertTrue(self.c.context(self.announcement+309,news.STAMP)["blocked"])
        rows=self.j.db.execute("SELECT stamp,body FROM releases ORDER BY seq").fetchall()
        self.assertEqual([json.loads(s)["actual"] for t,s in rows],[None,3.5,3.7])
        self.assertEqual([t for t,s in rows],[NOW,self.announcement+3,self.announcement+309])

    def test_disagreement_missing_identity_and_empty(self):
        self.c.sync(self.a,NOW,False)
        self.assertTrue(self.c.blocker(NOW))
        self.feed(rows=[])
        self.assertTrue(self.c.blocker(NOW))
        self.feed(rows=[self.row,self.row])
        self.assertTrue(self.c.blocker(NOW))
        self.feed(account="ab"*16)
        self.assertTrue(self.c.blocker(NOW))
        self.feed(server_time=NOW)
        self.assertTrue(self.c.blocker(NOW))
        self.row[9]=1
        self.feed()
        self.assertTrue(self.c.blocker(NOW))
        self.assertEqual(self.c.count,0)

    def test_cluster_end_is_an_asof_estimate_only(self):
        def item(delta,**changes):
            return dict(dict(exact=True,history=False,level=2,known=NOW,scheduled=NOW+delta),**changes)
        events=[item(9000),item(1800),item(9800,known=NOW+1),item(10000,level=1),
                item(12900,exact=False),item(12600,history=True),item(18000)]
        self.assertEqual(economy.cluster_end(events,NOW),NOW+12600)
        self.assertIsNone(economy.cluster_end(events,NOW-1))
        self.assertIsNone(economy.cluster_end([item(-3600),item(3601)],NOW))

    def test_overlap_and_missing(self):
        self.feed(rows=[self.row,[321]+self.row[1:]])
        event=self.c.context(NOW,news.STAMP)
        self.assertTrue(event["blocked"])
        self.assertTrue(news.combine(dict(titles=["Fed"]),event)["blocked"])
        self.feed(NOW+1)
        self.assertTrue(self.c.blocker(NOW+1))

    def test_backfill_not_usable_at_publication(self):
        self.feed()
        end=(NOW+7200)//86400*86400
        row=list(self.row)
        row[:3]=[543,12,end-7200]
        row[9]=5500000
        frame(self.root,"calendar_past",["calendar_past","21.1",ACCOUNT,NOW,7200,end-14*86400,end,"USD"],[row])
        self.c.sync(self.a,NOW,True)
        self.assertEqual(self.c.count,2)
        self.assertEqual(self.c.cursor,end-14*86400)
        self.assertEqual(len(self.c.values),1)
        self.assertEqual(self.j.db.execute("SELECT stamp FROM releases WHERE history=1").fetchone(),(NOW,))
        self.assertIsNone(self.c.context(end-7200,news.STAMP))
        self.c.sync(self.a,NOW,True)
        self.assertEqual(self.c.count,2)
        self.assertIsNone(economy.field("-9223372036854775808"))
        with self.assertRaises(FrameError):
            economy.field("nan")

    def test_phase_cutoffs_no_future_or_reused_approvals(self):
        self.feed()
        item=self.c.values[0]
        def at(offset):
            return economy.live_context([dict(item,known=NOW-5000)],self.announcement+offset,news.STAMP)
        self.assertIsNone(at(-3601))
        self.assertEqual(at(-3600)["phase"],"before")
        self.assertEqual(at(-1)["phase"],"before")
        self.assertEqual(at(0)["phase"],"during")
        self.assertEqual(at(299)["phase"],"during")
        self.assertEqual(at(300)["phase"],"after")
        self.assertIsNone(at(3600))
        self.assertIsNone(economy.live_context([item],NOW-2,news.STAMP))
        self.assertFalse(news.assess(self.j,self.a["source"],"empty",at(300)["scope"],NOW)["ok"])

    def test_unconfirmed_time_is_not_a_published_announcement(self):
        self.row[6]=0
        self.row[2]=(NOW+7200)//86400*86400
        self.feed()
        self.assertFalse(self.c.blocker(NOW))
        item=self.c.context(NOW,news.STAMP)
        self.assertTrue(item["blocked"])
        self.assertIsNone(item["published"])
        self.assertFalse(news.timed(item,NOW))

    def test_missing_prices_retry_and_no_backdated_actual(self):
        self.feed()
        self.row[9]=3000000
        self.feed(self.announcement+2)
        src=self.a["source"]
        def next_event(last):
            return economy.pending(self.j,src,NOW+7200-7200,last+7200,7200,False)
        self.assertIsNone(next_event(self.announcement+3599))
        item=next_event(self.announcement+4000)
        self.assertEqual(item["surprise"],.5)
        self.assertEqual(item["seq"],2)
        for _ in range(2):
            economy.remember(self.j,src,dict(next_event(self.announcement+4000),points=[],verified=0,
                         expected=120),self.announcement+4000)
        self.assertIsNone(next_event(self.announcement+4000))
        self.assertEqual(economy.memory(self.j,src,self.announcement+3900),[])
        self.assertEqual(next_event(self.announcement+26000)["seq"],2)
        economy.remember(self.j,src,dict(item,points=[dict(seconds=300,gaps=0,move=.5)],verified=120,
                          expected=120),self.announcement+26000)
        self.assertIn("0.5",economy.lesson(self.j,src,self.announcement+26001))
        self.assertTrue(all(v["verified"]==0 for v in economy.memory(self.j,src,self.announcement+20000)))
