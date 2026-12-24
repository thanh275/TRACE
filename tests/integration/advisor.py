"""No providers. Isolated data, costs and out-of-order delivery."""
from tempfile import TemporaryDirectory
from paper import core

def tab(symbol='BTCUSDT',product='spot'):
    return dict(product=product,symbol=symbol,capital=1000000,shared=False,risk=100,frame=60,
                rrMode='fixed',rr=200,paper=True,notify=False)

def synthetic(n,start=0):
    return [[60*(i+1),100+i,101.1+i,99.9+i,101+i] for i in range(start,n)]

with TemporaryDirectory() as d:
    key='spot-BTCUSDT'
    with core(d) as c:
        def change(action,**args):
            rev=c('space_read')['space']['revision']
            return c('space',action=action,revision=rev,**args)
        change('save',tab=tab())
        change('import',key=key,bars=synthetic(160))
        a=c('study_read',key=key)
        assert a['state']['last']==9660 and a['state']['count']==160
        assert a['state']['pair']['settled']>0 and a['events']
        assert a['state']['decision']['side']==1
        assert a['mode']=='off'
        assert a['packet']['recent_hits_misses']==[[64,0],[64,0],[64,0],[0,0]]
        assert a['packet']['technical']==dict(cutlerRSI14x10=1000,closeVsSMA20Bp=379,meanTrueRange14Bp=46,closeZ20x100=165)
        assert all(type(n) is int for n in a["packet"]["technical"].values())
        old=a['events'][-1]
        change('import',key=key,bars=synthetic(160))
        assert c('study_read',key=key)['events']==a['events']
        change('import',key=key,bars=synthetic(162,160))
        assert old in c('study_read',key=key)['events']
        c('study_propose',key=key,weights='arbitrary code',fail=True)
        c('study_propose',key=key,weights=[50,0,0,0],fail=True)
        c('study_propose',key=key,weights=[1,-2,2,0])
        change('save',tab=tab('ETHUSDT'))
        change('import',key='spot-ETHUSDT',bars=synthetic(10))
        b=c('study_read',key='spot-ETHUSDT')
        assert b['state']['decision']['side']==0 and b['state']['count']==10
        assert [1,-2,2,0] in b['library']
        assert not b['state']['pair']['settled']
        before=c('study_read',key=key)
    with core(d) as c:
        assert c('study_read',key=key)==before
        c('study_read',key='spot-UNKNOWN',fail=True)
print('study: independent memory, bounded hypotheses, restart and immutable decisions OK')

with TemporaryDirectory() as d, core(d) as c:
    change('save',tab=tab())
    change('import',key=key,bars=synthetic(44))
    a=c('study_read',key=key)
    assert a['state']['pair']['pending']['time']==2700
    page=dict(key=key,index=1,scope=a['scope'])
    frozen=c('study_page',**page)
    c('study_page',key=key,index=1,scope='wrong',fail=True)
    budget=c('budget_save',zone='UTC',version=0,day=100,month=500)
    req=dict(key=key,stamp=a['stamp'],packet=a['packet'],version=1,date=budget['capacity']['date'])
    c('study_ticket',**req,fail=True)
    change('advisor',key=key,mode='cloud',consent='ADVISOR')
    c('study_ticket',**req,fail=True)
    req['stamp']=c('study_read',key=key)['stamp']
    c('study_ticket',**{**req,'packet':{}},fail=True)
    hold=c('study_ticket',**req)
    assert hold['reserved']
    c('study_ticket',**req,fail=True)
    usage=dict(model='deepseek-flash',prompt_tokens=80,prompt_cache_hit_tokens=0,prompt_cache_miss_tokens=80,completion_tokens=10,total_tokens=90)
    result=c('budget_receipt',ticket=hold['ticket'],usage=usage)
    charge=result['receipt']['charge']
    assert charge==36000
    c('study_propose',engine='cloud',stamp=req['stamp'],weights=[2,0,0,0],key=key,charge=charge,ms=130)
    change('advisor',key=key,mode='local',consent='ADVISOR')
    stamp=c('study_read',key=key)['stamp']
    c('study_propose',engine='cloud',stamp=stamp,weights=[2,0,0,0],key=key,fail=True)
    for w in [-2,2]:
        c('study_propose',engine='local',stamp=stamp,weights=[w,0,0,0],key=key,ms=10)
    change('import',key=key,bars=[[2700,144,144.5,143.8,144.3]])
    state=c('study_read',key=key)['state']
    assert state['pair']['position']['entry']==144
    assert state['trials']['local']['correct']==0 and state['trials']['local']['tested']==1
    locked=next(f for f in state['forecasts'] if f['engine']=='local')
    assert locked['weights']==[-2,0,0,0] and locked['trial']['reason']=='spot'
    assert locked['trial']['origin']=='csv' and locked['trial']['time']==2700
    assert state['trials']['cloud']['correct']==1 and state['trials']['cloud']['nano_usd']==charge
    assert state['candidates'][-1]['evaluated']==0
    c('study_propose',engine='local',stamp=stamp,weights=[2,0,0,0],key=key,fail=True)
    change('import',key=key,bars=[[2820,144,145,143.8,144]])
    state=c('study_read',key=key)['state']
    assert state['pair']['blocked'] and not state['pair']['settled'] and not state['decision']['side']
    after_gap=c('study_read',key=key)['packet']
    assert after_gap['technical'] is None
    assert not after_gap['ready'] and after_gap['recent_hits_misses']==[[0,0]]*4
    assert c('study_page',**page)==frozen

