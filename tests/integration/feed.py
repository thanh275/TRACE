from pathlib import Path
import json,os,subprocess,sys
folder=Path(os.environ['TRACE_TEST_CORE']).parent
feed=folder/'trace-feed'
assert not feed.samefile(folder/'trace-market-core')
x=json.loads(subprocess.check_output([feed,'--offline-smoke'],timeout=5))
assert not x['active'] and x['state']=='OFFLINE' and not x['frame']['ready']
for args in [('0','30'),('8','30'),('1','0'),('1','10','XAUUSD')]:
    assert subprocess.run([feed,*args],timeout=5,check=False).returncode==2
os.environ['TRACE_M3_BUNDLE']=str(folder.parent.parent)
import m3
with m3.core(1) as send:
    send("event",m3.trade(1,False))
    frame=send("poll")
    assert frame['last_price']==10100000000 and int(frame['buy'])==1000000
    send('reset')
    assert send('poll')['last_price'] is None
print('OK isolated native feed and last price expiry')
