"""Create and recheck the ad-hoc signed Mac pilot. No market snapshots in the archive."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED
import hashlib
import json
import os
import subprocess
import sys

root = Path(__file__).resolve().parents[1]
os.chdir(root)
app = Path('dist/M3-Build2/TRACE-M3.app')
proof = Path('evidence/m3')
output = Path('dist/TRACE_M3_Mac_20261220.zip')
records = json.loads((proof/'TRACE_M3.json').read_text())['runs']
if not records or any(not r['endUTC'] or r['status'] in ('RUNNING','START') for r in records):
    sys.exit('Finish all selected runs before packaging')
subprocess.run(['shasum','-a','256','-c',proof/'v2.sha256'],check=True)
subprocess.run(['node','tests/integration/m3-report.mjs'],check=True)
files = {p: str(p.relative_to(app.parent)) for p in app.rglob('*') if p.is_file() and p.name!='.DS_Store'}
for name in ('TRACE_M3.html','TRACE_M3.json','v1.sha256','v2.sha256','synthetic.txt','bridge.txt','trades.txt','checks.txt','report.txt'):
    files[proof/name]=name
files[Path('TRACE_M3.md')]='TRACE_M3.md'
if len(set(files.values())) != len(files) or any(x.is_symlink() for x in files):
    sys.exit('Invalid package contents')
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
with TemporaryDirectory(dir='.work') as tmp:
    archive=Path(tmp)/output.name
    folder=Path(tmp)/'verify'
    with ZipFile(archive,'w',compression=ZIP_DEFLATED) as z:
        for f,name in files.items():
            z.write(f,'TRACE_M3/'+name)
        z.writestr('TRACE_M3/SHA256SUMS.txt',''.join(sha(p)+'  '+name+'\n' for p,name in files.items()))
    subprocess.run(['ditto','-x','-k',archive,folder],check=True)
    extracted=folder/'TRACE_M3'
    for p,name in files.items():
        if sha(extracted/name)!=sha(p):
            sys.exit('Failed checksum '+name)
    target=extracted/'TRACE-M3.app'
    subprocess.run(['codesign','--verify','--deep','--strict',target],check=True)
    subprocess.run([sys.executable,'tests/integration/m3.py'],env={**os.environ,'TRACE_M3_BUNDLE':str(target)},check=True)
    if output.exists():
        sys.exit('Archive already exists, use a new version')
    archive.rename(output)
print(output,output.stat().st_size,sha(output))
