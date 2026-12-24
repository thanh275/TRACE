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
    if old and old["locks"]==locks and old["id"] not in (d.get("resolved_flag"),d.get("resolved_close"),d.get("resolved_stop")):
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