for high,low,blocked in [(148,140,True),(144.5,142,False)]:
    with TemporaryDirectory() as d, core(d) as c:
        change('save',tab={**tab(),'feeBp':10})
        change('import',key=key,bars=synthetic(44)+[[2700,144,high,low,144]])
        pair=c('study_read',key=key)['state']['pair']
        assert pair['blocked']==blocked
        if blocked:
            assert not pair['settled']
        else:
            assert pair['settled']==1 and abs(pair['fixed']+100)<1e-7 and pair['fixed']==pair['managed']
with TemporaryDirectory() as d, core(d) as c:
    change('save',tab=tab())
    change('import',key=key,bars=[[i*60,200-i,201-i,198-i,199-i] for i in range(1,61)])
    assert c('study_read',key=key)['state']['moves']==0
print('study: fee risk, gap, ambiguity, no short, provider modes, cost and frozen forecasts OK')

with TemporaryDirectory() as d, core(d) as c:
    original=c('space_read')['space']
    packets=[c('study_probe',case=i) for i in range(3)]
    assert all(p['ready'] and p['bars']==60 for p in packets)
    assert len({tuple(p['features']) for p in packets})==3
    assert packets[0]['recent_hits_misses']==packets[1]['recent_hits_misses']==[[40,0]]*4
    assert packets[2]['recent_hits_misses']==[[0,40],[0,40],[0,27],[26,14]]
    for i in range(3):
        assert c('study_probe',case=i,weights=[1,-2,3,0])['checked']
    c('study_probe',case=0,weights=[0]*4,fail=True)
    c('study_probe',case=3,fail=True)
    assert c('space_read')['space']==original
print('three synthetic probes validate and leave the workspace untouched')

# Observed Qwen 27B outputs on the three probes. Replay offline through the real
# workspace path. Acceptance cannot bypass scoring or alter the prior decision.
for case,weights in enumerate(([0,1,1,1],[0,1,1,1],[0,1,0,0])):
    with TemporaryDirectory() as d, core(d) as c:
        def series(i,case=case):
            def at(n):
                return (100+n,200-n,100+n%3)[case]
            o,cl=at(i),at(i+1)
            return [(i+1)*60,o,max(o,cl)+.3,min(o,cl)-.3,cl]
        change('save',tab=tab())
        change('advisor',key=key,mode='local',consent='ADVISOR')
        change('import',key=key,bars=[series(i) for i in range(60)])
        old=c('study_read',key=key)
        assert c('study_probe',case=case,weights=weights)['checked']
        c('study_propose',engine='local',stamp=old['stamp'],key=key,weights=weights,model='qwen3.8:27b-mlx')
        latest=c('study_read',key=key)
        assert latest['state']['decision']==old['state']['decision']
        assert latest['events']==old['events']
        change('import',key=key,bars=[series(i) for i in range(60,90)])
        s=c('study_read',key=key)['state']
        assert s['trials']['local']['tested']==1 and s['trials']['local']['correct']==int(case!=2)
        if case==2:
            assert s['decision']['weights']!=weights
            assert next(x for x in s['candidates'] if x['weights']==weights)['hits']==0
