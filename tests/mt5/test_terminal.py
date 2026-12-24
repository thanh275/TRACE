import unittest
import tempfile
from pathlib import Path
from engine.journal import Journal
from engine.terminal import Terminal, FrameError, Denied, demo_rows, add_decision
from engine.safety import Safety
from sample import frame,ACCOUNT,account
from test_safety import CAPS,PROOF,NOW


def status(folder,session="-",ts=NOW,enabled=1,proof=None,running=True):
    return frame(folder,"guard",["guard","21.1",ts,ACCOUNT,"XAUUSD",session,enabled,1,1,
        "ok",10000,10000,"-","-",0,0,1,int(not running),0,0,0,0,"-",0,ts-2,0,0,ts if running else 0,0,
        proof or ("-" if session=="-" else PROOF["version"]),ts-1,ts//86400,"brackets-v2"])


def deals(folder,session,rows,ts=NOW):
    return frame(folder,"deals",["deals","21.1",ACCOUNT,"XAUUSD",session,ts,ts-100],
                 [*rows,["cost",7,4,.1]])


class TerminalChecks(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir=Path(temp.name).resolve()
        account(self.dir,now=NOW,terminal_trade=1)
        status(self.dir)
        self.t=Terminal(self.dir)
        self.a=self.t.read_account(NOW)
        self.g=self.t.read_guard(self.a)
        self.j=Journal(self.dir)
        self.addCleanup(self.j.close)
        self.s=Safety(self.j)
        self.proof=dict(PROOF,source=self.a["source"])

    def test_without_owner(self):
        for action in (lambda:self.t.permit(self.a,self.s.data,self.g,NOW),
                       lambda:self.t.order(self.a,self.s.data,{},NOW)):
            with self.assertRaises(Denied):
                action()
        for name in ["permit","run","intent","halt"]:
            self.assertFalse((self.dir/(name+".tsv")).exists())

    def test_01_protocol(self):
        self.s.activate(self.a,self.g,CAPS,self.proof,10000)
        self.t.permit(self.a,self.s.data,self.g,NOW)
        self.assertEqual(len((self.dir/"permit.tsv").read_text().strip().split("\t")),14)
        status(self.dir,self.s.data["session"])
        g=self.t.read_guard(self.a)
        self.s.observe(self.a,g)
        self.t.beat(self.a,self.s.data,g,True,NOW)
        plan=self.s.intention(self.a,g,self.s.data["strategy"],1,2498,2503,NOW)
        self.t.order(self.a,self.s.data,plan,NOW)
        self.assertEqual(len((self.dir/"intent.tsv").read_text().strip().split("\t")),13)
        with self.assertRaises(Denied):
            self.t.order(self.a,self.s.data,plan,NOW)
        self.s.halt()
        self.t.stop(self.a,self.s.data,"emergency",NOW)
        self.assertIn("emergency",(self.dir/"halt.tsv").read_text())
        self.t.beat(self.a,self.s.data,g,True,NOW)
        self.assertNotIn("\trun\t",(self.dir/"run.tsv").read_text())

    def test_02_reversed_partial_duplicate(self):
        session="cc"*16
        decision="12"*10
        self.s.activate(self.a,self.g,CAPS,self.proof,10000)
        session=self.s.data["session"]
        add_decision(self.j,self.a,dict(id=decision,price=2499,sl=2495,tp=2505,
            session=session,side=1,strategy="15"*10,volume=.1,created=NOW-25,state="prepared"))
        r=[["deal",17,780,55,(NOW-10)*1000,1,1,.06,2501,6,-.2,0,-.1,5,"-"],
           ["deal",15,779,55,(NOW-19)*1000,0,0,.04,2499,0,-.14,0,0,3,decision],
           ["deal",14,779,55,(NOW-20)*1000,0,0,.06,2500,0,-.21,0,0,3,decision]]
        deals(self.dir,session,r)
        g=dict(self.g,session=session)
        self.assertEqual(self.t.ingest(self.j,self.a,g)["added"],3)
        self.assertEqual(self.t.ingest(self.j,self.a,g)["added"],0)
        first=demo_rows(self.j,self.a["source"])[0]
        self.assertAlmostEqual(first["remaining"],.04)
        self.assertEqual(first["status"],"partial")
        self.assertIsNone(first["net"])
        r.append(["deal",18,781,55,(NOW-2)*1000,1,1,.04,2502,10,-.14,0,0,5,"-"])
        deals(self.dir,session,r)
        self.t.ingest(self.j,self.a,g)
        out=demo_rows(self.j,self.a["source"])[0]
        self.assertEqual(out["status"],"closed")
        self.assertEqual(len(out["fills"]),4)
        self.assertAlmostEqual(out["net"],15.21)
        self.assertAlmostEqual(out["slippage"],.6)
        self.assertEqual(out["reason"],5)
        r[0][9]=42
        deals(self.dir,session,r)
        with self.assertRaises(FrameError):
            self.t.ingest(self.j,self.a,g)

    def test_orderless_protective_close_requires_exact_matching_entry(self):
        session="cc"*16
        decision="12"*10
        add_decision(self.j,self.a,dict(id=decision,price=2499,sl=2495,tp=2505,
            session=session,side=-1,strategy="15"*10,volume=.01,created=NOW-25,state="filled"))
        opened=["deal",15,779,55,(NOW-19)*1000,0,1,.01,2499,0,0,0,0,3,"DEAL_REASON_EXPERT",decision]
        closed=["deal",17,0,55,(NOW-10)*1000,1,0,.01,2501,-2,0,0,0,4,"DEAL_REASON_SL","-"]
        g=dict(self.g,session=session)
        for index,value in [(3,56),(5,0),(6,1),(7,.02),(13,3),(14,"DEAL_REASON_TP"),(4,(NOW-22)*1000)]:
            bad=closed.copy()
            bad[index]=value
            deals(self.dir,session,[bad,opened])
            with self.assertRaises(FrameError):
                self.t.ingest(self.j,self.a,g)
            self.assertEqual(0,self.j.db.execute("SELECT COUNT(*) FROM fills").fetchone()[0])
        deals(self.dir,session,[closed,opened])
        self.assertEqual(self.t.ingest(self.j,self.a,g)["added"],2)
        self.assertEqual(self.t.ingest(self.j,self.a,g)["added"],0)
        row=demo_rows(self.j,self.a["source"])[0]
        self.assertEqual((row["status"],row["origin"],row["net"]),("closed","DEAL_REASON_SL",-2))

    def test_older_guard_remains_visible_without_permission_to_open(self):
        from engine.market import decode
        header,rows=decode(self.t.frame("guard"),"guard")
        self.assertEqual(header[-1],"brackets-v2")
        frame(self.dir,"guard",header[:-1],rows)
        previous=self.t.read_guard(self.a)
        self.assertFalse(previous["ready"])
        self.assertTrue(previous["connected"])
        self.assertEqual(previous["protection"],"legacy")
        with self.assertRaises(Denied):
            self.s.activate(self.a,previous,CAPS,self.proof,10000)

    def test_active_guard_must_be_fresh(self):
        status(self.dir,ts=NOW-50)
        with self.assertRaises(FrameError):
            self.t.read_guard(self.a)

    def test_04_management_does_not_transfer(self):
        self.s.activate(self.a,self.g,CAPS,self.proof,10000)
        sid=self.s.data["session"]
        decision={"id":"f3"*10,"strategy":PROOF["strategy"],"volume":.1,"side":1,"session":sid}
        a=dict(self.a,positions=[dict(ticket=44,id=42,ours=1,gold=1,volume=.07,side=0,sl=2497,tp=2505,entry=2499)])
        g=dict(self.g,session=sid,proof=PROOF["version"],owned=[42],flat=False,decision=decision["id"])
        for target in [2496,0,2501]:
            with self.assertRaises(Denied):
                self.t.manage(a,self.s.data,g,decision,"tighten",target,NOW)
        with self.assertRaises(Denied):
            self.t.manage(a,self.s.data,g,dict(decision,strategy="bb"*10),"tighten",2498,NOW)
        with self.assertRaises(Denied):
            self.t.manage(a,self.s.data,dict(g,owned=[]),decision,"reduce",2498,NOW)
        self.t.manage(a,self.s.data,g,decision,"tighten",2498,NOW)
        r=(self.dir/"manage.tsv").read_text().strip().split("\t")
        self.assertEqual(len(r),15)
        self.assertEqual(r[6],decision["id"])
        self.assertEqual(float(r[10]),.07)
        for new_tp in (0,2506,2499.8,2500.111):
            with self.assertRaises(Denied):
                self.t.manage(a,self.s.data,g,decision,"tighten",2498,NOW,new_tp)
        self.t.manage(a,self.s.data,g,decision,"tighten",2498,NOW,2503)
        self.assertEqual(len((self.dir/"manage.tsv").read_text().strip().split("\t")),16)
        self.t.manage(a,self.s.data,g,decision,"tighten",2499.3,NOW+1,2506)
        self.assertFalse((self.dir/"intent.tsv").exists())

    def test_01_proof_and_session_handshake(self):
        self.s.activate(self.a,self.g,CAPS,self.proof,10000)
        sid=self.s.data["session"]
        self.t.permit(self.a,self.s.data,self.g,NOW)
        self.assertFalse(self.s.data["proof"]["accepted"])
        status(self.dir,sid,proof="ca"*32)
        other=self.t.read_guard(self.a)
        self.s.observe(self.a,other)
        self.assertFalse(self.s.data["proof"]["accepted"])
        self.t.beat(self.a,self.s.data,other,True,NOW)
        self.assertIn("\tpause\t",(self.dir/"run.tsv").read_text())
        status(self.dir,sid)
        same=self.t.read_guard(self.a)
        self.s.observe(self.a,same)
        self.assertTrue(self.j.control()["proof"]["accepted"])
        with self.assertRaises(Denied):
            self.t.permit(self.a,self.s.data,self.g,NOW+90)
        self.assertFalse((self.dir/"intent.tsv").exists())

    def test_08_cannot_take_over_different_ea_session(self):
        status(self.dir,"cd"*16)
        foreign=self.t.read_guard(self.a)
        with self.assertRaises(Denied):
            self.s.activate(self.a,foreign,CAPS,self.proof,10000)

    def test_02_fill_ack_requires_ledger_and_recent_history(self):
        from engine.terminal import final_response, FillConflict
        sid="af"*16
        plan=dict(session=sid,id="bb"*10,created=NOW-10,side=1,volume=.05)
        g=dict(self.g,session=sid,decision=plan["id"],result="filled",order=55,position=66)
        r=["deal",14,55,66,(NOW-8)*1000,0,0,.02,2500,0,-.21,0,0,3,plan["id"]]
        self.assertFalse(final_response(self.j,self.a,g,plan))
        for ts in [NOW-60,NOW+5]:
            deals(self.dir,sid,[],ts=ts)
            with self.assertRaises(FrameError):
                self.t.ingest(self.j,self.a,g)
        deals(self.dir,sid,[],ts=NOW-24)
        with self.assertRaises(FrameError):
            self.t.ingest(self.j,self.a,dict(g,last_deal_utc=NOW-1))
        deals(self.dir,sid,[r])
        self.t.ingest(self.j,self.a,g)
        self.assertFalse(final_response(self.j,self.a,g,plan))
        self.assertFalse(final_response(self.j,self.a,dict(g,result="rejected"),plan))
        self.assertTrue(final_response(self.j,self.a,dict(g,result="partial_final"),plan))
        self.assertFalse(final_response(self.j,self.a,dict(g,result="partial_final",position=72),plan))
        r2=list(r)
        r2[1],r2[7]=17,.03
        deals(self.dir,sid,[r2,r])
        self.t.ingest(self.j,self.a,g)
        self.assertTrue(final_response(self.j,self.a,g,plan))
        deals(self.dir,sid,[r])
        with self.assertRaises(FillConflict):
            self.t.ingest(self.j,self.a,g)

    def test_02_late_preflight_distinct_from_duplicate(self):
        from engine.terminal import BeforeDelivery
        self.s.activate(self.a,self.g,CAPS,self.proof,10000)
        status(self.dir,self.s.data["session"])
        g=self.t.read_guard(self.a)
        self.s.observe(self.a,g)
        p=self.s.intention(self.a,g,self.s.data["strategy"],1,2498,2503,NOW)
        with self.assertRaises(BeforeDelivery):
            self.t.order(self.a,self.s.data,p,NOW+3)
        self.assertFalse((self.dir/"intent.tsv").exists())
        self.t.order(self.a,self.s.data,p,NOW)
        with self.assertRaises(Denied) as e:
            self.t.order(self.a,self.s.data,p,NOW)
        self.assertNotIsInstance(e.exception,BeforeDelivery)
