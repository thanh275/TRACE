"""Per-call usage without text, account IDs, or credentials. Reset moves a cursor only."""
from contextlib import closing
from datetime import datetime, timezone
import threading
import time
from .safeio import database

# https://api-docs.deepseek.com/quick_start/pricing/ checked 2026-12-22.
# Peak USD per million, expressed as integer nanodollars per token (hit, miss, output).
RATES={"deepseek-flash":(6,300,1200),"deepseek-v4-pro":(44,1320,3960)}
# Standard text prices. Only DeepSeek uses its time-of-day discount.
API_MODELS={"deepseek":tuple(RATES),"openai":("gpt-5.4-mini",),
            "claude":("claude-sonnet-4-6",),"gemini":("gemini-3.1-flash-lite",)}
RATES.update({"gpt-5.4-mini":(75,750,4500),"claude-sonnet-4-6":(300,3000,15000),
              "gemini-3.1-flash-lite":(25,250,1500)})
USD=10**9
REVISION="2026-12-24"


class Limit(ValueError):
    pass


class WatchLimit(Limit):
    pass


def peak(stamp):
    dt=datetime.fromtimestamp(stamp,timezone.utc)
    # Chinese holidays are not fetched. The UI labels the conservative estimate.
    return dt.weekday()<5 and (1<=dt.hour<4 or 6<=dt.hour<10)


def tokens(v):
    return type(v) is int and 0<=v<=100_000_000


def estimate(model,prompt,output,hit,stamp,maximum=False):
    if model not in RATES:
        raise ValueError("Chưa có biểu giá.")
    a,b,c=RATES[model]
    if hit is None:
        hit=0
    if not all(map(tokens,(prompt,output,hit))) or hit>prompt:
        raise ValueError("Chưa rõ số token.")
    value=hit*a+(prompt-hit)*b+output*c
    return value if model not in API_MODELS["deepseek"] or maximum or peak(stamp) else value//2


