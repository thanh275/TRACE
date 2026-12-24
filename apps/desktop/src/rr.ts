// Counterfactual trials for original journal signals. No account writes,
// model calls, or reuse of a prior signal's cash or outcome.
namespace RR {
 export type Trial={rr:number,status:string,price?:number,stop?:number,target?:number,amount?:number,exit?:number,end?:number,net?:number,r?:number,risk?:number,charges?:number,carry?:number,warned?:boolean}
 type RecordRow={plan:any,variants:Trial[],common:boolean}
 const week=604800
 const number=(x:number)=>Number.isFinite(x)?x.toLocaleString('vi-VN',{maximumSignificantDigits:7}):'—'
 const when=(x:number)=>new Date(x*1000).toLocaleString('vi-VN')
 const colored=(x:number,suffix='')=>'<strong class="'+(x>0?'profit':x<0?'loss':'')+'">'+(x>0?'+':'')+number(x)+suffix+'</strong>'
 const source=o=>({current:'Nến vừa đóng',history:'Lịch sử',csv:'CSV'}[o]||'Chưa phân loại')
 export function levels(text:string){
   const raw=text.trim().split(/[;\s]+/)
   const nums=raw.map(x=>Number(x.replace(',','.')))
   if(!raw.every(x=>/^\d+(?:[.,]\d{1,2})?$/.test(x))||nums.some(n=>n<=0||n>100)||nums.length>5||new Set(nums).size!==nums.length)
     throw Error('Nhập từ 1 đến 5 mức RR khác nhau, trên 0 đến 100, cách nhau bằng dấu cách. Ví dụ 1 1,5 2.')
   return nums
 }
 export function trial(tab:Sim.Tab,d:any,rows:Sim.Candle[],rr:number,until:number):Trial{
   const entry=rows[0]
   if(d.time>=until)return {rr,status:'Chờ nến vào'}
   if(entry?.[0]!==d.time)return {rr,status:'Thiếu nến vào'}
   const idea={tab:{...tab,paper:true},time:d.time,side:d.side,distance:d.distance,rr}
   const [p]=Sim.replay(tab.capital/100,new Map([[tab.key,rows]]),[idea])
   if(!p)return {rr,status:'Ngoài giới hạn mô phỏng'}
   const [fee,out,flat]=Sim.costs(tab,p.side)
   const risk=p.qty*(d.distance+p.entry*fee+p.stop*out+2*flat)
   const base={rr,price:p.entry,stop:p.stop,target:p.target,amount:p.qty,risk,carry:p.carry,warned:p.warned}
   if(!(risk>0)||!Number.isFinite(risk))return {...base,status:'Không có 1R hợp lệ'}
   if(!p.end||!Number.isFinite(p.pnl)){
     let status=p.status
     if(status==='Mở')status=rows.at(-1)[0]+60<until?'Thiếu nến':'Chưa chạm mức thoát'
     return {...base,status}
   }
   return {...base,status:p.status,exit:p.exit,end:p.end,net:p.pnl,r:p.pnl/risk,charges:p.qty*(p.entry*fee+p.exit*out+2*flat)}
 }
 export async function simulate(tab:Sim.Tab,plans:any[],ratios:number[],span:number,cutoff:number,read:(from:number,to:number)=>Promise<Sim.Candle[]>){
   const result:RecordRow[]=[]
   let buffer:Sim.Candle[]=[],upper=0,offset=0
   for(const d of [...plans].sort((a,b)=>a.time-b.time)){
     const until=Math.min(cutoff,d.time+span)
     if(until>upper&&until>d.time){
       upper=Math.min(cutoff,d.time+week,Math.max(...plans.map(x=>x.time))+span)
       buffer=await read(d.time,upper)
       offset=0
     }
     while(offset<buffer.length&&buffer[offset][0]<d.time)offset++
     let end=offset
     while(end<buffer.length&&buffer[end][0]<until)end++
     const rows=buffer.slice(offset,end)
     const variants=[d.rr,...ratios].map(rr=>trial(tab,d,rows,rr,until))
     const ref=variants[0]
     const common=variants.every(v=>Number.isFinite(v.r)&&v.price===ref.price&&v.stop===ref.stop&&v.amount===ref.amount&&v.risk===ref.risk)
     result.push({plan:d,variants,common})
   }
   return result.reverse()
 }
 export function summarize(rows:RecordRow[]){
   const groups=new Map<string,RecordRow[]>()
   for(const r of rows){
     const k=JSON.stringify([r.plan.origin||'unknown',r.plan.mode||'unknown',r.variants.slice(1).map(v=>v.rr)])
     if(!groups.has(k))groups.set(k,[])
     groups.get(k).push(r)
   }
   return Array.from(groups.values()).map(group=>{
     const eligible=group.filter(x=>x.common),first=group[0]
     const variants=first.variants.map((v,i)=>{
       const n=eligible.length
       const total=eligible.reduce((a,x)=>a+x.variants[i].r,0)
       const delta=eligible.reduce((a,x)=>a+x.variants[i].r-x.variants[0].r,0)
       const wins=eligible.filter(x=>x.variants[i].net>0).length
       return {rr:i?v.rr:null,closed:group.filter(r=>Number.isFinite(r.variants[i].r)).length,
         wins,meanR:n?total/n:null,deltaR:n?delta/n:null}
     })
     return {origin:first.plan.origin,mode:first.plan.mode,count:group.length,common:eligible.length,variants}
   })
 }
 function overview(g){
   const meta=source(g.origin)+' · '+safe(ReviewAI.modes[g.mode]||'Chưa ghi chế độ')
   return '<section class="rrBoard"><div class="row"><b>'+meta+'</b><i></i>'+g.common+' / '+g.count+' mốc chung</div>'+
    '<table><thead><tr><th>Phương án</th><th>Đã đóng</th><th>Có lãi / chung</th><th>R trung bình</th><th>So với gốc</th></tr></thead><tbody>'+
    g.variants.map((v,i)=>'<tr><td>'+(i?'1 ∶ '+number(v.rr):'RR gốc')+'</td><td>'+v.closed+'</td><td>'+(g.common?v.wins+' / '+g.common:'—')+'</td><td>'+colored(v.meanR)+'</td><td>'+(i&&g.common?colored(v.deltaR,' R'):'—')+'</td></tr>').join('')+
    '</tbody></table>'+(g.common?'':'<p>Chưa có mốc mà mọi phương án đều xác định được kết quả.</p>')+'</section>'
 }
 function detail(rec:RecordRow){
   const d=rec.plan,v=rec.variants[0]
   const reason=rec.variants.find(x=>x.r==null)?.status||'Không cùng rủi ro'
   return '<details class="jrCard"><summary>'+when(d.time)+' · '+(d.side===1?'Mua':'Bán khống')+' · '+source(d.origin)+'<span>'+(rec.common?'Cùng mẫu':safe(reason))+'</span></summary>'+
    '<p>Vào '+number(v.price)+' · SL '+number(v.stop)+' · Lượng '+number(v.amount)+' · 1R '+number(v.risk)+'</p>'+
    '<div class="rrBoard"><table><thead><tr><th>RR</th><th>TP</th><th>Thoát</th><th>Chi phí</th><th>Qua kỳ</th><th>Lãi/lỗ</th><th>R</th></tr></thead><tbody>'+
    rec.variants.map((x,i)=>'<tr><td>'+(i?'':'Gốc ')+number(x.rr)+'</td><td>'+number(x.target)+'</td><td>'+safe(x.status)+(x.exit!=null?' · '+number(x.exit)+'<br><small>'+when(x.end)+'</small>':'')+(x.warned?'<br>Cảnh báo ký quỹ':'')+'</td><td>'+number(x.charges)+'</td><td>'+number(x.carry)+'</td><td>'+colored(x.net)+'</td><td>'+colored(x.r)+'</td></tr>').join('')+'</tbody></table></div></details>'
 }
 export const controls='<div id="rrControls" hidden><div class="jrBar"><label>RR thử thêm · cách nhau bằng dấu cách<input id="rrLevels" value="1 1,5 2 3" maxlength="48"></label><label>Quan sát sau tín hiệu<select id="rrSpan"><option value="3600">1 giờ</option><option value="21600">6 giờ</option><option value="86400" selected>24 giờ</option><option value="259200">3 ngày</option><option value="604800">7 ngày</option></select></label><button class="primary" id="rrRun">Chạy đối chứng</button></div></div>'
 export function mount(t:Sim.Tab,data:any,q:any,plans:any[],cursor:any,host:any,status:any){
   const run=el('rrRun'),save=el('jrSave'),input=el('rrLevels'),span=el('rrSpan')
   let version=0,report:any
   const current=(n:number)=>n===version&&host===el('jrRows')&&el('panel').open&&el('jrKind').value==='rr'&&run.onclick===execute
   const reset=()=>{
     version++;report=null;save.disabled=true;run.disabled=!plans.length;status.textContent=''
     host.innerHTML=plans.length?'<p>'+plans.length+' gợi ý trên trang này. Mỗi gợi ý dùng vốn ban đầu riêng và giá mở M1 kế tiếp. Chọn Chạy đối chứng để xem kết quả.</p>':'<p>Chưa có gợi ý ở phần này. Thử nguồn hoặc khoảng ngày khác.</p>'
   }
   const execute=async()=>{
     reset()
     const n=version
     run.disabled=true
     try{
       const ratios=levels(input.value),seconds=+span.value
       const cutoff=Math.min(data.state.last,q.end)
       let reads=0
       const records=await simulate(t,plans,ratios,seconds,cutoff,async(start,end)=>{
         if(!current(n))throw Error('Đã dừng')
         status.textContent='Đọc M1 trong kho · phần '+(++reads)
         const m=await call('study_window',{key:t.key,scope:data.scope,seq:data.seq,start,end})
         if(!current(n)||m.limit!==data.state.last)throw Error('Sổ đã đổi. Mở lại nhật ký.')
         return m.bars
       })
       if(!current(n))return
       const groups=summarize(records)
       report={schema:'TRACE-rr-1',pair:t.symbol,product:t.product,account:t.account||1,currency:t.currency,
         query:q,cursor,seq:data.seq,cutoff,span:seconds,ratios,capital:t.capital/100,riskBp:t.risk,
         costs:MarketForm.evidence(t),groups,records,description:'Từng gợi ý độc lập, chỉ so mốc chung. Không cộng thành lợi nhuận danh mục.'}
       host.innerHTML=groups.map(overview).join('')+'<h3>Từng gợi ý · '+safe(t.currency)+'</h3>'+records.map(detail).join('')
       save.disabled=!records.length
       status.textContent=records.filter(x=>x.common).length+' / '+records.length+' mốc so được · '+MarketForm.costLabel(t)
     }catch(e){if(current(n))status.textContent=String(e)}
     finally{if(current(n))run.disabled=false}
   }
   input.oninput=span.onchange=reset
   run.onclick=execute
   reset()
   return async()=>{
     if(!report)return
     const n=version
     save.disabled=true
     try{
       const r=await call('save',{ext:'json',body:JSON.stringify(report)})
       if(current(n))status.textContent='Đã lưu đối chứng · '+r.path
     }catch(e){if(current(n))status.textContent=String(e)}
     finally{if(current(n))save.disabled=false}
   }
 }
}
