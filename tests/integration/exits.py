"""Build 15. Independently price each case using recorded simulated quotes."""
import json
import sys
from math import ceil
from pathlib import Path
from tempfile import TemporaryDirectory
from paper import core, config, create, go

cfg = {**config, 'position': dict(mode='amount', value=15000)}
plan = dict(stop=6400000, target=6402500, seconds=30, window=80, multiple=500, activate=50, gap=50)
lock = dict(id='M', at=25000, run=1, revision=0, latest=1, count=0, plan=plan)


def check(d, quotes):
    i = (25 + d['delay']) * 4 - 1
    h = quotes[i-80:i]
    bid = quotes[i]
    ask = bid + 20
    assert d['complete'] and d['entry'] == dict(at=250*(i+1), ask=ask, bid=bid)
    assert d['history']['last'] == 250*i
    width = ceil(sum(abs(x-y) for x, y in zip(h, h[1:])) * 5 / 79)
    low = min(y for x,y,z in zip(h,h[1:],h[2:]) if x>y<z)
    high = max(y for x,y,z in zip(h,h[1:],h[2:]) if x<y>z)
    ranges = [(None,None),(6400000,6402500),(bid-width,ask+width),(low,high),(6400000,None)]
    risks = [ask - (a or 6400000) + 200 for a,_ in ranges]
    cash_steps = 100000000 // (ask+100)
    cap = min(15000, min(risks) * cash_steps)
    same = min(15000 // max(risks), cash_steps)
    assert d['shared_cap']==cap and d['common']==same
    assert [x['kind'] for x in d['rows']]==['time','fixed','vol','pivots','trail']
    for row, (a,b), risk in zip(d['rows'], ranges, risks):
        assert row['risk']==risk and row['stop']==a and row['target']==b
        reason='time'
        moves=[]
        for j in range(i+1,220):
            price=quotes[j]
            if a is not None and price<=a:
                reason='trail' if moves else 'stop'
                break
            if b is not None and price>=b:
                reason='target'
                break
            if row['kind']=='trail' and 2*(price-ask-200)>=risk:
                new=price-ceil(risk/2)
                if new>a:
                    moves.append(dict(at=(j+1)*250, peak=price, stop=new))
                    a=new
        net=price-ask-200
        assert row['changes']==moves
        assert row['exit']==dict(at=250*(j+1), known=250*(j+1), bid=price, reason=reason, net_step=net)
        for field,n in [('primary', cap//risk), ('control',same)]:
            assert row[field]==dict(steps=n, fees=200*n, net=n*net, planned=risk*n,
                                    adverse=(ask-min(quotes[i:j+1])+200)*n)
            assert row[field]['planned']<=15000 and n*(ask+100)<=100000000
    print('OK',d['delay'],'s, shared cap',cap,'common steps',same,'primary net',
          [r['primary']['net'] for r in d['rows']])


def test(directory):
    def read(at, **kw):
        c('view', at=at, basis='mid')
        return c('lab_exit_read',id='M',at=at,run=1,**kw)
    with core(directory) as c:
        go(c,'M',24000)
        create(c,cfg,at=24000)
        c('view',at=25000,basis='mid')
        orig=c('lab_read',id='M',at=25000)
        for bad in [dict(run=2),dict(id='M2'),dict(at=25001),dict(revision=1),dict(count=1),
                    dict(plan={**plan,'window':True}),dict(plan={**plan,'activate':-1})]:
            c('lab_exit_lock',fail=True,**{**lock,**bad})
        first=c('lab_exit_lock',**{**lock,'plan':{**plan,'extra':'ignored'}})
        assert first['report']['plan']==plan
        assert all(x['status']=='waiting' for x in first['report']['cases'])
        c('lab_exit_lock',fail=True,**lock)
        assert 'report' not in read(24500)
        partial=read(27500)['report']
        assert 'end_mid2' not in partial['forecast']
        assert 'entry' not in partial['cases'][1]
        assert 'exit' not in partial['cases'][0]['rows'][0]
        full=read(55000)['report']
        quotes=[json.loads(x.split(' ',1)[1])['market']['bid'] for x in (Path(directory)/'M.ndjson').read_text().splitlines()]
        assert full['forecast']==dict(mid2=quotes[99]*2+20,end_mid2=quotes[219]*2+20,side='buy',known=55000)
        for d in full['cases']:
            check(d,quotes)
        assert read(27500)['report']==partial and read(25000)==first
        assert c('lab_read',id='M',at=25000)==orig
        c('lab_exit_lock',**{**lock,'count':1,'plan':{**plan,'seconds':5,'gap':25}})
        assert read(55000)['report']['cases'][2]['status']=='expired'
        assert read(55000,study=1)['report']==full
    with core(directory) as c:
        go(c,'M',55000)
        assert read(55000,study=1)['report']==full
        c('remove_pair', confirm=True)
        go(c,'M',25000)
        create(c,cfg,at=25000)
        assert read(25000)['count']==0
    print('OK 40 paired results, delayed entries, no future data, original wallets, history, restart, pair removal')


def crash(directory, marker):
    with core(directory) as c:
        go(c,'M',25000)
        create(c,cfg,at=25000)
    with core(directory,marker) as c:
        go(c,'M',25000)
        c('lab_exit_lock',ends=True,**lock)
    with core(directory) as c:
        go(c,'M',25000)
        assert c('lab_exit_read',id='M',at=25000,run=1)['count']==int(marker=='exit_committed')
        if marker=='exit_lock':
            assert c('lab_exit_lock',**lock)['count']==1
        else:
            c('lab_exit_lock',fail=True,**lock)
        assert c('lab_read',id='M',at=25000)['revision']==0
    print('OK crash recovery',marker)


if __name__=='__main__':
    if '--cuts' in sys.argv:
        for point in ('exit_lock','exit_committed'):
            with TemporaryDirectory() as temp:
                crash(temp,point)
    else:
        with TemporaryDirectory() as temp:
            test(temp)
