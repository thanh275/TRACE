"""Whole approval path in an ephemeral mailbox, with no terminal, network, model or host."""
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from engine import research, qwen
from engine.app import App
from engine.learning import scores
from engine.market import compare_indicators
from engine.replay import costs
from engine.safety import Denied
from engine.safeio import APP_HOME,EXCHANGE
from sample import ACCOUNT,account,aligned,frame
from test_terminal import status

class Session(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t=int(time.time())//86400*86400+60000
        cls.historical=list(aligned(2700,cls.t-6*86400-2700*60))
        cls.recent=list(aligned(800,cls.t-800*60))
        # A closed bar with a non-zero score must precede the simulated order.
        cls.proof={"protection":"ae"*32,"compiled":True,"tests":1}

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root=Path(self.tmp.name).resolve()
        self.folder=root/"mailbox"
        self.folder.mkdir()
        self.assertTrue(root!=APP_HOME and root not in EXCHANGE.parents)
        clock=patch("engine.app.now",return_value=self.t)
        self.clock=clock.start()
        self.addCleanup(clock.stop)
        self.app=App(root/"home",self.folder,proof=self.proof)
        self.addCleanup(self.app.close)
        self.app.settings.update(web=False,research=True)
        # This synthetic OHLC-only strategy has no historical ticks for a trailing policy.
        self.app.model={"name":qwen.MODEL,"ready":True,"version":"v1"}
        self.app.health.success("v1",time.monotonic())
        self.feed()
        self.app.profile["adaptive"]=False
        self.assertTrue(self.app.account["fresh"])
        self.assertEqual(self.app.quality["state"],"ok")

    def feed(self,session="-",proof=None,**changes):
        t=self.clock.return_value
        account(self.folder,t,terminal_trade=1,ask=2500.04,bid=2500,**changes)
        frame(self.folder,"bars",["bars","21.1",ACCOUNT,"XAUUSD","M1",self.t,t],self.recent)
        frame(self.folder,"fees",["fees","21.1",ACCOUNT,"XAUUSD",t,t,5,.1,7,0])
        status(self.folder,session,t,enabled=1,proof=proof)
        frame(self.folder,"deals",["deals","21.1",ACCOUNT,"XAUUSD",session,t,t-45],[["cost",7,5,.1]])
        frame(self.folder,"calendar",["calendar","21.1",ACCOUNT,t,0,t-86400,t+7*86400,"USD"],
              [[1,10,t+7200,0,0,3,1,"example","Example","-","-","-","-",0,0]])
        self.app.observe()

    def qualify(self):
        app=self.app
        a=app.account
        def fake_model(*args):
            return dict(title="Chu kỳ giả lập",hypothesis="Mẫu kiểm thử cố định",
                         formula="delta(close,2)/atr",experiment="return bars.map(b=>b[4]-b[1]);")
        result,proposal=research.work(self.historical,a,"Mẫu giả","",[],app.j.path,app.observed,
                        True,threading.Event(),lambda *args:None,proposer=fake_model)
        self.assertFalse(proposal["lab"]["equivalent"])
        self.assertNotIn(proposal["formula"],result["formulas"])
        self.assertTrue(result["eligible_history"],result["reason"])
        task=app.j.task("Thử nghiệm bằng mẫu",False)
        with patch("engine.journal.now",return_value=self.t-6*86400):
            ref=app.j.record_trial(app.src,task,result,proposal)
        app.j.progress(task,"done",result["reason"],100)
        self.assertEqual(app.j.archive.load(result["data"]),self.historical)
        self.assertIsNone(research.select(app.j,a)[0])
        policy=result["policy"]
        for i in range(60):
            period=app.profile["minutes"]
            start=self.t-(5-i//12)*86400+(i%12)*900
            if period>5:
                start=(self.t//86400-(5-i//12))*86400+7200+(i%12)*max(900,period*60)
            self.assertEqual(start%(60*period),0)
            sample=[list(self.recent[-1] if period==1 else self.historical[-1])]
            sample[0][0]=start-period*60
            b=dict(a,tick_ms=start*1000,utc=start,server_time=start)
            p=app.forwards.signal(b,sample,policy,ref,costs(a,app.observed),score=.9)
            self.assertEqual(p["status"],"open")
            done=app.forwards.update(b,[(start*1000+1000,0,2510,2510.04,6)])
            self.assertEqual(done[0]["status"],"closed")
        app.live,app.shadow,app.offer=research.select(app.j,a)
        self.assertTrue(app.offer and app.live)
        self.assertFalse(app.offer["approved"])
        self.assertEqual(app.eligible(),[])
        self.assertFalse((self.folder/"permit.tsv").exists())
        return {k:app.offer[k] for k in ("position","total","daily","version")}

    def bot_link(self,**rights):
        from engine import telegram
        app=self.app
        clock=patch("engine.telegram.now",side_effect=lambda:self.clock.return_value)
        clock.start()
        self.addCleanup(clock.stop)
        obj=dict(op="nativeTelegramLink",link="abcd"*8,scope=telegram.source_tag(app.src),
                 model=telegram.model_tag(app),**rights)
        app.command(obj)
        def send(command,offset=0,seq=None,link=obj["link"]):
            app.command(dict(op="nativeTelegramMessage",link=link,seq=seq or app.bot.last_update+1,
                             at=self.clock.return_value+offset,text=command))
            reply=app.bot.pop(app)
            return reply["text"] if reply else ""
        return send,obj

    def test_bot_only_owner_ask_never_executes_or_reveals_keys(self):
        app=self.app
        send,link=self.bot_link(alerts=True,ask=True)
        self.assertFalse(send("/status",offset=-90))
        self.assertFalse(send("/status",link="f"*32))
        self.assertIn("chưa bật",send("/status"))
        for command in ("/open buy M1","/close","/pause","/resume","/confirm 11111111"):
            self.assertTrue(send(command))
            self.assertIsNone(app.bot.challenge)
        self.assertIn("nhạy cảm",send("/ask 123456789:"+"x"*40))
        with patch("engine.qwen.answer",return_value="/close") as mock:
            self.assertFalse(send("/ask Mở lệnh đi?"))
            app.pending["bot"].result(timeout=1)
            app._finished()
            self.assertIn("/close",app.bot.pop(app)["text"])
            self.assertNotIn("giá_trị_USD",mock.call_args.args[2])
            self.assertFalse(app.memory.find())
            self.assertIsNone(app.bot.challenge)
            app.command(link)
            self.assertFalse(send("/status",seq=2))
        self.assertFalse(app.d["enabled"])
        self.assertFalse(any((self.folder/(kind+".tsv")).exists() for kind in ("intent","permit","halt")))

    def test_bot_idle_week_resets_sequence_only_for_fresh_messages(self):
        send,link=self.bot_link(alerts=True)
        self.assertIn("TRACE",send("/status",seq=82))
        self.app.command(link)
        self.assertEqual("",send("/status",seq=82))
        self.assertEqual("",send("/status",seq=12))
        self.clock.return_value+=7*86400+10
        self.assertEqual("",send("/status",offset=-80,seq=2))
        self.assertIn("TRACE",send("/status",seq=2))
        self.assertEqual("",send("/status",seq=2))

    def reviewed_signal(self,verdict="consistent",before_release=None,share=None):
        app=self.app
        response='{"verdict":"'+verdict+'","note":"Đã so sánh hướng và chi phí trên mẫu."}'
        if share is not None:
            response=response[:-1]+',"share":'+str(share)+'}'
        with patch("engine.qwen.respond",return_value=(response,dict(model="fixture",version="v1"))) as call:
            app._portfolio()
            self.assertFalse((self.folder/"intent.tsv").exists())
            self.assertIsNone(app.d["pending"])
            self.assertIn("entry",app.pending)
            app.pending["entry"].result(timeout=2)
            app._finished()
            self.assertEqual(call.call_count,1)
        if before_release:
            before_release()
        app._portfolio()
        self.assertNotIn("entry",app.pending)

    def telegram_signal(self):
        app=self.app
        send,link=self.bot_link(control=True,alerts=True)
        app.apply(app.request("manual_on",{})["confirm"]["nonce"])
        caps=self.qualify()
        q=app.request("activate",dict(caps,reviewed=True))
        app.apply(q["confirm"]["nonce"],q["nativeApproval"])
        self.feed(app.d["session"],app.d["proof"]["version"])
        self.reviewed_signal()
        self.assertIsNone(app.d["pending"])
        self.assertFalse((self.folder/"intent.tsv").exists())
        alert=app.bot.pop(app)["text"]
        self.assertIn("/open",alert)
        side="buy" if app.bot.signal["p"]["side"]>0 else "sell"
        self.assertIn("/open "+side+" M1",alert)
        return send,link,side

    def test_bot_confirm_one_protected_market_signal_only(self):
        app=self.app
        send,link,side=self.telegram_signal()
        self.assertIn("khung",send("/open "+side+" H1"))
        self.assertIn("SL",send("/open "+side+" M1"))
        confirm="/confirm "+app.bot.challenge["code"]
        self.assertIsNone(app.d["pending"])
        self.assertFalse((self.folder/"intent.tsv").exists())
        self.assertIn("đến EA",send(confirm))
        plan=app.d["pending"]
        self.assertTrue(plan["sl"]>0 and plan["tp"]>0)
        self.assertLessEqual(plan["risk"],app.d["caps"]["position"])
        path=self.folder/"intent.tsv"
        first=path.read_bytes()
        self.assertFalse(send(confirm,seq=app.bot.last_update))
        self.assertIn("hết hạn",send(confirm))
        self.assertEqual(first,path.read_bytes())
        app.command(link)
        self.assertFalse(send(confirm,seq=1))
        self.assertEqual(first,path.read_bytes())

    def test_bot_invalidates_stale_or_paused_confirmation(self):
        app=self.app
        send,link,side=self.telegram_signal()
        self.assertIn("SL",send("/open "+side+" M1"))
        answer="/confirm "+app.bot.challenge["code"]
        app.control.pause(True)
        self.assertIn("đổi",send(answer))
        self.assertFalse((self.folder/"intent.tsv").exists())
        app.control.pause(False)
        app._portfolio()
        self.assertIsNone(app.d["pending"])
        app.command(link)
        self.assertFalse(app.bot.signal)
        self.assertIn("tín hiệu",send("/open "+side+" M1"))
        self.assertFalse((self.folder/"intent.tsv").exists())

    def test_bot_confirm_close_fails_closed_if_position_changes(self):
        app=self.app
        send,link,side=self.telegram_signal()
        h=(self.folder/"guard.tsv").read_text().splitlines()[0].split("\t")
        h[8]="0"
        frame(self.folder,"guard",h,[["owned",56]])
        app.guard=app.terminal.read_guard(app.account)
        app.account["positions"]=[dict(id=56,ticket=89,ours=True,gold=True,volume=.01,side=0,
                                       entry=2500,sl=2498,tp=2506,profit=.5)]
        with patch.object(app,"observe"):
            self.assertIn("Đóng vị thế",send("/close"))
            answer="/confirm "+app.bot.challenge["code"]
            app.account["positions"][0]["volume"]=.02
            self.assertIn("đổi",send(answer))
            self.assertFalse((self.folder/"halt.tsv").exists())
            self.assertIn("Đóng vị thế",send("/close"))
            answer="/confirm "+app.bot.challenge["code"]
            self.assertIn("yêu cầu EA",send(answer))
            self.assertTrue(app.d["paused"])
            self.assertIn("\tclose\t",(self.folder/"halt.tsv").read_text())
            self.assertIn("hết hạn",send(answer))

    def test_variable_capital_exness(self):
        app=self.app
        value=3520.15
        self.feed(balance=value,equity=value,free=value)
        caps=self.qualify()
        self.assertEqual(app.live["report"]["basis"],value)
        self.assertEqual(app.offer["equity"],value)
        q=app.request("activate",dict(caps,reviewed=True))
        app.command(dict(op="confirm",nonce=q["confirm"]["nonce"],nativeApproval=q["nativeApproval"]))
        self.assertEqual(app.d["base"],value)
        self.assertEqual(app.d["peak"],value)
        self.assertFalse((self.folder/"intent.tsv").exists())

    def test_two_confirmations_and_handshake(self):
        app=self.app
        caps=self.qualify()
        with self.assertRaises(Denied):
            app.request("activate",dict(caps,reviewed=False))
        q=app.request("activate",dict(caps,reviewed=True))
        with self.assertRaises(Denied):
            app.command({"op":"confirm","nonce":q["confirm"]["nonce"],"authorization":"activate"})
        self.assertFalse(app.d["enabled"])
        self.assertFalse((self.folder/"permit.tsv").exists())
        q=app.request("activate",dict(caps,reviewed=True))
        app.command(dict(op="confirm",nonce=q["confirm"]["nonce"],nativeApproval=q["nativeApproval"]))
        self.assertTrue((self.folder/"permit.tsv").exists())
        self.assertFalse(app.d["proof"]["accepted"])
        self.assertFalse((self.folder/"intent.tsv").exists())
        self.assertFalse(app.state()["safety"]["active"])
        old=app.d["session"]
        self.clock.return_value+=46
        self.feed()
        self.assertTrue(app.can_redeliver())
        confirm=app.request("redeliver",{})
        app.apply(confirm["confirm"]["nonce"],confirm["nativeApproval"])
        self.assertEqual(app.d["session"],old)
        self.feed(old,app.d["proof"]["version"])
        self.assertTrue(app.d["proof"]["accepted"])
        self.assertFalse(app.can_redeliver())
        self.assertFalse(app.d["locks"])
        self.assertTrue(app.stop_binding())
        self.reviewed_signal()
        self.assertIn("\trun\t",(self.folder/"run.tsv").read_text())
        self.assertGreaterEqual(abs(scores(app.live["policy"],self.recent)[-1]),app.live["policy"]["threshold"])
        self.assertTrue((self.folder/"intent.tsv").exists())
        app.selected="trades"
        order=next(r for r in app.state()["orders"] if r["book"]=="demo")
        self.assertEqual(order["rationale"],app.live["policy"]["style"])
        self.assertIsNone(order["reason"])
        self.assertIsNone(order["commission"])
        opening=(self.folder/"intent.tsv").read_bytes()
        app._portfolio()
        self.assertEqual(opening,(self.folder/"intent.tsv").read_bytes())
        app.health.start("chat",time.monotonic()-40)
        app._portfolio()
        self.assertIn("\tpause\t",(self.folder/"run.tsv").read_text())
        self.assertFalse(app.state()["safety"]["active"])
        app.command({"op":"emergency"})
        self.assertFalse(app.state()["safety"]["stop"]["done"])
        self.assertIn("\temergency\t",(self.folder/"halt.tsv").read_text())
        self.assertTrue(app.d["pending"])

    def test_offer_on_other_frame_is_view_only_until_selected(self):
        app=self.app
        self.qualify()
        app.command(dict(op="frame_select",minutes=5))
        app.frames.refresh(app,False)
        items=app.state()["other_reviews"]
        self.assertEqual([e["minutes"] for e in items],[1])
        self.assertIsNone(app.state()["review"])
        self.assertIsNone(app.live)
        send,link=self.bot_link(alerts=True)
        app.bot.monitor(app)
        self.assertIn("M1",app.bot.pop(app)["text"])
        self.assertFalse(app.d["enabled"])
        self.assertFalse((self.folder/"permit.tsv").exists())
        app.command(dict(op="frame_select",minutes=1))
        app._portfolio()
        self.assertFalse(app.other_reviews())
        self.assertEqual(app.state()["review"]["stage"],"ready")
        self.assertFalse(app.d["enabled"])

    def test_stop_prevents_intent_and_start_never_grants(self):
        app=self.app
        caps=self.qualify()
        app._review_notice()
        self.assertEqual(app.alert["kind"],"approval")
        current=app.state()
        self.assertEqual(current["review"]["stage"],"ready")
        self.assertEqual(current["demo_progress"]["complete"],60)
        self.assertEqual(current["demo_progress"]["days"],5)
        self.assertEqual(app.j.events(1)[0]["kind"],"approval")
        self.assertEqual(app.j.events(1,category="risk")[0]["kind"],"approval")
        before=app.offer["version"]
        app.offer["version"]="e1"*32
        app.alert=None
        app._review_notice()
        self.assertIsNone(app.alert)
        app.offer["version"]=before
        app.alert=None
        app._review_notice()
        self.assertIsNone(app.alert)
        q=app.request("research_off",{})
        app.apply(q["confirm"]["nonce"])
        self.assertTrue(app.eligible())
        self.assertEqual(app.state()["review"]["stage"],"evidence")
        with self.assertRaises(Denied):
            app.request("activate",dict(caps,reviewed=True))
        for action in ("research_on","research_off"):
            app.apply(app.request(action,{})["confirm"]["nonce"])
            self.assertFalse(app.d["enabled"])
        self.assertFalse((self.folder/"intent.tsv").exists())

    def test_close_reopen_retains_60_on_five_days_until_expiry(self):
        app=self.app
        self.qualify()
        a=app.account
        before=app._demo_progress()
        self.assertEqual((before["complete"],before["days"]),(60,5))
        old=app.live["id"]
        home=app.home
        app.close()
        self.clock.return_value+=15*86400
        new=App(home,self.folder,proof=self.proof)
        self.addCleanup(new.close)
        new.live,new.shadow,new.offer=research.select(new.j,a,at=self.clock.return_value)
        self.assertTrue(new.j.archive.checking)
        self.assertFalse(new.live)
        for _,job in list(new.j.archive._checking.values()):
            job.result(timeout=3)
        self.assertTrue(new.j.archive.refresh_checks())
        new.live,new.shadow,new.offer=research.select(new.j,a,at=self.clock.return_value)
        self.assertEqual(new.live["id"],old)
        self.assertEqual(new._demo_progress(),before)
        self.assertFalse(new.d["enabled"])
        self.assertIsNone(research.select(new.j,a,at=before["until"]+1)[0])
        self.assertEqual(len(research.candidate(new.j,new.src,old)["forward"]),60)
        self.assertFalse((self.folder/"intent.tsv").exists())

    def active_account(self):
        app=self.app
        caps=self.qualify()
        q=app.request("activate",dict(caps,reviewed=True))
        app.apply(q["confirm"]["nonce"],q["nativeApproval"])
        self.feed(app.d["session"],app.d["proof"]["version"])
        return app

    def test_veto_has_no_side_effect_or_second_attempt(self):
        app=self.active_account()
        self.reviewed_signal("abstain")
        app._portfolio()
        self.assertFalse((self.folder/"intent.tsv").exists())
        self.assertIsNone(app.d["pending"])
        self.assertEqual(app.j.db.execute("SELECT state FROM trade_checks").fetchone()[0],"abstain")

    def test_late_model_never_replays_a_signal(self):
        app=self.active_account()
        def delay():
            self.clock.return_value+=46
            self.feed(app.d["session"],app.d["proof"]["version"])
        self.reviewed_signal(before_release=delay)
        self.assertFalse((self.folder/"intent.tsv").exists())
        self.assertIsNone(app.d["pending"])
        self.assertEqual(app.j.db.execute("SELECT state FROM trade_checks").fetchone()[0],"expired")

    def test_price_or_spread_moved_before_response(self):
        app=self.active_account()
        def change():
            app.account["ask"]+=2
            app.account["bid"]+=2
        self.reviewed_signal(before_release=change)
        self.assertFalse((self.folder/"intent.tsv").exists())
        self.assertIsNone(app.d["pending"])

    def test_disconnected_model_cannot_open_even_if_quote_is_fresh(self):
        from engine import providers
        app=self.active_account()
        with patch("engine.qwen.respond",side_effect=providers.ConnectionLost("offline")):
            app._portfolio()
            self.assertRaises(providers.ConnectionLost,app.pending["entry"].result,timeout=1)
            app._finished()
        app._portfolio()
        self.assertFalse((self.folder/"intent.tsv").exists())
        self.assertIsNone(app.d["pending"])
        self.assertIsNone(app.reviews_ai.ticket)

    def reconnect_during_signal(self,rows=(),elapsed=0,interrupted=False):
        from engine import providers
        app=self.app
        r=app.router
        r.select(providers.config("deepseek","deepseek-v4-pro",20,1,"max",reconnect=True),"b"*32)
        r.delays=(.01,)
        app.model=r.status()
        app.health.success(app.model["version"],time.monotonic())
        self.active_account()

        def receive():
            until=time.monotonic()+2
            while time.monotonic()<until:
                job=r.next_job()
                if job:
                    return job
                time.sleep(.005)
            self.fail("Expected an analysis request in the simulated outbox")

        app._portfolio()
        self.assertIn("entry",app.pending)
        first=receive()
        r.deliver(first["id"],dict(error="interrupted"))
        retry=receive()
        self.assertNotEqual(first["id"],retry["id"])
        self.assertEqual(first["prompt"],retry["prompt"])
        for private in (app.src,app.d["session"],"9348261","9348271"):
            self.assertNotIn(private,retry["prompt"])
        app._finished()
        app._portfolio()
        self.assertFalse(app.model["ready"])
        self.assertFalse((self.folder/"intent.tsv").exists())

        # Change the MT5 snapshot while the new request is in flight.
        # Separate expiration on a healthy feed from a silent MT5 interruption.
        if elapsed and not interrupted:
            for _ in range(0,elapsed,2):
                self.clock.return_value+=2
                self.feed(app.d["session"],app.d["proof"]["version"])
        elif rows or elapsed:
            self.clock.return_value+=elapsed
            self.feed(app.d["session"],app.d["proof"]["version"],rows=rows)
        self.assertEqual(bool(app.account["foreign"]),bool(rows))
        self.assertEqual(app._chat_context()["vị_thế_AI"],[])
        reply=dict(text='{"verdict":"consistent","note":"Tín hiệu giả định đã được kiểm tra."}',
                   usage=dict(input=128,output=23,hit=0))
        r.deliver(first["id"],reply)
        self.assertFalse(app.pending["entry"].done())
        self.assertFalse((self.folder/"intent.tsv").exists())
        with patch.object(app.terminal,"order",wraps=app.terminal.order) as delivery:
            r.deliver(retry["id"],reply)
            if interrupted:
                self.assertTrue(app.link.message)
                with self.assertRaises(providers.ServiceError) as failure:
                    app.pending["entry"].result(timeout=2)
                self.assertEqual(str(failure.exception),providers.ERRORS["cancelled"])
            else:
                self.assertFalse(app.link.message)
                app.pending["entry"].result(timeout=2)
            app._finished()
            app._portfolio()
            r.deliver(retry["id"],reply)
            app._portfolio()
            expected=not rows and not elapsed
            self.assertEqual(delivery.call_count,int(expected))
            self.assertEqual((self.folder/"intent.tsv").exists(),expected)
            self.assertEqual(bool(app.d["pending"]),expected)
            self.assertEqual(app.j.db.execute("SELECT count(*) FROM signals WHERE book='demo'").fetchone()[0],int(expected))
            self.assertEqual(app.reviews_ai.summary(app)["total"],0)
        self.assertIsNone(r.next_job())
        self.assertEqual(r.usage.view(int(time.time()))["unknown"],1)

    def test_reconnected_analysis_can_release_only_once(self):
        self.reconnect_during_signal()

    def test_external_position_during_retry_blocks_entry(self):
        self.reconnect_during_signal(rows=[["position",9348261,9348262,0,1,0,.01,2500.,0,0,.8,-.1,self.t-60]])

    def test_external_pending_order_during_retry_blocks_entry(self):
        self.reconnect_during_signal(rows=[["order",9348271,0,1,3,.02,self.t-11]])

    def test_expired_signal_during_retry_cannot_be_released(self):
        self.reconnect_during_signal(elapsed=46)

    def test_silent_mt5_gap_cancels_cloud_retry(self):
        self.reconnect_during_signal(elapsed=10,interrupted=True)

    def test_external_positions_survive_quit_and_reopen_without_becoming_ours(self):
        app=self.app
        positions=[["position",700+i,800+i,0,1,i%2,.01,2500.,0,0,.8,-.1,self.t-60] for i in range(3)]
        self.feed(rows=positions)
        original=(self.folder/"account.tsv").read_bytes()
        self.assertTrue(app.account["foreign"])
        self.assertEqual(len(app.account["positions"]),3)
        app._portfolio()
        app.command({"op":"quit"})
        self.assertTrue(app.exit_safe)
        app.close()
        new=App(app.home,self.folder,proof=self.proof)
        self.addCleanup(new.close)
        new.observe()
        new._portfolio()
        self.assertEqual((self.folder/"account.tsv").read_bytes(),original)
        self.assertTrue(new.account["foreign"])
        self.assertFalse(new.d["enabled"])
        self.assertEqual(new.reviews_ai.summary(new)["total"],0)
        self.assertFalse(any((self.folder/(name+".tsv")).exists() for name in ("manage","intent","halt","run","permit")))

    def test_quote_and_expiry(self):
        self.assertEqual(compare_indicators(self.recent,.01)["state"],"ok")
        self.clock.return_value+=60
        self.app.observe()
        self.assertFalse(self.app.account["fresh"])
        self.assertTrue(self.app.eligible())
        self.assertFalse((self.folder/"permit.tsv").exists())

    def test_window_and_training_material_required(self):
        app=self.app
        self.qualify()
        r=app.live["report"]
        key=app.j.archive.path(r["data"])
        body=key.read_bytes()
        key.unlink()
        self.assertIsNone(research.select(app.j,app.account)[0])
        key.write_bytes(body)
        # Replaced bytes need a fresh replay, even if the filename and contents match.
        self.assertIsNone(research.select(app.j,app.account)[0])
        self.assertTrue(app.j.archive.checking)
        self.assertTrue(app.eligible())
        self.assertTrue(app.j.archive._checking[r["data"]][1].result(timeout=6))
        self.assertTrue(app.j.archive.refresh_checks())
        self.assertIsNotNone(research.select(app.j,app.account)[0])
        with app.j.db:
            app.j.db.execute("UPDATE windows SET end=end-60 WHERE src=?",(app.src,))
        self.assertIsNone(research.select(app.j,app.account)[0])
        self.assertFalse((self.folder/"permit.tsv").exists())

    def test_emergency_reconnect_idempotence(self):
        app=self.app
        caps=self.qualify()
        q=app.request("activate",dict(caps,reviewed=True))
        app.apply(q["confirm"]["nonce"],q["nativeApproval"])
        sid=app.d["session"]
        ver=app.d["proof"]["version"]
        self.feed(sid,ver)
        with patch.object(app.terminal,"stop",side_effect=OSError):
            app.stop()
        self.assertFalse(app.stop_request["id"])
        self.assertIn("emergency",app.d["locks"])
        self.feed(sid,ver)
        first=app.stop_request["id"]
        self.assertTrue(first)
        self.feed(sid,ver)
        self.assertEqual(app.stop_request["id"],first)
        self.assertFalse(app.stop_request["ack"])
        self.assertFalse(app.stop_request["done"])
        self.assertFalse((self.folder/"intent.tsv").exists())

    def test_research_again_is_bound_to_a_single_offer(self):
        app=self.app
        caps=self.qualify()
        bad=dict(caps,version="ff"*32,reviewed=True)
        with self.assertRaises(Denied):
            app.request("activate",bad)
        q=app.request("review_risk",caps)
        self.assertFalse(app.j.next_task())
        app.apply(q["confirm"]["nonce"])
        self.assertTrue(app.j.next_task()["owner"])
        self.assertEqual(app.offer["decision"]["action"],"review_risk")
        with self.assertRaises(Denied):
            app.request("activate",dict(caps,reviewed=True))
        self.assertFalse(app.d["enabled"])
        self.assertFalse((self.folder/"permit.tsv").exists())

    def test_withdrawn_sample_or_wrong_terms_block_activation(self):
        app=self.app
        caps=self.qualify()
        with self.assertRaises(Denied):
            app.request("activate",dict(caps,daily=100.001,reviewed=True))
        q=app.request("activate",dict(caps,reviewed=True))
        app.j.archive.path(app.live["report"]["data"]).unlink()
        with self.assertRaises(Denied):
            app.apply(q["confirm"]["nonce"],q["nativeApproval"])
        self.assertFalse((self.folder/"permit.tsv").exists())
        self.assertFalse(app.d["enabled"])

    def test_12_realized_decline_cannot_be_hidden_by_a_good_simulation(self):
        from engine.ledger import save
        app=self.app
        self.qualify()
        ref=app.live["id"]
        self.assertTrue(app.live["facts"]["paper"]["total_r"]>0)
        with app.j.db:
            for n in range(20):
                p=dict(id=str(n),strategy=app.live["policy"]["id"],ref=ref,risk=10,created=self.t-100+n*2)
                save(app.j,app.src,p,"demo",p["created"]*1000,p["created"]*1000+500,
                     "closed",-2,.2,0,.01,.1,-3,True,"DEAL_REASON_SL")
        self.assertTrue(research.candidate(app.j,app.src,ref)["facts"]["demo"]["declined"])
        app.next_scan=True
        app._portfolio()
        self.assertFalse(app.live)
        self.assertFalse(app.offer)
        self.assertTrue(app.j.get("last_retired:"+app.src))
        self.assertEqual(app.j.trials(app.src)[0]["state"],"retired")
        self.assertIn("Demo",app.alert["title"])
        self.assertFalse((self.folder/"permit.tsv").exists())

    def test_13_measurement_from_local_write_to_evidence_and_stop_ack(self):
        from engine.terminal import GUARD_FIELDS, demo_rows
        from test_terminal import deals
        app=self.app
        caps=self.qualify()
        q=app.request("activate",dict(caps,reviewed=True))
        app.apply(q["confirm"]["nonce"],q["nativeApproval"])
        sid=app.d["session"]
        self.feed(sid,app.d["proof"]["version"])
        self.reviewed_signal()
        order=app.d["pending"]
        self.assertTrue(order)
        t=self.t
        def guard_frame(**kw):
            p=status(self.folder,sid,t,proof=app.d["proof"]["version"])
            h=p.read_text().splitlines()[0].split("\t")
            fields=dict(zip(GUARD_FIELDS,h))
            fields.update(kw)
            frame(self.folder,"guard",[fields[k] for k in GUARD_FIELDS])
        guard_frame(decision=order["id"],order=80,position=45,result="filled",last_deal_utc=t)
        app.observe()
        self.assertIsNotNone(app.d["pending"])
        a=demo_rows(app.j,app.src)[0]
        self.assertIn("response_ms",a["timing"])
        self.assertNotIn("confirmed_ms",a["timing"])
        side=0 if order["side"]>0 else 1
        deals(self.folder,sid,[
            ["deal",50,80,45,t*1000,0,side,order["volume"],order["price"],0,-.1,0,0,3,order["id"]],
            ["deal",51,81,45,t*1000+10,1,1-side,order["volume"],order["price"],0,-.1,0,0,5,"-"]],t)
        app.timers.pop("deals",None)
        app.observe()
        b=demo_rows(app.j,app.src)[0]
        self.assertEqual(b["status"],"closed")
        self.assertFalse(app.d["pending"])
        self.assertGreaterEqual(b["timing"]["confirmed_ms"],b["timing"]["response_ms"])
        self.assertGreaterEqual(b["timing"]["write_ms"],0)
        self.assertEqual(b["analysis"]["verdict"],"consistent")
        self.assertEqual(app.reviews_ai.summary(app)["total"],1)
        text='{"verdict":"reviewed","note":"Kết quả sau phí cần đối chiếu thêm."}'
        with patch("engine.qwen.respond",return_value=(text,dict(model="fixture",version="v1"))) as review:
            self.assertTrue(app.reviews_ai.next(app,t))
            app.pending["outcome"].result(timeout=1)
            app._finished()
            prompt=review.call_args.args[0]
            self.assertNotIn(order["id"],prompt)
            self.assertNotIn(app.account["account"],prompt)
            self.assertNotIn(str(order["price"]),prompt)
            self.assertIn("net_r",prompt)
            self.assertEqual(app.reviews_ai.summary(app)["complete"],1)
            self.assertFalse(app.reviews_ai.next(app,t+60))
        app.stop()
        guard_frame(ack=app.stop_request["id"],lock="emergency")
        app.observe()
        self.assertTrue(app.stop_request["done"])
        self.assertGreaterEqual(app.stop_request["flat_ms"],app.stop_request["ack_ms"])
        self.assertIn("emergency",app.d["locks"])

    def test_31_editing_limits_replays_exact_amounts_and_does_not_activate(self):
        app=self.app
        original=self.qualify()
        changed=dict(original,position=9.25,total=17.1,daily=29.00)
        record=app.command(dict(op="simulate_caps",**changed))["estimate"]
        self.assertFalse(app.d["enabled"])
        self.assertIsNone(app.confirm.pending)
        self.assertTrue(record["result"]["suitable"])
        self.assertEqual(record["result"]["position"],9.25)
        self.assertEqual(record["result"]["total"],17.1)
        self.assertEqual(record["result"]["daily"],29)
        self.assertNotEqual(record["result"]["net"],app.offer["net"])
        self.assertFalse((self.folder/"permit.tsv").exists())
        for edit in ({"position":.001},{"position":True},{"daily":1},{"daily":float("nan")},{"version":"old"}):
            with self.assertRaises(Denied):
                app.command(dict(dict(op="simulate_caps",**changed),**edit))
        low=dict(changed,position=.01)
        test=app.command(dict(op="simulate_caps",**low))["estimate"]
        self.assertEqual(test["result"]["filled"],0)
        self.assertFalse(test["result"]["suitable"])
        with self.assertRaises(Denied):
            app.request("activate",dict(low,reviewed=True))
        q=app.request("activate",dict(changed,reviewed=True))
        self.assertEqual(q["confirm"]["detail"]["estimate"],record["result"])
        self.assertFalse((self.folder/"permit.tsv").exists())
        app.apply(q["confirm"]["nonce"],q["nativeApproval"])
        item=app.j.archive.load(app.d["proof"]["approval"])
        self.assertEqual(app.d["caps"],record["caps"])
        self.assertTrue(item["limits_edited"])
        self.assertEqual(item["decision"]["estimate"],record["result"])
        self.assertFalse((self.folder/"intent.tsv").exists())

    def test_bound_strategy_waits_if_caps_cannot_size_the_minimum_lot(self):
        app=self.app
        self.qualify()
        policy=app.live["policy"]["id"]
        live,shadow,offer=research.select(app.j,app.account,policy,
                           approved_caps=dict(position=.01,total=1,daily=1))
        self.assertIsNone(live)
        self.assertIsNone(offer)
        self.assertTrue(shadow)
        self.assertFalse(shadow["ok"])
        self.assertFalse((self.folder/"intent.tsv").exists())
