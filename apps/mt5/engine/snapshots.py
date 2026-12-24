"""Local snapshots of the journal, safety record and referenced evidence.

No browser state, market cache, conversation store or execution permission is copied
into a running app. Recovery is rehearsed exclusively in a fresh scratch directory.
"""
from contextlib import closing
import json
import re
import sqlite3
import tempfile
import zlib

from .journal import Archive, Damaged, Journal, filehash, now
from .safeio import atomic, canonical, digest, directory, plain, read_bytes

BLOCK=256*1024
REFERENCES="""SELECT ref FROM events WHERE ref IS NOT NULL
    UNION SELECT ref FROM trial_inputs UNION SELECT ref FROM articles UNION SELECT blob FROM trials UNION SELECT ref FROM ideas
    UNION SELECT id FROM proposals UNION SELECT ref FROM proposals"""
ERRORS=(OSError,ValueError,TypeError,KeyError,sqlite3.Error,zlib.error)


def require(ok):
    if not ok:
        raise Damaged("Không xác minh được bản phục hồi. Giữ nguyên kho và khóa hiện tại.")


def control(db):
    row=db.execute("SELECT v FROM kv WHERE k='safety'").fetchone()
    if not row:
        require(not db.execute("SELECT 1 FROM events WHERE kind='session' LIMIT 1").fetchone())
        return None
    obj=json.loads(row[0])
    require(type(obj["seq"]) is int and obj["seq"]>0 and obj["hash"]==digest([obj["seq"],obj["data"]]))
    return obj


def objects(db):
    tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    query=REFERENCES+"".join(" UNION SELECT ref FROM "+name for name in ("trial_ticks","tick_blocks","recovery_inputs","training_inputs","revisions","tick_studies","comparisons","tick_hours") if name in tables)
    for key, in db.execute(query):
        require(isinstance(key,str) and re.fullmatch("[a-f0-9]{64}",key))
        yield key


def readonly(path,immutable=False):
    p=plain(path)
    require(p.is_file() and p.stat().st_nlink==1)
    db=sqlite3.connect(p.as_uri()+"?mode=ro"+("&immutable=1" if immutable else ""),uri=True,timeout=2)
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA query_only=ON")
    return db


class Snapshots:
    def __init__(self,home,quota,cancelled=lambda:False):
        self.live=Archive(home,quota)
        self.folder=directory(self.live.home/"backups")
        self.blocks=directory(self.folder/"pages")
        self.mirror=Archive(self.folder,quota)
        self.cancelled=cancelled

    def check(self,*args):
        if self.cancelled():
            raise InterruptedError("Đã hoãn sao lưu.")

    def put(self,path,raw):
        if not path.exists():
            self.live.check(len(raw))
            directory(path.parent)
            atomic(path,raw)
            self.live._usage+=len(raw)

    def block(self,key):
        require(isinstance(key,str) and re.fullmatch("[a-f0-9]{64}",key))
        return plain(self.blocks/key[:2]/(key+".z"))

    def unpack(self,key):
        raw=read_bytes(self.block(key),BLOCK+4096)
        decoder=zlib.decompressobj()
        data=decoder.decompress(raw,BLOCK+1)
        require(0<len(data)<=BLOCK and decoder.eof and not decoder.unused_data and digest(data)==key)
        return data

    def create(self):
        self.check()
        with tempfile.TemporaryDirectory(dir=self.live.scratch,prefix="snapshot-") as tmp:
            source=self.live.home/"journal.sqlite"
            path=plain(tmp)/"journal.sqlite"
            with closing(readonly(source)) as src, closing(sqlite3.connect(path)) as dest:
                # Keep one WAL snapshot so fresh quotes cannot restart backup indefinitely.
                src.execute("BEGIN")
                obj=control(src)
                if obj or (self.live.home/"safety.json").exists():
                    require(obj==json.loads(read_bytes(self.live.home/"safety.json",512000)))
                self.live.check(src.execute("PRAGMA page_count").fetchone()[0]*src.execute("PRAGMA page_size").fetchone()[0])
                src.backup(dest,pages=128,progress=self.check)
                dest.execute("PRAGMA journal_mode=DELETE")
                src.rollback()
                require(obj==control(dest) and dest.execute("PRAGMA integrity_check").fetchone()==("ok",))
                count=0
                self.live.usage(True)
                for key in objects(dest):
                    self.check()
                    path2=self.mirror.path(key)
                    if not path2.exists():
                        self.live.load(key)
                        self.put(path2,read_bytes(self.live.path(key),33*1024**2))
                    self.mirror.load(key)
                    count+=1
            chunks=[]
            with path.open("rb") as f:
                for raw in iter(lambda:f.read(BLOCK),b""):
                    self.check()
                    key=digest(raw)
                    self.put(self.block(key),zlib.compress(raw,6))
                    require(self.unpack(key)==raw)
                    chunks.append(key)
            item=dict(format=2,seq=obj["seq"] if obj else 0,control=digest(obj),objects=count,
                      chunks=chunks,hash=filehash(path),size=path.stat().st_size,t=now())
            content=canonical(item).encode()
            name=digest(content)+".json"
            self.check()
            self.put(plain(self.folder/name),content)
            require(read_bytes(self.folder/name,384*1024**2)==content)
            return {k:item[k] for k in ("seq","control","objects","hash","t","size","format")} | {"file":name}

    def verify(self,receipt,*,expected=None,compare=False,drill=False):
        try:
            file=receipt["file"]
            require(re.fullmatch("[a-f0-9]{64}\\.json",file))
            raw=read_bytes(self.folder/file,384*1024**2)
            require(digest(raw)+".json"==file)
            item=json.loads(raw)
            require(item["format"]==2 and all(item[k]==receipt[k] for k in ("format","seq","control","objects","hash","size","t")))
            require(0<item["size"]<=self.live.quota and len(item["chunks"])==(item["size"]+BLOCK-1)//BLOCK)
            self.live.check(item["size"])
            with tempfile.TemporaryDirectory(dir=self.live.scratch,prefix="recovery-") as tmp:
                dest=Archive(tmp,self.live.quota)
                path=dest.home/"journal.sqlite"
                with path.open("xb") as f:
                    for key in item["chunks"]:
                        self.check()
                        f.write(self.unpack(key))
                require(path.stat().st_size==item["size"] and filehash(path)==item["hash"])
                with closing(readonly(path,True)) as db:
                    require(db.execute("PRAGMA integrity_check").fetchone()==("ok",))
                    obj=control(db)
                    require(item["control"]==digest(obj) and item["seq"]==(obj["seq"] if obj else 0))
                    require(not compare or obj==expected)
                    n=0
                    for key in objects(db):
                        self.check()
                        self.mirror.load(key)
                        if drill:
                            self.put(dest.path(key),read_bytes(self.mirror.path(key),33*1024**2))
                        n+=1
                    require(n==item["objects"])
                if drill:
                    if obj:
                        atomic(dest.home/"safety.json",canonical(obj))
                    with closing(Journal(dest.home)) as recovered:
                        require(recovered.control()==(obj["data"] if obj else None))
                        for key in objects(recovered.db):
                            self.check()
                            recovered.archive.load(key)
                return True
        except ERRORS:
            return False
