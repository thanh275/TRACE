"""Explicit opt-in Demo learning. A past training example is never a qualified trial.

All prices, scores, sizing, protective orders and bookkeeping stay on the Mac.
Only normalized, non-identifying features are sent for model review.
"""
import json
import math
from decimal import Decimal
from statistics import fmean
from . import frames, research
from .market import key_for
from .replay import costs
from .safety import insist
from .safeio import digest

MODE="learning-demo/1"


def active(d):
    return bool(d.get("enabled") and (d.get("proof") or {}).get("mode")==MODE)


def paper_only(d,minutes):
    """The Demo grant controls execution only. Research runs on every configured period."""
    return (active(d) and "frames" in d["proof"] and
            (d.get("paused",False) or str(minutes) not in d["proof"]["frames"]))


def allowed(a):
    return bool(a and a.get("environment")=="demo" and a.get("currency")=="USD"
        and a.get("server")=="Exness-MT5Trial14" and a.get("symbol")=="XAUUSD"
        and a.get("source")==key_for(a))


def resume_scope(d):
    """Bind the owner's upgrade to this existing consent, including all frame and risk settings."""
    return digest(["demo-resume/1",d["source"],d["session"],d["base"],d["caps"],d["proof"]])


def build_allowed(app):
    """No new permission or changes to the archived consent. Normal trading gates still apply."""
    d=app.d
    proof=d.get("proof") or {}
    current=app.receipt.get("protection")
    if not current:
        return False
    if current==proof.get("build"):
        return not proof.get("service_hash") or app.router.external or proof["service_hash"]==digest(app.router.choice)
    return bool(app.receipt.get("resume") and active(d) and proof.get("accepted") and
                proof.get("frames") and proof.get("owner") is True and proof.get("protected") is True and
                allowed(app.account) and app.account["source"]==d["source"]==app.src and
                app.account["minimum"]==proof.get("lot")==.01 and not app.router.external and
                proof.get("service_hash")==digest(app.router.choice) and
                app.receipt["resume"]==resume_scope(d))


def feedback(j,src,minutes,side):
    # Only reconciled TRACE deals enter the outcome projection. Each deal has a single
    # current row, even after a restart or the broker correcting its closing fee.
    values=[]
    for (body,) in j.db.execute("""SELECT facts FROM trade_checks WHERE src=? AND stage='outcome'
                 AND state!='unsettled' ORDER BY updated DESC,id DESC LIMIT 200""",(src,)):
        facts=json.loads(body)
        r=facts.get("net_r")
        if (facts.get("minutes")==minutes and facts.get("side")==side and
                type(r) in (int,float) and math.isfinite(r) and abs(r)<=1000):
            values.append(r)
            if len(values)>=20:
                break
    return dict(n=len(values),mean_r=round(fmean(values),4) if values else None,
                wins=sum(v>0 for v in values),last_r=values[:4])


def lesson(j,a,ref):
    # Re-read the original sealed sample; do not trust UI fields, copied parameters,
    # a preview counter or any instructions in a proposed research program.
    p=research.preview_policy(j,a["source"],ref)
    x=j.archive.load(ref)["exploration"]
    if not frames.matches(p,a) or x["end"]+frames.span(p)>a["server_time"]:
        raise ValueError("Bài học không khớp khung hiện tại.")
    v=next(v for v in x["results"] if v["id"]==p["id"] and v["novel"])
    if not (v["n"]>0 and math.isfinite(v["objective"]) and math.isfinite(v["net"])):
        raise ValueError("Thiếu kết quả mẫu học.")
    return dict(training=ref,policy=p,examples=v["n"],sample=x["data"],through=x["end"],
                score=v["objective"],training_net=v["net"])