print('recorded Qwen weights: prior ledger unchanged, adverse proposal did not qualify')

with TemporaryDirectory() as d:
    with core(d) as c:
        change('save',tab={**tab(),'feeBp':2,'slipBp':3})
        change('import',key=key,bars=synthetic(800))
        start=c('study_read',key=key)
        assert len(start['frames'])==11 and start['frames'][0]['closed']>0
        assert start['frames'][0]['decision']['qty']>0
        assert next(v for v in start['frames'] if v['frame']==900)['count']==52
        c('study_picks',key=key,stamp=start['stamp'],picks=[60,120],version=0)
        c('study_picks',key=key,stamp=start['stamp'],picks=[60],version=0,fail=True)
        c('study_picks',key=key,stamp=start['stamp'],picks=[60,60],version=1,fail=True)
        for mode in ['chatgpt','claude','antigravity']:
            change('advisor',key=key,mode=mode,consent='ADVISOR')
            s=c('study_read',key=key)
            req=dict(key=key,stamp=s['stamp'],packet=s['packet'],mode=mode,weights=[1,0,2,0])
            c('study_manual',**{**req,'packet':{}},fail=True)
            c('study_manual',**{**req,'weights':[0,0,0,0]},fail=True)
            assert c('study_manual',**req)['accepted']
            c('study_ticket',key=key,stamp=s['stamp'],packet=s['packet'],fail=True)
        change('import',key=key,bars=synthetic(801,800))
        c('study_manual',**req,fail=True)
        state=c('study_read',key=key)['state']
        snap=c('study_read',key=key)
        link=dict(key=key,scope=snap['scope'],page=snap['scoreHead'])
        scores=c('study_scores',**link)
        assert scores['next']==0 and len(scores['records'])==3
        assert all('packet' not in r and r['outcome']=='hit' for r in scores['records'])
        c('study_scores',**{**link,'scope':'invalid'},fail=True)
        c('study_scores',**{**link,'page':link['page']+1},fail=True)
        assert len(state['forecasts'])==3 and len(state['matched'])==3
        assert all(x==[1,1,1,0] for x in state['matched'].values())
        change('advisor',key=key,mode='codex',consent='ADVISOR')
        s=c('study_read',key=key)
        c('study_manual',key=key,mode='codex',stamp=s['stamp'],packet=s['packet'],weights=[1,0,2,0],fail=True)
        c('study_ticket',key=key,stamp=s['stamp'],packet=s['packet'],fail=True)
        assert c('study_propose',key=key,engine='codex',model='ChatGPT · Codex CLI',stamp=s['stamp'],weights=[1,0,2,0],ms=23)['accepted']
        assert c('study_read',key=key)['state']['trials']['codex']['attempts']==1
    with core(d) as c:
        assert c('study_read',key=key)['personal']['picks']==[60,120]
        for mode,model,hold,cost in [('openai','gpt-5-mini',2048000,45000),
                                    ('anthropic','claude-haiku-4-5-20251001',5376000,150000)]:
            change('advisor',key=key,mode=mode,consent='ADVISOR')
            s=c('study_read',key=key)
            b=c('budget_read')
            def ticket(b,fail=False,s=s):
                return c('study_ticket',key=key,packet=s['packet'],stamp=s['stamp'],
                         date=b['capacity']['date'],version=b['budget']['version'],fail=fail)
            if mode=='openai':
                ticket(b,True)
                b=c('budget_save',version=0,day=1,month=1,zone='UTC')
            auth=ticket(b)
            assert auth['capacity']['pending_month']==hold
            u=dict(model=model,input_tokens=100,output_tokens=10)
            for bad in [{**u,'model':'other'},{**u,'output_tokens':513},{**u,'input_tokens':False}]:
                c('budget_receipt',ticket=auth['ticket'],usage=bad,fail=True)
            receipt=c('budget_receipt',ticket=auth['ticket'],usage=u)['receipt']
            assert receipt['charge']==cost and receipt['released']==hold-cost
        assert c('budget_read')['capacity']['month']==195000
print('ports: manual cohorts, budget holds, provider-bound receipts, separate frames and personal persistence OK')

