"""Offline wallet replay through the packaged binary. Amounts in 1/10000 USD."""
from tempfile import TemporaryDirectory
import sys
from paper import core, config, create, go, action

terms = dict(config, currency='USD', capital=100000, fee=10,
             position=dict(mode='amount',value=1000), loss_streak=2)
at20 = dict(id='Q', at=20)


def streaks(directory):
    with core(directory) as c:
        go(c,'Q',20)
        for bad in [dict(loss_streak=0),dict(loss_streak=False),dict(loss_streak=1.5),
                    dict(drawdown_bps=0),dict(drawdown_bps=10001),dict(drawdown_bps=None)]:
            create(c,dict(terms,**bad),'Q',20,fail=True)
        create(c,terms,'Q',20)
        rev=0
        def add(kind,at,**extra):
            nonlocal rev
            c('view',at=at,basis='mid')
            out=action(c,rev,kind,tape='Q',at=at,**extra)['result']
            rev+=1
            return out
        def trade(start,end):
            add('reserve',start,steps=1,risk=80)
            add('fill',start,steps=1)
            return add('close',end)
        trade(20,20)
        second=trade(20,20)
        state=second['protection'][0]
        assert state['strict']==state['since_win']==2 and state['warning']
        assert not second['balances'][0]['locked'] and not second['protection'][1]['warning']
        # 100.20 -> 100.40 before two fees of 10. Exactly break even after fees.
        flat=trade(20,260)['protection'][0]
        assert not flat['warning'] and flat['flat']==1 and flat['strict']==0 and flat['since_win']==2
        fourth=trade(260,260)['protection'][0]
        assert (fourth['strict'],fourth['since_win'],fourth['longest'])==(1,3,2)
        assert not fourth['warning']
        assert [e['net'] for e in fourth['events'] if e['kind']=='settled']==[-40,-40,0,-40]
        assert [e['kind'] for e in fourth['events'] if e['kind']!='settled']==['streak','streak_end']
        add('reserve',260,steps=2,risk=80)
        add('cancel',260)
        add('close',260)
        finished=trade(480,1110)
        g=finished['protection'][0]
        assert (g['strict'],g['since_win'],g['wins'],g['flat'],g['losses'])==(0,0,1,1,3)
        assert finished['balances'][0]['balance']==99920
        assert c('lab_read',id='Q',at=1110)['config']==terms
        print('OK net after fees [-40, -40, 0, -40, 40], counts 1/3 then 0/0, one warning and one clear')
    with core(directory) as c:
        go(c,'Q',1110)
        assert c('lab_read',id='Q',at=1110)['result']==finished
        c('view',at=20,basis='mid')
        past=c('lab_read',**at20)['result']
        # The third trade is already open at 20 ms, so drawdown includes spread and its entry fee.
        assert past['protection'][0]['events']==state['events'] and past['balances'][0]['filled']==1
        assert past['protection'][0]['fall_ppm']==1100 and past['protection'][0]['warning']
        c('view',at=1110,basis='mid')
        assert c('lab_read',id='Q',at=1110)['result']==finished
        print('OK reopen and rewind, ignored failed close and cancelled order')


def locks(directory):
    with core(directory) as c:
        go(c,'Q',20)
        cfg=dict(terms,drawdown_bps=5,daily=dict(mode='amount',value=50))
        create(c,cfg,'Q',20)
        action(c,0,'reserve',tape='Q',at=20,steps=3,risk=100)
        action(c,1,'fill',tape='Q',at=20,steps=1)
        c('view',at=1110,basis='mid')
        result=c('lab_read',id='Q',at=1110)['result']
        guard=result['protection'][0]
        assert guard['session_locked'] and guard['day_locked'] and guard['cancelled']==2
        assert len(guard['events'])==1 and guard['events'][0]['at']==480
        assert guard['curve']==[[20,100000],[20,99970],[260,100010],[480,99950],[920,99980],[1020,99990],[1110,100030]]
        assert guard['underwater_ms']==(260-20)+(1110-480)
        assert guard['fall_ppm']==0 and guard['max_fall_ppm']==599
        assert result['balances'][0]['filled']==1 and result['balances'][0]['pending']==0
        action(c,2,'fill',tape='Q',at=1110,steps=1)
        closed=action(c,3,'close',tape='Q',at=1110)['result']
        assert closed['balances'][0]['balance']==100020 and closed['protection'][0]['wins']==1
        c('lab_create',id='Q',at=1110,config=terms,latest=1,seal=True,source_run=1,revision=4)
        assert c('lab_read',id='Q',at=1110,run=1)['result']==closed
        assert not c('lab_read',id='Q',at=1110,run=2)['result']['balances'][0]['locked']
        print('OK two simultaneous causes, cancel 2 once at 480 ms, hold 1, close, new group isolated')


def crash(directory,point):
    with core(directory) as c:
        go(c,'Q',20)
        create(c,dict(terms,drawdown_bps=3,daily=dict(mode='amount',value=30)),'Q',20)
        action(c,0,'reserve',tape='Q',at=20,steps=3,risk=100)
    with core(directory,point) as c:
        go(c,'Q',20)
        action(c,1,'fill',tape='Q',at=20,steps=1,ends=True)
    with core(directory) as c:
        go(c,'Q',20)
        committed=point=='paper_committed'
        assert c('lab_read',**at20)['revision']==1+committed
        action(c,1,'fill',tape='Q',at=20,steps=1,fail=committed)
        state=c('lab_read',**at20)['result']
        g=state['protection'][0]
        assert g['cancelled']==2 and g['session_locked'] and g['day_locked'] and len(g['events'])==1
        assert state['balances'][0]['fee']==10 and state['balances'][0]['filled']==1
        print('OK',point,'one cancellation, one fee, both locks restored')


if __name__=='__main__':
    if '--cuts' in sys.argv:
        for marker in ['paper_before_header','paper_committed']:
            with TemporaryDirectory() as temp:
                crash(temp,marker)
    else:
        for test in (streaks,locks):
            with TemporaryDirectory() as temp:
                test(temp)
