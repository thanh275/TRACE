"""Two concurrent archives keep independent live watermarks, with restart."""
from pathlib import Path
from tempfile import TemporaryDirectory
from paper import core
with TemporaryDirectory() as d:
    with core(d) as c:
        def update(action,**kw):
            return c('space',action=action,revision=c('space_read')['space']['revision'],**kw)
        for p,s in [('spot','BTCUSDT'),('metal','XAUUSD')]:
            update('save',tab=dict(symbol=s,product=p,account=1,frame=900,apiSlot=1,capital=1000000,shared=False,risk=100,rrMode='auto',rr=None,notify=False,paper=False),mode='off')
            update('online',key=p+'-'+s,enabled=True,minutes=5,allHistory=True,consent='PUBLIC_M1' if p=='spot' else 'EXNESS_DEMO_BID_M1')
        jobs=c('minute_jobs')['jobs']
        assert len(jobs)==4 and not any(j.get('download') for j in jobs[:2])
        for j in jobs[:2]:
            bars=[[j['start']+i*60,100,102,98,101]+([2,1] if j['product']=='spot' else []) for i in range(5)]
            c('minute_page',job=j,bars=bars,through=j['start']+300)
        btc,ex=jobs[2:]
        cutoff=btc['limit']
        page=dict(job=btc,bars=[[cutoff-180,101,102,99,100,2,1],[cutoff-120,[(cutoff-120)*1000,1,2,1,2,4,(cutoff-120)*1000,7,3,2,3,0]],[cutoff-60,100,103,99,102,2,1]])
        assert c('minute_page',**page)['targets'][0]['download']['done']
        c('minute_page',fail=True,**page)
        c('minute_page',job=ex,bars=[[ex['start'],100,102,98,101]],through=ex['end'])
        old=c('space_read')['space']
        assert old['tabs'][1]['download']['rows']==1
        assert old['tabs'][0]['latestBar']==cutoff+300
        assert old['tabs'][0]['download']['rejected']==1
        assert list((Path(d)/'Markets/Binance/BTCUSDT').glob('rejected-*.json'))
        assert c('study_read',key='metal-XAUUSD')['state']['count']<2
    with core(d) as c:
        assert c('space_read')['space']==old
        j,=[x for x in c('minute_jobs')['jobs'] if x.get('download')]
        assert j['start']==ex['end']
        for name in ['Binance/BTCUSDT','Exness/XAUUSD']:
            assert list((Path(d)/'Markets'/name).glob('*.m1'))
        def chart(key,frame,start,end,**kw):
            return c('space_chart',key=key,revision=old['revision'],frame=frame,**{'from':start,'to':end},**kw)
        key='spot-BTCUSDT'
        raw=chart(key,60,cutoff-180,cutoff+300)
        assert len(raw['bars'])==7 and raw['sources']==[60]
        mid=cutoff//900*900
        grouped=chart(key,900,mid-900,mid+1800)
        assert sum(b[5] for b in grouped['bars'])==14 and grouped['partial']
        chart(key,60,0,86400*100,fail=True)
        chart('metal-BTCUSDT',60,cutoff-60,cutoff,fail=True)
        import json
        start=1501200000//2592000*2592000
        f=Path(d)/'Markets/Exness/XAUUSD'/f'bn-exm_XAUUSD-{start}.h1'
        f.write_text(json.dumps([[start,10,15,9,13],[start+3600,13,16,11,14]]))
        assert chart('metal-XAUUSD',60,start,start+7200)['bars']==[]
        assert chart('metal-XAUUSD',7200,start,start+7200)==dict(bars=[[start,10,16,9,14]],sources=[3600],partial=[])
        assert c('space_read')['space']==old
        update('online',key='metal-XAUUSD',enabled=False)
        assert not any(x.get('download') for x in c('minute_jobs')['jobs'])
        assert len(c('space_data',revision=c('space_read')['space']['revision'],key='spot-BTCUSDT')['bars'])==7
print('OK two venues, older bars, live cursors, pause, completion and restart')
