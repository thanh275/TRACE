"""Independent recomputation from published session data, also run after unpacking."""
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import paper
from paper import core, go, config, create
from research_books import lock


def cash_band(deltas, length):
    if sum(x is not None for x in deltas)<6*length:
        return None
    seed=712367
    draws=[]
    for _ in range(2000):
        samples=[]
        for _ in range(len(deltas)//length):
            seed=(1664525*seed+1013904223)%(2**32)
            j=seed*len(deltas)//(2**32)
            samples.extend((deltas+deltas)[j:j+length])
        selected=[x for x in samples if x is not None]
        if not selected:
            return None
        total=sum(selected)
        n=len(selected)
        draws.append((1 if total>=0 else -1)*((2*abs(total)+n)//(2*n)))
    draws.sort()
    return [draws[49],draws[1949]]


def verify(r,books):
    family=r['family']
    expected=['early','candidate','adaptive','reduced','personal','silent'] if books else ['cash','standard','personal','control']
    if books and r['asset']=='BTCUSDT':
        expected.extend(['mid','trade'])
    assert family['targets']==expected
    assert not family['approved'] and not family['sealed_access'] and family['winner'] is None
    assert family['finalized']==(not books or r['end']==r['as_of'])
    tests=[]
    for case in r['cases']:
        assert set(case['stability'])==set(expected)
        for key in expected:
            stats=case['stability'][key]
            if books:
                rows=[s['reset']['accounts'] for s in case['sessions']]
                ds=[a[key]['net']-a['main']['net'] if a[key]['status']==a['main']['status']=='ok' else None for a in rows]
                assert stats['intervals']==[cash_band(ds,b) for b in (1,2,4)]
            else:
                ds=[u-v if n else None for n,u,v in case[key]['series']]
            values=[x for x in ds if x is not None]
            assert stats['available']==len(values) and stats['scheduled']==len(ds)
            assert stats['total']==(sum(values) if values else None)
            assert stats['without_best']==(sum(sorted(values)[:-1]) if len(values)>1 else None)
            for b,size in zip(stats['blocks'],(1,2,4),strict=True):
                blocks=[ds[i-size:i] for i in range(size,len(ds)+1,size)]
                sums=[sum(s) for s in blocks if None not in s]
                wins=sum(x>0 for x in sums)
                losses=sum(x<0 for x in sums)
                n=wins+losses
                assert (b['up'],b['ties'],b['down'])==(wins,sums.count(0),losses)
                assert b['tail']==len(ds)%size and b['missing']==len(blocks)-len(sums)
                if family['finalized'] and n>=6:
                    prob=sum(math.comb(n,j) for j in range(n+1) if abs(2*j-n)>=abs(wins-losses))/2**n
                    assert b['p']==prob
                    tests.append((prob,b['holm']))
                else:
                    assert b['p'] is None and b['holm'] is None
    assert len(tests)==family['computed']
    slots=len(expected)*len(r['cases'])*3
    assert family['size']==slots
    ordered=sorted(tests)
    for i,(_,value) in enumerate(ordered):
        assert value==min(1,max((slots-j)*p for j,(p,_) in enumerate(ordered[:i+1])))
    print('OK',family['scope'],len(tests),'of',slots,'final',family['finalized'])


def benchmarks(folder):
    prev=Path('dist/Build18/TRACE.app/Contents/MacOS/trace-core')
    if prev.is_file():
        current=paper.release
        try:
            paper.release=str(prev)
            with core(folder) as c:
                go(c)
                legacy=c('bench_run',id='M',revision=0,latest=0)['report']
                assert 'family' not in legacy['validation']
        finally:
            paper.release=current
    with core(folder) as c:
        go(c)
        last=c('bench_read',id='M')['latest']
        if prev.is_file():
            assert c('bench_read',id='M',run=1)['report']==legacy
        a=c('bench_run',id='M',revision=0,latest=last)['report']
        verify(a['validation'],False)
        assert a['validation']['family']['computed']==48
        c('bench_set',id='M',revision=0,latest=last+1,field='personal_s',seconds=60)
        c('bench_set',id='M',revision=1,latest=last+1,field='standard_s',seconds=180)
        b=c('bench_run',id='M',revision=2,latest=last+1)['report']
        verify(b['validation'],False)
        sample=b['validation']['cases'][3]['stability']['cash']['blocks'][2]
        assert sample['p']==0.03125 and sample['holm']==1 and sample['down']==6
        assert c('bench_read',id='M',run=last+1)['report']==a
    with core(folder) as c:
        go(c)
        assert c('bench_read',id='M')['report']==b
    print('OK old M4 reports, frozen profiles, restart, sign and Holm independently verified')


def study(folder,sym,end):
    with core(folder) as c:
        go(c,sym)
        create(c,{**config,'currency':'USD' if sym=='L' else 'USDT'},sym=sym)
        c('lab_research_lock',**{**lock,'id':sym})
        def read(at):
            c('view',at=at,basis='mid')
            return c('lab_research_series',id=sym,at=at,run=1,study=1)['report']
        early=read(end-1)
        verify(early,True)
        final=read(end)
        verify(final,True)
        assert read(end-1)==early
        if sym=='M':
            assert final['family']['computed']==0
            assert final['cases'][0]['stability']['early']['total']==616
        else:
            assert final['family']['computed']>0
            assert early['family']['computed']==0
    print('OK',sym,'no pooled carry, future or stressed books')


with TemporaryDirectory() as d:
    benchmarks(d)
for symbol,duration in [('M',120000),('L',300000)]:
    with TemporaryDirectory() as d:
        study(d,symbol,duration)
