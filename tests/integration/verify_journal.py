"""Validate the native workspace segment and the actual local export."""
from pathlib import Path
import sys,json
root=Path(sys.argv[1])
events=[json.loads(l) for l in (root/'M2/result.jsonl').read_text().splitlines()]
assert any(e.get('workspace') for e in events)
data=[json.loads(f.read_text()) for f in (root/'Reports').glob('*.json')]
journal=[x for x in data if x.get('schema')=='TRACE-paper-1']
if __name__=='__main__':
    assert len(journal)==1 and journal[0]['final']
    report=journal[0]
    assert report['frame']==900 and report['kind']=='trade'
    assert len(report['records'])==report['fullStudy']['closed']>0
    assert all(x['trade']['plan']['origin']=='csv' for x in report['records'])
    assert all(abs(sum(x[leg] for x in report['records'])-report['fullStudy'][leg])<1e-6 for leg in ('managed','fixed'))
    assert report['filtered']['count']==len(report['records'])
    perf=report['filtered']['performance']
    assert perf['count']==perf['better']+perf['worse']+perf['equal']==len(report['records'])
    for i,k in enumerate(['fixed','managed']):
        assert abs(perf[k]['net']-report['fullStudy'][k])<1e-6
        assert abs(perf[k]['drawdown']-report['fullStudy']['drawdowns'][i])<1e-6
    assert all(abs(report['filtered'][k]-report['fullStudy'][k])<1e-6 for k in ['fixed','managed'])
    replay,=[x for x in data if x.get('schema')=='TRACE-rehearsal-1']
    assert replay['source']=='CSV' and [a['frame'] for a in replay['runs']]==[900,3600]
    for a in replay['runs']:
        assert a['minutes']<=1800 and a['warm']==0 and a['full']>0 and len(a['log'])<=64
        assert a['metrics']['predicted']<=a['metrics']['observed']<a['full']
    comparison,=[x for x in data if x.get('schema')=='TRACE-comparison-2']
    assert comparison['final'] and len(comparison['books'])==len(comparison['results']['summary'])==2
    assert len(comparison['results']['pairs'])==1
    assert all('packet' not in r for r in comparison['records'])
    rr,=[x for x in data if x.get('schema')=='TRACE-rr-1']
    assert rr['query']['origin']=='csv' and len(rr['records'])==80
    assert rr['ratios']==[1,1.5,2,3] and len(rr['groups'])==1
    sample=[r for r in rr['records'] if r['common']]
    assert len(sample)==rr['groups'][0]['common']>0
    for rec in sample:
        assert len({(v['amount'],v['price'],v['stop'],v['risk']) for v in rec['variants']})==1
        assert all(v['end']<=rr['cutoff'] for v in rec['variants'])
    for i,col in enumerate(rr['groups'][0]['variants']):
        assert abs(sum(r['variants'][i]['r'] for r in sample)/len(sample)-col['meanR'])<1e-8
    print('OK native journal, M1 playback and paired RR JSON export')
