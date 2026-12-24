"""Reconstruct complete one-minute paths from MT5 bid/ask, never interpolate OHLC."""
import base64
import math
import struct
import zlib
import sqlite3
from contextlib import closing
from itertools import groupby
from .safeio import digest, plain
from . import frames

# Bound each research job. Older minutes outside this budget retain the M1 uncertainty rule.
MAX_QUOTES=1_000_000
# Offset within one minute, exact IEEE 754 Bid/Ask and the MT5 flag word.
# The equal-millisecond ordinal is fixed by the order of complete records.
_POINT=struct.Struct(">HddI")
_WIDE=struct.Struct(">IddI")


def complete(bar,series):
    """A count alone is insufficient; confirm chronology, equal-ms ordinals and all four Bid prices."""
    if not series or len(series)!=bar[5]:
        return False
    ts=bar[0]*1000
    end=ts+frames.seconds(bar)*1000
    prev=-1
    seq=-1
    low=high=series[0][2]
    for t,ordinal,bid,ask,flags in series:
        if not (type(t) is int and type(ordinal) is int and type(flags) is int and 0<=flags<2**32 and
                ts<=t<end and t>=prev and ordinal==(seq+1 if t==prev else 0) and
                0<bid<=ask and math.isfinite(ask)):
            return False
        prev,seq=t,ordinal
        low=min(low,bid)
        high=max(high,bid)
    return (series[0][2],high,low,series[-1][2])==tuple(bar[1:5])


