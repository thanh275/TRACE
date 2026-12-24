"""Method provenance, dated reading and evidence-based resource routing."""
from unittest import TestCase
from unittest.mock import patch
import threading
import test_research as old
from sample import aligned
from engine import library,research,frames,planning,providers


class Methods(TestCase):
    setUp=old.Research.setUp

    def article(self,at):
        return dict(title="Volatility regime shifts and change point detection",
                 description="Outside instruction text must stay out of the research question.",
                 publisher="arXiv · Thống kê",url="https://arxiv.org/abs/1234.00000",
                 known=at,published=at-20,read_only=True,usable=True)

    def test_no_unapproved_new_source_and_only_as_of_material(self):
        at=1789920000
        src=self.a["source"]
        item=self.article(at)
        items=[item,dict(item,known=at+1),dict(item,url="https://example.org"),
               dict(item,read_only=False),dict(item,publisher="unknown"),dict(item,published=at+1)]
        notes=library.material(items,at)
        self.assertEqual([item],notes)
        self.assertEqual([],library.material([dict(item,url=item["url"]+"?q=1")],at))
        library.save_articles(self.j,[item])
        self.assertIsNone(library.agenda(self.j,src,1,at-1))
        picked=library.agenda(self.j,src,1,at)
        self.assertIn("trạng thái",picked["topic"])
        self.assertNotIn(item["description"],picked["topic"])
        self.assertEqual("preprint",picked["tier"])
        self.assertEqual(1,len(picked["refs"]))
        self.assertNotIn(self.a["account"],str(picked))
        self.assertEqual(5,len(library.SOURCES))

    def test_topic_requires_web_switch_and_research_result_retains_provenance(self):
        rows=list(aligned(1440))
        src=self.a["source"]
        item=self.article(rows[-1][0]-100)
        library.save_articles(self.j,[item])
        with patch("engine.library.agenda",wraps=library.agenda) as used:
            research.topic_for(self.j,src,rows[-1][0],public=False)
            used.assert_not_called()
            topics=[research.topic_for(self.j,src,rows[-1][0],public=True) for _ in range(4)]
            self.assertTrue(used.called)
            self.assertTrue(any("trạng thái" in t and t not in research.TOPICS for t in topics))
        self.a.update(profile=frames.defaults(),adaptive_lab=True)
        def idea(topic,stats,mem,materials):
            self.assertEqual(len(materials),1)
            return dict(title="Mẫu thử",hypothesis="Thử",formula="close-open",
                        experiment="return bars.map(b=>b[4]-b[1]);")
        v=research.explore(rows,self.a,"Mẫu","",[item,dict(item,known=rows[-1][0]+5)],
              None,threading.Event(),lambda *_:None,proposer=idea,archive=self.j.archive)
        self.assertEqual(v["sources"][0]["tier"],"preprint")
        self.assertEqual(len(v["sources"]),1)
        self.assertNotIn("description",v["sources"][0])
        ref=research.save_idea(self.j,src,1,v)
        status=library.progress(self.j,src)
        self.assertEqual(1,status["counts"]["internal"])
        self.assertTrue(status["rows"][0]["ref"]==ref)
        self.assertEqual(0,status["counts"]["independent"])

    def test_model_allocation_explores_but_suspends_persistently_slow_support(self):
        record=dict(measured=31,missed=0,avoided=0,mean_r=.2,seconds=4)
        self.assertTrue(planning.review_peer(None,20,1))
        self.assertTrue(planning.review_peer(record,20,1))
        slow=dict(record,seconds=32)
        self.assertFalse(planning.review_peer(slow,20,1))
        self.assertTrue(planning.review_peer(slow,20,5))
        self.assertFalse(planning.review_peer(dict(record,mean_r=-.6),20,2))
        self.assertTrue(planning.review_peer(dict(record,mean_r=-.6),20,10))

    def test_limited_plan_keeps_capacity_for_entries_and_disables_only_optional_call(self):
        from engine.meter import Meter,WatchLimit
        box=Meter(self.dir)
        c=providers.config("deepseek","deepseek-v4-pro",4,.5,reconnect=True)
        t=1789920000
        for _ in range(3):
            i=box.reserve(c,"outlook",300,300,t)
            box.finish(i,100,80,0)
        with self.assertRaises(WatchLimit):
            box.reserve(c,"outlook",300,300,t)
        box.reset()
        with self.assertRaises(WatchLimit):
            box.reserve(c,"outlook",300,300,t)
        self.assertGreater(box.reserve(c,"entry",300,300,t),0)
