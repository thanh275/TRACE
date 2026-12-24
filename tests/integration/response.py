"""Public core protocol. Only local fixtures, no clock sleeps or network."""
import json
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from paper import core, go
from confirmation import run, opening

with TemporaryDirectory() as tmp:
    ctx=dict(id='M',at=45000)
    with core(tmp) as c:
        go(c)
        def profile():
            return c('confirm_read',id='M')['profile']
        def start():
            return c('response_show',**ctx,shown=profile()['shown'],consent='SIM_RESPONSE')['token']
        assert profile()['shown']==0
        c('response_show',**ctx,shown=0,fail=True)
        tok=start()
        c('response_decide',**ctx,token=tok,action='participate',fail=True)
        c('response_open',**ctx,token=tok)
        c('response_open',**ctx,token=tok,fail=True)
        c('response_decide',**ctx,token=tok,action='abstain',decision_ms=80000)
        p=profile()
        assert 0<p['last_open_ms']<=p['last_decision_ms']<80000
        assert p['opened']==p['decisions']==1 and p['last_action']=='abstain'
        c('response_decide',**ctx,token=tok,action='participate',fail=True)
        c('response_skip',**ctx,token=start())
        assert profile()['unanswered']==1 and profile()['decisions']==1
        run(c)
        args=dict(id='M',mode='rehearsal',alpha_bp=200,margin_milli_r=1,
                  preview=c('confirm_read',id='M')['preview'],main_bp=8000,standard_bp=9000)
        def ack(profile,minimum=1):
            return dict(profile=profile,minimum=minimum,action='lock_observed')
        for value in (0,-1,10001,False,1.5):
            c('confirm_lock',**dict(args,standard_bp=value),fail=True)
        c('confirm_lock',**args,response=ack(p),fail=True)
        c('confirm_lock',**args,response=ack(profile(),2),fail=True)
        tok=start()
        c('response_open',**ctx,token=tok)
        go(c,'L')
        assert c('confirm_read',id='L')['profile']['shown']==0
        go(c)
        c('response_decide',**ctx,token=tok,action='abstain',fail=True)
    # Deterministic slow decision in a disposable profile only.
    with sqlite3.connect(Path(tmp)/'state.sqlite') as db:
        key='response-BTCUSDT'
        data=json.loads(db.execute('SELECT v FROM kv WHERE k=?',(key,)).fetchone()[0])
        data[0].update(open_ms=1500,decision_ms=12210)
        data.append(dict(tape='M',at=45000,open_ms=100,decision_ms=2200,action='participate'))
        db.execute('UPDATE kv SET v=? WHERE k=?',(json.dumps(data),key))
    with core(tmp) as c:
        go(c)
        p=profile()
        assert p['suggested']==[3,13] and p['decisions']==2 and p['unanswered']==2
        c('confirm_lock',**args,response=ack(dict(p,suggested=[1])),fail=True)
        rec=c('confirm_lock',**args,response=ack(p,2))['record']
        policy=rec['policy']
        assert 'last_action' not in policy['execution']['profile']
        assert 'last_decision_ms' not in policy['execution']['profile']
        assert policy['delays_s']==[1,3,5,10,13] and policy['execution']['required']==[3,13]
        c('response_skip',**ctx,token=start())
        bad=opening(rec)
        bad['ack']['policy']=dict(policy,execution=dict(policy['execution'],main_bp=1))
        c('confirm_open',id='M',**bad,fail=True)
        info=c('confirm_open',id='M',**opening(rec))['record']
        result=info['result']
        assert info['policy']==policy and result['size']==20 and not result['review_queue']
        assert all(not a['approved'] and a['state']=='blocked' for a in result['assessments'])
        for x in result['cases']:
            o=x['opportunities']
            assert o['valid']==44 and x['scheduled']==48
            for side in ['main','standard']:
                assert x['rates'][side]==(o[side]['executed']*10000 >= o['valid']*policy['execution'][side+'_bp'])
                assert x['count']<=o[side]['executed']<=o[side]['intent']<=o['valid']
        assert any(x['opportunities']['main']['executed']!=x['count'] or x['opportunities']['standard']['executed']!=x['count'] for x in result['cases'])
        assert c('confirm_read',id='M')['record']==info
        c('remove_pair',confirm=True)
        go(c)
        assert profile()['shown']==0
print('OK actual timer, unopened and unanswered, scope, restart, frozen 13s, individual rates and no promotion')