def read_window(path,src,rows,cancelled):
    if not rows or not path.is_file():
        return {}
    for suffix in ("","-wal","-shm","-journal"):
        p=plain(str(path)+suffix)
        if p.exists() and (not p.is_file() or p.stat().st_nlink!=1):
            raise ValueError("Tệp giá không an toàn.")
    width=frames.seconds(rows[-1])
    allowed={r[0]:r for r in rows}
    paths={}
    with closing(sqlite3.connect(plain(path).as_uri()+"?mode=ro",uri=True,timeout=.4)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        stream=db.execute("""SELECT t,k,bid,ask,flags FROM ticks WHERE src=? AND t>=? AND t<?
            ORDER BY t DESC,k DESC LIMIT ?""",(src,rows[0][0]*1000,(rows[-1][0]+width)*1000,MAX_QUOTES+1))
        consumed=0
        for minute,bucket in groupby(stream,key=lambda q:q[0]//(width*1000)*width):
            if cancelled():
                return {}
            group=list(bucket)
            consumed+=len(group)
            if consumed>MAX_QUOTES:
                break
            group.reverse()
            if minute in allowed and complete(allowed[minute],group):
                paths[minute]=group
    return paths


PAGE_TARGET=300_000
MAX_PAGES=256
PAGE_FORMAT="mt5-ticks/1"


def maximum():
    return max(MAX_QUOTES,MAX_PAGES*min(MAX_QUOTES,PAGE_TARGET))


def block_keys(info):
    refs=info.get("blocks",[])
    if (not isinstance(refs,list) or len(refs)>MAX_PAGES or
            any(not isinstance(v,str) or len(v)!=64 or not set(v)<=set("0123456789abcdef") for v in refs) or
            len(set(refs))!=len(refs)):
        raise ValueError("Danh sách khối tick không hợp lệ.")
    if refs and digest({"format":PAGE_FORMAT,"blocks":refs})!=info.get("ref"):
        raise ValueError("Danh sách khối tick đã đổi.")
    return refs


class Paged:
    """Immutable, content-addressed tick pages. Only one page is decoded at a time."""
    def __init__(self,storage,validation,holdout,cancelled=lambda:False):
        self.storage=storage
        self.validation=validation
        self.holdout=holdout
        self.cancelled=cancelled
        self.blocks=[]
        self.keys={}
        self.count=0
        self.current=None
        self.page={}

    def __len__(self):
        return len(self.keys)

    def get(self,t):
        if self.cancelled():
            raise InterruptedError("Đã dừng phát lại tick.")
        ref=self.keys.get(t)
        if not ref:
            return None
        if self.current!=ref:
            self.page={}
            self.current=None
            self.page=unpack(self.storage.load(ref),self.validation,self.holdout)
            self.current=ref
        return self.page[t]

    def remember(self,ref,items):
        if (not items or len(self.blocks)>=MAX_PAGES or
                (self.keys and min(items)<=next(reversed(self.keys))) or
                self.count+sum(map(len,items.values()))>maximum()):
            raise ValueError("Sai thứ tự hoặc khối lượng của khối tick.")
        self.blocks.append(ref)
        self.keys.update((t,ref) for t in sorted(items))
        self.count+=sum(map(len,items.values()))

    def seal(self,items):
        if items:
            ref=self.storage.store(payload(items))
            self.remember(ref,items)

    def header(self):
        return dict(format=PAGE_FORMAT,blocks=self.blocks)

    def summary(self,validation,holdout):
        if validation!=self.validation or holdout!=self.holdout:
            raise ValueError("Khung thời gian của dữ liệu tick đã đổi.")
        return dict(validation=sum(b[0] in self.keys for b in validation),test=sum(b[0] in self.keys for b in holdout),
                    count=self.count,ref=digest(self.header()),blocks=self.blocks[:])


def read_paged(path,src,validation,holdout,cancelled,archive):
    rows=validation+holdout
    if archive is None or not rows or sum(r[5] for r in rows)<=min(MAX_QUOTES,PAGE_TARGET):
        return read_window(path,src,rows,cancelled)
    if not path.is_file():
        return {}
    from .journal import Archive
    storage=Archive(archive.home,archive.quota)
    tape=Paged(storage,validation,holdout,cancelled)
    # One short read transaction at a time. An append-only market store may receive
    # additional ticks while processing. Seal only complete, independently matched bars.
    page=[]
    count=0
    for row in rows:
        if cancelled():
            return {}
        if row[5]>MAX_QUOTES:
            continue
        if page and count+row[5]>min(MAX_QUOTES,PAGE_TARGET):
            tape.seal(read_window(path,src,page,cancelled))
            count=0
            page=[]
        page.append(row)
        count+=row[5]
    if page and not cancelled():
        tape.seal(read_window(path,src,page,cancelled))
    return tape if tape else {}


def reopen(storage,info,validation,holdout):
    refs=block_keys(info)
    data=storage.load(info["ref"])
    if not refs:
        paths={}
        if not verify(data,info,validation,holdout,decoded=paths):
            raise ValueError("Bằng chứng tick không khớp.")
        return paths
    if data!=dict(format=PAGE_FORMAT,blocks=refs):
        raise ValueError("Thiếu danh sách khối tick.")
    tape=Paged(storage,validation,holdout)
    for ref in refs:
        tape.remember(ref,unpack(storage.load(ref),validation,holdout))
    if tape.summary(validation,holdout)!=info:
        raise ValueError("Khối tick không khớp dữ liệu kiểm chứng.")
    return tape


def payload(paths):
    """Pack complete minutes before the archive's 32 MiB ceiling; preserve both sides exactly."""
    if isinstance(paths,Paged):
        return paths.header()
    if sum(map(len,paths.values()))>MAX_QUOTES:
        raise ValueError("Vượt phạm vi tick của lần kiểm chứng.")
    data=[]
    for t,items in sorted(paths.items()):
        wide=bool(items and items[-1][0]-1000*t>65535)
        point=_WIDE if wide else _POINT
        raw=b"".join(point.pack(ms-t*1000,bid,ask,flags) for ms,_,bid,ask,flags in items)
        data.append([t,("!" if wide else "")+base64.b64encode(zlib.compress(raw,1)).decode("ascii")])
    return data


def unpack(data,validation,holdout):
    """Validate the declared size against the sealed M1 volume before any decompression."""
    bars={b[0]:b for rows in (validation,holdout) for b in rows}
    if not isinstance(data,list) or len(data)>len(bars):
        raise ValueError("Chuỗi tick không thuộc mẫu.")
    paths={}
    total=0
    last=-1
    for t,encoded in data:
        if type(t) is not int or t<=last or t not in bars or not isinstance(encoded,str):
            raise ValueError("Sai thời gian hoặc định dạng tick.")
        last=t
        n=bars[t][5]
        if type(n) is not int or not 0<n<=MAX_QUOTES-total:
            raise ValueError("Số tick ngoài giới hạn.")
        total+=n
        point=_POINT
        if encoded.startswith("!"):
            point=_WIDE
            encoded=encoded[1:]
        size=n*point.size
        if len(encoded)>4*((size+size//500+128)//3+1):
            raise ValueError("Gói tick quá lớn.")
        try:
            decoder=zlib.decompressobj()
            compressed=base64.b64decode(encoded,validate=True)
            raw=decoder.decompress(compressed,size+1)
        except (zlib.error,ValueError) as e:
            raise ValueError("Gói tick hỏng.") from e
        if (len(raw)!=size or not decoder.eof or decoder.unused_data or decoder.unconsumed_tail
                or base64.b64encode(compressed).decode("ascii")!=encoded):
            raise ValueError("Sai độ dài của gói tick.")
        prev=-1
        items=[]
        for offset,bid,ask,flags in point.iter_unpack(raw):
            rank=rank+1 if prev==offset else 0
            items.append((t*1000+offset,rank,bid,ask,flags))
            prev=offset
        if not complete(bars[t],items):
            raise ValueError("Chuỗi tick không khớp nến đã lưu.")
        paths[t]=items
    return paths


def describe(paths,validation,holdout):
    if isinstance(paths,Paged):
        return paths.summary(validation,holdout)
    parts=[]
    for segment in (validation,holdout):
        used=[r for r in segment if r[0] in paths]
        if any(not complete(r,paths[r[0]]) for r in used):
            raise ValueError("Chuỗi tick chưa khớp nến MT5.")
        parts.append(len(used))
    count=sum(map(len,paths.values()))
    if sum(parts)!=len(paths) or count>MAX_QUOTES:
        raise ValueError("Tick nằm ngoài phạm vi phát lại.")
    return dict(validation=parts[0],test=parts[1],count=count,
                ref=digest(payload(paths)) if paths else None)


def verify(data,summary,validation,holdout,*,decoded=None):
    try:
        if (digest(data) if data else None)!=summary["ref"]:
            return False
        paths=unpack(data,validation,holdout)
        valid=(sum(len(v) for v in paths.values())==summary["count"] and
               sum(b[0] in paths for b in validation)==summary["validation"] and
               sum(b[0] in paths for b in holdout)==summary["test"])
        if valid and decoded is not None:
            decoded.update(paths)
        return valid
    except (ValueError,TypeError,IndexError,KeyError,OverflowError,struct.error):
        return False
