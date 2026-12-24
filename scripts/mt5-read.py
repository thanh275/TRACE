"""Bounded read-only integration probe. Fails without fresh evidence. No account details printed."""
from pathlib import Path
import sys
import fcntl
import sqlite3
import time
import os
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"apps/mt5"))
from engine.market import Bridge, Market, compare_indicators, FrameError
from engine.safeio import directory, APP_HOME, canonical, EXCHANGE, plain


def sample_in_use(path,a):
    # Never request pages or send acknowledgements on behalf of a running engine.
    for suffix in ("","-wal","-shm","-journal"):
        p=plain(str(path)+suffix)
        if p.exists() and (not p.is_file() or p.stat().st_nlink!=1):
            raise FrameError("Tệp thị trường không hợp lệ.")
    with_db=sqlite3.connect(plain(path).as_uri()+"?mode=ro",uri=True,timeout=.4)
    try:
        with_db.execute("PRAGMA trusted_schema=OFF")
        with_db.execute("PRAGMA query_only=ON")
        with_db.execute("BEGIN")
        src=(a["source"],)
        stats={k:(n,g) for k,n,g in with_db.execute("SELECT series,n,gaps FROM coverage WHERE src=?",src)}
        conflicts=with_db.execute("SELECT count(*) FROM conflicts WHERE src=?",src).fetchone()[0]
        info=dict(bars=stats.get("bars",(0,0))[0],ticks=stats.get("ticks",(0,0))[0],
                  gaps=stats.get("bars",(0,0))[1],conflicts=conflicts)
        rows=with_db.execute("""SELECT t,o,h,l,c,vol,spread,rsi,ema,atr FROM bars WHERE src=?
                               ORDER BY t DESC LIMIT 800""",src).fetchall()[::-1]
        return info,rows
    finally:
        with_db.close()


def probe(home=APP_HOME,exchange=EXCHANGE,attempts=18):
    if not plain(exchange/"status.tsv").is_file():
        print("Chưa có tín hiệu TraceReader. MT5 → Navigator → Services → TraceReader → Add Service.")
        return 2
    bridge=Bridge(exchange)
    root=directory(home)
    path=root/"market.sqlite"
    fd=os.open(plain(root/"instance.lock"),os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
    store=None
    last=""
    try:
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            pass
        else:
            store=Market(path)
        for _ in range(attempts):
            if store:
                bridge.request()
            try:
                a=bridge.read_account()
                if not a["connected"]:
                    last="Khung tài khoản quá cũ."
                else:
                    if store:
                        store.sync(bridge,a)
                        info=store.info(a)
                        rows=store.slice(a,800)
                    else:
                        info,rows=sample_in_use(path,a)
                    comp=compare_indicators(rows,a["point"])
                    result=dict(source="Exness Demo USD",symbol=a["symbol"],mode=a["margin_mode"],
                        terminal=a["build"],bars=info["bars"],ticks=info["ticks"],gaps=info["gaps"],
                        conflicts=info["conflicts"],indicators=comp,fresh=a["fresh"])
                    last=canonical(result)
                    if info["bars"] and info["ticks"] and comp["state"]!="short":
                        print(last)
                        return 0 if comp["state"]=="ok" and info["conflicts"]==0 and a["fresh"] else 3
            except sqlite3.OperationalError:
                last="Chờ TRACE nhận dữ liệu từ MT5."
            except FileNotFoundError:
                last="Đang chờ MT5 ghi dữ liệu."
            except FrameError as e:
                last=str(e)
            if attempts>1:
                time.sleep(.55)
        print(last)
        return 2
    finally:
        if store:
            store.close()
        os.close(fd)


if __name__=="__main__":
    os.umask(0o077)
    sys.exit(probe())
