import json
import tempfile
import time
import threading
import unittest
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from engine import providers, qwen, chat
from engine.app import App
from engine.meter import Meter, estimate, peak, USD, Limit
from engine.safety import Denied

FLASH="deepseek-flash"
MONDAY=1736121600
DEEP=providers.config("deepseek",FLASH,10,1)
GPT=providers.config("chatgpt","fixture-model",4)
TAG="c"*32


class Providers(unittest.TestCase):
    def setUp(self):
        root=tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.home=Path(root.name).resolve()
        self.router=providers.Router(self.home)
        self.m=self.router.usage
        self.pool=ThreadPoolExecutor(2)
        self.addCleanup(self.pool.shutdown)
        self.addCleanup(self.router.shutdown)

    def pull(self):
        for _ in range(150):
            job=self.router.next_job()
            if job:
                return job
            time.sleep(.01)
        self.fail("No request")

    def test_external_api_routes_and_costs(self):
        for name,model,rate in [("openai","gpt-5.4-mini",750),("claude","claude-sonnet-4-6",3000),
                                ("gemini","gemini-3.1-flash-lite",250)]:
            self.assertRaises(providers.ServiceError,providers.config,name,FLASH,3,1)
            self.assertRaises(providers.ServiceError,providers.config,name,model,3,0)
            self.assertRaises(providers.ServiceError,providers.config,"deepseek",model,3,1)
            choice=providers.config(name,model,3,1)
            self.router.select(choice,TAG)
            self.assertEqual(self.router.status()["provider"],name)
            self.assertEqual(estimate(model,1000,0,0,MONDAY+50000),rate*1000)
            self.assertRaises(Limit,self.m.reserve,dict(choice,budget=.01),"study",24000,4000,MONDAY)
            future=self.pool.submit(self.router.run,"chat",qwen.answer,"Thử",None,{})
            req=self.pull()
            self.assertEqual((req["provider"],req["model"],req["effort"]),(name,model,"default"))
            self.router.deliver(req["id"],dict(text="OK",usage=dict(input=100,output=10)))
            self.assertEqual(future.result(timeout=2),"OK")
            self.assertGreater(self.m.view(int(time.time()))["today"][name]["reserved"],0)
        self.assertEqual(self.m.view(int(time.time()))["today"]["chatgpt"]["calls"],0)

    def test_api_note_and_watch_isolation(self):
        from engine import oversight
        from engine.journal import Memory
        from engine.safeio import digest
        mem=Memory(self.home,"test")
        self.addCleanup(mem.close)
        i=mem.add("note","Ghi chú riêng","lesson")
        mem.share(i,"openai",digest(mem.get(i)))
        for name,models in providers.API_MODELS.items():
            self.assertEqual("Ghi chú riêng" in str(mem.pack("",name)),name=="openai")
            choice=providers.config(name,models[0],10,1)
            raw=dict(oversight.OFF,mode="auto",calls=5,usd=.5)
            self.assertEqual(oversight.normalize(raw,choice),raw)
            self.assertRaises(Denied,oversight.normalize,dict(raw,usd=2),choice)
        self.assertNotIn("Ghi chú riêng",str(mem.pack("","chatgpt")))
        self.assertTrue(chat.sensitive("AIza"+"x"*35))

    def test_local_catalog_and_selected_transport(self):
        model="family/test:8b"
        def fake(route,payload=None,**opts):
            if route=="tags":
                return dict(models=[dict(name=n,size=500,digest="v") for n in
                         [model,"embed:8b","remote:8b","../bad:8b","test:cloud"]])
            if route=="show":
                return dict(capabilities=["embedding"] if payload["model"]=="embed:8b" else ["completion"],
                            remote_host="remote" if payload["model"]=="remote:8b" else "",
                            thinking=dict(values=[False,True]))
            self.assertEqual(route,"chat")
            self.assertEqual(payload["model"],model)
            self.assertTrue(payload["think"])
            return dict(message=dict(content="OK"),model=model,done=True,prompt_eval_count=10,eval_count=1)
        with patch("engine.qwen.local",side_effect=fake):
            items=qwen.catalog()
            self.assertEqual([i["name"] for i in items],[model])
            self.assertFalse(qwen.available("remote:8b")["ready"])
            self.assertFalse(qwen.available("embed:8b")["ready"])
            app=App(self.home/"second",self.home/"reader")
            try:
                app.local_models=items
                choice=providers.config("ollama",model,effort="on")
                for bad in (dict(choice,effort="high"),dict(choice,model="missing:8b")):
                    with self.assertRaises(Denied):
                        app.command(dict(op="nativeChoice",choice=bad))
                app.command(dict(op="nativeChoice",choice=choice))
                for kind in ("entry","chat","study"):
                    r=app.router.for_job(kind)
                    self.assertEqual(r.run(kind,qwen.respond,"test")[1]["model"],model)
                app.model_sample.record(100,dict(models=[dict(name=model,size=12),dict(name=qwen.MODEL,size=80)]))
                self.assertEqual(app.model_sample.view(100)["bytes"],12)
            finally:
                app.close()
            app=App(self.home/"second",self.home/"reader")
            self.addCleanup(app.close)
            self.assertEqual(app.router.choice,choice)
            self.assertEqual(app.model_sample.name,model)
            self.assertFalse(app.d["enabled"])

    def test_price_peak_cache_and_bounds(self):
        self.assertFalse(peak(MONDAY))
        self.assertTrue(peak(MONDAY+3600))
        self.assertFalse(peak(MONDAY+4*3600))
        self.assertTrue(peak(MONDAY+6*3600))
        self.assertFalse(peak(MONDAY+10*3600))
        self.assertFalse(peak(MONDAY+6*86400+6*3600))
        self.assertEqual(estimate(FLASH,1000,100,600,MONDAY+3600),243600)
        self.assertEqual(estimate(FLASH,1000,100,600,MONDAY),121800)
        self.assertEqual(estimate("deepseek-v4-pro",1000,100,600,MONDAY),475200)
        self.assertEqual(estimate(FLASH,1000,100,None,MONDAY,True),420000)
        for v in [-1,False,None,100000001,3.1415]:
            with self.assertRaises(ValueError):
                estimate(FLASH,1,v,0,MONDAY)
        with self.assertRaises(ValueError):
            estimate(FLASH,20,50,21,MONDAY)

    def test_usage_reservation_survives_reset_and_restart(self):
        first=self.m.reserve(DEEP,"study",10,900,MONDAY+3600)
        with self.assertRaises(Limit):
            self.m.reset()
        self.assertTrue(self.m.finish(first,1000,100,600))
        view=self.m.view(MONDAY)
        self.assertEqual((view["tokens"],view["cost"]),(1100,243600/USD))
        with self.assertRaises(ValueError):
            self.m.finish(first,1000,100,600)
        self.m.reset()
        view=Meter(self.home).view(MONDAY)
        self.assertEqual((view["tokens"],view["cost"]),(0,0))
        self.assertEqual(view["today"]["deepseek"],dict(calls=1,reserved=243600/USD))
        with self.assertRaises(Limit):
            self.m.reserve(dict(DEEP,calls=1),"study",10,900,MONDAY+5000)
        self.assertEqual(self.m.view(MONDAY+86400)["today"]["deepseek"]["calls"],0)

    def test_no_auto_repeat_or_active_session_on_relaunch(self):
        choice=dict(DEEP,calls=1)
        self.m.reserve(choice,"idea",2000,100,MONDAY)
        after=providers.Router(self.home,choice)
        self.assertFalse(after.status()["ready"])
        self.assertEqual(after.usage.view(MONDAY)["unknown"],1)
        with self.assertRaises(Limit):
            after.usage.reserve(choice,"chat",10,10,MONDAY)
        self.assertRaises(Limit,after.usage.reserve,dict(DEEP,budget=.01),"study",24000,4000,MONDAY+86400)

    def test_only_one_explicitly_shared_note_enters_remote_context(self):
        from engine.journal import Memory
        from engine.safeio import digest
        mem=Memory(self.home,"test")
        self.addCleanup(mem.close)
        mem.add("owner","do-not-export-ordinary-history")
        i=mem.add("note","Chỉ dùng ghi chú này.","lesson")
        mem.share(i,"deepseek",digest(mem.get(i)))
        for choice in [DEEP,GPT]:
            self.router.select(choice,TAG)
            pack=mem.pack("Thử","deepseek")
            future=self.pool.submit(self.router.run,"chat",qwen.answer,"Thử",pack,{})
            job=self.pull()
            self.assertNotIn("do-not-export",job["prompt"])
            self.assertEqual("Chỉ dùng ghi chú này." in job["prompt"],choice==DEEP)
            self.router.deliver(job["id"],dict(text="OK",usage=dict(input=100,output=10)))
            self.assertEqual(future.result(timeout=2),"OK")

    def test_private_context_does_not_reach_cloud_chat(self):
        self.router.select(DEEP,TAG)
        private=dict(giá_trị_USD="REDACT",vị_thế_AI="NEVER",
                 kiểm_tra_độc_lập=dict(frame="M5",available=23,needed=70,secret="SECRET"))
        result=self.pool.submit(self.router.run,"chat",qwen.answer,"Hôm nay?","HIDDEN",private)
        req=self.pull()
        self.assertEqual(req["provider"],"deepseek")
        self.assertIn("M5",req["prompt"])
        for s in ("REDACT","NEVER","HIDDEN","SECRET"):
            self.assertNotIn(s,json.dumps(req))
        self.router.deliver("not-this-call",dict(text="wrong"))
        self.router.deliver(req["id"],dict(text="Kết quả thử",usage=dict(input=400,output=24,hit=100)))
        self.assertEqual(result.result(timeout=2),"Kết quả thử")
        self.assertEqual(self.m.view(MONDAY)["tokens"],424)
        self.assertTrue(self.router.status()["tested"])

    def test_chatgpt_research_contract_no_fallback(self):
        self.router.select(GPT,TAG)
        future=self.pool.submit(self.router.run,"study",qwen.propose,"Phân tích M5",
              dict(timeframe="M5",count=900,owner="PRIVATE",through=91234567),"SECRET",["LOCAL"])
        job=self.pull()
        self.assertTrue(job["json"])
        self.assertIn("timeframe",job["prompt"])
        for x in ["PRIVATE","SECRET","LOCAL","91234567"]:
            self.assertNotIn(x,job["prompt"])
        proposal=dict(title="Mẫu thử",hypothesis="Giả lập",next="Thử lại",formula="close-open",
                      experiment="return bars.map(b=>b[4]-b[1]);",check=dict(metric="correlation",bars=2,margin=3))
        self.router.deliver(job["id"],dict(text=json.dumps(proposal),usage=dict(input=270,output=70)))
        data=future.result(timeout=2)
        self.assertEqual(data["metrics"]["version"],self.router.status()["version"])
        self.assertEqual(self.m.view(MONDAY)["cost"],0)
        self.assertEqual(data["metrics"]["provider"],"chatgpt")

    def test_repair_never_sends_training_example_values(self):
        self.router.select(DEEP,TAG)
        task=self.pool.submit(self.router.run,"study",qwen.repair_program,"close","return bars.map(b=>0);",
                             dict(total=2,compared=40,first=324,actual=5680.148,expected=5632.857))
        job=self.pull()
        self.assertNotIn("5680.148",job["prompt"])
        self.assertNotIn("5632.857",job["prompt"])
        self.assertIn('"compared":40',job["prompt"])
        self.router.deliver(job["id"],dict(text=json.dumps(dict(experiment="return bars.map(b=>b[4]);")),
                           usage=dict(input=450,output=36,hit=0)))
        self.assertTrue(task.result(timeout=2)[0].startswith("return bars"))

    def test_counted_partial_text_never_replayed_or_used_but_next_task_is_independent(self):
        self.router.select(dict(DEEP,effort="max",reconnect=True),TAG)
        for kind in ("explore","entry"):
            result=self.pool.submit(self.router.run,kind,qwen.respond,"Thử",cap=300)
            job=self.pull()
            self.router.deliver(job["id"],dict(error="length",text='{"verdict":"consistent"}',
                                               usage=dict(input=24,output=8192)))
            with self.assertRaisesRegex(providers.ServiceError,"giới hạn đầu ra"):
                result.result(timeout=2)
            self.assertIsNone(self.router.next_job())
            self.assertTrue(self.router.status()["ready"])
        result=self.pool.submit(self.router.run,"probe",qwen.probe)
        job=self.pull()
        self.router.deliver(job["id"],dict(text="Xong",usage=dict(input=13,output=1)))
        self.assertTrue(result.result(timeout=2))
        self.assertEqual(self.m.view(int(time.time()))["tokens"],2*(8192+24)+14)

    def test_ambiguous_partial_still_holds(self):
        self.router.select(DEEP,TAG)
        result=self.pool.submit(self.router.run,"explore",qwen.respond,"Thử",cap=300)
        job=self.pull()
        self.router.deliver(job["id"],dict(error="length"))
        with self.assertRaises(providers.ServiceError):
            result.result(timeout=2)
        self.assertFalse(self.router.status()["ready"])
        self.assertIsNone(self.router.next_job())

    def test_interrupted_billing_or_empty_stops_without_retry(self):
        for code in ("login","invalid","quota","interrupted","permission","billing","unavailable","timeout"):
            self.router.select(DEEP,TAG)
            result=self.pool.submit(self.router.run,"chat",qwen.answer,"Thử","",{})
            call=self.pull()
            self.router.deliver(call["id"],{"error":code})
            self.assertRaises(providers.ServiceError,result.result,timeout=2)
            self.assertFalse(self.router.status()["ready"])
            self.assertRaises(providers.ServiceError,self.router.run,"chat",qwen.answer,"Thử","",{})
            self.assertIsNone(self.router.next_job())
        self.assertEqual(self.m.view(MONDAY)["unknown"],8)

    def test_reject_sensitive_or_unknown_settings_without_dispatch(self):
        for x in (dict(GPT,provider="else"),dict(GPT,calls=True),dict(GPT,model="url/bad"),
                  dict(DEEP,budget=0),dict(DEEP,model="other"),dict(DEEP,calls=0)):
            self.assertRaises(providers.ServiceError,self.router.select,x,TAG)
        self.router.select(DEEP,TAG)
        for value in ("sk-"+"x"*20,"X@x.example","password: mock","mq-"+"f"*26,"Exness-MT5Trial"):
            self.assertTrue(chat.sensitive(value))
            self.assertRaises(providers.ServiceError,self.router.run,"chat",qwen.answer,value,"",{})
        self.assertIsNone(self.router.next_job())
        self.assertEqual(self.m.view(MONDAY)["by_model"],[])

    def test_local_effort_bound_to_model_advertisement(self):
        payload=dict(message={"content":"OK","thinking":"private"},done=True,model=qwen.MODEL,prompt_eval_count=30,eval_count=25)
        levels=qwen.thinking_levels({"thinking":{"values":[False,"low","medium","xhigh","bad","low"]}})
        self.assertEqual(levels,["off","low","medium","xhigh"])
        self.assertEqual(qwen.thinking_levels({"thinking":{"values":[True,False]}}),["on","off"])
        self.router.select(providers.config("ollama",qwen.MODEL,effort="xhigh"),"")
        with patch("engine.qwen.local",return_value=payload) as api,patch("engine.qwen.available",return_value=dict(ready=True,version="test",efforts=levels)):
            self.assertEqual(self.router.run("chat",qwen.answer,"Thử","",{}),"OK")
            self.assertEqual(api.call_args.args[1]["think"],"xhigh")
            self.router.select(providers.config("ollama",qwen.MODEL,effort="high"),"")
            with self.assertRaises(qwen.ModelUnavailable):
                self.router.run("chat",qwen.answer,"Thử","",{})
            self.assertEqual(api.call_count,1)
        with self.assertRaises(providers.ServiceError):
            self.router.select(dict(DEEP,effort="medium"),TAG)
        self.router.select(dict(DEEP,effort="max"),TAG)
        result=self.pool.submit(self.router.run,"chat",qwen.answer,"Thử","",{})
        req=self.pull()
        self.assertEqual((req["effort"],req["maximum"]),("max",8192))
        self.router.deliver(req["id"],dict(text="OK",usage=dict(input=20,output=8)))
        self.assertEqual(result.result(timeout=2),"OK")

    def test_local_token_counts_with_real_ollama_response_fields(self):
        payload=dict(message={"content":"Mẫu"},done=True,model=qwen.MODEL,prompt_eval_count=300,eval_count=51)
        with patch("engine.qwen.local",return_value=payload),patch("engine.qwen.available",return_value=dict(ready=True,version="test")):
            self.assertEqual(self.router.run("chat",qwen.answer,"Thử","",{}),"Mẫu")
        self.assertEqual(self.m.view(MONDAY)["tokens"],351)
        self.assertEqual(self.m.view(MONDAY)["cost"],0)

    def test_parallel_reservations_do_not_double_spend(self):
        def reserve():
            try:return self.m.reserve(dict(GPT,calls=1),"chat",5,1,MONDAY)
            except Limit:return 0
        ids=list(self.pool.map(lambda _:reserve(),range(10)))
        self.assertEqual(sum(bool(x) for x in ids),1)
        self.m.finish(max(ids),unsent=True)
        self.assertEqual(self.m.view(MONDAY)["today"]["chatgpt"]["calls"],0)

    def test_stop_cancels_queued_request_without_charge(self):
        self.router.select(DEEP,TAG)
        result=self.pool.submit(self.router.run,"chat",qwen.answer,"Thử","",{})
        for _ in range(100):
            if not self.router.outbox.empty():break
            time.sleep(.01)
        self.router.stopped.set()
        self.assertIsNone(self.router.next_job())
        self.assertRaises(providers.ServiceError,result.result,timeout=2)
        self.assertFalse(self.m.view(MONDAY)["by_model"])

    def test_native_pipe_service_and_chat_usage_roundtrip(self):
        """Run the shipped engine protocol on disposable files. No network or real model."""
        import os,select,subprocess,sys
        from engine.journal import Journal
        root=self.home/"app"
        exchange=self.home/"exchange"
        exchange.mkdir()
        j=Journal(root)
        j.put("settings",dict(research=True,web=False))
        j.put("provider",GPT)
        j.close()
        runner=r"""
from pathlib import Path
import sys, socket
sys.path.insert(0,sys.argv[1])
from engine.main import serve
def denied(*args,**kwargs):
    raise AssertionError("This protocol fixture has no network")
socket.socket.connect=denied
socket.getaddrinfo=denied
sys.exit(serve(Path(sys.argv[2]),Path(sys.argv[3]),False))
"""
        proc=subprocess.Popen([sys.executable,"-ISB","-c",runner,str(Path(__file__).resolve().parents[2]/"apps/mt5"),
                                str(root),str(exchange)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,bufsize=0,
                                env={"PATH":"/usr/bin:/bin","HOME":str(self.home)})
        cache=bytearray()
        def take(condition):
            until=time.monotonic()+8
            while time.monotonic()<until:
                if b"\n" not in cache:
                    if not select.select([proc.stdout],[],[],.25)[0]:
                        continue
                    part=os.read(proc.stdout.fileno(),100000)
                    self.assertTrue(part)
                    cache.extend(part)
                    continue
                line,_,tail=cache.partition(b"\n")
                cache[:]=tail
                data=json.loads(line)
                self.assertFalse(data.get("error") or data.get("fatal"))
                if "state" in data:
                    self.assertNotIn(TAG,json.dumps(data["state"]))
                    self.assertFalse(data["state"]["safety"]["enabled"])
                if condition(data):
                    return data
            self.fail("No controller reply")
        def send(**kw):
            proc.stdin.write((json.dumps(kw)+"\n").encode())
        try:
            initial=take(lambda p:"state" in p)["state"]
            self.assertFalse(initial["model"]["ready"])
            for n,choice in enumerate((DEEP,GPT),1):
                link=TAG if n==1 else "e"*32
                send(op="nativeChoice",choice=choice,link=link,market_epoch=initial["market_epoch"])
                info=take(lambda p,link=link:p.get("choiceReply")==link)
                self.assertEqual(info["selectedModel"],choice["model"])
                send(op="message",text="Trạng thái hiện nay?")
                job=take(lambda p:"nativeJob" in p)["nativeJob"]
                self.assertEqual(job["link"],link)
                self.assertEqual(job["provider"],choice["provider"])
                send(op="nativeResult",id=job["id"],reply=dict(text="Trả lời mô phỏng",usage=dict(input=121,output=24,hit=30)))
                completed=take(lambda p,n=n:p.get("state",{}).get("usage",{}).get("tokens")==145*n and not p["state"]["chat_busy"])["state"]
                self.assertEqual(len(completed["messages"]),2*n)
                self.assertEqual(completed["messages"][-1]["text"],"Trả lời mô phỏng")
                self.assertGreater(completed["usage"]["cost"],0)
                self.assertEqual(completed["usage"]["today"][choice["provider"]]["calls"],1)
            send(op="shutdown")
            self.assertEqual(proc.wait(timeout=5),0)
            self.assertFalse(list(exchange.glob("*.tsv")))
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=3)
            proc.stdin.close()
            proc.stdout.close()

    def test_native_choice_and_reset_are_separate_from_orders(self):
        app=App(self.home/"app",self.home/"test")
        self.addCleanup(app.close)
        app.command(dict(op="nativeChoice",choice=DEEP,link=TAG))
        self.assertTrue(app.router.external)
        self.assertFalse(app.model["tested"])
        self.assertFalse(app.d["enabled"])
        app.router.usage.finish(app.router.usage.reserve(DEEP,"study",10,15,MONDAY),10,5,3)
        self.assertEqual(app.state()["usage"]["tokens"],15)
        app.apply(app.request("reset_usage",{})["confirm"]["nonce"])
        self.assertEqual(app.state()["usage"]["tokens"],0)
        with self.assertRaises(Denied):app.command(dict(op="compare"))
        app.command(dict(op="nativeChoice",choice=providers.config("ollama",qwen.MODEL),link=""))
        self.assertFalse(app.router.external)
        self.assertFalse(app.d["enabled"])
