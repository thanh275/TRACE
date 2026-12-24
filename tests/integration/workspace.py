"""Workspace IPC, isolated from network and personal profiles."""
from paper import core
from tempfile import TemporaryDirectory

def test():
    with TemporaryDirectory() as d:
        with core(d) as call:
            def write(op,**kw):
                return call('space',action=op,revision=w['revision'],**kw).get('space')
            assert call('init')['quota']==10**12
            w=call('space_read')['space']
            assert not w['tabs']
            tab=dict(product='spot',symbol='BTCUSDT',frame=900,risk=100,capital=1000000,
                     shared=True,rrMode='fixed',rr=200,notify=True,paper=True)
            w=write('save',tab=tab)
            first=w['active']
            call('space',action='save',revision=0,tab=tab,fail=True)
            for bad in [dict(rr=0),dict(risk=0),dict(capital=-1),dict(symbol='ALL'),dict(frame=0),dict(product='foo'),dict(short=True)]:
                write('save',tab=dict(tab,**bad),fail=True)
            write('save',tab=dict(tab,symbol='ETHUSDT',capital=5),fail=True)
            w=write('save',tab=dict(tab,symbol='ETHUSDT',rrMode='minimum'))
            assert w['tabs'][0]['wallet']==w['tabs'][1]['wallet']
            w=write('save',tab=dict(tab,product='futures',symbol='SOLUSDT',rrMode='auto',rr=None,shared=False))
            assert w['tabs'][2]['wallet']!=w['tabs'][0]['wallet']
            assert w['tabs'][2]['short'] and not w['tabs'][0]['short']
            fourth=dict(tab,symbol='XRPUSDT')
            write('save',tab=fourth,fail=True)
            w=write('save',tab=fourth,keep=True)
            w=write('save',tab=dict(tab,product='forex',symbol='EURUSD'))
            assert w['tabs'][-1]['wallet']!=w['tabs'][0]['wallet']
            w=write('focus',key=first)
            bars=[[120,12,15,10,14],[60,11,12,10,12]]
            w=write('import',key=first,bars=bars)
            w=write('import',key=first,bars=bars[:1])
            assert call('space_data',revision=w['revision'],key=first)['bars']==bars[::-1]
            for bar in [[120,12,16,10,14],[125,1,1,1,1],[180,10,5,8,9]]:
                write('import',key=first,bars=[bar],fail=True)
            call('quota',bytes=100000000000)
        with core(d) as call:
            assert call('init')['quota']==100000000000
            assert call('space_read')['space']==w
            w=write('close',key=first)
            assert len(w['tabs'])==4 and w['active']!=first
            w=write('save',tab=tab,keep=True)
            assert w['active']==first
            assert call('space_data',revision=w['revision'],key=first)['bars']==bars[::-1]
            write('save',tab=dict(tab,symbol='ADAUSDT'),replace=first,fail=True)
            w=write('save',tab=dict(tab,symbol='ADAUSDT'),replace=first,confirm='REMOVE_HISTORY')
            assert not any(x['key']==first for x in w['tabs'])
            call('space_data',revision=w['revision'],key=first,fail=True)
if __name__=='__main__':
    test()
    print('workspace OK')

def minutes():
    with TemporaryDirectory() as d:
        tab=dict(product='spot',symbol='ETHUSDT',frame=900,risk=100,capital=1000000,
                 shared=False,rrMode='minimum',rr=200,notify=False,paper=True)
        key='spot-ETHUSDT'
        with core(d) as c:
            w=c('space',revision=0,action='save',tab=tab)['space']
            assert not c('minute_jobs')['jobs']
            allow=dict(action='online',key=key,enabled=True,consent='PUBLIC_M1')
            c('space',revision=w['revision'],**dict(allow,consent='NO'),fail=True)
            w=c('space',revision=w['revision'],**allow)['space']
            job,=c('minute_jobs')['jobs']
            assert job['symbol']=='ETHUSDT'
            start=job['start']
            bars=[[start+60*i,100,110,90,101,3,2] for i in range(1000)]
            c('minute_page',job=job,bars=bars[1:],fail=True)
            c('minute_page',job=job,bars=[[start,100,110,90,101,3,4]],fail=True)
            assert c('minute_page',job=job,bars=bars)['stored']
            c('minute_page',job=job,bars=bars,fail=True)
            c('space',action='import',revision=w['revision'],key=key,bars=[bars[0][:5]],fail=True)
        with core(d) as c:
            resumed,=c('minute_jobs')['jobs']
            assert resumed['start']==start+60000
            assert c('space_data',key=key,revision=w['revision'])['bars']==bars
            w=c('space',action='close',key=key,revision=w['revision'])['space']
            assert not c('minute_jobs')['jobs']
            c('minute_page',job=resumed,bars=[[start+60000,100,110,90,101,3,2]],fail=True)
            w=c('space',revision=w['revision'],action='save',tab=tab)['space']
            assert not c('minute_jobs')['jobs']
            assert c('space_data',key=key,revision=w['revision'])['bars']==bars
            w=c('space',action='close',key=key,revision=w['revision'])['space']
            c('space',action='forget',key=key,revision=w['revision'],confirm='REMOVE_CLOSED')
            from pathlib import Path
            assert not list(Path(d).glob('bn-*.m1'))
    print('minutes OK')
