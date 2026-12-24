from paper import core
from tempfile import TemporaryDirectory
from pathlib import Path
import json,os,time,subprocess,sqlite3

exe=Path(os.environ["TRACE_TEST_CORE"]).with_name('trace-market-core')
with TemporaryDirectory() as tmp,core(tmp) as c:
    c("archive_begin",mask=8,limit=16777216,fail=True)
    c("archive_begin",mask=1,limit=16777216,fail=True)
    c("archive_begin",mask=1,limit=16777216,purpose="other",fail=True)
    plan=c("archive_begin",mask=1,limit=16777216,purpose="research")
    path=Path(tmp)/plan['name']
    worker=subprocess.Popen([exe,'--capture',path,str(plan['limit'])],stdin=-1,stdout=-1,text=True)
    def send(cmd,v=None):
        print(cmd+(' '+json.dumps(v) if v else ''),file=worker.stdin,flush=True)
        if cmd=='poll':return json.loads(worker.stdout.readline())
    send('init',dict(mask=1,tick='0.01'))
    def event(seq,price,maker):
        send('event',dict(stream='btcusdt@trade',data=dict(e='trade',s='BTCUSDT',p=price,t=seq,m=maker,q='0.01',T=time.time_ns()//1000000)))
    event(1,'101',False)
    first=send('poll')
    assert first['ready'] and first['last_price']==10100000000
    time.sleep(.012)
    event(2,'102',True)
    final=send('poll')
    worker.stdin.close()
    assert worker.wait(timeout=4)==0
    tech=json.loads(path.with_suffix('.m3cov').read_text())
    assert tech['bytes']==path.stat().st_size and tech['mask']==1
    assert not any(k in tech for k in ('buy','sell','bid','ask','price','trades','bars'))
    lines=path.read_text().splitlines()
    assert len(lines)==5 and path.stat().st_mode & 0o777==0o600
    cut=int(lines[2].split()[2])-int(lines[2].split()[1])
    item=c('archive_list')['items'][0]
    key=item['id']
    def replay(ms=4200000):
        return c('archive_replay',key=key,ms=ms)
    c('archive_replay',key='../x',ms=cut,fail=True)
    assert replay(cut)['frame']['sell']=='0'
    assert replay()['frame']['sell']==final['sell']=='1000000'
    assert replay()['frame']['last_price']==10200000000
    assert not replay()['partial'] and item['purpose']=='research'
    assert c('archive_readiness',key=key)['trained'] is False
    # A recording viewed later uses original receipt time, including for stale checks.
    start=int(lines[0].split()[1])
    path.write_text('\n'.join(lines)+'\n6 '+str(start)+' '+str(start+1200)+' poll\n7 ')
    data=replay()
    c('archive_readiness',key=key,fail=True)
    assert data['partial'] and data['bars']==[[0,[10100000000,10200000000,10100000000,10200000000,1000000,1000000]]]
    path.write_text('\n'.join(lines).replace('btcusdt@trade','ethusdt@trade')+'\n')
    c('archive_replay',key=key,ms=4200000,fail=True)
    assert c('archive_pin',key=key,expected=False)['items'][0]['pin']
    c('archive_delete',key=key,confirm=True,fail=True)
    c('archive_pin',key=key,expected=True)
    c('archive_delete',key=key,fail=True)
    assert c('archive_delete',key=key,confirm=True)['items']==[] and not path.exists()
    time.sleep(.003)
    quote=c('archive_begin',mask=2,limit=16777216,purpose='research')
    quote_path=Path(tmp)/quote['name']
    records=['init {"mask":2,"tick":"0.01"}']
    for i in range(3):
        q=dict(stream='btcusdt@bookTicker',data=dict(s='BTCUSDT',u=i+1,b='100',B='1',a='100.01',A='2' if i==0 else '1'))
        records.append('event '+json.dumps(q))
    records.append('poll')
    quote_path.write_text(''.join(f'{i+1} {start} {start+max(0,i-1)*1000} {row}\n' for i,row in enumerate(records)))
    sid=c('archive_list')['items'][0]['id']
    h=c('archive_readiness',key=sid)['horizons']
    assert len(h)==17 and h[0]==dict(seconds=1,pairs=None,mid=2,common=None)
    assert c('archive_replay',key=sid,ms=4200000)['mid_twice'][0]==[0,20001000000]
    def study(size):
        return c('archive_liquidity',key=sid,quantity=size,horizon_s=1,fee_ppm=1000)
    assert study('1')['avg_net_e8']=='-21001000'
    compare=study('1')['comparison']
    assert compare['standard_s']==300 and not compare['eligible']
    assert [a['delay_s'] for a in compare['cases']]==[1,3,5,10]
    assert all(a['delta_net_e8'] is None for a in compare['cases'])
    blocked=study('1.5')
    assert blocked['short_entry']==1 and blocked['short_exit']==1 and blocked['avg_net_e8'] is None
    assert blocked['mid']==[0,0,2] and blocked['quantity_e8']=='150000000' and not blocked['executable']
    c('archive_liquidity',key=sid,quantity='1',horizon_s=1,fail=True)
    c('archive_delete',key=sid,confirm=True)
    for role in ('final','shadow'):
        time.sleep(.003)
        p=c('archive_begin',mask=1,limit=16777216,purpose=role)
        (Path(tmp)/p['name']).write_text('\n'.join(lines)+'\n')
        sealed=c('archive_list')['items'][0]
        sid=sealed['id']
        assert c('archive_pin',key=sid,purpose='research',expected=False)['items'][0]['purpose']==role
        c('archive_replay',key=sid,ms=4200000,purpose='research',fail=True)
        c('archive_readiness',key=sid,purpose='research',fail=True)
        c('archive_liquidity',key=sid,quantity='1',horizon_s=1,fee_ppm=0,fail=True)
        c('archive_pin',key=sid,expected=True)
        c('archive_delete',key=sid,confirm=True)
    # Limit reached while writing: no silent continuation.
    msg=subprocess.check_output([exe,'--capture',path,'8'],input='init {"mask":1,"tick":"0.01"}\npoll\n',text=True)
    assert json.loads(msg)['fault']=='ARCHIVE_QUOTA'
# Create an old index without a purpose. Only replay is allowed.
with TemporaryDirectory() as tmp:
    with core(tmp) as c:
        plan=c('archive_begin',mask=1,limit=16777216,purpose='final')
        (Path(tmp)/plan['name']).write_text('\n'.join(lines)+'\n')
        old=c('archive_list')['items'][0]
    key=old['id']
    with core(tmp) as c:
        assert c('archive_list')['items'][0]['purpose']=='final'
        c('archive_replay',key=key,ms=4200000,fail=True)
    def simulate_old_index():
        with sqlite3.connect(Path(tmp)/'state.sqlite') as db:
            old.pop('purpose')
            db.execute("UPDATE kv SET v=? WHERE k='m3-journals'",(json.dumps([old]),))
    simulate_old_index()
    with core(tmp) as c:
        c('archive_list',fail=True)
    with sqlite3.connect(Path(tmp)/'state.sqlite') as db:
        db.execute("DELETE FROM kv WHERE k=?",('m3-purpose-'+key,))
    with core(tmp) as c:
        assert c('archive_replay',key=key,ms=4200000)['frame']['sell']=='1000000'
        c('archive_readiness',key=key,purpose='research',fail=True)
print("OK release capture, exact prefix, history recheck, candles, malformed stream, interrupted tail, pins, quota")
