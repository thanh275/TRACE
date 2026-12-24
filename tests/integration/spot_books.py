"""Exercise receipt-time exits, continuity and independent size controls."""
import json,time
from pathlib import Path

def exercise(c,d):
    op='archive_paper'
    view=c(op,mask=2,action='read')
    assert view['available']
    base=int(time.time())//1000*1000-180000
    def capture(start,seq,seconds,thin=False):
        time.sleep(.003)
        name=c('archive_begin',mask=2,purpose='research',limit=16777216)['name']
        rows=[(0,'init {"mask":2,"tick":"0.01"}')]
        def event(ms,bid,qty):
            nonlocal seq
            seq+=1
            tick=dict(s='BTCUSDT',u=seq,b=str(bid),a=f'{bid+.01:.2f}',B=str(qty),A='1')
            rows.append((ms,'event '+json.dumps(dict(stream='btcusdt@bookTicker',data=tick))))
        for i in range(seconds):
            if i==10 and thin:
                event(i*1000+100,105,0.01)
                event(i*1000+380,106,1)
            else:event(i*1000+100,100+i,1)
        rows.append((seconds*1000,'poll'))
        path=Path(d)/name
        path.write_text(''.join(f'{i} {start} {start+t} {line}\n' for i,(t,line) in enumerate(rows,1)))
        return name[4:-6],seq,path
    first,n,path=capture(base,0,10)
    lim=dict(mode='amount',value=200000)
    group=dict(currency='USDT',zone='UTC',capital=1000000,position=lim,portfolio=lim,daily=lim,step='0.1')
    args=dict(mask=2,action='start',first=first,last=first,plan=view['plan'],ack='REPLAY_ONLY',latest=0,group=group)
    c(op,**dict(args,group=dict(group,step='0.3')),fail=True)
    def mid(run):return next(v for v in run['report']['books'] if v['role']=='mid' and v['delay']==1)
    old=c(op,**args)['run']
    live=dict(mask=2,version=1)
    assert c('archive_live',**live,action='read')['run'] is None
    for purpose in ['shadow','compare','final']:
        c('archive_live',**live,action='attach',purpose=purpose,ack='SIMULATE_ONLY',fail=True)
    c('archive_live',**live,action='attach',purpose='preview',fail=True)
    before=set(Path(d).glob('*.m3log'))
    saved=c('archive_live',**live,action='attach',purpose='preview',ack='SIMULATE_ONLY')
    assert set(Path(d).glob('*.m3log'))==before
    assert (Path(d)/saved['name']).is_file()
    check=c('archive_live',**live,action='read')['run']
    assert not check['history'] and not mid(check)['open'] and not mid(check)['fills']
    c('archive_live',**live,action='approve',ack='APPROVE_RECOVERY',preview={},fail=True)
    assert mid(old)['open'] and not mid(old)['blocked'],mid(old)
    assert not next(b for b in old['report']['books'] if b['primary'])['open']
    second,n,_=capture(base+10000,n,10)
    extend=dict(mask=2,action='extend',version=1,latest=1,length=1,last=second,ack='REPLAY_ONLY')
    more=c(op,**extend)['run']
    assert mid(more)['fills'] and not mid(more)['blocked']
    c(op,**extend,fail=True)
    third,n,_=capture(base+50000,n,20,True)
    gap=c(op,**dict(extend,length=2,last=third))['run']
    assert mid(gap)['blocked'] and mid(gap)['open'],mid(gap)
    fresh=c(op,**dict(args,latest=1,first=third,last=third))['run']
    fill=mid(fresh)['fills'][0]
    assert fill['wait_ms']==280 and not fill['on_time'] and fill['price_e8']=='10600000000',fill
    assert c(op,mask=2,action='read',version=1)['run']==gap
    low=c(op,**dict(args,group=dict(group,capital=300000),first=third,last=third,latest=2))['run']
    assert not mid(low)['fills'] and mid(low)['counts']['risk']>0
    path.write_text(path.read_text().replace('100.01','100.02'))
    fourth,_,_=capture(base+90000,n,15)
    c(op,**dict(extend,latest=3,last=fourth,length=3),fail=True)
    assert c(op,mask=2,action='read',version=1)['run']==gap
