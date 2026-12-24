"""Black-box check of the compiled, offline assessment and data minimisation."""
import itertools,json,subprocess,tempfile,collections
from pathlib import Path

from test_core_path import core_path
core=core_path()
options={
    'access':('unknown','missing_menu','mt_only','confirmed_no','read_only','technical'),
    'fee':('unknown','free','paid'),
    'retention':('unknown','allowed','denied'),
    'symbol':('unknown','XAUUSD','XAUUSDm','XAUUSDc','other'),
    'confirmed':(False,True),
    'backup':('unknown','eligible','blocked'),
    'evidence':('unknown','provider','support'),
    'backup_evidence':('unknown','provider','support'),
}
def expected(v):
    if v['evidence']=='unknown':return 'wait'
    if v['fee']=='paid' or v['access'] in ('mt_only','confirmed_no') or v['retention']=='denied':
        return 'review_b' if v['backup']=='eligible' and v['backup_evidence']!='unknown' else 'wait'
    if v['access']=='read_only' and v['fee']=='free' and v['retention']=='allowed':
        if v['symbol']=='XAUUSD' or (v['confirmed'] and v['symbol'] in ('XAUUSDm','XAUUSDc')):
            return 'review_a'
    return 'wait'

with tempfile.TemporaryDirectory() as root,subprocess.Popen([core,root],stdin=-1,stdout=-1,text=True) as p:
    def call(op,**kw):
        print(json.dumps(dict({'v':1,'gen':1,'op':op},**kw)),file=p.stdin,flush=True)
        return json.loads(p.stdout.readline())
    call('open',id='Q',gen=0)
    call('view',at=1000,basis='mid')
    before=call('init')
    files={f.name:f.read_bytes() for f in Path(root).iterdir() if not f.name.endswith('-shm')}
    counts=collections.Counter()
    for vals in itertools.product(*options.values()):
        v=dict(zip(options,vals))
        result=call('preflight',answers=v)['result']
        status=expected(v)
        assert result['status']==status and result['offline'] and not result['can_connect'],(v,result)
        if status=='wait':assert result['plan'] is None
        elif status=='review_a':
            assert result['plan']==dict(provider='Exness',symbol=v['symbol'],channel='ticks',volume=None)
        else:
            assert result['plan']==dict(provider='Binance Spot',symbol='BTCUSDT',channel='trade',volume='taker')
        counts[status]+=1
    for bad in [dict(v,secret='forbidden_value'),dict(v,symbol='*'),dict(v,symbol='BTCUSDT'),dict(v,access='full'),dict(v,confirmed=1),{},None]:
        r=call('preflight',answers=bad)
        assert 'error' in r and 'forbidden_value' not in str(r)
    assert 'error' in call('preflight',gen=0,answers=v)
    assert call('init')==before and before['frame']['at']==1000 and before['meta']['id']=='Q'
    assert files=={f.name:f.read_bytes() for f in Path(root).iterdir() if not f.name.endswith('-shm')}
    assert 'error' in call('connect')
    assert 'error' in call('order')
    call('quit')
    print(sum(counts.values()),'combinations',dict(counts))
    print('7 invalid forms + stale session rejected; Q unchanged at 1000 ms; no persistent write, no connect/order operations')