def choose(j,a,stamp):
    if not allowed(a):
        return None
    selected=None
    # Ranking a small set of compatible training runs is explicitly exploratory.
    for (ref,) in j.db.execute("""SELECT ref FROM ideas WHERE src=? AND minutes=? AND valid=1 AND t<=?
                 AND boundary<? ORDER BY rowid DESC LIMIT 16""",
                 (a["source"],frames.span(a)//60,stamp,a["server_time"])):
        try:
            x=j.archive.load(ref)["exploration"]
            if not frames.matches(x.get("costs",{}),a):
                continue
            current=lesson(j,a,ref)
            if current["policy"].get("management"):
                continue  # Only a prospectively verified adaptation may introduce a learned exit.
        except (KeyError,ValueError,IndexError,TypeError,OSError,StopIteration):
            continue
        if selected is None or current["score"]>selected["score"]:
            selected=current
    return selected


def prepare(j,a,observed,choice):
    insist(allowed(a) and choice,"Chưa có bài học cùng tài khoản và khung.")
    try:
        verified=lesson(j,a,choice["training"])
    except (KeyError,ValueError,IndexError,TypeError,OSError,StopIteration) as exc:
        raise ValueError("Cần đối chiếu lại bài học.") from exc
    insist(verified==choice,"Bài học đã thay đổi.")
    k=costs(a,observed)
    insist(k["measured"] and 0<k["lot"]<=a["maximum"],"Thiếu mẫu chi phí hoặc lô tối thiểu.")
    # The digest covers the actual decimal spread, without binary subtraction noise
    # when both quotes move by the same number of points during confirmation.
    k["spread"]=max(float(Decimal(str(a["ask"]))-Decimal(str(a["bid"]))),k["point"])
    k["slip"]=max(k["tick"],.15*k["spread"])
    # These are the EA's absolute boundaries, never the amount to trade. The planner
    # defaults to the broker minimum unless the owner separately approved AI sizing.
    caps=a["profile"]["limits"] or {name:a["equity"] for name in frames.KEYS}
    return dict(kind=MODE,source=key_for(a),base=a["equity"],profile=a["profile"],lesson=verified,
                caps=caps,lot=k["lot"],costs=k)


def runtime(j,a,d):
    """Recheck the consent, saved training inputs, account and approved size after relaunch."""
    if not active(d) or not allowed(a):
        return None
    proof=d["proof"]
    try:
        ref=proof["evidence"]
        saved=j.archive.load(ref)
        approval=j.archive.load(proof["approval"])
        training=saved["lesson"]
        if not (approval["kind"]==saved["kind"]==MODE and approval["snapshot"]==ref
                and saved["source"]==d["source"]==a["source"] and d["base"]==saved["base"]
                and saved["profile"]==a["profile"] and saved["caps"]==d["caps"]
                and saved["lot"]==proof["lot"]==a["minimum"]
                and proof["strategy"]==d["strategy"]==training["policy"]["id"]
                and training==lesson(j,a,training["training"])):
            return None
        return dict(id=ref,policy=training["policy"],learning=True,training=training["training"],
                    examples=training["examples"],ok=False,compatible=False,forward=[],
                    report=dict(eligible_history=False,costs=saved["costs"],reason="Học trực tiếp trên Demo."))
    except (KeyError,ValueError,IndexError,TypeError,OSError,StopIteration):
        return None


def authorized(d,a,chosen):
    if active(d):
        p=d["proof"]
        if "frames" in p:
            from . import demo_frames
            profile=(a or {}).get("profile") or {}
            item=demo_frames.effective(d,str(profile.get("minutes"))) if isinstance(p["frames"],dict) else None
            return bool(item and allowed(a) and chosen and chosen.get("learning") and "preview" not in chosen
                and d["source"]==a["source"]==p["source"] and p.get("owner") is True and p.get("protected") is True
                and chosen["id"]==item["ref"] and chosen["training"]==item["training"]
                and frames.matches(chosen["policy"],a) and p["lot"]==a["minimum"]
                and demo_frames.accepted(d,profile,chosen["policy"]["id"]))
        return bool(allowed(a) and chosen and chosen.get("learning") and "preview" not in chosen
            and d["source"]==a["source"] and p.get("owner") is True and p.get("protected") is True
            and chosen["id"]==p.get("evidence") and frames.matches(chosen["policy"],a)
            and chosen["policy"]["id"]==p["strategy"]==d["strategy"] and p["lot"]==a["minimum"])
    return bool(chosen and chosen.get("ok") and not chosen.get("learning") and "preview" not in chosen)
