"""Untrusted discoveries stop here. Only numbers from the assigned training rows return."""
import json
import math
from pathlib import Path
import subprocess
import time
import threading
import ctypes
import os
from .safeio import canonical, plain
from . import frames

LAB = Path(__file__).resolve().parents[2] / "MacOS" / "trace-lab"
if not LAB.exists():
    LAB = Path(__file__).resolve().parents[3] / ".work" / "mt5" / "trace-lab"


class LabError(ValueError):
    pass


def rss(pid):
    # PROC_PIDTASKINFO. The first two uint64 fields are virtual and resident size.
    lib=ctypes.CDLL("/usr/lib/libproc.dylib")
    block=(ctypes.c_uint64*24)()
    n=lib.proc_pidinfo(pid,4,0,ctypes.byref(block),ctypes.sizeof(block))
    return block[1] if n>=16 else None


def trial(code, rows, *, timeout=3.5, binary=LAB, cancelled=lambda:False):
    if not isinstance(code,str) or not code.strip() or "\0" in code or \
       not 1<=len(rows)<=8192 or any(len(row)!=10 for row in rows):
        raise LabError("Đầu vào thí nghiệm không hợp lệ.")
    program=code.encode("utf-8")
    data=canonical(rows).encode()
    if len(program)>16384 or len(data)>2000000:
        raise LabError("Vượt giới hạn thí nghiệm.")
    binary=plain(binary)
    if not binary.is_file():
        raise LabError("Chưa có phòng thử cách ly.")
    packet=("%d %d %d\n"%(len(program),len(data),len(rows))).encode()+program+data
    if cancelled():
        raise LabError("Nhiệm vụ đã hủy.")
    start=time.monotonic()
    with subprocess.Popen([str(binary)],cwd="/",env={"LANG":"C"},stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,close_fds=True) as proc:
        # Keep a single communicate() call. Retrying a timed-out write with None may
        # drop its unsent tail on macOS Python 3.9 and leave both pipes waiting.
        finished=threading.Event()
        reason=[]
        def supervise():
            while not finished.wait(.035):
                mem=rss(proc.pid)
                if cancelled():
                    reason.append("Nhiệm vụ đã hủy.")
                elif mem is not None and mem>256*1024**2:
                    reason.append("Mã thử vượt giới hạn bộ nhớ.")
                if reason:
                    proc.kill()
                    return
        watcher=threading.Thread(target=supervise,name="lab-watch",daemon=True)
        watcher.start()
        try:
            raw,_=proc.communicate(packet,timeout=max(.001,timeout-(time.monotonic()-start)))
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
            raise LabError("Đã dừng mã thử vì hết thời gian.") from None
        finally:
            finished.set()
            watcher.join(timeout=.15)
        if reason:
            raise LabError(reason[0])
        if proc.returncode!=0:
            raise LabError({64:"Đầu vào không hợp lệ.",65:"Dữ liệu không hợp lệ.",66:"Sai cú pháp mã thử.",
                67:"Mã thử yêu cầu chức năng không có hoặc không trả đúng độ dài.",68:"Mã thử không trả số hữu hạn."}
                .get(proc.returncode,"Phòng thử từ chối chạy hoặc đã bị giới hạn tài nguyên."))
    result=[float(x) for x in raw.splitlines()]
    if len(result)!=len(rows) or not all(math.isfinite(v) and abs(v)<=1e6 for v in result):
        raise LabError("Kết quả không hợp lệ.")
    return result


def discovery(code, train, cancelled=lambda:False,formula_values=None):
    """Check prefix invariance with historical training bars ONLY. Never grant deployment."""
    rows=[row[:10] for row in train[-2048:]]
    if len(rows)<128:
        raise LabError("Chưa có đủ mẫu học.")
    output=trial(code,rows,cancelled=cancelled)
    for n in (len(rows)//2,len(rows)*4//5,len(rows)-1):
        sample=trial(code,rows[:n],cancelled=cancelled)
        if any(abs(a-b)>1e-8 for a,b in zip(sample,output)):
            raise LabError("Tín hiệu phụ thuộc tương lai hoặc không tái lập được.")
    # Compare the JS output to the supported formula only over their shared post-warmup.
    # The diagnostic is a directional research measure, never a verified trading return.
    equivalent=None
    discrepancy=None
    if formula_values is not None and len(formula_values)>=len(rows):
        expected=formula_values[-len(rows):]
        errors=[i for i in range(120,len(rows)) if abs(output[i]-expected[i])>1e-6*max(1,abs(expected[i]))]
        equivalent=not errors
        if errors:
            i=errors[0]
            discrepancy=dict(total=len(errors),compared=len(rows)-120,first=i,
                             actual=round(output[i],8),expected=round(expected[i],8))
    effect=[]
    for i in range(120,len(rows)-4,4):
        if rows[i+4][0]-rows[i][0]!=4*frames.seconds(train[-1]) or not output[i] or rows[i][9]<=0:
            continue
        direction=1 if output[i]>0 else -1
        effect.append(direction*(rows[i+4][1]-rows[i+1][1])/rows[i][9])
    n=len(effect)
    summary=dict(n=n,aligned=sum(x>0 for x in effect),mean_atr=round(sum(effect)/n,6) if n else None)
    return dict(count=len(rows),positive=sum(v>0 for v in output),negative=sum(v<0 for v in output),
                diagnostic=summary,equivalent=equivalent,discrepancy=discrepancy,last=output[-1],scope="training",deployable=False)
