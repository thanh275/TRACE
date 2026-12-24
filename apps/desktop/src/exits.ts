// M5. Render the frozen plan and only what the replay cursor has revealed.
const exitNames={time:'Đúng hạn',fixed:'Cố định',vol:'Biến động',pivots:'Đỉnh đáy',trail:'Dời dừng'}
const exitReasons={time:'Hết hạn',stop:'Cắt lỗ',target:'Chốt lời',trail:'Dừng đã dời'}
const exitIssues={waiting:'Đang chờ báo giá vào',expired:'Hết hạn trước khi vào',invalid_stop:'Giá đã qua điểm dừng khi vào',
 history:'Thiếu lịch sử trước khi vào',levels:'Thiếu hai mức giá hợp lệ',capacity:'Không đủ hạn mức cho một bước'}
const exitPrice=(v)=>v==null?'—':fmt(v/100,2)
function exitHeader(r){
 const p=r.plan,f=r.forecast
 const result=f.end_mid2==null?'Chưa tới đích':f.end_mid2>f.mid2?'Tăng':f.end_mid2<f.mid2?'Giảm':'Không đổi'
 return '<div class="exitTitle"><b>'+safe(r.asset)+' · Giả định mua · '+labelHorizons(p.seconds)+'</b><span>'+clock(r.start)+' → '+clock(r.end)+'</span></div>'+
  '<p>Giá giữa tại đích · '+result+' · '+fmt(f.mid2/200,3)+(f.end_mid2==null?'':' → '+fmt(f.end_mid2/200,3))+
  '. Kết quả từng cách thoát được tính riêng theo Ask và Bid.</p>'+
  '<small>Đã khóa · Dừng '+exitPrice(p.stop)+' · Đích '+exitPrice(p.target)+' · '+p.window+' báo giá · Hệ số '+fmt(p.multiple/100,2)+
  ' · Kích hoạt '+fmt(p.activate/100,2)+'R · Bám '+fmt(p.gap/100,2)+'R · Phí mỗi bước mỗi chiều '+labMoney(r.config.fee)+' '+r.config.currency+'</small>'
}
function exitCase(r,c){
 if(!c.rows)return '<p class="warn">'+exitIssues[c.status]+'</p>'
 const cash=(n)=>n==null?'—':labMoney(n)
 const out=(v)=>v?.net==null?'—':'<b class="'+(v.net>0?'gain':v.net<0?'loss':'')+'">'+(v.net>0?'+':'')+cash(v.net)+'</b>'
 const row=(x)=>{
   if(!x.primary&&!x.control)return '<tr><td>'+exitNames[x.kind]+'</td><td colspan="7">'+exitIssues[x.status]+'</td></tr>'
   const end=x.exit
   return '<tr><td>'+exitNames[x.kind]+'</td><td>'+exitPrice(x.stop)+' / '+exitPrice(x.target)+'</td><td>'+
     (end?exitReasons[end.reason]+'<br><small>'+clock(end.at)+' · '+exitPrice(end.bid)+'</small>':'Đang mở')+
     '</td><td>'+(x.primary?.steps??'—')+'</td><td>'+cash(x.primary?.planned)+'</td><td>'+out(x.primary)+'</td>'+
     '<td>'+cash(x.control.planned)+'</td><td>'+out(x.control)+'</td></tr>'
 }
 const moves=c.rows.find(x=>x.kind==='trail')?.changes||[]
 return '<p>Vào lúc '+clock(c.entry.at)+' · Ask '+exitPrice(c.entry.ask)+' · '+c.history.count+' báo giá trước khi vào. '+
   (c.complete?'Đủ 5 kết quả.':'Chưa đủ 5 kết quả. Dấu — là chưa có số liệu hoặc không áp dụng.')+'</p>'+
   '<div class="exitPair"><div>Chính · Cùng trần rủi ro<b>'+cash(c.shared_cap)+' '+r.config.currency+'</b></div>'+
   '<div>Đối chứng · Cùng khối lượng<b>'+(c.common??'—')+' bước</b></div></div>'+
   benchTable(['Cách thoát','Dừng / Đích ban đầu','Thoát · Bid','Bước chính','Rủi ro chính','Ròng chính','Rủi ro đối chứng','Ròng đối chứng'],c.rows.map(row))+
   '<p>Đơn vị '+r.config.currency+'. Lãi lỗ đã trừ phí hai chiều. Khối lượng làm tròn xuống. Nếu trần chung không đủ một bước, cột chính để trống. Nhánh đúng hạn chỉ dùng giá dừng cố định để tính số bước.</p>'+
   (moves.length?'<details><summary>Lịch sử dời điểm dừng · '+moves.length+' lần</summary>'+
      benchTable(['Mốc','Đỉnh Bid','Dừng mới'],moves.map(m=>'<tr><td>'+clock(m.at)+'</td><td>'+exitPrice(m.peak)+'</td><td>'+exitPrice(m.stop)+'</td></tr>'))+'</details>':'')
}
function exitStudy(info,request,link,reopen,study?){
 const body=el('labBody'),run=info.run
 const at=state.frame.at
 for(const key of ['labBooks','labAI','labExits','labResearch'])el(key).classList.toggle('on',key==='labExits')
 if(!run||info.before||!info.quote){
   body.innerHTML='<p>Chọn nhóm có Bid/Ask tại mốc hiện tại trong Sổ vốn ảo. Nếu chưa có nhóm, hãy tạo nhóm để đặt vốn, phí và giới hạn rủi ro.</p>'
   return
 }
 const read=(study?)=>request('lab_exit_read',{run,study},draw)
 function draw(v){
   const r=v.report
   const choices=[3,5,10,15,30,60,180,300].filter(s=>at+s*1000<=state.meta.duration)
   body.innerHTML='<div class="row"><b>Nhóm '+run+' · '+(v.study?'Lượt '+v.study+' / '+v.count:'Chưa có lượt')+'</b><i></i>'+
     (v.count?'<button id="exitPrev" '+(v.study<=1?'disabled':'')+'>‹ Trước</button><button id="exitNext" '+(v.study>=v.count?'disabled':'')+'>Sau ›</button>':'')+
     (!info.readonly&&choices.length?'<button id="exitNew" class="primary">＋ Lượt mới</button>':'')+'</div><div id="exitBody"></div>'
   if(v.count){
     link('exitPrev',()=>read(v.study-1))
     link('exitNext',()=>read(v.study+1))
   }
   const box=el('exitBody')
   if(el('exitNew'))link('exitNew',form)
   if(v.before){
     box.innerHTML='<p>Lượt này bắt đầu sau mốc đang xem.</p><button id="exitStart">Tới '+clock(v.before)+'</button>'
     link('exitStart',()=>reopen(v.before,run,v.study))
   }else if(r)report()
   else if(el('exitNew'))form()
   else box.textContent=info.readonly?'Chọn nhóm đang hoạt động tại mốc có thể ghi.':'Không còn đủ thời gian. Tua về mốc sớm hơn.'
   function form(){
     const cfg=info.config
     box.innerHTML='<section><div class="labTitle">So sánh cách thoát · Giả định mua</div>'+
       '<p>Dùng bản sao vốn đầu nhóm '+labMoney(cfg.capital)+' '+cfg.currency+', phí và các giới hạn. Mỗi cách bắt đầu với sổ trống. Ba tài khoản của anh giữ nguyên.</p>'+
       '<div class="labCols"><label>Thời hạn từ lúc phát<select id="exitSeconds">'+choices.map(n=>'<option value="'+n+'" '+(n===5?'selected':'')+'>'+labelHorizons(n)+'</option>').join('')+'</select></label>'+
       labInput('exitStop','Cắt lỗ cố định')+labInput('exitTarget','Chốt lời cố định')+'</div>'+
       '<div class="exitFields">'+labInput('exitWindow','Số báo giá trước khi vào')+labInput('exitMultiple','Hệ số biến động')+
       labInput('exitTrigger','Kích hoạt (R)')+labInput('exitGap','Khoảng bám (R)')+'</div>'+
       '<p>Nhập từ 3 báo giá. Các hệ số tối đa 100, cho phép kích hoạt bằng 0. Một R là mức lỗ dự kiến ban đầu gồm phí hai chiều. Dừng chỉ siết khi có đỉnh Bid mới.</p>'+
       '<details><summary>Cách tính trên dữ liệu mẫu</summary><p>Vào theo Ask đầu tiên từ mốc trễ 1, 3, 5 hoặc 10 giây, cùng hạn thoát. Biến động lấy trung bình độ thay đổi tuyệt đối của Bid nhân hệ số, trừ khỏi Bid và cộng vào Ask. Đỉnh đáy dùng đỉnh cao nhất và đáy thấp nhất có hai báo giá kề xác nhận trong cửa sổ đã chọn. Nếu thiếu, giữ trống.</p><p>Chính dùng cùng ngân sách rủi ro khả dụng. Đối chứng dùng số bước lớn nhất mà mọi nhánh đủ điều kiện đều đáp ứng. Dời dừng theo đỉnh, không đặt chốt lời riêng. Lỗ có thể vượt dự kiến khi giá nhảy qua mức dừng.</p></details>'+
       '<div class="row exitButtons"><button class="primary" id="exitLock">Khóa và bắt đầu tại '+clock(at)+'</button>'+(v.count?'<button id="exitBack">Quay lại</button>':'')+'</div></section>'
     if(v.count)link('exitBack',()=>draw(v))
     link('exitLock',()=>request('lab_exit_lock',{run,count:v.count,plan:{seconds:+el('exitSeconds').value,
       stop:labUnits('exitStop',2),target:labUnits('exitTarget',2),window:labUnits('exitWindow',0),
       multiple:labUnits('exitMultiple',2),activate:labUnits('exitTrigger',2),gap:labUnits('exitGap',2)}},draw))
   }
   function report(){
     box.innerHTML='<section>'+exitHeader(r)+'</section><div class="row exitButtons"><b>Trễ khi vào</b>'+
       r.cases.map(c=>'<button id="exitDelay'+c.delay+'">'+c.delay+' giây</button>').join('')+'<i></i>'+
       (at<r.end?'<button id="exitEnd" class="primary">Tua tới đích '+clock(r.end)+'</button>':'<button id="exitStart">Về lúc phát</button>')+
       '</div><div id="exitCase"></div><p>Giả lập một lượt. Chưa đủ căn cứ chọn cách thắng.</p><div class="row exitButtons exitOptions"><label><input type="checkbox" id="exitEvery" checked> Cả bốn độ trễ</label><label><input type="checkbox" id="exitCapital"> Vốn và trần nhóm</label><label><input type="checkbox" id="exitMoves" checked> Lịch sử dời dừng</label><button id="exitPreview">Xem trước báo cáo</button></div><div id="exitExport"></div>'
     let currentCase
     const reset=()=>el('exitExport').replaceChildren()
     for(const id of ['exitEvery','exitCapital','exitMoves'])bind(id,reset,'onchange')
     function select(c){
       currentCase=c
       reset()
       for(const d of r.cases)el('exitDelay'+d.delay).classList.toggle('on',d===c)
       el('exitCase').innerHTML=exitCase(r,c)
     }
     for(const c of r.cases)link('exitDelay'+c.delay,()=>select(c))
     select(r.cases[0])
     link(at<r.end?'exitEnd':'exitStart',()=>reopen(at<r.end?r.end:r.start,run,v.study))
     link('exitPreview',()=>{
       const copy=JSON.parse(JSON.stringify({...r,cases:el('exitEvery').checked?r.cases:[currentCase]}))
       if(!el('exitCapital').checked){
         copy.config={currency:r.config.currency,fee:r.config.fee}
         delete copy.risk_cap
       }
       if(!el('exitMoves').checked)for(const c of copy.cases)for(const row of c.rows||[])delete row.changes
       const raw=JSON.stringify(copy,null,2)
       const html='<!doctype html><html lang="vi"><meta charset="utf-8"><title>TRACE · So cách thoát</title><style>body{font:15px/1.5 system-ui;margin:4%}td,th{padding:6px;text-align:left;border-bottom:1px solid #ccd}b{margin-right:12px}pre{white-space:pre-wrap}.gain{color:#075}.loss{color:#b23}.exitPair b{margin-left:8px}</style><h1>So cách thoát · Mô phỏng</h1>'+
          exitHeader(copy)+copy.cases.map(c=>'<h2>Trễ '+c.delay+' giây</h2>'+exitCase(r,c)).join('')+'<details><summary>Tham số và dữ liệu</summary><pre>'+safe(raw)+'</pre></details></html>'
       el('exitExport').innerHTML='<p>'+copy.cases.length+' mức trễ · Mốc đã biết '+clock(r.as_of)+'</p><pre>'+safe(raw)+'</pre><button id="exitJSON">Lưu JSON</button> <button id="exitHTML">Lưu HTML</button><p id="exitPath"></p>'
       for(const ext of ['html','json'])link('exit'+ext.toUpperCase(),async()=>{
         const output=await call('save',{ext,body:ext==='json'?raw:html})
         if(el('exitPath'))set('exitPath',output.path)
       })
     })
   }
 }
 return read(study)
}
