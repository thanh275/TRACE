"""Disposable accounting projections. Only the original records can authorize a trade.

All times are UTC milliseconds, including the time a result first became known.
The two simulated legs settle independently. A missing leg cannot erase its peer.
"""
import json
from .journal import now


def install(j):
    j.db.executescript("""
    CREATE TABLE IF NOT EXISTS manual_exits(
        src TEXT,id TEXT,paper TEXT,PRIMARY KEY(src,id)) WITHOUT ROWID;
    CREATE INDEX IF NOT EXISTS manual_paper ON manual_exits(src,paper);
    CREATE TABLE IF NOT EXISTS execution_map(
        src TEXT,deal TEXT,session TEXT,position TEXT,request TEXT,PRIMARY KEY(src,deal)) WITHOUT ROWID;
    CREATE INDEX IF NOT EXISTS execution_request ON execution_map(src,request);
    CREATE INDEX IF NOT EXISTS execution_position ON execution_map(src,session,position);
    CREATE TABLE IF NOT EXISTS outcomes(
        src TEXT,id TEXT,book TEXT,policy TEXT,ref TEXT,created INTEGER,filled INTEGER,ended INTEGER,
        status TEXT,net REAL,cost REAL,swap REAL,volume REAL,risk REAL,slippage REAL,delta REAL,
        measured INTEGER,reason TEXT,known INTEGER,session TEXT,position TEXT,paper TEXT,
        PRIMARY KEY(src,id,book)) WITHOUT ROWID;
    CREATE INDEX IF NOT EXISTS outcome_closed ON outcomes(src,book,status,ended);
    CREATE INDEX IF NOT EXISTS outcome_version ON outcomes(src,ref,book,created);
    CREATE INDEX IF NOT EXISTS outcome_known ON outcomes(src,known,policy);
    CREATE INDEX IF NOT EXISTS outcome_position ON outcomes(src,session,position);
    CREATE INDEX IF NOT EXISTS outcome_paper ON outcomes(src,paper);
    """)
    from . import trade_review
    trade_review.install(j)
    if j.get("ledger_version")==1:
        return
    with j.db:
        for src,payload in j.db.execute("SELECT src,payload FROM fills"):
            index_fill(j,src,json.loads(payload))
        for src,payload in j.db.execute("SELECT src,payload FROM signals WHERE book IN ('pair','practice') AND status!='skipped'"):
            paper(j,src,json.loads(payload))
        for src, in j.db.execute("SELECT DISTINCT src FROM signals WHERE book='demo'"):
            refresh(j,src)
        j.db.execute("INSERT OR REPLACE INTO kv VALUES('ledger_version','1')")


def index_fill(j,src,f):
    j.db.execute("INSERT OR REPLACE INTO execution_map VALUES(?,?,?,?,?)",
                 (src,str(f["deal"]),f["session"],str(f["position"]),f["id"]))


