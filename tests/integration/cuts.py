"""Fail at exact write boundaries in the instrumented build. Reopen in the release build."""
import os,json,subprocess,tempfile,sqlite3
from pathlib import Path
from contextlib import contextmanager
release=Path(os.environ.get('TRACE_TEST_CORE','target/release/trace-core')).resolve()
instrumented=Path('target/debug/trace-core').resolve()

@contextmanager
def process(directory,cut=None):
    env=dict(os.environ)
    if cut:env['TRACE_TEST_CUT']=cut
    p=subprocess.Popen([instrumented if cut else release,directory],stdin=-1,stdout=-1,text=True,env=env)
    gen=0
    def ask(op,ends=False,**args):
        nonlocal gen
        print(json.dumps(dict(v=1,op=op,gen=gen,**args)),file=p.stdin,flush=True)
        line=p.stdout.readline()
        if ends:
            assert line=='' and p.wait(timeout=4)==89,(cut,line)
            return
        v=json.loads(line)
        gen=v.get('gen',gen)
        return v
    try:
        yield ask,p
    finally:
        p.stdin.close()
        p.wait(timeout=4)
        p.stdout.close()

def scenario(root,cut):
    deleting=cut in ('during_delete','committed_delete')
    with process(root) as (send,p):
        if deleting:
            send('open',id='T')
            send('open',id='L')
        send('open',id='Q')
        first=send('view',at=1000,basis='mid')['frame']
        assert first['bars'][0]['c']==100.2
        p.kill()
    if cut=='during_recovery':
        (root/'L.part').write_bytes(b'interrupted')
        with process(root,cut) as (_,p):assert p.wait(timeout=3)==89
    else:
        with process(root,cut) as (send,p):
            assert send('init')['frame']==first
            if deleting:send('remove_pair',confirm=True,ends=True)
            elif cut in ('during_price','after_checkpoint'):send('view',at=1200,basis='ask',ends=True)
            elif cut=='no_space':
                assert '28' in send('open',id='L')['error']
                assert send('init')['frame']==first
            else:send('open',id='L',ends=True)
    for i in range(2):
        with process(root) as (send,p):
            v=send('init')
            seg={e['id']:e['rows'] for e in v['segments']}
            assert len(seg)==len(v['segments'])
            if cut=='committed_delete':
                assert seg=={'T':3} and v['frame'] is None
                assert not any((root/(k+'.ndjson')).exists() for k in 'QL')
            elif cut=='after_checkpoint':
                assert v['frame']['basis']=='ask' and v['frame']['at']==1200
                assert v['frame']['bars'][0]['c']==100.8
            elif cut=='after_open':
                assert v['meta']['id']=='L' and v['frame']['at']==0
            else:
                assert v['frame']==first,(cut,v['frame'])
                if deleting:assert seg=={'L':1200,'Q':6,'T':3}
            if cut in ('partial','synced_temp','no_space','during_recovery'):
                assert 'cách ly' in v['notice'] and seg=={'Q':6}
                assert not (root/'L.part').exists()
                assert len(list(root.glob('*-incomplete')))==1
            if cut in ('before_index','after_index','after_open'):
                assert seg=={'L':1200,'Q':6}
            if i==0:p.kill()
            else:send('quit')
    with sqlite3.connect(root/'state.sqlite') as db:
        assert db.execute('pragma integrity_check').fetchone()==('ok',)
    print(cut,'OK | 2 restarts, SQLite integrity OK')

for point in ['partial','synced_temp','before_index','after_index','after_open','during_price','after_checkpoint','during_recovery','during_delete','committed_delete','no_space']:
    with tempfile.TemporaryDirectory() as d:scenario(Path(d),point)
