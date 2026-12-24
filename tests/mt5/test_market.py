import tempfile
from pathlib import Path
import unittest
from time import time
from engine.market import Bridge, FrameError, decode, Market
from sample import account, bars, frame, ACCOUNT, series


class MarketChecks(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder=Path(self.tmp.name).resolve()
        self.now=int(time())
        self.bridge=Bridge(self.folder)
        self.m=Market(self.folder/"history.sqlite")
        self.addCleanup(self.m.close)

    def test_account_reject_invalid_and_truncated(self):
        for kw in [dict(environment="real"),dict(server="Other"),dict(bid="nan"),dict(ask="inf"),
                   dict(tick_size=0),dict(account=""),dict(currency="EUR"),dict(symbol="BTCUSD"),dict(equity="NaN"),
                   dict(ask=1),dict(step=-1),dict(version="21.0")]:
            with self.subTest(kw=kw), self.assertRaises(FrameError):
                account(self.folder,**kw)
                self.bridge.read_account(self.now)
        p=account(self.folder)
        p.write_bytes(p.read_bytes()[:-4])
        with self.assertRaises(FrameError):
            self.bridge.read_account(self.now)

    def test_heartbeat_and_orders(self):
        account(self.folder,now=self.now,rows=[
            ["position",6,44,1,1,0,.1,2450,2400,2700,12.2,-3,1000],["order",45,0,0,2,1,5000]])
        a=self.bridge.read_account(self.now)
        self.assertTrue(a["fresh"])
        self.assertEqual(a["positions"][0]["id"],44)
        self.assertTrue(a["foreign"])
        self.assertFalse(a["terminal_trade"])
        self.assertFalse(self.bridge.read_account(self.now+16)["fresh"])
        frame(self.folder,"status",["status","21.1",self.now,"wrong_account"])
        with self.assertRaises(FrameError):
            self.bridge.read_account(self.now)

    def test_immutable_series_and_tick_ordinal(self):
        account(self.folder)
        a=self.bridge.read_account(self.now)
        bars(self.folder,250,self.now)
        t=self.now*1000
        frame(self.folder,"ticks",["ticks","21.1",ACCOUNT,"XAUUSD","recorded",t-100,t],
          [[t,0,2499,2500,6],[t,1,2500,2501,6]])
        self.assertEqual(self.m.sync(self.bridge,a)["bars"],250)
        self.assertEqual(self.m.sync(self.bridge,a)["bars"],0)
        info=self.m.info(a)
        self.assertEqual((info["bars"],info["ticks"]),(250,2))
        self.assertEqual(len(self.m.slice(a,100)),100)
        self.assertEqual(len(self.m.ticks(a,t,t+1)),2)
        self.assertEqual(self.m.info(dict(a,account="ab"*16))["bars"],0)
        self.m.close()
        self.m=Market(self.folder/"history.sqlite")
        self.addCleanup(self.m.close)
        self.assertEqual(self.m.info(a)["bars"],250)

    def test_deep_queue_migration_resume_and_pause(self):
        now=self.now//900*900
        account(self.folder,now)
        a=self.bridge.read_account(now)
        bars(self.folder,3000,now)
        self.m.sync(self.bridge,a)
        with self.m.db:
            # The previous build already has M1 bars but no queue.
            self.m.db.execute("DELETE FROM tick_queue")
        self.assertEqual(self.m.past_page(self.bridge,a,now,deep=True),"requested")
        self.assertEqual(self.m.info(a)["tick_quality"]["waiting"],199)
        fields=(self.folder/"past.run").read_text().strip().split("\t")
        self.assertEqual(int(fields[-2]),(now-900)*1000)
        self.assertEqual(self.m.past_page(self.bridge,a,now+1,deep=True),"waiting")
        frame(self.folder,"past",["ticks","21.1",ACCOUNT,"XAUUSD","recorded",*fields[-2:]],[[fields[-2],0,2500,2500.02,6]])
        self.assertEqual(self.m.past_page(self.bridge,a,now+2,deep=True),"stored")
        self.assertGreater(self.m.info(a)["tick_quality"]["incomplete"],0)
        held=dict(a,positions=[{}])
        self.assertEqual(self.m.past_page(self.bridge,held,now+3,deep=True),"idle")
        self.assertEqual(self.m.past_page(self.bridge,a,now+4,deep=True,request=False),"idle")
        self.assertEqual(self.m.past_page(self.bridge,a,now+5,deep=True),"requested")
        self.assertEqual(self.m.info(a)["tick_quality"]["waiting"],198)
        self.assertEqual(int((self.folder/"past.run").read_text().split("\t")[-2]),(now-1800)*1000)
        start=self.m.db.execute("SELECT min(start) FROM tick_queue").fetchone()[0]
        self.assertEqual(start,now-3000*60)

    def test_beyond_chart_history_no_invented_candles(self):
        now=self.now//900*900
        account(self.folder,now)
        a=self.bridge.read_account(now)
        bars(self.folder,15,now)
        self.m.sync(self.bridge,a)
        ask=lambda t:self.m.past_page(self.bridge,a,t,deep=True)
        self.assertEqual(ask(now),"requested")
        self.assertEqual(ask(now+62),"requested")
        fields=(self.folder/"past.run").read_text().split()
        self.assertEqual(int(fields[-2]),(now-1800)*1000)
        frame(self.folder,"past",["ticks","21.1",ACCOUNT,"XAUUSD","recorded",*fields[-2:]],
               [[int(fields[-2]),0,2490,2490.1,6]])
        self.assertEqual(ask(now+64),"stored")
        state=self.m.info(a)
        self.assertEqual(state["bars"],15)
        self.assertEqual(state["tick_quality"]["verified"],0)
        self.assertEqual(state["extended"],dict(attempted=1,received=1,ticks=1,oldest=now-1800))
        self.assertEqual(ask(now+65),"requested")
        self.assertEqual(ask(now+66),"waiting")
        self.assertEqual(ask(now+126),"requested")
        self.assertEqual(self.m.info(a)["extended"]["received"],1)
        self.assertEqual(self.m.info(a)["extended"]["attempted"],3)
        self.assertEqual(int((self.folder/"past.run").read_text().split()[-2]),(now-3600)*1000)
        bars(self.folder,30,now)
        self.m.sync(self.bridge,a)
        self.assertEqual(self.m.info(a)["extended"]["received"],0)
        self.assertEqual(self.m.info(a)["tick_quality"]["waiting"],1)

    def test_missing_quality_and_revisions(self):
        account(self.folder)
        a=self.bridge.read_account(self.now)
        data=list(series(20))
        data.pop(8)
        head=["bars","21.1",ACCOUNT,"XAUUSD","M1",data[-1][0]+60,self.now]
        frame(self.folder,"bars",head,data)
        self.m.sync(self.bridge,a)
        self.assertEqual(self.m.info(a)["gaps"],1)
        data[0][2]+=25
        frame(self.folder,"bars",head,data)
        self.m.sync(self.bridge,a)
        self.assertEqual(self.m.info(a)["conflicts"],1)
        self.assertNotEqual(self.m.slice(a,20)[0][2],data[0][2])
        data[-1][0]=head[5]
        frame(self.folder,"bars",head,data)
        with self.assertRaises(FrameError):
            self.m.sync(self.bridge,a)

    def test_only_same_price_flag_with_complete_minute_is_reviewed(self):
        account(self.folder,self.now)
        a=self.bridge.read_account(self.now)
        src=a["source"]
        t=(self.now//60-5)*60
        ticks=[(t*1000+i,0,x,x+.1,6) for i,x in enumerate((11.,12.,10.,11.5))]
        def put(rows,kind="ticks"):
            with self.m.db:
                self.m._insert(src,kind,rows,self.now)
            info=self.m.info(a)
            return info["conflicts"],info["reviewed_flags"]
        self.assertEqual(put(ticks[:3]),(0,0))
        flag=(*ticks[1][:4],134)
        self.assertEqual(put([flag]),(1,0))
        self.assertEqual(put([(t,11.,12.,10.,11.5,4,10,55,11.,.2)],"bars"),(1,0))
        self.assertEqual(put(ticks[3:]),(0,1))
        self.assertEqual(put([flag]),(0,1))
        self.assertEqual(self.m.ticks(a,t*1000,(t+60)*1000),ticks)
        self.assertEqual(self.m.db.execute("SELECT count(*) FROM conflicts").fetchone()[0],1)
        self.assertEqual(put([(*ticks[1][:4],130)]),(1,1))
        self.assertEqual(put([(*ticks[1][:3],12.2,134)]),(2,1))
        self.assertEqual(put([(*ticks[1][:2],11.9,12.1,134)]),(3,1))
        self.assertEqual(put([(*ticks[2][:4],262)]),(4,1))
        # A late extra tick breaks the count and invalidates prior metadata clearance.
        self.assertEqual(put([(t*1000+4,0,11.5,11.6,6)]),(5,0))

    def test_open_minute_flag_blocks_until_complete(self):
        from engine.market import quality_issue
        t=self.now//60*60
        account(self.folder,t+43)
        a=self.bridge.read_account(t+43)
        src=a["source"]
        ticks=[(t*1000+i,0,x,x+.1,6) for i,x in enumerate((11.,12.,10.,11.5))]
        with self.m.db:
            self.m._insert(src,"bars",[(t-60,11.,12.,10.,11.5,4,10,55,11.,.2)],t)
            self.m._insert(src,"ticks",ticks,t+43)
            self.m._insert(src,"ticks",[(*ticks[1][:4],134)],t+43)
        info=self.m.info(a)
        self.assertEqual((info["conflicts"],info["pending_flags"]),(1,1))
        self.assertEqual(quality_issue(info,{"state":"ok"}),"waiting")
        self.assertEqual(quality_issue(info,{"state":"mismatch"}),"indicators")
        self.assertEqual(quality_issue(self.m.info(dict(a,server_time=t+90)),{"state":"ok"}),"conflict")
        with self.m.db:
            self.m._insert(src,"bars",[(t,11.,12.,10.,11.5,4,10,55,11.,.2)],t+61)
        info=self.m.info(dict(a,server_time=t+61))
        self.assertEqual((info["conflicts"],info["reviewed_flags"],info["pending_flags"]),(0,1,0))
        self.assertIsNone(quality_issue(info,{"state":"ok"}))

    def test_open_price_or_ordinal_change_overrides_wait(self):
        from engine.market import quality_issue
        t=self.now//60*60
        account(self.folder,t+43)
        a=self.bridge.read_account(t+43)
        src=a["source"]
        with self.m.db:
            self.m._insert(src,"bars",[(t-60,11.,12.,10.,11.5,4,10,55,11.,.2)],t)
            self.m._insert(src,"ticks",[(t*1000,0,11.,11.1,6)],t+43)
            for ask in (11.1,11.2):
                self.m._insert(src,"ticks",[(t*1000,0,11.,ask,134)],t+43)
        self.assertEqual(quality_issue(self.m.info(a),{"state":"ok"}),"conflict")

    def test_repair_flag_minute_only_adds_missing_verified_quotes(self):
        from engine.market import quality_issue
        t=self.now//60*60-120
        account(self.folder,self.now)
        a=self.bridge.read_account(self.now)
        src=a["source"]
        rows=[(t*1000+i,0,x,x+.1,6) for i,x in enumerate((11.,12.,10.,11.5))]
        with self.m.db:
            self.m._insert(src,"bars",[(t,11.,12.,10.,11.5,4,10,55,11.,.2)],t+60)
            self.m._insert(src,"ticks",rows[:2]+rows[3:],t+50)
            self.m._insert(src,"ticks",[(*r[:4],134) for r in rows[:2]],t+51)
        self.assertEqual(quality_issue(self.m.info(a),{"state":"ok"}),"waiting")
        self.assertEqual(self.m.info(a)["repair_minutes"],[t])
        head=["ticks","21.1",a["account"],a["symbol"],"recorded",t*1000,(t+60)*1000-1]
        frame(self.folder,"past",head,rows)
        self.assertFalse(self.m.repair(self.bridge,a,t,self.now))
        self.assertTrue((self.folder/"past.run").is_file())
        self.assertFalse(self.m.repair(self.bridge,a,t,self.now+1))  # stale mailbox
        for bad in (rows[:3],rows+[(t*1000+5,0,11.5,11.6,6)],
                    [(*rows[0][:3],11.5,6),*rows[1:]], [(*rows[0][:4],4),*rows[1:]]):
            frame(self.folder,"past",head,bad)
            self.assertFalse(self.m.repair(self.bridge,a,t,self.now))
            self.assertEqual(self.m.info(a)["ticks"],3)
        frame(self.folder,"past",head,[(*r[:4],134) for r in rows])
        self.assertTrue(self.m.repair(self.bridge,a,t,self.now))
        self.assertEqual(self.m.info(a)["conflicts"],0)
        self.assertEqual(self.m.info(a)["reviewed_flags"],2)
        self.assertEqual(self.m.ticks(a,t*1000,(t+60)*1000),[*rows[:2],(*rows[2][:4],134),rows[3]])
        self.assertFalse((self.folder/"ticks.ack").exists())

    def test_link_guard(self):
        bogus=self.folder/"link"
        bogus.symlink_to(self.folder)
        with self.assertRaises((ValueError,FrameError)):
            Bridge(bogus)
        self.bridge.request(self.now)
        self.assertEqual(int((self.folder/"reader.run").read_text().strip()),self.now)

    def test_read_only_program(self):
        path=Path(__file__).resolve().parents[2]/"apps/mt5/terminal"
        body=(path/"TraceReader.mq5").read_text()+(path/"TraceCommon.mqh").read_text()
        for word in ("OrderSend","CTrade","TRADE_ACTION_","WebRequest","#import"):
            self.assertNotIn(word,body)

    def test_only_completed_costs_can_be_zero(self):
        account(self.folder)
        a=self.bridge.read_account(self.now)
        for count,lots,unknown,age in [(0,0,0,0),(2,.3,1,0),(1,.1,0,901)]:
            frame(self.folder,"fees",["fees","21.1",ACCOUNT,"XAUUSD",self.now-age,self.now,count,lots,0,unknown])
            self.assertIsNone(self.bridge.fee_sample(a))
        frame(self.folder,"fees",["fees","21.1",ACCOUNT,"XAUUSD",self.now,self.now,1,.1,0,0])
        self.assertEqual(self.bridge.fee_sample(a)["roundtrip_per_lot"],0)

    def test_incremental_coverage_and_receipts(self):
        account(self.folder,self.now)
        a=self.bridge.read_account(self.now)
        ref=self.now-self.now%60
        header=["bars","21.1",ACCOUNT,"XAUUSD","M1",ref,self.now]
        rows=list(series(1200,ref-1200*60))
        idx=set()
        for left,right in [(900,1200),(100,401),(600,720),(395,601),(0,110),(705,920),(0,1200)]:
            path=frame(self.folder,"history",header,rows[left:right])
            self.m.sync(self.bridge,a)
            idx.update(range(left,right))
            ordered=sorted(idx)
            detail=self.m.info(a)
            self.assertEqual(detail["bars"],len(ordered))
            self.assertEqual(detail["gaps"],sum(j!=i+1 for i,j in zip(ordered,ordered[1:])))
            self.assertEqual(int((self.folder/"history.ack").read_text().split()[-1]),rows[left][0])
        statements=[]
        self.m.db.set_trace_callback(statements.append)
        self.m.info(a)
        self.assertFalse(any("FROM ticks " in stmt or "FROM bars " in stmt for stmt in statements))
        old=(self.folder/"history.ack").read_bytes()
        path.write_bytes(path.read_bytes()[:-15])
        with self.assertRaises(FrameError):
            self.m.sync(self.bridge,a)
        self.assertEqual(old,(self.folder/"history.ack").read_bytes())
        self.assertTrue(self.m.has_new_bars(a,rows[-51][0],50))
        self.assertFalse(self.m.has_new_bars(a,rows[-51][0],51))

    def test_tick_ack_and_overlap(self):
        account(self.folder,self.now)
        a=self.bridge.read_account(self.now)
        t=self.now*1000-1000
        for offset in [0,500,750]:
            group=[[t+i,0,2500,2500.12,6] for i in range(offset,offset+500)]
            frame(self.folder,"ticks",["ticks","21.1",ACCOUNT,"XAUUSD","recorded",t+offset,t+offset+499],group)
            self.m.sync(self.bridge,a)
            self.assertEqual(int((self.folder/"ticks.ack").read_text().split()[-1]),group[-1][0])
        self.assertEqual(self.m.info(a)["ticks"],1250)

    def test_probe_never_acknowledges_pages_while_trace_is_running(self):
        import fcntl,io,runpy,json
        from contextlib import redirect_stdout
        from sample import aligned
        probe=runpy.run_path(str(Path(__file__).resolve().parents[2]/"scripts/mt5-read.py"))["probe"]
        home=self.folder/"probe"
        with redirect_stdout(io.StringIO()):
            self.assertEqual(probe(home,self.folder,1),2)
        self.assertFalse(home.exists())
        account(self.folder,self.now)
        t=self.now*1000
        ref=self.now-self.now%60
        frame(self.folder,"bars",["bars","21.1",ACCOUNT,"XAUUSD","M1",ref,self.now],aligned(800,ref-800*60))
        def page(t):
            frame(self.folder,"ticks",["ticks","21.1",ACCOUNT,"XAUUSD","recorded",t,t],[[t,0,2500,2500.02,6]])
        page(t-1)
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(probe(home,self.folder,1),0)
        self.assertEqual(json.loads(out.getvalue())["bars"],800)
        self.assertNotIn(ACCOUNT,out.getvalue())
        ack=self.folder/"ticks.ack"
        previous=ack.read_bytes()
        page(t)
        with (home/"instance.lock").open("r+b") as lock, redirect_stdout(io.StringIO()) as out:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            self.assertEqual(probe(home,self.folder,1),0)
        self.assertEqual(json.loads(out.getvalue())["ticks"],1)
        self.assertEqual(ack.read_bytes(),previous)
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(probe(home,self.folder,1),0)
        self.assertEqual(json.loads(out.getvalue())["ticks"],2)
        self.assertNotEqual(ack.read_bytes(),previous)

    def test_past_packet_ttl_and_binding(self):
        account(self.folder,self.now)
        bars(self.folder,1100,self.now)
        a=self.bridge.read_account(self.now)
        self.m.sync(self.bridge,a)
        page=lambda stamp,send=True:self.m.past_page(self.bridge,a,stamp,send)
        self.assertEqual(page(self.now),"requested")
        request=(self.folder/"past.run").read_text().split()
        first,last=map(int,request[-2:])
        self.assertEqual(last-first,899999)
        self.assertEqual(page(self.now+4),"waiting")
        self.assertEqual(request,(self.folder/"past.run").read_text().split())
        for who,ts in [("ab"*16,first),(ACCOUNT,first-900000)]:
            frame(self.folder,"past",["ticks","21.1",who,"XAUUSD","recorded",ts,ts+899999],[[ts,0,2500,2500.02,6]])
            self.assertEqual(page(self.now+8),"waiting")
        self.assertEqual(self.m.info(a)["ticks"],0)
        frame(self.folder,"past",["ticks","21.1",ACCOUNT,"XAUUSD","recorded",first,last],[[first,0,2500,2500.02,6]])
        self.assertEqual(page(self.now+14,False),"stored")
        self.assertEqual(self.m.info(a)["ticks"],1)
        self.assertEqual(page(self.now+15,False),"idle")
        self.assertEqual(page(self.now+16),"requested")
        here=(self.folder/"past.run").read_bytes()
        self.assertEqual(page(self.now+78),"requested")
        self.assertNotEqual((self.folder/"past.run").read_bytes(),here)
        self.assertEqual(self.m.info(a)["ticks"],1)

    def test_gap_profile_is_empirical_and_updates_after_backfill(self):
        from engine.market import gap_profile
        monday=1736121600
        ends=[monday+86400*i+21*3600+57*60 for i in range(5)]
        groups=[(v,v+63*60) for v in ends[:4]]
        weekend=(ends[4],ends[4]+2944*60)
        short=(monday+1200,monday+1800)
        q=gap_profile([short,*groups,weekend])
        self.assertEqual((q["repeated"],q["weekend"],q["other"]),(4,1,1))
        self.assertEqual(q["examples"][0]["missing"],9)
        account(self.folder,self.now)
        a=self.bridge.read_account(self.now)
        src=a["source"]
        vals=list(map(tuple,series(1000,monday)))
        with self.m.db:
            self.m._insert(src,"bars",vals[:12]+vals[18:],self.now)
        self.assertEqual(self.m.info(a)["breaks"]["examples"][0]["missing"],6)
        with self.m.db:
            self.m.db.execute("DELETE FROM bar_breaks WHERE src=?",(src,))
        self.assertEqual(self.m.info(a)["breaks"]["other"],1)
        with self.m.db:
            self.m._insert(src,"bars",vals[11:19],self.now)
        self.assertEqual(self.m.info(a)["gaps"],0)
        self.assertEqual(self.m.info(a)["breaks"]["other"],0)

    def test_retry_partial_passes_only_when_bid_and_volume_verified(self):
        stamp=self.now//900*900
        base=stamp-900
        account(self.folder,self.now)
        a=self.bridge.read_account(self.now)
        source=a["source"]
        price=2500.
        candles=[]
        paths=[]
        for minute in range(15):
            ts=base+60*minute
            candles.append((ts,price,price+.3,price-.1,price+.2,4,10,55,price,.3))
            for i,bid in enumerate((price,price+.3,price-.1,price+.2)):
                paths.append((ts*1000+i,0,bid,bid+.1,6))
        with self.m.db:
            self.m._insert(source,"bars",candles,self.now)
        page=lambda t:self.m.past_page(self.bridge,a,self.now+t)
        self.assertEqual(page(0),"requested")
        h=["ticks","21.1",ACCOUNT,"XAUUSD","recorded",base*1000,stamp*1000-1]
        frame(self.folder,"past",h,paths[:-1])
        self.assertEqual(page(1),"stored")
        detail=self.m.info(a)["tick_quality"]
        self.assertEqual((detail["verified"],detail["incomplete"]),(14,1))
        self.assertEqual(page(15),"idle")
        self.assertEqual(page(330),"requested")
        frame(self.folder,"past",h,paths)
        self.assertEqual(page(332),"stored")
        self.assertEqual(page(3600),"idle")
        info=self.m.info(a)
        self.assertEqual(info["tick_quality"]["verified"],15)
        self.assertEqual(info["tick_quality"]["incomplete"],0)
        self.assertEqual((info["ticks"],info["conflicts"]),(60,0))
        with self.m.db:
            self.m.db.execute("DELETE FROM tick_audit")
        self.assertEqual(page(3601),"idle")
        self.assertEqual(self.m.info(a)["tick_quality"]["verified"],15)
        # The packet total remains 60 despite a changed high.
        with self.m.db:
            self.m.db.execute("DELETE FROM tick_audit")
            self.m.db.execute("UPDATE bars SET h=h+1 WHERE t=?",(base,))
        self.assertEqual(page(3602),"requested")
        self.assertEqual(self.m.info(a)["tick_quality"]["incomplete"],1)
        self.assertEqual(self.m.past_page(self.bridge,dict(a,positions=[{}]),self.now+3800),"idle")

    def test_only_retry_replaced_inbound_snapshot_once(self):
        from engine.safeio import ChangingFile
        from unittest.mock import patch
        data=account(self.folder,self.now).read_bytes()
        with patch("engine.market.read_bytes",side_effect=[ChangingFile(),data]) as read:
            self.assertEqual(self.bridge.frame("account"),data)
            self.assertEqual(read.call_count,2)
        with patch("engine.market.read_bytes",side_effect=ChangingFile()) as read:
            with self.assertRaisesRegex(FrameError,"ổn định"):
                self.bridge.frame("account")
            self.assertEqual(read.call_count,2)
        with patch("engine.market.read_bytes",side_effect=ValueError("unsafe")) as read:
            with self.assertRaisesRegex(ValueError,"unsafe"):
                self.bridge.frame("account")
            self.assertEqual(read.call_count,1)
        self.assertFalse(any(self.folder.glob("*.ack")))
        self.assertFalse((self.folder/"intent.tsv").exists())

    def test_change_of_file_during_read_distinct_from_hardlink(self):
        import os
        from unittest.mock import patch
        from engine.safeio import ChangingFile,read_bytes
        p=account(self.folder,self.now)
        before=p.stat()
        alt=self.folder/"changed"
        alt.write_bytes(b"y"*before.st_size)
        os.utime(alt,ns=(before.st_atime_ns,before.st_mtime_ns+1000000000))
        with patch("engine.safeio.os.fstat",side_effect=[before,alt.stat()]):
            with self.assertRaises(ChangingFile):
                read_bytes(p)
        os.link(p,self.folder/"copy")
        with self.assertRaises(ValueError) as caught:
            self.bridge.frame("account")
        self.assertNotIsInstance(caught.exception,ChangingFile)

    def test_return_to_previous_source_repeats_receipt_not_ticks(self):
        t=self.now*1000
        first=None
        for who in (ACCOUNT,"aa"*16,ACCOUNT):
            account(self.folder,self.now,account=who)
            a=self.bridge.read_account(self.now)
            frame(self.folder,"ticks",["ticks","21.1",who,"XAUUSD","recorded",t,t],[[t,0,2500,2500.02,6]])
            counts=self.m.sync(self.bridge,a)
            self.assertEqual((self.folder/"ticks.ack").read_text().split()[1],who)
            self.assertEqual(counts["ticks"],0 if first==who else 1)
            self.assertEqual(self.m.info(a)["ticks"],1)
            first=first or who
