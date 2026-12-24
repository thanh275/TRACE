import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock
from engine import quotes,research,replay
from engine.market import Market, key_for
from engine.journal import Damaged, Journal
from engine.learning import split_rows,fit_policy
from sample import aligned,ACCOUNT
from test_replay import SPEC


def path_for(b,high_first=True):
    raw=[b[1],b[2],b[3],b[4]] if high_first else [b[1],b[3],b[2],b[4]]
    return [(b[0]*1000+i//2,i%2,p,p+.03,6) for i,p in enumerate(raw)]


class VerifiedTicks(unittest.TestCase):
    def setUp(self):
        base=tempfile.TemporaryDirectory()
        self.addCleanup(base.cleanup)
        self.home=Path(base.name).resolve()
        self.db_path=self.home/"market.sqlite"
        self.market=Market(self.db_path)
        self.addCleanup(self.market.close)
        self.j=Journal(self.home)
        self.addCleanup(self.j.close)
        self.spec=dict(SPEC,account=ACCOUNT,server="Exness-MT5Trial1",symbol="XAUUSD",server_time=1765152100,utc=1765152100)
        self.src=key_for(self.spec)
        self.bars=list(aligned(1800))
        for b in self.bars:
            b[5]=4
        self.train,self.val,self.test=split_rows(self.bars)

    def add(self,src,path):
        with self.market.db:
            self.market.db.executemany("INSERT INTO ticks VALUES(?,?,?,?,?,?)",[(src,*q) for q in path])

    def test_10_qualified_run_reproduces_costs_and_order_path_before_admission(self):
        import copy
        from engine.journal import Archive
        from engine.safeio import digest
        bars=list(aligned(1800,1735689600))
        for b in bars:
            b[5]=4
        _,val,hold=split_rows(bars)
        for data in ({},{b[0]:path_for(b) for b in val+hold}):
            accepted=[]
            r=replay.evaluate(bars,dict(SPEC,ask=2500.04),None,lambda *x,accepted=accepted:accepted.append(x) or True,
                              observed={"receipts":2,"roundtrip_per_lot":4},tick_map=data)
            self.assertTrue(replay.checked_history(r))
            self.assertEqual(r["B"]["estimated_minutes"]==0,bool(data))
            extra={"_sample":bars,"_quotes":quotes.payload(data) if data else None}
            self.j.archive.prepare(r,extra)
            ref=r["data"]
            def read(ar,c,prepared=None,ref=ref):
                return ar.verified_sample(ref,c["split"],c["policy"]["dataset"],c["quotes"],prepared,report=c)
            self.assertTrue(read(self.j.archive,r,extra["_prepared"]))
            self.assertTrue(read(Archive(self.home),r))
            for edit in (lambda c:c["stress"].update(net=c["stress"]["net"]+5),
                         lambda c:c["orders"][0]["B"].update(reason="impossible"),
                         lambda c:c["baseline"]["trend"].update(net=-1234)):
                wrong=copy.deepcopy(r)
                edit(wrong)
                self.assertNotEqual(digest(wrong),digest(r))
                self.assertFalse(read(self.j.archive,wrong,extra["_prepared"]))
                self.assertFalse(read(self.j.archive,wrong))
                self.assertFalse(read(Archive(self.home),wrong))
            self.assertTrue(read(self.j.archive,r))
            self.assertEqual(len(accepted),1)
            self.assertFalse(self.j.db.execute("SELECT 1 FROM windows").fetchone())

    def test_11_tightening_respects_current_price_and_freeze_band(self):
        k=replay.costs(dict(SPEC,freeze=15))
        for side in (1,-1):
            before=100-side
            tp=100+3*side
            prev=[0,100,102,98,100+2*side,1,4,50,100,.4]
            for px in (100+side*1.49,100+side*1.65,100+side*2.87):
                self.assertEqual(replay.adjust_at_open(side,px,100,before,tp,prev,side,.1,k,.05),("",before))
            self.assertEqual(replay.adjust_at_open(side,100+2*side,100,before,tp,prev,side,.1,k,.05),
                             ("tighten",100+1.5*side))
            self.assertEqual(replay.adjust_at_open(side,100+4*side,100,before,tp,prev,-side,.1,k,.05),("tp",before))
            self.assertEqual(replay.adjust_at_open(side,100-4*side,100,before,tp,prev,side,.1,k,.05),("sl",before))

    def test_11_forward_and_replay_agree_across_bid_ask_paths(self):
        import collections,random
        from engine.replay import _exit,costs,summarize
        from engine.forward import Forward
        from engine.safeio import digest
        gen=random.Random(2104)
        results=collections.Counter()
        f=Forward(self.j)
        for case in range(480):
            side=1 if case%2 else -1
            t=1735689600+case*60
            tick=.01 if case%4<2 else .05
            v=2500.
            rows=[]
            paths={}
            for m in range(8):
                px=[]
                for n in range(15):
                    if (n or m):
                        vol=0.01 if case%7==1 else .11
                        if not n and case%3:vol*=18
                        v=round(round((v+gen.gauss(0,vol))/tick)*tick,2)
                    ask=round(v+tick*gen.randint(1,10),2)
                    px.append(((t+60*m)*1000+4000*n,0,v,ask,6))
                prices=[p[2] for p in px]
                row=[t+60*m,prices[0],max(prices),min(prices),prices[-1],len(px),10,55,v,.4+gen.random()*.3]
                self.assertTrue(quotes.complete(row,px))
                paths[row[0]]=px
                rows.append(row)
            bid,ask=paths[t][0][2:4]
            a=dict(SPEC,tick_size=tick,tick_value=100*tick,freeze=10,bid=bid,ask=ask,fresh=True,
                                tick_ms=t*1000,server_time=t,utc=t,account=ACCOUNT,server="Exness-MT5Trial1",symbol="XAUUSD")
            k=costs(a,dict(receipts=2,roundtrip_per_lot=7))
            p=dict(style="probe",id="aa"*10,threshold=.25,stop=1.6,take=2.5)
            if case>=240:
                from engine import frames
                p["profile"]=k["profile"]=frames.defaults()
            signals=[gen.choice([0,side,side,side,-side]) for row in rows]
            data={r[0]:(r,q) for r,q in zip(rows,signals)}
            signal=list(rows[0])
            signal[0]=t-60
            sample=f.signal(a,[signal],p,digest(case),k,score=side)
            self.assertEqual(sample["status"],"open")
            ticks=[x for arr in paths.values() for x in arr]
            # A flat last quote isolates the intentional next-tick deadline in the forward book.
            ticks.append(((t+480)*1000,0,*ticks[-1][2:]))
            done=f.update(a,ticks,data)[0]
            for book in ("A","B"):
                leg=sample[book]
                observed=done[book]
                r=_exit(rows,0,side,leg["entry"],leg["sl"],leg["tp"],book,signals,p,k,1.,paths)
                self.assertEqual(r["status"],"closed")
                self.assertAlmostEqual(r["pnl"],observed["pnl"],delta=.00001)
                self.assertEqual(r["reason"].replace("horizon","time"),observed["reason"],case)
                self.assertEqual(len(r["adjustments"]),len(observed["adjustments"]))
                self.assertTrue(replay.changes_valid(r,side,k))
                self.assertTrue(replay.changes_valid(observed,side,k))
                self.assertEqual((r["last_sl"],r["tp"]),(observed["sl"],observed["tp"]))
                if book=="B":
                    s=summarize([r],10000)
                    self.assertAlmostEqual(s["drawdown"],max(h-l for h,l in done["marks"]),delta=.00006)
                results[r["reason"]]+=1
                results["tightens"]+=len(r["adjustments"])
        self.assertEqual(set(results),{"horizon","tp","sl","reverse","tightens"})
        self.assertGreater(results["tightens"],0)

    def test_11_two_crossings_use_real_order(self):
        b=[1700000040,2500.,2506.,2494.,2503.,4,2,70.,2500.,2.]
        high,low=path_for(b),path_for(b,False)
        self.assertTrue(quotes.complete(b,high))
        self.assertTrue(quotes.complete(b,low))
        self.assertFalse(quotes.complete(b,high[1:]))
        self.assertFalse(quotes.complete(b,list(reversed(high))))
        self.assertFalse(quotes.complete(b,high[:3]+[high[2]]))
        self.assertFalse(quotes.complete(b,[*high[:2],(*high[2][:2],2494.01,*high[2][3:]),high[3]]))
        self.assertFalse(quotes.complete(b,high[:3]+[(b[0]*1000+60000,0,*high[-1][2:])]))
        for ticks,expected in ((high,"tp"),(low,"sl")):
            self.assertEqual(replay.decide_exit(1,b,2495.,2505.,.03,ticks,True)[0],expected)
            self.assertEqual(replay.decide_exit(1,b,2495.,2505.,.03,ticks,False)[0],"unclear")
        # Neither a synthetic spread nor a non-matching range can override verified Ask.
        self.assertEqual(replay.decide_exit(-1,b,2507.,2490.,2.,low,True)[0],"")
        self.assertEqual(replay.decide_exit(-1,b,2506.05,2490.,.03,low,True,2)[0],"sl")

    def test_11_coverage_is_per_minute_and_source(self):
        b1,b2,b3=self.test[:3]
        self.add(self.src,path_for(b1)+path_for(b2)[:-1])
        self.add("other",path_for(b3))
        self.assertEqual(quotes.read_window(self.db_path,self.src,self.test,lambda:False),{b1[0]:path_for(b1)})
        self.assertFalse(quotes.read_window(self.db_path,self.src,self.test,lambda:True))
        with mock.patch.object(quotes,"MAX_QUOTES",6):
            self.assertFalse(quotes.read_window(self.db_path,self.src,self.test,lambda:False))
        with self.assertRaises(ValueError):
            quotes.describe({b1[0]:path_for(b1)[:-1]},self.val,self.test)
        with self.assertRaises(ValueError):
            quotes.describe({self.train[0][0]:path_for(self.train[0])},self.val,self.test)

    def test_large_tick_sets_use_checked_pages_and_survive_a_cold_replay(self):
        from engine.journal import Archive
        for b in self.val+self.test:
            self.add(self.src,path_for(b))
        with mock.patch.object(quotes,"PAGE_TARGET",320):
            report,extra=research.work(self.bars,self.spec,"Mẫu","",[],self.j.path,dict(receipts=1,roundtrip_per_lot=3),
                                     False,threading.Event(),lambda *_:None,archive=self.j.archive)
            q=report["quotes"]
            self.assertGreater(len(q["blocks"]),1)
            self.assertEqual(q["count"],4*(len(self.val)+len(self.test)))
            key=self.j.record_trial(self.src,1,report,extra)
            self.assertTrue(replay.consistent(report))
            self.assertTrue(research.candidate(self.j,self.src,key)["compatible"])
            storage=Archive(self.home)
            cold=quotes.reopen(storage,q,self.val,self.test)
            self.assertEqual(cold.get(self.test[-1][0]),path_for(self.test[-1]))
            self.assertEqual(cold.get(self.val[0][0]),path_for(self.val[0]))
            cold.cancelled=lambda:True
            with self.assertRaises(InterruptedError):
                cold.get(self.test[-1][0])
            self.assertTrue(storage.verified_sample(report["data"],report["split"],report["policy"]["dataset"],q,report=report))
            bad=dict(q,blocks=q["blocks"][1:])
            with self.assertRaises(ValueError):
                quotes.reopen(storage,bad,self.val,self.test)
            backup=self.j.checkpoint()
            self.assertEqual(backup["objects"],3+len(q["blocks"]))
            self.assertTrue(self.j.verify_backup(backup,drill=True))
            storage.path(q["blocks"][1]).unlink()
            self.assertFalse(storage.verified_sample(report["data"],report["split"],report["policy"]["dataset"],q,report=report))
            self.assertFalse(research.candidate(self.j,self.src,key)["compatible"])

    def test_11_replay_archive_recovery_and_loss_of_evidence(self):
        for b in (self.train[-1],*self.val,*self.test):
            self.add(self.src,path_for(b))
        report,extra=research.work(self.bars,self.spec,"Mẫu","",[],self.j.path,dict(receipts=1,roundtrip_per_lot=3),
                             False,threading.Event(),lambda *_:None)
        q=report["quotes"]
        self.assertEqual(q["validation"],len(self.val))
        self.assertEqual(q["test"],len(self.test))
        self.assertEqual(q["count"],4*(len(self.val)+len(self.test)))
        self.assertTrue(report["orders"])
        self.assertTrue(all(x["entry_quoted"] and x["B"]["verified_minutes"]>0 and x["spread"]==.03
                            for x in report["orders"]))
        self.assertTrue(replay.consistent(report))
        self.assertFalse(replay.consistent(dict(report,quotes=dict(q,count=0))))
        with self.assertRaises(Damaged):
            self.j.record_trial(self.src,1,report,dict(extra,_quotes=None))
        key=self.j.record_trial(self.src,1,report,extra)
        self.assertNotIn("_quotes",self.j.archive.load(key)["experiment"])
        self.assertTrue(research.candidate(self.j,self.src,key)["compatible"])
        backup=self.j.checkpoint()
        self.assertEqual(backup["objects"],3)
        self.assertTrue(self.j.verify_backup(backup,drill=True))
        self.j.archive.path(q["ref"]).write_bytes(b"partial")
        self.assertEqual(research.select(self.j,dict(self.spec,equity=10000)),(None,None,None))

    def test_11_entry_and_ambiguous_candle_in_same_pass(self):
        p=fit_policy("factor",self.train)
        b=self.test[121]
        b[2]=b[1]+100
        b[3]=b[1]-100
        def replay_one(path):
            with mock.patch.object(replay,"scores",return_value=[99.]*len(self.test)):
                return replay.simulate(p,self.test,replay.costs(self.spec),include=True,tick_map=path)["orders"][0]
        ambiguous=replay_one({})
        self.assertEqual(ambiguous["A"]["status"],"unknown")
        for high_first,label in ((True,"tp"),(False,"sl")):
            row=replay_one({b[0]:path_for(b,high_first)})
            self.assertEqual(row["A"]["reason"],label)
            self.assertEqual(row["A"]["entry"],row["B"]["entry"])

    def test_13_worker_prepares_without_committing_damaged_input(self):
        self.add(self.src,path_for(self.val[0]))
        report,extra=research.work(self.bars,self.spec,"Kiểm tra mã nguồn","",[],self.j.path,None,False,
                              threading.Event(),lambda *_:None,archive=self.j.archive)
        self.assertNotIn("_quotes",extra)
        self.assertNotIn("_sample",extra)
        self.assertEqual(extra["_prepared"].ticks,report["quotes"]["ref"])
        self.assertFalse(self.j.trials(self.src))
        self.j.archive.path(report["quotes"]["ref"]).write_bytes(b"partial")
        with self.assertRaises(Damaged):
            self.j.record_trial(self.src,1,report,extra)
        self.assertFalse(self.j.trials(self.src))

    def dense(self,n=145):
        # Average XAUUSD activity can easily exceed 80,000 ticks per study.
        for b in self.val+self.test:
            b[5]=n
            o,h,l,c=b[1:5]
            prices=[o,h,l]+[o]*(n-4)+[c]
            self.add(self.src,[(b[0]*1000+i//2,i%2,px,px+.03,6) for i,px in enumerate(prices)])

    def test_11_dense_path_roundtrip_every_minute(self):
        import json
        from engine.safeio import canonical, digest
        self.dense()
        paths=quotes.read_window(self.db_path,self.src,self.val+self.test,lambda:False)
        self.assertEqual(len(paths),len(self.val)+len(self.test))
        summary=quotes.describe(paths,self.val,self.test)
        self.assertGreater(summary["count"],80000)
        raw=canonical(quotes.payload(paths)).encode()
        self.assertLess(len(raw),summary["count"]*22)
        payload=json.loads(raw)
        self.assertTrue(quotes.verify(payload,summary,self.val,self.test))
        self.assertEqual(quotes.unpack(payload,self.val,self.test),paths)
        self.assertEqual(digest(raw),summary["ref"])
        for bad in (payload[::-1],payload+[payload[0]],payload[:-1],
                    [[payload[0][0],"AAAA"],*payload[1:]],[[self.train[0][0],payload[0][1]],*payload[1:]]):
            self.assertFalse(quotes.verify(bad,dict(summary,ref=digest(bad)),self.val,self.test))
        self.assertFalse(quotes.verify(payload,dict(summary,ref="f"*64),self.val,self.test))
        self.assertFalse(quotes.verify(payload,dict(summary,count=1),self.val,self.test))

    def test_11_minute_payload_bounded_and_exact(self):
        import base64,zlib
        b=self.test[0]
        path=path_for(b)
        path[-1]=(b[0]*1000+59999,0,path[-1][2],path[-1][3],2**32-1)
        paths={b[0]:path}
        packed=quotes.payload(paths)
        self.assertEqual(quotes.unpack(packed,self.val,self.test),paths)
        huge=base64.b64encode(zlib.compress(b"0"*400000)).decode("ascii")
        for bad in (huge,packed[0][1]+"AA==",packed[0][1][:-4],None):
            with self.assertRaises(ValueError):
                quotes.unpack([[b[0],bad]],self.val,self.test)
        path[-1]=(*path[-1][:-1],2**32)
        self.assertFalse(quotes.complete(b,path))

    def test_13_slow_cached_quote_check_never_blocks_or_enables_early(self):
        from concurrent.futures import ThreadPoolExecutor
        from engine.journal import Archive
        self.dense()
        report,extra=research.work(self.bars,self.spec,"Kiểm tra mẫu dày","",[],self.j.path,None,False,
                              threading.Event(),lambda *_:None,archive=self.j.archive)
        key=self.j.record_trial(self.src,1,report,extra)
        self.assertTrue(research.candidate(self.j,self.src,key)["compatible"])
        self.j.archive=Archive(self.home)
        ar=self.j.archive
        flag=threading.Event()
        with ThreadPoolExecutor(1) as pool:
            ar.scan_with(pool)
            pool.submit(flag.wait,2)
            self.assertFalse(research.candidate(self.j,self.src,key)["compatible"])
            self.assertTrue(ar.checking)
            self.assertFalse(ar.refresh_checks())
            flag.set()
            pool.submit(lambda:None).result(timeout=5)
            self.assertTrue(ar.refresh_checks())
            self.assertFalse(ar.checking)
            self.assertTrue(research.candidate(self.j,self.src,key)["compatible"])
            ar.path(report["quotes"]["ref"]).write_bytes(b"break")
            self.assertFalse(research.candidate(self.j,self.src,key)["compatible"])
            pool.submit(lambda:None).result(timeout=5)
            self.assertTrue(ar.refresh_checks())
            self.assertFalse(research.candidate(self.j,self.src,key)["compatible"])
            self.assertFalse(ar.checking)
