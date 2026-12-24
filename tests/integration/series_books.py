"""Compare a legacy study with the read-only projection, including the saved tape."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import paper
from paper import core, create, config, go
from research_books import lock, plan


def read(c, at, study=1):
    c('view', at=at, basis='mid')
    return c('lab_research_series', id='M', run=1, at=at, study=study)['report']


def check_match(result, quotes):
    paired = result['paired']
    total = 0
    for pair in paired['positions']:
        main, early = pair['main'], pair['early']
        for key in ('issue','at','ask','steps'):
            assert main[key] == early[key]
        for pos in (main, early):
            ask = quotes[pos['at']]['ask']
            bid = quotes[pos['out']]['bid']
            assert (ask, bid) == (pos['ask'], pos['bid'])
            assert pos['net'] == (bid-ask-200)*pos['steps']
        assert pair['delta'] == early['net']-main['net']
        total += pair['delta']
    assert paired['delta'] == (total if paired['positions'] else None)
    a=result['accounts']
    assert result['delta'] == a['early']['net']-a['main']['net']


def legacy(directory):
    release=paper.release
    previous=Path('dist/Build17/TRACE.app/Contents/MacOS/trace-core')
    try:
        if previous.is_file():
            paper.release=str(previous)
        with core(directory) as c:
            go(c)
            create(c)
            c('lab_research_lock', **lock)
            c('view',at=120000,basis='mid')
            before=c('lab_research_read',id='M',at=120000,run=1)['report']
    finally:
        paper.release=release
    with core(directory) as c:
        go(c)
        orig=c('lab_read',id='M',at=45000)
        c('lab_research_series',id='M',at=45001,run=1,study=1,fail=True)
        c('lab_research_series',id='M',at=45000,run=1,study=2,fail=True)
        assert read(c,74999)['cases'][0]['sessions']==[]
        prefix=read(c,75000)
        assert len(prefix['cases'][0]['sessions'])==1
        report=read(c,120000)
        assert c('lab_research_read',id='M',at=120000,run=1)['report']==before
        assert [s['at'] for s in report['signals']]==[s['at'] for s in before['signals']]
        tape=[json.loads(x.split(' ',1)[1]) for x in (Path(directory)/'M.ndjson').read_text().splitlines()]
        quotes={p['known']:p['market'] for p in tape}
        for i,case in enumerate(report['cases']):
            whole=case['whole']
            check_match(whole,quotes)
            for old in before['cases'][i]['accounts']:
                new=whole['accounts'][old['role']]
                assert (old['net'],old['wallet']['fee'])==(new['net'],new['fees'])
            sessions=case['sessions']
            assert [(s['start'],s['until']) for s in sessions]==[(45000,75000),(75000,105000)]
            assert sessions[0]==prefix['cases'][i]['sessions'][0]
            assert sessions[0]['reset']==sessions[0]['carry']
            for s in sessions:
                assert all(s['start']<=e['at']<s['until'] for e in s['signals'])
                for lane in ('reset','carry'):
                    check_match(s[lane],quotes)
                    for k,a in s[lane]['accounts'].items():
                        assert a['start']+a['net']==a['end']
                        if lane=='reset': assert a['start']==config['capital']
                        elif s is sessions[1]: assert a['start']==sessions[0]['carry']['accounts'][k]['end']
        first=report['cases'][0]['whole']
        assert first['delta']==-3 and first['paired']['delta']==848
        assert first['paired']['early_only']==1 and first['paired']['main_only']==0
        assert first['accounts']['candidate']['net']==-1091 and first['accounts']['adaptive']['net']==-2068
        assert read(c,75000)==prefix
        read(c,45000)
        assert c('lab_read',id='M',at=45000)==orig
        for i,steps in enumerate([16,1],1):
            custom={**plan,'steps':steps,'mode':'fixture' if steps==16 else 'trend'}
            c('lab_research_lock',**{**lock,'count':i,'plan':custom})
            r=read(c,120000,i+1)
            if steps==16:
                books=r['cases'][0]['whole']['accounts']
                assert books['main']['buys']==books['main']['fees']==0
                assert books['reduced']['buys']==2
                for e in books['reduced']['reduced']:
                    assert e['requested']==16 and e['steps']==e['max']==15
                    assert e['ask']==quotes[e['at']]['ask'] and e['stop']==e['ask']-4000
                assert books['reduced']['fees']==6000 and books['reduced']['net']==-21840
            else:
                for s in r['signals']:
                    q=quotes[s['at']]
                    old=quotes[s['at']-3000]
                    mid=q['bid']+q['ask']-old['bid']-old['ask']
                    assert s['candidate']['mid']==(mid>0)-(mid<0)
                    assert s['own_h']==(0 if not s['h'] else 10 if mid>0 else 3)
            read(c,45000)
    with core(directory) as c:
        go(c)
        assert read(c,120000)==report
    print('OK study created by',previous if previous.is_file() else 'fixture core')
    print('OK all four delays, original wallets stable, 2 closed windows, 15 seconds excluded, restart and rewind')
    print('OK 141C whole -3 vs matched +848, 142C isolated balances, 143C distinct horizons, 144C 16 to 15 in control only')


def gold(directory):
    with core(directory) as c:
        go(c,'L')
        create(c,{**config,'currency':'USD'},sym='L')
        c('lab_research_lock',**{**lock,'id':'L'})
        c('view',at=300000,basis='mid')
        r=c('lab_research_series',id='L',run=1,at=300000,study=1)['report']
        for case in r['cases']:
            assert len(case['sessions'])==8
            assert not {'trade','mid'}.intersection(case['whole']['accounts'])
            assert len(case['whole']['accounts'])==8
    print('OK XAUUSD eight windows, no fabricated trade basis')


if __name__=='__main__':
    for test in (legacy,gold):
        with TemporaryDirectory() as directory:
            test(directory)
