// Standalone synthetic experiment. Changing the preview never writes user preferences.
const benchTime=(s:number)=>s?labelHorizons(s):'Chưa đặt'
const benchMessage=(ds:number[])=>'Vượt chuẩn, chưa vượt khung cá nhân ở mức trễ '+ds.join(' và ')+' giây.'
function updateBenchBadge(b){
 const box=el('benchBadge')
 box.hidden=!b?.partial?.length
 box.textContent=box.hidden?'':'Mô phỏng · Lượt '+b.run+' · '+benchMessage(b.partial)+' Chưa xác nhận lợi thế.'
}
function benchAverage(j,k,risk){
 return j.count?fmt(j[k]/j.count/risk,4):'—'
}
function benchTable(head,rows){
 return '<div class="labelScroll"><table><thead><tr>'+head.map(t=>'<th>'+t+'</th>').join('')+'</tr></thead><tbody>'+rows.join('')+'</tbody></table></div>'
}
function benchResults(r){
 const fields=['standard','personal','main','control']
 const lines=r.cases.map(d=>'<tr><td>'+d.delay_s+' giây</td><td>'+d.joint.count+' / '+d.rows.length+'</td>'+
    fields.map(k=>'<td class="'+(k==='main'?'mainResult':'')+'">'+benchAverage(d.joint,k,r.risk_cents)+'</td>').join('')+
    '<td>'+d.expired+'</td></tr>')
 const pairLines=r.cases.map(d=>'<tr><td>'+d.delay_s+' giây</td>'+['standard','personal','control'].map(k=>{
   const j=d['vs_'+k]
   return '<td>'+(j.count?fmt((j.main-j[k])/j.count/r.risk_cents,4)+' ('+j.count+')':'—')+'</td>'
 }).join('')+'</tr>')
 return '<h3>Lượt '+r.run+' · '+r.symbol+' · Chuẩn '+benchTime(r.standard_s)+' · Cá nhân '+benchTime(r.personal_s)+'</h3>'+
  '<p>R ròng trung bình trên cùng các mốc có đủ bốn kết quả. Cột hết hạn đếm riêng nhánh chính trên toàn lịch.</p>'+
  benchTable(['Sau hiển thị','Đủ mốc','Chuẩn','Cá nhân','AI chính','Đối chứng','Hết hạn'],lines)+
  (r.partial_delays_s.length?'<p class="sampleStrip">'+benchMessage(r.partial_delays_s)+' Đây là số liệu mẫu, chưa xác nhận lợi thế.</p>':'')+
  (!r.personal_s?'<p>Chưa đặt khung cá nhân khi khóa lượt. Xem phần so từng cặp để đối chiếu với chuẩn.</p>':'')+
  '<details><summary>So từng cặp · Chênh lệch R và số mốc</summary>'+
  '<p>Nhánh chính trừ từng phương án trên các mốc mà cả hai đều chấm được. Số trong ngoặc là số mốc chung của cặp đó.</p>'+
  benchTable(['Độ trễ','So với chuẩn','So với cá nhân','So với đối chứng'],pairLines)+'</details>'
}
function benchTimeline(r,d){
 const reason={expired:'Hết hạn',outside:'Ngoài mẫu',missing:'Thiếu dữ liệu',unset:'Chưa đặt',idle:'Đứng ngoài · 0'}
 const cell=s=>s.state==='scored'?fmt(s.net_cents/r.risk_cents,3):reason[s.state]
 return '<p>Phát → phản ứng tính từ đầu mẫu. Nhánh chính có '+d.scored+' mốc đã chấm, '+d.expired+' hết hạn, '+d.missing+' thiếu dữ liệu, '+d.outside+' ngoài mẫu, '+d.unset+' chưa đặt khung.</p>'+
 benchTable(['Phát → phản ứng','Đề xuất mẫu','Chuẩn','Cá nhân','AI chính','Đối chứng'],d.rows.map(z=>
   '<tr><td>'+clock(z.issue_ms)+' → '+clock(z.reaction_ms)+'</td><td>'+
   (z.suggestion_s?benchTime(z.suggestion_s):z.decision==='silent'?'Im lặng':'Thiếu dữ liệu')+'</td>'+
   ['standard','personal','main','control'].map(k=>'<td>'+cell(z[k])+'</td>').join('')+'</tr>'))
}
const benchNote='Mẫu 2 giờ sinh riêng, độc lập với biểu đồ. AI tắt. Có 12 cơ hội mua giả lập, mỗi cơ hội tính riêng. Vào Ask khi phản ứng, thoát Bid tại đích cố định tính từ lúc phát. Chênh lệch giá 0,04 và phí 0,01 mỗi chiều, 1R quy ước bằng 10 đơn vị tiền định giá. Chưa mô phỏng trượt giá. Hiển thị sau 0,25 giây, sau đó thử riêng bốn độ trễ. Đến hoặc qua đích thì hết hạn. Khi im lặng hợp lệ, AI chính giữ khung cá nhân, đối chứng đứng ngoài. Thiếu dữ liệu không tính là hòa. Không dùng để đánh giá mô hình thật.'
async function benchLab(initial?:number){
 const gen=state.gen,id=state.meta.id
 modal('So khung · M4','<div id="benchLab">Đang mở…</div>')
 const pane=el('benchLab')
 let info=null,busy=false,draftStandard=null
 const current=()=>pane===el('benchLab')&&el('panel').open&&state.gen===gen
 async function request(op,params={}){
   if(busy||!current())return
   busy=true
   pane.inert=true
   try{
     const v=await call(op,{id,revision:info?.prefs.revision,latest:info?.latest,...params})
     if(!current()||v.gen!==gen||v.id!==id)return
     info=v
     if(v.report?.run===v.latest)updateBenchBadge({run:v.latest,partial:v.report.partial_delays_s})
     draw()
   }catch(e){if(current())pane.innerHTML='<p>'+safe(e)+'</p><button id="reloadBench">Tải lại</button>'}
   finally{pane.inert=false;busy=false;if(current()&&el('reloadBench'))bind('reloadBench',()=>request('bench_read'))}
 }
 function draw(){
   const {prefs:p,horizons,report:r,latest,can_run}=info
   const options=horizons.map(h=>'<option value="'+h+'">'+benchTime(h)+'</option>').join('')
   pane.innerHTML='<div class="kicker">'+safe(info.symbol)+' · MÔ PHỎNG NGOẠI TUYẾN · AI TẮT</div>'+
    '<div class="benchConfig"><section><b>Chuẩn lượt mới · '+benchTime(p.standard_s)+'</b>'+
    '<div class="row"><select aria-label="Khung chuẩn lượt mới" id="benchStandard">'+options+'</select><button id="benchSave">Lưu chuẩn</button></div></section>'+
    '<section><b>Khung của tôi · '+benchTime(p.personal_s)+'</b><div class="row"><select aria-label="Xem thử thời hạn" id="benchPersonal">'+options+'</select>'+
    '<button id="benchChoose">Đặt làm khung của tôi</button>'+(p.personal_s?'<button id="benchClear">Bỏ chọn</button>':'')+'</div></section></div>'+
    '<div class="row"><button class="primary" id="benchRun" '+(can_run?'':'disabled')+'>Khóa và chạy mô phỏng</button><button id="cfOpen" '+(can_run?'':'disabled')+'>Xác nhận theo nhóm</button>'+
    '<span id="benchHint"></span><i></i>'+(r?'<button id="benchPrev" '+(r.run<=1?'disabled':'')+'>‹ Trước</button><b>'+r.run+' / '+latest+'</b><button id="benchNext" '+(r.run>=latest?'disabled':'')+'>Sau ›</button>':'')+'</div>'+
    '<p>Chỉ dùng thiết lập đã lưu. Mỗi lượt giữ nguyên cấu hình đã khóa. Mẫu độc lập với biểu đồ. Không gửi thông báo.</p>'+
    (!can_run?'<p class="sampleStrip">Thiếu kênh Bid/Ask. TRACE giữ nguyên các kênh đang bật.</p>':'')+
    (r?'<div class="row pathTabs"><button id="valTab" class="on">Kiểm định nhiều phiên</button><button id="singleTab">Mẫu 2 giờ</button><i></i><small>Lượt '+r.run+' · Chuẩn '+benchTime(r.standard_s)+' · Cá nhân '+benchTime(r.personal_s)+'</small></div><div id="valPane">'+validationPanel(r)+'</div><div id="singlePane" hidden>'+benchResults(r)+'<details><summary>Nhật ký 12 mốc · Tách im lặng và hết hạn</summary><select id="benchDelay" aria-label="Trễ phản ứng">'+
     r.cases.map((d,i)=>'<option value="'+i+'">'+d.delay_s+' giây</option>').join('')+'</select><div id="benchTimeline"></div></details></div>':'')+
    '<details><summary>Giả định và cách chấm</summary><p>'+benchNote+'</p></details>'+
    (r?'<button id="benchPreview">Xem trước và lưu lượt này</button><div id="benchExport"></div>':'')
   const personal=el('benchPersonal'),standard=el('benchStandard')
   standard.value=String(draftStandard??p.standard_s)
   personal.value=String(initial||p.personal_s||300)
   function hint(){
     draftStandard=+standard.value===p.standard_s?null:+standard.value
     initial=+personal.value
     const dirty=draftStandard!==null
     el('benchRun').disabled=!can_run||dirty
     el('benchSave').disabled=!dirty
     set('benchHint',dirty?'Lưu chuẩn trước khi chạy.':+personal.value!==p.personal_s?'Đang xem thử · Chưa lưu thay đổi cá nhân':'')
   }
   hint()
   standard.onchange=personal.onchange=hint
   function save(field,seconds){
       initial=field==='personal_s'?seconds:+personal.value
       if(field==='standard_s')draftStandard=null
       return request('bench_set',{field,seconds})
   }
   bind('benchSave',()=>save('standard_s',+standard.value))
   bind('benchChoose',()=>save('personal_s',+personal.value))
   if(p.personal_s)bind('benchClear',()=>save('personal_s',null))
   bind('benchRun',()=>request('bench_run'))
   bind('cfOpen',()=>confirmationPanel(pane,id,gen,current,()=>request('bench_read')))
   if(!r)return
   function paneMode(multi){
     el('valPane').hidden=!multi
     el('singlePane').hidden=multi
     el('valTab').classList.toggle('on',multi)
     el('singleTab').classList.toggle('on',!multi)
   }
   wireValidation(r)
   paneMode(!!r.validation)
   bind('valTab',()=>paneMode(true))
   bind('singleTab',()=>paneMode(false))
   bind('benchPrev',()=>request('bench_read',{run:r.run-1}))
   bind('benchNext',()=>request('bench_read',{run:r.run+1}))
   const delay=el('benchDelay')
   delay.onchange=()=>el('benchTimeline').innerHTML=benchTimeline(r,r.cases[+delay.value])
   delay.onchange()
   bind('benchPreview',()=>{
     const body=JSON.stringify(r,null,2)
     const html='<!doctype html><html lang="vi"><meta charset="utf-8"><title>TRACE M4</title><style>body{font:15px system-ui;margin:4%}td,th{padding:5px;border-bottom:1px solid #ccc;text-align:right}pre{white-space:pre-wrap}</style><h1>So khung · Mô phỏng</h1><p>'+benchNote+'</p>'+validationExport(r)+benchResults(r)+
     r.cases.map(d=>'<h2>'+d.delay_s+' giây</h2>'+benchTimeline(r,d)).join('')+'<details><summary>Kiểm tra số liệu</summary><pre>'+safe(body)+'</pre></details></html>'
     el('benchExport').innerHTML='<pre>'+safe(body)+'</pre><button id="benchJSON">Lưu JSON</button> <button id="benchHTML">Lưu HTML</button><p id="benchPath"></p>'
     for(const ext of ['json','html'])bind('bench'+ext.toUpperCase(),async()=>{
       const dest=el('benchPath')
       const v=await call('save',{ext,body:ext==='json'?body:html})
       dest.textContent='Đã lưu tại '+v.path
     })
     el('benchExport').scrollIntoView({block:'nearest'})
   })
 }
 await request('bench_read')
}
bind('benchOpen',()=>benchLab())
