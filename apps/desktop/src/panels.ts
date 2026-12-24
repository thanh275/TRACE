const catalog={
 RMA:'Trung bình Wilder',TRIMA:'Trung bình tam giác',ZLEMA:'EMA giảm trễ',ALMA:'Trung bình Arnaud Legoux',LINREG:'Hồi quy tuyến tính',MIDPOINT:'Trung điểm giá đóng',MEDIAN:'Trung vị giá đóng',HL2:'Giá trung vị cao thấp · trung bình',TYP:'Giá điển hình · trung bình',
 PPO:'Dao động giá phần trăm · 12/26',APO:'Dao động giá tuyệt đối · 12/26',DPO:'Giá bỏ xu hướng',NATR:'Biên độ thực chuẩn hóa',BBW:'Độ rộng Bollinger',BBP:'Vị trí trong Bollinger',AROON:'Aroon lên và xuống',SLOPE:'Độ dốc hồi quy',BOP:'Cân bằng sức mua bán',ER:'Hiệu suất Kaufman',CHOP:'Độ nhiễu xu hướng',RANGE:'Biên độ cao thấp',HV:'Độ lệch chuẩn lợi suất log',RVI:'Sức mạnh tương đối thân nến',
 ADL:'Tích lũy và phân phối',PVT:'Xu hướng giá và lượng',EFI:'Chỉ số lực Elder',VR:'Khối lượng tương đối',VOSC:'Dao động lượng khớp',BUYSELL:'Tỷ lệ mua chủ động',
 SMA:'Trung bình đơn giản',EMA:'Trung bình hàm mũ',WMA:'Trung bình có trọng số',HMA:'Trung bình Hull',BB:'Dải Bollinger',KC:'Kênh Keltner',DC:'Kênh Donchian',RSI:'Sức mạnh tương đối',MACD:'Hội tụ phân kỳ · 12/26',STOCH:'Stochastic','W%R':'Williams %R',ATR:'Biên độ thực trung bình',STD:'Độ lệch chuẩn',CCI:'Chỉ số kênh hàng hóa',MOM:'Động lượng',ROC:'Tốc độ thay đổi',
 DEMA:'Trung bình hàm mũ kép',TEMA:'Trung bình hàm mũ ba',TRIX:'Tốc độ thay đổi EMA ba lần',CMO:'Động lượng Chande',
 VWMA:'Trung bình theo khối lượng',CMF:'Dòng tiền Chaikin',MFI:'Chỉ số dòng tiền',DELTA:'Chênh lệch mua bán theo chu kỳ',CVD:'Chênh lệch mua bán lũy kế',OBV:'Khối lượng cân bằng'
}
function modal(title,html){pause();set('heading',title);el('content').innerHTML=html;if(!el('panel').open)el('panel').showModal()}
function showStudies(){
 if(state.meta.mask===4){
   set('number','');set('studies','Bật khớp lệnh hoặc Bid/Ask để có nến tính chỉ báo.');return
 }
 set('number','· '+computed.length)
 el('studies').innerHTML=computed.map((s,j)=>s.preview?'<div class="row">Thử '+s.k+' '+s.n+'<i></i><button id="commitPreview">Giữ</button><button id="clearPreview">Bỏ</button></div>':'<div class="row"><button data-edit="'+j+'" style="color:'+s.color+'">'+s.k+(cumulative(s.k)?'':' '+s.n)+'</button><i></i>'+(s.off?'Ẩn':valid(s.data[0].at(-1))?fmt(s.data[0].at(-1),4):'Thiếu nến')+'<button data-hide="'+j+'" title="Ẩn hoặc hiện">'+(s.off?'○':'●')+'</button><button data-drop="'+j+'" title="Gỡ">×</button></div>').join('')||'Chọn “Thêm chỉ báo” trên biểu đồ.'
 if(el('commitPreview')){
   bind('commitPreview',async()=>{if(studyPreview?.gen===state.gen){const {k,n,color}=studyPreview;prefs.studies.push({k,n,color});studyPreview=null;await persist()}})
   bind('clearPreview',()=>{studyPreview=null;refreshStudies();showStudies()})
 }
 el('studies').querySelectorAll('button[data-edit],button[data-hide],button[data-drop]').forEach(b=>b.onclick=()=>{let {edit,hide,drop}=b.dataset
 if(edit!=null)return editStudy(prefs.studies[edit].k,+edit)
 if(hide!=null)prefs.studies[hide].off=!prefs.studies[hide].off
 else prefs.studies.splice(+drop,1)
 persist()})
}
function editStudy(k,j=-1){
 const s=prefs.studies[j]||{n:k==='MACD'?9:oscillator(k)?14:20,color:[gold,'#a49aff','#63b9ff','#fd8db3'][prefs.studies.length%4]}
 modal(k+' · '+catalog[k],'<p>'+(oscillator(k)?'Ô phụ':'Trên biểu đồ giá')+' · Dùng nến '+state.frame.seconds+' giây theo nền giá đã chọn. Chưa đủ nến sẽ để trống.</p><div class="row"><label>Chu kỳ '+(k==='MACD'?'tín hiệu':'')+' <input type="number" min="2" max="300" id="period" value="'+s.n+'"></label><input type="color" id="color" value="'+s.color+'"><i></i><button class="primary" id="apply">'+(j<0?'Thêm':'Lưu')+'</button></div>')
 if(cumulative(k)){
   el('period').parentElement.hidden=true
   el('content').querySelector('p').textContent='Tính từ đầu phiên tới mốc phát. '+(({CVD:'Mua chủ động trừ bán chủ động.',ADL:'Lượng khớp theo vị trí giá đóng trong nến.',PVT:'Lượng khớp nhân thay đổi giá tương đối.',OBV:'Cộng hoặc trừ tổng lượng theo hướng đóng nến. Nến đầu làm mốc 0.'})[k])
 }
 bind('apply',async()=>{let n=+el('period').value;if(!Number.isInteger(n)||n<2||n>300)return toast('Chọn số nguyên từ 2 đến 300')
 prefs.studies[j<0?prefs.studies.length:j]={k,n,color:el('color').value};await persist();el('panel').close()})
}
function library(){
 modal('Thêm chỉ báo','<div class="row"><input type="search" placeholder="Tìm tên hoặc mã..." id="search"><select id="group"><option>Tất cả</option><option>Trên giá</option><option>Ô phụ</option><option>Yêu thích</option><option>Khối lượng</option></select></div><div id="list"></div>')
 const list=()=>{let term=el('search').value.toLowerCase(),g=el('group').selectedIndex
 el('list').innerHTML=Object.entries(catalog).map(([k,label])=>{
 let star=prefs.favorites.includes(k),available=!needsVolume(k)||!!(state.meta.mask&1)
 return ((k+' '+label).toLowerCase().includes(term)&&(!g||g===3&&star||g===4&&needsVolume(k)||g===(oscillator(k)?2:1)))?'<div class="row entry"><button data-star="'+k+'">'+(star?'★':'☆')+'</button><b>'+k+'</b><span>'+label+'</span><i></i>'+ (available?'<button data-add="'+k+'">＋ Thêm</button>':'<small>Cần lượng khớp M3</small>')+'</div>':''}).join('')
 el('list').querySelectorAll('button').forEach(b=>b.onclick=()=>{let {star,add}=b.dataset;if(add)return editStudy(add)
 let fav=prefs.favorites;fav.includes(star)?fav.splice(fav.indexOf(star),1):fav.push(star);persist();list()})
 }
 bind('search',list,'oninput');bind('group',list,'onchange');list()
}
bind('ind',library)
async function incident(rank){
 await sync('incident',{rank})
 await monitor()
}
async function monitor(){
 pause();let metrics=await call('metrics'),info=await call('init')
 if(info.gen!==state.gen){await sync();return monitor()}
 state.used=info.used;state.segments=info.segments
 let m=info.meta
 const mib=(bytes)=>bytes==null?'—':fmt(bytes/1048576,1)+' MiB'
 const lastKnown=m?.ticks.filter(t=>t<=info.frame.at).at(-1)
 modal('Giám sát phiên',row('Cửa sổ · mã hoạt động',metrics.windows+' · '+(m||!metrics.offline?1:0))+row('Sàn · AI · cập nhật',metrics.offline?'Đã tắt':'Binance Spot đang chạy')+
 row('RAM Tauri / lõi Rust',mib(metrics.host_rss)+' / '+mib(metrics.core_rss))+
 '<p>TRACE · Tích hợp · RAM tại lúc mở bảng, chưa gồm các tiến trình WebKit.</p>'+
 marketMetrics(info)+(m?.mask?'<button id="compare">So sánh phiên</button>':'')+(m?'<h3>'+m.symbol+' · '+m.source+'</h3>'+row('Toàn mẫu · trùng / sai mã',m.duplicate+' / '+m.excluded)+row('Mốc phát / nhận cuối',clock(info.frame.at)+' / '+(lastKnown==null?'—':clock(lastKnown)))+row('Tình trạng',info.health.reason||(lastKnown==null?'Chưa có sự kiện':'Đang xem mẫu'))+row('Độ trễ trung vị 5 / 30 sự kiện gần nhất',(info.latency||[]).map(x=>x==null?'—':x+' ms').join(' / '))+'<p>'+(info.health.rank>=2?'Khóa phát tiến. Có thể xem lại phần trước.':info.health.rank?'Cảnh báo độ trễ. Có thể xem lại.':'Phát lại sẵn sàng.')+' AI và giao dịch luôn tắt.</p><div class="row"><button id="slow">Nguồn chậm</button><button id="wrong">Sai mã</button><button id="lost">Mất luồng</button><button id="ack">Đã xem</button><button id="ok">Phục hồi</button><button id="removePair">Gỡ cặp…</button></div><p>'+info.health.log.map(safe).join('<br>')+'</p>':'')+
 '<h3>Phục hồi</h3><p>'+safe(info.notice||'Không có cảnh báo phục hồi trong phiên này.')+'</p>'+
 '<h3>Kho mẫu · '+(info.used/1000).toFixed(1)+' KB</h3><div class="row"><select id="quota"><option value="100000000000">100 GB</option><option value="500000000000">500 GB</option><option value="1000000000000">1 TB</option><option value="1000000">1 MB · thử nghiệm</option></select><button id="limit">Đặt hạn mức</button></div><p>Giảm hạn mức có thể dọn đoạn cũ nhất chưa ghim. Phiên đang mở được giữ lại.</p>'+
 info.segments.map(s=>'<div class="row entry"><b>'+s.id+' · '+s.rows+' dòng</b><span>'+s.origin+'</span><i></i><button data-pin="'+s.id+'">'+(s.pin?'Bỏ ghim':'Ghim')+'</button><button data-del="'+s.id+'" '+(s.pin?'disabled':'')+'>Xóa</button></div>').join('')+'<p>Chỉ số dung lượng đo khi mở bảng. Giới hạn không đặt trước dung lượng SSD.</p><small>TradingView Lightweight Charts™ v5.0.9 · © 2025 TradingView, Inc. · Apache 2.0 · tradingview.com</small>')
 if(m){
 if(m.mask)bind('compare',()=>compareSamples(info))
 bind('removePair',()=>{
 modal('Gỡ '+m.symbol,'<p>Gỡ cặp sẽ dừng phiên. Bạn muốn giữ hay xóa lịch sử của các mẫu cùng cặp? Đóng cửa sổ này để hủy.</p><div class="row"><button id="keep">Giữ lịch sử</button><button id="erase">Xóa lịch sử</button><button id="cancel">Hủy</button></div>')
 bind('cancel',monitor);bind('keep',()=>sync('home'))
 bind('erase',()=>verifyAction('Xóa mọi mẫu đã lưu của '+m.symbol+'? Nếu có mẫu ghim, TRACE sẽ từ chối.',()=>sync('remove_pair',{confirm:true})))
 })
 for(const [id,label,rank] of [['slow','Nguồn chậm',1],['wrong','Sai mã',2],['lost','Mất luồng',3],['ok','',0]] as const)bind(id,()=>incident(rank))
 bind('ack',()=>incident(-1))}
 el('quota').value=info.quota
 bind('limit',()=>{let bytes=+el('quota').value;verifyAction('Đặt giới hạn '+el('quota').selectedOptions[0].text+' và dọn lịch sử nếu cần?',()=>sync('quota',{bytes}))})
 el('content').querySelectorAll('[data-pin],[data-del]').forEach(b=>b.onclick=async()=>{
 let {pin,del}=b.dataset
 if(pin){await sync('pin',{id:pin});return monitor()}
 verifyAction('Xóa lịch sử '+del+' và cấu hình phiên? Bản mẫu gốc vẫn có thể được chọn lại.',()=>sync('delete',{id:del,confirm:true}))
 })
}
function verifyAction(text,fn){modal('Xác nhận','<p>'+safe(text)+'</p><button id="yes">Xác nhận</button>');bind('yes',async()=>{await fn();await monitor()})}
bind('monitor',monitor)
async function report(){
 pause();let info=await call('init'),m=info.meta,f=info.frame
 const fields:any={'Phiên':m?{source:m.source,symbol:m.symbol,origin:m.origin,at_ms:f.at,basis:f.basis,candle_seconds:m.mask===4?null:f.seconds}:'Chưa mở','Tổng hợp':{events:f?.count,bars:f?.bars.length,volume:f?.volume},'Nến và ID':f?.bars||[],'Chỉ báo':(info.prefs?.studies||[]).map(s=>({key:s.k,period:cumulative(s.k)?null:s.n,last:calc(s,f.bars).map(a=>a.at(-1))})),'Phục hồi':info.notice||'Không có cảnh báo','Sự cố mô phỏng':info.health.log,'Kho mẫu':info.segments}
 if(m?.mask){
    fields['Kênh và sự cố']={channels:m.stream,incident:f.incident}
    if(m.mask&6)fields['Sổ lệnh và báo giá']={price_unit:'0.01 USDT',size_unit:'0.001 BTC',snapshot:f.market}
 }
 modal('Xuất báo cáo cục bộ','<div class="row">'+Object.keys(fields).map((k,i)=>'<label><input type="checkbox" '+(i===2?'':'checked')+' value="'+k+'"> '+k+'</label>').join('')+'</div><pre id="preview"></pre><div class="row"><button id="json">Lưu JSON</button><button id="html">Lưu HTML</button></div><p id="saved"></p>')
 let text=''
 function preview(){let data={'TRACE':'Tích hợp · GIẢ LẬP · ngoại tuyến'};el('content').querySelectorAll('input:checked').forEach(b=>data[b.value]=fields[b.value]);text=JSON.stringify(data,null,2);set('preview',text)}
 preview();el('content').querySelectorAll('input').forEach(b=>b.onchange=preview)
 for(let ext of ['json','html'])bind(ext,async()=>{let body=ext==='json'?text:'<!doctype html><meta charset="utf-8"><title>TRACE</title><h1>TRACE · Phiên giả lập</h1><pre>'+safe(text)+'</pre>';let r=await call('save',{ext,body});set('saved','Đã lưu tại '+r.path)})
}
bind('report',report)
