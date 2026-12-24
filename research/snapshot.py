"""Read an immutable TRACE segment while holding a shared writer lock, publish after verification."""
import fcntl,json,os,zlib,sqlite3,uuid
from contextlib import closing
from pathlib import Path
import duckdb

def snapshot(root,kind,dest,stage=lambda _:None):
    root=Path(root)
    dest=Path(dest)
    if kind not in ('Q','T','L') or dest.suffix!='.parquet':
        raise ValueError('Chỉ xuất một đoạn mẫu đã có chỉ mục vào .parquet')
    if dest.exists():
        raise FileExistsError(dest)
    with (root/'writer.lock').open('rb') as lock:
        fcntl.flock(lock,fcntl.LOCK_SH|fcntl.LOCK_NB)
        with closing(sqlite3.connect((root/'state.sqlite').resolve().as_uri()+'?mode=ro',uri=True)) as db:
            row=db.execute('SELECT v FROM kv WHERE k=?',(kind,)).fetchone()
            meta=json.loads(row[0]) if row else {}
        if meta.get('id')!=kind or meta.get('removed'):
            raise ValueError('Đoạn chưa xác nhận hoặc đã gỡ')
        data=(root/(kind+'.ndjson')).read_bytes()
        if len(data)!=meta['bytes'] or zlib.crc32(data)!=meta['crc']:
            raise ValueError('Sai độ dài hoặc CRC đoạn')
        records=[]
        for line in data.splitlines():
            digest,body=line.split(b' ',1)
            if zlib.crc32(body)!=int(digest,16):
                raise ValueError('Sai CRC dòng')
            e=json.loads(body)
            records.append((e['seq'],e['id'],e['event'],e['known'],body.decode()))
        if len(records)!=meta['rows']:
            raise ValueError('Sai số bản ghi')
        temp=dest.with_name(dest.name+'.'+uuid.uuid4().hex+'.part')
        with duckdb.connect(':memory:',config={'threads':2,'autoinstall_known_extensions':False,'autoload_known_extensions':False}) as conn:
            conn.execute('CREATE TABLE events(seq bigint primary key, id varchar unique, event_ms bigint, known_ms bigint, event_json varchar)')
            conn.executemany('INSERT INTO events VALUES (?,?,?,?,?)',records)
            stage('before_copy')
            conn.execute("COPY (SELECT * FROM events ORDER BY seq) TO ? (FORMAT PARQUET, COMPRESSION ZSTD)",[str(temp)])
            stage('after_copy')
            with temp.open('rb') as f:os.fsync(f.fileno())
            if conn.execute('SELECT * FROM read_parquet(?) ORDER BY seq',[str(temp)]).fetchall()!=records:
                raise ValueError('Sai dữ liệu Parquet')
            if conn.execute('SELECT DISTINCT compression FROM parquet_metadata(?)',[str(temp)]).fetchall()!=[('ZSTD',)]:
                raise ValueError('Sai kiểu nén')
            stage('verified')
            os.link(temp,dest)  # publish without replacing any existing snapshot
            stage('published')
            temp.unlink()
            fd=os.open(dest.parent,os.O_RDONLY)
            try:os.fsync(fd)
            finally:os.close(fd)
        return len(records)
