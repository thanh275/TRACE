"""Retrospective training on archived MT5 M1 bars. This module cannot reserve or promote a test."""
from contextlib import closing
from statistics import median
from .journal import Archive
from .market import conflict_summary
from . import frames
from .learning import fit_policy, BASE, GAP, ENGINE_VERSION
from .replay import simulate, STANDARDS
from .snapshots import readonly
from .safeio import plain

WEEK=7*86400
MAX_WEEKS=16
MIN_ROWS=1200


def block_weeks(minutes):
    # A single gold trading week has fewer than 500 M15/M30/H1 observations.
    return {1:1,5:1,15:2,30:4,60:8}[minutes]


def windows(journal_path,src,before,cancel,minutes=1):
    """Read only older weeks from the same source, with a hard SQL boundary before any selection."""
    if not journal_path or not src or cancel.is_set():
        return []
    path=plain(journal_path.parent/"market.sqlite")
    if not path.is_file():
        return []
    for suffix in ("-wal","-shm","-journal"):
        side=plain(str(path)+suffix)
        if side.exists() and (not side.is_file() or side.stat().st_nlink!=1):
            raise ValueError("Không xác minh được tệp lịch sử.")
    cutoff=(before+3*86400)//WEEK*WEEK-3*86400  # Monday in MT5 server time.
    groups=[]
    with closing(readonly(path)) as db:
        db.execute("BEGIN")
        if conflict_summary(db,src)[0]:
            return []
        block_size=block_weeks(minutes)*WEEK
        for start in range(cutoff-MAX_WEEKS*WEEK,cutoff,block_size):
            if cancel.is_set():
                return []
            rows=db.execute("""SELECT t,o,h,l,c,vol,spread,rsi,ema,atr FROM bars
                      WHERE src=? AND t>=? AND t<? ORDER BY t""",(src,start,start+block_size)).fetchall()
            if MIN_ROWS<=len(rows)<=block_size//60 and rows[-1][0]<before:
                block=frames.compose(rows,minutes)
                if len(block)>=(MIN_ROWS if minutes==1 else 500):
                    groups.append(block)
    return groups


def brief(groups,k,lessons):
    if not groups:
        return lessons
    # The model receives aggregate context only, never account identifiers or raw portfolios.
    scale=[x[9] for rows in groups for x in rows]
    relative=[x[6]*k["point"]/x[9] for rows in groups for x in rows if x[9]>0 and x[6]>0]
    spread=format(median(relative),".4f") if relative else "chưa rõ"
    return (f"Mẫu học bổ sung có {len(scale)} nến {frames.name(frames.span(k)//60)} từ {len(groups)} đợt học trước. "
            f"Trung vị ATR {median(scale):.4f}, spread tính theo ATR {spread}. "
            "Tìm giả thuyết có thể thử qua nhiều điều kiện.\n"+lessons)


def train(groups,formula,k,archive,cancel,progress):
    """Refit from scratch on the earlier part of each block. No weights leave this experiment."""
    if not groups or not formula or not archive or cancel.is_set():
        return None
    storage=Archive(archive.home,archive.quota)
    methods=[("factor",formula,"Công thức"),("ridge",formula,"Công thức và ML"),
             ("q",formula,"Công thức và RL"),("factor",BASE,"Đối chứng xu hướng")]
    size=block_weeks(frames.span(k)//60)
    weeks=[]
    for i,rows in enumerate(groups):
        if cancel.is_set():
            return None
        progress(67+int(14*i/len(groups)),f"Thử mỗi đợt {size} tuần · {i+1}/{len(groups)}.")
        n=int(.6*len(rows))
        train_rows,study=rows[:n],rows[n+GAP:]
        scores=[]
        for kind,feature,name in methods:
            if cancel.is_set():
                return None
            p=fit_policy(kind,train_rows,feature,style=name,profile=k.get('profile'))
            sim=simulate(p,study,k)
            b=sim["B"]
            scores.append(dict(policy=p["id"],name=name,n=b["trades"],unknown=b["unknown"],
                               net=b["net"],drawdown=b["drawdown"],a=sim["A"]["net"],unclear_a=sim["A"]["unknown"]))
        ref=storage.store(rows)
        weeks.append(dict(ref=ref,n=len(rows),start=rows[0][0],through=train_rows[-1][0],
                          test=study[0][0],end=rows[-1][0],results=scores))
    summary=[]
    for index,(_,_,name) in enumerate(methods):
        scores=[block["results"][index] for block in weeks]
        known=[r["net"] for r in scores if not r["unknown"] and r["n"]]
        summary.append(dict(name=name,positive=sum(v>0 for v in known),negative=sum(v<0 for v in known),
                            complete=len(known),uncertain=len(weeks)-len(known),unknown=sum(r["unknown"] for r in scores),
                            worst=min(known) if known else None,median=round(median(known),4) if known else None))
    return dict(scope="training",deployable=False,version=ENGINE_VERSION,protocol=dict(STANDARDS),
                start=weeks[0]["start"],end=weeks[-1]["end"],count=sum(r["n"] for r in weeks),
                costs=k,summary=summary,weeks=weeks,basis=k["capital"],block_weeks=size,
                note=f"Mỗi đợt học gồm {size} tuần. Mỗi đợt dùng 60% nến đầu để học lại, cách 12 nến rồi thử trên phần còn lại. "
                "Dùng quy cách và mức phí hiện có để mô phỏng. Không cộng vốn các đợt. "
                "Loại đợt thiếu kết quả hoặc không có lệnh khỏi trung vị. Kết quả không cấp quyền giao dịch.")

def lesson(study):
    s=study["summary"][0]
    return ("Công thức có "+str(s["positive"])+" đợt dương và "+str(s["negative"])+" đợt âm ở sổ B. "+
            str(s["uncertain"])+" đợt thiếu kết quả hoặc không có lệnh. Chỉ tính trên mẫu học.")
