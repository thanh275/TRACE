"""Assemble a minimal signed, local-only bundle. Never copy a market, account or old service."""
import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
import plistlib
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time

ROOT=Path(__file__).resolve().parents[1]
APP=ROOT/"apps/mt5"
WORK=ROOT/".work/mt5"
DIST=ROOT/"dist/MT5"
PY="/usr/bin/python3"
IDENTIFIER="local.trace.mt5"

def check(p):
    if p.is_symlink() or p.resolve()!=p or ROOT not in p.parents:
        raise SystemExit("Đường dẫn không hợp lệ.")
    return p

def call(args,**kwargs):
    return subprocess.run(list(map(str,args)),cwd=ROOT,check=True,**kwargs)

def hashes(path):
    return hashlib.sha256(check(path).read_bytes()).hexdigest()

def copy(f,dest):
    check(dest.parent).mkdir(exist_ok=True,parents=True)
    shutil.copyfile(check(f),check(dest))

def compile_program(name,folder):
    path=WORK/"compile"/folder
    target=path/(name+".ex5")
    log=path/(name+".log")
    files=[APP/"terminal"/(name+".mq5"),APP/"terminal"/"TraceCommon.mqh"]
    if name=="TraceGuard":
        files.extend([APP/"terminal/TraceGate.mqh",APP/"terminal/TraceManage.mqh"])
    same=target.exists() and log.exists() and all((path/f.name).exists() and hashes(path/f.name)==hashes(f) for f in files)
    if not same or not re.search("0 errors, 0 warnings",log.read_bytes().decode("utf-16",errors="ignore")):
        call([PY,"-ISB","scripts/mt5-compile.py",name])
    if not target.is_file() or target.stat().st_size<=512:
        raise SystemExit("Chưa có EX5.")
    return target

def tests():
    call(["node","--check",APP/"ui/app.js"])
    call(["node","--check",APP/"ui/locale.js"])
    call(["bash","scripts/mt5-lab.sh"])
    call(["xcrun","clang++","-std=c++17","-Wall","-Werror","-O2","tests/mt5/gate.cpp","-o",check(WORK/"gate")])
    call([WORK/"gate"])
    call([PY,"-ISB","tests/mt5/reader_probe.py"])
    call([PY,"-ISB","tests/mt5/calendar_probe.py"])
    call([PY,"-ISB","tests/mt5/guard_probe.py"])
    run=call([PY,"-ISB","tests/mt5/wire_probe.py"],stdout=subprocess.PIPE,text=True,timeout=100)
    proof=json.loads(run.stdout)
    cases=proof.get("cases",[])
    if proof.get("scope")!="simulated-terminal" or len(cases)!=len(set(cases)) or set(cases)!={
       "learn","learn_frames","learn_size","normal","partial","reject","lost_sl","lost_tp","frame_m5","frame_m15","frame_m30","frame_h1","improve","adverse","threshold","offline","denied","chat","expired"}:
        raise SystemExit("Thiếu bằng chứng vòng đời yêu cầu.")
    print("Python / EA simulated round trips OK",len(cases),"cases")
    call(["xcrun","swiftc","-parse-as-library","-module-cache-path",WORK/"swift",APP/"mac/Emergency.swift",APP/"mac/TerminalProgram.swift",
          ROOT/"tests/mt5/EmergencyTest.swift","-o",check(WORK/"emergency-test")])
    call([WORK/"emergency-test"])
    cloud=[APP/"mac"/(x+".swift") for x in ("Accounts","Identity","Loopback","CloudTransport","TelegramTransport")]
    call(["xcrun","swiftc","-parse-as-library","-swift-version","5","-warnings-as-errors",
          "-module-cache-path",WORK/"swift","-target","arm64-apple-macos13.0",*cloud,
          ROOT/"tests/mt5/CloudTest.swift","-o",check(WORK/"cloud-test")])
    call([WORK/"cloud-test"])
    proc=subprocess.run([PY,"-ISB","tests/mt5/run.py"],cwd=ROOT,check=False,stderr=subprocess.PIPE,text=True)
    if proc.returncode:
        print(proc.stderr[-12000:],file=sys.stderr)
        raise SystemExit(proc.returncode)
    print(proc.stderr.strip())
    return int(re.search("Ran ([0-9]+) tests",proc.stderr).group(1)),proof

def source_stamp():
    files=[ROOT/"scripts/mt5-bundle.py",ROOT/"apps/desktop/mac/Info.plist",ROOT/"apps/desktop/src-tauri/icons/AppIcon.icns"]
    for group,patterns in [("engine",("*.py",)),("mac",("*.swift","lab.c")),("ui",("index.html","style.css","app.js","locale.js")),
                           ("terminal",("*.mq5","*.mqh","*.java"))]:
        for pattern in patterns:
            files.extend(check(APP/group).glob(pattern))
    return hashlib.sha256(json.dumps({str(p.relative_to(ROOT)):hashes(p) for p in files},sort_keys=True).encode()).hexdigest()


