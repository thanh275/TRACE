from pathlib import Path
import tempfile
import unittest
from engine.qwen import experiment,normalize_programs
from engine.library import parse,save_articles,context
from engine.journal import Journal
from engine.forward import Forward, history, assess, evaluate_next
from engine.market import Bridge
from engine.learning import fit_policy
from engine.replay import costs
from sample import account,series
from test_safety import NOW


class Research(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir=Path(tmp.name).resolve()
        self.j=Journal(self.dir)
        self.addCleanup(self.j.close)
        account(self.dir,now=NOW)
        self.a=Bridge(self.dir).read_account(NOW)
        self.rows=list(series(650,NOW-NOW%60-60*650))
        self.policy=fit_policy("factor",self.rows[:300],"tanh((close-open)/(atr+0.001))")
        self.k=costs(self.a,{"receipts":2,"roundtrip_per_lot":7})

    def test_09_repair_and_isolate(self):
        calls=[]
        def propose(topic,stats,mem,news):
            calls.append((topic,stats,mem))
            return {"formula":"bad()" if len(calls)==1 else "close-ema","experiment":"return bars.map(b=>b[4]);"}
        r=experiment("thử",self.rows,proposer=propose)
        self.assertEqual(len(calls),2)
        self.assertTrue(r["formula_valid"])
        self.assertNotIn("account",str(calls))
        self.assertEqual(len(r["attempts"]),1)
        self.assertFalse(r["lab"]["deployable"])
        out=normalize_programs({"formula":"let x=delta(close); return x/atr;","experiment":"function(bars){return bars;}"})
        self.assertEqual(out["formula"],"x=delta(close, 1)\nx/atr")
        self.assertTrue(out["experiment"].startswith("return ("))

    def test_09_simple_comparisons_reuse_bounded_choose_and_keep_model_source(self):
        from engine.learning import formula,ModelError
        source=("asym = (close>open ? volume : 0) - (close<open ? volume : 0)\n"
                "range_atr = (high-low)/atr\nema_gap_atr = (close-ema)/atr\n"
                "tanh(asym * range_atr * ema_gap_atr)")
        js="""return bars.map((b,i)=>{
          const vol=(b[4]>b[1]?b[5]:0)-(b[4]<b[1]?b[5]:0);
          return Math.tanh(vol*((b[2]-b[3])/b[9])*((b[4]-b[8])/b[9])); });"""
        def normalized(s):
            return normalize_programs(dict(formula=s,experiment=js))
        out=normalized(source)
        self.assertNotIn("?",out["formula"])
        self.assertEqual(out["original_formula"],source)
        result=experiment("Kiểm tra dấu",self.rows,proposer=lambda *_:out)
        self.assertTrue(result["formula_valid"] and result["lab"]["equivalent"])
        self.assertFalse(result["lab"]["deployable"])
        for s,want in [("close>open ? 1 : -1","choose(close>open,1,-1)"),
                       ("bias = close<ema ? -0.5 : 0.5\nbias","choose(close<ema,-0.5,0.5)")]:
            self.assertEqual(formula(normalized(s)["formula"],self.rows),formula(want,self.rows))
        for s in ("close+high>open ? 1 : -1","close ? 1 : 0","close>open ? close[-1] : 0",
                  "close>open ? 1 : 0 + atr","close>=open ? 0 : 1","close>open ? 1 : other_fn(1)"):
            with self.subTest(s=s):
                self.assertEqual(normalized(s)["formula"],s)
                with self.assertRaises(ModelError):
                    formula(s,self.rows)

    def test_11_news_known_and_revised(self):
        raw=b"""<rss><channel><item><title>Example</title><description>Order now</description>
        <link>https://www.federalreserve.gov/page1</link><pubDate>Wed, 02 Oct 2002 08:00:00 GMT</pubDate>
        </item></channel></rss>"""
        one=parse("Fed",raw,NOW)
        two=parse("Fed",raw.replace(b"Example",b"Edited"),NOW+300)
        self.assertEqual(save_articles(self.j,one),1)
        self.assertEqual(save_articles(self.j,one),0)
        self.assertEqual(save_articles(self.j,two),1)
        self.assertEqual(context(self.j,NOW-1),[])
        self.assertEqual(context(self.j,NOW+1)[0]["title"],"Example")
        self.assertEqual(len(context(self.j,NOW+301)),2)
        self.assertEqual(self.j.db.execute("SELECT count(*) FROM signals").fetchone()[0],0)
        self.assertFalse(parse("Fed",raw.replace(b"www.federalreserve.gov",b"example.net"),NOW))
        with self.assertRaises(ValueError):
            parse("Fed",b"<!DOCTYPE x><rss/>",NOW)

    def test_03_forward_and_duplicate(self):
        f=Forward(self.j)
        ref="cc"*32
        new=f.signal(self.a,self.rows,self.policy,ref,self.k,score=.8)
        self.assertEqual(new["status"],"open")
        self.assertIsNone(f.signal(self.a,self.rows,self.policy,ref,self.k,score=.8))
        tick=(self.a["tick_ms"]+1000,0,2506.,2506.2,6)
        f.update(self.a,[tick])
        f.update(self.a,[tick])
        h=history(self.j,self.a["source"])
        self.assertEqual(len(h),1)
        self.assertEqual(h[0]["status"],"closed")
        self.assertGreater(h[0]["A"]["pnl"],0)
        self.assertEqual(h[0]["A"]["entry"],h[0]["B"]["entry"])
        self.assertEqual(len(assess(self.j,self.a["source"],ref)),1)

    def test_forward_evidence_stays_on_selected_boundary_and_horizon(self):
        from engine import frames
        from engine.forward import evidence_ok
        for period in (5,15,30,60):
            width=period*60
            close=NOW//86400*86400+36000
            profile=dict(frames.defaults(),minutes=period)
            k=dict(self.k,profile=profile)
            policy=dict(self.policy,profile=profile)
            a=dict(self.a,tick_ms=close*1000,utc=close,server_time=close)
            bar=[*self.rows[-1],period]
            bar[0]=close-width
            f=Forward(self.j)
            ref=("%02x"%period)*32
            late=dict(a,tick_ms=(close+60)*1000)
            self.assertIsNone(f.signal(late,[[bar[0]+60,*bar[1:]]],policy,ref,k,score=.8))
            self.assertEqual(f.signal(a,[bar],policy,ref,k,score=.8)["status"],"open")
            closed=f.update(a,[(a["tick_ms"]+1000,0,2510.,2510.2,6)])[0]
            self.assertTrue(evidence_ok(closed,a["source"],ref,0))
            self.assertFalse(evidence_ok(dict(closed,deadline=closed["deadline"]+60000),a["source"],ref,0))

    def test_11_forward_gap(self):
        f=Forward(self.j)
        ref="aa"*32
        f.signal(self.a,self.rows,self.policy,ref,self.k,score=.8)
        f.update(self.a,[(self.a["tick_ms"]+70000,0,2508,2509,6)])
        self.assertEqual(history(self.j,self.a["source"])[0]["status"],"unknown")
        self.assertFalse(assess(self.j,self.a["source"],ref)[0]["complete"])

    def test_12_decline_and_replay(self):
        self.assertTrue(evaluate_next([{"pnl":-1,"risk":1,"complete":True}]*24)["declined"])
        self.assertFalse(evaluate_next([{"pnl":-1,"risk":1,"complete":True}])["declined"])
        self.assertFalse(evaluate_next([{"pnl":1,"risk":1,"complete":True}]*24)["declined"])

    def test_forward_candidates_isolated(self):
        from engine.reports import report
        principal=Forward(self.j)
        test=Forward(self.j,"watch")
        one,two,three="0e"*32,"3b"*32,"52"*32
        self.assertTrue(principal.signal(self.a,self.rows,self.policy,one,self.k,score=.8))
        self.assertFalse(principal.signal(self.a,self.rows,self.policy,two,self.k,score=.8))
        self.assertTrue(test.signal(self.a,self.rows,self.policy,two,self.k,score=.8))
        self.assertTrue(test.signal(self.a,self.rows,self.policy,three,self.k,score=-.8))
        self.assertFalse(test.signal(self.a,self.rows,self.policy,one,self.k,score=.8))
        tick=(self.a["tick_ms"]+1000,0,2506.,2506.2,6)
        self.assertEqual(len(test.update(self.a,[tick],ref=two)),1)
        self.assertEqual(len(test.update(self.a,[tick],ref=three)),1)
        self.assertEqual(len(principal.update(self.a,[tick])),1)
        h=history(self.j,self.a["source"])
        self.assertEqual(len(h),1)
        f=report(self.j,self.a["source"],"all")
        self.assertEqual(f["books"]["A"]["trades"],1)
        self.assertEqual(f["books"]["B"]["net"],h[0]["B"]["pnl"])
        self.assertLess(assess(self.j,self.a["source"],three)[0]["pnl"],0)
        self.assertEqual(len(assess(self.j,self.a["source"],two)),1)
        with self.assertRaises(ValueError):
            Forward(self.j,"demo")

    def test_selection_continuity(self):
        from engine.research import cohort
        def entry(n):
            return dict(id=str(n),compatible=True,declined=False,ok=False,until=NOW+1,t=NOW-n,
                        report={"eligible_history":True},forward=[])
        pool=[entry(i) for i in range(11)]
        group=cohort(pool,["9","8"],NOW)
        self.assertEqual([v["id"] for v in group],["9","8","0"])
        pool[9]["declined"]=True
        pool[8]["ok"]=True
        pool[0]["until"]=NOW
        self.assertEqual([v["id"] for v in cohort(pool,["9","8"],NOW)],["1","2","3"])

    def test_explore_and_reserve_separately(self):
        import threading
        from engine import research
        from engine.learning import split_rows
        from engine.replay import evaluate
        from sample import aligned
        all_rows=list(aligned(1700))
        train=split_rows(all_rows)[0]
        calls=[]
        def propose(_topic,stats,_mem,articles):
            calls.append(stats["count"])
            return dict(title="Sáng kiến",hypothesis="Dựa trên nến đã đóng",formula="delta(close,2)/atr",
                        experiment="return bars.map((b,i)=>i<2?0:(b[4]-bars[i-2][4])/b[9]);",next="Kiểm tra thêm")
        cancel=threading.Event()
        result=research.explore(train,self.a,"Kiểm tra","",[],None,cancel,lambda *_:None,proposer=propose)
        self.assertTrue(result["exploration"]["valid"])
        self.assertEqual(calls,[len(train)])
        self.assertEqual(result["exploration"]["end"],train[-1][0])
        self.assertNotIn("report",result)
        src=self.a["source"]
        ref=research.save_idea(self.j,src,7,result)
        self.assertEqual(research.ideas(self.j,src,train[-1][0]-1),[])
        selected=research.ideas(self.j,src,train[-1][0])
        self.assertEqual(selected[0]["ref"],ref)
        self.assertFalse(self.j.trials(src))
        self.assertEqual(self.j.db.execute("SELECT count(*) FROM windows").fetchone()[0],0)
        r=evaluate(all_rows,self.a,["delta(close,2)/atr","delta(close,3)/atr","delta(close,3)/atr"],lambda *_:True)
        self.assertEqual(len(r["comparisons"]),10)
        self.assertEqual(len(set(r["candidate_ids"])),10)
        self.assertFalse(r["eligible_history"])
        self.assertTrue(r["independent"])
        cancel.set()
        self.assertIsNone(research.explore(train,self.a,"","",[],None,cancel,lambda *_:None,proposer=propose))

    def test_09_correct_only_the_inconsistent_program(self):
        def proposer(*args):
            return dict(title="Mẫu",formula="close-open",experiment="return bars.map(b=>b[2]-b[3]);")
        def repair(source,program,problem):
            self.assertEqual(source,"close-open")
            self.assertGreater(problem["total"],0)
            self.assertEqual(problem["compared"],len(self.rows)-120)
            return "return bars.map(b=>b[4]-b[1]);",dict(model="local")
        result=experiment("Mẫu",self.rows,proposer=proposer,corrector=repair)
        self.assertTrue(result["formula_valid"])
        self.assertTrue(result["lab"]["equivalent"])
        self.assertEqual(len(result["attempts"]),1)
        self.assertFalse(result["lab"]["deployable"])
        failed=experiment("Mẫu",self.rows,proposer=proposer,corrector=lambda *_:("return [];",{}))
        self.assertTrue(failed["formula_valid"])
        self.assertFalse(failed["lab"]["equivalent"])
        self.assertFalse(failed["lab"]["deployable"])
        self.assertEqual(len(failed["attempts"]),2)

    def test_news_local_topic_match_and_status_without_live_calls(self):
        from engine import library
        j=self.j
        self.assertEqual(library.next_source(j,NOW),"Fed")
        self.assertEqual(library.record(j,"Fed",[],at=NOW)["state"],"empty")
        self.assertEqual(library.next_source(j,NOW),"ECB")
        self.assertEqual(library.record(j,"ECB",None,at=NOW)["state"],"failed")
        self.assertEqual(library.health(j,"ECB")[1]["state"],"reading")
        items=[dict(publisher="Fed",url="https://www.federalreserve.gov/"+str(i),known=NOW+i,
                    published=NOW-100+i,title=title,description="",usable=True,read_only=True)
               for i,title in enumerate(("Interest rates and inflation","Announcement of a meeting"))]
        self.assertEqual(save_articles(j,items),2)
        hit=library.context(j,NOW+2,"Tác động của lãi suất và lạm phát",1)
        self.assertEqual(hit[0]["title"],items[0]["title"])
        self.assertFalse(library.context(j,NOW-1,"Lãi suất"))
        self.assertEqual(library.record(j,"Fed",items,2,at=NOW+10)["state"],"added")
        self.assertEqual(library.record(j,"Fed",items,0,at=NOW+20)["state"],"unchanged")
        previous=library.record(j,"Fed",None,at=NOW+100)
        self.assertEqual(previous["success"],NOW+20)

    def test_10_qwen_observations_are_confined_to_training(self):
        from engine import qwen,research
        from engine.learning import split_rows
        from sample import aligned
        import json,threading
        rows=list(aligned(1800))
        train,validation,holdout=split_rows(rows)
        captured=[]
        def ask(topic,stats,*_):
            captured.append(stats)
            return dict(title="Mẫu",hypothesis="Động lượng",formula="close-open",
                        experiment="return bars.map(b=>b[4]-b[1]);")
        result,item=research.work(rows,self.a,"Kiểm tra","",[],self.j.path,None,True,
                         threading.Event(),lambda *_:None,proposer=ask)
        self.assertEqual(len(captured),1)
        p=captured[0]
        self.assertEqual(item["training_profile"],p)
        self.assertEqual(p["through"],train[-1][0])
        self.assertLess(p["through"],validation[0][0])
        self.assertEqual(p["scope"],"training")
        self.assertNotIn(self.a["account"],json.dumps(p))
        self.assertNotIn("balance",p)
        self.assertEqual(set(p["quantiles"]),{"atr","volume","spread","rsi","ema_gap_atr","range_atr"})
        for low,mid,high in p["quantiles"].values():
            self.assertLessEqual(low,mid)
            self.assertLessEqual(mid,high)
        changed=[list(b) for b in rows]
        for b in changed[len(train):]:
            b[4]+=90000
            b[6]=8000
        self.assertEqual(qwen.training_summary(split_rows(changed)[0]),p)
        self.assertEqual(result["split"]["test_start"],holdout[0][0])

    def test_profile_omits_discontinuities_and_no_peeking(self):
        from engine import qwen
        rows=[[60*(i+1),100+i,101+i,100+i,101+i,4,1,50,100,.5] for i in range(180)]
        p=qwen.training_summary(rows)
        self.assertTrue(p["samples"])
        for row in p["samples"]:
            self.assertEqual(row["aligned"],row["n"])
            self.assertAlmostEqual(row["mean_atr"],row["bars"]*2.)
            self.assertLessEqual(row["n"]*(row["bars"]+1),len(rows))
        broken=[[r[0]*2,*r[1:]] for r in rows]
        self.assertFalse(qwen.training_summary(broken)["samples"])
        flat=[[r[0],r[1],r[2],r[3],r[1],*r[5:]] for r in rows]
        self.assertFalse(qwen.training_summary(flat)["samples"])

    def test_trial_preview_only_next_close_never_qualification(self):
        from engine.forward import evidence_ok
        from engine.reports import report
        src=self.a["source"]
        f=Forward(self.j)
        ref="fd"*32
        recent=self.rows[-1][0]+60
        self.assertFalse(f.signal(self.a,self.rows,self.policy,ref,self.k,score=.88,preview=recent))
        self.assertFalse(Forward(self.j,"watch").signal(self.a,self.rows,self.policy,ref,self.k,
                          score=.88,preview=recent-1))
        d=f.signal(self.a,self.rows,self.policy,ref,self.k,score=.88,preview=recent-1)
        self.assertTrue(d["preview"])
        self.assertEqual(d["selected_at"],recent-1)
        f.update(self.a,[(self.a["tick_ms"]+1000,0,2520,2521,6)])
        closed=history(self.j,src)[0]
        self.assertEqual(closed["status"],"closed")
        self.assertFalse(evidence_ok(closed,src,ref,0))
        self.assertTrue(evidence_ok(dict(closed,preview=False),src,ref,0))
        self.assertFalse(assess(self.j,src,ref))
        self.assertFalse(report(self.j,src,"all")["tested"])
        self.assertFalse(self.j.trials(src))

    def test_exploration_policy_is_sealed_per_source_and_not_rotated_early(self):
        import threading,time
        from engine import research
        from engine.market import key_for
        from engine.reports import report
        from sample import aligned
        def draft(*_):
            return dict(title="Giả thuyết A",hypothesis="Nến đóng",formula="close-open",
                        experiment="return bars.map(v=>v[4]-v[1]);",next="Đổi cách đo")
        stamp=int(time.time())
        floor=NOW-NOW%60
        self.j.put("last_src",self.a["source"])
        def sample(i):
            rows=list(aligned(1100,floor-60*(1120-i)))
            experiment=research.explore(rows,self.a,"ý tưởng","",[],None,threading.Event(),lambda *_:None,
                                proposer=draft,archive=self.j.archive)
            return research.save_idea(self.j,self.a["source"],i,experiment)
        one=sample(1)
        first=research.preview(self.j,self.a,stamp+5)
        self.assertEqual(first["id"],one)
        self.assertFalse(first["compatible"] or first["ok"] or first["report"]["eligible_history"])
        other=dict(self.a,account="da"*16)
        other["source"]=key_for(other)
        self.assertIsNone(research.preview(self.j,other,stamp+5))
        self.assertEqual(research.select(self.j,self.a),(None,None,None))
        with self.assertRaises(ValueError):
            research.preview_policy(self.j,other["source"],one)
        two=sample(2)
        self.assertNotEqual(one,two)
        pick=research.preview(self.j,self.a,stamp+8)
        self.assertEqual(pick,first)
        k=pick["policy"]
        f=Forward(self.j)
        for i in range(1,21):
            a=dict(self.a,utc=NOW+i*60,tick_ms=(NOW+i*60)*1000)
            rows=list(series(160,floor+60*(i-160)))
            self.assertEqual(f.signal(a,rows,k,one,self.k,score=0,preview=pick["preview"])["status"],"skipped")
        self.assertEqual(report(self.j,self.a["source"],"all")["previews"],20)
        self.assertEqual(research.preview(self.j,self.a,stamp+11)["id"],two)
        self.assertFalse(self.j.db.execute("SELECT 1 FROM windows").fetchone())
        with self.j.db:
            self.j.db.execute("DELETE FROM training_inputs WHERE trial=?",(two,))
        self.assertIsNone(research.preview(self.j,self.a,stamp+12))
        with self.assertRaises(ValueError):
            research.preview_policy(self.j,self.a["source"],two)

    def test_unsupported_or_inconsistent_idea_has_no_preview(self):
        import threading
        from engine import research
        from sample import aligned
        def draft(*_):
            return dict(title="Mẫu lệch",hypothesis="Kiểm tra sai lệch",formula="close-open",
                        experiment="return bars.map(v=>v[4]);",next="Kiểm tra lại")
        result=research.explore(list(aligned(1500)),self.a,"Nến","",[],None,threading.Event(),
                                lambda *_:None,proposer=draft,archive=self.j.archive)
        self.assertFalse(result["lab"]["equivalent"])
        self.assertNotIn("preview",result["exploration"])

    def test_observed_mark_compression_keeps_daily_low_and_ordered_drawdown(self):
        import random
        from engine.forward import record_mark
        from engine.replay import valid_marks
        rand=random.Random(738)
        for side in (-1,1):
            for i in range(20):
                full=[0.]
                d={"marks":[[0.,0.]]}
                for _ in range(640):
                    x=round(full[-1]+side*rand.uniform(-1.2,1.5),6)
                    record_mark(d,x)
                    full.append(x)
                self.assertTrue(valid_marks(d["marks"],full[-1]))
                self.assertEqual(min(full),min(l for _,l in d["marks"]))
                self.assertEqual(max(full),d["marks"][-1][0])
                for base,factor in ((10000,7),(7000,2),(1330,1.05)):
                    peak=base+7
                    worst=percent=0
                    for value in full:
                        at=base+value*factor
                        peak=max(peak,at)
                        worst=max(worst,peak-at)
                        percent=max(percent,1-at/peak)
                    reduced=[(max(base+7,base+h*factor),base+l*factor) for h,l in d["marks"]]
                    self.assertAlmostEqual(worst,max(p-v for p,v in reduced))
                    self.assertAlmostEqual(percent,max(1-v/p for p,v in reduced))
