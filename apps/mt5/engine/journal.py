"""Audit records, evidence objects and conversation memory live in separate stores."""
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import time
import unicodedata
import uuid
import zlib
from . import frames, contextpack
from .meter import API_MODELS
from .safeio import plain, read_bytes, atomic, database, directory, digest, canonical

QUOTA=10**12
RESERVE=512*1024**2


class Damaged(ValueError):
    pass


def now():
    return int(time.time())


def fresh_id():
    return uuid.uuid4().hex


def normalize(s):
    return "".join(c for c in unicodedata.normalize("NFD",s.casefold()) if not unicodedata.combining(c)).replace("đ","d")


@dataclass(frozen=True)
class PreparedSample:
    ref: str
    ticks: str
    signature: tuple
    size: int


class Archive:
    def __init__(self,home,quota=QUOTA):
        self.home=directory(home)
        self.objects=directory(self.home/"objects")
        self.scratch=directory(self.home/"scratch")
        self.quota=quota
        self._usage=0
        self._clock=0.
        self._pool=self._scan=None
        self._baseline=0
        self._rescan=False
        self._unverified=False
        self._samples={}
        self._checking={}
        self._rejected={}

    def prepare(self,report,extra):
        """Worker-only path: compress and validate inputs before returning to the control loop."""
        payload=extra.pop("_quotes",None)
        sample=extra.pop("_sample")
        storage=Archive(self.home,self.quota)
        ticks=storage.store(payload) if payload else None
        ref=storage.store(sample)
        quote_info=report.get("quotes",{})
        if (ticks!=quote_info.get("ref") or ref!=report["data"] or
            not storage.verified_sample(ref,report["split"],report["policy"]["dataset"],quote_info,report=report)):
            raise Damaged("Bằng chứng mới không khớp dữ liệu phát lại.")
        from . import quotes
        size=sum(storage.path(k).stat().st_size for k in (ref,ticks,*quotes.block_keys(quote_info)) if k)
        extra["_prepared"]=PreparedSample(ref,ticks,storage._samples[ref],size)

    def verified_sample(self,ref,split,training,quote_info=None,prepared=None,*,report=None,defer=False):
        """Reuse the result only while the immutable object is unchanged on disk."""
        path=self.path(ref)
        st=path.stat()
        signature=(st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns,digest(split),training)
        qualified=bool(report and report.get("eligible_history"))
        if report is not None:
            # Never reuse a prepared or cached check for a different outcome on the same candles.
            if quote_info!=report.get("quotes") or ref!=report["data"] or report["split"]!=split:
                return False
            signature+=(digest(report),)
        if st.st_nlink!=1 or not path.is_file():
            return False
        from . import quotes
        quote_ref=(quote_info or {}).get("ref")
        try:
            for block in quotes.block_keys(quote_info or {}):
                p=self.path(block)
                q=p.stat()
                if not p.is_file() or q.st_nlink!=1:
                    return False
                signature+=(q.st_ino,q.st_size,q.st_mtime_ns,q.st_ctime_ns)
        except (OSError,ValueError,TypeError):
            return False
        if quote_ref:
            p=self.path(quote_ref)
            q=p.stat()
            if not p.is_file() or q.st_nlink!=1:
                return False
            signature+=(q.st_ino,q.st_size,q.st_mtime_ns,q.st_ctime_ns,digest(quote_info))
        if isinstance(prepared,PreparedSample):
            if (ref,quote_ref,signature)!=(prepared.ref,prepared.ticks,prepared.signature):
                return False
            if len(self._samples)>256:
                self._samples.clear()
            self._samples[ref]=signature
            self._usage+=prepared.size
            return True
        if self._samples.get(ref)==signature:
            return True
        if self._pool is not None and ((defer and qualified) or (quote_ref and quote_info.get("count",0)>20000)):
            # Re-open large sealed inputs off the control loop. Never admit a pending result.
            if self._rejected.get(ref)!=signature and ref not in self._checking and len(self._checking)<64:
                self._checking[ref]=(signature,self._pool.submit(self._cold_check,ref,signature,
                                                   split,training,quote_info,report))
            return False
        rows=self.load(ref)
        if not isinstance(rows,list) or len(rows)!=split["n"]:
            return False
        from .learning import split_rows
        train,val,test=split_rows(rows)
        if training!=digest(train) or [v[0] for v in (train[0],train[-1],val[0],val[-1],test[0],test[-1])]!=[
           split[k] for k in ("start","train_end","validation_start","validation_end","test_start","end")]:
            return False
        if report is not None:
            from . import hypothesis
            if not hypothesis.reproduce(report,test):
                return False
        tick_map={}
        if quote_ref:
            try:
                tick_map=quotes.reopen(self,quote_info,val,test)
            except (ValueError,TypeError,IndexError,KeyError,OverflowError):
                return False
        if qualified:
            from . import replay
            if not replay.reproduce(report,rows,tick_map):
                return False
        if len(self._samples)>256:
            self._samples.clear()
        self._samples[ref]=signature
        return True

    def _cold_check(self,ref,signature,split,training,quotes,report):
        other=Archive(self.home,self.quota)
        return (other.verified_sample(ref,split,training,quotes,report=report) and
                other._samples.get(ref)==signature)

    @property
    def checking(self):
        return bool(self._checking)

    def refresh_checks(self):
        """Adopt worker results on the owning thread. Re-stat the files on each actual use."""
        changed=False
        for ref,(signature,future) in list(self._checking.items()):
            if not future.done():
                continue
            del self._checking[ref]
            changed=True
            try:
                healthy=future.result()
            except (OSError,TypeError,ValueError,KeyError,RuntimeError,OverflowError):
                healthy=False
            cache=self._samples if healthy else self._rejected
            if len(cache)>256:
                cache.clear()
            cache[ref]=signature
        return changed

    def scan_with(self,pool):
        # A cold start needs one complete count. Subsequent scans run off the control thread.
        self.usage()
        self._pool=pool

    def measure_tree(self):
        """Only immutable objects, snapshots and scratch. Never follow symlinks or open files."""
        def error(exc):
            if not isinstance(exc,FileNotFoundError):
                raise exc
        total=0
        for root,_,files in os.walk(self.home,onerror=error,followlinks=False):
            if root==str(self.home):
                continue
            for f in files:
                try:
                    total+=os.lstat(os.path.join(root,f)).st_size
                except FileNotFoundError:
                    continue
        return total

    def _top_size(self):
        # The growing SQLite databases and their WALs must not wait for a full traversal.
        size=0
        with os.scandir(self.home) as entries:
            for entry in entries:
                try:
                    if not entry.is_dir(follow_symlinks=False):
                        size+=entry.stat(follow_symlinks=False).st_size
                except FileNotFoundError:
                    continue
        return size

    def usage(self,force=False):
        t=time.monotonic()
        if self._scan is not None and self._scan.done():
            future,self._scan=self._scan,None
            try:
                # Count additions since the walk started conservatively until the next walk.
                self._usage=future.result()+max(0,self._usage-self._baseline)
                self._clock=t
                self._unverified=False
            except (OSError,RuntimeError):
                self._unverified=True
        if self._scan is None and (force or self._rescan or not self._clock or t-self._clock>30):
            self._rescan=False
            if self._pool is None or force:
                self._usage=self.measure_tree()
                self._clock=time.monotonic()
                self._unverified=False
            else:
                self._baseline=self._usage
                self._scan=self._pool.submit(self.measure_tree)
        try:
            return self._usage+self._top_size()
        except OSError:
            self._unverified=True
            return self.quota

    def check(self,amount=0):
        total=self.usage()
        if self._unverified or time.monotonic()-self._clock>90:
            raise OSError("Chưa kiểm kê được kho dữ liệu. Đã dừng ghi nghiên cứu.")
        if total+amount+RESERVE>=self.quota or shutil.disk_usage(self.home).free<=RESERVE+amount:
            self.sweep()
            if self._pool is not None or self.usage(True)+amount+RESERVE>=self.quota or shutil.disk_usage(self.home).free<=RESERVE+amount:
                raise OSError("Tạm dừng ghi nghiên cứu để bảo toàn sổ và khóa.")

    def path(self,key):
        if not re.fullmatch("[a-f0-9]{64}",key):
            raise ValueError("Mã bằng chứng không hợp lệ.")
        return plain(self.objects/key[:2]/(key+".z"))

    def store(self,record):
        raw=canonical(record).encode()
        if len(raw)>32*1024**2:
            raise ValueError("Mẫu quá lớn.")
        key=digest(raw)
        path=self.path(key)
        self.check()
        if not path.exists():
            directory(path.parent)
            compressed=zlib.compress(raw,6)
            self.check(len(compressed))
            atomic(path,compressed)
            self._usage+=len(compressed)
        if self.load(key)!=json.loads(raw):
            raise Damaged("Bản lưu không trùng dữ liệu.")
        return key

    def load(self,key):
        data=read_bytes(self.path(key),33*1024**2)
        decoder=zlib.decompressobj()
        try:
            raw=decoder.decompress(data,32*1024**2+1)
        except zlib.error as exc:
            raise Damaged("Không giải nén được bằng chứng.") from exc
        if not decoder.eof or decoder.unused_data or digest(raw)!=key:
            raise Damaged("Không xác minh được bản lưu.")
        return json.loads(raw)

    def sweep(self,max_age=86400):
        for p in self.scratch.glob("*.part"):
            if not p.is_symlink() and p.is_file() and p.stat().st_nlink==1 and p.stat().st_mtime<time.time()-max_age:
                p.unlink()
        self._rescan=True


