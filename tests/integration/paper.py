"""Black-box, deterministic M5 replay. All amounts in 0.0001 quote units except AI cents."""
from contextlib import contextmanager
import os, json, subprocess, tempfile, sys

release = os.environ.get('TRACE_TEST_CORE','target/release/trace-core')
config = dict(capital=100_000_000, currency='USDT', fee=100,
              position=dict(mode='pct',value=125),portfolio=dict(mode='amount',value=2_000_000),
              daily=dict(mode='pct',value=300))

@contextmanager
def core(directory,cut=None):
    env=os.environ.copy()
    if cut:
        env['TRACE_TEST_CUT']=cut
    proc=subprocess.Popen(['target/debug/trace-core' if cut else release,directory],
                          stdin=-1,stdout=-1,text=True,env=env)
    gen=0
    def call(op, fail=False, ends=False, **kwargs):
        nonlocal gen
        print(json.dumps(dict(v=1,op=op,gen=gen,**kwargs)),file=proc.stdin,flush=True)
        line=proc.stdout.readline()
        if ends:
            assert not line and proc.wait(timeout=4)==89
            return
        data=json.loads(line)
        gen=data.get('gen',gen)
        assert ('error' in data)==fail,(op,data.get('error'),kwargs)
        if op.startswith('lab_') and op!='lab_ticket' and not fail:
            assert data['enabled'] is False and data['network'] is False and data['provider']=='DeepSeek'
        return data
    try:
        call('init')
        yield call
    finally:
        if proc.poll() is None:
            call('quit')
            assert proc.wait(timeout=4)==0
        proc.stdin.close()
        proc.stdout.close()


def go(call, sym='M', at=45000):
    call('open',id=sym)
    call('view',at=at,basis='mid')


def action(call, rev, kind, who=0, run=1, latest=1, tape='M', at=45000, fail=False, ends=False, **kw):
    return call('lab_action',revision=rev,run=run,latest=latest,id=tape,at=at,
                cmd=dict(kind=kind,account=who,**kw), fail=fail, ends=ends)


def create(call, cfg=config, sym='M', at=45000, latest=0, fail=False):
    return call('lab_create',config=cfg,id=sym,at=at,latest=latest,fail=fail)