def assert_bundle(path,identifier):
    check(path)
    with check(path/"Contents/Info.plist").open("rb") as f:
        if plistlib.load(f).get("CFBundleIdentifier")!=identifier:
            raise SystemExit("Đã có ứng dụng khác tại đích.")


def replace_app(app,dest,identifier):
    check(app)
    check(dest)
    assert_bundle(app,identifier)
    if not dest.exists():
        app.rename(dest)
        return
    assert_bundle(dest,identifier)
    backup=check(WORK/(dest.stem+"-previous.app"))
    if backup.exists():
        assert_bundle(backup,identifier)
        shutil.rmtree(backup)
    dest.rename(backup)
    try:
        app.rename(dest)
    except Exception:
        backup.rename(dest)
        raise


@contextmanager
def stopped_engine(lock):
    if lock.is_symlink() or lock.resolve()!=lock:
        raise SystemExit("Không xác minh được khóa TRACE.")
    if not lock.exists():
        yield
        return
    if not lock.is_file() or lock.stat().st_nlink!=1:
        raise SystemExit("Tệp khóa TRACE không hợp lệ.")
    with lock.open("rb") as f:
        try:
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("TRACE đang hoạt động. Bản mới đã dựng riêng, chưa thay ứng dụng.") from None
        yield


def install_staged():
    app=check(WORK/"TRACE-staged.app")
    assert_bundle(app,IDENTIFIER)
    call(["codesign","--verify","--deep","--strict",app])
    receipt=json.loads(check(app/"Contents/Resources/acceptance.json").read_bytes())
    if receipt.get("source")!=source_stamp():
        raise SystemExit("Mã nguồn đã thay đổi. Cần dựng lại bản chờ.")
    dest=check(DIST/"TRACE.app")
    lock=Path.home()/"Library/Application Support"/IDENTIFIER/"instance.lock"
    with stopped_engine(lock):
        replace_app(app,dest,IDENTIFIER)
        call(["codesign","--verify","--deep","--strict",dest])
    print("Đã cập nhật",dest.relative_to(ROOT))