class Memory:
    """Account-scoped, local, revocable conversation and owner notes. Never execution state."""
    COLUMNS="id,t,role,body,pinned,kind,share,minutes,modified"
    def __init__(self,home,scope=""):
        self.scope=scope
        self.db=database(directory(home)/"conversation.sqlite")
        self.db.execute("PRAGMA secure_delete=ON")
        self.db.execute("CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY AUTOINCREMENT,t INTEGER,role TEXT,body TEXT,search TEXT)")
        existing={c[1] for c in self.db.execute("PRAGMA table_info(messages)")}
        self.cache={}
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            for col,spec in (("scope","TEXT NOT NULL DEFAULT ''"),("pinned","INTEGER NOT NULL DEFAULT 0"),
                             ("kind","TEXT NOT NULL DEFAULT 'conversation'"),("share","TEXT NOT NULL DEFAULT ''"),
                             ("minutes","INTEGER NOT NULL DEFAULT 0"),("modified","INTEGER NOT NULL DEFAULT 0")):
                if col not in existing:
                    self.db.execute("ALTER TABLE messages ADD COLUMN "+col+" "+spec)
            self.db.execute("""CREATE TABLE IF NOT EXISTS chat_blocks(
                scope TEXT,minutes INTEGER,first_id INTEGER,last_id INTEGER,summary TEXT,
                PRIMARY KEY(scope,minutes,last_id)) WITHOUT ROWID""")
            self.db.execute("CREATE INDEX IF NOT EXISTS conversation_scope ON messages(scope,pinned,id)")
            self.db.execute("""CREATE TABLE IF NOT EXISTS terms(word TEXT,id INTEGER REFERENCES messages(id)
                            ON DELETE CASCADE,PRIMARY KEY(word,id)) WITHOUT ROWID""")
            self.db.execute("CREATE INDEX IF NOT EXISTS terms_forget ON terms(id)")
            if "scope" not in existing:
                self.db.execute("UPDATE messages SET scope=?,modified=t",(scope,))
                for i,text in self.db.execute("SELECT id,body FROM messages"):
                    self._index(i,text)

        self._load_session()

    def _load_session(self):
        self.closed=self.db.execute("SELECT coalesce(max(last_id),0) FROM chat_blocks WHERE scope=?",(self.scope,)).fetchone()[0]
        row=self.db.execute("SELECT t FROM messages WHERE scope=? AND role!='note' AND id>? ORDER BY id DESC LIMIT 1",
                            (self.scope,self.closed)).fetchone()
        self.active_at=row[0] if row else None
        self.cache.clear()

    def blocks(self,minutes):
        return self.db.execute("SELECT count(*) FROM chat_blocks WHERE scope=? AND minutes IN (0,?) AND summary!=''",
                               (self.scope,minutes)).fetchone()[0]

    def _digest(self,minutes,start,end):
        # Bounded reads even on upgrade after months of use.
        args=(self.scope,minutes,start,end)
        q="SELECT role,body FROM messages WHERE scope=? AND minutes=? AND id BETWEEN ? AND ? AND role!='note'"
        rows=self.db.execute(q+" ORDER BY id DESC LIMIT 12",args).fetchall()[::-1]
        if len(rows)==12:
            rows=self.db.execute(q+" ORDER BY id LIMIT 1",args).fetchall()+rows
        summary=contextpack.summarize(rows)
        self.db.execute("INSERT OR REPLACE INTO chat_blocks VALUES(?,?,?,?,?)",(*args,summary))

    def _revise(self,i):
        rows=self.db.execute("SELECT minutes,first_id,last_id FROM chat_blocks WHERE scope=? AND ? BETWEEN first_id AND last_id",
                             (self.scope,i)).fetchall()
        for row in rows:
            self._digest(*row)

    def rest(self,stamp):
        if self.active_at is None or stamp-self.active_at<300:
            return False
        with self.db:
            chunks=self.db.execute("""SELECT minutes,min(id),max(id) FROM messages
               WHERE scope=? AND id>? AND role!='note' GROUP BY minutes""",(self.scope,self.closed)).fetchall()
            for chunk in chunks:
                self._digest(*chunk)
        self._load_session()
        self.db.execute("PRAGMA shrink_memory")
        return True

    def bind(self,scope):
        if scope!=self.scope:
            self.cache.clear()
            if not self.scope and scope:
                with self.db:
                    self.db.execute("UPDATE messages SET scope=?,share='' WHERE scope=''",(scope,))
            self.scope=scope
            self._load_session()

    def _index(self,i,text):
        self.db.execute("DELETE FROM terms WHERE id=?",(i,))
        self.db.executemany("INSERT INTO terms VALUES(?,?)",((w,i) for w in sorted(contextpack.words(text))[:500]))
        self.cache.clear()

    def add(self,role,text,kind="conversation",minutes=0):
        from .chat import sensitive
        if (not isinstance(text,str) or role not in ("owner","ai","note") or not 0<len(text.strip())<=6000
                or kind not in ("conversation","preference","lesson") or (role=="note")!=(kind!="conversation")
                or type(minutes) is not int or minutes not in (0,)+frames.MINUTES or sensitive(text)):
            raise ValueError("Bỏ thông tin nhạy cảm và kiểm tra nội dung cần ghi nhớ.")
        text=text.strip()
        stamp=now()
        with self.db:
            i=self.db.execute("""INSERT INTO messages(t,role,body,search,scope,kind,pinned,minutes,modified)
                VALUES(?,?,?,?,?,?,?,?,?)""",(stamp,role,text,normalize(text),self.scope,kind,int(role=="note"),minutes,stamp)).lastrowid
            self._index(i,text)
        if role!="note":
            self.active_at=stamp
        return i

    @staticmethod
    def _rows(rows):
        return [dict(id=i,t=t,role=r,text=s,pinned=bool(pin),kind=kind,share=share,minutes=m,modified=modified)
                for i,t,r,s,pin,kind,share,m,modified in rows]

    def get(self,i):
        rows=self._rows(self.db.execute("SELECT "+self.COLUMNS+" FROM messages WHERE id=? AND scope=?",(int(i),self.scope)))
        if not rows:
            raise ValueError("Không tìm thấy mục trong tài khoản đang xem.")
        return rows[0]

    def find(self,term="",count=60,view="all",*,active=False):
        clause={"all":"","chat":" AND role!='note'","pinned":" AND pinned=1","notes":" AND role='note'"}[view]
        if active:
            clause+=" AND (role='note' OR id>"+str(int(self.closed))+")"
        query="SELECT "+self.COLUMNS+" FROM messages WHERE scope=? AND instr(search,?)>0"+clause+" ORDER BY id DESC LIMIT ?"
        return self._rows(self.db.execute(query,(self.scope,normalize(term),min(count,300))))[::-1]

    def pack(self,query="",provider="ollama",minutes=0,exclude=0,cutoff=None,notes_only=False):
        # Queries for cloud providers can only read owner-authored notes individually
        # approved for that provider. Ordinary messages never enter a remote pack.
        if provider not in ("ollama","chatgpt",*API_MODELS):
            raise ValueError("Dịch vụ không hợp lệ.")
        args=[self.scope,exclude,minutes,cutoff if cutoff is not None else 2**62]
        base="scope=? AND id!=? AND minutes IN (0,?) AND modified<=?"
        if provider!="ollama":
            base+=" AND pinned=1 AND role='note' AND share=?"
            args.append(provider)
        if notes_only:
            base+=" AND role='note' AND pinned=1"
        recall=provider=="ollama" and not notes_only and cutoff is None and contextpack.recall_requested(query)
        if not recall and self.closed:
            base+=" AND (role='note' OR id>?)"
            args.append(self.closed)
        key=(query,provider,minutes,exclude,cutoff,notes_only)
        if key in self.cache:
            return self.cache[key]
        def select(condition,extra=()):
            return self._rows(self.db.execute("SELECT "+self.COLUMNS+" FROM messages WHERE "+base+" "+condition,(*args,*extra)))
        pinned=select("AND pinned=1 ORDER BY modified DESC,id DESC LIMIT 18")
        recent=select("AND pinned=0 ORDER BY id DESC LIMIT 5")
        terms=sorted(contextpack.words(query),key=lambda word:(-len(word),word))[:12]
        similar=[]
        if terms:
            marks=",".join(["?"]*len(terms))
            similar=select("AND id IN (SELECT id FROM terms WHERE word IN ("+marks+") GROUP BY id) "
                    "ORDER BY (SELECT count(*) FROM terms WHERE id=messages.id AND word IN ("+marks+")) DESC,id DESC LIMIT 16",
                    (*terms,*terms))
            pinned.sort(key=lambda row:-len(contextpack.words(row["text"])&set(terms)))
        older=select("AND pinned=0 ORDER BY id DESC LIMIT 16 OFFSET 5")
        total,size=self.db.execute("SELECT count(*),coalesce(sum(length(CAST(body AS BLOB))),0) FROM messages WHERE "+base,args).fetchone()
        pack=contextpack.compose(provider,query,pinned,recent,similar,older,total,size)
        if recall:
            # Include an extractive anchor plus relevant original messages.
            row=self.db.execute("""SELECT summary FROM chat_blocks WHERE scope=? AND minutes IN (0,?)
                      AND summary!='' ORDER BY last_id DESC LIMIT 1""",(self.scope,minutes)).fetchone()
            if row:
                brief="Bản tóm tắt cũ, chỉ để tham khảo · "+row[0]
                text=pack.text
                room=min(2450-len(text)-1,4900-len(text.encode())-1)
                if room>100:
                    text=brief.encode()[:room].decode("utf-8","ignore")+"\n"+text
                pack=contextpack.Pack(provider,text,dict(pack.stats,after=contextpack.approx(text),chars=len(text)))
        pack.stats["recall"]=recall
        # Cache only the current preview. Never retain request text or recalled history.
        if not query and not notes_only and not exclude and self.active_at is not None:
            self.cache.clear()
            self.cache[key]=pack
        return pack

    def brief(self):
        return self.pack().text

    def pin(self,i,on):
        if type(on) is not bool:
            raise ValueError("Chế độ ghim không hợp lệ.")
        self.get(i)
        with self.db:
            self.db.execute("UPDATE messages SET pinned=?,share='',modified=? WHERE scope=? AND id=?",(int(on),now(),self.scope,i))
        self.cache.clear()

    def share(self,i,provider,signature):
        item=self.get(i)
        if (not item["pinned"] or item["role"]!="note" or digest(item)!=signature
                or provider not in ("","chatgpt",*API_MODELS)):
            raise ValueError("Ghi chú thay đổi. Cần kiểm tra và xác nhận lại.")
        with self.db:
            self.db.execute("UPDATE messages SET share=?,modified=? WHERE scope=? AND id=?",(provider,now(),self.scope,i))
        self.cache.clear()

    def edit(self,i,text):
        from .chat import sensitive
        if not isinstance(text,str) or not 0<len(text.strip())<=6000 or sensitive(text):
            raise ValueError("Tin nhắn không hợp lệ.")
        with self.db:
            if not self.db.execute("UPDATE messages SET body=?,search=?,share='',modified=? WHERE id=? AND scope=?",
                                   (text.strip(),normalize(text),now(),int(i),self.scope)).rowcount:
                raise ValueError("Không tìm thấy tin nhắn.")
            self._index(int(i),text)
            self._revise(int(i))
        self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    def forget(self,i):
        with self.db:
            self.db.execute("DELETE FROM messages WHERE id=? AND scope=?",(int(i),self.scope))
            self._revise(int(i))
        self._load_session()
        self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    def close(self):
        self.db.close()


