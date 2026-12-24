"""Snapshot accounting only. Never retain prompt text, credentials or billing totals."""
from collections import deque
from contextlib import contextmanager
from threading import Lock
import ctypes
from datetime import datetime
import re
import os
import subprocess
import sys
import time


# Darwin rusage_info_v0: 16-byte UUID and ten 64-bit counters.
class _Usage(ctypes.Structure):
    _fields_=[("uuid",ctypes.c_ubyte*16)]+[(k,ctypes.c_uint64) for k in
        ("user","system","wakeups","interrupts","pageins","wired","resident","physical","start","exit")]


def footprint(pid):
    if not pid or sys.platform!="darwin":
        return None
    try:
        data=_Usage()
        lib=ctypes.CDLL("/usr/lib/libproc.dylib")
        name=ctypes.create_string_buffer(64)
        if lib.proc_name(pid,name,len(name))<=0 or name.value!=b"ollama":
            return None
        if lib.proc_pid_rusage(pid,0,ctypes.byref(data))==0:
            return data.physical or None
    except (AttributeError,OSError,ctypes.ArgumentError):
        pass
    return None


def largest_process():
    """An Activity Monitor row, never an aggregate across processes."""
    try:
        pids=subprocess.check_output(["/usr/bin/pgrep","-x","ollama"],timeout=.8,stderr=subprocess.DEVNULL)
        candidates=[(footprint(int(p)) or 0,int(p)) for p in pids.split() if p.isdigit()]
        size,pid=max(candidates,default=(0,0))
        return dict(pid=pid,physical=size) if size else None
    except (OSError,subprocess.SubprocessError,ValueError):
        return None


