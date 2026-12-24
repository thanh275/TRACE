"""117C–121C. Calculate independent mock fills and replay persisted comparisons."""
import json
import os
import subprocess
import tempfile

binary = os.environ.get('TRACE_TEST_CORE', 'target/release/trace-core')
checks = 0


def call(op, bad=False, **kw):
    global gen
    print(json.dumps(dict(op=op, v=1, gen=gen, **kw)), file=proc.stdin, flush=True)
    data = json.loads(proc.stdout.readline())
    assert ('error' in data) == bad, (op, data.get('error'), kw)
    gen = data.get('gen', gen)
    return data


def start():
    global proc, gen
    gen = 0
    proc = subprocess.Popen([binary, folder], stdin=-1, stdout=-1, text=True)
    call('init')


def close():
    call('quit')
    assert proc.wait(timeout=4) == 0
    proc.stdout.close()
    proc.stdin.close()


def select(key):
    global info
    call('open', id=key)
    info = call('bench_read', id=key)


def edit(op, **kw):
    global info
    info = call(op, id=info['id'], latest=info['latest'], revision=info['prefs']['revision'], **kw)
    return info['report']


def audit(report):
    global checks
    assert report['simulated'] and not report['notify']
    assert report['duration_s'] == 7200 and report['risk_cents'] == 1000
    assert [c['delay_s'] for c in report['cases']] == [1, 3, 5, 10]
    base = {'BTCUSDT': 6400000, 'XAUUSD': 300000}[report['symbol']]
    def mid(ms):
        tick = ms//250
        return base - 200 + min(tick % 800, 800 - tick % 800) + tick*17 % 29 + (tick//120) % 37
    signals = [5, 300, None, 3600, None, 5, None, 300, 900, None, 5, 3600]
    partial = []
    for c in report['cases']:
        assert len(c['rows']) == 12
        for i, z in enumerate(c['rows']):
            issued = 30000 + 180000*i
            entry = issued + 250 + c['delay_s']*1000
            assert (z['issue_ms'], z['display_ms'], z['reaction_ms']) == (issued, issued+250, entry)
            assert z['suggestion_s'] == signals[i]
            assert z['decision'] == ('missing' if i == 4 else 'suggested' if signals[i] else 'silent')
            for key in ['standard', 'personal', 'main', 'control']:
                s = z[key]
                h = report['standard_s'] if key == 'standard' else report['personal_s']
                if key in ('main', 'control') and signals[i]:
                    h = signals[i]
                if i == 4:
                    assert s == {'state': 'missing'}
                elif key == 'control' and signals[i] is None:
                    assert s == {'state': 'idle', 'net_cents': 0}
                elif h is None:
                    assert s == {'state': 'unset'}
                else:
                    end = issued + 1000*h
                    assert s['horizon_s'] == h and s['target_ms'] == end
                    if end <= entry or end > 7200000:
                        assert s['state'] == ('expired' if end <= entry else 'outside')
                        assert not {'net_cents', 'bid_cents', 'ask_cents'}.intersection(s)
                    else:
                        assert s['state'] == 'scored'
                        assert s['ask_cents'] == mid(entry)+2 and s['bid_cents'] == mid(end)-2
                        assert s['net_cents'] == mid(end)-mid(entry)-6
                checks += 1
        for k in ('missing','outside','scored','expired','unset'):
            assert c[k] == sum(r['main']['state'] == k for r in c['rows'])
        for name in ['joint','vs_standard','vs_personal','vs_control']:
            keys = ['main','control','standard','personal'] if name == 'joint' else ['main',name[3:]]
            matched = [v for v in c['rows'] if all('net_cents' in v[k] for k in keys)]
            assert c[name]['count'] == len(matched)
            assert c[name]['issues_ms'] == [v['issue_ms'] for v in matched]
            for k in keys:
                assert c[name][k] == (sum(v[k]['net_cents'] for v in matched) if matched else None)
        j = c['joint']
        if j['count'] and j['standard'] < j['main'] <= j['personal']:
            partial.append(c['delay_s'])
            assert c['status'] == 'above_standard_only'
    assert report['partial_delays_s'] == partial


with tempfile.TemporaryDirectory() as folder:
    start()
    select('M')
    assert info['prefs'] == dict(revision=0, standard_s=300, personal_s=None)
    for h in [0, 4, -10, True, '60', 2.5, None]:
        call('bench_set', bad=True, id='M', field='standard_s', seconds=h, revision=0, latest=0)
    call('bench_read', bad=True, id='Q')
    call('bench_read', bad=True, id='M', run=1)
    first = edit('bench_run')
    audit(first)
    call('bench_run', bad=True, id='M', revision=0, latest=0)
    edit('bench_set', field='personal_s', seconds=60)
    call('bench_set', bad=True, id='M', revision=0, latest=1, field='standard_s', seconds=5)
    edit('bench_set', field='standard_s', seconds=180)
    second = edit('bench_run')
    audit(second)
    assert second['partial_delays_s'] == [1, 3]
    assert call('init')['bench'] == {'run': 2, 'partial': [1, 3]}
    call('labels', id='M', at=0, horizon=900)
    assert call('bench_read', id='M')['prefs']['personal_s'] == 60
    close()
    start()
    select('M')
    assert info['report'] == second and call('bench_read', id='M', run=1)['report'] == first
    assert len(info['horizons']) == 17
    for h in info['horizons']:
        edit('bench_set', field='personal_s', seconds=h)
        audit(edit('bench_run'))
    edit('bench_set', field='personal_s', seconds=None)
    for key in ['M1','M2','M3','M4','M5','M6','T']:
        select(key)
        assert info['latest'] == 0 and info['prefs']['standard_s'] == 180
        if key in ('M2','M3','M6'):
            audit(edit('bench_run'))
        else:
            call('bench_run', bad=True, id=key, revision=info['prefs']['revision'], latest=0)
    select('L')
    assert info['prefs'] == dict(revision=0, standard_s=300, personal_s=None)
    edit('bench_set', field='personal_s', seconds=3600)
    gold = edit('bench_run')
    audit(gold)
    select('M')
    assert info['prefs']['personal_s'] is None
    call('remove_pair', confirm=True)
    select('M')
    assert info['latest'] == 0 and info['report'] is None and info['prefs']['standard_s'] == 300
    select('L')
    assert info['report'] == gold
    close()
print('OK 117–121:',checks,'branch outcomes, 17 horizons, 4 delays, partial status, missing and expired')
print('OK explicit saves, stale writes blocked, immutable runs, restart, BTC/XAU isolation, channel masks, scoped removal')
