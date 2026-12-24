"""Recheck saved self-test snapshots without starting the GUI."""
import html,json,statistics
from pathlib import Path
path=Path('evidence/mac')
expected=json.loads(Path('tests/fixtures/gold.json').read_text())['expected']['basis']
lines=[json.loads(l) for l in (path/'v020.jsonl').read_text().splitlines()]
assert lines[-1]['ok']
assert len({x['basis'] for x in lines if 'basis' in x})==3
for x in lines:
    if 'basis' in x:
        assert x['values']==list(expected[x['basis']]['at_300s'].values())
        print(x['basis'],x['values'],'OK')
    if 'engine' in x:
        assert x['count']==300
        print(x['engine'],x['windows'],x['size'],statistics.median(x['ms']),'ms median')
report=json.loads(next(path.glob('TRACE-*.json')).read_text())
assert report==json.loads(html.unescape(next(path.glob('TRACE-*.html')).read_text().split('<pre>')[1].split('</pre>')[0]))
assert report['Tổng hợp']['volume']=={'buy':.023,'sell':.007,'delta':.016}
print('HTML == JSON | T OK')