with TemporaryDirectory() as d,core(d) as c:
    for product,consent in [('spot','PUBLIC_M1'),('futures','PUBLIC_UM_M1')]:
        change('save',tab=tab(product=product))
        k=product+'-BTCUSDT'
        if product=='futures':
            change('online',key=k,enabled=True,consent='PUBLIC_M1',fail=True)
        change('online',key=k,enabled=True,consent=consent,days=7)
    jobs=c('minute_jobs')['jobs']
    assert len(jobs)==2
    for job in jobs:
        n=100 if job['product']=='spot' else 500
        assert c('minute_page',job=job,bars=[[job['start'],n,n+1,n,n,8,3]])['stored']
    def last(product):
        return c('space_data',key=product+'-BTCUSDT',revision=c('space_read')['space']['revision'])['bars'][-1][4]
    assert last('spot')==100 and last('futures')==500
    change('close',key='futures-BTCUSDT')
    change('forget',key='futures-BTCUSDT',confirm='REMOVE_CLOSED')
    assert last('spot')==100
print('ports: same-symbol market isolation through removal OK')

with TemporaryDirectory() as d:
    with core(d) as c:
        settings=dict(tab(),fundCurrency='VND',fundAmount=25000000000,fx=25000,
                      feeBp=0.75,sellBp=1.125,slipBp=0.45,spreadCost=0.25,feeOrigin='account')
        for bad in [dict(fx=0),dict(fx=26000),dict(fundCurrency='USDT'),dict(feeBp=-1),dict(sellBp=-1),dict(flatFee=1)]:
            c('space',action='save',revision=0,tab={**settings,**bad},fail=True)
        w=c('space',action='save',revision=0,tab=settings,mode='codex',consent='ADVISOR')['space']
        k=w['active']
        assert w['tabs'][0]['capital']==1000000
        c('space',action='import',revision=w['revision'],key=k,bars=synthetic(320))
        prev=c('study_read',key=k)
        snap=c('chat_snapshot',key=k)
        assert snap['session']==[prev['scope'],'codex',prev['stamp'][2]]
        assert snap['context']['pair']=='BTCUSDT' and snap['context']['sellFeeBp']==1.125
        assert snap['context']['closedBarsUtcOHLC']==synthetic(320)[-3:]
        assert 'capital' not in snap['context'] and 'account' not in snap['context']
        c('chat_ticket',key=k,session=snap['session'],fail=True)
        assert c('study_read',key=k)==prev
        entry=prev['state']['pair']['last_trade']['trade']
        assert abs(entry['fee']-0.000145)<1e-10 and abs(entry['exit_fee']-0.0001825)<1e-10
        rev=c('space_read')['space']['revision']
        c('space',action='advisor',revision=rev,key=k,mode='cloud',consent='ADVISOR')
        c('chat_ticket',key=k,session=snap['session'],fail=True)
        assert c('chat_snapshot',key=k)['session']!=snap['session']
print('chat: read-only tab, no private capital, stale mode rejection, FX and separate entry/exit fees OK')

# Snapshot pagination, no duplicated plan on an intra-frame exit, and two-sided costs.
with TemporaryDirectory() as d, core(d) as c:
    change('save',tab=dict(tab(),feeBp=2,sellBp=3,slipBp=1))
    change('import',key=key,bars=synthetic(440))
    a=c('study_read',key=key)
    request=dict(key=key,scope=a['scope'],frame=60,kind='trade',origin='all',
                 start=0,end=10**10,page=a['seq'],offset=0)
    def read_all(**kwargs):
        query={**request,**kwargs}
        results=[]
        while True:
            chunk=c('study_journal',**query)
            assert len(chunk['records'])<=80
            results+=chunk['records']
            if not chunk['next']: return results
            query.update(chunk['next'])
    orders=read_all()
    b=a['state']['pair']
    assert len(orders)==b['settled']>80
    assert len(set(o['at'] for o in orders))==len(orders)
    for i,leg in enumerate(['fixed','managed']):
        assert abs(sum(o[leg] for o in orders)-b[leg])<1e-7
        assert sum(b['outcomes'][i])==len(orders)
        assert b['outcomes'][i][0]==sum(o[leg]>0 for o in orders)
    assert not read_all(origin='current') and not c('study_inbox')['groups']
    assert read_all(start=orders[15]['at'],end=orders[5]['at'])==orders[6:16]
    assert all(o['trade']['plan']['time']==o['trade']['issued'] for o in orders)
    signals=read_all(kind='signal',frame=180,origin='csv')
    assert len(signals)==len({x['time'] for x in signals})>0
    change('import',key=key,bars=synthetic(460,440))
    assert read_all()==orders
    window=dict(key=key,scope=a['scope'],seq=a['seq'],start=60*431,end=60*441)
    frozen=c('study_window',**window)
    assert frozen['bars']==synthetic(440,430) and frozen['limit']==60*441
    for invalid in [dict(scope='wrong'),dict(seq=0),dict(start=61),dict(end=60*442),dict(start=60*441)]:
        c('study_window',fail=True,**{**window,**invalid})
    assert read_all()==orders
    for invalid in [dict(page=900),dict(scope='wrong'),dict(frame=80),dict(end=0),dict(offset=10**9)]:
        c('study_journal',fail=True,**{**request,**invalid})
