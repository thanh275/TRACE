"""Cross-check 115C against M4 labels, including rewinding over persisted scores."""
import html
import json
import math
import os
import subprocess
import tempfile

binary = os.environ.get('TRACE_TEST_CORE', 'target/release/trace-core')
bases = ('mid', 'trade')
classes = ['up', 'flat', 'down']
scored = peak = 0


def call(op, invalid=False, **args):
    global gen
    print(json.dumps(dict(v=1, op=op, gen=gen, **args)), file=proc.stdin, flush=True)
    data = json.loads(proc.stdout.readline())
    assert ('error' in data) == invalid, (args, data.get('error'))
    gen = data.get('gen', gen)
    return data


def launch():
    global gen, proc
    gen = 0
    proc = subprocess.Popen([binary, folder], stdin=-1, stdout=-1, text=True)
    call('init')
    call('open', id='M')


def close():
    call('quit')
    assert proc.wait(timeout=3) == 0
    proc.stdin.close()
    proc.stdout.close()


def review(t, **options):
    call('view', at=t, basis='mid')
    args = dict(at=t, id='M', horizon=5, issue=3000, method='fixed')
    args.update(options)
    return call('review', **args)


def audit(d, a, method):
    global scored, peak
    assert a['simulated'] and a['version'] == 'paired-demo-v1' and a['method'] == method
    assert all(a[k] == d[k] for k in ('scope', 'as_of_ms', 'horizon_s'))
    assert a['classes'] == classes and len(d['rows']) == len(a['rows'])
    pairs = []
    for r, z in zip(d['rows'], a['rows']):
        assert (r['issue_ms'], r['target_ms']) == (z['issue_ms'], z['target_ms'])
        for k in bases:
            out, ref = z[k], r[k]
            if ref['status'] == 'channel':
                assert out == {'state': 'channel'}
                continue
            width = d['fixed_band'] if method == 'fixed' else ref['adaptive_band']
            if width is None:
                assert out == {'state': 'history'}
                continue
            assert out['band'] == width and out['input_id'] == ref['start']['id']
            assert out['cutoff_ms'] == ref['start']['known_ms'] <= r['issue_ms']
            p = out['p']
            assert len(p) == 3 and min(p) >= 0 and math.isclose(sum(p), 1.)
            assert out['direction'] == (classes[p.index(max(p))] if p.count(max(p)) == 1 else None)
            if not ref[method]:
                assert out['state'] == ref['status']
                assert not {'outcome', 'log_loss', 'brier'}.intersection(out)
                continue
            assert out['state'] == 'scored' and out['outcome'] == ref[method]
            i = classes.index(ref[method])
            assert math.isclose(out['log_loss'], -math.log(p[i]))
            assert math.isclose(out['brier'], sum((v - (j == i))**2 for j, v in enumerate(p)))
            scored += 1
        if all(z[k]['state'] == 'scored' for k in bases):
            pairs.append(z)
        if any('p' not in z[k] for k in bases):
            expected = 'incomplete'
        elif any(z[k]['direction'] is None for k in bases):
            expected = 'tie'
        else:
            expected = 'agree' if z['mid']['direction'] == z['trade']['direction'] else 'conflict'
        assert z['comparison'] == expected
    s = a['summary']
    assert s['paired'] == len(pairs)
    for k in bases:
        for metric in ('log_loss', 'brier'):
            if not pairs:
                assert s[k][metric] is None
            else:
                assert math.isclose(s[k][metric], math.fsum(x[k][metric] for x in pairs)/len(pairs))
    for k in bases:
        rel = s['reliability'][k]
        observed = [z for z in a['rows'] if z[k]['state'] == 'scored']
        assert len(observed) == rel['scored']
        seconds = set()
        last_end = count = 0
        bins = {}
        for z in observed:
            seconds.update(range(z['issue_ms'], z['target_ms'], 1000))
            if z['issue_ms'] >= last_end:
                count += 1
                last_end = z['target_ms']
            for cl, p in zip(classes, z[k]['p']):
                b = bins.setdefault((cl, p), [0, 0])
                b[0] += 1
                b[1] += int(z[k]['outcome'] == cl)
        assert rel['covered_ms'] == 1000*len(seconds) and rel['non_overlapping'] == count
        assert len(bins) == len(rel['bins'])
        assert bins == {(x['class'], x['p']): [x['count'], x['hits']] for x in rel['bins']}
    examples = a['horizon_examples']
    if a['scope'] in ('M', 'M3'):
        assert [x['common_s'] for x in examples] == [None, 300, None, None]
        assert examples[0]['mid']['seconds'] == 300 and examples[0]['trade']['seconds'] == 900
        assert examples[2]['mid']['leaders'] == [300, 900]
    else:
        assert len(examples) == 1 and examples[0]['common_s'] is None
        for k, bit in [('mid', 2), ('trade', 1)]:
            assert examples[0][k]['state'] == ('insufficient' if int(a['scope'][1]) & bit else 'disabled')
    encoded = html.escape(json.dumps(dict(d, probability=a), separators=(',', ':')))
    peak = max(peak, len(encoded.encode()))
    assert peak < 970000


with tempfile.TemporaryDirectory() as folder:
    launch()
    for opt in [dict(id='Q'), dict(at=7000), dict(horizon=4), dict(method='personal'),
                dict(issue=0), dict(issue=3001), dict(issue=8000)]:
        review(7999, invalid=True, **opt)
    first = review(7999)
    assert first['announce'] and first['review']['rows'][2]['comparison'] == 'conflict'
    assert all(first['review']['rows'][2][k]['state'] == 'pending' for k in bases)
    result = review(8000)
    assert not result['announce'] and math.isclose(result['review']['rows'][2]['mid']['brier'], 0.245, abs_tol=1e-14, rel_tol=0)
    assert review(8000, method='adaptive')['announce']
    assert review(8000, horizon=3)['announce']
    for issue in (1000, 2000, 4000):
        assert not review(8000, issue=issue)['announce']
    close()
    launch()
    assert review(7999)['review'] == first['review']
    assert not review(7999)['announce']
    assert review(8000)['review'] == result['review']
    for mask in range(1, 8):
        key = 'M' if mask == 7 else 'M' + str(mask)
        call('open', id=key)
        for t in (45000, 120000):
            for h in ([1, 3, 5, 10, 15, 30, 60] if mask == 7 else [5]):
                call('view', at=t, basis='mid')
                labels = call('labels', id=key, at=t, horizon=h)['labels']
                for m in ('fixed', 'adaptive'):
                    x = review(t, id=key, horizon=h, method=m)
                    audit(labels, x['review'], m)
                    if mask == 7 and h == 5:
                        assert x['review']['summary']['paired'] == t//1000 - h - 2*(m == 'adaptive')
                    if mask & 3 != 3:
                        assert not x['announce']
    close()
print('OK 115C', scored, 'scores including repeats, 7 masks, 7 horizons, 2 rules, peak escaped JSON', peak, 'bytes')
print('OK before/at target, no future on rewind, no duplicates on relaunch, ties and missing inputs')
print('OK 52B, 116C class-wise counts, union of time intervals, four horizon scenarios, disabled channel isolation')