def test_lab(path):
    with core(path) as c:
        go(c)
        ctx=dict(id='M',at=45000)
        assert c('lab_read',**ctx)['budget']=={'version':0}
        c('lab_budget',**ctx,day=50,version=0,fail=True)
        b=c('lab_budget',**ctx,day=0,month=123,version=0,secret='dummy')['budget']
        assert b==dict(day=0,month=123,version=1,currency='USD',unit='cent')
        c('lab_budget',**ctx,day=40,month=50,version=0,fail=True)
        c('lab_budget',**ctx,version=1,day=2.3,month=40,fail=True)
        c('lab_read',id='L',at=45000,fail=True)
        c('lab_flow',id='M',at=45001,request=1,fail=True)
        a=c('lab_flow',**ctx,request=7)['answer']
        assert a['status']=='local' and a['aggregate']['delta']==1039 and len(a['records'])==180
        for bad in [dict(capital=0),dict(capital=True),dict(currency=''),dict(currency='USD'),
                    dict(fee=None),dict(position=dict(mode='pct',value=10001)),
                    dict(portfolio=dict(mode='wrong',value=1)),dict(daily=dict(mode='amount',value=0))]:
            create(c,{**config,**bad},fail=True)
        d=create(c,{**config,'unwanted':'field'})
        assert d['config']==config and d['result']['limits']==[1250000,2000000,3000000]
        create(c,fail=True)
        action(c,0,'reserve',who=3,risk=10000,steps=2,fail=True)
        action(c,0,'reserve',risk=100000,steps=2)
        action(c,0,'reserve',risk=100000,steps=2,fail=True)
        action(c,1,'reserve',risk=100000,steps=1)
        action(c,2,'reserve',who=1,risk=1000000,steps=2)
        action(c,3,'reserve',who=2,risk=10000,steps=20)
        r=action(c,4,'fill',steps=1)['result']
        assert [e['result'] for e in r['log']]==['Đã ghi','Đã có vị thế hoặc phần chờ',
             'Vượt trần rủi ro','Không đủ vốn','Đã ghi']
        assert r['balances'][0]==dict(pending=1,filled=1,risk=200000,held=12804216,fee=100,
             locked=False,balance=99999900,floating=-20,equity=99999880,drawdown=120)
        assert r['balances'][1]==r['balances'][2] and r['balances'][1]['balance']==100000000
    with core(path) as c:
        go(c)
        restored=c('lab_read',**ctx)
        assert restored['result']==r and restored['budget']==b
        action(c,4,'fill',steps=1,fail=True)
        c('view',at=45250,basis='mid')
        refused=action(c,5,'fill',at=45250,steps=1)
        assert 'Ask' in refused['result']['log'][-1]['result']
        c('view',at=45000,basis='mid')
        earlier=c('lab_read',**ctx)
        assert earlier['result']==r and earlier['readonly']
        action(c,5,'close',fail=True)
        c('view',at=45250,basis='mid')
        action(c,6,'cancel',at=45250)
        closed=action(c,7,'close',at=45250)['result']['balances'][0]
        assert closed['balance']==100000000+6402178-6402008-200 and closed['fee']==200
        assert not closed['pending'] and not closed['filled'] and not closed['held']
        d=create(c,{**config,'capital':200000000},at=45250,latest=1)
        assert d['run']==2 and d['result']['limits']==[2500000,2000000,6000000]
        old=c('lab_read',id='M',at=45250,run=1)
        assert not old['readonly'] and old['result']['balances'][0]==closed
        action(c,8,'reserve',at=45250,latest=2,steps=1,risk=20000)
        go(c,'M1')
        create(c,sym='M1',fail=True)
        go(c,'M2')
        c('lab_flow',id='M2',at=45000,request=2,fail=True)
        assert c('lab_read',id='M2',at=45000)['latest']==0
        c('remove_pair',confirm=True)
        go(c)
        d=c('lab_read',**ctx)
        assert d['latest']==0 and d['budget']==b
        # No webview or provider. Test debit at the private writer boundary.
        date=d['capacity']['date']
        c('lab_ticket',**ctx,date=date,version=1,fail=True)
        c('lab_budget',**ctx,day=2,month=1,version=1)
        c('lab_ticket',**ctx,date=1,version=2,fail=True)
        ticket=c('lab_ticket',**ctx,date=date,version=2)
        assert ticket['reserved'] and ticket['capacity']['remaining']==5
        c('lab_ticket',**ctx,date=date,version=2,fail=True)
        for rev in range(3,8):
            c('lab_ticket',**ctx,date=date,version=rev)
        c('lab_ticket',**ctx,date=date,version=8,fail=True)
        v=c('lab_budget',**ctx,day=1,month=4,version=8)
        assert v['capacity']['remaining']==0
        c('lab_ticket',**ctx,date=date,version=9,fail=True)
        go(c,'Q',20)
        assert c('lab_read',id='Q',at=20)['capacity']['month']==6*1536000
        cfg={**config,'currency':'USD','daily':dict(mode='amount',value=140)}
        create(c,cfg,'Q',20)
        def q(n,k,t=20,**kw):
            return action(c,n,k,at=t,tape='Q',**kw)['result']['balances'][0]
        q(0,'reserve',steps=3,risk=500)
        q(1,'fill',steps=1)
        c('view',at=920,basis='mid')
        # The adverse tick at 480 ms breached the limit even though price recovered.
        snapshot=c('lab_read',id='Q',at=920)['result']['balances'][0]
        assert snapshot['locked'] and snapshot['pending']==0 and snapshot['filled']==1
        assert q(2,'close',920)['balance']==100000000-200-10
        assert q(3,'reserve',920,steps=1,risk=500)['locked']
        c('lab_flow',id='Q',at=920,request=3,fail=True)
    with core(path) as c:
        go(c)
        assert c('lab_read',id='M',at=45000)['capacity']['remaining']==0
    print('OK M5 settings, time isolation, paired wallets, close, daily breach, restart, pair removal and local evidence')


def crash(path,cut):
    with core(path) as c:
        go(c)
        create(c)
        action(c,0,'reserve',steps=2,risk=10000)
    with core(path,cut) as c:
        go(c)
        action(c,1,'fill',steps=1,ends=True)
    with core(path) as c:
        go(c)
        d=c('lab_read',id='M',at=45000)
        committed=cut=='paper_committed'
        assert d['revision']==1+committed
        action(c,1,'fill',steps=1,fail=committed)
        a=c('lab_read',id='M',at=45000)['result']['balances'][0]
        assert a['fee']==100 and a['filled']==1 and a['pending']==1
    print('OK',cut,'one fee after restart')


if __name__=='__main__':
    if '--cuts' in sys.argv:
        for point in ('paper_before_header','paper_committed'):
            with tempfile.TemporaryDirectory() as tmp:
                crash(tmp,point)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            test_lab(tmp)
