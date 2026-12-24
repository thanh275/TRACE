// Read-only UI. Archive observations, forward forecasts and virtual fills
// have distinct denominators and never appear in a provider's score.
namespace AdaptiveDesk {
 const names={
   sma8:'Giá so với SMA 8',sma20:'Giá so với SMA 20',roc5:'Động lượng 5',roc12:'Động lượng 12',
   rsi7:'RSI Cutler 7 · đảo chiều',rsi14:'RSI Cutler 14 · đảo chiều',bb20:'Bollinger 20 · về giữa',
   channel20:'Phá biên 19 nến trước',flow20:'Chênh lệch mua bán 20',
   trend_momentum:'SMA 20 + động lượng 5',reversal:'Bollinger 20 + RSI 14',trend_flow:'SMA 8 + dòng khớp 20'
 }
 const reasons={
   watch:'Chưa có phương pháp đủ mẫu và điểm dương hoặc phương pháp đang đứng ngoài.',
   cost:'Chỉ theo dõi hướng. Thiếu phí, trượt giá hoặc chênh lệch mua bán.',
   spot:'Giá dự kiến giảm. Sổ Spot không mở vị thế bán khống.',
   gap:'Sổ đã cô lập vị thế do thiếu dữ liệu hoặc chưa xác định được thứ tự chạm SL và TP.',
   risk:'Đứng ngoài do giới hạn vốn, RR, rủi ro hoặc chi phí.',
   experiment:'Mức tham chiếu khi nến đóng. Sổ thử dùng giá mở phút kế tiếp nếu đủ điều kiện.'
 }
 const name=(k:string)=>Object.hasOwn(names,k)?names[k]:'Chưa chọn'
 const num=(n:number)=>valid(n)?n.toLocaleString('vi-VN',{maximumFractionDigits:6}):'—'
 const when=(n:number)=>n?new Date(n*1000).toLocaleString('vi-VN'):'—'
 const direction=(n:number)=>n===1?'Tăng':n===-1?'Giảm':'Đứng ngoài'
 const ratio=(n:number,d:number)=>d?num(n)+' / '+num(d)+' · '+(100*n/d).toFixed(1)+'%':'Chưa có mẫu'
 const money=(n:number,t:Sim.Tab)=>num(n)+' '+safe(t.currency)
 const price=(p:any)=>p?.side?' · '+num(p.price)+' · SL '+num(p.stop)+' · TP '+num(p.target):''
 function metrics(m:any,heading:string){
   return '<div><b>'+heading+'</b>'+row('Đúng hướng',ratio(m.right,m.predicted))+
    row('Theo hướng nến trước',ratio(m.baseline,m.predicted))+
    row('Đứng ngoài',num(m.abstained))+row('Giá không đổi',num(m.flat))+row('Gián đoạn',num(m.breaks))+'</div>'
 }
 function record(x:any,t:Sim.Tab){
   if(x.kind==='break')return '<p>'+when(x.at)+' · '+name(x.method)+' · Bỏ mốc do gián đoạn</p>'
   if(x.kind==='exit'){
     const a=x.result,p=a.trade
     return '<p>'+when(a.at)+' · Đóng cặp từ '+when(p.issued)+' · '+name(p.plan.method)+
       ' · Vào '+num(p.entry)+' × '+num(p.qty)+' · SL '+num(p.initial)+' · TP '+num(p.target)+
       ' · Cố định '+safe(p.fixed.reason)+' '+num(p.fixed.price)+' ('+money(a.fixed,t)+') · Chủ động '+safe(p.managed.reason)+' '+num(p.managed.price)+' ('+money(a.managed,t)+')</p>'
   }
   if(x.kind==='score')return '<p>'+when(x.end)+' · Dự báo lúc '+when(x.at)+' · '+direction(x.side)+' · '+(x.actual?direction(x.actual):'Đi ngang')+' thực tế</p>'
   const d=x.decision
   return '<p>'+when(d.time)+' · '+name(d.method)+' · '+direction(d.direction)+price(d)+' · '+safe(reasons[d.status]||'')+'</p>'
 }
 export function render(t:Sim.Tab,a:any){
   if(!a)return ''
   const tag='<small>NGHIÊN CỨU TẠI MÁY · '+Sim.label(t.frame)+'</small>'
   if(a.error)return tag+'<p class="wsError">Chưa đọc được bộ nhớ chỉ báo. Dữ liệu nguồn vẫn được giữ riêng.</p>'
   if(a.waiting||!a.ready){
     const progress=a.waiting?0:Math.floor((a.through-a.from)*100/(a.end-a.from))
     if(a.partialArchive)return tag+'<p id="adaptiveStatus" role="status">'+(t.online?(progress>=100?'Đã đọc tới cuối phần đã lưu':'Đang đọc phần đã lưu · '+progress+'%'):'Tạm dừng nghiên cứu')+'</p><progress value="'+progress+'" max="100"></progress>'+
       '<p>'+num(a.bars)+' nến '+Sim.label(t.frame)+' hoàn chỉnh · tới '+when(a.through)+' · '+num(a.changes)+' lần đổi phương pháp</p>'+
       row('Phương pháp lịch sử',name(a.selection?.method))+row('Đúng hướng trên lịch sử',ratio(a.history.right,a.history.predicted))+
       '<small>Chỉ nghiên cứu phần đã tải. Chờ nối lịch sử với nến mới trước khi lập kế hoạch hoặc ghi lệnh ảo từ phần này.</small>'
     return tag+'<p id="adaptiveStatus" role="status">'+(t.online?'Đang nghiên cứu kho nến · '+progress+'%':'Tạm dừng cùng nguồn dữ liệu')+'</p><progress max="100" value="'+progress+'"></progress>'
   }
   const d=a.plan,b=a.book,p=b.position
   const current=d&&t.online&&!t.reviewFrom&&t.latestBar>=d.time&&t.latestBar<=Date.now()/1000&&Date.now()/1000-t.latestBar<125&&Date.now()/1000<d.valid_until
   const missing=(t.feeBp==null&&t.flatFee==null)||t.slipBp==null||t.venue==='Exness'&&t.spreadCost==null
   const selected=a.selection.method
   const info=current?reasons[d.status]:d?'Mốc cũ đã hết hiệu lực hoặc nguồn đang dừng.':'Đã lưu kết quả lịch sử. Chờ nến mới đóng đủ dữ liệu.'
   const showDirection=current?direction(d.direction):'Đang quan sát'
   return '<div class="row">'+tag+'<i></i><span>'+num(a.bars)+' nến đủ nhịp</span></div>'+
     '<h2>'+name(selected)+' <span>· '+showDirection+'</span></h2>'+
     '<p>'+safe(info)+'</p>'+
     (current&&d.side?'<div class="wsLevels">'+row('Giá tham chiếu',num(d.price))+row('Dừng lỗ',num(d.stop))+row('Chốt lời',num(d.target))+row('Lượng dự kiến',num(d.qty))+MarketForm.marginLabel(t,d.price,d.qty)+'</div>':'')+
     '<div class="adGrid">'+metrics(a.history,'Phát lại lịch sử')+metrics(a.forward,'Dự báo khi đang chạy')+'</div>'+
     '<p>Đọc từ '+when(a.from)+' đến '+when(a.through)+'. Chốt lịch sử lúc '+when(a.cutoff)+'. '+num(a.incomplete)+' nến không trọn vẹn · '+num(a.gaps)+' lần ngắt chuỗi.</p>'+
     '<details><summary>Cách chọn chỉ báo · '+num(a.changes)+' lần đổi</summary>'+
     '<p>Chỉ dùng nến đã đóng trước lúc dự báo. Cần 20 nến liền mạch và ít nhất 48 lần quan sát có giá thay đổi. So số lần đúng trừ số lần sai trong tối đa 128 mốc, cần ít nhất 16 dự báo có hướng và điểm dương. Cùng điểm thì giữ phương pháp cũ. Tỷ lệ đúng chỉ tính khi đã dự báo tăng hoặc giảm và giá thay đổi. Đối chứng dùng đúng các mốc đó.</p>'+
     '<p>Khi có tín hiệu, tính khoảng dừng theo biên độ thực trung bình 14 nến. RR theo cài đặt của tab. Điểm hướng chưa trừ phí và không thể hiện lợi nhuận.</p>'+
     '<div class="adTable">'+a.scores.filter(x=>t.venue==='Binance'||!x.method.includes('flow')).map(x=>'<div class="row '+(selected===x.method?'active':'')+'"><b>'+name(x.method)+'</b><i></i>'+x.hits+' đúng · '+x.misses+' sai</div>').join('')+'</div></details>'+
     '<details><summary>Hai sổ đối chứng riêng · '+(t.paper?b.settled+' cặp đã đóng':'đang tắt')+'</summary>'+
     '<p>Hai nhánh dùng chung điểm vào ảo. Nhánh cố định giữ SL và TP. Nhánh chủ động có thể siết dừng hoặc thoát sau khi hướng đổi. Không cộng vốn hoặc kết quả vào sổ chính. Không mô phỏng độ sâu.</p>'+
     (b.blocked?'<p class="wsError">'+safe(b.hold_reason||reasons.gap)+'</p>':'')+
     (missing?'<p>'+reasons.cost+'</p>':'')+
     (t.paper?row('Cố định',money(b.fixed,t))+row('Chủ động',money(b.managed,t))+row('Sụt giảm lớn nhất',money(b.drawdowns[0],t)+' / '+money(b.drawdowns[1],t))+
       (p?'<p>Vào '+when(p.issued)+' tại '+num(p.entry)+' · SL gốc '+num(p.initial)+' · SL chủ động '+num(p.managed.stop)+' · TP '+num(p.target)+'</p>':b.pending?'<p>Chờ nến M1 kế tiếp.</p>':''):'')+'</details>'+
     (a.pages?'<button id="adLog">Xem và xuất nhật ký đầy đủ</button>':'')+
     '<details><summary>Nhật ký nghiên cứu · '+a.log.length+' / 64 mốc gần nhất</summary><div class="wsRecords">'+([...a.log].reverse().map(x=>record(x,t)).join('')||'<p>Chưa có mốc mới.</p>')+'</div></details>'
 }
 function openLog(t:Sim.Tab,scope:string,a:any){
   modal('Nhật ký nghiên cứu · '+safe(t.symbol)+' · '+Sim.label(t.frame),
     '<div id="adPanel"><p>Ghi từ lúc chốt lịch sử '+when(a.cutoff)+'. Chỉ bao gồm dự báo mới và kết quả của hai sổ đối chứng. Tệp JSON gồm toàn bộ mốc tới khi mở bảng này.</p>'+
     '<div class="row"><button id="adNew">Mới hơn</button><button id="adOld">Cũ hơn</button><i></i><button class="primary" id="adAll">Xuất toàn bộ JSON</button></div>'+
     '<p role="status" id="adNote"></p><div class="wsRecords" id="adList"></div></div>')
   const root=el('adPanel'),active=()=>root===el('adPanel')&&el('panel').open
   const get=(page:number)=>call('study_archive_log',{key:t.key,scope,page})
   const stack=[a.pages]
   let next=0
   async function read(){
     el('adOld').disabled=el('adNew').disabled=true
     try{
       const chunk=await get(stack.at(-1))
       if(!active())return
       next=chunk.next
       el('adList').innerHTML=chunk.records.map(x=>record(x,t)).join('')
       el('adOld').disabled=!next;el('adNew').disabled=stack.length===1
     }catch(e){if(active())set('adNote',String(e))}
   }
   el('adOld').onclick=()=>{stack.push(next);return read()}
   el('adNew').onclick=()=>{stack.pop();return read()}
   el('adAll').onclick=async()=>{
     el('adAll').disabled=true
     let page=a.pages,part=0,bytes=0,last='',records=[]
     const meta={format:'TRACE-adaptive-v1',scope,symbol:t.symbol,product:t.product,venue:t.venue,frameSeconds:t.frame,
       origin:'local-research',asOf:a.through,cutoff:a.cutoff,history:a.history,forward:a.forward,capital:t.capital/100,
       currency:t.currency,riskPercent:t.risk/100,rrMode:t.rrMode,rr:t.rr==null?null:t.rr/100,...MarketForm.evidence(t),
       note:'Mốc mới trước, giờ UTC giây. Chấm hướng theo giá đóng. Sổ ảo tách biệt, không gán cho LLM.'}
     async function save(final:boolean){
       const body=JSON.stringify({...meta,part:++part,final,records})
       last=(await call('save',{ext:'json',body})).path
       bytes=0;records=[]
     }
     try{
       while(page&&active()){
         const chunk=await get(page)
         if(!active())return
         for(const item of chunk.records){
           const size=new TextEncoder().encode(JSON.stringify(item)).length+1
           if(bytes+size>820000)await save(false)
           records.push(item);bytes+=size
         }
         page=chunk.next
         set('adNote','Đã đọc '+num(a.pages-page)+' / '+num(a.pages)+' lượt ghi')
       }
       if(!active())return
       await save(true)
       if(active())set('adNote','Đã lưu '+part+' tệp. Tệp cuối '+last)
     }catch(e){if(active())set('adNote','Chưa hoàn tất. '+String(e))}
     finally{if(active())el('adAll').disabled=false}
   }
   void read()
 }
 let current:{key:string,tab:Sim.Tab,scope:string,refresh:()=>Promise<void>}
 export function mount(t:Sim.Tab,data:any,refresh:()=>Promise<void>){
   const node=el('adaptiveDesk')
   if(!node)return
   current={key:t.key,tab:t,scope:data.scope,refresh}
   node.hidden=!data.adaptive
   node.innerHTML=render(t,data.adaptive)
   if(el('adLog'))el('adLog').onclick=()=>openLog(t,data.scope,data.adaptive)
 }
 ;(window as any).traceResearch=async event=>{
   Workspace.showProgress(event)
   const node=el('adaptiveDesk'),c=current
   if(!node||!c||c.key!==event.key||event.scope&&event.scope!==c.scope)return
   if(event.error){
     node.hidden=false
     node.innerHTML='<p class="wsError">Nghiên cứu chưa cập nhật. Kiểm tra kho nến và dung lượng trống. Luồng đồng bộ chạy riêng.</p>'
   }else if(event.progress){
     node.hidden=false
     node.innerHTML=render(c.tab,event.progress)
   }else if(event.ready){
     const refresh=()=>{if(current===c&&node===el('adaptiveDesk'))void c.refresh().catch(e=>toast(String(e)))}
     if(el('panel').open)el('panel').addEventListener('close',refresh,{once:true})
     else refresh()
   }else if(el('adaptiveStatus')){
     set('adaptiveStatus','Đang nghiên cứu kho nến · '+event.percent+'%')
     node.querySelector('progress').value=event.percent
   }
 }
 // Deliberately separate from the adaptive log and the live book.
 export function rehearse(t:Sim.Tab,revision:number,last:number){
   const frames=[60,180,300,900,1800,3600,14400]
   const scope='study-'+t.key+'-'+(t.study||0)
   modal('Diễn tập trên lịch sử · '+t.symbol,'<div id="rehearsal"><p>Chạy tại máy bằng chỉ báo tự chọn. Mỗi khung dùng một bản sao mới của cấu hình hiện tại, không gọi LLM, không ghi vào sổ chính.</p>'+
     '<div class="jrBar"><label>Thời gian thử<select id="rhDays"><option value="1">1 ngày</option><option value="3">3 ngày</option><option selected value="7">7 ngày</option></select></label>'+
     '<label>Kết thúc theo giờ máy<input type="datetime-local" id="rhEnd" required></label><button id="rhLast">Cuối kho</button></div>'+
     '<div class="mcPick">'+frames.map(f=>'<label><input type="checkbox" value="'+f+'" '+([t.frame,900,3600].includes(f)?'checked':'')+'> '+Sim.label(f)+'</label>').join('')+'</div>'+
     '<p>'+safe(t.paper?'Sổ ảo theo cấu hình của tab. Khi thiếu dữ liệu chi phí chỉ chấm hướng.':'Tab đang tắt mô phỏng. Chỉ phân tích hướng và phương pháp.')+'</p>'+
     '<div class="row"><button id="rhGo" class="primary">Chạy diễn tập</button><i></i><button id="rhSave" disabled>Xuất JSON</button></div>'+
     '<p id="rhStatus" role="status"></p><div id="rhResults"></div>'+
     '<small>Dùng tối đa 128 nến trước kỳ thử, tối đa 14 ngày M1. Chỉ chấm từ nến hoàn chỉnh, tính hướng theo thay đổi giá đóng. Mỗi mốc chỉ dùng thông tin có tới lúc đó. Ngày cuối lấy đến nến đã đóng của từng khung. Thời gian thiếu nến gồm cả giờ nghỉ. Kết quả mô phỏng chưa chứng minh lợi thế.</small></div>')
   const host=el('rehearsal'),status=el('rhStatus'),out=el('rhResults'),save=el('rhSave'),go=el('rhGo'),end=el('rhEnd')
   const local=(s:number)=>new Date((s-new Date(s*1000).getTimezoneOffset()*60)*1000).toISOString().slice(0,16)
   end.max=end.value=last?local(last):''
   let generation=0
   const clear=()=>{generation++;save.disabled=true;save.onclick=null;go.disabled=false;out.replaceChildren();status.textContent=last?'Kho M1 tới '+when(last):'Chưa có nến M1 để diễn tập.'}
   clear()
   host.querySelectorAll('input,select').forEach(b=>b.onchange=clear)
   end.oninput=clear
   el('rhLast').onclick=()=>{end.value=end.max;clear()}
   go.onclick=async()=>{
     clear()
     const id=generation,days=+el('rhDays').value,cut=new Date(end.value).getTime()/1000
     const chosen=Array.from(host.querySelectorAll('input[type=checkbox]:checked')).map((x:any)=>+x.value)
     if(!chosen.length||!cut||cut>last){status.textContent='Chọn khung và mốc trong dữ liệu đã lưu.';return}
     const active=()=>el('panel').open&&host===el('rehearsal')&&id===generation
     const runs=[]
     go.disabled=true
     for(const frame of chosen){
       if(!active())return
       status.textContent='Đang đọc '+Sim.label(frame)+' · '+runs.length+' / '+chosen.length
       try{
         const a=await call('study_rehearse',{key:t.key,scope,revision,frame,end:cut,days})
         if(!active())return
         runs.push(a)
       }catch(e){if(!active())return;runs.push({frame,error:String(e)})}
     }
     if(!active())return
     go.disabled=false
     const good=runs.filter(a=>!a.error)
     status.textContent='Đã đọc '+good.length+' / '+runs.length+' khung · không thay đổi tab'
     out.innerHTML=(good.length?'<table class="pfTable"><thead><tr><th>Khung</th><th>Đủ nến</th><th>Đúng / dự báo</th><th>Đứng ngoài</th><th>Đổi cách</th></tr></thead><tbody>'+
      good.map(a=>'<tr><td>'+Sim.label(a.frame)+'</td><td>'+num(a.full)+' / '+num(a.expected)+'</td><td>'+ratio(a.metrics.right,a.metrics.predicted)+'</td><td>'+num(a.metrics.abstained)+'</td><td>'+a.changes+'</td></tr>').join('')+'</tbody></table>':'')+
      runs.map(a=>{
        if(a.error)return '<p>'+Sim.label(a.frame)+' · '+safe(a.error)+'</p>'
        const b=a.book
        const details=Object.entries(a.methods).map(([k,c]:any)=>row(name(k),ratio(c[2],c[1]))).join('')
        return '<details class="jrCard"><summary>'+Sim.label(a.frame)+' · '+num(a.minutes)+' nến M1 · '+num(a.warm)+' nến chuẩn bị</summary>'+
          '<p>'+when(a.start)+' – '+when(a.end)+'</p>'+metrics(a.metrics,'Diễn tập chỉ báo')+
          (a.pendingDirection?'<p>Chưa chấm dự báo cuối vì đã hết kỳ thử.</p>':'')+
          '<h4>Lựa chọn theo từng thời điểm</h4>'+(details||'<p>Chưa đủ mẫu chọn phương pháp.</p>')+
          (a.reasons.cost?row('Thiếu dữ liệu chi phí',a.reasons.cost):'')+
          (t.paper?row('Cặp lệnh đã đóng',b.settled)+(b.settled?row('Giữ SL/TP · Chủ động',money(b.fixed,t)+' / '+money(b.managed,t)):'')+
          (b.blocked?'<p class="wsError">Cô lập vị thế do thiếu căn cứ xác định kết quả. Không cộng vị thế này.</p>':b.position||b.pending?'<p>Còn vị thế hoặc kế hoạch chưa chốt khi hết kỳ.</p>':''):'')+
          '<details><summary>Nhật ký gần nhất · '+a.log.length+' sự kiện</summary>'+a.log.slice().reverse().map(x=>record(x,t)).join('')+'</details></details>'
      }).join('')
     save.disabled=!good.length
     save.onclick=async()=>{
       save.disabled=true
       try{
         const body=JSON.stringify({schema:'TRACE-rehearsal-1',source:t.next?t.venue:'CSV',product:t.product,symbol:t.symbol,account:t.account||1,
           currency:t.currency,capital:t.capital/100,riskPercent:t.risk/100,rrMode:t.rrMode,rr:t.rr==null?null:t.rr/100,paper:t.paper,
           ...MarketForm.evidence(t),end:cut,days,runs,note:'Diễn tập cục bộ. Nhật ký tối đa 64 sự kiện cuối mỗi khung. Không tính vào kết quả trực tiếp.'})
         const result=await call('save',{ext:'json',body})
         if(active())status.textContent='Đã lưu '+result.path
       }catch(e){if(active())status.textContent=String(e)}
       finally{if(active())save.disabled=false}
     }
   }
 }
}
