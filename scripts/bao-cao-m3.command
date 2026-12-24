#!/bin/bash
# Local-only preview of the most recent M3 trials.
set -euo pipefail
cd "$(dirname "$0")/.."
python3 - <<'PY'
from pathlib import Path
import sys,json
from datetime import datetime
sys.path.insert(0,'scripts')
from report_m3 import CHECKS,render
starts=[]
for path in CHECKS.glob('*.json'):
    row=json.loads(path.read_text())
    if row.get('endUTC') and row.get('status') not in ('START','RUNNING'):
        starts.append(row['startUTC'])
if not starts:
    sys.exit('Chưa có lượt M3 kết thúc. Kiểm tra Nhật ký sau khi dừng.')
out=CHECKS.parent/'Reports'/datetime.now().strftime('%Y%m%d-%H%M%S-%f')
render(sorted(starts)[-6:],out)
print('Mở báo cáo bằng Finder tại',out/'TRACE_M3.html')
PY
