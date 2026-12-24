from paper import core,go
from tempfile import TemporaryDirectory
import sys

def read(c,at,id='M',h=5):
    return c('shadow_read',id=id,h=h,at=at)
def advance(c,at):
    c('view',at=at,basis='mid')
def start(c,id='M',h=5):
    c('shadow_start',id=id,h=h,at=45000,expected=None)
def test():
    with TemporaryDirectory() as d:
        with core(d) as c:
            go(c)
            c('shadow_start',id='M',h=2,at=45000,expected=None,fail=True)
            c('shadow_start',id='M',h=5,at=44999,expected=None,fail=True)
            start(c)
            c('shadow_start',id='M',h=60,at=45000,expected=None,fail=True)
            advance(c,50999)
            early=read(c,50999)
            assert len(early['rows'])==5 and not any('score' in r for r in early['rows'])
            advance(c,51000)
            assert read(c,51000)['summary']['trade']['scored']==1
            advance(c,120000)
            x=read(c,120000)
            assert not x['approved'] and not x['live']
            assert len(x['rows'])==75
            for basis in ['trade','mid']:
                s=x['summary'][basis]
                assert s['scored']==70 and s['pending']==5 and not s['missing']
                hits=[0,0,0]
                cls=lambda n:'up' if n>20 else 'down' if n< -20 else 'flat'
                for r in x['rows']:
                    v=r[basis]
                    assert v['prior_known_ms']<=r['issued_ms']-1000 and v['known_ms']<=r['issued_ms']
                    assert v['directions']==['flat',cls(v['start']-v['prior']),cls(v['prior']-v['start'])]
                    if 'score' in r:
                        z=r['score'][basis]
                        assert z['known_ms']<=r['due_ms'] and z['actual']==cls(z['end']-v['start'])
                        for i,q in enumerate(v['directions']):hits[i]+=int(q==z['actual'])
                assert s['hits']==hits
            advance(c,50999)
            assert early==read(c,50999)
            advance(c,120000)
            assert x==read(c,120000)
        with core(d) as c:
            go(c)
            assert read(c,45000)['rows']==[]
            advance(c,120000)
            assert read(c,120000)['rows']==x['rows']
            c('shadow_pause',id='M',at=120000,h=5,expected=5)
            for scope,side in [('M1','mid'),('M2','trade'),('L','trade')]:
                go(c,scope)
                start(c,scope)
                advance(c,60000)
                stats=read(c,60000,scope)['summary']
                assert stats[side]['missing']==15
                assert stats['trade' if side=='mid' else 'mid']['scored']==10
            go(c,'M4')
            c('shadow_read',at=45000,id='M4',fail=True)
            go(c)
            c('remove_pair',confirm=True)
            go(c)
            advance(c,120000)
            assert not read(c,120000)['rows']
    print('OK shadow as-of, original inputs, independent labels, nonduplicating rewind and reboot, isolated channels')
def cut():
    with TemporaryDirectory() as d:
        with core(d) as c:
            go(c);start(c)
        with core(d,'shadow_rows') as c:
            go(c);c('view',at=60000,basis='mid',ends=True)
        with core(d) as c:
            go(c)
            advance(c,60000)
            assert read(c,60000)['summary']['mid']['scored']==10
    print('OK shadow atomic rollback and recovery')
cut() if '--cuts' in sys.argv else test()