if __name__=='__main__':minutes()

def accounts():
    tab=dict(product='spot',symbol='BTCUSDT',frame=60,risk=100,capital=1000000,
             shared=True,rrMode='fixed',rr=200,notify=True,paper=True)
    first,second='spot-BTCUSDT','spot-BTCUSDT~2'
    for source in ('csv','binance'):
        with TemporaryDirectory() as d:
            with core(d) as c:
                w=c('space_read')['space']
                def change(action,**args):
                    nonlocal w
                    v=c('space',revision=w['revision'],action=action,**args)
                    if not args.get('fail'): w=v['space']
                def add(n,mode='chatgpt',**args):
                    change('save',tab=dict(tab,account=n),mode=mode,consent='ADVISOR',create=True,**args)
                add(1)
                add(1,fail=True)
                add(0,fail=True)
                add(100,fail=True)
                add(2,'hybrid',fail=True)
                if source=='csv':
                    rows=[[i*60,100+i,102+i,99+i,101+i] for i in range(1,61)]
                    change('import',key=first,bars=rows)
                else:
                    change('online',key=first,enabled=True,consent='PUBLIC_M1',days=7)
                add(2,'claude')
                assert w['active']==second
                assert len({t['wallet'] for t in w['tabs']})==2
                if source=='binance':
                    assert not w['tabs'][1].get('online')
                    change('online',key=second,enabled=True,consent='PUBLIC_M1')
                    job,=c('minute_jobs')['jobs']
                    rows=[[job['start']+i*60,100+i,102+i,99+i,101+i,3,2] for i in range(60)]
                    targets=c('minute_page',job=job,bars=rows)['targets']
                    assert [v['key'] for v in targets]==[first,second]
                    assert all(not v['consult'] for v in targets)
                    assert len(c('minute_jobs')['jobs'])==1
                a,b=[c('study_read',key=k) for k in (first,second)]
                assert a['scope']!=b['scope'] and a['state']['count']==b['state']['count']==60
                change('focus',key=first)
                for k,s,weights in [(first,a,[1,2,3,0]),(second,b,[-1,-2,-3,0])]:
                    c('study_manual',key=k,stamp=s['stamp'],mode=s['mode'],packet=s['packet'],weights=weights)
                if source=='csv':
                    change('import',key=second,bars=[[3660,161,163,160,162]])
                else:
                    next_job,=c('minute_jobs')['jobs']
                    c('minute_page',job=next_job,bars=[[next_job['start'],161,163,160,162,3,2]])
                a,b=[c('study_read',key=k) for k in (first,second)]
                assert a['library']==[[1,2,3,0]] and b['library']==[[-1,-2,-3,0]]
                assert a['state']['forecasts'][-1]['outcome']=='hit'
                assert b['state']['forecasts'][-1]['outcome']=='miss'
                assert len(c('space_data',key=second,revision=w['revision'])['bars'])==61
                change('save',tab=dict(tab,symbol='ADAUSDT'),replace=first,confirm='REMOVE_HISTORY',fail=True)
                change('close',key=first)
                change('forget',key=first,confirm='REMOVE_CLOSED')
            with core(d) as c:
                r=c('space_read')['space']
                assert r['tabs'][0]['advisor']=='claude'
                assert len(c('space_data',key=second,revision=r['revision'])['bars'])==61
                assert c('study_read',key=second)['state']['count']==61
    print('accounts OK: private outcomes and shared OHLC, live fan-out, restart and forget')

if __name__=='__main__':accounts()

