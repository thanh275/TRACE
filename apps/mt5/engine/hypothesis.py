"""Frozen, descriptive checks for Qwen inventions. The evaluator has no LLM or order API."""
import math
import re
from statistics import fmean
from .learning import formula
from . import frames
from .safeio import digest

METRICS=("correlation","hit_rate","signed_atr")
WARMUP=120
MIN_PAIRS=24
SCHEMA={"type":"object","additionalProperties":False,"required":["metric","bars","margin"],
        "properties":{"metric":{"type":"string","enum":list(METRICS)},
                      "bars":{"type":"integer","enum":list(range(1,9))},
                      "margin":{"type":"integer","minimum":1,"maximum":40}}}


def valid(p):
    return (isinstance(p,dict) and set(p)==set(SCHEMA["required"]) and p["metric"] in METRICS and
            type(p["bars"]) is int and 1<=p["bars"]<=8 and type(p["margin"]) is int and 1<=p["margin"]<=40)


def plan(item):
    """A legacy sentence can be read only if the entire rule is unambiguous. Never run prose."""
    if "check" in item:
        return dict(item["check"]) if valid(item["check"]) else None
    text=item.get("falsify")
    if not isinstance(text,str) or len(text)>500:
        return None
    match=re.fullmatch(r"nếu (?:hệ số )?tương quan giữa (?:điểm số|tín hiệu)(?: này)? và "
                       r"(?:lợi nhuận|tỷ suất sinh lời) ([1-8]) nến (?:tiếp theo|kế tiếp) "
                       r"(?:nhỏ hơn|dưới) 0[,.]([0-9]{1,2}) trên tập kiểm tra, giả thuyết thất bại[.]?",
                       " ".join(text.casefold().split()))
    if match:
        p=dict(metric="correlation",bars=int(match[1]),margin=int(match[2].ljust(2,"0")))
        if valid(p):
            return p
    return None


def threshold(p):
    return (p["margin"]+(50 if p["metric"]=="hit_rate" else 0))/100


def explain(p):
    if not valid(p):
        raise ValueError("Chưa xác định phép đo.")
    unit="{:.2f}".format(threshold(p)).replace(".",",")
    what={"correlation":"tương quan giữa điểm số và tỷ suất thay đổi giá dưới "+unit,
          "hit_rate":"tỷ lệ đúng hướng dưới "+str(50+p["margin"])+"%",
          "signed_atr":"thay đổi trung bình theo hướng tín hiệu dưới "+unit+" ATR"}[p["metric"]]
    return ("Bác bỏ nếu "+what+". Đo từ giá mở nến kế tiếp đến giá đóng nến thứ "+str(p["bars"])+
            ", trước chi phí. Cần ít nhất "+str(MIN_PAIRS)+" mẫu không chồng lấn.")


def bind(item):
    p=plan(item)
    if not p or not item.get("formula"):
        return None
    return dict(formula=item["formula"],check=p,title=item["title"][:220],
                hypothesis=digest([item.get(k) for k in ("title","hypothesis","formula","experiment","check","falsify")]))


def verify_plans(checks,sources):
    if not isinstance(checks,list) or len(checks)>3:
        return False
    seen=set()
    for item in checks:
        if (not isinstance(item,dict) or set(item)!={"formula","check","title","hypothesis"} or
            not valid(item["check"]) or not isinstance(item["formula"],str) or
            item["formula"] not in sources or item["formula"] in seen or
            not isinstance(item["title"],str) or not 1<=len(item["title"])<=220 or
            not isinstance(item["hypothesis"],str) or not re.fullmatch("[0-9a-f]{64}",item["hypothesis"])):
            return False
        seen.add(item["formula"])
    return True


def measure(source,p,rows):
    """Use only causal scores on a sealed interval. No forecast can use its own outcome."""
    if not valid(p):
        raise ValueError("Phép đo chưa chốt.")
    values=formula(source,rows)
    step=p["bars"]
    mode=p["metric"]
    xs,ys=[],[]
    first=end=None
    skipped=0
    for i in range(WARMUP,len(rows)-step,step):
        last=i+step
        price,close,atr=rows[i+1][1],rows[last][4],rows[i][9]
        score=values[i]
        if (rows[last][0]-rows[i-WARMUP][0]!=(WARMUP+step)*frames.seconds(rows[i]) or price<=0 or close<=0 or
            (mode!="correlation" and not score) or (mode=="signed_atr" and atr<=0)):
            skipped+=1
            continue
        if first is None:
            first=rows[i][0]
        end=rows[last][0]
        xs.append(score)
        delta=close-price
        if mode=="correlation":
            ys.append(delta/price)
        elif mode=="hit_rate":
            ys.append(float(delta*score>0))
        else:
            ys.append((delta if score>0 else -delta)/atr)
    n=len(xs)
    value=None
    if n>=MIN_PAIRS:
        if mode=="correlation":
            a,b=fmean(xs),fmean(ys)
            den=math.sqrt(math.fsum((x-a)**2 for x in xs)*math.fsum((y-b)**2 for y in ys))
            if den>0:
                ratio=math.fsum((x-a)*(y-b) for x,y in zip(xs,ys))/den
                value=min(1.,max(-1.,ratio))
        else:
            value=fmean(ys)
    verdict="unknown"
    if value is not None and math.isfinite(value):
        verdict="rejected" if value<threshold(p) else "observed"
    else:
        value=None
    return dict(n=n,skipped=skipped,first=first,end=end,value=value,minimum=threshold(p),
                verdict=verdict,rule=explain(p),scope="forecast",deployable=False)


def measure_all(checks,hold):
    return [measure(item["formula"],item["check"],hold) for item in checks]


def reproduce(report,hold):
    try:
        if not verify_plans(report["checks"],[v["formula"] for v in report["comparisons"]]):
            return False
        expected=measure_all(report["checks"],hold) if report["independent"] else []
        return digest(expected)==digest(report["measurements"])
    except (TypeError,ValueError,KeyError,ArithmeticError):
        return False


def direct_forecast_ok(report):
    """The raw forecast can veto its own direct use. It cannot endorse any strategy."""
    policy=report["policy"]
    if policy["kind"]!="factor":
        return True
    for item,outcome in zip(report["checks"],report["measurements"]):
        if policy["source"]==item["formula"] and outcome["verdict"]!="observed":
            return False
    return True

def describe(item,outcome):
    names={"observed":"Chưa bị bác bỏ","rejected":"Bị bác bỏ","unknown":"Chưa đủ bằng chứng"}
    m=item["check"]
    value="chưa rõ" if outcome["value"] is None else format(outcome["value"],".4f")
    return (item["title"][:80]+" · "+names[outcome["verdict"]]+" · "+m["metric"]+" "+
            str(m["bars"])+" nến, đo "+value+", ngưỡng "+format(outcome["minimum"],".2f")+
            " trên "+str(outcome["n"])+" mẫu trước chi phí.")
