"""Build 14. Disposable WAL, no app credentials or network requests."""
import sys
import tempfile
from paper import core, go, create, config, action

ctx=dict(id="M",at=45000)
usage=dict(model='deepseek-flash',prompt_tokens=100,completion_tokens=50,total_tokens=150,
           prompt_cache_hit_tokens=20,prompt_cache_miss_tokens=80)


def allowance(directory):
    with core(directory) as c:
        assert c('budget_read')['capacity']['remaining']==0
        c('budget_save',zone='invalid',version=0,day=1,month=1,fail=True)
        b=c('budget_save',zone='Asia/Ho_Chi_Minh',version=0,day=20,month=1)
        assert b['capacity']['remaining']==6
        c('budget_save',zone='UTC',version=0,day=0,month=0,fail=True)
        go(c)
        date=b['capacity']['date']
        first=c('lab_ticket',**ctx,date=date,version=1)
        second=c('lab_ticket',**ctx,date=date,version=2)
        assert first['capacity']['day']==1536000
        assert second['capacity']['pending_day']==3072000
        c('budget_save',zone='UTC',version=3,day=1,month=1,fail=True)
        for key in usage:
            bad=usage.copy()
            del bad[key]
            c('budget_receipt',ticket=first['ticket'],usage=bad,fail=True)
        for bad in [dict(total_tokens=151),dict(model='unknown'),dict(prompt_tokens=-1),dict(prompt_cache_hit_tokens=True)]:
            c('budget_receipt',ticket=first['ticket'],usage={**usage,**bad},fail=True)
        c('home')
        assert c('budget_read')['capacity']['month']==3072000
        s=c('budget_receipt',ticket=second['ticket'],usage=usage)
        assert s['receipt']['charge']==84120 and s['receipt']['released']==1451880
        assert s['capacity']['day']==1620120 and s['capacity']['pending_month']==1536000
        c('budget_receipt',ticket=second['ticket'],usage=usage,fail=True)
        assert c('budget_save',version=4,day=0,month=1)['capacity']['remaining']==0
    with core(directory) as c:
        b=c('budget_read')
        assert b['capacity']['month']==1620120 and b['budget']['zone']=='Asia/Ho_Chi_Minh'
        assert c('budget_receipt',ticket=first['ticket'],usage=usage)['capacity']['pending_day']==0
        assert c('budget_read')['capacity']['month']==168240
    print('OK standalone shared budget, concurrent holds, malformed and delayed usage, no duplicate refunds')


def groups(directory):
    cfg={**config,'currency':'USD','zone':'Asia/Kuala_Lumpur',
         'fee':1,'position':dict(mode='amount',value=100)}
    with core(directory) as c:
        go(c,'Q',20)
        create(c,cfg,'Q',20)
        terms=dict(tape='Q',at=20,steps=8,stop=9990,target=10030)
        p=action(c,0,'reserve',**terms)
        assert p['suggestion']==dict(requested=8,allowed=3,risk=32,stop=9990,target=10030,ask=10020)
        action(c,0,'reserve',**terms,accept_steps=4,fail=True)
        assert c('lab_read',id='Q',at=20)['revision']==0
        a=action(c,0,'reserve',**terms,accept_steps=3)
        assert a['result']['balances'][0]['pending']==3
        action(c,1,'fill',steps=2,tape='Q',at=20)
        # Second wallet uses a wider target and the same stop.
        action(c,2,'reserve',who=1,steps=1,tape='Q',at=20,stop=9990,target=10100)
        action(c,3,'fill',who=1,steps=1,tape='Q',at=20)
        create(c,cfg,'Q',20,latest=1)
        c('view',at=920,basis='mid')
        old=c('lab_read',id='Q',at=920,run=1)
        assert not old['readonly']
        a,b,_=old['result']['balances']
        assert a['balance']==100000036 and b['balance']==99999958
        assert a['pending']==a['filled']==b['filled']==0
        assert [(x['at'],x['kind']) for x in old['result']['log'][-2:]]==[(260,'target'),(480,'stop')]
        c('view',at=20,basis='mid')
        before=c('lab_read',id='Q',at=20,run=1)
        assert before['result']['balances'][0]['filled']==2 and len(before['result']['log'])==4
        c('lab_create',id='Q',at=20,config=cfg,latest=2,source_run=1,revision=3,seal=True,fail=True)
        c('lab_create',id='Q',at=20,config=cfg,latest=2,source_run=1,revision=4,seal=True)
        action(c,0,'reserve',tape='Q',at=20,steps=1,risk=30,latest=3,run=2)
        c('view',at=920,basis='mid')
        old=c('lab_read',id='Q',at=920,run=1)
        assert old['sealed']==20 and old['readonly'] and old['quote']==[10000,10020]
        assert old['result']['balances'][0]['balance']==99999956
        assert old['result']['balances'][1]['balance']==99999978
        assert len(old['result']['log'])==7
        action(c,7,'reserve',tape='Q',at=920,latest=3,steps=1,risk=30,fail=True)
    with core(directory) as c:
        go(c,'Q',920)
        assert c('lab_read',id='Q',at=920,run=1)['result']==old['result']
    print('OK partial fill, gap through stop, target, no look-ahead, keep active, explicit seal of non-latest group')


def crash(directory,point):
    with core(directory) as c:
        go(c)
        create(c)
        action(c,0,'reserve',steps=2,risk=10000)
        action(c,1,'fill',steps=1)
        d=c('budget_save',version=0,day=1,month=10)['capacity']['date']
        if point=='budget_settle':
            c('lab_ticket',version=1,date=d,**ctx)
    with core(directory,point) as c:
        go(c)
        if point=='budget_hold':
            c('lab_ticket',version=1,date=d,ends=True,**ctx)
        elif point=='budget_settle':
            c('budget_receipt',ticket=2,usage=usage,ends=True)
        else:
            c('lab_create',**ctx,config=config,latest=1,source_run=1,revision=2,seal=True,ends=True)
    with core(directory) as c:
        go(c)
        state=c('lab_read',**ctx)
        assert state['latest']==1 and state['revision']==2
        pos=state['result']['balances'][0]
        assert pos['pending']==pos['filled']==1
        if point=='budget_settle':
            assert state['capacity']['pending_day']==1536000
            assert c('budget_receipt',ticket=2,usage=usage)['capacity']['day']==84120
        else:
            assert state['capacity']['day']==0
    print('OK atomic recovery',point)


if __name__=='__main__':
    if '--cuts' in sys.argv:
        for marker in ['paper_seal','budget_hold','budget_settle']:
            with tempfile.TemporaryDirectory() as temp:
                crash(temp,marker)
    else:
        for test in [groups,allowance]:
            with tempfile.TemporaryDirectory() as temp:
                test(temp)
