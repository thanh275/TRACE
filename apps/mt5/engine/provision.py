"""First installation on the standard macOS MetaTrader prefix. No trading mailbox access."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
from .safeio import TERMINAL, atomic, canonical, digest, plain, read_bytes

WINE=Path("/Applications/MetaTrader 5.app/Contents/SharedSupport/wine/bin/wine")
PROGRAMS={"TraceReader":"Services","TraceCalendar":"Services","TraceGuard":"Experts"}
HISTORY="TraceHistory"
SOURCES=tuple(n+".mq5" for n in PROGRAMS)+("TraceCommon.mqh","TraceGate.mqh","TraceManage.mqh")
LIMIT=8*1024*1024


def windows(path):
    return "Z:"+str(path).replace("/","\\")


def invoke(terminal,program,*args):
    exe=plain(terminal/program)
    if not plain(WINE).is_file() or not exe.is_file():
        raise FileNotFoundError(program)
    env=dict(os.environ,WINEPREFIX=str(terminal.parents[2]),WINEDEBUG="-all")
    return subprocess.Popen([str(WINE),str(exe),*args],cwd=terminal,env=env,
                            stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)


def compile_one(terminal,folder,name):
    source=plain(folder/(name+".mq5"))
    log=plain(source.with_suffix(".log"))
    binary=plain(source.with_suffix(".ex5"))
    if log.exists() or binary.exists():
        raise ValueError("stale build")
    proc=invoke(terminal,"MetaEditor64.exe","/compile:"+windows(source),"/log:"+windows(log),
                "/inc:"+windows(terminal/"MQL5"))
    text=""
    for _ in range(120):
        time.sleep(.25)
        if log.exists():
            raw=read_bytes(log,LIMIT)
            text=raw.decode("utf-16" if raw.startswith(b"\xff\xfe") else
                            "utf-16-le" if b"\0" in raw else "utf-8",errors="replace")
            if re.search(r"(?i)Result:.*errors?,\s*\d+ warnings?",text):
                break
        if proc.poll() not in (None,0,1):
            break
    try:
        code=proc.wait(timeout=3)
    except subprocess.TimeoutExpired as exc:
        raise ValueError("editor busy") from exc
    # MetaEditor can return 1 for a clean build. Require both the new file and its own report.
    if code not in (0,1) or not re.search(r"(?im)^\s*Result:\s*0 errors?,\s*0 warnings?\b",text):
        raise ValueError("compiler result "+name)
    data=read_bytes(binary,LIMIT)
    if len(data)<=512 or not data.startswith(b"EX5"):
        raise ValueError("invalid output")
    return data


def compile_set(terminal,folder,sources,history):
    programs=dict(PROGRAMS)
    if history:
        programs[HISTORY]="Scripts"
    result={}
    for name,dest in programs.items():
        root=plain(folder/dest)
        root.mkdir(exist_ok=True)
        source=sources[("TraceReader" if name==HISTORY else name)+".mq5"]
        if name==HISTORY:
            # Same reader, same exclusive reader.lock. Exit once TRACE stops asking.
            source=source.replace(b"#property service",b"",1).replace(
                b"while(!IsStopped()){",b"long started=(long)TimeGMT();\n   while(!IsStopped()){\n"
                b"      if(!Requested() && (active || (long)TimeGMT()-started>60)) break;",1)
            if b"#property service" in source or b"started>60" not in source:
                raise ValueError("startup script")
        if name!="TraceGuard" and re.search(br"(?i)OrderSend|CTrade|WebRequest|#import|TRADE_ACTION_|SocketCreate",
                                            source+sources["TraceCommon.mqh"]):
            raise ValueError("read-only")
        for key in SOURCES:
            if key.endswith(".mqh"):
                (root/key).write_bytes(sources[key])
        (root/(name+".mq5")).write_bytes(source)
        result[name]=compile_one(terminal,root,name)
    return result


def exclusive(path,data):
    """Publish full bytes without replacing a conflicting file, even on a race."""
    fd,tmp=tempfile.mkstemp(dir=plain(path.parent),prefix=".TRACE-")
    try:
        with os.fdopen(fd,"wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.link(tmp,plain(path))
    finally:
        os.unlink(tmp)
    if read_bytes(path,LIMIT)!=data:
        raise ValueError("install verification")


def running():
    found=subprocess.run(["/usr/bin/pgrep","-if",r"[/\\]terminal64\.exe([[:space:]]|$)"],
                         stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=False,timeout=3)
    if found.returncode not in (0,1):
        raise ValueError("terminal status")
    return found.returncode==0


def local_calendar(home,hashes):
    """Reopen a local compilation only for this source set. Calendar.sync verifies installed bytes."""
    try:
        receipt=json.loads(read_bytes(home/"mt5-local.json",4096))
        if receipt["source"]==digest({n:hashes["terminal/"+n] for n in SOURCES}):
            value=receipt["files"]["TraceCalendar"]
            if re.fullmatch("[a-f0-9]{64}",value):
                return value
    except (OSError,KeyError,TypeError,ValueError):
        pass
    return None


def ensure(home,terminal,resources,hashes):
    root=plain(terminal/"MQL5")
    programs=dict(PROGRAMS)
    targets={n:plain(root/k/(n+".ex5")) for n,k in programs.items()}
    if not all(p.parent.is_dir() for p in targets.values()):
        raise FileNotFoundError("MT5")
    fingerprint=digest({n:hashes["terminal/"+n] for n in SOURCES})
    receipt=plain(home/"mt5-local.json")
    known={}
    if receipt.exists():
        previous=json.loads(read_bytes(receipt,4096))
        if isinstance(previous,dict) and previous.get("source")==fingerprint and isinstance(previous.get("files"),dict):
            known=previous["files"]
    installed={}
    for name,path in targets.items():
        if path.exists():
            value=digest(read_bytes(path,LIMIT))
            if value not in (known.get(name),hashes["terminal/"+path.name]):
                return "Đã giữ tệp khác bản trong MT5. Cần đối chiếu "+path.name+".",None
            installed[name]=value
    if len(installed)<len(targets):
        sources={n:read_bytes(resources/"terminal"/n,LIMIT) for n in SOURCES}
        if not all(digest(b)==hashes["terminal/"+n] for n,b in sources.items()):
            raise ValueError("source changed")
        script=plain(root/"Scripts"/(HISTORY+".ex5"))
        bootstrap=not installed and script.parent.is_dir() and not script.exists()
        if bootstrap:
            targets[HISTORY]=script
        with tempfile.TemporaryDirectory(dir=home,prefix="mt5-build-") as tmp:
            builds=compile_set(terminal,Path(tmp),sources,bootstrap)
        # Record local hashes before publication so an interrupted batch can resume.
        files={n:installed.get(n,digest(builds[n])) for n in targets}
        atomic(receipt,canonical(dict(source=fingerprint,files=files)))
        for name,target in targets.items():
            if name not in installed:
                exclusive(target,builds[name])
        installed=files
    if not running():
        args=[]
        script=plain(root/"Scripts"/(HISTORY+".ex5"))
        if (known.get(HISTORY) and script.is_file() and digest(read_bytes(script,LIMIT))==known[HISTORY]
                and not (root/"Files/TRACE_R21/account.tsv").exists()):
            installed[HISTORY]=known[HISTORY]
        if HISTORY in installed and digest(read_bytes(script,LIMIT))==installed[HISTORY]:
            ini=plain(home/"TraceHistory.ini")
            config=b"[StartUp]\r\nSymbol=XAUUSD\r\nPeriod=M1\r\nScript=TraceHistory\r\n"
            if not ini.exists():
                exclusive(ini,config)
            if read_bytes(ini,1024)!=config:
                raise ValueError("startup config changed")
            args.append("/config:"+windows(ini))
        invoke(terminal,"terminal64.exe",*args)
    return "Đã kiểm tra ba tệp MT5. Chờ dữ liệu từ TraceReader.",installed["TraceCalendar"]


def provision(home,resources,hashes):
    try:
        return ensure(home,TERMINAL,resources,hashes)
    except FileNotFoundError:
        return "Cần cài và mở MetaTrader 5 trên Mac để khởi tạo thư mục và MetaEditor.",None
    except (OSError,ValueError,KeyError,subprocess.SubprocessError):
        return "Chưa xác minh được biên dịch hoặc cài đặt MT5. Giữ tệp đã có. Kiểm tra MetaEditor và mở lại TRACE.",None