def exness():
    from pathlib import Path
    with TemporaryDirectory() as d:
        with core(d) as c:
            for product,symbol in [('metal','XAUUSD'),('forex','EURUSD')]:
                tab=dict(product=product,symbol=symbol,frame=60,risk=100,capital=100000,
                         shared=False,rrMode='fixed',rr=200,notify=False,paper=True)
                w=c('space',action='save',tab=tab,revision=c('space_read')['space']['revision'])['space']
                key=w['active']
                cfg=dict(action='online',enabled=True,revision=w['revision'],key=key,minutes=5)
                c('space',**cfg,consent='PUBLIC_M1',fail=True)
                w=c('space',**cfg,consent='EXNESS_DEMO_BID_M1')['space']
                job=next(j for j in c('minute_jobs')['jobs'] if j['symbol']==symbol)
                start=job['start']
                assert job['end']==start+300
                bars=[[start+60*n,22,24,21,23] for n in [0,1,3,4]]
                c('minute_page',job=job,through=start+300,bars=[bars[0]+[1,1]],fail=True)
                c('minute_page',job=job,through=start+360,bars=bars,fail=True)
                c('minute_page',job=job,through=start+300,bars=bars[::-1],fail=True)
                assert c('minute_page',job=job,through=start+300,bars=bars)['stored']
                assert c('space_data',revision=w['revision'],key=key)['bars']==bars
                assert c('study_read',key=key)['state']['gaps']==1
                c('space',action='import',revision=w['revision'],key=key,bars=bars,fail=True)
            assert len(c('minute_stop')['keys'])==2
            assert not c('minute_jobs')['exEnabled']
        with core(d) as c:
            w=c('space_read')['space']
            assert all(not x['online'] and x['sourceError'] for x in w['tabs'])
            assert len(c('space_data',revision=w['revision'],key='metal-XAUUSD')['bars'])==4
            assert list(Path(d).glob('bn-exm_XAUUSD-*.m1'))
            assert list(Path(d).glob('bn-exf_EURUSD-*.m1'))
            metal='metal-XAUUSD'
            c('space',action='online',revision=w['revision'],key=metal,enabled=True,
              consent='EXNESS_DEMO_BID_M1',extend=True,confirm='NEW_REVIEW',minutes=60)
            def review():
                return next(j for j in c('minute_jobs')['jobs'] if j.get('review')==metal)
            first=review()
            assert first['end']==first['limit'] and not first['cached']
            c('minute_page',job=first,through=first['end']+60,bars=[],fail=True)
            assert c('minute_page',job=first,through=first['end'],bars=[])['stored']
            cached=review()
            assert cached['cached']
            assert not c('minute_page',job=cached,bars=[])['alerts']
            assert c('study_read',key=metal)['state']['gaps']==1
            assert c('study_read',key=metal)['state']['count']==4
    print('Exness M1: explicit opt-in, gaps, no fabricated volume, stop, restart, empty review page OK')
if __name__=='__main__':exness()

def extend_history():
    tab=dict(product='spot',symbol='ETHUSDT',frame=60,risk=100,capital=1000000,
             shared=False,rrMode='minimum',rr=200,notify=False,paper=True)
    k='spot-ETHUSDT'
    def candles(start,stop):
        return [[i,100,102,99,101,3,2] for i in range(start,stop,60)]
    with TemporaryDirectory() as d:
        with core(d) as c:
            def write(action,**kw):
                return c('space',revision=c('space_read')['space']['revision'],action=action,**kw)
            write('save',tab=tab)
            source=dict(key=k,enabled=True,consent='PUBLIC_M1')
            write('online',**source,minutes=5)
            first,=c('minute_jobs')['jobs']
            origin=first['start']
            live=origin+300
            c('minute_page',job=first,bars=candles(origin,live))
            write('save',tab=dict(tab,account=2),create=True)
            write('online',key=k+'~2',enabled=True,consent='PUBLIC_M1')
            other=c('study_read',key=k+'~2')
            before=c('study_read',key=k)
            write('online',key=k,enabled=False)
            write('online',**source,minutes=60,extend=True,fail=True)
            write('online',**source,minutes=60,extend=True,confirm='NEW_REVIEW')
            s=c('study_read',key=k)
            assert s['scope']!=before['scope'] and not s['state']['last']
            c('study_snapshot',key=k,fail=True)
            job=next(j for j in c('minute_jobs')['jobs'] if j.get('review'))
            start=job['start']
            assert not job['cached'] and job['limit']==origin
            bars=candles(start,origin+60)
            page=c('minute_page',job=job,bars=bars)
            assert not page['consult'] and not page['alerts'] and page['end']==origin
            assert c('study_read',key=k)['state']['last']==origin
        with core(d) as c:
            cached=next(j for j in c('minute_jobs')['jobs'] if j.get('review'))
            assert cached['cached'] and cached['start']==origin
            c('minute_page',job=job,bars=bars,fail=True)
            result=c('minute_page',job=cached,bars=[])
            assert result['end']==live and not result['consult'] and not result['alerts']
            assert c('study_snapshot',key=k)['state']['last']==live
            assert c('study_read',key=k+'~2')['state']==other['state']
            config=c('space_read')['space']
            assert c('space_data',key=k,revision=config['revision'])['bars']==candles(start,live)
            assert all(t['next']==live and not t.get('reviewFrom') for t in config['tabs'])
            assert not any(j.get('review') for j in c('minute_jobs')['jobs'])
    print('history extension: restart, reuse, no future leak, account and alert isolation OK')

