import tempfile
import unittest
from pathlib import Path
from engine import library,news
from engine.journal import Journal
from engine.forward import history,assess
from engine.market import Bridge
from engine.learning import fit_policy
from engine.replay import costs
from sample import account,series
from test_safety import NOW

class EventChecks(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root=Path(temp.name).resolve()
        self.j=Journal(root)
        self.addCleanup(self.j.close)
        account(root,now=NOW)
        self.a=Bridge(root).read_account(NOW)
        self.head=dict(publisher="Fed",published=NOW-60,known=NOW,title="Policy update",
                       url="https://www.federalreserve.gov/page",description="A",read_only=True,usable=True)

    def test_11_versions_and_scope(self):
        library.save_articles(self.j,[self.head,dict(self.head,description="B",known=NOW+30)])
        self.assertIsNone(news.context(self.j,NOW-1))
        first=news.context(self.j,NOW+1)
        self.assertEqual(first["scope"],"Fed")
        self.assertFalse(first["blocked"])
        self.assertTrue(news.context(self.j,NOW+31)["blocked"])
        self.assertIsNone(news.context(self.j,NOW+2000))

    def test_delayed_or_disagreeing(self):
        library.save_articles(self.j,[dict(self.head,published=NOW-4500)])
        self.assertTrue(news.context(self.j,NOW)["blocked"])
        library.save_articles(self.j,[dict(self.head,publisher="ECB",url="https://www.ecb.europa.eu/info")])
        self.assertTrue(news.context(self.j,NOW+1)["blocked"])

    def test_independent_event_trial(self):
        from engine.forward import Forward
        book=Forward(self.j,"event")
        rows=list(series(700,NOW-NOW%60-700*60))
        policy=fit_policy("factor",rows[:400])
        k=costs(self.a,{"receipts":3,"roundtrip_per_lot":4})
        ref="ea"*32
        for i in range(12):
            t=NOW+i*86400
            headline=dict(self.head,published=t-60,known=t,url=self.head["url"]+str(i))
            library.save_articles(self.j,[headline])
            material=news.context(self.j,t)
            a=dict(self.a,tick_ms=t*1000,utc=t,server_time=t)
            values=[list(rows[-1])]
            values[0][0]+=86400*i
            p=book.signal(a,values,policy,ref,k,score=.8,event=material)
            self.assertEqual(p["status"],"open")
            book.update(a,[(t*1000+1000,0,2508.,2508.2,6)])
            self.assertIsNone(book.signal(a,values,policy,ref,k,score=.8,event=material))
        self.assertFalse(history(self.j,a["source"]))
        self.assertFalse(assess(self.j,a["source"],ref))
        self.assertFalse(news.assess(self.j,a["source"],ref,"Fed",t)["ok"])
        self.assertTrue(news.assess(self.j,a["source"],ref,"Fed",t+90)["ok"])
        self.assertFalse(news.assess(self.j,a["source"],ref,"ECB",t+90)["ok"])
        self.assertFalse(news.assess(self.j,a["source"],"bc"*32,"Fed",t+90)["ok"])
        self.assertFalse(news.assess(self.j,a["source"],ref,"Fed",t+100*86400)["ok"])

    def test_scheduled_phases_and_event_id_need_independent_samples(self):
        from engine import economy
        from engine.forward import Forward
        book=Forward(self.j,"event")
        rows=list(series(700,NOW-NOW%60-700*60))
        policy=fit_policy("factor",rows[:400])
        k=costs(self.a,{"receipts":3,"roundtrip_per_lot":4})
        ref="ab"*32
        for i in range(12):
            at=NOW+i*86400
            v=dict(history=False,level=3,known=at-3700,scheduled=at+1800,uid=str(i),event="44",
                   title="Example",exact=True,revision=0,changed=False)
            ctx=economy.live_context([v],at,news.STAMP)
            self.assertEqual(ctx["phase"],"before")
            self.assertIsNone(ctx["published"])
            self.assertFalse(news.timed(dict(ctx,until=at+1801),at))
            self.assertFalse(news.timed(dict(ctx,known=at-1),at))
            a=dict(self.a,tick_ms=at*1000,utc=at,server_time=at)
            bars=[list(rows[-1])]
            bars[0][0]+=86400*i
            self.assertEqual(book.signal(a,bars,policy,ref,k,score=.8,event=ctx)["status"],"open")
            book.update(a,[(at*1000+1000,0,2508.,2508.2,6)])
            self.assertIsNone(book.signal(a,bars,policy,ref,k,score=.8,event=ctx))
        self.assertFalse(assess(self.j,a["source"],ref))
        check=lambda scope:news.assess(self.j,a["source"],ref,scope,at+100)
        self.assertTrue(check("USD/44/before")["ok"])
        self.assertFalse(check("USD/44/during")["ok"])
        self.assertFalse(check("USD/44/after")["ok"])
        self.assertFalse(check("USD/45/before")["ok"])
