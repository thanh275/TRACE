"""Second implementation of the multi-session sample, using only the public core protocol."""
import json
import os
import subprocess
import tempfile


def replay(folder, new):
    ops = [dict(op='open', gen=0), dict(op='bench_read', gen=1)]
    if new:
        for j, seconds in enumerate([None, 60, 1, 14400]):
            if j:
                ops.append(dict(op='bench_set', gen=1, revision=j-1, latest=j,
                                field='personal_s', seconds=seconds))
            ops.append(dict(op='bench_run', gen=1, revision=j, latest=j))
    ops.append(dict(op='quit', gen=1))
    data = ''.join(json.dumps(dict(v=1, id='M', **op)) + '\n' for op in ops)
    raw = subprocess.check_output([os.getenv('TRACE_TEST_CORE', 'target/release/trace-core'),
                                   folder], input=data, text=True, timeout=15)
    rows = [json.loads(line) for line in raw.splitlines()]
    assert len(rows) == len(ops) and rows[-1]['closed'] and all('error' not in r for r in rows)
    return [r['report'] for r, op in zip(rows, ops)
            if op['op'] == ('bench_run' if new else 'bench_read')]


def mid(day, ticks):
    dist = abs((ticks + 137*day) % 1200 - 600)
    return (int((300-dist)*(day % 3+1)/3) + int(ticks*(day % 5-2)/120)
            + (ticks*17 + day*11) % 37)


def series(personal, delay, fee, key):
    for day in range(4, 28):
        pairs = []
        for i in range(12):
            slot = (day+i) % 12
            if slot == 4:
                continue
            quiet = slot in (0, 8)
            h = personal if quiet else (5, 300, 3600)[slot % 3]
            ref = dict(cash=0, standard=300, personal=personal, control=0 if quiet else h)[key]
            start = 120 + 720*i
            entry = start + delay*4 + 1

            def net(seconds,entry=entry,start=start,day=day):
                if seconds == 0:
                    return 0
                if seconds and entry < start+4*seconds < 28800:
                    return mid(day, start+4*seconds) - mid(day, entry) - fee

            a, b = net(h), net(ref)
            if None not in (a, b):
                pairs.append((a, b))
        yield [len(pairs), sum(a for a, b in pairs), sum(b for a, b in pairs)]


def interval(samples, size):
    rng, draws = 712367, []
    for _ in range(2000):
        n = total = 0
        for _ in range(24//size):
            rng = (1664525*rng+1013904223) % 2**32
            j = rng*24//2**32
            for count, a, b in (samples+samples)[j:j+size]:
                n += count
                total += a-b
        draws.append((1 if total >= 0 else -1)*((2000*abs(total)+n)//(2*n)))
    draws.sort()
    return [draws[49], draws[1949]]


with tempfile.TemporaryDirectory() as path:
    reports = replay(path, True)
    assert replay(path, False) == reports[-1:]
    assert len(reports) == 4
    for r, p in zip(reports, [None, 60, 1, 14400]):
        v = r['validation']
        assert r['personal_s'] == p and r['standard_s'] == 300 and r['risk_cents'] == 1000
        assert v['simulated'] and not v['approved'] and not v['sealed_access']
        assert [v[k] for k in ('warmup','evaluated','sealed','repeats')] == [4,24,4,2000]
        assert v['splits'] == [dict(first=4*j+1,last=4*j+4,past=44*j,score=44,
                                    excluded_to_date=4*j+4) for j in range(1,7)]
        assert len(v['cases']) == 8
        for i, c in enumerate(v['cases']):
            delay, fee = [1,3,5,10][i//2], (6,20)[i % 2]
            assert (c['delay_s'], c['stress'], c['cost_cents']) == (delay, bool(i%2), fee)
            assert (c['scheduled'], c['missing'], c['silent']) == (288, 24, 48)
            assert c['outside'] == 48*(p == 14400) and c['unset'] == 48*(p is None)
            assert c['expired'] == 48*(p == 1)+72*(delay >= 5)
            assert sum(c[k] for k in ('missing','outside','unset','expired'))+c['cash']['count']==288
            for key in ('cash','standard','personal','control'):
                a = c[key]
                expected = list(series(p, delay, fee, key))
                assert a['series'] == expected
                assert [a[k] for k in ('count','main_cents','other_cents')] == list(map(sum, zip(*expected)))
                assert a['positive_sessions'] == sum(x > y for _, x, y in expected)
                if not a['count']:
                    assert a['blocks'] == [None]*3
                elif p == 60 and i == 0:
                    assert a['blocks'] == [interval(expected, b) for b in (1,2,4)]
print('PASS 4 profiles, 32 scenarios, 3072 paired session totals, 12 bootstrap intervals, restart')
