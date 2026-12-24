"""TRACE internal, normalised, offline history. No provider access. The caller must supply scope and units."""
from dataclasses import dataclass
from decimal import Decimal
from typing import Optional
from pathlib import Path
import re,hashlib,json

@dataclass(frozen=True)
class Scope:
    source:str
    product:str
    symbol:str
    channel:str
    suffix_confirmed:bool=False
    def check(self):
        if self.source=='Exness' and self.product=='quote' and self.channel=='ticks':
            if self.symbol=='XAUUSD' or (self.suffix_confirmed and self.symbol in ('XAUUSDm','XAUUSDc')):return
        if (self.source,self.product,self.symbol,self.channel)==('Binance','spot','BTCUSDT','trade'):return
        raise ValueError('Nguồn, sản phẩm, mã hoặc kênh chưa được chọn đúng')

@dataclass(frozen=True)
class Event:
    key:str
    time_us:int
    price:Decimal
    ask:Optional[Decimal]
    quantity:Optional[Decimal]
    buyer_maker:Optional[bool]
    # Archive time is not the time at which a live program received the event.

def decimal_value(s):
    if not isinstance(s,str) or not re.fullmatch(r'[0-9]{1,12}(?:\.[0-9]{1,12})?',s) or Decimal(s)<=0:
        raise ValueError('Dữ liệu thập phân sai')
    return Decimal(s)

def load_segment(scope:Scope,unit:str,start_us:int,end_us:int,file:Path):
    scope.check()
    if unit not in ('ms','us') or type(start_us)!=int or type(end_us)!=int or end_us<=start_us:
        raise ValueError('Không xác định được đơn vị hoặc khoảng thời gian')
    events={}
    repeated=0
    checksum=hashlib.sha256()
    with file.open('rb') as stream:
        for line in stream:
            checksum.update(line)
            raw=json.loads(line)
            fields={'source','symbol','channel','product','id','timestamp','unit'}
            quote=scope.channel=='ticks'
            fields.update(('bid','ask') if quote else ('p','q','m'))
            if type(raw)!=dict or set(raw)!=fields:raise ValueError('Sai cấu trúc lịch sử')
            if any(raw[k]!=getattr(scope,k) for k in ('source','symbol','channel','product')):
                raise ValueError('Sai phạm vi của đoạn')
            if unit!=raw['unit'] or type(raw['timestamp'])!=int:raise ValueError('Sai đơn vị')
            at=raw['timestamp']*(1000 if unit=='ms' else 1)
            if not start_us<=at<end_us:raise ValueError('Ngoài khoảng UTC')
            key=raw['id']
            if not isinstance(key,str) or not re.fullmatch(r'[a-zA-Z0-9_.:-]{1,80}',key):
                raise ValueError('Cần ID gốc hoặc ID ổn định của bản ghi đã chuẩn hóa')
            if quote:
                bid,ask=decimal_value(raw['bid']),decimal_value(raw['ask'])
                if bid>ask:raise ValueError('Đảo giá')
                e=Event(key,at,bid,ask,None,None)
            else:
                if type(raw['m'])!=bool:raise ValueError('Thiếu phía chủ động')
                e=Event(key,at,decimal_value(raw['p']),None,decimal_value(raw['q']),raw['m'])
            if key in events:
                if events[key]!=e:raise ValueError('ID trùng nhưng dữ liệu khác')
                repeated+=1
            else:events[key]=e
    if not events:raise ValueError('Đoạn trống')
    return Segment(scope,events,checksum.hexdigest(),repeated)

@dataclass
class Segment:
    scope:Scope
    events:dict[str,Event]
    digest:str
    duplicates:int

def compare(left:Segment,right:Segment):
    if left.scope!=right.scope:raise ValueError('Khác nguồn hoặc mã')
    overlap=left.events.keys() & right.events.keys()
    if not overlap:raise ValueError('Chưa có ID chung để đối chiếu')
    if any(left.events[k]!=right.events[k] for k in overlap):
        raise ValueError('Có sai lệch trong phần giao nhau')
    merged={**left.events,**right.events}
    volume=None
    if left.scope.channel=='trade':
        buy=sum((x.quantity for x in merged.values() if not x.buyer_maker),Decimal(0))
        sell=sum((x.quantity for x in merged.values() if x.buyer_maker),Decimal(0))
        volume={'buy':str(buy),'sell':str(sell),'delta':str(buy-sell)}
    return dict(files=[left.digest,right.digest],common_ids=len(overlap),unique=len(merged),
                duplicates=left.duplicates+right.duplicates,volume=volume,knowledge_time=None)