def build(qa,stage=False):
    initial=source_stamp()
    for p in [WORK,DIST,WORK/"swift"]:
        check(p).mkdir(parents=True,exist_ok=True)
    reader=compile_program("TraceReader","Services")
    calendar=compile_program("TraceCalendar","Services")
    guard=compile_program("TraceGuard","Experts")
    passed,wire=tests()
    name="TRACE-MT5-QA" if qa else "TRACE"
    destination=check(WORK/("TRACE-MT5-QA.app" if qa else "TRACE-staged.app"))
    with tempfile.TemporaryDirectory(dir=WORK,prefix="bundle-") as work:
        app=Path(work)/(name+".app")
        contents=app/"Contents"
        mac=contents/"MacOS"
        res=contents/"Resources"
        mac.mkdir(parents=True)
        res.mkdir()
        with (ROOT/"apps/desktop/mac/Info.plist").open("rb") as f:
            info=plistlib.load(f)
        info.update(CFBundleIdentifier=IDENTIFIER+(".qa" if qa else ""),CFBundleName=name,CFBundleDisplayName=name,
                    CFBundleShortVersionString="1.0.0",CFBundleVersion="2320",CFBundleExecutable="TRACE",
                    LSMinimumSystemVersion="13.0",NSHighResolutionCapable=True)
        with (contents/"Info.plist").open("wb") as f:
            plistlib.dump(info,f)
        sources=[APP/"mac/Host.swift",APP/"mac/Emergency.swift",APP/"mac/TerminalProgram.swift",
                 *[APP/"mac"/(s+".swift") for s in ("CloudTransport","Identity","Loopback","Accounts","ModelPanel","TelegramTransport","TelegramPanel")]]
        if qa:
            sources.extend(["-DTRACE_QA",ROOT/"tests/mt5/QA.swift"])
        call(["xcrun","swiftc","-Onone" if qa else "-O","-parse-as-library","-warnings-as-errors","-module-cache-path",WORK/"swift",
              "-target","arm64-apple-macos13.0","-swift-version","5",*sources,"-o",mac/"TRACE"])
        copy(WORK/"trace-lab",mac/"trace-lab")
        (mac/"trace-lab").chmod(0o755)
        copy(ROOT/"apps/desktop/src-tauri/icons/AppIcon.icns",res/"AppIcon.icns")
        for name in ("index.html","style.css","app.js","locale.js"):
            copy(APP/"ui"/name,res/"ui"/name)
        for name in ("__init__","app","chat","comparison","contextpack","live_context","forward","frames","history","hypothesis","journal","lab","learning","ledger","library","main","market","meter","multiframe","providers",
                     "reference","micro","economy","macro","bulletin","desk","evolution","qwen","quotes","replay","reports","research","news","proposals","safeio","safety","sizing","snapshots","terminal","telegram","recovery","provision","trade_review","demo_learning",
                     "demo_frames","demo_context","mt5_link","assistant","reflex","experience","oversight","compact","adaptation",
                     "indicators","council","exit_lab","planning","observatory","execution"):
            copy(APP/"engine"/(name+".py"),res/"engine"/(name+".py"))
        copy(APP/"terminal/TraceReference.java",res/"terminal/TraceReference.java")
        for source in ("TraceReader.mq5","TraceCalendar.mq5","TraceGuard.mq5","TraceCommon.mqh","TraceGate.mqh","TraceManage.mqh"):
            copy(APP/"terminal"/source,res/"terminal"/source)
        for program in [reader,guard,calendar]:
            copy(program,res/"terminal"/program.name)
        # Explicit, one-install handover. Only an opaque scope digest is bundled.
        scope=os.environ.get("TRACE_DEMO_RESUME_SCOPE")
        if scope and stage and not qa:
            if not re.fullmatch("[a-f0-9]{64}",scope):
                raise SystemExit("Phạm vi tiếp tục Demo không hợp lệ.")
            (res/"demo-resume").write_text(scope,encoding="ascii")
            if os.environ.get("TRACE_DEMO_AUTO_LOT")=="1":
                (res/"demo-sizing").write_text(scope,encoding="ascii")
            volume=os.environ.get("TRACE_VOLUME_REVIEW")
            if volume:
                if not re.fullmatch("[a-f0-9]{64}",volume):
                    raise SystemExit("Phạm vi đối chiếu tick không hợp lệ.")
                (res/"volume-review").write_text(volume,encoding="ascii")
            gap=os.environ.get("TRACE_OWNER_GAP_RELEASE")
            if gap:
                if not re.fullmatch("[a-f0-9]{64}",gap):
                    raise SystemExit("Thiếu mã xác nhận sự cố MT5.")
                (res/"owner-gap-release").write_text(gap,encoding="ascii")
            release=os.environ.get("TRACE_OWNER_STOP_RELEASE")
            if release:
                if not re.fullmatch("[a-f0-9]{64}",release):
                    raise SystemExit("Phạm vi mở lại phiên không hợp lệ.")
                (res/"owner-stop-release").write_text(release,encoding="ascii")
        proof={str(p.relative_to(res)):hashes(p) for p in res.rglob("*") if p.is_file()}
        call(["codesign","--force","-s","-",mac/"trace-lab"])
        lab=hashes(mac/"trace-lab")
        content=hashlib.sha256(json.dumps(proof,sort_keys=True).encode()).hexdigest()
        check_data=content+lab+json.dumps(wire,sort_keys=True)
        stamp=dict(protection=hashlib.sha256(check_data.encode()).hexdigest(),tests=passed,lab=lab,wire=wire,
                   terminal_local_only=True,compiled=True,build_time=int(time.time()),files=proof,source=initial)
        (res/"acceptance.json").write_text(json.dumps(stamp,sort_keys=True))
        call(["codesign","--force","-s","-",app])
        call(["codesign","--verify","--deep","--strict",app])
        call(["plutil","-lint",contents/"Info.plist"])
        result=call([PY,"-ISB",res/"engine/main.py","--smoke"],stdout=subprocess.PIPE,text=True)
        if json.loads(result.stdout)!={"ok":True,"receipt":True}:
            raise SystemExit("Smoke test không hợp lệ.")
        if initial!=source_stamp():
            raise SystemExit("Mã nguồn đã thay đổi trong lúc dựng.")
        replace_app(app,destination,info["CFBundleIdentifier"])
    call(["codesign","--verify","--deep","--strict",destination])
    print("Đã dựng",destination.relative_to(ROOT))
    if not qa and not stage:
        install_staged()


if __name__=="__main__":
    p=argparse.ArgumentParser()
    mode=p.add_mutually_exclusive_group()
    mode.add_argument("--qa",action="store_true")
    mode.add_argument("--stage",action="store_true")
    mode.add_argument("--install-staged",action="store_true")
    args=p.parse_args()
    if args.install_staged:
        install_staged()
    else:
        build(args.qa,args.stage)
