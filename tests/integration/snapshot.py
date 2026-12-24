"""Use separate, disposable scratch directories; terminate exporter before and after publication."""
import sys,tempfile,os,json,subprocess
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from research.snapshot import snapshot
import duckdb

def worker(root,point):
    def checkpoint(at):
        if at==point:os._exit(89)
    assert snapshot(root,'L',root/'verified.parquet',checkpoint)==1200
if len(sys.argv)>1:
    worker(Path(sys.argv[1]),sys.argv[2])
    sys.exit(0)
core=os.environ.get('TRACE_TEST_CORE','target/release/trace-core')
for point in ('before_copy','after_copy','verified','published'):
    with tempfile.TemporaryDirectory() as d:
        root=Path(d)
        subprocess.run([core,d],input='{"op":"open","id":"L","v":1,"gen":0}\n{"op":"quit","v":1}\n',text=True,capture_output=True,check=True)
        before=(root/'L.ndjson').read_bytes()
        assert subprocess.run([sys.executable,__file__,d,point],check=False).returncode==89
        dest=root/'verified.parquet'
        assert dest.exists()==(point=='published')
        if not dest.exists():worker(root,None)
        assert list(root.glob('*.parquet'))==[dest]
        with duckdb.connect(':memory:') as db:
            assert (1200,1200)==db.execute('select count(*),count(distinct id) from read_parquet(?)',[str(dest)]).fetchone()
        try:worker(root,None)
        except FileExistsError:pass
        else:raise AssertionError('replaced snapshot')
        assert before==(root/'L.ndjson').read_bytes()
        print(point,'OK, 1200 unique, no overwrite, source unchanged')
