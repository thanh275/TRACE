"""Bounded offline smoke test for the installed Qwen, using artificial observations."""
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"apps/mt5"),str(ROOT/"tests/mt5")]
from engine import qwen
from engine.learning import formula
from sample import series
from engine.safeio import canonical

if __name__=="__main__":
    rows=list(series(420))
    p=qwen.experiment("Kiểm tra sức bật giá theo biên độ ba nến. Đây là dữ liệu giả lập.",rows)
    f=formula(p["formula"],rows) if p["formula_valid"] else []
    r=p.get("lab",{})
    print(canonical({"model":p["metrics"]["model"],"seconds":p["metrics"]["wall"],"tokens":p["metrics"]["tokens"],
                   "formula_rows":len(f),"sandbox_rows":r.get("count",0),"granted":r.get("deployable",False),
                   "rejected":[x["errors"] for x in p["attempts"]]}))
    if not f or not r or r["deployable"]:
        sys.exit(1)
