"""Validate an entire macOS graphical run; refuse partial or mixed sessions."""
from pathlib import Path
import json,html,sys,statistics,math
root=Path(sys.argv[1])
integrated=root.name=='checks'
version='build20' if integrated else root.name
events=[json.loads(l) for l in (root/'M2/result.jsonl').read_text().splitlines()]
expected=json.loads(Path('tests/fixtures/gold.json').read_text())['expected']['basis']
assert not any('error' in x for x in events)
if integrated:assert any(x.get('workspace') for x in events)
assert {x['basis'] for x in events if 'basis' in x}==set(expected)
assert {x['trend'] for x in events if x.get('stored')}=={'canvas','lwc'}
assert {x['speed'] for x in events if x.get('q')}=={'.5','1','2','5'}
assert len({x['core'] for x in events if 'core' in x})==1
assert any(x.get('second_launch') for x in events)
assert any(x.get('background_windows')==0 and x['at']==1000 and x['id']=='Q' for x in events)
assert any(x.get('reopened') for x in events)
assert any(e.get('preflight') for e in events)
assert any(e.get('monitor') and e.get('seek') for e in events)
assert events[-2].get('ok') and events[-1].get('quit')
sizes=set()
results=set()
for x in events:
    if 'basis' in x:
        ref=expected[x['basis']]
        assert x['values']==list(ref['at_300s'].values()) and x['close']==float(ref['ohlc_5m'][-1])
    if 'engine' not in x:continue
    n=x['windows']
    results.add((x['engine'],n))
    assert len(x['samples'])==n
    times=[]
    for row in x['samples'].values():
        assert row['engine']==x['engine'] and row['count']==300 and row['maxError']<1e-8
        assert len(row['ms'])==16
        sizes.add(tuple(row['size']))
        times.extend(row['ms'])
    assert x['host_rss']>0 and x['core_rss']>0
    print(f"{x['engine']} {n} | {len(times)} samples, p50 {statistics.median(times)} ms, p95 {sorted(times)[math.ceil(.95*len(times))-1]} ms | Tauri {x['host_rss']/2**20:.2f} MiB, core {x['core_rss']/2**20:.2f} MiB")
assert len(sizes)==1 and results=={(k,n) for k in ('canvas','lwc') for n in (1,3)}
reports=root/'Reports'
data=[json.loads(f.read_text()) for f in reports.glob('*.json')]
data=[x for x in data if x.get('schema') not in ('TRACE-paper-1','TRACE-rr-1','TRACE-comparison-2','TRACE-rehearsal-1')]
web=[json.loads(html.unescape(f.read_text().split('<pre>')[1].split('</pre>')[0])) for f in reports.glob('*.html')]
assert len(data)==len(web) and all(r in web for r in data)
j=next(r for r in data if 'Nến và ID' in r)
if version in ('build7','build8','build9','build10','build11','build12','build13','build14','build15','build16','build17','build18','build19','build20'):
    assert len(data)==(8 if version=='build20' else 7 if version in ('build18','build19','build20') else 6 if version=='build17' else 5 if version=='build16' else 4 if version=='build15' else 3 if version in ('build11','build12','build13','build14','build15','build16','build17','build18','build19','build20') else 2)
    assert any(x.get('m4') and x['choices']==17 and x['paired']==38 for x in events)
    d=next(r for r in data if r.get('version') in ('M4-sim-1','M4-sim-2'))
    assert d['summary']['all_four']==38 and len(d['rows'])==45
    assert d['rows'][2]['mid']['fixed']=='up' and d['rows'][2]['trade']['fixed']=='flat'
    assert not any('end' in r[b] for r in d['rows'][40:] for b in ('mid','trade'))
    print('OK M4 native, horizon, four labels, JSON/HTML snapshot, no future prices')
assert j['Nến và ID'][0]['ids']==['t1','t2','t3']
assert j['Tổng hợp']['volume']=={'buy':.023,'sell':.007,'delta':.016}
print('OK',sizes,'| single writer, close/reopen, quit, 4 speeds, indicators, trend, selective HTML/JSON')
if any('m3' in x for x in events) or version in ('build5','build6','build7','build8','build9','build10','build11','build12','build13','build14','build15','build16','build17','build18','build19','build20'):
    assert {x['m3'] for x in events if x.get('rewind') and x.get('recovered') and x.get('levels')==10}=={'lwc','canvas'}
    print('OK M3, both renderers, 5/10 levels, gap, recovery, rewind, monitoring, preview')

