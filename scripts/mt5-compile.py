"""Build TRACE programs with the installed MetaEditor. Only the reader can be staged."""
import argparse
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
PREFIX = Path.home() / "Library/Application Support/net.metaquotes.wine.metatrader5"
WINE = Path("/Applications/MetaTrader 5.app/Contents/SharedSupport/wine/bin/wine")
TERMINAL = PREFIX / "drive_c/Program Files/MetaTrader 5"
SRC = ROOT / "apps/mt5/terminal"
BUILD = ROOT / ".work/mt5/compile"
KINDS = {"TraceReader": "Services", "TraceCalendar": "Services", "TraceGuard": "Experts", "TraceChecks": "Scripts"}


def windows(p):
    return "Z:" + str(p).replace("/", "\\")


def compile_program(name):
    source = SRC / (name + ".mq5")
    if not source.is_file() or source.resolve() != source:
        raise SystemExit("Thiếu mã nguồn " + name)
    if name in ("TraceReader","TraceCalendar"):
        text = source.read_text() + (SRC / "TraceCommon.mqh").read_text()
        if re.search(r"(?i)OrderSend|CTrade|WebRequest|#import|TRADE_ACTION_|SocketCreate", text):
            raise SystemExit("Từ chối đường giao dịch hoặc kết nối ngoài trong bộ đọc")
    if BUILD.resolve() != BUILD:
        raise SystemExit("Đường dẫn dựng không an toàn")
    BUILD.mkdir(parents=True, exist_ok=True)
    folder = BUILD / KINDS[name]
    if folder.resolve() != folder:
        raise SystemExit("Không theo liên kết")
    folder.mkdir(exist_ok=True)
    for f in [source, *SRC.glob("*.mqh")]:
        target = folder / f.name
        if target.is_symlink() or f.is_symlink():
            raise SystemExit("Không theo liên kết")
        target.write_bytes(f.read_bytes())
    log = folder / (name + ".log")
    binary = folder / (name + ".ex5")
    for p in [log, binary]:
        if p.exists() and not p.is_symlink():
            p.unlink()
        elif p.is_symlink():
            raise SystemExit("Không theo liên kết")
    env = dict(os.environ, WINEPREFIX=str(PREFIX), WINEDEBUG="-all")
    proc = subprocess.Popen([str(WINE), str(TERMINAL / "MetaEditor64.exe"),
        "/compile:" + windows(folder / source.name), "/log:" + windows(log),
        "/inc:" + windows(TERMINAL / "MQL5")], env=env, cwd=TERMINAL,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    output = ""
    for _ in range(120):
        time.sleep(0.25)
        if log.exists():
            data = log.read_bytes()
            output = data.decode("utf-16" if data.startswith(b"\xff\xfe") else
                                 "utf-16-le" if b"\0" in data else "utf-8", errors="replace")
            if re.search(r"(?i)Result:|error[s]?,\s*\d+\s*warning",output):
                break
        if proc.poll() is not None and proc.returncode not in (0,1):
            break
    try:
        code = proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        code = None
    print(name, "MetaEditor exit", code)
    for line in output.splitlines():
        if re.search(r"(?i)(error|warning|result:)", line):
            print(line.split("\\")[-1].replace(str(ROOT), ".")[:350])
    if not (binary.is_file() and binary.stat().st_size > 512 and
            re.search(r"\b0 errors?,\s*0 warnings?", output, re.I)):
        raise SystemExit("Chưa biên dịch sạch " + name)
    print(name, binary.stat().st_size, "bytes")
    return binary


def install_reader(binary):
    location = TERMINAL / "MQL5/Services"
    dest = location / binary.name
    if binary.name != "TraceReader.ex5" or dest.resolve() != dest or dest.is_symlink():
        raise SystemExit("Đích không an toàn")
    stamp = BUILD / "reader-installed.sha256"
    digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    if dest.exists() and digest(dest) != digest(binary):
        if not stamp.is_file() or digest(dest) != stamp.read_text().strip():
            raise SystemExit("Đã có bộ đọc khác. Giữ nguyên.")
    tmp = dest.with_suffix(".trace-new")
    with tmp.open("xb") as f:
        f.write(binary.read_bytes())
    os.replace(tmp, dest)
    assert digest(dest) == digest(binary)
    stamp.write_text(digest(dest))
    print("Đã chép đúng bộ đọc vào MQL5/Services. Chưa xác nhận đang chạy.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("name", choices=KINDS)
    parser.add_argument("--stage-reader", action="store_true")
    args = parser.parse_args()
    if not WINE.is_file() or not (TERMINAL / "MetaEditor64.exe").is_file():
        sys.exit("Chưa tìm thấy MetaEditor của MT5 trên Mac")
    out = compile_program(args.name)
    if args.stage_reader:
        install_reader(out)
