"""Package a single integrated Mac release after QA. Never repack an earlier release."""
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
from tempfile import TemporaryDirectory
from subprocess import run
from hashlib import sha256
from urllib.parse import unquote,urlsplit
import re
root=Path('dist')
import argparse
args=argparse.ArgumentParser()
args.add_argument('--check-only',action='store_true',help='verify in a temporary directory without publishing a ZIP')
flags=args.parse_args()
temporary=TemporaryDirectory() if flags.check_only else None
if temporary:
    root=Path(temporary.name)
name='TRACE_Integrated_Mac'
target=root/(name+'.zip')
members={}
release=Path('dist/Integrated')
assert (release/'TRACE.app/Contents/MacOS/trace-feed').is_file()
assert (release/'TRACE-Vault.app/Contents/MacOS/TRACE-Vault').is_file()
for p in [release/'TRACE.app',release/'TRACE-Vault.app',Path('tests/fixtures')]:
    for f in (sorted(p.rglob('*')) if p.is_dir() else [p]):
        if f.is_file() and f.name!='.DS_Store':
            key=str(f.relative_to(release) if release in f.parents else f)
            members[key]=f
def digest(f):return sha256(f.read_bytes()).hexdigest()
with ZipFile(target,'x',compression=ZIP_DEFLATED,compresslevel=7) as z:
    for key,f in members.items():z.write(f,name+'/'+key)
    z.writestr(name+'/SHA256SUMS.txt',''.join(digest(f)+'  '+key+'\n' for key,f in members.items()))
    assert z.testzip() is None