if version in ('build6','build7','build8','build9','build10','build11','build12','build13','build14','build15','build16','build17','build18','build19','build20'):
    assert [x['mask'] for x in events if x.get('build6') and x.get('channels')]==list(range(1,8))
    print('OK 7 channel selections, interval, depth plot, incident lifecycle, volume indicator gating')
    assert any(x.get('compare') and x.get('cvd') for x in events)
    print('OK session comparison, suggestion reset, CVD across interval changes')

if version in ('build8','build9','build10','build11','build12','build13','build14','build15','build16','build17','build18','build19','build20'):
    assert any(x.get('path114') for x in events)
    assert d['personal']=={'upper':300,'lower':400}
    z=d['rows'][2]['mid']['path']
    assert z['rise']==294 and z['decline']==1352 and z['fixed']['upper']['known_ms']==7500
    assert z['personal']['first']=='lower' and z['personal']['upper'] is None
    assert all('path' not in r[b] for r in d['rows'][40:] for b in ['mid','trade'])
    print('OK 114C manual limits, chart, missing threshold, two price types, saved per horizon, JSON and HTML')

if version in ('build9','build10','build11','build12','build13','build14','build15','build16','build17','build18','build19','build20'):
    windows=next(x['multi115'] for x in events if 'multi115' in x)
    assert len(windows)==3 and sum(w['alerts'] for w in windows)==1
    assert all(w['cards']==1 and w['issue']=='40000' for w in windows)
    demo=d['probability']
    assert demo['summary']['paired']==40 and demo['simulated'] is True
    assert demo['rows'][2]['comparison']=='conflict'
    assert demo['rows'][2]['mid']['direction']=='up' and demo['rows'][2]['trade']['direction']=='down'
    assert all('brier' not in p[b] for p in demo['rows'][40:] for b in ['mid','trade'])
    print('OK 115C one announcement for three windows, separate forecasts and outcomes in JSON and HTML')

if version in ('build10','build11','build12','build13','build14','build15','build16','build17','build18','build19','build20'):
    assert any(x.get('paired116') for x in events)
    assert demo['example_index'] == 0
    assert [r['common_s'] for r in demo['horizon_examples']] == [None,300,None,None]
    assert all(v['non_overlapping'] == 8 for v in demo['summary']['reliability'].values())
    assert any('Chưa có khung chung' in f.read_text().split('<pre>')[0] and
               '8 đoạn không chồng lấn' in f.read_text().split('<pre>')[0] for f in reports.glob('*.html'))
    print('OK 116C joint notice, four scenarios, horizon unchanged, class counts and coverage in exported reports')

if version in ('build11','build12','build13','build14','build15','build16','build17','build18','build19','build20'):
    assert any(x.get('bench121') for x in events)
    b=next(r for r in data if r.get('version')=='benchmark-demo-1')
    assert (b['run'],b['standard_s'],b['personal_s'])==(2,180,60)
    assert b['partial_delays_s']==[1,3] and not b['notify']
    assert [x['delay_s'] for x in b['cases']]==[1,3,5,10]
    assert any('Vượt chuẩn, chưa vượt khung cá nhân' in f.read_text().split('<pre>')[0] for f in reports.glob('*.html'))
    print('OK 117C–121C lock, explicit selection, silence, passive status, all delays and HTML/JSON')

if version in ('build12','build13','build14','build15','build16','build17','build18','build19','build20'):
    assert any(x.get('validation12') for x in events)
    assert len(b['validation']['cases'])==8 and not b['validation']['sealed_access']
    assert any('Kiểm định 24 phiên' in f.read_text().split('<pre>')[0] for f in reports.glob('*.html'))
    print('OK 24 sessions, eight scenarios, plot, four comparators and exports')

if version in ('build13','build14','build15','build16','build17','build18','build19','build20'):
    assert any(x.get('paper125') for x in events)
    assert any(x.get('deepseekBlocked') for x in events)
    print('OK M5 independent wallets, risk units, partial fills, close, blank new group, DeepSeek off and local flow')

if version in ('build14','build15','build16','build17','build18','build19','build20'):
    assert all(any(x.get(f) for x in events) for f in ['budgetHome','protected128'])
    print('OK standalone settings, shared limits, independent time zones, group lifecycle, explicit size reduction')

if version in ('build15','build16','build17','build18','build19','build20'):
    assert any(x.get('exits132') for x in events)
    e=next(x for x in data if x.get('version')=='M5-exit-1')
    assert set(e['config'])=={'currency','fee'} and 'risk_cap' not in e
    assert e['as_of']==75000 and e['plan']['activate']==25 and e['plan']['gap']==25
    assert [x['delay'] for x in e['cases']]==[1,3,5,10]
    assert all([y['kind'] for y in x['rows']]==['time','fixed','vol','pivots','trail'] for x in e['cases'])
    assert any('So cách thoát · Mô phỏng' in p.read_text() for p in reports.glob('*.html'))
    print('OK 130C–132C paired sizing, adaptive levels, locked trailing, seek, export, rewind')

