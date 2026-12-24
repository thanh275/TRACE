"""Bounded background research. Callers pass immutable copies, never the control journal."""
import math
import time
from . import evolution, history, hypothesis, qwen, ledger, quotes, frames, compact, lab, library
from .learning import split_rows, scores, ENGINE_VERSION, population, formula, ModelError
from .replay import evaluate, validate_evidence, consistent, checked_history, limits_study, replay_limits, STANDARDS, costs, simulate, objective
from .forward import assess, evaluate_next
from .safeio import database, digest
from .market import key_for, compare_indicators
from .journal import now
from .safety import registry_choice

TOPICS=(
    "Kiểm tra giá vàng tiếp diễn hay đảo chiều sau khi biên độ co hẹp.",
    "Tìm dấu hiệu xấu đi khi chi phí khớp lệnh tăng so với biên độ.",
    "So sánh tín hiệu xu hướng với tín hiệu hồi phục theo từng trạng thái biến động.",
    "Tìm cách nhận biết một giai đoạn đứng ngoài hiệu quả hơn giao dịch.",
    "Nghiên cứu ảnh hưởng của thời điểm biết tin đến quyết định đứng ngoài.",
    "Đề xuất đặc trưng đo độ bất đối xứng giữa đà tăng và giảm của vàng.",
)


def resource_plan(machine):
    if machine.get("thermal","nominal") in ("critical","serious"):
        return "rest",900,"Mac đang nóng. Tự tiếp tục khi nhiệt độ giảm."
    if machine.get("memory","normal")=="critical":
        return "rest",900,"Mac đang thiếu bộ nhớ nghiêm trọng. Tự tiếp tục khi ổn định."
    if not machine:
        return "rest",60,"Đang kiểm tra nguồn điện và tải trên Mac."
    if not machine.get("ac",True) and machine.get("battery",100)<20:
        return "rest",900,"Pin yếu, chỉ theo dõi và bảo vệ."
    if machine.get("memory","normal")=="warning":
        return "rest",900,"Mac báo áp lực bộ nhớ. Tạm hoãn nghiên cứu và tự tiếp tục khi ổn định."
    if machine.get("busy",False):
        return "light",300,"Giảm tải khi máy đang bận."
    if not machine.get("ac",True) or machine.get("low_power",False) or machine.get("thermal")=="fair":
        return "light",300,"Giảm nhịp nghiên cứu để tiết kiệm điện."
    return "normal",60,"Nghiên cứu trên Mac khi có dữ liệu mới."


