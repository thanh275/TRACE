"""Produce one offline preview and a matching, allowlisted JSON file for selected starts."""
from datetime import datetime
from pathlib import Path
import argparse
import json
import re

ROOT = Path(__file__).resolve().parents[1]
CHECKS = Path.home() / 'Library/Application Support/TRACE/M3/Checks'
CHANNELS = ['btcusdt@trade', 'btcusdt@bookTicker', 'btcusdt@depth@100ms']
COLUMNS = {
    'build':'Bản thử', 'startUTC':'Bắt đầu · UTC', 'endUTC':'Kết thúc · UTC',
    'channels':'Kênh', 'status':'Mã ứng dụng', 'assessment':'Đánh giá mẫu',
    'elapsed':'Đã đo · s', 'duration':'Dự kiến · s', 'firstReadyMs':'Đủ kênh lần đầu · ms',
    'trades':'Khớp trực tiếp', 'quotes':'Bid/Ask', 'depth':'Cập nhật độ sâu',
    'matched':'Cùng ID và khớp', 'mismatch':'Cùng ID nhưng lệch',
    'overlap':'Khớp với REST cuối lượt', 'snapshotsRequested':'Lần yêu cầu ảnh',
    'snapshots':'Ảnh đã đọc', 'missing':'ID nhảy qua', 'repaired':'ID bù được',
    'remaining':'ID còn thiếu', 'repairRequests':'Lần yêu cầu bù',
    'gap_count':'Khoảng thiếu giao dịch', 'duplicates':'Giao dịch lặp',
    'gaps':'Đứt chuỗi độ sâu', 'old':'Cập nhật cũ bỏ qua', 'invalid':'Lỗi đầu vào',
    'resets':'Lần hủy sổ', 'last_reset':'Lý do gần nhất', 'reconnects':'Lần nối lại',
    'cutMs':'Mốc ngắt · ms', 'restoredMs':'Mốc đủ kênh lại · ms',
    'recoveryMs':'Từ ngắt đến đủ kênh · ms', 'samples':'Mẫu xử lý trên lõi',
    'processing_us_upper':'p50 / p95 / p99 · µs', 'events':'Mốc kỹ thuật · ms'
}
def require(ok):
    if not ok:
        raise ValueError("Invalid M3 report")
def stamp(s):
    datetime.strptime(s, '%Y-%m-%dT%H:%M:%SZ')
    return s
def natural(i):
    require(type(i) is int and 0 <= i <= 2**53-1)
    return i
def select(raw):
    stats = raw['stats']
    r = {'build':raw.get('build',1), 'startUTC':stamp(raw['startUTC']),
         'endUTC':stamp(raw['endUTC']) if raw['endUTC'] else None}
    require(type(r['build']) is int and r['build'] in (1,2))
    channels=raw['channels']
    require(channels and channels == [x for x in CHANNELS if x in channels])
    r['channels']=channels
    code=raw['status']
    require(re.fullmatch('[A-Z][A-Z0-9_-]{0,30}',code))
    r['status']=code
    for key in 'duration elapsed reconnects snapshotsRequested firstReadyMs cutMs restoredMs repairRequests'.split():
        r[key]=natural(raw[key]) if key in raw else None
    for key in 'trades quotes depth matched mismatch snapshots missing duplicates gaps old invalid resets samples overlap repaired gap_count'.split():
        r[key]=natural(stats[key]) if key in stats else None
    require(r['duration'] in (30,900,3600) and r['elapsed']<=r['duration'])
    require(all(r[k] is not None for k in ('elapsed','trades','quotes','depth','matched','mismatch','missing','gaps','invalid','overlap')))
    r['events']=raw['events']
    require(all(re.fullmatch(r'[0-9]{1,8} (READY|CONTROLLED_CLOSE|LINK_DOWN|PARTIAL|TRADE_GAP|REST_CHECK)',e) for e in r['events']))
    r['last_reset']=stats.get('last_reset')
    require(r['last_reset'] in (None,'RECONNECT','GAP','THIN','CROSS','OLD_SNAPSHOT'))
    r['processing_us_upper']=[natural(i) for i in stats['processing_us_upper']]
    require(len(r['processing_us_upper'])==3)
    r['remaining']=natural(r['missing']-(r['repaired'] or 0))
    r['recoveryMs']=natural(r['restoredMs']-r['cutMs']) if r['restoredMs'] is not None else None
    if code=='STOPPED' or CHANNELS[0] not in channels:
        r['overlap']=None
    if not r['endUTC'] or code in ('START','RUNNING'):
        assessment='Chưa kết thúc'
    elif code=='STOPPED':
        assessment='Dừng sớm · Chưa đủ thời lượng'
    elif code!='OK' or r['duration']!=r['elapsed'] or r['invalid'] or r['mismatch'] or r['gaps']:
        assessment='Cần kiểm tra'
    elif (r['duration']==3600 or r['cutMs'] is not None) and r['recoveryMs'] is None:
        assessment='Chưa xác minh phục hồi'
    elif r['remaining']:
        assessment='Đã nối lại, còn thiếu ID' if r['recoveryMs'] is not None else 'Còn thiếu ID'
    elif r['missing']:
        assessment='Đủ kênh, đã bù ID'
    else:
        assessment='Đạt phép thử'
    r['assessment']=assessment
    return {k:r[k] for k in COLUMNS}

def render(starts,out):
    records={}
    for p in CHECKS.glob('*.json'):
        item=json.loads(p.read_text())
        utc=item.get('startUTC')
        if utc in starts:
            require(utc not in records)
            records[utc]=select(item)
    require(set(starts)==set(records) and len(records)==len(starts))
    data={'source':'Binance Spot','symbol':'BTCUSDT','runs':[records[t] for t in sorted(records)]}
    template=(ROOT/'apps/m3/Report.html').read_text()
    view=template.replace('@@RECORDS@@',json.dumps(data,ensure_ascii=False)).replace('@@FIELDS@@',json.dumps(COLUMNS,ensure_ascii=False))
    out.mkdir(parents=True,exist_ok=True)
    (out/'TRACE_M3.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
    (out/'TRACE_M3.html').write_text(view)
    for r in data['runs']:
        print(r['startUTC'],r['duration'],r['status'],r['assessment'])
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('starts',nargs='+',type=stamp)
    parser.add_argument('--out',type=Path,default=ROOT/'evidence/m3')
    args=parser.parse_args()
    render(args.starts,args.out)
