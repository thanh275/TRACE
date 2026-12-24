"""Persist incidents and distinguish proven technical races from hard incidents."""
import json
from . import frames
from .safeio import digest
from .market import key_for
from .journal import now
from .safety import matches
from .terminal import demo_rows
from .replay import simulate,validate_evidence,STANDARDS

HARD={"drawdown","emergency","gap","sl","cash","history","quality","ambiguous","foreign","storage"}


def begin(j,d,latest):
    if not d["enabled"] or not HARD.intersection(d["locks"]):
        return None
    name="incident:"+d["session"]
    locks=sorted(HARD.intersection(d["locks"]))
    old=j.get(name)
    if old and old["locks"]==locks and old["id"] not in (d.get("resolved_flag"),d.get("resolved_close"),d.get("resolved_stop"),d.get("resolved_gap")):
        return old
    trades=[r for r in demo_rows(j,d["source"],limit=50) if r["session"]==d["session"]]
    losses=[r for r in trades if r["net"] is not None and r["net"]<0]
    snapshot=dict(session=d["session"],source=d["source"],locks=locks,observed=now(),boundary=latest,
           peak=d["peak"],base=d["base"],balance=d["balance"],gap=d["gap"] or d.get("last_gap"),caps=d["caps"],
           known_losses=round(sum(r["net"] for r in losses),4),decisions=len(trades),
           unresolved=sum(r["status"] not in ("closed","rejected","cancelled") for r in trades),
           previous=old and old["id"],orders=trades)
    key=j.archive.store(snapshot)
    item=dict(id=key,locks=locks,boundary=latest,t=snapshot["observed"])
    j.put(name,item)
    j.event("incident","Đã lưu tình trạng khi bị khóa.",{"cause":locks,"count":len(trades)},key)
    return item


def investigate(j,d,a,g,latest):
    item=begin(j,d,latest)
    if not item or not matches(d,a,g) or not g["history"] or not g["flat"] or a["positions"] or a["orders"] \
          or a["foreign"] or d["pending"] or d["gap"] or not latest:
        return False
    code="investigation:"+d["session"]
    if (j.get(code) or {}).get("incident")==item["id"]:
        return True
    record=j.archive.load(item["id"])
    recent=demo_rows(j,d["source"],limit=100)
    closed=[r for r in recent if r["session"]==d["session"] and r["status"]=="closed"]
    summary=dict(incident=item["id"],locks=item["locks"],end=latest,peak=d["peak"],equity=a["equity"],
             losses=round(sum(min(0,r["net"]) for r in closed),4),
             measured_slippage=[r["slippage"] for r in closed if r["slippage"] is not None],
             capital_change="cash" in d["locks"],unobserved="gap" in d["locks"],
             note="Tách sai lệch khớp lệnh, dòng tiền và thời gian mất giám sát. Không suy ra đỉnh bị thiếu.",
             previous_peak=record["peak"],strategy=d["strategy"],time=now())
    key=j.archive.store(summary)
    j.put(code,dict(incident=item["id"],ref=key,end=latest))
    j.event("recovery","Đã đối chiếu sự cố. Chờ kiểm chứng trên giai đoạn mới.",
            dict(peak=d["peak"],result=summary["note"]),key)
    return True


