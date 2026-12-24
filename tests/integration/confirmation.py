"""Check frozen M4 registration, simulated accounting and durable single use."""
from math import comb
from tempfile import TemporaryDirectory
from paper import core, go
import sys


def reference(day, config, delay, stress, rates=None):
    def value(t):
        x = (t + day*137) % 1200
        wave = min(x,1200-x)-300
        return int(wave*(1+day%3)/3) + int(t*(day%5-2)/120) + (17*t+11*day)%37
    pairs=[]
    for i in range(12):
        if (day+i)%12==4:
            continue
        a = config['personal_s'] if (day+i)%4==0 else (5,300,3600)[(day+i)%3]
        b = config['standard_s']
        issue=120+720*i
        enter=issue+1+delay*4
        if rates is not None:
            rates['valid']+=1
            for name,h in [('main',a),('standard',b)]:
                rates[name]['intent']+=int(bool(h))
                rates[name]['executed']+=int(bool(h) and enter < issue+4*h < 28800)
        if not a or issue+4*min(a,b)<=enter or issue+4*max(a,b)>=28800:
            continue
        cost=value(enter)+(20 if stress else 6)
        pairs.append((value(issue+4*a)-cost, value(issue+4*b)-cost))
    return [len(pairs),sum(x for x,_ in pairs),sum(y for _,y in pairs)]