if version in ('build16','build17','build18','build19','build20'):
    assert any(x.get('guard136') for x in events)
    guard=next(x for x in data if x.get('version')=='M5-guard-1')
    assert guard['curve']==[[45000,15000000],[45000,14998480],[45000,14996980]]
    assert guard['summary']['session_locked'] and guard['summary']['day_locked']
    assert guard['summary']['losses']==guard['summary']['cancelled']==1
    assert guard['events'][1]['net']==-3020 and guard['balance']['fee']==3000
    assert any('Nhật ký bảo vệ · Của tôi' in p.read_text() and '<svg' in p.read_text() for p in reports.glob('*.html'))
    print('OK 133C–136C optional thresholds, isolated alerts, cancellation, disabled entries, manual close')

if version in ('build17','build18','build19','build20'):
    assert any(x.get('research140') for x in events)
    r=next(x for x in data if x.get('version')=='M5-research-1')
    assert r['as_of']==120000 and r['start']==45000 and r['personal'] is None
    assert len(r['signals'])==10 and all(len(s['scores'])==17 for s in r['signals'])
    assert [c['delay'] for c in r['cases']]==[1,3,5,10]
    a={x['role']:x for x in r['cases'][0]['accounts']}
    assert len(a)==8 and a['personal']['net']==0
    assert [e['kind'] for e in a['main']['events'][:6]]==['buy','same','opposite','same','time','conflict']
    assert a['early']['events'][2]['kind']=='early' and a['early']['events'][2]['at']==52000
    assert any('Nhóm nghiên cứu · Mô phỏng' in p.read_text() for p in reports.glob('*.html'))
    print('OK 137C–140C independent branches, absent preference, audit trail and replay')

if version in ('build18','build19','build20'):
    assert any(e.get('series144') for e in events)
    s=next(x for x in data if x.get('version')=='M5-series-1')
    assert s['curve']=='adaptive' and [c['delay'] for c in s['cases']]==[1,3,5,10]
    first=s['cases'][0]
    assert first['whole']['delta']==-3 and first['whole']['paired']['delta']==848
    assert first['whole']['paired']['count']==2 and first['whole']['paired']['early_only']==1
    assert first['whole']['accounts']['adaptive']['net']==-2068
    assert [x['reset']['accounts']['main']['start'] for x in first['sessions']]==[100000000]*2
    assert [x['carry']['accounts']['main']['end'] for x in first['sessions']]==[99998540,99999439]
    assert any('So nhiều phiên' in p.read_text() and '<svg' in p.read_text() for p in reports.glob('*.html'))
    print('OK 141C–144C whole vs matched exits, rolling vs fixed capital, separate C and reduction')

if version in ('build19','build20'):
    assert any(e.get('stability19') for e in events)
    assert b['validation']['family']['size']==s['family']['size']==96
    assert b['validation']['family']['computed']>0 and s['family']['computed']==0
    assert s['family']['winner'] is None and not b['validation']['family']['approved']
    assert s['cases'][0]['stability']['early']['available']==2
    assert sum('p Holm' in p.read_text().split('<pre>')[0] for p in reports.glob('*.html'))==2
    print('OK stability in M4 and M5, block control, chart, retained family on filtered export')

if version=='build20':
    assert any(e.get('study164') and e.get('parallel171') and e.get('visibility174') for e in events)
    assert any(e.get('confirmation20') and e.get('response159') for e in events)
    cf=next(x for x in data if x.get('version')=='M4-confirm-1')
    assert cf['dataset']['first']==29 and cf['dataset']['last']==32 and cf['candidate']==2
    assert cf['result']['size']==32 and cf['result']['computed']==0 and cf['group_count']==2
    assert cf['policy']['margin_milli_r']==20 and cf['policy']['alpha_bp']==500
    assert len(cf['result']['cases'])==8 and all(len(c['series'])==4 and c['candidate']==2 for c in cf['result']['cases'])
    print('OK 145C–148C native group, manual consent, report only, filtered HTML and JSON')

if integrated:
    assert any(x.get('desk') and x['studies']>=55 and x.get('preview') and x.get('alerts') for x in events)
    print('OK integrated shadow replay, news, notes, layouts and market control')
