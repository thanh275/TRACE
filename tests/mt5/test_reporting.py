import unittest
import tempfile
from pathlib import Path
from engine.reports import summary,equity_metric,equity_summary,bounds,report,periodic
from engine.replay import summarize
from engine.journal import Journal

class Reporting(unittest.TestCase):
    def test_only_gains(self):
        self.assertEqual(summary([(100,1.92,.11),(200,2.3,.12)])["worst"],1.92)
        self.assertEqual(summary([])["worst"],None)
        self.assertEqual(summarize([dict(pnl=1.92,cost=.2,status="closed",r=1)],1000)["worst"],1.92)

    def test_drawdown_from_previous_peak(self):
        rows=[dict(pnl=x,cost=.1,status="closed",r=1) for x in [-200,900,20,-300,2000]]
        calc=summarize(rows,1000)
        self.assertEqual(calc["drawdown"],300)
        self.assertEqual(calc["drawdown_pct"],20)

    def test_history_without_new_orders(self):
        with tempfile.TemporaryDirectory() as tmp:
            j=Journal(Path(tmp).resolve())
            for t,v in ((121,10000),(123,9800),(125,12000),(181,11000),(200,10800)):
                equity_metric(j,"src",t,v)
            d=equity_summary(j,"src",0,500)
            self.assertEqual(d["max_loss"],1200)
            self.assertEqual(d["max_pct"],10)
            r=report(j,"src",period="all")
            self.assertIsNone(r["demo"]["net"])
            self.assertIsNone(r["books"]["A"]["net"])
            periodic(j,"src",0,1717200000)
            periodic(j,"src",0,1717286400)
            self.assertIn("report",[x["kind"] for x in j.events()])
            j.close()

    def test_research_history_shows_losses_duplicates_and_source_boundary(self):
        from unittest.mock import patch
        from engine.research import save_idea
        from engine.reports import training_review
        import json
        with tempfile.TemporaryDirectory() as tmp:
            j=Journal(Path(tmp).resolve())
            self.addCleanup(j.close)
            def put(src,t,title,good=True):
                item=dict(title=title,formula="close-open",experiment="private-js-example",
                     exploration=dict(scope="training",deployable=False,n=3300,start=t-300,end=t-120,score=1.,
                        valid=good,reason="Chỉ dùng mẫu học.",results=[
                            dict(novel=False,style="Đối chứng",n=6,net=30,unknown=0),
                            dict(novel=True,style="Công thức mới",n=7,net=-5,unknown=1)] if good else []),
                     history=dict(count=4500,scope="training",deployable=False,summary=[
                        dict(complete=1,positive=0,negative=1,uncertain=2)]) if good else None)
                with patch("engine.research.now",return_value=t):
                    return save_idea(j,src,t,item)
            put("src",100,"Cũ")
            put("another",201,"Nguồn riêng")
            put("src",202,"Không đạt",False)
            first=put("src",203,"Lần đầu")
            last=put("src",204,"Lần hai")
            put("src",205,"Sau kỳ")
            view=training_review(j,"src",101,205)
            self.assertEqual((view["attempts"],view["with_trades"],view["distinct"]),(3,2,1))
            self.assertEqual([v["title"] for v in view["recent"]],["Lần hai","Lần đầu","Không đạt"])
            v=view["recent"][0]
            self.assertEqual((v["ref"],v["net"],v["unknown"],v["weeks"]["negative"]),(last,-5,1,1))
            self.assertNotIn("private-js-example",json.dumps(view))
            self.assertIsNone(view["recent"][-1]["net"])
            self.assertEqual(report(j,"src","all")["ideas"],5)
            self.assertEqual(report(j,"src","all")["experiments"],0)
            self.assertEqual(report(j,"src","all")["tested"],0)
            j.archive.path(first).write_bytes(b"broken")
            result=training_review(j,"src",101,205)
            self.assertIsNone(result["recent"][1]["ref"])
            self.assertNotIn("Lần đầu",json.dumps(result,ensure_ascii=False))
            self.assertEqual(result["recent"][0]["ref"],last)
