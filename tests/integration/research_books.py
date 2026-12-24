"""Check research accounts against the saved simulated tape, independent of the UI."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import sys
from paper import core, create, go, config

plan = dict(mode='fixture', steps=1, distance=4000, extra=100)
lock = dict(id='M', at=45000, run=1, revision=0, latest=1, count=0, pref_revision=0, plan=plan)


def price_check(report, tape):
    quotes = {p['known']:p['market'] for p in tape}
    assert [c['delay'] for c in report['cases']] == [1, 3, 5, 10]
    for case in report['cases']:
        assert len(case['accounts']) == 8
        for account in case['accounts']:
            entry, net, fees = None, 0, 0
            fee = 200 if account['role']=='stress' else 100
            for event in account['events']:
                kind, at = event['kind'], event['at']
                assert at <= report['as_of']
                if kind == 'buy':
                    assert entry is None and at == event['issue'] + case['delay'] * 1000
                    assert event['ask'] == quotes[at]['ask'] and event['steps'] == 1
                    entry = event
                    fees += fee
                elif kind in ('same','opposite'):
                    assert event['held']==entry['issue'] and event['held_end']==entry['end']
                elif kind in ('stop','time','early'):
                    assert entry and entry['issue'] == event['issue'] and event['bid']==quotes[at]['bid']
                    if kind=='time':
                        assert at==entry['end']
                    elif kind=='early':
                        assert account['role']=='early' and at==event['signal']+1000*case['delay']
                    else:
                        assert event['bid']<=entry['stop']
                    net += event['bid']-entry['ask']-2*fee
                    fees += fee
                    assert event['balance']==config['capital']+net
                    entry = None
            assert not entry and net==account['net'] and fees==account['wallet']['fee']
    for s in report['signals']:
        assert len(s['scores'])==17
        for q in s['scores']:
            end=s['at']+1000*q['h']
            if end>report['end']:
                assert q==dict(h=q['h'],status='outside')
                continue
            for k in ('trade','mid'):
                def value(t,k=k):
                    return tape[t//250-1]['a'] if k=='trade' else quotes[t]['ask']+quotes[t]['bid']
                delta=value(end)-value(s['at'])
                assert q[k]==(delta>0)-(delta<0)
                for model in ('base','candidate'):
                    assert q[model][k] == (q[k]==s[model][k])
    print('OK independent prices, deadlines, fees and directional scores', report['plan']['mode'])


def test(directory):
    def read(at, study=1):
        c('view',at=at,basis='mid')
        return c('lab_research_read',id='M',at=at,run=1,study=study)
    with core(directory) as c:
        go(c,at=44000)
        create(c,at=44000)
        c('view',at=45000,basis='mid')
        c('bench_set',id='M',latest=0,revision=0,field='personal_s',seconds=5)
        args={**lock,'pref_revision':1}
        orig=c('lab_read',id='M',at=45000)
        for bad in [dict(pref_revision=0),dict(latest=2),dict(revision=1),dict(at=45001),dict(count=1),
                    dict(run=2),dict(id='M3')]:
            c('lab_research_lock',fail=True,**{**args,**bad})
        for bad in [dict(mode='other'),dict(distance=0),dict(steps=-1),dict(steps=True),dict(extra=0)]:
            c('lab_research_lock',fail=True,**{**args,'plan':{**plan,**bad}})
        first=c('lab_research_lock',**args)
        c('lab_research_lock',fail=True,**args)
        assert 'report' not in read(44500)
        assert len(first['report']['signals'])==1
        prefix=read(49500)['report']
        assert all(s['at']<=49500 for s in prefix['signals'])
        assert all(q['status']!='scored' or s['at']+1000*q['h']<=49500
                   for s in prefix['signals'] for q in s['scores'])
        full=read(120000)['report']
        tape=[json.loads(x.split(' ',1)[1]) for x in (Path(directory)/'M.ndjson').read_text().splitlines()]
        price_check(full,tape)
        accounts={a['role']:a for a in full['cases'][0]['accounts']}
        assert {k:a['net'] for k,a in accounts.items()}==dict(personal=-1666,main=-753,candidate=-388,
            stress=-1353,mid=-1626,trade=-438,early=-756,silent=-1456)
        assert [(e['kind'],e['at']) for e in accounts['main']['events'][:6]]==[
            ('buy',46000),('same',49000),('opposite',52000),('same',55000),('time',60000),('conflict',60000)]
        assert accounts['early']['events'][2]['kind']=='early'
        assert accounts['early']['events'][2]['at']==52000
        assert read(49500)['report']==prefix and read(45000)==first
        assert c('lab_read',id='M',at=45000)==orig
        c('bench_set',id='M',latest=0,revision=1,field='personal_s',seconds=10)
        c('lab_research_lock',fail=True,**{**args,'count':1})
        c('lab_research_lock',**{**args,'count':1,'pref_revision':2,'plan':{**plan,'mode':'trend'}})
        new=read(120000,2)['report']
        assert new['personal']==10 and read(120000)['report']==full
        price_check(new,tape)
    with core(directory) as c:
        go(c)
        assert read(120000)['report']==full
        go(c,'M2')
        create(c,sym='M2')
        v=c('lab_research_read',id='M2',at=45000,run=1)
        c('lab_research_lock',fail=True,**{**lock,'id':'M2','pref_revision':v['pref_revision']})
        go(c)
        c('remove_pair',confirm=True)
        go(c)
        create(c)
        assert c('lab_research_read',id='M',at=45000,run=1)['count']==0
    print('OK immutable studies and preferences, unchanged manual wallets, rewind, restart, isolated channels and pair removal')


def crash(directory,marker):
    with core(directory) as c:
        go(c)
        create(c)
    with core(directory,marker) as c:
        go(c)
        c('lab_research_lock',ends=True,**lock)
    with core(directory) as c:
        go(c)
        saved=marker=='research_committed'
        assert c('lab_research_read',id='M',at=45000,run=1)['count']==int(saved)
        c('lab_research_lock',fail=saved,**lock)
        assert c('lab_read',id='M',at=45000)['revision']==0
    print('OK crash recovery',marker)


if __name__=='__main__':
    if '--cuts' in sys.argv:
        for point in ('research_lock','research_committed'):
            with TemporaryDirectory() as temp:
                crash(temp,point)
    else:
        with TemporaryDirectory() as temp:
            test(temp)
