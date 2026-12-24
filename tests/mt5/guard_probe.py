"""Compile the EA event bodies with a deterministic in-memory broker for fault injection.

Only syntax differences (arrays, casts, property/input declarations) are adapted.
These tests do not claim to be a MetaTrader runtime, and never open a terminal.
"""
from pathlib import Path
import sys, subprocess, re
root=Path(__file__).resolve().parents[2]
w=root/".work/mt5"
src=root/"apps/mt5/terminal"
assert w.resolve()==w and src.resolve()==src
w.mkdir(parents=True,exist_ok=True)
common=(src/"TraceCommon.mqh").read_text()
guard=(src/"TraceGuard.mq5").read_text().replace('#include "TraceManage.mqh"',(src/"TraceManage.mqh").read_text())
text=common+"\n"+re.sub(r'^#property.*$|^#include "TraceCommon.mqh"$',"",guard,flags=re.M)
text=text.replace("input bool ","bool ").replace("string &fields[]","vector<string> &fields")
text=re.sub(r"\buchar data\[\],key\[\],(\w+)\[\];",r"vector<uchar> data,key,\1;",text)
text=text.replace("string r[],chosen;","vector<string> r; string chosen;")
text=re.sub(r"\bstring (\w+)\[\];",r"vector<string> \1;",text)
text=re.sub(r"\(string\)((?:\(int\))?\w+(?:\(ACCOUNT_LOGIN\))?)",r"toText(\1)",text)
text=re.sub(r'^(#define TRACE_(?:DIR|VERSION)) ("[^"]*")',r"\1 string(\2)",text,flags=re.M)
assert "[]" not in text and "(string)" not in text
for target in ("guard-body.hpp","guard-probe"):
    assert (w/target).resolve()==w/target
(w/"guard-body.hpp").write_text(text)
subprocess.run(["xcrun","clang++","-std=c++17","-Wall","-Werror","-O1","-I",str(src),"-I",str(w),
                str(root/"tests/mt5/terminal_stub.cpp"),"-o",str(w/"guard-probe")],check=True)
scenarios=["learn_book","learn_book_sl","learn_book_hand","learn_book_expert","learn_book_netting","quick_drop","learn_gap","learn_size_refresh","learn_size_repeat","learn_size_better","learn_size_worse","learn_size_far","learn_size_spread","learn_size","learn_size_low","learn_size_high","learn_size_other","learn","learn_release","learn_larger","learn_restart","learn_other","prearm_reconnect","prearm_reinit","disabled","real","wrong","duplicate","normal","invalid","slow","partial","unknown","missing_sl",
           "drawdown","daily","gap","flat_gap","restart","corrupt","foreign","manual_stop","io","slip","tighten","loosen","wrong_volume","stale_edit","reduce","timed_exit",
           "deleted_state","damaged_state","snapshot","stale_intent","late_fill","lost_fill_ack",
           "close_partial","close_denied","disabled_close","disk_liquidation","cash_lock","no_history","reordered_deal","lagged_position","split_ack","cancel_race","outside_order","near_close","near_rollover",
           "lost_stop_partial","stop_restored","stop_reboot","sl_wider","sl_reverted","sl_tighter","lost_close_permission",
           "sell_sl_tighter","sell_sl_wider","sell_sl_reverted","sell_netting_stop","netting_manual","netting_increase","old_journal",
           "m5","m5_restart","invalid_frame","insufficient_rr","lost_tp","missing_tp","extend_tp","near_tp","no_tp","partial_adjust","bad_extend"]
for item in sys.argv[1:] or scenarios:
    r=subprocess.run([str(w/"guard-probe"),item],capture_output=True,text=True,timeout=5,check=False)
    if r.returncode:
        print("Guard simulation",item,"failed",r.returncode,r.stderr[:320],r.stdout[:150])
        sys.exit(1)
print("EA event simulation OK",len(sys.argv[1:] or scenarios),"scenarios")