class Active:
    """Keep only sizes, transient object identities and one result per logical lane."""
    def __init__(self):
        self.lock=Lock()
        self.entries={}
        self.finished={}
        self.revision=0
        self.follow={}
        self.pid=None
        self.expires=0
        self.balance=None

    def observe(self,pid):
        with self.lock:
            if pid!=self.pid or time.monotonic()>=self.expires:
                self.balance=None
                self.follow.clear()
                for entry in self.entries.values():
                    entry["window"]=None
            self.pid=pid
            self.expires=time.monotonic()+12 if pid else 0

    def _point(self):
        """Close one disjoint interval on the same PID. Caller owns self.lock.
        Changes are time correlations, never byte ownership or cache estimates.
        """
        pid=self.pid if time.monotonic()<self.expires else None
        value=footprint(pid) if pid else None
        if not value:
            self.balance=None
            return None
        stamp=int(time.time())
        if self.balance is None:
            self.balance=dict(pid=pid,start=stamp,base=value,physical=value,changes={})
        b=self.balance
        active=[j["lane"] for j in self.entries.values() if j["provider"]=="ollama"]
        group="idle" if not active else active[0] if len(active)==1 else "overlap"
        delta=value-b["physical"]
        if delta or active:
            b["changes"][group]=b["changes"].get(group,0)+delta
        b.update(physical=value,stamp=stamp)
        return value

    def measure(self):
        with self.lock:
            if self._point() is not None:
                return dict(self.balance,changes=self.balance["changes"].copy())

    def reset(self):
        with self.lock:
            self.balance=None
            self.entries.clear()
            self.finished.clear()
            self.follow.clear()
            self.revision+=1

    def sample(self):
        if not self.pid or time.monotonic()>=self.expires or not (self.entries or self.follow):
            return
        with self.lock:
            pid=self.pid
            value=self._point()
            if value:
                for key,(worker,deadline) in list(self.follow.items()):
                    if worker!=pid or time.monotonic()>deadline+1:
                        self.follow.pop(key)
                    elif time.monotonic()>=deadline:
                        last=self.finished[key]
                        self.finished[key]=dict(last,window=dict(last["window"],after=value))
                        self.follow.pop(key)
                        self.revision+=1
                for data in self.entries.values():
                    w=data["window"]
                    if w and w["pid"]==pid:
                        w["peak"]=max(w["peak"],value)
                        w["samples"]+=1

    @contextmanager
    def hold(self,provider,lane,*parts):
        # sys.getsizeof measures the Python text objects, never GPU/MLX buffers.
        # Holding these references for this call prevents id reuse while measuring.
        local=provider=="ollama"
        size=sum(len(p.encode("utf-8")) for p in parts)
        heap={id(p):sys.getsizeof(p) for p in parts if p} if local else {}
        window=None
        ident=object()
        result={}
        with self.lock:
            if local:
                before=self._point()
                if before:
                    window=dict(pid=self.pid,before=before,peak=before,samples=0,overlap=False)
                # A new request invalidates the quiet, two-second follow-up sample.
                self.follow.clear()
                for data in self.entries.values():
                    if data["provider"]=="ollama":
                        if window:
                            window["overlap"]=True
                        if data["window"]:
                            data["window"]["overlap"]=True
            self.entries[ident]=dict(provider=provider,lane=lane,size=size,heap=heap,window=window)
            self.revision+=1
        try:
            yield result
        finally:
            tokens=result.get("input_tokens")
            known=type(tokens) is int and 0<=tokens<=2**53
            last=dict(tokens=tokens if known else (size+2)//3,estimated=not known,stamp=int(time.time()))
            with self.lock:
                if ident in self.entries:
                    end=self._point() if local else None
                    window=self.entries.pop(ident)["window"]
                    if local:
                        last["window"]=dict(window,end=end,peak=max(window["peak"],end)) if window and end else None
                    if last.get("window") and not window["overlap"]:
                        self.follow[provider,lane]=(self.pid,time.monotonic()+2)
                    self.finished[provider,lane]=last
                    self.revision+=1

    def view(self,provider,lanes,pack,resting,local_jobs):
        with self.lock:
            active=list(self.entries.values())
            finished=dict(self.finished)
            revision=self.revision
        rows={}
        objects={}
        for lane in dict.fromkeys(lanes):
            source="ollama" if lane in local_jobs else provider
            jobs=[j for j in active if j["provider"]==source and j["lane"]==lane]
            size=sum(j["size"] for j in jobs)
            chat=lane=="chat"
            preview=chat and not jobs and not resting and pack.provider==provider
            if preview:
                size=len(pack.text.encode("utf-8"))
            last=finished.get((source,lane))
            row=dict(tokens=(size+2)//3,active=bool(jobs),last=last,ended=last and last["stamp"],helper=source!=provider)
            if last and provider!="ollama":
                row["last"]={k:last[k] for k in ("tokens","stamp","estimated")}
            if chat:
                row.update(resting=bool(resting and not jobs),compressed=bool(preview and pack.stats["compressed"]))
            if provider=="ollama":
                row.update(bytes=size,heap=0)
                texts={i:n for j in jobs for i,n in j["heap"].items()}
                if preview and pack.text:
                    texts[id(pack.text)]=sys.getsizeof(pack.text)
                for ident,n in texts.items():
                    owner=objects.get(ident,(lane,n))[0]
                    objects[ident]=(lane if owner==lane else "shared",n)
            rows[lane]=row
        view=dict(provider=provider,rows=rows,revision=revision,total=sum(r["tokens"] for r in rows.values()))
        if provider=="ollama":
            for owner,n in objects.values():
                if owner=="shared" and owner not in rows:
                    rows[owner]=dict(tokens=0,bytes=0,heap=0,active=False,last=None)
                rows[owner]["heap"]+=n
            view["heap"]=sum(r["heap"] for r in rows.values())
        return view


class ModelSample:
    """Read only the named model. Model memory is shared, never divide it by requests."""
    def __init__(self,name=None):
        from .providers import LOCAL
        self.name=name or LOCAL
        self.samples=deque(maxlen=16)
        self.process=None
        self.future=None
        self.requested=0
        self.unloaded=None
        self.last_size=None
        self.expires=None
        try:
            ram=os.sysconf("SC_PHYS_PAGES")*os.sysconf("SC_PAGE_SIZE")
            self.soft_limit=ram*2//5 if ram>0 else None
        except (OSError,ValueError,AttributeError):
            self.soft_limit=None

    def shorten(self,stamp,d,a):
        """A hint for background work only. Never send a stop to the shared server."""
        sample=self.view(stamp)
        if not (sample and self.soft_limit and sample["bytes"]>=self.soft_limit and
                a and a["fresh"] and not a["positions"] and not a["orders"] and
                not d["exposure"] and not d["pending"] and not d.get("settling") and not d.get("gap")):
            return False
        if not d["enabled"] or d["paused"]:
            return True
        from .demo_learning import allowed
        return bool(a.get("connected") and a.get("foreign") is False and allowed(a)
                    and a["source"]==d.get("source"))

    @staticmethod
    def expiry(item):
        raw=item.get("expires_at")
        if isinstance(raw,str) and len(raw)<64:
            try:
                timepoint=datetime.fromisoformat(re.sub(r"\.\d+","",raw).replace("Z","+00:00"))
                if timepoint.tzinfo and 2000<=timepoint.year<2100:
                    return int(timepoint.timestamp())
            except (ValueError,OverflowError,OSError):
                pass
        return None

    @staticmethod
    def fetch():
        from . import qwen
        try:
            return qwen.local("ps",timeout=1)
        except Exception:
            return None

    @classmethod
    def read_pair(cls):
        return cls.fetch(),largest_process()

    def record(self,stamp,response):
        models=response.get("models") if isinstance(response,dict) else None
        if not isinstance(models,list) or not all(isinstance(m,dict) and (m.get("model") or m.get("name")) for m in models):
            self.samples.clear()
            return
        items=[m for m in models if self.name in (m.get("model"),m.get("name"))]
        size=items[0].get("size") if items else 0
        if len(items)>1 or type(size) is not int or size<0 or size>2**53:
            self.samples.clear()
            return
        if self.samples and not 0<=stamp-self.samples[-1][0]<=15:
            self.samples.clear()
        if self.samples and self.samples[-1][1] and not size:
            self.unloaded=stamp
            self.last_size=self.samples[-1][1]
        self.expires=self.expiry(items[0]) if size else None
        self.samples.append((stamp,size))

    def view(self,stamp):
        if not self.samples or not 0<=stamp-self.samples[-1][0]<=15:
            return None
        t,size=self.samples[-1]
        start,previous=next((p for p in self.samples if t-p[0]<=60),self.samples[-1])
        return dict(stamp=t,bytes=size,delta=size-previous,seconds=t-start,limit=self.soft_limit,
                    unloaded=self.unloaded,last_size=self.last_size,expires=self.expires)

    def poll(self,pool,stamp):
        # The engine never waits on Ollama for telemetry.
        if self.future is not None and self.future.done():
            response,process=self.future.result()
            self.process=dict(process,stamp=self.requested) if process else None
            self.record(self.requested,response)
            self.future=None
        if self.future is None and not 0<=stamp-self.requested<5:
            self.requested=stamp
            self.future=pool.submit(self.read_pair)
        return self.view(stamp)
