import unittest
from sample import series
from engine.learning import fit_policy
from engine.replay import costs, decide_exit, simulate, summarize, evaluate, limits_study, validate_evidence, STANDARDS

SPEC=dict(equity=10000,point=.01,tick_size=.01,tick_value=1,contract=100,minimum=.01,step=.01,maximum=100,
          stops=5,ask=2500.2,bid=2500,swap_mode=1,swap_long=-10,swap_short=1)


def positive_sample():
    r=evaluate(list(series(1800,1735689600)),SPEC,None,lambda *_:True,observed={"roundtrip_per_lot":4,"receipts":2})
    rows=[]
    for i in range(200):
        t=r["split"]["end"]+86400*(i//20+1)+(i%20)*900
        pnl=1.5 if i%4 else -1
        path=[[0.,-.1],[pnl,pnl]] if pnl>0 else [[0.,pnl]]
        rows.append(dict(pnl=pnl,risk=1,day=(t+60)//86400,signal=t,complete=True,strategy=r["choice"],marks=path))
    return r,rows


class ReplayChecks(unittest.TestCase):
    def test_11_ambiguous(self):
        bar=[1000,10,14,6,12,50,2,0,0,1]
        self.assertEqual(decide_exit(1,bar,8,13,.02)[0],"unclear")
        self.assertEqual(decide_exit(-1,bar,13,8,.02)[0],"unclear")
        self.assertEqual(decide_exit(1,bar,8,13,.02,[(1000000,0,10,10.2,1),(1000100,0,7.9,8,1)],True)[0],"sl")
        self.assertEqual(decide_exit(1,bar,8,13,.02,[(1000100,0,13,13.2,1)],False)[0],"unclear")
        self.assertEqual(decide_exit(-1,bar,13,8,.02,[(1000100,0,7.5,7.7,1)],True)[0],"tp")
        bar[1]=6
        self.assertEqual(decide_exit(1,bar,8,13,.02),("sl",6))

    def test_two_books_and_costs(self):
        rows=list(series(1200))
        p=fit_policy("factor",rows[:400])
        k=costs(SPEC)
        self.assertFalse(k["measured"])
        self.assertGreater(k["fee"],0)
        sim=simulate(p,rows[400:],k,include=True)
        self.assertTrue(sim["orders"])
        for order in sim["orders"]:
            self.assertEqual(order["A"]["entry"],order["B"]["entry"])
            self.assertLess(order["signal"],order["A"]["opened"])
            self.assertGreater(order["B"]["cost"],0)
            self.assertTrue(order["A"]["original_sl"]==order["B"]["original_sl"])
        self.assertNotEqual(sim["A"]["net"],sim["B"]["net"])
        self.assertLessEqual(sim["B"]["trades"],sim["opportunities"])
        self.assertEqual(sim["basis"],10000)

    def test_equity_from_mt5_no_implicit_default(self):
        rows=list(series(1500))
        p=fit_policy("factor",rows[:400])
        for amount in (200.13, 87316.55):
            k=costs(dict(SPEC,equity=amount))
            self.assertEqual(simulate(p,rows[400:],k)["basis"],amount)
            r=evaluate(rows,dict(SPEC,equity=amount),None,lambda *_:True)
            self.assertEqual(r["basis"],amount)
        for amount in (None, 0, -1, float("inf"), float("nan")):
            with self.assertRaises(ValueError):
                simulate(p,rows,costs(dict(SPEC,equity=amount)))
        self.assertEqual(simulate(p,rows,costs(dict(SPEC,equity=.01)))["A"]["trades"],0)

    def test_10_holdout_not_reusable(self):
        rows=list(series(1800))
        seen=[]
        r=evaluate(rows,SPEC,"delta(close,3)/atr",lambda *args:seen.append(args) or True)
        self.assertEqual(len(seen),1)
        self.assertEqual(r["split"]["test_start"],seen[0][0])
        self.assertLess(r["split"]["train_end"],r["split"]["test_start"])
        self.assertEqual(len(r["comparisons"]),7)
        self.assertIn("baseline",r)
        self.assertFalse(validate_evidence(r))
        self.assertFalse(evaluate(rows,SPEC,None,lambda *args:False)["independent"])
        self.assertIsNone(limits_study(r,[],10000))
        self.assertEqual(r["protocol"],STANDARDS)

    def test_07_proposal_is_never_approval(self):
        r,ledger=positive_sample()
        self.assertTrue(validate_evidence(r,ledger))
        offer=limits_study(r,ledger,10000)
        self.assertTrue(offer and offer["options"])
        self.assertFalse(offer["approved"])
        self.assertGreater(offer["total"],0)


    def test_11_protection_precedes_reversal_or_tightening_on_opening_gap(self):
        from engine.replay import _exit
        from test_quotes import path_for
        k=costs(SPEC,{"receipts":1,"roundtrip_per_lot":0})
        for side in (1,-1):
            for gap in (10.,-10.):
                rows=[]
                for i in range(8):
                    px=100 if not i else 100+gap*side
                    rows.append([1735689600+60*i,px,px+.05,px-.05,px,4,5,50,px,.3])
                for path in (None,{b[0]:path_for(b) for b in rows}):
                    a,b=[_exit(rows,0,side,100.,100-side,100+side,book,[-2*side]*8,
                         {"threshold":.1},k,1,path) for book in ("A","B")]
                    self.assertEqual(a["reason"],"tp" if gap>0 else "sl")
                    self.assertEqual((b["reason"],b["exit"],b["pnl"]),(a["reason"],a["exit"],a["pnl"]))
                    self.assertFalse(b["adjustments"])
                    if gap>0:
                        self.assertEqual(a["exit"],100+side-side*k["slip"])
                    else:
                        self.assertLess(b["pnl"],-9)

    def test_11_reversal_uses_only_first_print_and_existing_stop(self):
        from engine.replay import _exit
        from test_quotes import path_for
        k=costs(SPEC,{"receipts":1,"roundtrip_per_lot":0})
        for side in (1,-1):
            rows=[[1735689600+60*i,100.,100.1,99.9,100.,4,5,50,100.,.1] for i in range(8)]
            rows[1][2:4]=[110.,90.]
            for path in (None,{b[0]:path_for(b) for b in rows}):
                b=_exit(rows,0,side,100.,99. if side>0 else 101.,101. if side>0 else 99.,"B",
                        [-2*side]*8,{"threshold":.1},k,1,path)
                self.assertEqual(b["reason"],"reverse")
                self.assertLess(abs(b["exit"]-100),.1)
                self.assertLess(summarize([b],100)["drawdown"],.5)

    def test_11_price_grid_and_freeze_distance_match_forward(self):
        from unittest.mock import patch
        spec=dict(SPEC,freeze=161,tick_size=.05,tick_value=5)
        rows=list(series(420))
        p=fit_policy("factor",rows[:300])
        k=costs(spec)
        for side in (1,-1):
            for stress in (1,2):
                with patch("engine.replay.scores",return_value=[side]*len(rows)):
                    result=simulate(p,rows,k,include=True,stress=stress)
                for order in result["orders"]:
                    item=order["A"]
                    for level in (item["original_sl"],item["tp"]):
                        self.assertAlmostEqual(level/k["tick"],round(level/k["tick"]))
                    mark=item["entry"]-side*(order["spread"]+k["slip"]*stress)
                    self.assertGreater(side*(mark-item["original_sl"]),spec["freeze"]*spec["point"])
                    self.assertGreater(side*(item["tp"]-mark),spec["freeze"]*spec["point"])

    def test_10_history_measures_unrealized_peak_in_tick_order(self):
        from engine.replay import _exit
        from test_quotes import path_for
        k=costs(SPEC,{"receipts":1,"roundtrip_per_lot":0})
        rows=[[1735689600+60*i,100.,100.,100.,100.,4,5,50,100.,.3] for i in range(8)]
        rows[0][2:4]=[110.,94.]
        def replay(order):
            path=None if order is None else {b[0]:path_for(b,order) for b in rows}
            x=_exit(rows,0,1,100.,90.,120.,"A",[0.]*8,{},k,1,path)
            return summarize([x],40.)
        first_high=replay(True)
        first_low=replay(False)
        self.assertEqual(first_high["net"],first_low["net"])
        self.assertEqual(first_high["drawdown"],16.)
        self.assertGreater(first_high["drawdown_pct"],30.)
        self.assertEqual(first_low["drawdown"],10.)
        self.assertLess(first_low["drawdown_pct"],30.)
        self.assertEqual(first_low["estimated_minutes"],0)
        self.assertEqual(replay(None)["drawdown"],16.)
        self.assertEqual(replay(None)["estimated_minutes"],8)

    def test_bankruptcy_only_in_simulation(self):
        r=summarize([{"pnl":-1001,"cost":2,"status":"closed","r":-2}],1000)
        self.assertTrue(r["bankrupt"])
        self.assertEqual(r["net"],-1001)

    def test_10_mismatched_evidence_never_reaches_proposal(self):
        import copy
        r,ledger=positive_sample()
        for alter in [lambda t:t["costs"].update(fee=0),lambda t:t["split"].update(end=1),
                      lambda t:t["policy"].update(stop=17),lambda t:t["A"].update(net=12),
                      lambda t:t["orders"][0]["B"].update(pnl=999),
                      lambda t:t["comparisons"][0].update(objective=1e8),
                      lambda t:t["orders"].pop(),lambda t:t.update(protocol_hash="f"*64)]:
            corrupt=copy.deepcopy(r)
            alter(corrupt)
            self.assertFalse(validate_evidence(corrupt,ledger))
            self.assertIsNone(limits_study(corrupt,ledger,10000))
        for change in [dict(signal=ledger[0]["signal"]),dict(day=42),dict(complete=False),
                       dict(pnl=1e309),dict(strategy="old"),dict(risk=-2)]:
            partial=copy.deepcopy(ledger)
            partial[1].update(change)
            self.assertFalse(validate_evidence(r,partial))

    def test_07_decline_new_decisions_before_daily_rollover(self):
        from engine.replay import before_rollover
        from unittest.mock import patch
        self.assertTrue(before_rollover(86400-484))
        self.assertFalse(before_rollover(86400-483))
        rows=list(series(400,1735689600-150*60))
        policy=fit_policy("factor",list(series(450,1735689600-720*60)))
        with patch("engine.replay.scores",return_value=[99.]*len(rows)):
            result=simulate(policy,rows,costs(SPEC),include=True)
        self.assertTrue(result["orders"])
        self.assertTrue(all(before_rollover(o["A"]["opened"]) for o in result["orders"]))
        self.assertTrue(any(o["A"]["opened"]>=1735689600 for o in result["orders"]))

    def test_limit_replay_respects_floating_day_lock_after_price_recovers(self):
        from engine.replay import replay_limits
        r,forward=positive_sample()
        group=forward[1:5]
        group[0].update(pnl=1,marks=[[0,-1.85],[1,1]])
        study=replay_limits(r["costs"],group,10000,dict(position=10,total=15,daily=20))
        self.assertEqual(study["hits"],1)
        self.assertEqual(study["missed"],3)
        self.assertEqual(study["blocked_day"],3)
        self.assertEqual(study["filled"],1)
        self.assertEqual(study["worst_day"],-20.)
        self.assertEqual(study["worst_day_start"],group[0]["day"]*86400)
        self.assertEqual(study["drawdown"],20.)
        self.assertEqual(study["net"],8.5)
        self.assertFalse(study["stopped"])
        study=replay_limits(r["costs"],group+[forward[21]],10000,dict(position=10,total=15,daily=20))
        self.assertEqual(study["filled"],2)
        self.assertEqual(study["blocked_day"],3)

    def test_limit_replay_preserves_peak_order_and_stops_at_30_percent(self):
        from engine.replay import replay_limits
        r,forward=positive_sample()
        group=forward[1:4]
        group[0].update(pnl=.5,marks=[[0,-.05],[.65,-.499],[.8,.5]])
        choice=dict(position=1000,total=1000,daily=1400)
        # Only 600 USD remains to the drawdown limit. An intratrade peak moves the stop.
        s=replay_limits(r["costs"],group,2000,choice)
        self.assertFalse(s["stopped"])
        self.assertEqual(s["drawdown"],689.4)
        group[0].update(pnl=.5,marks=[[0,-.05],[.65,-.5],[.8,-.7]])
        s=replay_limits(r["costs"],group,2000,choice)
        self.assertTrue(s["stopped"])
        self.assertFalse(s["suitable"])
        self.assertEqual(s["missed"],2)
        group[0].update(pnl=.5,marks=[[0,-.85],[.5,.5]])
        s=replay_limits(r["costs"],group,2000,choice)
        self.assertTrue(s["stopped"])
        self.assertEqual(s["max_pct"],30.)
        self.assertEqual(s["net"],-600.)

    def test_limit_proposal_withholds_when_stress_loss_or_missing_marks(self):
        r,ledger=positive_sample()
        for x in ledger:x.update(pnl=.10,marks=[[0,-.1],[.1,.1]])
        self.assertTrue(validate_evidence(r,ledger))
        self.assertIsNone(limits_study(r,ledger,10000))
        for path in ([],[[0,.5]],[[0,-.2],[1,-.1],[.5,.1]],[[0,-.2]],[[0,-.2],[1,float("nan")]]):
            ledger[0].update(marks=path)
            self.assertFalse(validate_evidence(r,ledger))
        del ledger[0]["marks"]
        self.assertFalse(validate_evidence(r,ledger))
