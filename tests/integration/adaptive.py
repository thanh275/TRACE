"""Research only sees completed, aligned local pages. No API calls."""
from tempfile import TemporaryDirectory
from paper import core

key='spot-BTCUSDT'
def row(t,p):return [t,p,p+1.1,p-.1,p+1,10,7]

with TemporaryDirectory() as d:
    with core(d) as c:
        def change(action,**args):
            rev=c('space_read')['space']['revision']
            return c('space',action=action,revision=rev,**args)
        tab=dict(symbol='BTCUSDT',product='spot',account=1,frame=60,apiSlot=1,
                 capital=1000000,shared=False,risk=100,rrMode='fixed',rr=200,
                 feeBp=0,sellBp=0,slipBp=0,notify=False,paper=True)
        change('save',tab=tab,mode='off')
        change('online',key=key,enabled=True,minutes=5,allHistory=True,consent='PUBLIC_M1')
        live,archive=c('minute_jobs')['jobs']
        join=live['start']
        c('minute_page',job=live,bars=[row(join,300)])
        assert not c('adaptive_jobs')['jobs']
        history=[row(join-20000*60,80)]+[row(join+i*60,300+i) for i in range(-200,0)]
        c('minute_page',job=archive,bars=history)
        job,=c('adaptive_jobs')['jobs']
        c('adaptive_step',fail=True,key=key,scope='wrong')
        assert not c('adaptive_step',**job)['ready']
        part=c('study_read',key=key)
        assert not part['adaptive']['ready'] and part['adaptive']['bars']==1
    with core(d) as c:
        assert c('adaptive_jobs')['jobs']==[job]
        assert c('adaptive_step',**job)['ready']
        done=c('study_read',key=key)
        assert done['state']==part['state'] and done['events']==part['events']
        a=done['adaptive']
        assert a['bars']==202 and a['history']['right']>100
        assert a['book']['pending'] is None and not a['book']['settled'] and not a['log']
        assert a['selection']['method']=='sma8' and a['gaps']==1
        assert c('adaptive_jobs')['jobs']==[]
        assert c('adaptive_step',**job)['ready']
        live,=c('minute_jobs')['jobs']
        c('minute_page',job=live,bars=[row(join+i*60,300+i) for i in range(1,5)])
        current=c('study_read',key=key)
        result=current['adaptive']
        assert result['bars']==206 and result['history']==a['history']
        assert not result['forward']['observed']
        assert current['packet']['historyStudy']['asOf']==join+300
        assert len(result['log'])<=1 and not result['book']['settled']
        query=dict(key=key,scope=current['scope'],page=result['pages'])
        log=c('study_archive_log',**query)
        assert log['records']==result['log'][::-1] and not log['next']
        c('study_archive_log',**{**query,'page':result['pages']+1},fail=True)
        c('study_archive_log',**{**query,'scope':'old'},fail=True)
        change('online',key=key,enabled=False)
        c('adaptive_step',fail=True,**job)
        assert c('study_read',key=key)['adaptive']==result
        change('save',tab={**tab,'risk':150})
        assert c('study_read',key=key)['adaptive']=={'waiting':True}
        assert not c('adaptive_jobs')['jobs']
print('OK paging, resume, replay isolation, fresh-only plans and scope')

# Download in chronological chunks without an available live endpoint.
# Completed M15 candles only. Compare the final checkpoint with a single pass.
def progressive(interleaved):
    with TemporaryDirectory() as folder:
        key='futures-BTCUSDT'
        with core(folder) as c:
            def apply(action,**args):
                rev=c('space_read')['space']['revision']
                c('space',action=action,revision=rev,**args)
            apply('save',tab={**tab,'product':'futures','frame':900,'apiSlot':0},mode='off')
            apply('online',key=key,enabled=True,minutes=5,allHistory=True,consent='PUBLIC_UM_M1')
            live,archive=c('minute_jobs')['jobs']
            join=live['start']
            start=join//900*900-1200*60
            raw=[row(at,100+i/10) for i,at in enumerate(range(start,join,60))]
            c('minute_page',job=archive,bars=raw[:602])
            rev=c('space_read')['space']['revision']
            assert not c('space_data',key=key,revision=rev,purpose='study')['bars']
            archive_view=c('space_chart',key=key,revision=rev,frame=900,**{'from':start,'to':start+600*60})
            assert len(archive_view['bars'])==40 and not archive_view['partial']
            if interleaved:
                job,=c('adaptive_jobs')['jobs']
                update=c('adaptive_step',**job)
                assert not update['ready'] and update['progress']['bars']==40
                assert not c('adaptive_jobs')['jobs']
                snap=c('study_read',key=key)
                assert snap['adaptive']['partialArchive'] and snap['adaptive']['through']==start+600*60
                assert not snap['events'] and 'historyStudy' not in snap['packet']
                assert not c('study_inbox')['groups']
        with core(folder) as c:
            live,archive=c('minute_jobs')['jobs']
            c('minute_page',job=archive,bars=raw[602:])
            if interleaved:
                job,=c('adaptive_jobs')['jobs']
                assert not c('adaptive_step',**job)['ready']
                assert not c('adaptive_jobs')['jobs']
                a=c('study_read',key=key)['adaptive']
                assert a['bars']==80 and not a['plan'] and not a['log'] and not a['forward']['observed']
            c('minute_page',job=live,bars=[row(join,300)])
            job,=c('adaptive_jobs')['jobs']
            assert c('adaptive_step',**job)['ready']
            a=c('study_read',key=key)['adaptive']
            assert not a['partialArchive'] and not a['forward']['observed'] and not a['book']['pending']
            return {k:a[k] for k in ('history','scores','bars','changes','incomplete','gaps')}
assert progressive(True)==progressive(False)
print('OK progressive Futures history, restart, closed frames, no stale alerts and equivalence')

# A rehearsal uses only stored M1 before the requested boundary, regardless
# of later data, with no updates to adaptive memory, live ledger or alerts.
def sandbox(future):
    with TemporaryDirectory() as d, core(d) as c:
        def update(action,**kw):
            c('space',revision=c('space_read')['space']['revision'],action=action,**kw)
        update('save',tab=tab)
        base=1700000000//86400*86400
        bars=[row(base+i*60,2000+i/4)[:5] for i in range(3600) if i!=2105]
        bars.append(row(base+3600*60,future)[:5])
        update('import',key=key,bars=bars)
        snap=c('study_read',key=key)
        space=c('space_read')['space']
        options=dict(key=key,scope=snap['scope'],revision=space['revision'],days=1,frame=900,end=base+2880*60)
        for bad in [dict(days=99),dict(frame=1),dict(scope='other'),dict(end=base+3650*60),dict(revision=0)]:
            c('study_rehearse',fail=True,**{**options,**bad})
        result=c('study_rehearse',**options)
        assert result['minutes']==1439 and result['full']==95 and result['expected']==96
        assert result['warm']==96 and result['metrics']['predicted']>0
        assert result['metrics']['breaks']>0
        assert all(e['decision']['time']<=options['end'] for e in result['log'] if e['kind']=='proposal')
        assert result['book']['settled']>0
        assert c('study_read',key=key)==snap and c('space_read')['space']==space
        assert not c('study_inbox')['groups']
        return result
assert sandbox(2)==sandbox(9000)
print('OK isolated historical replay, no lookahead, gap, paired orders and zero mutation')