def save(j,src,d,book,filled,ended,status,net,cost,swap,volume,slip,delta,measured,reason):
    known=now()*1000
    if book=="demo":
        from . import trade_review
        trade_review.settle(j,src,d,status,net,cost,swap,slip,reason,known//1000)
    if status in ("closed","rejected","cancelled"):
        # Re-reading an unchanged receipt cannot move its first-known time earlier.
        prior=j.db.execute("""SELECT known FROM outcomes WHERE src=? AND id=? AND book=? AND status=?
                  AND ended IS ? AND net IS ? AND delta IS ?""",(src,d["id"],book,status,ended,net,delta)).fetchone()
        if prior:
            known=prior[0]
    j.db.execute("""INSERT OR REPLACE INTO outcomes VALUES(
                    ?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
             (src,d["id"],book,d["strategy"],d.get("ref"),d["created"]*1000,filled,ended,status,net,
              cost,swap,volume,d.get("risk"),slip,delta,int(bool(measured)),reason,known,d.get("session"),
              str(d["position"]) if d.get("position") else None,d.get("paper")))


def paper(j,src,d):
    if d["status"]=="skipped":
        return
    offset=1000*d.get("offset",j.get("server_offset",0))
    both=d["status"]=="closed"
    for name in ("A","B"):
        x=d[name]
        closed=x["closed"] is not None and x["pnl"] is not None
        status="closed" if closed else d["status"]
        ended=x["closed"]-offset if closed else d.get("resolved") if status=="unknown" else None
        delta=round(d["B"]["pnl"]-d["A"]["pnl"],6) if both and name=="B" else None
        channel="practice_"+name if d.get("paper_only") else name
        save(j,src,d,channel,d["opened"]-offset,ended,status,x["pnl"],x["cost"],None,d["lot"],
             None,delta,d["costs"]["measured"],x.get("reason") or d.get("reason"))
    if both and not d.get("paper_only"):
        ids={i for (i,) in j.db.execute("SELECT id FROM outcomes WHERE src=? AND paper=?",(src,d["id"]))}
        if ids:
            refresh(j,src,ids)


def refresh(j,src,ids=None):
    from .terminal import demo_rows
    for d in demo_rows(j,src,limit=-1,ids=ids,audit=True):
        if j.db.execute("SELECT 1 FROM manual_exits WHERE src=? AND id=?",(src,d["id"])).fetchone():
            # Preserve the immutable execution trail for reconciliation only.
            j.db.execute("DELETE FROM outcomes WHERE src=? AND id=? AND book='demo'",(src,d["id"]))
            j.db.execute("DELETE FROM trade_checks WHERE src=? AND id=? AND stage='outcome'",(src,d["id"]))
            continue
        status=d["status"]
        shift=1000*d.get("offset",j.get("server_offset",0))
        filled=min((f["time"]-shift for f in d["fills"] if f["entry"]==0),default=None)
        ended=None
        if status=="closed":
            ended=max(f["time"]-shift for f in d["fills"] if f["entry"] in (1,3))
        elif status in ("rejected","cancelled"):
            ended=(d.get("history") or [d])[-1].get("t",d["created"])*1000
        cost=-d["commission"]-d["fee"] if d["fills"] else None
        delta=(d.get("comparison") or {}).get("net_delta")
        save(j,src,d,"demo",filled,ended,status,d["net"],cost,d["swap"],d["filled"],d["slippage"],
             delta,True,d["origin"] or d["reason"])


def fills_changed(j,src,positions):
    ids=set()
    for session,pos in positions:
        ids.update(row[0] for row in j.db.execute("""SELECT request FROM execution_map WHERE src=? AND
          session=? AND position=? AND request!='-' UNION SELECT id FROM outcomes WHERE src=? AND
          session=? AND position=?""",(src,session,pos,src,session,pos)))
    if ids:
        refresh(j,src,ids)


def lessons(j,src,start=0,until=2**62,*,cutoff=None,limit=8,minutes=None):
    """Measure results separately per account, strategy and book. No chat or article content."""
    end=min(until,2**53)*1000
    known=min(cutoff,2**53)*1000 if cutoff is not None else 2**63-1
    values=[]
    for book in ("demo","B","A"):
        rows=j.db.execute("""SELECT policy,count(*),sum(net),sum(net>0),sum(cost),sum(swap),
                count(delta),sum(delta),avg(slippage),min(net),sum(measured),min(ended),max(ended)
             FROM outcomes WHERE src=? AND book=? AND status='closed' AND ended>=? AND ended<? AND known<=?
               AND (? IS NULL OR EXISTS(SELECT 1 FROM trials t WHERE t.id=outcomes.ref AND t.src=outcomes.src AND t.minutes=?)
                    OR EXISTS(SELECT 1 FROM ideas i WHERE i.ref=outcomes.ref AND i.src=outcomes.src AND i.minutes=?))
             GROUP BY policy ORDER BY max(ended) DESC,policy LIMIT ?""",(src,book,start*1000,end,known,minutes,minutes,minutes,limit))
        for policy,n,net,wins,fees,swap,pairs,delta,slip,low,measured,first,last in rows:
            def rounded(v):
                return round(v,5) if v is not None else None
            label="Demo" if book=="demo" else "Sổ "+book
            if pairs:
                against="sổ B đã quy đổi khối lượng" if book=="demo" else "sổ A"
                variant="thấp hơn" if delta<-.005 else "cao hơn" if delta>.005 else "xấp xỉ"
                comparison=(" "+format(abs(delta),".2f")+" USD") if abs(delta)>.005 else ""
                note=f"{label} {variant} {against}{comparison} trên {pairs} cặp đã đóng."
            else:
                note=f"{label} có {wins}/{n} lệnh dương sau chi phí."
            values.append(dict(book=book,strategy=policy,trades=n,wins=wins,net=rounded(net),fees=rounded(fees),
                  swap=rounded(swap),pairs=pairs,delta=rounded(delta),slip=rounded(slip),worst=rounded(low),
                  estimated=n-measured,first=first,last=last,note=note))
    return values