with TemporaryDirectory() as d:
    run(['ditto','-x','-k',target,d],check=True)
    extracted=Path(d)/name
    for key,f in members.items():
        assert digest(extracted/key)==digest(f)
        if key.endswith('.md'):
            for path in re.findall(r'\]\(([^)]+)\)',f.read_text()):
                link=urlsplit(path)
                if link.scheme=='https' and link.hostname:
                    continue
                local=((extracted/key).parent/unquote(link.path)).resolve()
                assert not link.scheme and local.is_relative_to(extracted.resolve()) and local.exists(),path
    run(['codesign','--verify','--strict','--deep',extracted/'TRACE.app'],check=True)
    run(['codesign','--verify','--strict','--deep',extracted/'TRACE-Vault.app'],check=True)
    run([extracted/'TRACE-Vault.app/Contents/MacOS/TRACE-Vault','--test'],check=True)
    result=run([extracted/'TRACE.app/Contents/MacOS/trace-core',Path(d)/'check'],input='{"v":1,"op":"init"}\n{"v":1,"op":"quit"}\n',capture_output=True,text=True,check=True)
    assert '"offline":true' in result.stdout and '"closed":true' in result.stdout
    import json
    requests=[dict(v=1,op='open',gen=0,id='M')]+[dict(v=1,op='view',gen=1,basis='mid',at=t) for t in [60000,63000,120000]]+[dict(v=1,op='quit')]
    run(['codesign','--verify','--strict','--deep',extracted/'TRACE-Vault.app'],check=True)
    run([extracted/'TRACE-Vault.app/Contents/MacOS/TRACE-Vault','--test'],check=True)
    result=run([extracted/'TRACE.app/Contents/MacOS/trace-core',Path(d)/'market'],input=''.join(json.dumps(a)+'\n' for a in requests),capture_output=True,text=True,check=True)
    rows=[json.loads(x) for x in result.stdout.splitlines()]
    assert rows[1]['frame']['market']['bids']==[] and rows[2]['frame']['market']['ready']
    assert len(rows[3]['frame']['bars'])==120 and rows[3]['frame']['market']['matched']==468 and rows[4]['closed']
    import os
    run(['python3','tests/integration/channels.py'],check=True,env={**os.environ,'TRACE_TEST_CORE':str(extracted/'TRACE.app/Contents/MacOS/trace-core')})
    run(['python3','tests/integration/labels.py'],check=True,env={**os.environ,'TRACE_TEST_CORE':str(extracted/'TRACE.app/Contents/MacOS/trace-core')})
    run(['python3','tests/integration/paths.py'],check=True,env={**os.environ,'TRACE_TEST_CORE':str(extracted/'TRACE.app/Contents/MacOS/trace-core')})
    run(['python3','tests/integration/probabilities.py'],check=True,env={**os.environ,'TRACE_TEST_CORE':str(extracted/'TRACE.app/Contents/MacOS/trace-core')})
    run(['python3','tests/integration/benchmark.py'],check=True,env={**os.environ,'TRACE_TEST_CORE':str(extracted/'TRACE.app/Contents/MacOS/trace-core')})
    run(['python3','tests/integration/validation.py'],check=True,env={**os.environ,'TRACE_TEST_CORE':str(extracted/'TRACE.app/Contents/MacOS/trace-core')})
    run(['python3','tests/integration/paper.py'],check=True,env={**os.environ,'TRACE_TEST_CORE':str(extracted/'TRACE.app/Contents/MacOS/trace-core')})
    run(['python3','tests/integration/groups.py'],check=True,env={**os.environ,'TRACE_TEST_CORE':str(extracted/'TRACE.app/Contents/MacOS/trace-core')})
    run(['python3','tests/integration/exits.py'],check=True,env={**os.environ,'TRACE_TEST_CORE':str(extracted/'TRACE.app/Contents/MacOS/trace-core')})
    run(['python3','tests/integration/research_books.py'],check=True,env={**os.environ,'TRACE_TEST_CORE':str(extracted/'TRACE.app/Contents/MacOS/trace-core')})
    run(['python3','tests/integration/series_books.py'],check=True,env={**os.environ,'TRACE_TEST_CORE':str(extracted/'TRACE.app/Contents/MacOS/trace-core')})
    run(['python3','tests/integration/stability.py'],check=True,env={**os.environ,'TRACE_TEST_CORE':str(extracted/'TRACE.app/Contents/MacOS/trace-core')})
    run(['python3','tests/integration/confirmation.py'],check=True,env={**os.environ,'TRACE_TEST_CORE':str(extracted/'TRACE.app/Contents/MacOS/trace-core')})
    run(['python3','tests/integration/response.py'],check=True,env={**os.environ,'TRACE_TEST_CORE':str(extracted/'TRACE.app/Contents/MacOS/trace-core')})
    run(['python3','tests/integration/registration.py'],check=True,env={**os.environ,'TRACE_TEST_CORE':str(extracted/'TRACE.app/Contents/MacOS/trace-core')})
    run(['python3','tests/integration/settlement.py'],check=True,env={**os.environ,'TRACE_TEST_CORE':str(extracted/'TRACE.app/Contents/MacOS/trace-core')})
    run(['python3','tests/integration/selection.py'],check=True,env={**os.environ,'TRACE_TEST_CORE':str(extracted/'TRACE.app/Contents/MacOS/trace-core')})
    run(['python3','tests/integration/comparison.py'],check=True,env={**os.environ,'TRACE_TEST_CORE':str(extracted/'TRACE.app/Contents/MacOS/trace-core')})
    run(['python3','tests/integration/parallel.py'],check=True,env={**os.environ,'TRACE_TEST_CORE':str(extracted/'TRACE.app/Contents/MacOS/trace-core')})
    run(['python3','tests/integration/desk.py'],check=True,env={**os.environ,'TRACE_TEST_CORE':str(extracted/'TRACE.app/Contents/MacOS/trace-core')})
    run(['python3','tests/integration/advisor.py'],check=True,env={**os.environ,'TRACE_TEST_CORE':str(extracted/'TRACE.app/Contents/MacOS/trace-core')})
    run(['python3','tests/integration/workspace.py'],check=True,env={**os.environ,'TRACE_TEST_CORE':str(extracted/'TRACE.app/Contents/MacOS/trace-core')})
    run(['python3','tests/integration/feed.py' ],check=True,env={**os.environ,'TRACE_TEST_CORE':str(extracted/'TRACE.app/Contents/MacOS/trace-core')})
    run(['python3','tests/integration/archive.py'],check=True,env={**os.environ,'TRACE_TEST_CORE':str(extracted/'TRACE.app/Contents/MacOS/trace-core')})
    run(['python3','tests/integration/coverage.py'],check=True,env={**os.environ,'TRACE_TEST_CORE':str(extracted/'TRACE.app/Contents/MacOS/trace-core')})
    run(['python3','tests/integration/protection.py'],check=True,env={**os.environ,'TRACE_TEST_CORE':str(extracted/'TRACE.app/Contents/MacOS/trace-core')})
print(target,len(members),'verified files',target.stat().st_size,'bytes',digest(target))

if temporary: temporary.cleanup()