def check(r):
    d,p,s=r['dataset'],r['policy'],r['result']
    assert r['state']=='complete' and not any(s[k] for k in ['approved','notify','live','review_queue'])
    assert len(r['candidates'])*16==s['size']==len(s['cases'])*2
    tests=[]
    margin=p['margin_milli_r']
    for i,x in enumerate(s['cases']):
        assert (x['candidate'],x['delay_s'],x['stress'])==(i//8+1,[1,3,5,10][(i//2)%4],bool(i%2))
        rates=dict(valid=0,main=dict(intent=0,executed=0),standard=dict(intent=0,executed=0))
        series=[reference(day,r['candidates'][i//8],x['delay_s'],x['stress'],rates)
                for day in range(d['first']-1,d['last'])]
        assert x['series']==series and x['opportunities']==rates
        assert x['count']<=min(rates[k]['executed'] for k in ('main','standard'))
        assert [x[k] for k in ('count','main_cents','standard_cents')]==list(map(sum,zip(*series)))
        if x['status']=='sample_criteria_met':
            q=s['shadow_sample']
            assert q['first']>24000032 and q['last']-q['first']==23
            shadow=x['shadow']
            values=[reference(day,r['candidates'][i//8],x['delay_s'],x['stress'])
                    for day in range(q['first']-1,q['last'])]
            n,a,b=map(sum,zip(*values))
            assert [shadow[k] for k in ('count','main_cents','standard_cents')]==[n,a,b]
            follow_rates=dict(valid=0,main=dict(intent=0,executed=0),standard=dict(intent=0,executed=0))
            for day in range(q['first']-1,q['last']):
                reference(day,r['candidates'][i//8],x['delay_s'],x['stress'],follow_rates)
            assert shadow['opportunities']==follow_rates
            assert not shadow['approved'] and not shadow['retain_incumbent']
            assert shadow['new_dataset_required']==bool(n and (a<=0 or (not x["stress"] and a-b<=n*margin)))
        else:
            assert 'shadow' not in x
        for which in ['net','gain']:
            stats=x[which]
            blocks=[]
            for left,right in zip(series[::2],series[1::2]):
                if left[0] and right[0] and (which=='net' or margin is not None):
                    blocks.append(sum(a if which=='net' else a-b-n*margin for n,a,b in (left,right)))
            a=sum(t>0 for t in blocks)
            b=sum(t<0 for t in blocks)
            n=a+b
            assert [stats[k] for k in ('up','down','ties','missing')]==[a,b,len(blocks)-n,len(series)//2-len(blocks)]
            if n<6:
                assert stats['p'] is None and stats['holm'] is None
            else:
                prob=min(1,2*sum(comb(n,k) for k in range(min(a,b)+1))/2**n)
                assert prob==stats['p']
                tests.append((prob,stats))
        if margin is None:
            assert x['status']=='report_only'
    assert s['computed']==len(tests)
    running=0
    for rank,(prob,stats) in enumerate(sorted(tests,key=lambda pair:pair[0])):
        running=min(1,max(running,(s['size']-rank)*prob))
        assert stats['holm']==running
    print(d['id'],d['first'],d['last'],'verified',len(tests),'of',s['size'],'tests')


def run(c,id='M'):
    info=c('bench_read',id=id)
    return c('bench_run',id=id,latest=info['latest'],revision=info['prefs']['revision'])


def opening(r):
    return dict(index=r['index'],dataset=r['dataset']['id'],
                ack=dict(action='open_once',dataset=r['dataset']['id'],policy=r['policy']))


def scenarios():
    with TemporaryDirectory() as d,core(d) as c:
        go(c)
        read=lambda: c('confirm_read',id='M')
        assert not read()['preview']['candidates']
        run(c)
        prev=read()['preview']
        c('bench_set',id='M',latest=1,revision=0,field='personal_s',seconds=60)
        go(c,'M2')
        run(c,'M2')
        go(c)
        group=read()['preview']
        assert len(group['candidates'])==2
        for bad in [prev,dict(group,candidates=[]),dict(group,dataset=dict(group['dataset'],synthetic=False))]:
            c('confirm_lock',id='M',mode='sample',preview=bad,fail=True)
        for mode,alpha,margin in [('live',500,10),('rehearsal',None,1),('sample',100,None),
                                  ('rehearsal',10000,None),('sample',None,0),('sample',None,1.1)]:
            c('confirm_lock',id='M',mode=mode,alpha_bp=alpha,margin_milli_r=margin,preview=group,fail=True)
        assert read()['latest']==0
        c('incident',rank=2)
        c('confirm_lock',id='M',mode='sample',preview=group,fail=True)
        c('incident',rank=0)
        r=c('confirm_lock',id='M',mode='rehearsal',alpha_bp=250,margin_milli_r=20,preview=group)['record']
        assert r['state']=='locked' and 'result' not in r and r['policy']['alpha_bp']==250
        c('bench_set',id='M',latest=1,revision=1,field='standard_s',seconds=180)
        run(c)
        run(c)
        pending=read()['preview']
        assert len(pending['candidates'])==2 and pending['dataset']['first']==33
        c('confirm_lock',id='M',mode='sample',preview=pending,fail=True)
        req=opening(r)
        for bad in [dict(req,index=2),dict(req,dataset='other'),dict(req,ack=True),
                    dict(req,ack=dict(req['ack'],policy=dict(r['policy'],alpha_bp=500)))]:
            c('confirm_open',id='M',fail=True,**bad)
        assert read()['record']==r
        first=c('confirm_open',id='M',**req)['record']
        assert first['candidates']==group['candidates'] and first['result']['computed']==0
        check(first)
        for op in ['confirm_open','confirm_cancel']:
            c(op,id='M',fail=True,**req)
        second=c('confirm_lock',id='M',mode='sample',preview=pending,margin_milli_r=1)['record']
        check(second)
        assert second['result']['computed']>0 and second['policy']['alpha_bp']==500
        assert c('confirm_read',id='M',index=1)['record']==first
        run(c)
        third=c('confirm_lock',id='M',mode='rehearsal',alpha_bp=10,preview=read()['preview'])['record']
        req3=opening(third)
        assert c('confirm_cancel',id='M',**req3)['record']['state']=='cancelled'
        c('confirm_open',id='M',**req3,fail=True)
        go(c,'L')
        run(c,'L')
        g=c('confirm_read',id='L')['preview']
        assert g['dataset']['symbol']=='XAUUSD' and len(g['candidates'])==1
        check(c('confirm_lock',id='L',mode='sample',preview=g)['record'])
        go(c,'M1')
        c('confirm_read',id='M1',fail=True)
        go(c)
        c('remove_pair',confirm=True)
        go(c)
        assert read()['latest']==0 and read()['preview']['dataset']['seq']==4
        run(c)
        fourth=c('confirm_lock',id='M',mode='sample',preview=read()['preview'])['record']
        check(fourth)
        assert fourth['dataset']['first']>third['dataset']['last']
        print('OK frozen membership, stale and invalid requests, health, manual consent, no reselection, isolation, deletion')


def restart():
    with TemporaryDirectory() as d:
        with core(d) as c:
            go(c)
            run(c)
            prev=c('confirm_read',id='M')['preview']
            r=c('confirm_lock',id='M',mode='rehearsal',alpha_bp=150,margin_milli_r=5,preview=prev)['record']
        with core(d) as c:
            go(c)
            assert c('confirm_read',id='M')['record']==r
            c('confirm_open',id='M',index=1,dataset=r['dataset']['id'],fail=True)
            opened=c('confirm_open',id='M',**opening(r))['record']
        with core(d) as c:
            go(c)
            assert c('confirm_read',id='M')['record']==opened
            c('confirm_open',id='M',fail=True,**opening(r))
        print('OK manual lock and consumption across two restarts')


def cuts():
    for marker,expected in [('confirm_lock',None),('confirm_locked','locked'),('confirm_consumed','consumed'),
                            ('confirm_save','consumed'),('confirm_committed','complete')]:
        with TemporaryDirectory() as d:
            with core(d) as c:
                go(c)
                run(c)
                prev=c('confirm_read',id='M')['preview']
            with core(d,marker) as c:
                go(c)
                c('confirm_lock',id='M',mode='sample',preview=prev,ends=True)
            with core(d) as c:
                go(c)
                info=c('confirm_read',id='M')
                if expected is None:
                    assert info['record'] is None and info['preview']==prev
                else:
                    r=info['record']
                    assert r['state']==expected and not info['preview']['candidates']
                    assert ('result' in r)==(expected=='complete')
                    if expected=='locked':
                        check(c('confirm_open',id='M',**opening(r))['record'])
                    c('confirm_open',id='M',fail=True,**opening(r))
                    c('confirm_lock',id='M',mode='sample',preview=prev,fail=True)
            print('OK',marker,expected)


if __name__=='__main__':
    if '--cuts' in sys.argv:
        cuts()
    else:
        scenarios()
        restart()
