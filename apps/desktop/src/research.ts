// The only mutable controls here select a view or create a new locked study.
const researchNames={personal:'A · Khung cá nhân',main:'B · Theo gợi ý',candidate:'C · Mô hình thử',stress:'D · Tăng phí',
 mid:'Chỉ giá giữa',trade:'Chỉ giá khớp',early:'Thoát sớm',silent:'Bỏ qua khi im lặng'}
const researchKinds={buy:'Mua',time:'Đóng đúng hạn',stop:'Cắt lỗ',early:'Thoát sớm',same:'Cùng chiều · giữ nguyên',
 opposite:'Ngược chiều · giữ nguyên',conflict:'Hai giá khác hướng',flat:'Đi ngang',no_short:'Không bán khống',unset:'Chưa đặt khung cá nhân',
 silent:'Không có gợi ý',stale:'Vị thế ban đầu đã đóng',outside:'Đích ngoài mẫu',locked:'Đã khóa rủi ro',
 capacity:'Vượt hạn mức',bad_stop:'Dừng không hợp lệ',expired:'Quá hạn phản ứng'}
const researchRow=(...fields)=>'<tr>'+fields.map(x=>'<td>'+x+'</td>').join('')+'</tr>'
const researchMode=r=>r.plan.mode==='fixture'?'Kịch bản định sẵn':'Giá đã biết · 1 giây và 3 giây'
function researchTable(c,controls:boolean,buttons=false){
 const main=c.accounts.find(a=>a.role==='main')
 const traded=a=>a.events.some(e=>e.kind==='buy')
 return benchTable(['Sổ','Tình trạng','Lượt mua','Phí đã trả','Ròng','So với B','Sụt giảm lớn nhất'],c.accounts.slice(controls?4:0,controls?undefined:4).map(a=>{
   const w=a.wallet,g=a.guard
   const status=[a.open?'Mở '+w.filled+' bước tới '+clock(a.open[1]):'Trống',a.waiting.length?'Chờ '+a.waiting.length:'',
     g.day_locked?'Khóa ngày':'',g.session_locked?'Khóa phiên':'',g.warning?'Chuỗi thua':''].filter(Boolean).join(' · ')
   const name=researchNames[a.role]
   const net=traded(a)?'<b class="'+(a.net>0?'gain':a.net<0?'loss':'')+'">'+labMoney(a.net)+'</b>':'—'
   return researchRow(buttons?'<button id="rsRole'+a.role+'">'+name+'</button>':name,
     a.events.every(e=>e.kind==='unset')&&a.events.length&&!a.waiting.length?'Chưa đặt':status,
     a.events.filter(e=>e.kind==='buy').length,labMoney(w.fee),net,
     a!==main&&traded(main)&&traded(a)?labMoney(a.net-main.net):'—',labMoney(w.drawdown))
 }))
}
function researchEvents(a){
 const rows=a.events.map(e=>researchRow(clock(e.at),clock(e.signal??e.issue),researchKinds[e.kind]+(e.max!=null?' · Tối đa '+e.max:''),
    e.held_end||e.end?clock(e.held_end??e.end):'—',e.steps??'—',exitPrice(e.ask??e.bid),exitPrice(e.stop),e.balance!=null?labMoney(e.balance):'—'))
 return '<h3>Nhật ký · '+researchNames[a.role]+'</h3>'+
   a.waiting.map(q=>'<p>Đang chờ tín hiệu phát lúc '+clock(q.issue)+' · Phản ứng từ '+clock(q.ready)+' · Hạn '+clock(q.end)+'</p>').join('')+
   (rows.length?benchTable(['Mốc','Phát','Xử lý','Hạn giữ','Bước','Ask vào / Bid ra','Dừng','Số dư khi đóng'],rows):'')
}
function researchSignals(r){
 const sign=v=>v==null?'—':v>0?'Tăng':v<0?'Giảm':'Ngang'
 const pair=v=>sign(v.mid)+' / '+sign(v.trade)
 const hit=v=>v==null?'—':v?'Đúng':'Sai'
 const verdict=v=>hit(v.mid)+' / '+hit(v.trade)
 const status={outside:'Ngoài mẫu',pending:'Chưa đến hạn',missing:'Thiếu giá'}
 return '<h3>Chấm hướng độc lập · '+r.signals.length+' tín hiệu</h3><p>Giá giữa / giá khớp. Chấm cả khi không vào vị thế. Mỗi ô chỉ tính đúng sai khi có giá tại đích.</p>'+
   r.signals.map(s=>'<details><summary>'+clock(s.at)+' · '+(s.h?benchTime(s.h):'Im lặng')+' · B '+pair(s.base)+' · C '+pair(s.candidate)+' · Đã chấm '+s.scores.filter(q=>q.status==='scored').length+' / '+s.scores.length+'</summary>'+
    benchTable(['Khung','Tại đích','B','C'],s.scores.map(q=>q.status==='scored'?researchRow(benchTime(q.h),pair(q),verdict(q.base),verdict(q.candidate)):researchRow(benchTime(q.h),status[q.status],'—','—')))+'</details>').join('')
}
function researchPanel(info,request,link,reopen,study?){
 const body=el('labBody'),run=info.run,at=state.frame.at
 for(const k of ['labBooks','labAI','labExits','labResearch'])el(k).classList.toggle('on',k==='labResearch')
 if(!run||info.before||!info.quote){
   body.innerHTML='<p>Hãy chọn hoặc tạo nhóm có vốn và báo giá Bid/Ask trong Sổ vốn ảo.</p>'
   return
 }
 const read=(study?)=>request('lab_research_read',{run,study},draw)
 function draw(v){
   const r=v.report
   body.innerHTML='<div class="row"><b>Nhóm '+run+' · '+(v.study?'Lượt '+v.study+' / '+v.count:'Chưa có lượt')+'</b><i></i>'+
     (v.count?'<button id="rsPrev" '+(v.study<=1?'disabled':'')+'>‹ Trước</button><button id="rsNext" '+(v.study>=v.count?'disabled':'')+'>Sau ›</button>':'')+
     (!info.readonly&&state.meta.duration-at>=60000?'<button id="rsNew" class="primary">＋ Lượt mới</button>':'')+'</div><div id="rsBody"></div>'
   const box=el('rsBody')
   if(v.count){link('rsPrev',()=>read(v.study-1));link('rsNext',()=>read(v.study+1))}
   if(el('rsNew'))link('rsNew',form)
   if(v.before){
     box.innerHTML='<p>Lượt này bắt đầu sau mốc đang xem.</p><button id="rsStart">Tới '+clock(v.before)+'</button>'
     link('rsStart',()=>reopen(v.before,run,v.study,true))
   }else if(r)report()
   else if(el('rsNew'))form()
   else box.textContent=info.readonly?'Hãy chọn nhóm đang hoạt động tại mốc có thể ghi.':'Cần ít nhất 60 giây còn lại. Tua về mốc sớm hơn.'
   function form(){
     const cfg=info.config
     box.innerHTML='<section><h2>So sánh bốn sổ độc lập</h2><p>Mỗi sổ bắt đầu với '+labMoney(cfg.capital)+' '+cfg.currency+', phí mỗi bước mỗi chiều '+labMoney(cfg.fee)+' và cùng các giới hạn của nhóm. Ba sổ thủ công giữ nguyên.</p>'+
       '<p>Khung cá nhân · '+benchTime(v.personal)+(v.personal?'':' · Đặt trong So khung trước khi khóa nếu muốn thử sổ A. Khi thiếu khung và gợi ý, B bỏ qua.')+'</p>'+
       '<label>Nguồn tín hiệu mẫu <select id="rsMode"><option value="fixture">Kịch bản định sẵn</option><option value="trend">So với giá trước 1 và 3 giây</option></select></label>'+
       '<div class="labCols">'+labInput('rsSteps','Số bước mua')+labInput('rsDistance','Khoảng dừng từ Ask (đơn vị giá)')+labInput('rsExtra','Phụ phí sổ D / bước / chiều')+'</div>'+
       '<p>Ba giá trị phải dương. Chỉ mua ảo, một vị thế mỗi sổ. Nếu quá hạn mức, bỏ qua toàn bộ. Mẫu BTC cần cả Khớp lệnh và Bid/Ask. Mẫu vàng chỉ có giá giữa để chấm hướng.</p>'+
       '<button id="rsLock" class="primary">Khóa và bắt đầu tại '+clock(at)+'</button>'+(v.count?' <button id="rsBack">Quay lại</button>':'')+'</section>'
     if(v.count)link('rsBack',()=>draw(v))
     link('rsLock',()=>request('lab_research_lock',{run,count:v.count,pref_revision:v.pref_revision,plan:{mode:el('rsMode').value,
       steps:labUnits('rsSteps',0),distance:labUnits('rsDistance',2),extra:labUnits('rsExtra')}},draw))
   }
   function report(){
     const manual=info.result.balances[0]
     box.innerHTML='<section><div class="exitTitle"><b>'+safe(r.asset)+' · '+researchMode(r)+'</b><span>'+clock(r.start)+' → '+clock(r.as_of)+'</span></div>'+
       '<p>Khung cá nhân · '+benchTime(r.personal)+' · '+r.plan.steps+' bước · Khoảng dừng '+exitPrice(r.plan.distance)+' · Phụ phí D '+labMoney(r.plan.extra)+' '+r.currency+' mỗi bước mỗi chiều.</p>'+
       '<small>Lịch phát và thời hạn đặt sẵn. Chưa dùng AI thật. D chỉ thử phí cao hơn. Chưa xếp hạng.</small></section>'+
       '<div class="row exitButtons"><b>Trễ phản ứng</b>'+r.cases.map(c=>'<button id="rsDelay'+c.delay+'">'+c.delay+' giây</button>').join('')+'<i></i>'+
       (at>r.start?'<button id="rsStart">Về lúc phát</button>':'')+(at<r.end?'<button id="rsEnd" class="primary">Tua tới cuối mẫu</button>':'')+'</div>'+
       '<div class="row exitButtons"><button id="rsSeries" class="primary">So nhiều phiên</button><span>Cả lượt · Cùng điểm vào · Vốn nối tiếp</span></div><div id="rsCase"></div><div id="rsJournal"></div><section><b>Của tôi · Sổ thủ công riêng</b><p>Toàn nhóm tới '+clock(info.sealed??at)+' · Vốn hiện tại '+labMoney(manual.equity)+' '+r.currency+' · Đang giữ '+manual.filled+' bước · Phí '+labMoney(manual.fee)+'. Không tính vào so sánh hoặc báo cáo.</p></section>'+
       '<div id="rsSignals">'+researchSignals(r)+'</div><div class="row exitButtons exitOptions"><label><input type="checkbox" id="rsAll" checked> Bốn độ trễ</label><label><input type="checkbox" id="rsScores"> Chấm hướng</label><label><input type="checkbox" id="rsEvents"> Nhật ký</label><button id="rsPreview">Xem trước báo cáo</button></div><div id="rsExport"></div>'
     link('rsSeries',()=>request('lab_research_series',{run,study:v.study},data=>{
       if(!data.report)throw Error('Chưa tới mốc bắt đầu')
       seriesPanel(box,data.report,link,report,current.delay)
     }))
     if(el('rsEnd'))link('rsEnd',()=>reopen(r.end,run,v.study,true))
     if(el('rsStart'))link('rsStart',()=>reopen(r.start,run,v.study,true))
     let current,role='main'
     const reset=()=>el('rsExport').innerHTML=''
     function select(c){
       reset()
       current=c
       for(const d of r.cases)el('rsDelay'+d.delay).classList.toggle('on',c===d)
       el('rsCase').innerHTML='<h3>Kết quả · '+r.currency+' · Chọn tên sổ để xem nhật ký</h3>'+researchTable(c,false,true)+
         '<h3>Nhánh đối chứng</h3>'+researchTable(c,true,true)+
         '<p>Ròng gồm lãi lỗ đang mở và phí đã trả. Dấu — khi chưa giao dịch hoặc không thể so. Chênh lệch tính cho cả lượt, gồm các cơ hội mới sau khi thoát sớm.</p>'
       function journal(a){
         role=a.role
         for(const x of c.accounts)el('rsRole'+x.role).classList.toggle('on',x===a)
         el('rsJournal').innerHTML=researchEvents(a)
       }
       for(const a of c.accounts)link('rsRole'+a.role,()=>journal(a))
       journal(c.accounts.find(a=>a.role===role))
     }
     for(const c of r.cases)link('rsDelay'+c.delay,()=>select(c))
     select(r.cases[0])
     for(const key of ['rsAll','rsScores','rsEvents'])el(key).onchange=reset
     link('rsPreview',()=>{
       const copy=JSON.parse(JSON.stringify({...r,cases:el('rsAll').checked?r.cases:[current]}))
       if(!el('rsScores').checked)delete copy.signals
       if(!el('rsEvents').checked)for(const c of copy.cases)for(const a of c.accounts){delete a.events;delete a.guard.events}
       const raw=JSON.stringify(copy,null,2)
       const html='<!doctype html><html lang="vi"><meta charset="utf-8"><title>TRACE · Nghiên cứu</title><style>body{font:15px system-ui;margin:4%}td,th{padding:7px;border-bottom:1px solid #ccc;text-align:left}pre{white-space:pre-wrap}</style><h1>Nhóm nghiên cứu · Mô phỏng</h1><p>'+safe(r.asset)+' · '+researchMode(r)+' · '+clock(r.as_of)+' · '+r.currency+' · Chưa xếp hạng</p>'+
         (el('rsAll').checked?r.cases:[current]).map(c=>'<h2>Trễ '+c.delay+' giây</h2>'+researchTable(c,false)+researchTable(c,true)+(el('rsEvents').checked?c.accounts.map(researchEvents).join(''):'')).join('')+
         (copy.signals?researchSignals(copy):'')+'<details><summary>Dữ liệu đã chọn</summary><pre>'+safe(raw)+'</pre></details></html>'
       el('rsExport').innerHTML='<p>'+copy.cases.length+' mức trễ · Mô phỏng</p><pre>'+safe(raw)+'</pre><button id="rsJSON">Lưu JSON</button> <button id="rsHTML">Lưu HTML</button><p id="rsPath"></p>'
       for(const ext of ['html','json'])link('rs'+ext.toUpperCase(),async()=>{
         const output=await call('save',{ext,body:ext==='json'?raw:html})
         if(el('rsPath'))set('rsPath',output.path)
       })
     })
   }
 }
 return read(study)
}
