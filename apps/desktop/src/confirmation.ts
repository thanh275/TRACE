// The core decides membership and the next unused interval. Never send prices or a subset to score.
function reactionSummary(profile){
 const duration=x=>x==null?'—':fmt(x/1000,3)+' giây'
 return '<p>'+profile.shown+' lần hiện · '+profile.opened+' lần mở · '+profile.decisions+' quyết định · '+profile.unanswered+' chưa phản hồi</p>'+
  (profile.shown?'<p>Lượt gần nhất từ khi hiển thị · Mở '+duration(profile.last_open_ms)+' · Quyết định '+duration(profile.last_decision_ms)+'</p>':'')+
  (profile.decisions?'<p>Đề xuất khóa '+profile.suggested.join(', ')+' giây. Dùng mức gần nhất không nhanh hơn từng quyết định. Trên 10 giây, thêm mức chậm nhất làm tròn lên.</p>':'<p>Chưa có số đo quyết định. Chỉ báo cáo 1, 3, 5 và 10 giây.</p>')
}
function executionForm(prefix,p){
 return '<section class="executionForm"><b>Điều kiện thực hiện</b><div class="budgetForm">'+
  labInput(prefix+'MainRate','Nhánh chính tối thiểu (%)')+labInput(prefix+'RefRate','Nhánh chuẩn tối thiểu (%)')+'</div>'+
  '<small>Để trống ngưỡng hoặc chưa duyệt mức trễ thì chỉ báo cáo. Tính trên tất cả mốc có dữ liệu hợp lệ, kể cả đứng ngoài và bỏ lỡ.</small>'+
  (p?.decisions?'<p>'+labInput(prefix+'Min','Số quyết định tối thiểu')+'</p><label><input type="checkbox" id="'+prefix+'Use"> Tôi duyệt khóa '+p.suggested.join(', ')+' giây từ '+p.decisions+' quyết định mô phỏng. Cần đạt ở từng mức.</label>':'')+'</section>'
}
function executionArgs(prefix,profile){
 const read=key=>{
   if(!el(prefix+key).value.trim())return null
   const n=labUnits(prefix+key,2)
   if(n<1||n>10000)throw Error('Tỷ lệ thực hiện phải từ 0,01 đến 100%.')
   return n
 }
 const out:any={main_bp:read('MainRate'),standard_bp:read('RefRate')}
 if(el(prefix+'Use')?.checked){
   const minimum=labUnits(prefix+'Min',0)
   if(!minimum||minimum>profile.decisions)throw Error('Chưa đủ số quyết định theo yêu cầu.')
   out.response={action:'lock_observed',minimum,profile}
 }
 return out
}
function executionSummary(rule){
 if(!rule)return '<p>Hồ sơ cũ · chưa khóa điều kiện thực hiện.</p>'
 const bp=x=>x==null?'chưa đặt':fmt(x/100,2)+'%'
 return '<p>Ngưỡng thực hiện · Chính '+bp(rule.main_bp)+' · Chuẩn '+bp(rule.standard_bp)+
  (rule.measured?' · Đã khóa '+rule.required.join(', ')+' giây từ '+rule.profile.decisions+' quyết định.':' · Chỉ báo cáo, chưa khóa mức phản ứng.')+'</p>'
}
function executionTable(cases,assessments){
 if(!cases[0]?.opportunities)return ''
 const ratio=(a,b)=>b?a+'/'+b+' · '+fmt(100*a/b,2)+'%':'—'
 const states={unmeasured:'Chỉ báo cáo · chưa khóa phản ứng',missing_floor:'Chỉ báo cáo · thiếu ngưỡng',quarantined:'Cách ly · cần tập mới',blocked:'Chưa đạt mọi điều kiện',simulation_passed:'Đạt bài thử mô phỏng'}
 const reasons={missing:'thiếu kết quả',duplicate:'trùng',final:'chưa qua tập cuối',quarantined:'cách ly',execution:'tỷ lệ thực hiện',shadow:'chưa qua chạy song song',shadow_execution:'tỷ lệ chạy song song'}
 const rows=[]
 for(const c of cases){
   for(const [phase,v] of [['Cuối',c],['Song song',c.shadow]] as any[]){
     if(!v?.opportunities)continue
     const {valid,main,standard}=v.opportunities
     for(const [name,k,a] of [['Chính','main',main],['Chuẩn','standard',standard]] as any[]){
       const rate=v.rates?.[k]
       rows.push(researchRow(phase,c.delay_s+' giây',c.stress?'Cao':'Thường',name,ratio(valid,v.scheduled),ratio(a.executed,valid),ratio(a.executed,a.intent),valid-a.intent,a.intent-a.executed,rate==null?'—':rate?'Đạt':'Thiếu'))
     }
   }
 }
 return '<h3>Điều kiện xét ứng viên · mô phỏng</h3>'+
   ((assessments||[]).find(x=>x.candidate===cases[0].candidate)?.both_passed===true?'<p>Đạt cả hai kịch bản trên mẫu. Chưa duyệt hiển thị.</p>':'')+
   (assessments||[]).filter(x=>x.candidate===cases[0].candidate).map(x=>'<p>'+(x.stress?'Chi phí cao':'Chi phí thường')+' · '+states[x.state]+
     (x.blocked.length?' · '+x.blocked.map(b=>b.delay_s+' giây ('+reasons[b.reason]+')').join(', '):'')+'</p>').join('')+
   '<p>Độ phủ tính theo lịch. Thực hiện tính trên mọi mốc hợp lệ. Khớp tính trên số lần muốn giao dịch. Ròng chỉ tính trên mốc chung.</p>'+
   benchTable(['Tập','Trễ','Phí','Bên','Độ phủ','Thực hiện','Khớp','Đứng ngoài','Bỏ lỡ','Ngưỡng'],rows)
}
function cfRoster(list){
 return benchTable(['Cấu hình','Phiên · lượt','Chuẩn','Cá nhân'],list.map((c,i)=>
   researchRow(i+1,safe(c.scope)+' · '+c.run,benchTime(c.standard_s),benchTime(c.personal_s))))
}
function cfSummary(r){
 const p=r.policy,d=r.dataset
 return '<h3>Nhóm '+r.index+' · '+safe(d.id)+' · Phiên '+d.first+'–'+d.last+'</h3>'+
  '<p>'+ (p.manual?'Diễn tập thủ công':'Mô phỏng tự động')+' · Sai số cả nhóm '+fmt(p.alpha_bp/100,2)+'% · '+
  (p.margin_milli_r==null?'Chưa đặt mức cải thiện. Chỉ báo cáo.':'Cải thiện phải vượt '+fmt(p.margin_milli_r/1000,3)+' R mỗi mốc chung.')+(p.cost_policy?' Chi phí thường cần vượt mức cải thiện. Chi phí cao chỉ yêu cầu bằng chứng ròng dương, Δ báo riêng. Cả hai phải đạt ở mọi mức trễ bắt buộc.':'')+'</p>'+executionSummary(p.execution)
}
function cfCases(cases){
 const labels={report_only:'Chỉ báo cáo',no_pairs:'Thiếu cặp',nonpositive:'Ròng chưa dương',below_margin:'Chưa vượt mức',
  insufficient:'Thiếu khối',unconfirmed:'Chưa xác nhận',sample_criteria_met:'Đạt tiêu chí mẫu'}
 return benchTable(['Trễ','Chi phí','Mốc chung','Ròng R','Δ R','Holm ròng','Holm Δ','Kết quả mẫu'],cases.map(c=>
  researchRow(c.delay_s+' giây',c.stress?'Cao':'Thường',c.count+'/'+c.scheduled,
   benchAverage(c,'main_cents',1000),c.count?fmt((c.main_cents-c.standard_cents)/c.count/1000,4):'—',
   stabilityNumber(c.net.holm),stabilityNumber(c.gain.holm),labels[c.status])))
}
function cfFollowup(cases,sample){
 if(!sample)return ''
 const passed=cases.filter(c=>c.shadow)
 if(!passed.length)return '<p>Cấu hình này chưa qua tập cuối.</p>'
 const labels={quarantined:'Cách ly · phải dùng tập mới',inconclusive:'Chưa đủ bằng chứng',sample_passed:'Đạt trên mẫu mới'}
 return '<h3>Chạy song song · 24 phiên mô phỏng riêng</h3><p>'+safe(sample.id)+' · Giữ nguyên ngưỡng và hiệu chỉnh toàn nhóm. Chỉ hiển thị các trường hợp qua tập cuối. Không có mô hình thật đang dùng.</p>'+
 benchTable(['Trễ','Chi phí','Mốc','Ròng R','Δ R','Holm ròng','Holm Δ','Kết quả'],passed.map(({delay_s,stress,shadow:q})=>
 researchRow(delay_s+' giây',stress?'Cao':'Thường',q.count,benchAverage(q,'main_cents',1000),
 q.count?fmt((q.main_cents-q.standard_cents)/q.count/1000,4):'—',stabilityNumber(q.net_holm),stabilityNumber(q.gain_holm),labels[q.status])))
}
function cfResults(r){
 const s=r.result
 return '<p id="cfSize">Tính được '+s.computed+' / '+s.size+' phép kiểm định trong nhóm. '+
  (r.dataset.sessions<12?'Chưa đủ 6 khối có dấu. ':'')+'Không phát tín hiệu hay chọn khung.</p>'+
  '<p>Ròng là kết quả nhánh chính sau chi phí. Δ là chênh lệch với chuẩn. Cả hai tính theo R mỗi mốc chung. Hai cột Holm là giá trị p đã hiệu chỉnh toàn nhóm. Dấu — nghĩa là thiếu dữ liệu hoặc chưa đặt ngưỡng.</p>'+
  '<label>Xem cấu hình <select id="cfCandidate">'+r.candidates.map((a,i)=>'<option value="'+(i+1)+'">'+(i+1)+' · '+safe(a.scope)+' · Lượt '+a.run+'</option>').join('')+
  '</select></label><div id="cfCases"></div><div class="row"><label><input type="checkbox" id="cfDays"> Kèm từng phiên</label>'+
  '<button id="cfPreview">Xem trước báo cáo cấu hình</button></div><div id="cfExport"></div>'
}
function cfReport(r){
 const select=el('cfCandidate'), days=el('cfDays'), out=el('cfExport')
 const selected=()=>r.result.cases.filter(c=>c.candidate===+select.value)
 select.onchange=days.onchange=()=>{
   el('cfCases').innerHTML=cfCases(selected())+executionTable(selected(),r.result.assessments)+cfFollowup(selected(),r.result.shadow_sample)
   out.innerHTML=''
 }
 select.onchange()
 bind('cfPreview',()=>{
   const cases=selected().map(({series,...c})=>days.checked?{...c,series}:c)
   const {result,candidates,...info}=r
   const data={...info,candidate:+select.value,config:candidates[+select.value-1],group_count:candidates.length,
     result:{...result,cases,assessments:result.assessments?.filter(x=>x.candidate===+select.value)},include_sessions:days.checked}
   const body=JSON.stringify(data,null,2)
   const html='<!doctype html><html lang="vi"><meta charset="utf-8"><title>TRACE · M4</title><style>body{font:15px system-ui;margin:4%}td,th{padding:6px;border-bottom:1px solid #ccc}pre{white-space:pre-wrap}</style>'+
    '<h1>Xác nhận theo nhóm · Mô phỏng</h1>'+cfSummary(r)+'<p>Cấu hình '+data.candidate+' / '+data.group_count+' · Chuẩn '+benchTime(data.config.standard_s)+' · Cá nhân '+benchTime(data.config.personal_s)+
    ' · Holm trên '+result.size+' phép kiểm định. Ròng và chênh lệch so với chuẩn theo R mỗi mốc chung. Không dùng làm tín hiệu.</p>'+
    cfCases(cases)+executionTable(cases,data.result.assessments)+cfFollowup(cases,result.shadow_sample)+'<details><summary>Số liệu</summary><pre>'+safe(body)+'</pre></details></html>'
   out.innerHTML='<pre>'+safe(body)+'</pre><button id="cfJSON">Lưu JSON</button> <button id="cfHTML">Lưu HTML</button><p id="cfDest"></p>'
   for(const ext of ['json','html'])bind('cf'+ext.toUpperCase(),async()=>{
     const dest=el('cfDest')
     try{dest.textContent='Đã lưu tại '+(await call('save',{ext,body:ext==='json'?body:html})).path}
     catch(e){dest.textContent=String(e)}
   })
   out.scrollIntoView({block:'nearest'})
 })
}
async function confirmationPanel(pane,id,gen,current,back){
 let busy=false
 async function request(op,params={}){
   if(busy||!current())return
   pane.inert=true
   busy=true
   try{
     const v=await call(op,{id,...params})
     if(current()&&v.gen===gen&&v.id===id)draw(v)
   }catch(e){
     if(current()){
       pane.innerHTML='<p>'+safe(e)+'</p><button id="cfRefresh">Tải lại nhóm</button> <button id="cfBack">Về So khung</button>'
       bind('cfRefresh',()=>request('confirm_read'))
       bind('cfBack',back)
     }
   }finally{busy=false;pane.inert=false}
 }
 function draw({record:r,latest,preview,profile}){
   const waiting=preview.candidates,d=preview.dataset,locked=r?.state==='locked',newest=!r||r.index===latest
   const messages={cancelled:'Đã hủy. Tập này được bỏ qua vĩnh viễn trong hồ sơ.',consumed:'Đã dùng tập. Gián đoạn trước khi lưu kết quả, không chấm lại.',
    locked:'Đã khóa danh sách và điều kiện. Chưa mở tập.',complete:'Đã mở một lần. Chỉ xem lại kết quả đã lưu.'}
   pane.innerHTML='<div class="row"><button id="cfBack">← So khung</button><b>Xác nhận theo nhóm · Mô phỏng</b></div>'+
    '<p>Chỉ dùng mẫu M4 ngoại tuyến. Không mở dữ liệu thật. Mỗi nhóm dùng một tập riêng cho cùng cặp, nguồn và mục tiêu.</p>'+
    '<details id="cfExercise"><summary>Đo phản ứng · thông báo mô phỏng</summary>'+reactionSummary(profile)+
     '<p>Thời gian thực trên máy. Đo riêng thao tác mở và xác nhận. Không giao dịch, không gửi dữ liệu. Đóng mà chưa chọn được ghi là chưa phản hồi.</p><button id="cfObserve">Hiện thông báo để đo</button></details>'+
    (r?'<div class="row"><button id="cfPrev" '+(r.index===1?'disabled':'')+'>← Nhóm trước</button><span>'+r.index+' / '+latest+'</span><button id="cfNext" '+(newest?'disabled':'')+'>Nhóm sau →</button></div>'+
      cfSummary(r)+'<b id="cfState">'+messages[r.state]+'</b><details><summary>'+r.candidates.length+' cấu hình đã khóa</summary>'+cfRoster(r.candidates)+'</details>'+
      (r.result?cfResults(r):''):'')+
    (locked?'<p>Mở hoặc hủy đều không thể hoàn tác. '+waiting.length+' lượt mới sẽ dùng tập khác.</p>'+
     (r.policy.manual?'<label><input type="checkbox" id="cfAck"> Tôi xác nhận mở một lần tập mô phỏng '+safe(r.dataset.id)+' theo điều kiện trên.</label>':'')+
     '<div class="row"><button id="cfOpenOnce" class="primary" '+(r.policy.manual?'disabled':'')+'>Mở một lần và chấm</button><button id="cfCancel">Hủy nhóm và bỏ tập</button></div>':
     newest?'<h3>Nhóm tiếp theo · '+safe(d.id)+'</h3>'+(waiting.length?
     '<p>Phiên '+d.first+'–'+d.last+' · '+waiting.length+' lượt chưa gán. Khóa tất cả trước khi mở. Mỗi lượt có 16 phép kiểm định, thêm 4 nếu duyệt mức trễ trên 10 giây.</p>'+cfRoster(waiting)+
     '<div class="benchConfig"><section><label>Cách mở <select id="cfMode"><option value="sample">Tự động · 5% minh họa</option><option value="rehearsal">Diễn tập · mở thủ công</option></select></label><div id="cfAlphaBox" hidden>'+labInput('cfAlpha','Sai số cả nhóm (%)')+'</div></section><section>'+
     labInput('cfMargin','Mức cải thiện tối thiểu (R)')+'<p>Để trống để chỉ xem báo cáo. Bước 0,001 R.</p></section></div>'+
     executionForm('cf',profile)+
     '<p>Yêu cầu ròng dương và cải thiện vượt mức đã đặt. Kiểm định dấu hai phía theo khối 2 phiên, cần ít nhất 6 khối có dấu cho mỗi điều kiện. Hiệu chỉnh Holm trên cả nhóm.</p>'+
     '<button class="primary" id="cfLock">Khóa và mở tập mô phỏng</button><p id="cfError" role="status"></p>':
     '<p>Chưa có lượt mới. Về So khung và chọn “Khóa và chạy mô phỏng” để thêm cấu hình.</p>'):'')
   bind('cfBack',back)
   bind('cfObserve',async()=>{
     if(!current())return
     const at=state.frame.at
     const alive=()=>current()&&state.frame.at===at&&el('reactionBody')===body
     pane.innerHTML='<section id="reactionBody"><h3>Thông báo mô phỏng · '+safe(profile.symbol)+'</h3><p>Đang có một cơ hội giả định cần xem xét.</p><button id="responseOpen" disabled>Mở thông báo</button></section>'
     const body=el('reactionBody')
     pane.scrollIntoView({block:'start'})
     const refresh=async()=>{await request('confirm_read');if(current()&&el('cfExercise'))el('cfExercise').open=true}
     const fail=e=>{
       if(current()&&el('reactionBody')===body){
         body.innerHTML='<p>'+safe(e)+'</p><button id="responseReturn">Xem lại</button>'
         bind('responseReturn',refresh)
       }
     }
     try{
       // A hidden or occluded WebView may suspend animation frames indefinitely.
       // Never start the reaction clock without a visible render.
       await new Promise<void>((resolve,reject)=>{
         const timer=setTimeout(()=>reject(Error('Chưa hiển thị được thông báo. Đưa cửa sổ TRACE ra trước rồi thử lại.')),5000)
         requestAnimationFrame(()=>requestAnimationFrame(()=>{clearTimeout(timer);resolve()}))
       })
       if(!alive()||document.hidden)return fail('Không thể đo khi thông báo bị ẩn.')
       const start=await call('response_show',{id,at,consent:'SIM_RESPONSE',shown:profile.shown})
       if(!alive())return
       const ctx={id,at,token:start.token}
       const skip='<button id="responseSkip">Kết thúc không phản hồi</button>'
       const finish=async(action=null)=>{
         if(!alive()||body.inert)return
         body.inert=true
         try{await call(action?'response_decide':'response_skip',{...ctx,action});if(alive())await refresh()}
         catch(e){body.inert=false;fail(e)}
       }
       body.insertAdjacentHTML('beforeend',skip)
       bind('responseSkip',()=>finish())
       el('responseOpen').disabled=false
       bind('responseOpen',async()=>{
         if(!alive()||body.inert)return
         body.inert=true
         try{
           await call('response_open',ctx)
           if(!alive())return
           const v=state.frame.volume
           body.innerHTML='<h3>'+safe(profile.symbol)+' · Mẫu tại '+labelTime(at)+'</h3><p>'+
             (v?'Mua chủ động '+fmt(v.buy,4)+' BTC · Bán chủ động '+fmt(v.sell,4)+' BTC.':'Chỉ có báo giá, thiếu khối lượng khớp.')+
             '</p><p>Chọn quyết định giả định. Thao tác này chỉ ghi thời gian.</p><div class="row"><button id="responseEnter">Tham gia mô phỏng</button><button id="responseStay">Đứng ngoài</button>'+skip+'</div>'
           bind('responseEnter',()=>finish('participate'))
           bind('responseStay',()=>finish('abstain'))
           bind('responseSkip',()=>finish())
         }catch(e){fail(e)}
         finally{body.inert=false}
       })
     }catch(e){fail(e)}
   })
   if(r){
     bind('cfPrev',()=>request('confirm_read',{index:r.index-1}))
     bind('cfNext',()=>request('confirm_read',{index:r.index+1}))
     if(r.result)cfReport(r)
   }
   if(locked){
     const token={index:r.index,dataset:r.dataset.id}
     if(r.policy.manual)el('cfAck').onchange=()=>el('cfOpenOnce').disabled=!el('cfAck').checked
     bind('cfOpenOnce',()=>{
       if(r.policy.manual&&!el('cfAck').checked)return
       return request('confirm_open',{...token,ack:{action:'open_once',dataset:r.dataset.id,policy:r.policy}})
     })
     bind('cfCancel',()=>request('confirm_cancel',token))
   }else if(newest&&waiting.length){
     const mode=el('cfMode')
     mode.onchange=()=>{
       el('cfAlphaBox').hidden=mode.value==='sample'
       set('cfLock',mode.value==='sample'?'Khóa và mở tập mô phỏng':'Khóa nhóm, chưa mở tập')
       set('cfError','')
     }
     bind('cfLock',()=>{
       try{
         const alpha=mode.value==='sample'?null:labUnits('cfAlpha',2)
         const margin=el('cfMargin').value.trim()?labUnits('cfMargin',3):null
         if(alpha!==null&&(alpha<1||alpha>=10000))throw Error('Nhập sai số từ 0,01 đến 99,99%.')
         if(margin!==null&&(margin<1||margin>1000000000))throw Error('Mức cải thiện phải từ 0,001 đến 1.000.000 R.')
         return request('confirm_lock',{...executionArgs('cf',profile),mode:mode.value,preview,alpha_bp:alpha,margin_milli_r:margin})
       }catch(e){set('cfError',String(e))}
     })
   }
   pane.scrollIntoView({block:'start'})
 }
 await request('confirm_read')
}
