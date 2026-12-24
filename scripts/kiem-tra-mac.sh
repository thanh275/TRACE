#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
echo "TRACE • Tự kiểm tra trên Mac. Vui lòng chờ các cửa sổ thử tự đóng."
python3 - <<'PY'
from pathlib import Path
import subprocess,json,html,sys
app=Path('dist/Build6/TRACE.app/Contents/MacOS/TRACE')
p=subprocess.Popen([app,'--self-test'])
root=Path('.work/ui-'+str(p.pid))
try:rc=p.wait(timeout=95)
except subprocess.TimeoutExpired:
    p.terminate()
    raise SystemExit('TRACE • Quá thời gian kiểm tra. Gửi lại dòng này.')
r=root/'M2/result.jsonl'
if rc or not r.exists():raise SystemExit('TRACE • Chưa nhận được kết quả. Mã '+str(rc))
lines=[json.loads(l) for l in r.read_text().splitlines()]
print(lines[-2:])
if not any(l.get('ok') for l in lines) or not lines[-1].get('quit'):raise SystemExit('TRACE • Chưa đạt')
expected=json.loads(Path('tests/fixtures/gold.json').read_text())['expected']['basis']
for x in lines:
    if 'basis' in x:assert x['values']==list(expected[x['basis']]['at_300s'].values())
reports=root/'Reports'
assert json.loads(next(reports.glob('*.json')).read_text())==json.loads(html.unescape(next(reports.glob('*.html')).read_text().split('<pre>')[1].split('</pre>')[0]))
subprocess.run([sys.executable,'tests/integration/verify_mac.py',root],check=True)
print('TRACE • Kiểm tra Mac đạt')
PY
