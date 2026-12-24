"""Small local-only primitives. Keep the MT5 exchange and all durable state separate."""
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat
import tempfile

APP_HOME = Path.home() / "Library/Application Support/local.trace.mt5"
TERMINAL = Path.home() / "Library/Application Support/net.metaquotes.wine.metatrader5/drive_c/Program Files/MetaTrader 5"
EXCHANGE = TERMINAL / "MQL5/Files/TRACE_R21"


def plain(path):
    p = Path(path).absolute()
    if p.is_symlink() or p.resolve() != p:
        raise ValueError("Đường dẫn chứa liên kết hoặc đi ra ngoài thư mục.")
    return p


def directory(path):
    p = plain(path)
    p.mkdir(mode=0o700, parents=True, exist_ok=True)
    return plain(p)


class ChangingFile(ValueError):
    """The file descriptor was replaced or mutated during this read."""


def read_bytes(path, limit=1024*1024):
    p = plain(path)
    fd=os.open(p, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        s=os.fstat(fd)
        if stat.S_ISREG(s.st_mode) and s.st_nlink==0:
            raise ChangingFile("Tệp đã được thay thế.")
        if not stat.S_ISREG(s.st_mode) or s.st_nlink != 1 or s.st_size > limit:
            raise ValueError("Tệp không đúng định dạng hoặc vượt dung lượng.")
        with os.fdopen(fd,"rb",closefd=False) as f:
            data=f.read(limit+1)
        end=os.fstat(fd)
        if end.st_nlink>1:
            raise ValueError("Tệp có nhiều liên kết.")
        if (len(data)!=s.st_size or end.st_size!=s.st_size or not end.st_nlink or
                end.st_mtime_ns!=s.st_mtime_ns or end.st_ctime_ns!=s.st_ctime_ns):
            raise ChangingFile("Tệp đang ghi.")
        return data
    finally:
        os.close(fd)


def atomic(path, data, durable=True):
    p = plain(path)
    if isinstance(data, str):
        data=data.encode("utf-8")
    fd, tmp = tempfile.mkstemp(dir=p.parent, prefix="."+p.name+".")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            if durable:
                f.flush()
                os.fsync(f.fileno())
        os.replace(tmp,p)
        if durable:
            h=os.open(p.parent,os.O_RDONLY)
            try:
                os.fsync(h)
            finally:
                os.close(h)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def canonical(x):
    return json.dumps(x, ensure_ascii=False, allow_nan=False, separators=(",", ":"), sort_keys=True)


def digest(x):
    b=x if isinstance(x,bytes) else canonical(x).encode()
    return hashlib.sha256(b).hexdigest()


def database(path, durable=True):
    p=plain(path)
    for suffix in ("","-wal","-shm","-journal"):
        q=plain(str(p)+suffix)
        if q.exists() and (q.stat().st_nlink!=1 or not q.is_file()):
            raise ValueError("Tệp cơ sở dữ liệu không an toàn.")
    db=sqlite3.connect(p, timeout=2)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA synchronous="+("FULL" if durable else "NORMAL"))
    return db