def topic_for(j,src,boundary=None,offset=0,minutes=1,public=False):
    """Alternate diverse starting points with unused questions from prior training, never commands."""
    index="topic_number" if minutes==1 else "topic_number:"+frames.series_key(src,minutes)
    i=j.get(index,2*frames.MINUTES.index(minutes))
    j.put(index,i+1)
    latest={r[0].strip().casefold() for r in j.db.execute(
        "SELECT title FROM tasks WHERE src=? AND minutes=? ORDER BY id DESC LIMIT 24",(src,minutes))}
    if public and boundary is not None and i%4==1:
        method=library.agenda(j,src,minutes,boundary-offset)
        if method:
            return method["topic"]
    if i%2 and boundary is not None:
        rows=j.db.execute("""SELECT ref FROM ideas WHERE src=? AND minutes=? AND boundary<=?
                             ORDER BY t DESC,rowid DESC LIMIT 8""",(src,minutes,boundary))
        choices=[j.archive.load(key) for (key,) in rows]
        choices.extend(j.archive.load(r["id"]).get("experiment",{}) for r in j.trials(src,limit=3,minutes=minutes)
                       if r["split"]["train_end"]<=boundary)
        for item in choices:
            title=str(item.get("next") or "").strip()[:500]
            if (title and title.casefold() not in latest and
                all(s["known"]<=boundary-offset for s in item.get("sources",[]))):
                return title
    return TOPICS[(i//2)%len(TOPICS)]


DRAFT_WAIT="Chờ dữ liệu học sau thời điểm tiếp nhận tài liệu."
INITIAL_WAIT="Chờ 900 nến đóng từ MT5."
MODEL_WAIT="Chờ tự kết nối lại mô hình. Đã giữ nhiệm vụ."
QWEN_WAIT="Chưa nhận được kết quả từ Qwen. Sẽ tự thử lại sau ít nhất hai phút."


def draft(topic,lessons,articles):
    """A pre-data hypothesis cannot supply a score, order, or a retrospective validation."""
    items=library.material(articles,now())[:5]
    result=qwen.propose(topic,dict(state="Chưa có đủ lịch sử. Hãy phác thảo giả thuyết, chưa được nêu kết quả."),
                        lessons,[x["title"] for x in items])
    result["sources"]=[library.reference(r) for r in items]
    result["note"]="Bản phác thảo trước khi đủ dữ liệu MT5. Chưa chạy mã hoặc kiểm chứng."
    result["earliest_training"]=max([now() if lessons else 0]+[int(x["known"]) for x in items])
    return result


def training_patterns(j,src,cutoff,minutes):
    """Numeric-only summary of earlier training samples for this instrument, frame and as-of point."""
    counts={"attempts":0,"no_signal":0,"positive":0,"negative":0,"uncertain":0}
    rows=j.db.execute("""SELECT ref FROM ideas WHERE src=? AND minutes=? AND t<=?
                          ORDER BY t DESC,rowid DESC LIMIT 32""",(src,minutes,cutoff))
    for (ref,) in rows:
        try:
            x=j.archive.load(ref)["exploration"]
            if x.get("deployable") is not False or x["scope"]!="training" or frames.span(x.get("costs",{}))!=60*minutes:
                continue
            baseline=next((p for p in x["results"] if p.get("novel") and p["style"]=="Công thức mới"),{})
            field=("no_signal" if not baseline.get("n") else "uncertain" if baseline["unknown"] or not baseline.get("net")
                   else "positive" if baseline["net"]>0 else "negative")
            counts[field]+=1
            counts["attempts"]+=1
        except (ValueError,TypeError,KeyError,OSError):
            continue
    return counts


def research_memory(j,src,cutoff=None,minutes=None):
    snippets=[]
    limit=now() if cutoff is None else cutoff
    for item in ledger.lessons(j,src,until=limit+1,cutoff=limit,limit=2,minutes=minutes):
        snippets.append(item["strategy"][:10]+" · "+item["note"]+
                  " Ròng "+format(item["net"],".2f")+" USD, thấp nhất "+format(item["worst"],".2f")+
                  " USD. "+("Còn chi phí ước tính." if item["estimated"] else ""))
    for r in j.trials(src,until=limit+1,limit=6,minutes=minutes):
        snippets.append(r["proposal"][:100]+" · "+r["name"]+" · "+r["reason"][:200])
        for outcome in r.get("forecasts",[]):
            snippets.append(outcome[:240])
    for (ref,) in j.db.execute("SELECT ref FROM ideas WHERE src=? AND (? IS NULL OR minutes=?) AND t<=? ORDER BY t DESC LIMIT 3",(src,minutes,minutes,limit)):
        value=j.archive.load(ref)
        snippets.append(value["title"][:80]+" · "+value["exploration"]["reason"][:135])
        info=value.get("history")
        if info:
            snippets.append(history.lesson(info))
    return "\n".join(snippets)


def reserve_window(path,src,start,end,stamp):
    db=database(path)
    try:
        with db:
            return db.execute("""INSERT OR IGNORE INTO windows SELECT ?,?,?,? WHERE NOT EXISTS
                (SELECT 1 FROM windows WHERE src=? AND start<=? AND end>=?)""",
                (src,start,end,stamp,src,end,start)).rowcount==1
    finally:
        db.close()


def _training_only(result):
    evidence=result.get("lab") or {}
    return bool(isinstance(evidence,dict) and evidence.get("equivalent") is True
                and evidence.get("scope")=="training" and evidence.get("deployable") is False)


def work(rows,spec,topic,lessons,articles,path,observed,model_ready,cancel,progress,proposer=None,prior=(),archive=None,seed=None,history_path=None):
    """Select closed, chronological training data first. Nothing resembling a held-out price enters Qwen."""
    src=key_for(spec)
    train,val,hold=split_rows(rows)
    articles=library.material(articles,train[-1][0]-spec["server_time"]+spec["utc"])
    progress(12,"Đã tách dữ liệu học, chọn phương pháp và kiểm tra kín.")
    groups=history.windows(history_path,src,train[0][0],cancel,frames.span(spec)//60)
    k=costs(spec,observed)
    lessons=history.brief(groups,k,lessons)
    result=dict(title="Đối chứng số học",hypothesis=topic,formula_valid=False,attempts=[])
    if model_ready or seed:
        topic=frames.prompt(spec,topic)
        progress(24,"Đang thử lại nguyên bản đã lưu." if seed else "AI đang tạo giả thuyết và mã thử.")
        result=qwen.experiment(topic,train,lessons,[item["title"]+" · "+item["description"][:160]
            for item in articles],cancel.is_set,seed=seed,patterns=spec.get("patterns"),**({"proposer":proposer} if proposer else {}))
    if cancel.is_set():
        return None
    if not seed:
        result["sources"]=[library.reference(r) for r in articles]
    if (model_ready or seed) and not result.get("formula_valid"):
        # Account for failed inventions without looking at validation or consuming the test.
        result["exploration"]=dict(scope="training",start=train[0][0],end=train[-1][0],data=digest(train),
              n=len(train),results=[],valid=False,score=-1e12,costs=k,deployable=False,
              reason="Công thức chưa hợp lệ. Đã lưu các lần thử và giữ nguyên giai đoạn kiểm tra độc lập.")
        return None,result
    result["indicators"]=compare_indicators(rows,spec["point"])
    result["inputs"]={"source":"MT5","symbol":spec["symbol"],"interval":frames.name(frames.span(spec)//60),"count":len(rows),
                      "tick_size":spec["tick_size"],"lot_step":spec["step"],"server_offset":spec["server_time"]-spec["utc"]}
    result["label"]="Thử riêng mã JavaScript trên dữ liệu học. Bộ kiểm chứng chỉ nhận công thức đã phân tích."
    progress(65,"So sánh công thức, hồi quy và học tăng cường.")
    def reserve(start,end,stamp):
        if cancel.is_set():
            return False
        progress(85,"Khóa giai đoạn kiểm tra và thử chi phí bất lợi.")
        return reserve_window(path,frames.series_key(src,frames.span(spec)//60),start,end,stamp)
    # Unmatched JS can suggest repairs inside the workshop, never contribute a live formula.
    equivalent=_training_only(result)
    combined=[result["formula"]] if result.get("formula_valid") and equivalent else []
    checks=[hypothesis.bind(result)] if combined else []
    if groups and combined:
        result["history"]=history.train(groups,combined[0],k,archive,cancel,progress)
    if cancel.is_set():
        return None
    result["earlier"]=[]
    for item in prior:
        if item.get("end",1e30)>train[-1][0] or item["formula"] in combined:
            continue
        try:
            formula(item["formula"],train)
            combined.append(item["formula"])
            checks.append(item.get("bound"))
            result["earlier"].append(dict(ref=item["ref"],title=item["title"],end=item["end"]))
        except ModelError:
            continue
        if len(combined)>=3:
            break
    # Raw quotes are visible only to the trusted evaluator, never to candidate code.
    progress(74,"Đang đối chiếu các khối tick theo khung đã chọn.")
    tick_map=quotes.read_paged(path.parent/"market.sqlite",src,val,hold,cancel.is_set,archive)
    if cancel.is_set():
        return None
    try:
        report=evaluate(rows,spec,combined,reserve,observed=observed,tick_map=tick_map,checks=[s for s in checks if s])
    except InterruptedError:
        if cancel.is_set():
            return None
        raise
    if tick_map:
        result["_quotes"]=quotes.payload(tick_map)
    if cancel.is_set():
        return None
    if result["indicators"]["state"]!="ok":
        report["eligible_history"]=False
        report["reason"]="Sai khác chỉ báo, cần xác minh. "+report["reason"]
    result["_sample"]=rows
    if archive is not None and not cancel.is_set():
        progress(94,"Đang lưu và kiểm tra lại bằng chứng nến và tick.")
        archive.prepare(report,result)
    return report,result


def performance(j,src,ref,samples):
    # A strong paper result must not mask deterioration after deployment.
    paper=evaluate_next(samples)
    events=j.db.execute("""SELECT status,net,risk,delta FROM outcomes WHERE src=? AND ref=? AND
          book='demo' AND status IN ('unknown','closed') ORDER BY created DESC LIMIT ?""",
          (src,ref,STANDARDS["monitor"])).fetchall()
    realized=[dict(complete=s=="closed" and r is not None and r>0 and pnl is not None,risk=r,pnl=pnl)
              for s,pnl,r,_ in reversed(events)]
    demo=evaluate_next(realized)
    pairs=[delta for _,_,_,delta in events if delta is not None]
    reason=demo["reason"] if demo["declined"] else paper["reason"]
    return dict(declined=demo["declined"] or paper["declined"],demo=demo,paper=paper,
                reason=("Demo · " if demo["declined"] else "Sổ ảo · ")+reason,
                paired=len(pairs),net_delta=round(sum(pairs),4) if pairs else None)


def candidate(j,src,ref):
    row=j.db.execute("SELECT t,state FROM trials WHERE src=? AND id=?",(src,ref)).fetchone()
    if not row:
        return None
    value=j.archive.load(ref)
    report=value["report"]
    p=report["policy"]
    compatible=consistent(report)
    initial=value["experiment"]
    if (initial.get("experiment") and initial.get("formula")==p.get("source") and
            not _training_only(initial)):
        compatible=False
    if report["independent"]:
        s=report["split"]
        saved=j.db.execute("""SELECT 1 FROM windows w JOIN trial_inputs i ON i.trial=? AND i.ref=?
                 WHERE w.receipt=? AND w.src=? AND w.start=? AND w.end=?""",
                 (ref,report["data"],report["protocol_hash"],frames.series_key(src,frames.span(p)//60),
                  s["test_start"],frames.end(s,p))).fetchone()
        if not saved and frames.span(p)>60 and "capital" not in report["costs"]:
            saved=j.db.execute("""SELECT 1 FROM windows w JOIN trial_inputs i ON i.trial=? AND i.ref=?
                     WHERE w.receipt=? AND w.src=? AND w.start=? AND w.end=?""",
                     (ref,report["data"],report["protocol_hash"],src,s["test_start"],frames.end(s,p))).fetchone()
        compatible=bool(compatible and saved and value["experiment"].get("sample_ref")==report["data"] and
                        j.archive.verified_sample(report["data"],s,p["dataset"],report.get("quotes"),report=report,defer=True))
        quote_ref=report.get("quotes",{}).get("ref")
        if quote_ref:
            compatible=bool(compatible and j.db.execute("SELECT 1 FROM trial_ticks WHERE trial=? AND ref=?",
                                                        (ref,quote_ref)).fetchone())
            if compatible and report["quotes"].get("blocks"):
                ids={r[0] for r in j.db.execute("SELECT ref FROM tick_blocks WHERE trial=?",(ref,))}
                compatible=ids==set(quotes.block_keys(report["quotes"]))
    forward=assess(j,src,ref,after=row[0],terms=report["costs"])
    check=performance(j,src,ref,forward)
    if report["eligible_history"] and (not checked_history(report) or
       value["experiment"].get("indicators",{}).get("state")!="ok"):
        compatible=False
    ok=compatible and row[1]=="qualified" and validate_evidence(report,forward)
    return dict(id=ref,t=row[0],policy=p,compatible=compatible,ok=ok,declined=check["declined"] or
                row[1]=="retired",until=row[0]+30*86400,report=report,forward=forward,facts=check)


def cohort(entries,previous,stamp,size=3):
    """Keep enrolled candidates through observation. A new study does not reset their clock."""
    pool={c["id"]:c for c in entries if c["compatible"] and c["report"].get("eligible_history")
          and not c["declined"] and not c["ok"] and c["until"]>stamp}
    keep=[pool.pop(k) for k in previous if k in pool]
    return (keep+list(pool.values()))[:size]


def select(j,a,current=None,at=None,watch=None,approved_caps=None):
    src=key_for(a)
    t=at or now()
    entries=[]
    # New exploratory tasks must not displace already validated versions.
    minutes=frames.span(a)//60
    rows=j.db.execute("""SELECT id,state FROM trials WHERE src=? AND minutes=? AND t>? AND state!='retired' AND
             (state='qualified' OR id IN (SELECT id FROM trials WHERE src=? AND minutes=? ORDER BY t DESC,rowid DESC LIMIT 6))
             ORDER BY t DESC,rowid DESC LIMIT 64""",(src,minutes,t-30*86400,src,minutes))
    for ident,state in rows.fetchall():
        r={"id":ident,"state":state}
        try:
            c=candidate(j,src,r["id"])
            if c and not frames.matches(c["policy"],a):
                continue
            if c and c["declined"] and r["state"]!="retired":
                with j.db:
                    j.db.execute("UPDATE trials SET state='retired' WHERE id=?",(c["id"],))
                j.event("warning","Đã loại phiên bản suy giảm.",c["facts"],c["id"])
                j.put("last_retired:"+src,dict(ref=c["id"],t=t,reason=c["facts"]["reason"]))
            if c and c["compatible"] and not c["declined"] and c["until"]>t:
                entries.append(c)
        except (KeyError,ValueError,OSError,TypeError):
            continue
    live=offer=None
    if current and (a["positions"] or a["orders"]):
        # Never replace the strategy managing an existing position.
        live=next((c for c in entries if c["policy"]["id"]==current and c["ok"]),None)
    else:
        while True:
            selected=registry_choice(entries,t)
            if not selected:
                break
            c=next(c for c in entries if c["id"]==selected)
            proposal=limits_study(c["report"],c["forward"],a["equity"])
            if proposal:
                decision=j.get("risk_decision:"+src+":"+proposal["protocol"])
                if approved_caps is None or (not decision and frames.cap_ok(a.get("profile"),approved_caps) and max(approved_caps.values())<a["equity"] and
                    replay_limits(c["report"]["costs"],c["forward"],a["equity"],approved_caps)["suitable"]):
                    live=c
                    offer=dict(proposal,trial=c["id"],until=c["until"],decision=decision)
                    break
            # Keep the version in the research pool. A prior verified one may still work.
            c["ok"]=False
    cohort_key="cohort:"+frames.series_key(src,minutes)
    previous=j.get(cohort_key,[])
    following=cohort(entries,previous,t)
    ids=[c["id"] for c in following]
    if ids!=previous and not j.archive.checking:
        j.put(cohort_key,ids)
    if watch is not None:
        watch[:]=following
    shadow=live or next(iter(following),None) or next((c for c in entries if c["report"]["independent"]),None)
    return live,shadow,offer


def explore(train,spec,topic,lessons,articles,observed,cancel,progress,proposer=None,seed=None,archive=None,history_path=None):
    """No file handle or database path. Receives only bars from the training partition."""
    if cancel.is_set():
        return None
    k=costs(spec,observed)
    articles=library.material(articles,train[-1][0]-spec["server_time"]+spec["utc"])
    groups=history.windows(history_path,key_for(spec),train[0][0],cancel,frames.span(spec)//60)
    lessons=history.brief(groups,k,lessons)
    topic=frames.prompt(spec,topic)
    progress(15,"Đang thử lại bản đã lưu trên dữ liệu học." if seed else "AI đang phát minh trên phần dữ liệu học.")
    result=qwen.experiment(topic,train,lessons,[x["title"]+" · "+x["description"][:160]
                for x in articles],cancel.is_set,seed=seed,patterns=spec.get("patterns"),**({"proposer":proposer} if proposer else {}))
    if cancel.is_set():
        return None
    progress(62,"Thử mã cách ly và so sánh các cách học trên mẫu nội bộ.")
    if not seed:
        result["sources"]=[library.reference(r) for r in articles]
    boundary=max(250,int(len(train)*.60))
    training,internal=train[:boundary],train[boundary+STANDARDS["embargo"]:]
    pieces=[]
    proposed={}
    if result.get("formula_valid"):
        population_items=population(training,result["formula"],k.get("profile"))
        result.pop("compact",None)
        result.pop("council",None)
        if _training_only(result):
            try:
                model,receipt=compact.train(training,result["formula"],k.get("profile"),cancel.is_set)
                result["compact"]=receipt
                population_items.append(model)
            except (lab.LabError,ModelError):
                if cancel.is_set():
                    return None
                result["compact"]=dict(isolated=False,scope="training")
        if spec.get("adaptive_lab") and _training_only(result):
            from . import council
            panel=council.train(training,result["formula"],k,cancel.is_set)
            if panel:
                strategy,result["council"]=panel
                population_items.append(strategy)
        for p in population_items:
            if cancel.is_set():
                return None
            sample=simulate(p,internal,k)
            if p["source"]==result["formula"]:
                proposed[p["id"]]=p
            pieces.append(dict(style=p["style"],id=p["id"],novel=p["source"]==result["formula"],
                    objective=round(objective(sample),5),n=sample["B"]["trades"],
                    net=sample["B"]["net"],drawdown=sample["B"]["drawdown"],unknown=sample["B"]["unknown"]))
    if groups and result.get("formula_valid"):
        result["history"]=history.train(groups,result["formula"],k,archive,cancel,progress)
    if cancel.is_set():
        return None
    scored=[v for v in pieces if v["novel"] and v["n"]>0]
    valid=bool(scored)
    score=max((v["objective"] for v in scored),default=-1e12)
    reason=("Đã thử trên dữ liệu học. Cần một giai đoạn kiểm chứng mới." if valid else
            "Chưa có công thức tạo được giao dịch nội bộ. Đã lưu kết quả để nghiên cứu tiếp.")
    if result.get("history"):
        reason+=" "+history.lesson(result["history"])
    result["exploration"]=dict(scope="training",start=train[0][0],end=train[-1][0],data=digest(train),n=len(train),
            results=pieces,valid=valid,score=score,costs=k,reason=reason,deployable=False)
    # A paper-only observation must point back to an actual, reproducible training run.
    # Never call the sandbox program from the signal, portfolio, or execution path.
    if (archive and valid and _training_only(result) and
            compare_indicators(train[-800:],spec["point"])["state"]=="ok"):
        best=max(scored,key=lambda v:v["objective"])
        result["exploration"]["preview"]=dict(policy=proposed[best["id"]],sample=archive.store(train),
            training=boundary,source=key_for(spec),version=STANDARDS["version"])
    return result


def save_idea(j,src,task,result):
    ref=j.archive.store(result)
    x=result["exploration"]
    with j.db:
        j.pin_training(ref,result)
        library.register(j,src,ref,result,frames.span(x.get("costs") or {})//60,now())
        j.db.execute("INSERT OR IGNORE INTO ideas(ref,src,task,t,boundary,formula,score,valid,minutes) VALUES(?,?,?,?,?,?,?,?,?)",
            (ref,src,task,now(),x["end"],digest(result.get("formula","")),x["score"],int(x["valid"]),frames.span(x.get("costs") or {})//60))
    return ref


def ideas(j,src,boundary,limit=2,minutes=1):
    found=evolution.shortlist(j,src,minutes,boundary,limit)
    if len(found)>=limit:
        return found
    seen={digest(r["formula"]) for r in found}
    for ref,signature,end in j.db.execute("""SELECT ref,formula,boundary FROM ideas i WHERE src=? AND valid=1
        AND NOT EXISTS (SELECT 1 FROM workshop w WHERE w.origin=i.ref)
        AND minutes=? AND boundary<=? AND t>=? ORDER BY score DESC,t DESC LIMIT 80""",(src,minutes,boundary,now()-30*86400)):
        if signature in seen:
            continue
        try:
            item=j.archive.load(ref)
            evidence=item.get("lab") or {}
            if (not item.get("experiment") or evidence.get("equivalent") is not True or
                evidence.get("deployable") is not False or evidence.get("scope")!="training" or
                signature!=digest(item.get("formula"))):
                continue
            script=digest(item["experiment"])
            if j.db.execute("""SELECT 1 FROM workshop WHERE src=? AND minutes=? AND signature=?
                         UNION ALL SELECT 1 FROM proposals WHERE src=? AND kind='28C' AND
                         signature=? AND state='reject' LIMIT 1""",(src,minutes,script,src,script)).fetchone():
                continue
        except (OSError,ValueError):
            continue
        seen.add(signature)
        found.append(dict(ref=ref,formula=item["formula"],title=item["title"],end=end,bound=hypothesis.bind(item)))
        if len(found)>=limit:
            break
    return found


def preview_policy(j,src,ref):
    """Load a sealed, non-deployable idea. This object cannot be a historical trial."""
    item=j.archive.load(ref)
    x=item["exploration"]
    v=x["preview"]
    p=v["policy"]
    candidates=[r for r in x["results"] if r["novel"] and r["n"]>0]
    if not (x["scope"]=="training" and x["deployable"] is False and x["valid"] and
         item["formula_valid"] and _training_only(item) and
         v["version"]==STANDARDS["version"] and v["source"]==src and v["sample"]==x["data"] and
         p["version"]==ENGINE_VERSION and p["source"]==item["formula"] and
         candidates and max(candidates,key=lambda r:r["objective"])["id"]==p["id"] and
         p["id"]==digest({k:y for k,y in p.items() if k!="id"})[:20] and
         j.db.execute("""SELECT 1 FROM training_inputs i JOIN ideas a ON i.trial=a.ref
            WHERE i.trial=? AND i.ref=? AND a.src=? AND a.valid=1 AND a.boundary=?""",
            (ref,v["sample"],src,x["end"])).fetchone()):
        raise ValueError("Chưa xác minh được ý tưởng quan sát.")
    sample=j.archive.load(v["sample"])
    n=v["training"]
    if not (len(sample)==x["n"] and n==max(250,int(len(sample)*.60)) and n<len(sample) and
            sample[0][0]==x["start"] and sample[-1][0]==x["end"] and sample[n-1][0]==p["trained"] and
            digest(sample[:n])==p["dataset"] and
            (p["kind"]!="compact" or compact.verified(p,sample[:n],item.get("compact")))):
        raise ValueError("Mẫu học không khớp với công thức quan sát.")
    if p["kind"]=="council":
        from . import council
        if not council.verified(p,sample[:n],x["costs"],item.get("council")):
            raise ValueError("Không tái lập được hội đồng trên tập học.")
    return p


def preview(j,a,at=None):
    """Only used in read-only mode when there is no compatible trial for the paired book."""
    src=key_for(a)
    stamp=now() if at is None else at
    key="preview:"+src+(":"+digest(a["profile"])[:16] if a.get("profile") else "")
    prior=j.get(key,{})
    active=prior.get("ref")
    n=0
    if active:
        n=j.db.execute("SELECT count(*) FROM signals WHERE src=? AND policy=? AND book='pair'",
                       (src,active)).fetchone()[0]
    keep=active and prior.get("version")==STANDARDS["version"] and n<STANDARDS["monitor"] and 0<=stamp-prior["t"]<86400
    if keep:
        rows=[(active,prior["row"])]
    else:
        rows=j.db.execute("""SELECT ref,rowid FROM ideas WHERE src=? AND minutes=? AND rowid>? AND
              valid=1 AND t BETWEEN ? AND ? AND boundary<? ORDER BY rowid DESC LIMIT 12""",
              (src,frames.span(a)//60,prior.get("row",0),stamp-86400,stamp,a["server_time"]-frames.span(a))).fetchall()
    for ref,row in rows:
        try:
            p=preview_policy(j,src,ref)
            if not frames.matches(p,a):
                continue
        except (ValueError,KeyError,TypeError,IndexError,OSError):
            continue
        if not keep:
            prior=dict(ref=ref,row=row,t=stamp,selected=a["server_time"],version=STANDARDS["version"])
            j.put(key,prior)
            j.event("paper","Bắt đầu quan sát công thức mới trên hai sổ ảo.",
                    dict(result="Chỉ nghiên cứu. Các lượt này không dùng để xét bật Demo."),ref)
            n=0
        return dict(id=ref,policy=p,preview=prior["selected"],n=n,ok=False,
                    compatible=False,report=dict(eligible_history=False))
    return None
