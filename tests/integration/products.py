"""Spot and perpetual BTC must never share a price history or a research book."""
from tempfile import TemporaryDirectory
from pathlib import Path
from paper import core

with TemporaryDirectory() as folder, core(folder) as c:
    def change(action,**args):
        rev=c('space_read')['space']['revision']
        return c('space',action=action,revision=rev,**args)
    spot=dict(symbol='BTCUSDT',product='spot',frame=60,apiSlot=0,capital=1000000,
              shared=False,risk=100,rrMode='fixed',rr=200,feeOrigin='spotSchedule',
              feeBp=10,sellBp=10,slipBp=0,notify=False,paper=True,leverage=1)
    future=dict(spot,product='futures',feeBp=5,sellBp=5,feeOrigin='umSchedule',leverage=10)
    gold=dict(spot,product='metal',symbol='XAUUSD',apiSlot=1,feeOrigin='proSchedule',
              feeBp=0,sellBp=0,leverage=2000,swapLong=-5,swapShort=0)
    for invalid in [dict(spot,leverage=2),dict(spot,swapShort=1),dict(future,maintenancePct=10),dict(spot,feeBp=100),dict(future,sellBp=10),
                    dict(future,leverage=126),dict(future,feeOrigin='spotSchedule'),
                    dict(gold,capital=3000000),dict(gold,leverage=1000,capital=10000000)]:
        change('save',tab=invalid,fail=True)
    for tab in [spot,future,gold]:
        change('save',tab=tab,mode='off')
    key='futures-BTCUSDT'
    change('online',key=key,enabled=True,minutes=5,allHistory=True,consent='PUBLIC_M1',fail=True)
    change('online',key=key,enabled=True,minutes=5,allHistory=True,consent='PUBLIC_UM_M1')
    live,archive=c('minute_jobs')['jobs']
    assert live['product']==archive['product']=='futures'
    join=live['start']
    c('minute_page',job=live,bars=[[join,200,201,199,200,3,2,[0,1,0,1]]],fail=True)
    c('minute_page',job=live,bars=[[join,200,201,199,200,3,2,[200,201,199,200,-0.001,200]]])
    c('minute_page',job=archive,bars=[[join-60,198,200,197,199,4,3]])
    assert list((Path(folder)/'Markets/Binance/um_BTCUSDT').glob('*.m1'))
    change('online',key='spot-BTCUSDT',enabled=True,minutes=5,consent='PUBLIC_M1')
    j,=[x for x in c('minute_jobs')['jobs'] if x['product']=='spot']
    c('minute_page',job=j,bars=[[j['start'],100,101,99,100,5,1]])
    w=c('space_read')['space']
    for t,price in zip(w['tabs'],[100,200]):
        assert c('space_data',key=t['key'],revision=w['revision'])['bars'][-1][4]==price
    query={'key':key,'revision':w['revision'],'from':join-120,'to':join+120}
    stats=c('space_coverage',**query)
    assert stats['rows']==2 and stats['settled']==stats['marks']==1 and stats['clear']==0
    assert stats['gaps']==[[join-120,join-60],[join+60,join+120]]
    for bad in [{'from':join+1},{'to':join+7*86400},{'revision':0},{'key':'not-a-tab'}]:
        c('space_coverage',fail=True,**{**query,**bad})
    frozen=c('study_read',key=key)
    before=frozen['scope']
    options=dict(key=key,scope=before,seq=frozen['seq'],start=join,end=join+60)
    assert c('study_window',**options)['bars'][0][7]==[200,201,199,200,-0.001,200]
    c('study_window',fail=True,**{**options,'start':join-604800})
    change('save',tab=dict(future,leverage=5),mode='off')
    assert c('study_read',key=key)['scope']!=before
    c('study_window',fail=True,**options)
print('OK product separation, leverage and schedules')

# Simulate a later UTC day without changing the system clock. Only a
# disposable test workspace is edited, while the test core is closed.
import json, sqlite3, time
with TemporaryDirectory() as folder:
    with core(folder) as c:
        change('save',tab=future,mode='off')
        change('online',key=key,enabled=True,minutes=5,allHistory=True,consent='PUBLIC_UM_M1')
    today=(int(time.time())-3)//86400*86400
    day=today-86400
    db=sqlite3.connect(Path(folder)/'state.sqlite')
    v=json.loads(db.execute("SELECT v FROM kv WHERE k='workspace-v1'").fetchone()[0])
    t=v['config']['tabs'][0]
    t['next']=day+3600
    seg=t['download']['segments'][0]
    seg.update(first=day-3600,last=day-60,cursor=day,end=t['next'],rows=60)
    t['download']['rows']=60
    db.execute("UPDATE kv SET v=? WHERE k='workspace-v1'",(json.dumps(v),))
    db.commit()
    db.close()
    with core(folder) as c:
        live,daily=c('minute_jobs')['jobs']
        assert daily['roll'] and daily['limit']==today
        rows=[[day+60*i,100,110,90,105,8,4] for i in range(1440)]
        c('minute_page',job=daily,bars=[],fail=True)
        assert c('minute_jobs')['jobs']==[live,daily]
        res=c('minute_page',job=daily,bars=rows[:1000])
        assert not res['alerts'] and not res['consult']
        c('minute_page',job=live,bars=rows[60:61],fail=True)
    with core(folder) as c:
        pending,daily=c('minute_jobs')['jobs']
        assert pending['start']==daily['start']==day+60000
        c('minute_page',job=daily,bars=rows[1000:])
        next_job,=c('minute_jobs')['jobs']
        assert next_job['start']==today
        tab=c('space_read')['space']['tabs'][0]
        assert not tab.get('latestBar') and tab['download']['done']
        assert tab['download']['rows']==1500
        assert not c('study_read',key=key)['events']
        c('minute_page',job=next_job,bars=[[today,100,110,90,105,8,4]])
        assert c('space_read')['space']['tabs'][0]['latestBar']==today+60
print('OK UTC daily continuation, restart, stale request rejected and separate live join')