class Journal:
    def __init__(self,home):
        self.home=directory(home)
        self.archive=Archive(self.home)
        self.path=self.home/"journal.sqlite"
        self.fence=self.home/"safety.json"
        self.db=database(self.path)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS equity(src TEXT,minute INTEGER,peak REAL,trough REAL,last REAL,decline REAL,
              PRIMARY KEY(src,minute)) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY,v TEXT);
        CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY,t INTEGER,kind TEXT,title TEXT,body TEXT,ref TEXT);
        CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY,t INTEGER,owner INTEGER,title TEXT,
              state TEXT,reason TEXT,progress INTEGER,updated INTEGER);
        CREATE TABLE IF NOT EXISTS windows(src TEXT,start INTEGER,end INTEGER,receipt TEXT,UNIQUE(src,receipt));
        CREATE TABLE IF NOT EXISTS proposals(id TEXT PRIMARY KEY,src TEXT,t INTEGER,kind TEXT,ref TEXT,
            signature TEXT,state TEXT,decided INTEGER,UNIQUE(src,kind,signature));
        CREATE TABLE IF NOT EXISTS ideas(ref TEXT PRIMARY KEY,src TEXT,task INTEGER,t INTEGER,boundary INTEGER,
              formula TEXT,score REAL,valid INTEGER);
        CREATE INDEX IF NOT EXISTS idea_time ON ideas(src,t);
        CREATE TABLE IF NOT EXISTS trial_inputs(trial TEXT PRIMARY KEY,ref TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS trial_ticks(trial TEXT PRIMARY KEY,ref TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS tick_blocks(trial TEXT,ref TEXT NOT NULL,PRIMARY KEY(trial,ref));
        CREATE TABLE IF NOT EXISTS training_inputs(trial TEXT,ref TEXT NOT NULL,PRIMARY KEY(trial,ref)) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS recovery_inputs(proof TEXT PRIMARY KEY,ref TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS trials(id TEXT PRIMARY KEY,src TEXT,t INTEGER,task INTEGER,policy TEXT,
              state TEXT,manifest TEXT,blob TEXT);
        CREATE TABLE IF NOT EXISTS signals(id TEXT PRIMARY KEY,src TEXT,t INTEGER,policy TEXT,book TEXT,
              status TEXT,payload TEXT);
        CREATE INDEX IF NOT EXISTS practice_signals ON signals(src,t) WHERE book='practice';
        CREATE TABLE IF NOT EXISTS fills(src TEXT,deal TEXT,request TEXT,t INTEGER,payload TEXT,PRIMARY KEY(src,deal));
        CREATE TABLE IF NOT EXISTS articles(id TEXT PRIMARY KEY,t INTEGER,published INTEGER,
              publisher TEXT,title TEXT,ref TEXT,url TEXT);
        CREATE INDEX IF NOT EXISTS trial_lookup ON trials(src,state,t);
        CREATE INDEX IF NOT EXISTS fill_time ON fills(src,t);
        CREATE INDEX IF NOT EXISTS event_time ON events(t);
        CREATE INDEX IF NOT EXISTS article_known ON articles(t,publisher);
        CREATE INDEX IF NOT EXISTS article_url ON articles(url,t);
        CREATE TABLE IF NOT EXISTS method_sources(
             src TEXT,ref TEXT,version TEXT,minutes INTEGER,t INTEGER,publisher TEXT,tier TEXT,known INTEGER,stage TEXT,
             PRIMARY KEY(src,ref,version)) WITHOUT ROWID;
        CREATE INDEX IF NOT EXISTS method_refs ON method_sources(src,t DESC);
        CREATE INDEX IF NOT EXISTS signal_time ON signals(src,t);
        CREATE INDEX IF NOT EXISTS signal_book ON signals(src,book,status,policy,t);
        CREATE INDEX IF NOT EXISTS signal_policy ON signals(src,policy,t);
        CREATE INDEX IF NOT EXISTS task_state ON tasks(state,owner);
        CREATE INDEX IF NOT EXISTS trial_time ON trials(src,t);
        """)
        # Keep schema changes and their frame backfill in the same transaction.
        # The last viewed period is only a fallback for tasks with no evidence.
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if "src" not in {c[1] for c in self.db.execute("PRAGMA table_info(events)")}:
                self.db.execute("ALTER TABLE events ADD COLUMN src TEXT")
            if "src" not in {c[1] for c in self.db.execute("PRAGMA table_info(tasks)")}:
                self.db.execute("ALTER TABLE tasks ADD COLUMN src TEXT NOT NULL DEFAULT ''")
            for table in ("tasks","ideas","trials"):
                if "minutes" not in {c[1] for c in self.db.execute("PRAGMA table_info("+table+")")}:
                    self.db.execute("ALTER TABLE "+table+" ADD COLUMN minutes INTEGER NOT NULL DEFAULT 1")
                    if table=="tasks":
                        for (src,) in self.db.execute("SELECT DISTINCT src FROM tasks").fetchall():
                            period=self.get("profile:"+src,{}).get("minutes",1)
                            if period in frames.MINUTES:
                                self.db.execute("UPDATE tasks SET minutes=? WHERE src=?",(period,src))
                    else:
                        # Older versions kept the frame inside immutable evidence only.
                        for ref,src,task in self.db.execute("SELECT "+("id" if table=="trials" else "ref")+",src,task FROM "+table).fetchall():
                            try:
                                data=self.archive.load(ref)
                                snap=data["report"]["policy"] if table=="trials" else data["exploration"]["costs"]
                                period=frames.span(snap)//60
                            except (OSError,KeyError,TypeError,ValueError):
                                continue
                            if period in frames.MINUTES:
                                self.db.execute("UPDATE "+table+" SET minutes=? WHERE "+("id" if table=="trials" else "ref")+"=?",(period,ref))
                                self.db.execute("UPDATE tasks SET minutes=? WHERE src=? AND id=?",(period,src,task))
                self.db.execute("CREATE INDEX IF NOT EXISTS "+table+"_frame ON "+table+"(src,minutes,t)")
            self.db.execute("CREATE INDEX IF NOT EXISTS task_account ON tasks(src,state,owner,t)")
            self.db.execute("CREATE INDEX IF NOT EXISTS task_trial ON trials(src,task,t)")
            self.db.execute("CREATE INDEX IF NOT EXISTS event_account ON events(src,kind,id)")
            if "local_fraction" not in {c[1] for c in self.db.execute("PRAGMA table_info(equity)")}:
                self.db.execute("ALTER TABLE equity ADD COLUMN local_fraction REAL")
        from . import ledger, evolution
        ledger.install(self)
        evolution.install(self)
        with self.db:
            self.db.execute("UPDATE tasks SET state='queued', reason='Tiếp tục sau khi mở lại' WHERE state='running'")

    def get(self,key,default=None):
        row=self.db.execute("SELECT v FROM kv WHERE k=?",(key,)).fetchone()
        return default if not row else json.loads(row[0])

    def put(self,key,value):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO kv VALUES(?,?)",(key,canonical(value)))

    def control(self):
        try:
            db=self.get("safety")
            if db is None and not self.fence.exists():
                if self.db.execute("SELECT 1 FROM events WHERE kind='session' LIMIT 1").fetchone():
                    raise Damaged("Thiếu khóa của phiên cũ.")
                return None
            p=json.loads(read_bytes(self.fence,512000))
            if db!=p or digest([p["seq"],p["data"]])!=p["hash"]:
                raise Damaged("Trạng thái bảo vệ không trùng khớp.")
            return p["data"]
        except (OSError,KeyError,TypeError,ValueError) as e:
            raise Damaged("Không xác minh được khóa, giữ chặn mở mới.") from e

    def save_control(self,value):
        old=self.control()
        if old==value:
            return
        seq=self.get("safety",{}).get("seq",0)+1
        obj={"seq":seq,"data":value,"hash":digest([seq,value])}
        # A crash between the two commits is a mismatch, never an automatic unlock.
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO kv VALUES('safety',?)",(canonical(obj),))
            atomic(self.fence,canonical(obj))
        if self.control()!=value:
            raise Damaged("Không thể xác minh khóa sau ghi.")

    def reader_status(self,connected,t,reason="",switch=False):
        """Read-only visibility loss. Never clears or modifies a trading lock."""
        src=self.get("last_src")
        if not src:
            return False
        key="reader_gap:"+src
        previous=self.get(key)
        if not previous and (connected or switch):
            return False
        if previous and not (connected or switch):
            return False
        if previous:
            entry=dict(previous,end=t,seconds=max(t-previous["start"],0),switched=switch)
            kind="market" if switch else "recovery"
            title="Đã chuyển nguồn khi gián đoạn." if switch else "Đã nhận lại dữ liệu MT5."
            detail=("Không xác nhận được lúc nguồn cũ nối lại." if switch else
                    "Khoảng gián đoạn quan sát được là "+str(entry["seconds"])+" giây.")
        else:
            entry=dict(start=t,reason=reason)
            kind,title,detail="warning","Gián đoạn đọc MT5.",reason
        with self.db:
            if previous:
                self.db.execute("DELETE FROM kv WHERE k=?",(key,))
                key="last_"+key
            self.db.execute("INSERT OR REPLACE INTO kv VALUES(?,?)",(key,canonical(entry)))
            self.db.execute("INSERT INTO events(t,kind,title,body,src) VALUES(?,?,?,?,?)",
                            (t,kind,title,canonical(dict(entry,result=detail)),src))
        return True

    def event(self,kind,title,details=None,ref=None):
        with self.db:
            return self.db.execute("INSERT INTO events(t,kind,title,body,ref,src) VALUES(?,?,?,?,?,?)",
                    (now(),kind,title,canonical(details or {}),ref,self.get("last_src") or None)).lastrowid

    def events(self,limit=35,start=0,until=2**62,offset=0,category="all"):
        # Apply the filter before pagination so sparse alerts are reachable.
        where={"all":"","study":" AND kind IN ('task','research','paper','idea','source','failure')",
               "risk":" AND kind IN ('warning','danger','storage','recovery','approval','failure')"}[category]
        return [dict(id=i,t=t,kind=k,title=title,body=json.loads(body),ref=ref) for i,t,k,title,body,ref in
            self.db.execute("""SELECT id,t,kind,title,body,ref FROM events WHERE t>=? AND t<? AND (src IS NULL OR src=?)"""
              +where+" ORDER BY id DESC LIMIT ? OFFSET ?",(start,until,self.get("last_src",""),limit,offset))]

    def task_ref(self,ident):
        row=self.db.execute("SELECT id FROM trials WHERE src=? AND task=? ORDER BY t DESC,rowid DESC LIMIT 1",
                            (self.get("last_src",""),ident)).fetchone()
        return row[0] if row else self.get("seed:"+str(ident)) or self.get("attempt:"+str(ident))

    def reserve(self,src,start,end,receipt):
        if not start<end:
            raise ValueError("Khoảng kiểm tra không hợp lệ.")
        with self.db:
            return self.db.execute("""INSERT OR IGNORE INTO windows SELECT ?,?,?,? WHERE NOT EXISTS
                  (SELECT 1 FROM windows WHERE src=? AND start<=? AND end>=?)""",
                  (src,start,end,receipt,src,end,start)).rowcount==1

    def task(self,title,owner=True,minutes=1):
        frames.series_key("",minutes)
        if not 1<=len(title.strip())<=1500:
            raise ValueError("Cần một chủ đề cụ thể.")
        with self.db:
            return self.db.execute("INSERT INTO tasks(t,owner,title,state,reason,progress,updated,src,minutes) VALUES(?,?,?,'queued','',0,?,?,?)",
                (now(),int(owner),title.strip(),now(),self.get("last_src",""),minutes)).lastrowid

    def progress(self,i,state,reason,pct=None):
        if state not in ("queued","paused","waiting","running","done","review","cancelled") or (pct is not None and not 0<=pct<=100):
            raise ValueError("Trạng thái nghiên cứu không hợp lệ.")
        with self.db:
            if not self.db.execute("UPDATE tasks SET state=?,reason=?,progress=coalesce(?,progress),updated=? WHERE id=? AND src IN ('',?)",
                        (state,reason,pct,now(),int(i),self.get("last_src",""))).rowcount:
                raise ValueError("Nhiệm vụ không tồn tại.")

    def tasks(self,mode="",limit=35,offset=0):
        query="SELECT id,t,owner,title,state,reason,progress,updated,minutes FROM tasks WHERE src IN ('',?)"
        if mode=="next":
            query+=" AND state='queued' ORDER BY owner DESC,t,id"
        elif mode=="active":
            query+=" AND state='running' ORDER BY updated DESC,id DESC"
        else:
            query+=" ORDER BY (state='running') DESC,state IN ('queued','waiting') DESC,owner DESC,updated DESC,id DESC"
        keys=("id","t","owner","title","state","reason","progress","updated","minutes")
        return [dict(zip(keys,row)) for row in self.db.execute(query+" LIMIT ? OFFSET ?",(self.get("last_src",""),limit,offset))]

    def next_task(self):
        items=self.tasks("next",1)
        return items[0] if items else None

    def pin_training(self,key,extra):
        x=extra.get("exploration") or {}
        if x.get("preview"):
            ref=x["preview"]["sample"]
            if ref!=x["data"] or not self.archive.path(ref).is_file():
                raise Damaged("Thiếu mẫu học cho quan sát trên sổ ảo.")
            self.db.execute("INSERT OR IGNORE INTO training_inputs VALUES(?,?)",(key,ref))
        for fold in (extra.get("history") or {}).get("weeks",[]):
            ref=fold["ref"]
            if not self.archive.path(ref).is_file():
                raise Damaged("Chưa lưu được dữ liệu học theo tuần.")
            self.db.execute("INSERT OR IGNORE INTO training_inputs VALUES(?,?)",(key,ref))

    def record_trial(self,src,task,report,extra):
        extra=dict(extra)
        sample=extra.pop("_sample",None)
        paths=extra.pop("_quotes",None)
        quote_info=report.get("quotes",{})
        prepared=extra.pop("_prepared",None)
        if isinstance(prepared,PreparedSample):
            ref,ticks=prepared.ref,prepared.ticks
        else:
            ticks=self.archive.store(paths) if paths else None
            ref=self.archive.store(sample) if sample is not None else None
        if ticks!=quote_info.get("ref") or (ticks and not ref):
            raise Damaged("Thiếu bằng chứng tick từ MT5.")
        if ref:
            if ref!=report["data"] or not self.archive.verified_sample(ref,report["split"],report["policy"]["dataset"],quote_info,prepared,report=report):
                raise Damaged("Mẫu kiểm chứng đã thay đổi.")
            extra["sample_ref"]=ref
        key=self.archive.store({"report":report,"experiment":extra})
        state="qualified" if report.get("eligible_history") else "research"
        from .hypothesis import describe
        forecasts=[describe(item,outcome) for item,outcome in zip(report.get("checks",[]),report.get("measurements",[]))]
        meta=dict(forecasts=forecasts,reason=report["reason"],split=report["split"],name=report["policy"]["style"],
                  independent=report["independent"],A=report.get("A"),B=report.get("B"),
                  proposal=extra.get("title",""),stress=report.get("stress"),skipped=report.get("skipped",0))
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO trials(id,src,t,task,policy,state,manifest,blob,minutes) VALUES(?,?,?,?,?,?,?,?,?)",
                    (key,src,now(),task,report["choice"],state,canonical(meta),key,frames.span(report["policy"])//60))
            self.pin_training(key,extra)
            from . import library
            library.register(self,src,key,extra,frames.span(report["policy"])//60,now(),report)
            if ref:
                self.db.execute("INSERT OR IGNORE INTO trial_inputs VALUES(?,?)",(key,ref))
            if ticks:
                self.db.execute("INSERT OR IGNORE INTO trial_ticks VALUES(?,?)",(key,ticks))
                from . import quotes
                self.db.executemany("INSERT OR IGNORE INTO tick_blocks VALUES(?,?)",
                    ((key,block) for block in quotes.block_keys(quote_info)))
        return key

    def trials(self,src,start=0,until=2**62,limit=25,minutes=None):
        return [dict(id=i,t=t,task=task,policy=p,state=s,minutes=period,**json.loads(m)) for i,t,task,p,s,m,period in
            self.db.execute("""SELECT id,t,task,policy,state,manifest,minutes FROM trials WHERE src=? AND t>=? AND t<?
                        AND (? IS NULL OR minutes=?) ORDER BY t DESC,rowid DESC LIMIT ?""",
            (src,start,until,minutes,minutes,limit))]

    def checkpoint(self,cancelled=lambda:False):
        # Also callable on a background thread. Snapshots opens a new read-only connection.
        from .snapshots import Snapshots
        return Snapshots(self.home,self.archive.quota,cancelled).create()

    def verify_backup(self,receipt,drill=False):
        from .snapshots import Snapshots
        return Snapshots(self.home,self.archive.quota).verify(receipt,drill=drill)

    def can_restore(self,receipt):
        # This checks compatibility only. No snapshot can overwrite a running journal.
        from .snapshots import Snapshots
        self.control()
        return Snapshots(self.home,self.archive.quota).verify(receipt,compare=True,expected=self.get("safety"))

    def close(self):
        self.db.close()


def filehash(path):
    import hashlib
    h=hashlib.sha256()
    with plain(path).open("rb") as f:
        for chunk in iter(lambda:f.read(262144),b""):
            h.update(chunk)
    return h.hexdigest()