print('journal: paired outcomes, timestamp slices, origin separation and stable pagination OK')

with TemporaryDirectory() as d:
    with core(d) as c:
        change('save',tab=dict(tab(),researchAlerts=True))
        change('online',key=key,enabled=True,consent='PUBLIC_M1',minutes=60)
        job,=c('minute_jobs')['jobs']
        rows=[[job['start']+60*i,100+i,102+i,99+i,101+i,3,2] for i in range(60)]
        assert not c('minute_page',job=job,bars=rows[:50])['alerts']
        assert c('study_inbox')['groups']==[]
        job,=c('minute_jobs')['jobs']
        result=c('minute_page',job=job,bars=rows[50:])
        # Minute boundary may move during the test.
        if not result['alerts']:
            job,=c('minute_jobs')['jobs']
            result=c('minute_page',job=job,bars=[[job['start'],160,162,159,161,3,2]])
        alerts=result['alerts']
        assert alerts and all(x['primary'] or x['frame']>300 for x in alerts)
        assert alerts[0]['stop']<alerts[0]['price']<alerts[0]['target']
        group,=c('study_inbox')['groups']
        assert group['read']==0 and group['items'][0]['alerts']==alerts
    with core(d) as c:
        assert c('study_inbox')['groups']==[group]
        at=alerts[0]['at']
        assert c('study_inbox',seen={group['scope']:at+60})['groups']==[group]
        assert c('study_inbox',seen={group['scope']:at})['groups'][0]['read']==at
        change('close',key=key)
        assert not c('study_inbox')['groups']
print('inbox: opt-in current candles only, restart, read cursor and closed tab OK')

# Only synthetic proposals. Check linked pages beyond the old rolling limit,
# including an interrupted target and a historical cursor after restart.
with TemporaryDirectory() as folder:
    k='spot-BTCUSDT'
    with core(folder) as c:
        def configure(action,**args):
            c('space',action=action,revision=c('space_read')['space']['revision'],**args)
        configure('save',tab=tab())
        configure('import',key=k,bars=synthetic(30))
        configure('advisor',key=k,mode='local',consent='ADVISOR')
        for i in range(130):
            snap=c('study_read',key=k)
            if i==70:prior=snap['scoreHead']
            c('study_propose',engine='local',key=k,stamp=snap['stamp'],weights=[1,1,0,0],model='sample')
            c('study_propose',engine='local',key=k,stamp=snap['stamp'],weights=[2,0,0,0],model='repeat')
            start=30+i+(i==129)
            configure('import',key=k,bars=synthetic(start+1,start))
    with core(folder) as c:
        snap=c('study_read',key=k)
        assert len(snap['state']['forecasts'])==128
        def fetch(page):
            all_rows=[]
            while page:
                data=c('study_scores',key=k,scope=snap['scope'],page=page)
                assert data['next']<page
                all_rows+=data['records']
                page=data['next']
            return all_rows
        rows=fetch(snap['scoreHead'])
        assert len(rows)==len({x['at'] for x in rows})==130
        assert rows[0]['outcome']=='gap'
        assert all(x['model']=='sample' and 'packet' not in x for x in rows)
        assert fetch(prior)==rows[-70:]
print('Comparison: 130 predictions, immutable first attempt, gap and stable cursor after restart')
