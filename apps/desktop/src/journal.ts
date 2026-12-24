// Read-only study evidence. Local calendar filters convert to half-open UTC seconds.
namespace Journal {
 type Tab=Sim.Tab
 const date=(n:number)=>n?new Date(n*1000).toLocaleString('vi-VN'):'—'
 const num=(n:number)=>Number.isFinite(n)?n.toLocaleString('vi-VN',{maximumSignificantDigits:9}):'—'
 const gain=(n:number)=>'<b class="'+(n>0?'profit':n<0?'loss':'')+'">'+(n>0?'+':'')+num(n)+'</b>'
 const side=(d:number)=>d>0?'Mua thử':'Bán khống thử'
 const source=(o:string)=>({current:'Nến vừa đóng',csv:'CSV',history:'Tải lịch sử'}[o]||'Chưa phân loại')
 const account=(t:Tab)=>t.symbol+' · TK '+String(t.account||1).padStart(2,'0')
 const levels=d=>'Giá '+num(d.price)+' · SL '+num(d.stop)+' · TP '+num(d.target)+' · Lượng '+num(d.qty)+' · RR 1 / '+num(d.rr)
 const plan=d=>'<p>'+levels(d)+'</p><p>'+safe(ReviewAI.modes[d.mode]||'Chưa ghi chế độ')+' · '+safe((d.weights||[]).map((x,i)=>x?['Xu hướng','Động lượng','Vị trí giá','Dòng khớp'][i]+' × '+x:'').filter(Boolean).join(' · '))+'</p>'
 function trade(o){
   const p=o.trade
   const risk=PerformanceView.risk(p)
   const leg=(k,title)=>{
     const e=p[k],cost=PerformanceView.costs(p,k)
     return '<section><b>'+title+'</b>'+row('Kết quả',gain(o[k])+' · '+num(o[k]/risk)+' R')+row('Đóng · '+safe(e.reason),num(e.price))+row('Chi phí hai chiều',num(cost))+(e.units?row('Funding / swap · '+e.units+' kỳ',gain(e.carry)):'')+(e.maintenance?row('Duy trì tại giá bất lợi',num(e.maintenance)):'')+(e.warned?'<small>Đã cảnh báo ký quỹ</small>':'')+row('SL cuối',num(e.stop))+'<small>'+date(e.when)+'</small></section>'
   }
   return '<details class="jrCard"><summary>'+date(o.at)+' · '+side(p.side)+' · '+source(p.plan?.origin)+'<span>'+gain(o.fixed)+' / '+gain(o.managed)+'</span></summary>'+
    '<p>Vào lúc '+date(p.issued)+' · Giá mở '+num(p.entry)+' · Lượng '+num(p.qty)+'<br>SL gốc '+num(p.initial)+' · TP '+num(p.target)+' · Rủi ro dự kiến '+num(risk)+'</p>'+
    '<div class="jrPair">'+leg('fixed','Giữ SL / TP')+leg('managed','Chủ động')+'</div>'+
    (p.plan?'<h4>Gợi ý ban đầu · '+date(p.plan.time)+'</h4>'+plan(p.plan):'<p>Bản ghi cũ chưa đính kèm gợi ý.</p>')+'</details>'
 }
 function signal(d){
   return '<details class="jrCard"><summary>'+date(d.time)+' · '+side(d.side)+' · '+source(d.origin)+'<span>'+num(d.price)+'</span></summary>'+plan(d)+'<p>Hiệu lực ban đầu đến '+date(d.valid_until)+'. Có tín hiệu chưa chắc đã vào lệnh.</p></details>'
 }
 function boundary(id:string,after:boolean){
   const day=el(id).value
   if(!day)return after?253402300800:0
   const d=new Date(day+'T00:00:00')
   if(after)d.setDate(d.getDate()+1)
   return d.getTime()/1000
 }
 function summary(f,t){
   const book=(i,title,net)=>{
     const counts=f.outcomes?.[i],n=counts?.reduce((x,y)=>x+y,0)||0
     return '<section><b>'+title+'</b>'+row('Lãi/lỗ · '+t.currency,gain(net))+row('Trên vốn đầu',num(net*10000/t.capital)+'%')+row('Sụt giảm lớn nhất',num(f.drawdowns?.[i]))+
         row('Thắng / thua / hòa',n?counts.join(' / '):'—')+(n!==f.closed?'<small>Phân loại được '+n+' / '+f.closed+' lệnh.</small>':'')+'</section>'
   }
   return '<h3>Cả kỳ · '+Sim.label(f.frame)+' · '+f.closed+' lệnh đã đóng</h3><div class="jrPair">'+book(0,'Giữ SL / TP',f.fixed)+book(1,'Chủ động',f.managed)+'</div>'+
     '<p>'+(!t.paper?'Mô phỏng đang tắt. ':f.blocked?'Sổ bị cô lập. '+safe(f.holdReason||'Chưa thể xác định kết quả.')+' ':f.position?'Còn vị thế chưa chốt cả hai sổ. ':f.pending?'Đang chờ giá mở tiếp theo. ':'')+
     (f.skipped||0)+' lần bỏ qua · '+f.gaps+' khoảng thiếu nến · '+MarketForm.costLabel(t)+'.</p>'
 }
 export async function show(t:Tab){
   const data=await call('study_read',{key:t.key})
   const frames=data.frames||[{frame:t.frame,closed:0,fixed:0,managed:0,gaps:0,drawdowns:[0,0]}]
   modal('Nhật ký mô phỏng · '+account(t),'<div id="jr"><div class="jrBar"><label>Khung<select id="jrFrame">'+frames.map(f=>'<option value="'+f.frame+'">'+Sim.label(f.frame)+(t.frame===f.frame?' · chính':'')+'</option>').join('')+'</select></label>'+
    '<label>Hiển thị<select id="jrKind"><option value="trade">Lệnh đã đóng</option><option value="signal" '+(!t.paper?'selected':'')+'>Gợi ý ban đầu</option><option value="rr">Đối chứng RR</option></select></label>'+
    '<label>Nguồn gợi ý<select id="jrOrigin"><option value="all">Tất cả</option><option value="current">Nến vừa đóng</option><option value="history">Tải lịch sử</option><option value="csv">CSV</option><option value="unknown">Chưa phân loại</option></select></label></div>'+
    '<div id="jrSummary"></div><div class="jrBar"><label>Từ ngày<input id="jrStart" type="date"></label><label>Đến ngày<input id="jrEnd" type="date"></label>'+
    '<button id="jrClear">Bỏ lọc</button><button id="jrAnalyze">Phân tích kết quả</button><button id="jrRR">So RR</button><i></i><button class="primary" id="jrSave">Xuất kết quả JSON</button></div>'+
    RR.controls+'<div id="jrPerformance" aria-live="polite"></div><p id="jrNote"></p><div class="row"><button id="jrNew">Mới hơn</button><button id="jrOld">Cũ hơn</button><i></i><span id="jrPage"></span></div>'+
    '<p role="status" id="jrStatus"></p><div id="jrRows"></div>'+
    '<details><summary>Cách đọc kết quả</summary><p>Giờ máy Mac. Lệnh được ghi khi cả hai nhánh đóng, dùng giờ kết thúc nến M1. 1R tính theo SL gốc và chi phí cấu hình. Mỗi khung dùng vốn đối chứng riêng, chưa xét độ sâu. Funding và swap cần bằng chứng riêng. Kết quả của toàn bộ chiến lược mô phỏng, chưa chứng minh lợi thế của từng AI.</p></details></div>')
   const host=el('jr'),status=el('jrStatus'),rows=el('jrRows')
   let stack=[],next=null,job=0,exportRR=null,closeChart=()=>{}
   const first={page:data.seq||0,offset:0}
   const query=()=>({key:t.key,scope:data.scope,kind:el('jrKind').value,origin:el('jrOrigin').value,frame:+el('jrFrame').value,start:boundary('jrStart',false),end:boundary('jrEnd',true)})
   let analysis=0
   const analysisHost=el('jrPerformance'),analyze=el('jrAnalyze')
   analyze.onclick=async()=>{
     const id=++analysis,q=query(),book=PerformanceView.ledger()
     const active=()=>analysis===id&&host===el('jr')&&el('panel').open
     let cursor=first,count=0
     analyze.disabled=true
     try{
       do{
         if(!active())return
         const chunk=await call('study_journal',{...q,...cursor})
         if(!active())return
         for(const item of chunk.records){book.push(item);count++}
         cursor=chunk.next
         analysisHost.textContent='Đang phân tích '+count+' cặp lệnh…'
       }while(cursor)
       PerformanceView.render(analysisHost,book.finish(),t.currency)
     }catch(e){if(active())analysisHost.textContent=String(e)}
     finally{if(active())analyze.disabled=false}
   }
   async function render(reset=true){
     const run=++job,q=query(),orders=q.kind==='trade'
     closeChart()
     if(reset){analysis++;analysisHost.replaceChildren();analyze.disabled=false}
     analyze.hidden=!orders
     const rr=q.kind==='rr'
     el('rrControls').hidden=!rr
     el('jrRR').hidden=rr
     el('jrSave').textContent=rr?'Xuất trang RR · JSON':'Xuất kết quả JSON'
     el('jrSummary').hidden=rr
     el('rrRun').onclick=null
     el('rrRun').disabled=true
     el('rrSpan').onchange=el('rrLevels').oninput=null
     exportRR=null
     if(rr)q.kind='signal'
     if(reset)stack=[first]
     const f=frames.find(x=>x.frame===q.frame)
     el('jrSummary').innerHTML=summary(f,t)
     set('jrNote',(orders?'Lọc theo ngày đóng cả hai sổ. Số bên trái là giữ SL / TP, bên phải là chủ động.':'Lọc theo ngày đưa ra gợi ý.')+' Bộ lọc áp dụng cho danh sách, phân tích và tệp xuất. Tổng cả kỳ ở trên giữ nguyên.')
     if(rr)set('jrNote','So riêng tối đa 80 gợi ý mỗi trang, theo khung và ngày phát. Giữ nguyên giá vào, SL và lượng giữa các mức RR. Chỉ so khi tất cả đã đóng rõ ràng trong thời gian quan sát và trước cuối khoảng lọc. Các mốc có thể chồng nhau. Không cộng dồn thành lợi nhuận tài khoản. Không thay đổi sổ chính.')
     rows.innerHTML=''
     status.textContent=''
     set('jrPage','Đang đọc…')
     for(const k of ['jrNew','jrOld','jrSave'])el(k).disabled=true
     try{
       const result=await call('study_journal',{...q,...stack.at(-1)})
       if(run!==job||host!==el('jr'))return
       next=result.next
       rows.innerHTML=result.records.map(orders?trade:signal).join('')||'<p>'+(next?'Chưa có trong phần này. Xem phần cũ hơn.':stack.length>1?'Đã hết bản ghi.':!data.seq?'Chưa có nến. Bật đồng bộ hoặc nhập M1 để bắt đầu.':'Chưa có bản ghi phù hợp.')+'</p>'
       set('jrPage','Phần '+stack.length+' · '+result.records.length+' bản ghi')
       el('jrNew').disabled=stack.length===1
       el('jrOld').disabled=!next
       if(rr)exportRR=RR.mount(t,data,q,result.records,stack.at(-1),rows,status)
       else {
         closeChart=JournalChart.mount(rows,result.records,t,data,q.frame,orders)
         el('jrSave').disabled=!data.seq
       }
     }catch(e){if(run===job&&host===el('jr')){set('jrPage','');status.textContent=String(e)}}
   }
   for(const k of ['jrFrame','jrKind','jrOrigin','jrStart','jrEnd'])el(k).onchange=()=>render()
   bind('jrNew',()=>{stack.pop();return render(false)})
   bind('jrOld',()=>{stack.push(next);return render(false)})
   bind('jrClear',()=>{el('jrStart').value=el('jrEnd').value='';el('jrOrigin').value='all';return render()})
   bind('jrRR',()=>{el('jrKind').value='rr';return render()})
   bind('jrSave',async()=>{
     if(el('jrKind').value==='rr')return exportRR?.()
     const q=query(),controls=Array.from(host.querySelectorAll('input,button,select')) as HTMLInputElement[]
     const enabled=controls.filter(b=>!b.disabled)
     enabled.forEach(b=>b.disabled=true)
     let count=0,parts=0,last='',cursor=first
     const performance=PerformanceView.ledger()
     const totals={fixed:0,managed:0,wins:[0,0],losses:[0,0],flat:[0,0]}
     const meta={schema:'TRACE-paper-1',created:new Date().toISOString(),product:t.product,symbol:t.symbol,account:t.account||1,currency:t.currency,
       capital:t.capital/100,riskPercent:t.risk/100,rrMode:t.rrMode,rr:t.rr==null?null:t.rr/100,...MarketForm.evidence(t),
       frame:q.frame,kind:q.kind,origin:q.origin,startUTC:q.start,endExclusiveUTC:q.end,asOfUTC:data.state.last,
       fullStudy:frames.find(f=>f.frame===q.frame),note:'Mô phỏng. Tổng cả kỳ tách riêng. Bản ghi mới trước, giờ UTC giây. Chế độ AI tại mốc không đồng nghĩa AI tạo lệnh.'}
     let records=[],bytes=0
     async function flush(final:boolean){
       const filtered=final?{count,...(q.kind==='trade'?{...totals,performance:performance.finish().summary}:{})}:undefined
       const body=JSON.stringify({...meta,part:parts+1,final,filtered,records})
       last=(await call('save',{ext:'json',body})).path
       parts++;records=[];bytes=0
     }
     try{
       do{
         if(!el('panel').open||host!==el('jr'))return
         const chunk=await call('study_journal',{...q,...cursor})
         if(!el('panel').open||host!==el('jr'))return
         for(const item of chunk.records){
           const size=new TextEncoder().encode(JSON.stringify(item)).length+1
           if(bytes+size>850000)await flush(false)
           if(q.kind==='trade'){
             performance.push(item)
             totals.fixed+=item.fixed
             totals.managed+=item.managed
             ;[item.fixed,item.managed].forEach((v,i)=>totals[v>0?'wins':v<0?'losses':'flat'][i]++)
           }
           records.push(item);bytes+=size;count++
         }
         cursor=chunk.next
         status.textContent='Đã đọc '+count+' bản ghi. Đóng để dừng xuất.'
       }while(cursor)
       await flush(true)
       status.textContent='Đã lưu '+count+' bản ghi · '+(q.kind==='trade'?'Lãi/lỗ đã lọc '+num(totals.fixed)+' / '+num(totals.managed)+' '+t.currency+' · ':'')+parts+' tệp'+(parts>1?' cùng thư mục. Tệp cuối':'')+' · '+last
     }catch(e){status.textContent='Xuất chưa hoàn tất · '+parts+' tệp đã lưu. '+String(e)}
     finally{enabled.forEach(b=>b.disabled=false)}
   })
   await render()
 }
 function badge(groups){
   const unread=groups.reduce((n,g)=>n+g.items.filter(b=>b.at>g.read).length,0)
   const button=el('wsInbox')
   if(button){button.textContent='Thông báo'+(unread?' · '+unread:'');button.classList.toggle('on',unread>0)}
 }
 export async function refresh(){
   if(el('wsInbox'))badge((await call('study_inbox')).groups)
 }
 export async function inbox(tabs:Tab[],focus:(key:string)=>Promise<void>,seen={}){
   const {groups}=await call('study_inbox',{seen})
   badge(groups)
   const items=groups.flatMap(g=>g.items.map(b=>({...b,key:g.key,scope:g.scope,unread:b.at>g.read,tab:tabs.find(t=>t.key===g.key)}))).filter(b=>b.tab).sort((a,b)=>b.at-a.at)
   const marks=Object.fromEntries(groups.map(g=>[g.scope,g.items.at(-1).at]))
   modal('Thông báo nghiên cứu','<div id="jrInbox"><div class="row modelActions"><label><input type="checkbox" id="jrUnread"> Chưa đọc</label><i></i><button id="jrSeen">Đánh dấu đã đọc</button><button id="jrReload">Cập nhật</button></div>'+
     '<p>64 mốc gần nhất mỗi tab đang mở. Bật nhắc thử nghiệm trong Cài đặt cặp. Chỉ ghi khi nhận nến mới, bỏ qua khung phụ đến M5. Các mốc đã qua chỉ để xem lại.</p><div id="jrList"></div></div>')
   const render=()=>{
     const list=el('jrList')
     list.innerHTML=items.filter(b=>!el('jrUnread').checked||b.unread).map(b=>
       '<section class="jrCard"><div class="row"><b>'+(b.unread?'● ':'')+account(b.tab)+' · '+safe(b.tab.venue)+'</b><i></i>'+date(b.at)+'<button data-follow="'+safe(b.key)+'">Mở tab</button></div>'+
       b.alerts.map(a=>'<p>'+Sim.label(a.frame)+(a.primary?' · Chính':' · Phụ')+' · '+side(a.side)+' · '+(a.validUntil<=Date.now()/1000?'Đã hết hạn':'Hạn '+date(a.validUntil))+'<br>'+levels(a)+'</p>').join('')+'</section>').join('')||'<p>Chưa có thông báo phù hợp.</p>'
     list.querySelectorAll('[data-follow]').forEach(b=>b.onclick=()=>focus(b.dataset.follow))
   }
   el('jrSeen').disabled=!items.some(b=>b.unread)
   el('jrUnread').onchange=render
   bind('jrSeen',()=>inbox(tabs,focus,marks))
   bind('jrReload',()=>inbox(tabs,focus))
   render()
 }
}
