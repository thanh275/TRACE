from paper import core, go
from tempfile import TemporaryDirectory
with TemporaryDirectory() as d, core(d) as c:
    go(c,at=30000)
    def desk(op='read',at=30000,id='M',**opts):
        return c('desk_'+op,at=at,id=id,**opts)
    assert desk()['events'] is None
    topics=dict(calendar=True,official=True,rumors=False)
    x=desk('topics',rev=0,topics=topics)
    assert x['events']['items'][0]['original'] is None
    for ms in [30499,30500,40749,40750,61000,91000]:
        c('view',at=ms,basis='mid')
        a,b,z=desk(at=ms)['events']['items']
        assert (a['original'] is not None)==(ms>=30500)
        if ms>=30500:
            assert a['gap']==5 and a['latest']['actual']==(23 if ms>=40750 else 25)
        if ms>=61000:assert b['reference']==dict(kind='model',value=135) and b['gap']==5
        assert (z['original'] is not None)==(ms>=90500)
    go(c,at=30000)
    desk('note',rev=0,text='old',fail=True)
    desk('note',rev=1,text='mẫu 1')
    desk('note',rev=2,text='mẫu sửa',index=0)
    assert desk()['desk']['notes'][0]['text']=='mẫu sửa'
    c('view',basis='mid',at=29999)
    assert not desk(at=29999)['desk']['notes']
    c('view',basis='mid',at=30000)
    desk('forget',rev=3,index=0)
    c('settings',prefs={'studies':[],'lines':[],'favorites':['RSI']})
    desk('save',rev=4,name='Theo dõi',engine='canvas')
    c('settings',prefs={'studies':[],'lines':[],'favorites':[]})
    desk('restore',rev=5,index=0)
    assert c('init')['prefs']['favorites']==['RSI']
    go(c,'L',at=30000)
    assert not desk(id='L')['desk']['layouts']
    go(c,'M1',at=30000)
    desk('restore',id='M1',rev=6,index=0,fail=True)
    c('remove_pair',confirm=True)
    go(c,at=30000)
    assert not desk()['desk']['layouts'] and desk()['events'] is None
print('OK as-of CPI revision, NFP reference, FOMC delay, scope, layouts, notes, rewind, erase')

with TemporaryDirectory() as d,core(d) as c:
    go(c,at=20000)
    opt=dict(enabled=True,system=False,sound=False,quiet=False,**{'from':1300,'until':420})
    c('desk_alerts',at=20000,id='M',alerts=opt,rev=0)
    c('desk_topics',at=20000,id='M',rev=1,topics=topics)
    def check(ms):return c('view',at=ms,basis='mid')['notices']
    assert check(24999) is None
    assert check(25000)['items'][0]['at']==25000
    assert check(20000) is None and check(25000) is None
    assert check(30500)['items'][0]['priority']==1
    assert check(40750)['items'][0]['at']==40750
    assert check(61000)['items'][0]['priority']==3
    assert check(64000)['items'][0]['priority']==2
    assert check(45000) is None and check(64000) is None
print('OK alert priority, rewind, distinct corrections and recovery')
