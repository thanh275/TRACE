"""Recover a blocked position from an independent archive, across process restarts."""
import json, sqlite3, subprocess
from tempfile import TemporaryDirectory
from pathlib import Path
from paper import core

raw=subprocess.check_output(['cargo','test','--locked','--offline','-p','trace-domain',
    'export_recovery_fixture','--','--ignored','--nocapture'],text=True)
state=json.loads(raw.split('TRACE_FIXTURE=')[1].splitlines()[0])
with TemporaryDirectory() as d:
    with core(d) as call:
        name=call('archive_begin',mask=2,purpose='research',limit=16777216)['name']
    with sqlite3.connect(Path(d)/'state.sqlite') as db:
        db.execute('INSERT OR REPLACE INTO kv VALUES (?,?)',('m5-research-BTCUSDT-2-1',
            json.dumps(dict(version=1,group=state['group']))))
    original=Path(d)/'spot-2-1.state'
    original.write_text(json.dumps(state))
    before=original.read_bytes()
    path=Path(d)/name
    start=state['anchor']['proof']['end']
    rows=[(0,'init {"mask":2,"tick":"0.01"}')]
    for i in range(10,28):
        quote=dict(s='BTCUSDT',u=i+1,b=str(100+i),a=f'{100+i}.01',B='1',A='1')
        rows.append(((i-10)*1000+100,'event '+json.dumps(dict(stream='btcusdt@bookTicker',data=quote))))
    rows.append((18000,'poll'))
    content=''.join(f'{i} {start} {start+t} {line}\n' for i,(t,line) in enumerate(rows,1))
    path.write_text(content)
    op='archive_live'
    params=dict(mask=2,version=1,first=name[4:-6],last=name[4:-6])
    with core(d) as c:
        preview=c(op,action='preview',**params)['preview']
        assert preview['changed']>0 and preview['before']!=preview['after']
        assert original.read_bytes()==before
        approval=dict(action='approve',ack='APPROVE_RECOVERY',preview=preview,**params)
        c(op,**dict(approval,preview=dict(preview,changed=0)),fail=True)
        path.write_text(content.replace('110.01','110.02'))
        c(op,**approval,fail=True)
        assert original.read_bytes()==before
        path.write_text(content)
    with core(d) as c:
        assert c(op,**approval)['approved']
    with core(d) as c:
        final=c(op,action='read',**params)['run']
        assert final['anchor'] is None and final['history'][0]['review']==preview
        assert final['report']==preview['after']
        c(op,**approval,fail=True)
print('recovery OK')