class Meter:
    def __init__(self,home):
        self.path=home/"usage.sqlite"
        self.lock=threading.Lock()
        self.cache=None
        with closing(database(self.path)) as db,db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS calls(id INTEGER PRIMARY KEY AUTOINCREMENT,t INTEGER,provider TEXT,
                  model TEXT,kind TEXT,nin INTEGER,nout INTEGER,hit INTEGER,amount INTEGER,
                  reserve INTEGER,status TEXT,revision TEXT);
            CREATE INDEX IF NOT EXISTS by_day ON calls(provider,t);
            CREATE TABLE IF NOT EXISTS display(id INTEGER PRIMARY KEY,after_id INTEGER,since INTEGER);
            """)
            db.execute("INSERT OR IGNORE INTO display VALUES(1,0,?)",(int(time.time()),))
            db.execute("UPDATE calls SET status='unknown' WHERE status='pending'")

    @staticmethod
    def _watch(db,provider,stamp):
        return db.execute("""SELECT coalesce(sum(t>?),0),coalesce(sum(CASE WHEN t>=?
             THEN CASE WHEN status='counted' THEN amount ELSE reserve END ELSE 0 END),0)
             FROM calls WHERE provider=? AND kind='watch' AND t>=?""",
             (stamp-3600,stamp//86400*86400,provider,min(stamp-3600,stamp//86400*86400))).fetchone()

    def watch(self,choice,stamp):
        with self.lock,closing(database(self.path)) as db:
            calls,usd=self._watch(db,choice["provider"],stamp)
            return dict(hour=calls,day_usd=usd/USD)

    def reserve(self,choice,kind,prompt_bytes,max_output,stamp,*,watch=None):
        """Reserve worst-case input and output ahead of dispatch, including parallel jobs."""
        provider=choice["provider"]
        model=choice["model"]
        held=estimate(model,prompt_bytes+2048,max_output,0,stamp,True) if provider in API_MODELS else 0
        with self.lock,closing(database(self.path)) as db,db:
            db.execute("BEGIN IMMEDIATE")
            if kind=="watch":
                calls,amount=self._watch(db,provider,stamp)
                if (not watch or watch.get("mode","off")=="off" or calls>=watch.get("calls",0) or
                        provider in API_MODELS and amount+held>round(watch.get("usd",0)*USD)):
                    raise WatchLimit("Hết hạn mức theo dõi vị thế. Vẫn giữ TP/SL.")
            if provider!="ollama":
                n,used=self.today(db,provider,stamp)
                # Never spend the remaining reserve on speculative plans.
                if kind in ("outlook","practice") and (n+2>choice["calls"] or
                        provider in API_MODELS and used+held>round(.75*choice["budget"]*USD)):
                    raise WatchLimit("Giữ ngân sách cho tín hiệu và vị thế.")
                if kind=="watch" and (n+2>choice["calls"] or provider in API_MODELS and
                                      used+held>round(.9*choice["budget"]*USD)):
                    raise WatchLimit("Giữ lại hạn mức cho phân tích chính.")
                if n>=choice["calls"]:
                    raise Limit("Đã hết số lượt AI trực tuyến trong ngày UTC. Xem lại hạn mức.")
                if provider in API_MODELS and used+held>round(choice["budget"]*USD):
                    raise Limit("Dự phòng lần gọi tiếp theo vượt ngân sách API hôm nay. Chưa gửi.")
            self.cache=None
            return db.execute("""INSERT INTO calls(t,provider,model,kind,reserve,status,revision)
                        VALUES(?,?,?,?,?,'pending',?)""",(stamp,provider,model,kind,held,REVISION)).lastrowid

    @staticmethod
    def today(db,provider,stamp):
        return db.execute("""SELECT count(*),coalesce(sum(CASE WHEN status='counted' THEN amount ELSE reserve END),0)
            FROM calls WHERE provider=? AND t>=? AND t<?""",(provider,stamp//86400*86400,(stamp//86400+1)*86400)).fetchone()

    def finish(self,ident,prompt=None,output=None,hit=None,*,unsent=False):
        with self.lock,closing(database(self.path)) as db,db:
            row=db.execute("SELECT provider,model,t FROM calls WHERE id=? AND status='pending'",(ident,)).fetchone()
            if not row:
                raise ValueError("Lượt đã kết thúc.")
            provider,model,stamp=row
            self.cache=None
            if unsent:
                db.execute("DELETE FROM calls WHERE id=?",(ident,))
                return False
            if not tokens(prompt) or not tokens(output) or (hit is not None and (not tokens(hit) or hit>prompt)):
                db.execute("UPDATE calls SET status='unknown' WHERE id=?",(ident,))
                return False
            amount=estimate(model,prompt,output,hit,stamp) if provider in API_MODELS else 0
            db.execute("UPDATE calls SET status='counted',nin=?,nout=?,hit=?,amount=? WHERE id=?",
                       (prompt,output,hit,amount,ident))
            return True

    def reset(self):
        with self.lock,closing(database(self.path)) as db,db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM calls WHERE status='pending'").fetchone():
                raise Limit("Chờ lần gọi đang chạy kết thúc rồi đặt lại.")
            db.execute("UPDATE display SET after_id=(SELECT coalesce(max(id),0) FROM calls),since=? WHERE id=1",
                       (int(time.time()),))
            self.cache=None

    def view(self,stamp):
        # No writer outside this application. Aggregate once per change and UTC date.
        with self.lock:
            if self.cache and self.cache["day"]==stamp//86400:
                return self.cache
            with closing(database(self.path)) as db:
                cursor,since=db.execute("SELECT after_id,since FROM display WHERE id=1").fetchone()
                today={}
                for name in ("chatgpt",*API_MODELS):
                    n,held=self.today(db,name,stamp)
                    today[name]=dict(calls=n,reserved=held/USD)
                stats=[]
                for p,m,n,i,o,h,v,u,w,r in db.execute("""SELECT provider,model,count(*),sum(nin),sum(nout),
                         sum(hit),sum(amount),sum(status='unknown'),sum(status='pending'),
                         sum(provider='deepseek' AND status='counted' AND hit IS NULL)
                         FROM calls WHERE id>? GROUP BY provider,model ORDER BY max(id) DESC""",(cursor,)):
                    stats.append(dict(provider=p,model=m,calls=n,input=i or 0,output=o or 0,hit=h or 0,
                                amount=(v or 0)/USD,unknown=u,pending=w,uncached_estimate=r))
                jobs=[dict(provider=p,kind=k,calls=n,counted=c,tokens=t or 0,cost=(v or 0)/USD,
                           unknown=u,pending=w,reserved=(r or 0)/USD)
                      for p,k,n,c,t,v,u,w,r in db.execute("""SELECT provider,kind,count(*),sum(status='counted'),
                       sum(nin+nout),sum(amount),sum(status='unknown'),sum(status='pending'),
                       sum(CASE WHEN status!='counted' THEN reserve ELSE 0 END)
                       FROM calls WHERE id>? GROUP BY provider,kind ORDER BY max(id) DESC""",(cursor,))]
                self.cache=dict(by_job=jobs,day=stamp//86400,since=since,by_model=stats,today=today,revision=REVISION,
                          tokens=sum(x["input"]+x["output"] for x in stats),cost=round(sum(x["amount"] for x in stats),9),
                          unknown=sum(x["unknown"] for x in stats),pending=sum(x["pending"] for x in stats))
                return self.cache