if __name__=='__main__':extend_history()

def api_profiles():
    tab=dict(product='metal',symbol='XAUUSD',frame=60,risk=100,capital=100000,
             shared=False,rrMode='fixed',rr=200,notify=False,paper=True)
    with TemporaryDirectory() as d:
        def space():return c('space_read')['space']
        def write(action,**args):
            return c('space',action=action,revision=space()['revision'],**args)
        def last(k):return c('space_data',key=k,revision=space()['revision'])['bars'][-1][4]
        with core(d) as c:
            for bad in [-1,True,'1',100,1.5]:
                write('save',tab=dict(tab,apiSlot=bad),fail=True)
            write('save',tab=dict(tab,secret='invalid'),fail=True)
            write('save',tab=dict(tab,apiSlot=1,product='spot',symbol='BTCUSDT',feeOrigin='proSchedule',feeBp=0,sellBp=0),fail=True)
            write('save',tab=dict(tab,apiSlot=0))
            a=space()['active']
            consent=dict(enabled=True,minutes=5,consent='EXNESS_DEMO_BID_M1')
            write('online',key=a,**consent,fail=True)
            write('save',tab=dict(tab,apiSlot=1,feeOrigin='proSchedule',feeBp=0,sellBp=0))
            write('online',key=a,**consent)
            write('save',tab=dict(tab,apiSlot=2,account=2))
            b=space()['active']
            assert not space()['tabs'][-1].get('next')
            write('online',key=b,**consent)
            write('save',tab=dict(tab,apiSlot=1,account=3))
            third=space()['active']
            write('online',key=third,**consent)
            assert len(c('minute_jobs')['jobs'])==2
            for slot,close in [(1,105),(2,115)]:
                job=next(x for x in c('minute_jobs')['jobs'] if x['apiSlot']==slot)
                bars=[[job['start']+60*i,100,120,90,close] for i in range(5)]
                c('minute_page',job=dict(job,apiSlot=9),bars=bars,through=job['end'],fail=True)
                c('minute_page',job=job,bars=bars,through=job['end'])
            assert last(a)==last(third)==105 and last(b)==115
            assert c('minute_stop',apiSlot=2,reason='http403')['keys']==[b]
            assert 'HTTP 403' in space()['tabs'][1]['sourceError']
            assert space()['tabs'][0]['online'] and not space()['tabs'][1]['online']
            write('save',tab=dict(tab,apiSlot=2),fail=True)
            write('save',tab=dict(tab,apiSlot=2,account=2))
            assert not any(k in c('chat_snapshot',key=b)['context'] for k in ['apiSlot','account','api','secret'])
        with core(d) as c:
            assert last(b)==115 and last(third)==105
            write('close',key=b)
            write('forget',key=b,confirm='REMOVE_CLOSED')
            assert last(a)==105
            assert not any(x['apiSlot']==2 for x in space()['tabs'])
            for n in [1,2]:
                write('save',tab=dict(tab,product='spot',symbol='BTCUSDT',account=n,apiSlot=n))
                write('online',key=space()['active'],enabled=True,minutes=5,consent='PUBLIC_M1')
            jobs=[x for x in c('minute_jobs')['jobs'] if x['product']=='spot']
            assert len(jobs)==1 and 'apiSlot' not in jobs[0]
    print('API profiles: isolated Exness, public Binance, persisted bindings, stopped slot, no secrets OK')

if __name__=='__main__':api_profiles()
