"""Entry point for the local TRACE.app subprocess. stdin/stdout are inherited pipes only."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import queue
import select
import sqlite3
import sys
import tempfile
import threading
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from engine.app import App,readable_error
from engine.safeio import APP_HOME, EXCHANGE, canonical, directory, plain, read_bytes
from engine.journal import filehash
from engine.safety import Denied
from engine.telegram import source_tag,model_tag

def receipt():
    base=Path(__file__).resolve().parents[1]
    try:
        data=json.loads(read_bytes(base/"acceptance.json"))
        lab=plain(base.parent/"MacOS/trace-lab")
        expected=hashlib.sha256(json.dumps(data["files"],sort_keys=True).encode()).hexdigest()
        wire=data["wire"]
        if not isinstance(wire,dict) or wire.get("scope")!="simulated-terminal" or not wire.get("cases"):
            return {}
        if data["terminal_local_only"] is not True or not data["files"] or data["compiled"] is not True or \
           data["tests"]<=0 or data["lab"]!=filehash(lab) or \
           data["protection"]!=hashlib.sha256((expected+data["lab"]+json.dumps(wire,sort_keys=True)).encode()).hexdigest() or \
           not {"terminal/TraceGuard.ex5","terminal/TraceReader.ex5","terminal/TraceCalendar.ex5","engine/main.py","ui/app.js"}.issubset(data["files"]):
            return {}
        for name,sha in data["files"].items():
            path=plain(base/name)
            if base not in path.parents or filehash(path)!=sha:
                return {}
        return dict({k:data[k] for k in ("protection","tests","terminal_local_only","compiled","build_time","wire")},
                    resume=read_bytes(base/"demo-resume",64).decode("ascii") if "demo-resume" in data["files"] else None,
                    sizing=read_bytes(base/"demo-sizing",64).decode("ascii") if "demo-sizing" in data["files"] else None,
                    volume_review=read_bytes(base/"volume-review",64).decode("ascii") if "volume-review" in data["files"] else None,
                    gap_release=read_bytes(base/"owner-gap-release",64).decode("ascii") if "owner-gap-release" in data["files"] else None,
                    release=read_bytes(base/"owner-stop-release",64).decode("ascii") if "owner-stop-release" in data["files"] else None,
                    calendar=data["files"]["terminal/TraceCalendar.ex5"])
    except (KeyError,ValueError,TypeError,OSError):
        return {}


def send(msg):
    sys.stdout.write(canonical(msg)+"\n")
    sys.stdout.flush()


def messages(fd,stop):
    # The reader must be able to leave even if the parent requests shutdown
    # without closing stdin. Do not hold Python's buffered stdin lock at exit.
    chunk=bytearray()
    discard=False
    while not stop.is_set():
        if not select.select([fd],[],[],.18)[0]:
            continue
        data=os.read(fd,65536)
        if not data:
            return
        pieces=data.split(b"\n")
        for i,piece in enumerate(pieces):
            if not discard:
                chunk.extend(piece)
                discard=len(chunk)>128000
            if i==len(pieces)-1:
                break
            if not discard:
                try:
                    obj=json.loads(chunk)
                    if isinstance(obj,dict):
                        yield obj
                except (ValueError,UnicodeError,RecursionError):
                    pass
            chunk.clear()
            discard=False


def serve(home,exchange,offline):
    directory(home)
    fd=os.open(plain(home/"instance.lock"),os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        send({"fatal":"Đã có phiên TRACE hoạt động. Không mở thêm bộ điều phối."})
        return 2
    app=App(home,exchange,offline=offline,proof=receipt())
    if not offline and app.receipt and home==APP_HOME and exchange==EXCHANGE and not app.control.broken:
        from engine import provision
        base=Path(__file__).resolve().parents[1]
        files=json.loads(read_bytes(base/"acceptance.json"))["files"]
        if not app.d["enabled"] and not app.d["pending"] and not app.d["exposure"] and not app.d["locks"]:
            app.install_status="Đang kiểm tra chương trình MT5 và biên dịch tệp còn thiếu…"
            app.install_job=app.storage_worker.submit(provision.provision,home,base,files)
        else:
            calendar=provision.local_calendar(home,files)
            if calendar:
                app.receipt["calendar"]=calendar
    inbox=queue.PriorityQueue(maxsize=100)
    stop=threading.Event()
    def listen():
        seq=0
        try:
            for message in messages(sys.stdin.fileno(),stop):
                seq+=1
                while not stop.is_set():
                    try:
                        inbox.put((0 if message.get("op")=="emergency" else 1,seq,message),timeout=.18)
                        break
                    except queue.Full:
                        continue
        finally:
            stop.set()
    reader=threading.Thread(target=listen,name="owner",daemon=True)
    reader.start()
    last_context=-1
    deadline=refresh=0
    try:
        while not stop.is_set():
            tick=time.monotonic()
            if tick>=deadline:
                try:
                    app.tick()
                except Exception as exc:
                    app.fail(exc)
                deadline=tick+.72
            job=app.router.next_job()
            if job:
                send({"nativeJob":job})
            reply=app.bot.pop(app)
            if reply:
                send({"nativeTelegram":reply})
            if tick>=refresh:
                send({"state":app.state(),"nativeStop":app.stop_binding(),
                      "nativeScope":{"scope":source_tag(app.src),"model":model_tag(app)}})
                refresh=tick+1.6
            wait=max(0,min(deadline,refresh)-time.monotonic())
            if app.panel_open and app.selected=="activity":
                # Short local calls may start and finish between normal UI snapshots.
                if not app.router.external and app.due("context_peak",.3):
                    app.router.contexts.sample()
                rev=app.router.contexts.revision
                if rev!=last_context:
                    send({"context_update":app.context_view()})
                    last_context=rev
                wait=min(wait,.12)
            try:
                _,_,message=inbox.get(timeout=wait)
            except queue.Empty:
                continue
            if message.get("op")=="nativeResult":
                app.router.deliver(message.get("id"),message.get("reply"))
                continue
            if message.get("op")=="shutdown":
                break
            try:
                response=app.command(message)
                if message.get("op")=="nativeChoice":
                    response["choiceReply"]=message["link"]
                if message.get("op") not in ("host","nativeTelegramMessage","nativeTelegramLink"):
                    send(dict(response,state=app.state(),nativeStop=app.stop_binding(),
                              nativeScope={"scope":source_tag(app.src),"model":model_tag(app)}))
            except (Denied,ValueError,TypeError,KeyError) as exc:
                send({"error":readable_error(exc),**({"choiceReply":message.get("link")} if message.get("op")=="nativeChoice" else {})})
            except (sqlite3.Error,OSError) as exc:
                app.fail(exc)
                send({"error":"Mất khả năng lưu. Đã khóa mở mới.",**({"choiceReply":message.get("link")} if message.get("op")=="nativeChoice" else {})})
    finally:
        stop.set()
        reader.join(timeout=.4)
        app.close()
        os.close(fd)
    return 0


def main():
    os.umask(0o077)
    if sys.argv[1:]==["--smoke"]:
        with tempfile.TemporaryDirectory() as folder:
            d=Path(folder).resolve()
            engine=App(d/"test",d/"exchange",offline=True,proof=receipt())
            engine.tick()
            state=engine.state()
            assert not state["safety"]["enabled"] and state["view"]=="activity"
            from engine.lab import LAB,discovery
            from engine.safety import Safety
            if receipt():
                assert LAB==Path(__file__).resolve().parents[2]/"MacOS"/"trace-lab"
            rows=[[i*60,120,122,119,121,3,1,50,120,1] for i in range(256)]
            test=discovery("return bars.map(b=>b[4]-b[1]);",rows,formula_values=[1]*len(rows))
            assert test["equivalent"] and test["positive"]==256 and not test["deployable"]
            engine.control.halt()
            saved=engine.j.checkpoint()
            assert engine.j.verify_backup(saved,drill=True) and "emergency" in Safety(engine.j).data["locks"]
            assert not list((d/"exchange").glob("*intent*"))
            engine.close()
            send(dict(ok=True,receipt=bool(receipt())))
            return 0
    if len(sys.argv)==3 and sys.argv[1]=="--fixture":
        base=plain(sys.argv[2])
        if not (base/"isolated-test").is_file() or not (base/"exchange").is_dir():
            return 3
        return serve(base/"test",base/"exchange",True)
    if sys.argv[1:]:
        return 3
    return serve(APP_HOME,EXCHANGE,False)


if __name__=="__main__":
    try:
        sys.exit(main())
    except BrokenPipeError:
        sys.exit(0)
    except Exception as exc:
        send(dict(fatal="Không khởi động được TRACE. Kiểm tra lưu trữ và trạng thái bảo vệ.",kind=type(exc).__name__))
        sys.exit(1)
