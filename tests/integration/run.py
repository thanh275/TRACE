"""End to end through the selected executable, in isolated scratch directories."""
import json, subprocess, sqlite3, tempfile, unittest, zlib
from pathlib import Path
import duckdb
from test_core_path import core_path

CORE=core_path()

class Replay(unittest.TestCase):
    def start(self):
        self.proc=subprocess.Popen([CORE,self.dir],stdin=-1,stdout=-1,text=True)
        self.gen=0
        return self.call('init')
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.dir=Path(self.tmp.name)
        self.assertIsNone(self.start()['meta'])
    def tearDown(self):
        if self.proc.poll() is None:
            self.call('quit')
            self.proc.wait(timeout=2)
        self.proc.stdin.close()
        self.proc.stdout.close()
        self.tmp.cleanup()
    def kill(self):
        self.proc.kill()
        self.proc.wait()
        self.proc.stdin.close()
        self.proc.stdout.close()
    def call(self,op,fail=False,**kw):
        self.proc.stdin.write(json.dumps(dict({'op':op,'gen':self.gen,'v':1},**kw))+'\n')
        self.proc.stdin.flush()
        r=json.loads(self.proc.stdout.readline())
        self.assertEqual('error' in r,fail,r.get('error'))
        self.gen=r.get('gen',self.gen)
        return r
    def view(self,t,basis='mid'):
        return self.call('view',at=t,basis=basis)['frame']
    def test_spot_market(self):
        m=self.call('open',id='M')['meta']
        self.assertEqual((m['symbol'],m['source'],len(m['ticks'])),('BTCUSDT','SIM_M3',480))
        self.assertIsNone(self.view(0)['market'])
        before=self.view(59999)
        self.assertEqual(before['market']['gaps'],0)
        self.assertEqual(before['count'],239)
        self.assertEqual(len(before['market']['bids']),10)
        disconnected=self.view(60000)
        self.assertFalse(disconnected['market']['ready'])
        self.assertEqual(disconnected['market']['asks'],[])
        self.assertEqual(disconnected['market']['bids'],[])
        self.assertGreater(disconnected['market']['ask'],disconnected['market']['bid'])
        self.assertNotEqual(disconnected['volume'],before['volume'])
        self.kill()
        restored=self.start()
        self.assertEqual(restored['frame'],disconnected)
        self.assertEqual(self.view(62999)['market']['snapshots'],1)
        self.assertEqual(self.view(63000)['market']['snapshots'],2)
        f=self.view(120000)
        self.assertEqual((f['market']['matched'],f['market']['mismatch']),(468,0))
        self.assertEqual(len(f['bars']),120)
        buy=sell=0
        for bar in f['bars']:
            rows=self.call('inspect',time=bar['time'])['rows']
            self.assertEqual([r['id'] for r in rows],bar['ids'])
            prices=[r['a']/100 for r in rows]
            self.assertEqual([bar[x] for x in 'ohlc'],[prices[0],max(prices),min(prices),prices[-1]])
            b=sum(r['b'] for r in rows if not r['maker'])
            s=sum(r['b'] for r in rows if r['maker'])
            self.assertEqual([bar['buy'],bar['sell']],[b/1000,s/1000])
            buy+=b
            sell+=s
        self.assertEqual(f['volume'],dict(buy=buy/1000,sell=sell/1000,delta=(buy-sell)/1000))
        self.assertEqual(self.view(59999),before)
        self.call('pin',id='M')
        self.call('open',id='T')
        self.call('remove_pair',confirm=True,fail=True)
        self.call('pin',id='M')
        self.call('remove_pair',confirm=True)
        self.assertEqual(self.call('init')['segments'],[])
        self.assertNotIn('market',self.call('open',id='L')['frame'])
    def test_lock_protocol_scope(self):
        self.assertNotEqual(subprocess.run([CORE,self.dir],input=b'',capture_output=True,check=False).returncode,0)
        self.call('open',id='EURUSD',fail=True)
        self.call('view',at=100,basis='mid',fail=True)
        self.call('open',id='T',v=3,fail=True)
        self.call('order',fail=True)
        self.call('open',id='Q')
        self.call('home',gen=0,fail=True)
        self.assertEqual(self.call('init')['meta']['symbol'],'XAUUSD')
        self.assertIsNone(self.call('home')['meta'])
    def test_q_t(self):
        m=self.call('open',id='Q')['meta']
        self.assertEqual((m['duplicate'],m['excluded'],len(m['ticks'])),(1,1,6))
        for t,price in [(1000,100.2),(1200,100.7),(1000,100.2)]:
            f=self.view(t)
            self.assertIsNone(f['volume'])
            self.assertEqual(f['bars'][0]['c'],price)
            ids=[x['id'] for x in self.call('inspect',time=0)['rows']]
            self.assertEqual('q6' in ids,t==1200)
            self.assertEqual(ids,f['bars'][0]['ids'])
            if t==1200:self.assertEqual(f['bars'][1]['o'],100.3)
        self.assertEqual([r['id'] for r in self.call('after')['after']],['q5','q6'])
        self.call('home')
        self.call('open',id='T')
        self.assertEqual(self.view(1000)['volume'],dict(buy=.023,sell=.007,delta=.016))
    def test_300(self):
        self.call('open',id='L')
        expected=json.loads(Path('tests/fixtures/gold.json').read_text())['expected']['basis']
        for basis,d in expected.items():
            f=self.view(300000,basis)
            b=f['bars']
            self.assertEqual((len(b),f['count']),(300,1200))
            self.assertEqual([b[0]['o'],max(x['h'] for x in b),min(x['l'] for x in b),b[-1]['c']],list(map(float,d['ohlc_5m'])))
            for j,v in d['ohlc_1s_by_ordinal'].items():
                self.assertEqual([b[int(j)-1][k] for k in 'ohlc'],list(map(float,v)))
            self.view(50000,basis)
            self.assertEqual(self.view(300000,basis),f)
    def test_resume_corrupt(self):
        self.call('open',id='Q')
        self.call('settings',prefs={'tag':"test'1"})
        f=self.view(1000,'ask')
        self.kill()
        (self.dir/'Q.part').write_bytes(b'broken')
        r=self.start()
        self.assertEqual(r['frame'],f)
        self.assertIn('cách ly',r['notice'])
        self.assertEqual(r['prefs']['tag'],"test'1")
        self.kill()
        self.assertEqual(self.start()['frame'],f)
        self.kill()
        path=self.dir/'Q.ndjson'
        path.write_bytes(path.read_bytes()[:-2])
        r=self.start()
        self.assertIsNone(r['frame'])
        self.assertIn('Sai dữ liệu',r['notice'])
        self.assertTrue(path.exists())
        self.kill()
        path.unlink()
        self.assertIn('Mất đoạn',self.start()['notice'])
    def test_rebuild_index_and_clean_quit(self):
        self.call('open',id='Q')
        self.call('quit')
        self.proc.wait()
        self.proc.stdin.close()
        self.proc.stdout.close()
        db=sqlite3.connect(self.dir/'state.sqlite')
        db.execute("delete from kv where k='Q'")
        db.commit()
        db.close()
        recovered=self.start()
        self.assertIsNone(recovered['meta'])
        self.assertIn('lập lại',recovered['notice'])
        self.assertEqual(self.call('open',id='Q')['notice'],'')
        self.assertEqual(len(self.call('init')['segments']),1)
    def test_alerts(self):
        self.call('open',id='Q')
        self.view(1000)
        for rank in (1,1,2,-1):
            v=self.call('incident',rank=rank)
        self.assertTrue(v['health']['ack'])
        self.assertEqual(len(v['health']['log']),2)
        self.assertEqual(v['latency'],[20,20])
        self.call('view',at=1200,basis='mid',fail=True)
        self.assertEqual(self.call('init')['health']['rank'],2)
        self.call('incident',rank=3)
        self.assertEqual(len(self.call('incident',rank=0)['health']['log']),4)
        self.assertEqual(self.view(1200)['count'],6)
    def test_pair_removal(self):
        for i in ['T','Q','L']:self.call('open',id=i)
        self.call('remove_pair',fail=True)
        self.call('pin',id='Q')
        self.call('remove_pair',confirm=True,fail=True)
        self.assertEqual(len(self.call('init')['segments']),3)
        self.call('pin',id='Q')
        self.call('remove_pair',confirm=True)
        self.kill()
        self.assertEqual([s['id'] for s in self.start()['segments']],['T'])
    def test_retention(self):
        for i in ['Q','T','L']: self.call('open',id=i)
        self.call('pin',id='Q')
        self.call('delete',id='Q',confirm=True,fail=True)
        self.call('delete',id='L',fail=True)
        self.call('quota',bytes=1000000)
        (self.dir/'simulation').write_bytes(bytes(1000000))
        self.call('quota',bytes=1000000,fail=True)
        ids={s['id'] for s in self.call('init')['segments']}
        self.assertEqual(ids,{'Q','L'})
        self.call('open',id='T',fail=True)
        self.call('quota',bytes=100000000000)
        self.call('delete',id='L',confirm=True)
        self.kill()
        self.assertEqual([s['id'] for s in self.start()['segments']],['Q'])
        self.assertFalse((self.dir/'L.ndjson').exists())
    def test_parquet(self):
        self.call('open',id='L')
        raw=(self.dir/'L.ndjson').read_bytes().splitlines()
        records=[]
        for line in raw:
            digest,body=line.split(b' ',1)
            self.assertEqual(zlib.crc32(body),int(digest,16))
            records.append((json.loads(body)['seq'],body.decode()))
        self.assertEqual(len(records),1200)
        db=duckdb.connect(':memory:',config={'threads':2,'autoinstall_known_extensions':False,'autoload_known_extensions':False})
        db.execute('create table events(seq bigint, event_json varchar)')
        db.executemany('insert into events values (?,?)',records)
        part=self.dir/'lab.parquet.part'
        dest=self.dir/'lab.parquet'
        db.execute(f"copy events to '{part}' (format parquet,compression zstd)")
        self.assertFalse(dest.exists())
        part.rename(dest)
        self.assertEqual(db.execute('select * from read_parquet(?) order by seq',[str(dest)]).fetchall(),records)
        self.assertEqual(db.execute('select distinct compression from parquet_metadata(?)',[str(dest)]).fetchall(),[('ZSTD',)])
        db.close()
if __name__=='__main__':unittest.main(verbosity=2)