def recovery_test(j,d,a,g,live,rows):
    case=j.get("investigation:"+d["session"])
    if not case or not live or not matches(d,a,g) or key_for(a)!=d["source"] or \
       not g["history"] or not g["flat"] or a["positions"] or a["orders"] or a["foreign"] or not a["fresh"] \
       or d["pending"] or d["gap"]:
        return None
    report=live["report"]
    if not validate_evidence(report,live["forward"]) or report["split"]["test_start"]<=case["end"]:
        return None
    if live["policy"]!=report["policy"]:
        return None
    marker="recovery:"+d["session"]
    old=j.get(marker)
    if old and old["ok"] and ready(j,d,a,live):
        return old
    # Freeze the cohort boundary once. Subsequent forward observations may continue,
    # but previously seen bars and earlier failed tests must not enter the retry.
    plan_key="recovery_plan:"+d["session"]
    plan=j.get(plan_key)
    if not plan or plan["ref"]!=live["id"] or plan["case"]!=case["ref"] or plan["basis"]!=a["equity"]:
        end=max(t["signal"] for t in live["forward"])+(STANDARDS["horizon"]+2)*frames.span(live["policy"])
        plan=dict(ref=live["id"],case=case["ref"],basis=a["equity"],protocol=report["protocol_hash"],
                  after=max(case["end"],report["split"]["end"],end),forward=digest(live["forward"]),
                  count=900,stress=STANDARDS["stress_multiple"],delay=1)
        j.put(plan_key,plan)
    window_key=frames.series_key(d["source"],frames.span(live["policy"])//60)
    reserved=j.db.execute("SELECT max(end) FROM windows WHERE src=?",(window_key,)).fetchone()[0]
    after=max(reserved or 0,plan["after"])
    post=[row for row in rows if row[0]>after][:plan["count"]]
    if (len(post)!=plan["count"] or any(x[0]>=y[0] for x,y in zip(post,post[1:]))
          or post[-1][0]>=a["server_time"]):
        return None
    frozen=j.archive.store(post)
    receipt=digest([plan,frozen])
    if not j.reserve(window_key,post[0][0],post[-1][0]+frames.span(live["policy"])-60,receipt):
        return None
    replay=simulate(live["policy"],post,report["costs"],stress=plan["stress"],delay=plan["delay"],basis=a["equity"])
    ok=all(replay[k]["trades"]>=STANDARDS["minimum_test_trades"] and replay[k]["unknown"]==0 and
           not replay[k]["bankrupt"] and replay[k]["drawdown_pct"]<30 for k in ("A","B")) and replay["B"]["net"]>0
    summary=dict(case=case["ref"],session=d["session"],ref=live["id"],locks=list(d["locks"]),
             ok=ok,source=d["source"],peak=d["peak"],reconciled=True,start=post[0][0],end=post[-1][0],
             observations=len(post),basis=a["equity"],A=replay["A"],B=replay["B"],frozen=frozen,plan=plan,receipt=receipt,
             rule="Tăng gấp đôi chi phí và trễ một nến. Không gỡ khóa khi hoàn tất.")
    key=j.archive.store(summary)
    with j.db:
        j.db.execute("INSERT INTO recovery_inputs VALUES(?,?)",(key,frozen))
    entry={k:summary[k] for k in ("ok","case","ref","locks","session","source","end","basis")}
    entry["evidence"]=key
    j.put(marker,entry)
    j.event("recovery","Đã thử phục hồi. Chờ chủ dự án duyệt phiên mới." if ok else
            "Mô phỏng phục hồi chưa đạt, tiếp tục khóa.",dict(result=summary["rule"]),key)
    return entry


def ready(j,d,a,live):
    if not a or not d["session"] or not live or not d["locks"] or not a["fresh"]:
        return False
    try:
        rec=j.get("recovery:"+d["session"])
        case=j.get("investigation:"+d["session"])
        incident=j.get("incident:"+d["session"])
        if not rec or not case or not incident or not rec["ok"] or rec["ref"]!=live["id"] or \
           rec["locks"]!=d["locks"] or rec["source"]!=key_for(a) or rec["case"]!=case["ref"] or \
           rec["basis"]!=a["equity"] or case["incident"]!=incident["id"]:
            return False
        result=j.archive.load(rec["evidence"])
        plan=result["plan"]
        if (plan["ref"]!=live["id"] or plan["case"]!=case["ref"] or plan["basis"]!=a["equity"]
            or plan["protocol"]!=live["report"]["protocol_hash"] or live["policy"]!=live["report"]["policy"]
            or not validate_evidence(live["report"],live["forward"])
            or result["receipt"]!=digest([plan,result["frozen"]]) or result["start"]<=plan["after"]
            or result["locks"]!=d["locks"] or result["basis"]!=a["equity"] or
            not j.db.execute("""SELECT 1 FROM windows w JOIN recovery_inputs r ON r.proof=? AND r.ref=?
                     WHERE w.src=? AND w.start=? AND w.end=? AND w.receipt=?""",
                     (rec["evidence"],result["frozen"],frames.series_key(d["source"],frames.span(live["policy"])//60),
                      result["start"],result["end"]+frames.span(live["policy"])-60,result["receipt"])).fetchone()):
            return False
        sample=j.archive.load(result["frozen"])
        if len(sample)!=plan["count"] or sample[0][0]!=result["start"] or sample[-1][0]!=result["end"]:
            return False
        return bool(result["ok"] and result["ref"]==rec["ref"] and result["session"]==d["session"] and
                    result["source"]==d["source"] and result["case"]==case["ref"] and
                    j.archive.load(case["ref"])["incident"]==incident["id"] and
                    j.archive.load(incident["id"])["session"]==d["session"])
    except (ValueError,TypeError,KeyError,IndexError,OSError):
        return False

# Only the old build could persist this particular race without a settlement marker.
# This is its public resource receipt, never a login or a session identifier.
PRE_SETTLEMENT_BUILD="1883c986c9eedbd1ae3fdfded320bcab9c25b279952aed95f26d9a1a85126287"


def _legacy_proof(j,d,a,g):
    from . import demo_learning
    if (d["locks"]!=["foreign"] or not demo_learning.active(d) or not demo_learning.allowed(a)
            or not matches(d,a,g) or not d["proof"].get("accepted") or not g.get("learning")
            or d["proof"].get("build")!=PRE_SETTLEMENT_BUILD or d.get("settling")
            or d["pending"] or d["gap"] or d["exposure"] or (d.get("last_gap") or {}).get("uncertain")
            or not a["fresh"] or a["positions"] or a["orders"] or a["foreign"] or g["lock"]!="ok"
            or not g["flat"] or not g["history"] or not g["enabled"] or not g["ready"] or g["owned"]
            or g["orders"] or any(g.get(k) for k in ("pending","closing","foreign","liquidate","drawdown","cash_changed"))
            or g["result"]!="filled" or g["peak"]!=d["peak"] or a["balance"]!=d["balance"]
            or abs(a["equity"]-a["balance"])>=.005 or abs(g["beat"]-a["observed"])>3
            or not 0<g["boot"]<=g["continuous_since"]<=d["proof"]["approved_at"]):
        return None
    session=d["session"]
    case=j.get("incident:"+session)
    investigated=j.get("investigation:"+session)
    if not case or not investigated or investigated["incident"]!=case["id"] or d.get("resolved_close")==case["id"]:
        return None
    record=j.archive.load(case["id"])
    if (record["session"]!=session or record["source"]!=d["source"] or record["locks"]!=["foreign"]
            or record["previous"] or record["unresolved"] or record["decisions"]!=1
            or record["base"]!=d["base"] or record["caps"]!=d["caps"] or record["peak"]>d["peak"]
            or (record["gap"] or {}).get("uncertain") or record["observed"]!=g["last_deal_utc"]):
        return None
    rows=demo_rows(j,d["source"],ids=[g["decision"]])
    if len(rows)!=1:
        return None
    v=rows[0]
    fills=v["fills"]
    original=record["orders"][0]
    if (v["session"]!=session or v["id"]!=original["id"] or original["status"]!="closed"
            or v["status"]!="closed" or v["position"]!=g["position"] or v["state"]!="filled"
            or len(fills)!=2 or original["fills"]!=fills or v["volume"]!=d["proof"]["lot"] or
            not v.get("learning") or not v.get("protection") or v["protection"][-1]["phase"]!="reduce"
            or abs(v["protection"][-1]["t"]-record["observed"])>2 or
            not abs(v["net"])>=.01 or abs(record["balance"]+v["net"]-a["balance"])>=.005):
        return None
    first,last=fills
    if (first["order"]!=g["order"] or first["id"]!=v["id"] or first["entry"]!=0 or last["entry"]!=1
            or first["side"]!=(0 if v["side"]==1 else 1) or last["side"]==first["side"]
            or any(x.get("origin")!="DEAL_REASON_EXPERT" or x["volume"]!=v["volume"] or
                   x["position"]!=g["position"] or x["session"]!=session for x in fills)
            or last["time"]//1000-v["offset"]!=record["observed"]
            or first["time"]>=last["time"] or first["time"]//1000-v["offset"]<d["proof"]["approved_at"]
            or j.db.execute("SELECT count(*) FROM fills WHERE src=? AND t>=? AND json_extract(payload,'$.session')=?",
                 (d["source"],(d["proof"]["approved_at"]+v["offset"])*1000,session)).fetchone()[0]!=2):
        return None
    return case["id"]


def settle_legacy(control,a,g):
    """One-time 2114 reclassification. Does not renew approvals or change capital."""
    j,d=control.j,control.data
    prior=getattr(control,"_settlement_sample",None)
    control._settlement_sample=None
    if control.broken or d["locks"]!=["foreign"]:
        return False
    try:
        evidence=_legacy_proof(j,d,a,g)
    except (ValueError,TypeError,KeyError,IndexError,OSError):
        return False
    if not evidence:
        return False
    stamp=(evidence,g["boot"],d["epoch"],a["balance"])
    sample=(a["utc"],g["utc"],g["beat"])
    # Reader, Guard and run heartbeat change independently. Preserve the first
    # valid observation through intermediate reads, even if only one clock moved.
    if not prior or prior[0]!=stamp or not all(0<=y-x<=5 for x,y in zip(prior[1],sample)):
        control._settlement_sample=(stamp,sample)
        return False
    if not all(y>x for x,y in zip(prior[1],sample)):
        control._settlement_sample=prior
        return False
    j.event("recovery","Đã xác minh khóa nhầm khi đóng lệnh TRACE. Giữ nguyên vốn và quyền đã duyệt.",
            dict(matches=2),evidence)
    d["locks"].remove("foreign")
    d.update(resolved_close=evidence,epoch=d["epoch"]+1)
    control.persist()
    return True


# Receipt of the release that treated an unfinished minute as a permanent conflict.
OPEN_MINUTE_BUILD="e67e385b675056b4125cd90af93a080fa90a46f23b8eac8a246655d34c22ae9d"


def _flag_proof(j,d,a,g,market):
    from . import demo_learning
    from .market import compare_indicators,conflict_summary
    if (d["locks"]!=["quality"] or not demo_learning.active(d) or not demo_learning.allowed(a)
            or not matches(d,a,g) or not d["paused"] or not g["paused"] or not g["learning"]
            or d["pending"] or d["gap"] or d["exposure"] or d.get("settling")
            or (d.get("last_gap") or {}).get("uncertain") or not a["fresh"] or a["foreign"]
            or a["positions"] or a["orders"] or not g["flat"] or not g["history"]
            or not g["ready"] or not g["enabled"] or g["lock"]!="ok" or g["orders"] or g["owned"]
            or any(g[k] for k in ("pending","closing","foreign","liquidate","drawdown","cash_changed"))
            or g["peak"]!=d["peak"] or a["balance"]!=d["balance"] or a["balance"]!=a["equity"]
            or abs(g["beat"]-a["observed"])>3 or a["server_time"]!=a["utc"]):
        return None
    proof,src,session=d["proof"],d["source"],d["session"]
    if proof["build"]!=OPEN_MINUTE_BUILD or not proof["accepted"] or proof["source"]!=src:
        return None
    case=j.get("incident:"+session)
    inv=j.get("investigation:"+session)
    if (not case or not inv or case["locks"]!=["quality"] or case["id"]==d.get("resolved_flag")
            or inv["incident"]!=case["id"] or inv["end"]!=case["boundary"]):
        return None
    record=j.archive.load(case["id"])
    report=j.archive.load(inv["ref"])
    grant=j.archive.load(proof["frame_approval"])
    decision=grant["decision"]
    at,bound=case["t"],case["boundary"]
    if (not 0<g["boot"]<=g["continuous_since"]<=proof["approved_at"]<=grant["t"]<at
            or decision["boot"]!=g["boot"] or decision["prior_session"]!=session
            or decision["protection"]!=proof["build"] or not decision["reviewed"]
            or report["incident"]!=case["id"] or report["strategy"]!=d["strategy"]
            or report["capital_change"] or report["unobserved"] or report["equity"]!=a["equity"]
            or any(record[k]!=d[k] for k in ("source","session","balance","peak","base","caps","locks"))
            or any(decision[k]!=d[k] for k in ("source","base","caps"))
            or record["previous"]!=d.get("resolved_close") or record["unresolved"]
            or (record["gap"] or {}).get("uncertain") or record["observed"]!=at
            or record["boundary"]!=bound or at//60*60!=bound+60 or g["last_deal_utc"]>=grant["t"]):
        return None
    orders=[r for r in demo_rows(j,src,limit=50) if r["session"]==session]
    if (len(orders)!=1 or orders!=record["orders"] or orders[0]["id"]!=g["decision"]
            or orders[0]["status"]!="closed" or g["result"]!="filled"):
        return None
    # Rebuild the indicator window as it was before the minute closed.
    # Only one contemporaneous revision, at that minute, may explain this incident.
    revisions=market.db.execute("""SELECT observed,revision FROM conflicts
        WHERE src=? AND observed>=? ORDER BY observed LIMIT 2""",(src,grant["t"])).fetchall()
    if len(revisions)!=1 or not 0<=at-revisions[0][0]<=2:
        return None
    tick=json.loads(revisions[0][1])
    if not (bound+60<=tick[0]//1000<=revisions[0][0] and conflict_summary(market.db,src)[0]==0):
        return None
    for end in (bound,bound+60,None):
        rows=market.slice(a,800,end+1 if end else None)
        if (len(rows)!=800 or (end and rows[-1][0]!=end) or
                (not end and not 60<=a["server_time"]-rows[-1][0]<125)
                or compare_indicators(rows,a["point"])["state"]!="ok"):
            return None
    return case["id"]


def _stopped_tick_proof(j,d,a,g,market):
    """Resolve only a verified flag incident beneath a separate, acknowledged EA stop.

    Earlier releases reused the previous quality incident if the lock names
    matched. Require the original alert, sealed combined case and the whole
    corrected minute. This path must never make the account eligible to trade.
    """
    from . import demo_learning
    from .market import compare_indicators,conflict_summary
    if (d["locks"]!=["quality","emergency"] or not d["paused"] or not g["paused"]
            or not demo_learning.active(d) or not demo_learning.allowed(a) or not matches(d,a,g)
            or not d["proof"]["accepted"] or not g["learning"] or g["lock"]!="emergency"
            or not a["fresh"] or not g["history"] or not g["flat"] or not g["ready"] or not g["enabled"]
            or a["positions"] or a["orders"] or a["foreign"] or d["pending"] or d["exposure"]
            or d["gap"] or d.get("settling") or (d.get("last_gap") or {}).get("uncertain")
            or any(g[k] for k in ("foreign","owned","orders","closing","pending","cash_changed","drawdown"))
            or abs(a["observed"]-g["beat"])>3 or g["peak"]!=d["peak"]
            or a["equity"]!=d["balance"] or a["balance"]!=d["balance"]):
        return None
    src=d["source"]
    stop=j.get("last_stop")
    case=j.get("incident:"+d["session"])
    inv=j.get("investigation:"+d["session"])
    if (not stop or not stop["done"] or not stop["ack"] or stop["action"]!="emergency"
            or g["ack"]!=stop["id"] or not case or not inv or inv["incident"]!=case["id"]
            or case["locks"]!=sorted(d["locks"]) or case["id"]==d.get("resolved_flag")
            or abs(case["t"]-stop["t"])>3):
        return None
    record=j.archive.load(case["id"])
    report=j.archive.load(inv["ref"])
    grant=j.archive.load(d["proof"]["frame_approval"])
    if (record["unresolved"] or report["incident"]!=case["id"] or report["capital_change"]
            or report["unobserved"] or report["equity"]!=a["equity"] or record["locks"]!=case["locks"]
            or any(record[k]!=d[k] for k in ("session","source","base","peak","balance","caps"))
            or grant["decision"]["source"]!=src or not grant["decision"]["reviewed"]
            or g["last_deal_utc"]>=grant["t"] or conflict_summary(market.db,src)[0]):
        return None
    revisions=market.db.execute("SELECT kind,observed,revision FROM conflicts WHERE src=? AND observed>=?",
                                (src,grant["t"])).fetchall()
    minutes={json.loads(raw)[0]//60000*60 for kind,at,raw in revisions if kind=="ticks"}
    if len(minutes)!=1:
        return None
    minute=minutes.pop()
    if (not grant["t"]<minute<stop["t"] or a["server_time"]!=a["utc"] or
            any(k!="ticks" or not minute<=at<minute+60 for k,at,_ in revisions)):
        return None
    alerts=j.db.execute("SELECT t,title FROM events WHERE src=? AND kind='danger' AND t>=? AND t<? ORDER BY id LIMIT 2",
                        (src,grant["t"],stop["t"])).fetchall()
    if (len(alerts)!=1 or not minute+60<=alerts[0][0]<=minute+65 or
            alerts[0][1]!=f"Còn {len(revisions)} khác biệt về tick hoặc nến M1 chưa xác minh với MT5."):
        return None
    for end in (minute,None):
        rows=market.slice(a,800,end+1 if end else None)
        if (len(rows)!=800 or (end and rows[-1][0]!=end) or
                (not end and not 60<=a["server_time"]-rows[-1][0]<125)
                or compare_indicators(rows,a["point"])["state"]!="ok"):
            return None
    return case["id"]


def release_scope(d,stop):
    from .demo_learning import resume_scope
    return digest(["demo-stop/1",resume_scope(d),stop["id"],stop["t"],d["epoch"],d["day"],
                   d["day_base"],d["balance"],d["peak"],d["lifetime_peak"]])


def release_stop(app,t):
    """An owner-approved handover for one acknowledged stop, never a general restart rule."""
    from . import demo_learning,demo_frames
    from .terminal import bind,write_line,token
    d,a,g,j=app.d,app.account,app.guard,app.j
    stop=app.stop_request
    grant=app.receipt.get("release")
    if (not grant or app.offline or app.control.broken or not app.available_space
            or not 0<=t-app.receipt["build_time"]<=1800 or not app.settings["research"]
            or d["locks"]!=["emergency"] or not d["paused"] or not stop
            or stop.get("action")!="emergency" or not stop.get("done") or not stop.get("ack")
            or not token(stop.get("id"),32) or stop!=j.get("last_stop")
            or not demo_learning.active(d) or not demo_learning.allowed(a) or not demo_learning.build_allowed(app)
            or grant!=release_scope(d,stop) or app.receipt.get("resume")!=demo_learning.resume_scope(d)
            or not matches(d,a,g) or not g["learning"] or not g["paused"] or not g["flat"]
            or not g["enabled"] or not g["history"] or not g["ready"] or g["ack"]!=stop["id"]
            or g["last_deal_utc"]>=stop["t"] or g["day_key"]!=d["day"] or g["day_base"]!=d["day_base"]
            or g["peak"]!=d["peak"] or not a["fresh"] or not a["connected"] or a["foreign"]
            or a["balance"]!=d["balance"] or a["equity"]!=d["balance"] or a["positions"] or a["orders"]
            or any(g[k] for k in ("drawdown","cash_changed","owned","orders","pending","closing","foreign"))
            or d["gap"] or d["pending"] or d["exposure"] or d.get("settling") or (d.get("last_gap") or {}).get("uncertain")
            or app.quality.get("state")!="ok" or app.info.get("conflicts",1) or j.archive.checking
            or app.link.message or not -1<=t-g["beat"]<=3 or not -1<=t-a["utc"]<=3):
        return False
    case=j.get("incident:"+d["session"])
    inv=j.get("investigation:"+d["session"])
    if (not case or not inv or case["locks"]!=["emergency"] or inv["incident"]!=case["id"]
            or case["t"]<stop["t"] or j.archive.load(case["id"])["unresolved"]):
        return False
    report=j.archive.load(inv["ref"])
    if report["capital_change"] or report["unobserved"] or report["incident"]!=case["id"]:
        return False
    if g["lock"]=="emergency" and g["liquidate"]:
        if not app.due("release_stop",2):
            return False
        if sorted(demo_frames.reopen(j,a,d,app.frames.profiles))!=list(frames.MINUTES):
            return False
        write_line(app.terminal.folder/"release.tsv",bind(a,d)+[g["proof"],stop["id"],g["boot"],t,"resume-learning"])
        app.release_pending=(grant,g["boot"],t)
        return False
    sent=getattr(app,"release_pending",None)
    if (not sent or sent[:2]!=(grant,g["boot"]) or not 0<=t-sent[2]<=8 or
            g["utc"]<=sent[2] or a["utc"]<=sent[2] or g["lock"]!="ok" or g["liquidate"]):
        return False
    d["locks"].remove("emergency")
    d["resolved_stop"]=case["id"]
    app.control.pause(False)
    app.release_pending=None
    app.next_scan=True
    j.event("recovery","Đã mở lại đúng phiên Demo sau khi chủ dự án cho phép. Giữ mốc vốn và các điều kiện vào lệnh.",
            dict(confirmed=True),case["id"])
    return True


def settle_flag(control,a,g,market):
    """Reclassify a proven historical false positive. Never resume the paused EA."""
    j,d=control.j,control.data
    prior=getattr(control,"_flag_sample",None)
    control._flag_sample=None
    if control.broken or d["locks"] not in (["quality"],["quality","emergency"]):
        return False
    try:
        evidence=(_stopped_tick_proof if "emergency" in d["locks"] else _flag_proof)(j,d,a,g,market)
    except (ValueError,TypeError,KeyError,IndexError,OSError,RecursionError):
        return False
    if not evidence:
        return False
    stamp=(evidence,g["boot"],d["epoch"],a["balance"])
    sample=(a["utc"],g["utc"],g["beat"])
    if not prior or prior[0]!=stamp or not all(0<=y-x<=5 for x,y in zip(prior[1],sample)):
        control._flag_sample=(stamp,sample)
        return False
    if not all(y>x for x,y in zip(prior[1],sample)):
        control._flag_sample=prior
        return False
    d["locks"].remove("quality")
    d.update(resolved_flag=evidence,epoch=d["epoch"]+1)
    control.persist()
    j.event("recovery","Đã đối chiếu cờ tick, nến M1 và chỉ báo. Phiên Demo vẫn tạm dừng.",
            dict(matches=2),evidence)
    return True


def gap_scope(d,case):
    """Optional owner consent for one sealed, already-recorded incident only."""
    from .demo_learning import resume_scope
    return digest(["owner-gap/1",resume_scope(d),case["id"],case["t"]])


def _closed_trade(app,case,protection=False):
    """Bind the incident to exactly one completed, same-day Demo trade."""
    j,d,a,g=app.j,app.d,app.account,app.guard
    record=j.archive.load(case["id"])
    incident=record.get("gap") or {}
    kind="foreign" if protection else "gap"
    if (case["locks"]!=[kind] or case["id"]==d.get("resolved_close" if protection else "resolved_gap") or
            record["observed"]!=case["t"] or record["peak"]>d["peak"] or incident.get("threshold") or
            record["locks"]!=case["locks"] or
            any(record[k]!=d[k] for k in ("source","session","base","caps"))):
        return None
    rows=demo_rows(j,d["source"],limit=1)
    if not rows or not record["orders"]:
        return None
    v=rows[0]
    original=record["orders"][0]
    if (not v.get("learning") or v["id"]!=original["id"] or v["id"]!=g["decision"]
            or v["session"]!=d["session"] or v["position"]!=g["position"]
            or v["status"]!="closed" or v["state"]!="filled" or len(v["fills"])!=2
            or v["side"] not in (-1,1) or original["status"] not in ("open","closed")
            or record["unresolved"]!=int(original["status"]=="open")
            or not original["fills"] or original["fills"]!=v["fills"][:len(original["fills"])]):
        return None
    first,last=v["fills"]
    if (first["entry"]!=0 or last["entry"]!=1 or first["order"]!=g["order"] or
            first["id"]!=v["id"] or first.get("origin")!="DEAL_REASON_EXPERT" or
            last.get("origin") not in ("DEAL_REASON_SL","DEAL_REASON_TP","DEAL_REASON_EXPERT") or
            first["side"]!=int(v["side"]<0) or last["side"]!=1-first["side"] or
            any(f["session"]!=d["session"] or f["position"]!=g["position"] or f["volume"]!=v["volume"]
                or f["swap"] or f["commission"] or f["fee"] for f in (first,last))):
        return None
    start,end=first["time"]//1000,last["time"]//1000
    if (v["offset"]!=0 or abs(a["server_time"]-a["utc"])>1 or
            not start//86400==end//86400==d["day"] or not first["time"]<last["time"] or
            abs(g["last_deal_utc"]-end)>1 or not start<=case["t"]<=end+6 or
            not d["proof"]["approved_at"]<=start or start>v["created"]+5 or
            j.db.execute("SELECT count(*) FROM fills WHERE src=? AND t>=?",
                         (d["source"],first["time"])).fetchone()[0]!=2):
        return None
    unit=v["volume"]*a["contract"]*v["side"]
    if protection and (original["status"]!="closed" or original["fills"]!=v["fills"]
            or incident.get("uncertain") or record["observed"]!=g["last_deal_utc"]
            or (last.get("reason"),last.get("origin")) not in ((4,"DEAL_REASON_SL"),(5,"DEAL_REASON_TP"))
            or last["order"]==first["order"] or d.get("settled")!=v["id"]):
        return None
    # In the protective-order race the fill arrived before the Reader balance update.
    basis=record["balance"]-(v["net"] if original["status"]=="closed" and not protection else 0)
    # A protective fill may settle at the difference of two cent-valued legs.
    # Require the broker P/L and the actual change in balance to agree independently.
    legs=round(last["price"]*unit,2)-round(first["price"]*unit,2)
    if protection and (first["profit"]!=0 or abs(last["profit"]-v["net"])>1e-7):
        return None
    if (abs(a["tick_value"]/a["tick_size"]-a["contract"])>1e-6 or
            abs(basis+v["net"]-a["balance"])>=.005 or
            (abs((last["price"]-first["price"])*unit-v["net"])>.005001
             and not (protection and abs(legs-v["net"])<1e-7))):
        return None
    return first,last,basis,unit,incident


def _replay_gap(app,case,trade,t):
    """Verify the entire exposure, including repeated disconnects, without inventing prices."""
    from .quotes import complete
    first,last,basis,unit,incident=trade
    d,a,m=app.d,app.account,app.market
    begin=first["time"]//60000*60
    stop=last["time"]//60000*60+60
    if stop>a["server_time"]:
        app.gap_note="Đã đóng vị thế. Chờ nến M1 cuối cùng đóng để đối chiếu tick."
        return None
    if stop-begin>482*60:
        return None
    bars=m.slice(a,(stop-begin)//60,stop)
    if [b[0] for b in bars]!=list(range(begin,stop,60)) or sum(b[5] for b in bars)>200000:
        return None
    high=max(d["peak"],basis)
    low=min(basis,a["equity"])
    missing=None
    count=0
    for bar in bars:
        minute=bar[0]
        ticks=m.ticks(a,minute*1000,(minute+60)*1000,25001)
        if not complete(bar,ticks):
            app.gap_note="Đã đóng vị thế. Đang đọc bù tick và đối chiếu nến M1 với MT5."
            if not 0<=len(ticks)<bar[5]<=25000 or app.info.get("repair_minutes"):
                return None
            # Prefer broker history. An incomplete minute is never marked complete.
            if m.repair(app.terminal,a,minute,t):
                app.j.event("recovery","Đã đọc bù tick cho phiên bị gián đoạn.",dict(minute=minute))
                return None
            grant=app.receipt.get("gap_release")
            if (not grant or grant!=gap_scope(d,case) or missing is not None or
                    not incident.get("uncertain") or not incident.get("exposure") or
                    not minute<=incident["start"]<=incident["end"]<minute+60 or
                    bar[5]-len(ticks)!=1 or not ticks or
                    not complete((*bar[:5],len(ticks)),ticks) or
                    not 0<=t-app.receipt["build_time"]<=1800):
                return None
            pending=m.repair_request
            if not pending or pending[:2]!=(d["source"],minute) or t-pending[2]<10:
                return None
            missing=minute
        for stamp,_,bid,ask,_ in ticks:
            if first["time"]<=stamp<=last["time"]:
                equity=basis+unit*((bid if unit>0 else ask)-first["price"])
                high=max(high,equity)
                low=min(low,equity)
                count+=1
    # Bound all possible orderings, including an unobserved peak before the low.
    high=round(high,2)
    if not count or low-.01<=high*.7 or d["day_base"]-low+.01>=d["caps"]["daily"]:
        app.gap_note="Chưa loại trừ khả năng chạm giới hạn vốn trong lúc mất kết nối. Giữ khóa."
        return None
    return dict(peak=high,minimum=round(low,2),ticks=count,owner_minute=missing,end=last["time"])


def _prior_close(app,case):
    """The restart recorded a second incident. Verify its link to the original SL/TP."""
    record=app.j.archive.load(case["id"])
    if (record["observed"]!=case["t"] or record["unresolved"] or not record["previous"]
            or (record.get("gap") or {}).get("uncertain") or (record.get("gap") or {}).get("exposure")
            or any(record[k]!=app.d[k] for k in ("source","session","base","peak","balance","caps","locks"))):
        return None
    prev=app.j.archive.load(record["previous"])
    # The shadow-trade comparison is computed asynchronously after settlement.
    # It is not part of the broker record.
    def orders(snapshot):
        return [{k:v for k,v in order.items() if k!="comparison"} for order in snapshot["orders"]]
    if prev["locks"]!=["foreign"] or not prev["observed"]<case["t"] or orders(prev)!=orders(record):
        return None
    return dict(id=record["previous"],t=prev["observed"],locks=prev["locks"])


def _manual_close(app,case):
    """Recover only a legacy foreign lock followed by the missing-exit timeout."""
    from .terminal import manual_exit
    j,d,a,g=app.j,app.d,app.account,app.guard
    if (case["locks"]!=["ambiguous","foreign"] or case["id"]==d.get("resolved_close")
            or g.get("revision")!="23.21" or d.get("settled")!=g["decision"]):
        return None
    rows=demo_rows(j,d["source"],limit=1,audit=True)
    if not rows:
        return None
    v=rows[0]
    if (v["id"]!=g["decision"] or not v.get("learning") or v["session"]!=d["session"]
            or v["position"]!=g["position"] or v["status"]!="closed" or v["state"]!="filled"
            or len(v["fills"])!=2 or v["side"] not in (-1,1) or v["offset"]!=0
            or not j.db.execute("SELECT 1 FROM manual_exits WHERE src=? AND id=?",
                                (d["source"],v["id"])).fetchone()):
        return None
    first,last=v["fills"]
    end=last["time"]//1000
    if (first["entry"]!=0 or first["id"]!=v["id"] or first["order"]!=g["order"]
            or first.get("origin")!="DEAL_REASON_EXPERT" or not manual_exit(last)
            or last["order"]==first["order"] or first["time"]>=last["time"]
            or first["side"]!=int(v["side"]<0) or last["side"]==first["side"]
            or any(f["volume"]!=v["volume"] or f["session"]!=d["session"] or
                   f["position"]!=g["position"] for f in (first,last))
            or abs(end-g["last_deal_utc"])>1 or abs(a["server_time"]-a["utc"])>1
            or first["time"]//1000<d["proof"]["approved_at"] or first["profit"]!=0
            or j.db.execute("SELECT count(*) FROM fills WHERE src=? AND t>=?",
                            (d["source"],first["time"])).fetchone()[0]!=2):
        return None
    unit=v["volume"]*a["contract"]*v["side"]
    if (abs(a["tick_value"]/a["tick_size"]-a["contract"])>1e-6 or
            min(abs((last["price"]-first["price"])*unit-last["profit"]),
                abs(round(last["price"]*unit,2)-round(first["price"]*unit,2)-last["profit"]))>.005001):
        return None
    record=j.archive.load(case["id"])
    prior=j.archive.load(record["previous"])
    if (record["locks"]!=case["locks"] or prior["locks"]!=["foreign"]
            or case["t"]!=record["observed"] or not end-1<=prior["observed"]<=end+5
            or not 12<=case["t"]-prior["observed"]<=20):
        return None
    for snapshot in (prior,record):
        old=snapshot["orders"][0]
        if (any(snapshot[k]!=d[k] for k in ("source","session","base","caps"))
                or snapshot["peak"]>d["peak"] or (snapshot.get("gap") or {}).get("uncertain")
                or snapshot["unresolved"]!=1 or old["status"]!="open" or old["fills"]!=[first]
                or old["id"]!=v["id"] or old["position"]!=v["position"]
                or abs(snapshot["balance"]-a["balance"])>=.005):
            return None
    return first,last


def settle_gap(app,t):
    """Reconcile a gap or a protective close against a fresh, flat EA snapshot."""
    from . import demo_learning,demo_frames
    from .terminal import bind,write_line
    d,a,g,j=app.d,app.account,app.guard,app.j
    combined=d["locks"]==["foreign","quality"]
    manual=d["locks"]==["foreign","ambiguous"]
    protection=manual or combined or d["locks"]==["foreign"]
    kind="foreign" if protection else "gap"
    prior=getattr(app,"gap_sample",None)
    app.gap_sample=None
    app.gap_note="Chờ đối chiếu đúng phiên MT5, lịch sử khớp và dữ liệu giá sau gián đoạn."
    if d["exposure"]:
        app.gap_note="MT5 từng mất kết nối khi có vị thế. Giữ bảo vệ và chờ vị thế đóng để đối chiếu."
    if (app.offline or app.control.broken or not app.available_space or not app.settings["research"]
            or (not combined and not manual and d["locks"]!=[kind]) or d["paused"] or d["pending"] or d["gap"] or d["exposure"]
            or d.get("settling") or app.link.message or not demo_learning.active(d)
            or not demo_learning.allowed(a) or not matches(d,a,g) or not demo_learning.build_allowed(app)
            or not d["proof"]["accepted"] or not g["learning"] or not a["fresh"] or a["foreign"]
            or a["positions"] or a["orders"] or a["balance"]!=a["equity"] or a["balance"]!=d["balance"]
            or g["lock"] not in (kind,"ok") or not g["flat"] or not g["ready"] or not g["enabled"]
            or not g["history"] or not g["paused"] or g["result"]!="filled" or g["peak"]!=d["peak"]
            or g["day_key"]!=d["day"] or d["day"]!=a["server_time"]//86400 or g["day_base"]!=d["day_base"]
            or any(g[k] for k in ("drawdown","cash_changed","owned","orders","pending","closing","foreign"))
            or app.quality.get("state")!="ok" or app.info.get("conflicts",2)>int(combined) or j.archive.checking
            or not all(-1<=t-s<=3 for s in (a["utc"],g["utc"],g["beat"],app.last_snapshot))):
        return False
    if a.get("outside_positions") or a.get("outside_orders"):
        return False
    if protection and (g.get("revision") not in ("23.18","23.21") or a.get("margin_mode")!="hedging" or g["liquidate"]):
        return False
    if g.get("revision") not in ("23.17","23.18","23.21"):
        app.gap_note="Chờ MT5 nạp TraceGuard 23.17 để xác nhận sau gián đoạn."
        return False
    case=j.get("incident:"+d["session"])
    if not case:
        return False
    try:
        if manual:
            trade=_manual_close(app,case)
        elif combined:
            if case["locks"]!=d["locks"] or not app.receipt.get("volume_review"):
                return False
            source=_prior_close(app,case)
            if not source:
                return False
            trade=_closed_trade(app,source,True)
            if not trade or not app.market.review_volume(app.terminal,a,case,app.receipt["volume_review"],t):
                return False
        else:
            trade=_closed_trade(app,case,protection)
        if not trade:
            return False
        report=dict(end=trade[1]["time"],peak=d["peak"]) if protection else _replay_gap(app,case,trade,t)
    except (ValueError,TypeError,KeyError,IndexError,OSError):
        return False
    if not report:
        return False
    key=(case["id"],g["boot"],g["continuous_since"],g["decision"],g["position"],d["epoch"],
         d["balance"],digest(report))
    sample=(a["utc"],a["tick_ms"],g["utc"],g["beat"])
    app.gap_note="Đã đối chiếu lịch sử. Chờ báo giá mới và TraceGuard xác nhận."
    if not prior or prior[0]!=key or not 0<=t-prior[1][0]<=8:
        app.gap_sample=(key,sample)
        return False
    if not all(y>x for x,y in zip(prior[1],sample)):
        app.gap_sample=prior if all(y>=x for x,y in zip(prior[1],sample)) else None
        return False
    if not demo_frames.reopen(j,a,d,app.frames.profiles):
        return False
    if g["lock"]==kind:
        action="manual" if manual else "protection" if protection else "gap"
        path="protect.tsv" if action=="protection" else action+".tsv"
        write_line(app.terminal.folder/path,bind(a,d)+[g["proof"],g["decision"],g["position"],
                   g["boot"],g["continuous_since"],report["end"],t,report["peak"],d["day"],"settled-"+action])
        app.gap_sample=(key,sample)
        return False
    if g["liquidate"] or g["peak"]<report["peak"]:
        return False
    # 'ok' may also be a Mac-only interruption or a restart after the EA persisted.
    if combined:
        report["volume_verified"]=True
    evidence=j.archive.store(dict(incident=case["id"],observed=t,**report))
    if combined:
        d["locks"].remove("quality")
    if manual:
        d["locks"].remove("ambiguous")
    d["locks"].remove(kind)
    d["resolved_close" if protection else "resolved_gap"]=case["id"]
    d["epoch"]+=1
    if not protection and d.get("last_gap"):
        d["last_gap"]=dict(d["last_gap"],uncertain=False,reconciled=True,
                           owner_exception=report["owner_minute"] is not None)
    app.control.persist()
    app.next_scan=True
    app.gap_note=""
    message=("Đã đối chiếu lệnh đóng tay. Không đưa vào phân tích Demo." if manual else
             "Đã xác minh SL/TP của TRACE và gỡ riêng khóa nhận diện lệnh." if protection
             else "Đã đối chiếu sau mất kết nối và gỡ riêng khóa gián đoạn.")
    j.event("recovery",message,report,evidence)
    return True
