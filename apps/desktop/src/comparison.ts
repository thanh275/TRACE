// Tab-specific forecast evidence, separate from the performance of a trading book.
namespace ModelComparison {
 const n=(v:number)=>v.toLocaleString('vi-VN',{maximumFractionDigits:2})
 const rate=(h,total)=>total?n(h*100/total)+'% · '+h+'/'+total:'—'
 const scored=f=>f.outcome==='hit'||f.outcome==='miss'
 const key=f=>f.at+'/'+f.end
 export function compact(f){
   const {engine,model,at,end,side,weights,outcome,ms,charge,trial}=f
   return {engine,model,at,end,side,weights,outcome,ms,charge,trial}
 }
 export function evaluate(entries,start,end){
   const sources=entries.map(e=>e.predictions.filter(f=>f.at>=start&&f.at<end))
   const indexes:Map<string,any>[]=sources.map(list=>new Map<string,any>(list.filter(scored).map(f=>[key(f),f])))
   const pairs=[]
   const summary=sources.map((list,i)=>{
     const counts={hit:0,miss:0,skip:0,gap:0,pending:0}
     const times=[]
     for(const f of list){
       counts[f.outcome||'pending']++
       if(f.ms>0)times.push(f.ms)
     }
     times.sort((a,b)=>a-b)
     const median=times.length?(times[Math.floor((times.length-1)/2)]+times[Math.floor(times.length/2)])/2:null
     return {account:entries[i].account,ai:entries[i].ai,model:entries[i].model,frame:entries[i].frame,source:entries[i].source,...counts,medianMs:median,count:list.length}
   })
   const comparable=(a,b)=>a.frame===b.frame&&a.source===b.source
   for(let i=0;i<entries.length;i++)for(let j=i+1;j<entries.length;j++){
     if(!comparable(entries[i],entries[j]))continue
     let common=0,left=0,right=0,different=0
     for(const [k,a] of indexes[i]){
       const b=indexes[j].get(k)
       if(!b)continue
       common++
       if(a.outcome==='hit')left++
       if(b.outcome==='hit')right++
       if(a.side!==b.side)different++
     }
     pairs.push({i,j,common,left,right,different})
   }
   const aligned=entries.length>1&&entries.every(e=>comparable(entries[0],e))
   const common=aligned?Array.from(indexes[0].keys()).filter(k=>indexes.every(idx=>idx.has(k))):[]
   const hits=indexes.map(idx=>common.reduce((total,k)=>total+Number(idx.get(k).outcome==='hit'),0))
   return {summary,pairs,aligned,common:common.length,hits,sources}
 }
 export async function load(r,active){
   let page=r.scoreHead||0
   const cache=new Map()
   // Before the first new batch, older studies have only the rolling window.
   for(const f of r.state.forecasts||[])cache.set(f.engine+'@'+f.at,compact(f))
   while(page){
     if(!active())return []
     const part=await call('study_scores',{scope:r.scope,key:r.key,page})
     if(!Number.isInteger(part.next)||part.next<0||part.next>=page)throw Error('Không đọc được chuỗi dự báo')
     for(const f of part.records)cache.set(f.engine+'@'+f.at,compact(f))
     page=part.next
   }
   return [...cache.values()].sort((a,b)=>a.at-b.at)
 }
 const note='Điểm hướng giữ dự báo đầu tiên tại từng mốc và so với cả nến mục tiêu, kể cả khi model trả lời trễ. Xem đối chứng riêng để tính từ sau phản hồi. Đối chiếu khi cùng nguồn dữ liệu, khung, mốc phát và kết thúc. Bỏ qua lần đứng ngoài, đứt dữ liệu và chưa chấm. Các tab CSV cùng sản phẩm và mã dùng chung kho nhập. Chỉ còn tối đa 128 dự báo từ trước khi nâng cấp. Lãi/lỗ của cả chiến lược hiển thị riêng, không quy cho AI.'
 export async function show(t,peers,product,account){
   modal('So sánh AI · '+t.symbol,'<div id="modelBoard"><p>'+safe(product)+'</p><p id="mcStatus" role="status">Đang đọc dự báo đã lưu…</p><div id="mcControls"></div><div id="mcStats"></div><div id="mcTrials"></div><div id="mcBooks"></div><p>'+note+'</p><button class="primary" id="wsExport" disabled>Xuất so sánh JSON</button></div>')
   const host=el('modelBoard'),active=()=>el('panel').open&&host===el('modelBoard'),status=el('mcStatus')
   const entries=[],books=[]
   try{
     for(const x of peers){
       if(!active())return
       const r=await call('study_read',{key:x.key})
       if(r.scope!=='study-'+x.key+'-'+(x.study||0))throw Error('Đã đổi cấu hình. Mở lại so sánh.')
       const list=await load({...r,key:x.key},active)
       if(!active())return
       const b=r.state.pair
       const common={account:account(x),key:x.key,frame:x.frame,source:x.next?x.venue+'/'+x.product+(x.venue==='Exness'?'/'+(x.apiSlot||1):''):'csv/'+x.product+'/'+x.symbol}
       books.push({...common,capital:x.capital/100,currency:x.currency,riskPercent:x.risk/100,rr:x.rrMode,ratio:x.rr==null?null:x.rr/100,...MarketForm.evidence(x),
        paper:x.paper?{closed:b.settled,fixed:b.fixed,managed:b.managed,drawdown:b.drawdowns,isolated:b.blocked}:null})
       const modes=new Set<string>([r.mode,...list.map(f=>f.engine)])
       for(const ai of modes){
         const matches=list.filter(f=>f.engine===ai)
         const models=new Set<string>(matches.map(f=>f.model||''))
         if(!models.size)models.add('')
         for(const actual of models){
           const predictions=matches.filter(f=>(f.model||'')===actual)
           const title=ReviewAI.modes[ai]||ai
           entries.push({...common,ai,model:actual&&actual!==title?title+' · '+actual:title,selected:ai===r.mode,predictions,
             tab:x,scope:r.scope,seq:r.seq,cutoff:r.state.last})
         }
       }
     }
     el('mcControls').innerHTML='<div class="jrBar"><label>Từ ngày phát<input id="mcStart" type="date"></label><label>Đến ngày phát<input id="mcEnd" type="date"></label><button id="mcAll">Cả kỳ</button></div><div class="mcPick">'+entries.map((x,i)=>'<label><input type="checkbox" value="'+i+'" '+(x.selected?'checked':'')+'> '+x.account+' · '+safe(x.model)+' · '+Sim.label(x.frame)+(x.selected?'':' (trước đây)')+'</label>').join('')+'</div>'
     el('mcBooks').innerHTML='<details><summary>Sổ mô phỏng cả kỳ · độc lập với bộ lọc dự báo</summary>'+books.map(x=>'<section class="wsCompare mcBook"><b>'+x.account+' · '+n(x.capital)+' '+safe(x.currency)+'</b>'+
       (x.paper?row('Cặp đã đóng',x.paper.closed)+row('Cố định / chủ động',n(x.paper.fixed)+' / '+n(x.paper.managed))+(x.paper.isolated?'<p>Sổ đang cô lập</p>':''):'<p>Sổ tắt</p>')+'</section>').join('')+'</details>'
     const output=el('mcStats'),save=el('wsExport')
     function render(){
       save.disabled=true;output.replaceChildren();el('mcTrials').replaceChildren()
       const start=el('mcStart').value?new Date(el('mcStart').value+'T00:00:00').getTime()/1000:0
       const until=new Date((el('mcEnd').value||'9999-12-31')+'T00:00:00')
       until.setDate(until.getDate()+1)
       const end=until.getTime()/1000
       const selected=entries.filter((_,i)=>el('mcControls').querySelector('input[value="'+i+'"]').checked)
       if(!(end>start)||!selected.length){status.textContent=selected.length?'Kiểm tra khoảng ngày.':'Chọn ít nhất một chế độ.';return}
       const {sources,...r}=evaluate(selected,start,end)
       const labels=r.summary.map((x,i)=>'<b>#'+(i+1)+' · '+x.account+' · '+safe(x.model)+'</b>')
       status.textContent=r.aligned?r.common+' mốc chung cho cả nhóm':selected.length===1?'Đang xem một chế độ.':'Khác khung hoặc khác nguồn. Chỉ so từng cặp tương thích.'
       output.innerHTML=r.summary.map((x,i)=>'<section class="wsCompare">'+labels[i]+
         row('Đúng trên các lần đã chấm',rate(x.hit,x.hit+x.miss))+
         (r.common?row('Đúng trên mốc chung cả nhóm',rate(r.hits[i],r.common)):'')+
         row('Đứng ngoài / mất dữ liệu / đang chờ',[x.skip,x.gap,x.pending].join(' / '))+
         row('Thời gian phản hồi trung vị',x.medianMs?n(x.medianMs)+' ms':'—')+
         (!x.count?'<small>Chưa có dự báo AI trong khoảng này.</small>':'')+'</section>').join('')+
         (r.pairs.length?'<h3>Từng cặp AI</h3><table class="pfTable"><thead><tr><th>Cặp</th><th>Mốc chung</th><th>Đúng bên trái</th><th>Đúng bên phải</th><th>Khác hướng</th></tr></thead><tbody>'+r.pairs.map(p=>'<tr><td>#'+(p.i+1)+' / #'+(p.j+1)+'</td><td>'+p.common+'</td><td>'+rate(p.left,p.common)+'</td><td>'+rate(p.right,p.common)+'</td><td>'+p.different+'</td></tr>').join('')+'</tbody></table>':'')
       ModelReplay.mount(selected,sources,active)
       save.disabled=false
       save.onclick=async()=>{
         save.disabled=true
         const controls=el('mcControls').querySelectorAll('input,button')
         controls.forEach(b=>b.disabled=true)
         let parts=0,batch=[],bytes=0
         async function flush(final){
           const body=JSON.stringify({schema:'TRACE-comparison-2',symbol:t.symbol,product:t.product,start,end,part:++parts,final,note,books,results:r,records:batch})
           const out=await call('save',{ext:'json',body})
           status.textContent='Đã lưu '+parts+' tệp · '+out.path
           batch=[];bytes=0
         }
         try{
           for(const [index,list] of sources.entries())for(const prediction of list){
             if(!active())return
             const item={index,...prediction},size=new TextEncoder().encode(JSON.stringify(item)).length+1
             if(bytes+size>780000)await flush(false)
             batch.push(item);bytes+=size
           }
           if(active())await flush(true)
         }catch(e){status.textContent=String(e)}finally{controls.forEach(b=>b.disabled=false);save.disabled=false}
       }
     }
     el('mcControls').onchange=render
     el('mcAll').onclick=()=>{el('mcStart').value=el('mcEnd').value='';render()}
     render()
   }catch(e){status.textContent=String(e)}
 }
}

// Independent what-if outcomes. No entries are added to either wallet.
namespace ModelReplay {
 const n=(v:number)=>Number.isFinite(v)?v.toLocaleString('vi-VN',{maximumSignificantDigits:6}):'—'
 const when=(v:number)=>v?new Date(v*1000).toLocaleString('vi-VN'):'—'
 const reasons={off:'Tắt mô phỏng',neutral:'Đứng ngoài',spot:'Spot không bán khống',stale:'Phản hồi ngoài thời hạn',cost:'Thiếu chi phí',risk:'Không đạt RR hoặc biên độ',legacy:'Chưa lưu mốc phản hồi'}
 const help='Dùng hướng từ trọng số model, khoảng dừng bằng biên độ trung bình 20 nến và RR của tab tại lúc trả lời. Vào giả định ở giá mở M1 đầu tiên sau phản hồi. CSV dùng nến kế tiếp trong mẫu. Mỗi tín hiệu dùng vốn độc lập, không cộng thành lợi nhuận tài khoản.'
 export async function replay(entry,list,span,read){
   const rows=[]
   let buffer=[],upper=0
   for(const f of list){
     const d=f.trial
     const base={at:f.at,model:f.model,weights:f.weights,side:f.side,trial:d}
     if(!d||d.reason!=='ready'){
       rows.push({...base,status:reasons[d?.reason]||reasons.legacy});continue
     }
     if(d.time<f.at || d.time%60 || d.time-f.at>entry.frame ||
         (d.origin==='current' && !(d.time>d.received&&d.time-d.received<=60)) ||
         !(d.distance>0&&d.rr>0&&Math.abs(f.side)===1)){
       rows.push({...base,status:'Sai mốc kế hoạch'});continue
     }
     const end=Math.min(entry.cutoff,d.time+span)
     if(end<=d.time){rows.push({...base,status:'Chờ nến vào'});continue}
     if(end>upper){
       upper=Math.min(entry.cutoff,f.at+604800,list.at(-1).at+entry.frame+span)
       buffer=await read(f.at,upper)
     }
     const path=buffer.filter(b=>b[0]>=f.at&&b[0]<end)
     const offset=(d.time-f.at)/60
     if(!path[offset]||path.slice(0,offset+1).some((b,i)=>b[0]!==f.at+60*i)){
       rows.push({...base,status:'Thiếu nến trước hoặc tại điểm vào'});continue
     }
     const result=RR.trial(entry.tab,{...d,side:f.side},path.slice(offset),d.rr,end)
     rows.push({...base,...result})
   }
   return rows
 }
 export function stats(groups){
   const key=(x,r)=>JSON.stringify([x.source,x.frame,r.at,r.trial.time,r.trial.origin])
   const settled=groups.map(x=>new Map(x.rows.filter(r=>Number.isFinite(r.r)).map(r=>[key(x,r),r])))
   const common=groups.length>1?[...settled[0].keys()].filter(k=>settled.every(m=>m.has(k))):[]
   return groups.map((g,i)=>{
     const closed=g.rows.filter(r=>Number.isFinite(r.r))
     return {closed:closed.length,total:g.rows.length,wins:closed.filter(r=>r.r>0).length,
        avg:closed.length?closed.reduce((a,r)=>a+r.r,0)/closed.length:null,
        common:common.length,commonAvg:common.length?common.reduce((a,k)=>a+settled[i].get(k).r,0)/common.length:null}
   })
 }
 export function mount(entries,sources,active){
   const host=el('mcTrials')
   const times=[...new Set<number>(sources.flat().map(f=>f.at))].sort((a,b)=>b-a)
   host.innerHTML='<h3>Đối chứng sau phản hồi</h3><p>'+help+'</p>'+
    '<div class="jrBar"><label>Thời gian theo dõi<select id="mtSpan"><option value="3600">1 giờ</option><option value="21600">6 giờ</option><option selected value="86400">24 giờ</option><option value="259200">3 ngày</option></select></label>'+
    '<button class="primary" id="mtRun">Tính từ kho đã lưu</button><button id="mtSave" disabled>Xuất đối chứng JSON</button></div><p role="status" id="mtStatus"></p><div id="mtResults"></div>'
   const run=el('mtRun'),save=el('mtSave'),span=el('mtSpan'),out=el('mtResults'),status=el('mtStatus')
   const valid=()=>active()&&el('mtRun')===run
   run.disabled=!times.length
   const reset=()=>{
     out.replaceChildren();save.disabled=true;save.onclick=null
     status.textContent=times.length?'Dùng '+Math.min(80,times.length)+' mốc mới nhất trong bộ lọc. Chỉ so R chung nếu cùng nguồn, khung, mốc dữ liệu và phút vào.':'Chưa có dự báo model trong khoảng này.'
   }
   reset();span.onchange=reset
   run.onclick=async()=>{
     reset();run.disabled=span.disabled=true
     const groups=[],seconds=+span.value,cut=times[79]||0
     try{
       for(const [i,e] of entries.entries()){
         if(!valid())return
         status.textContent='Đọc kho · '+(i+1)+' / '+entries.length
         const rows=await replay(e,sources[i].filter(f=>f.at>=cut),seconds,async(start,end)=>{
           if(!valid())throw Error('Đã đổi lựa chọn')
           const result=await call('study_window',{key:e.key,scope:e.scope,seq:e.seq,start,end})
           if(result.limit!==e.cutoff)throw Error('Mốc dữ liệu đã đổi. Mở lại So AI.')
           return result.bars
         })
         groups.push({source:e.source,account:e.account,model:e.model,frame:e.frame,scope:e.scope,cutoff:e.cutoff,
           currency:e.tab.currency,capital:e.tab.capital/100,riskPct:e.tab.risk/100,costs:MarketForm.evidence(e.tab),rows})
       }
       if(!valid())return
       const summary=stats(groups)
       status.textContent='Đã đối chứng · '+(summary[0]?.common||0)+' mốc chung đủ kết quả. Chỉ tính R khi xác định được điểm thoát.'
       out.innerHTML=groups.map((g,i)=>{
         const a=summary[i]
         return '<section class="wsCompare"><b>'+safe(g.account)+' · '+safe(g.model)+' · '+Sim.label(g.frame)+'</b>'+
           row('Đã đóng / dự báo',a.closed+' / '+a.total)+row('Lãi / đã đóng',a.wins+' / '+a.closed)+
           row('R trung bình',n(a.avg))+row('R trung bình cùng mốc',n(a.commonAvg))+
           '<details><summary>Chi tiết từng dự báo</summary>'+[...g.rows].reverse().map(r=>
             '<p>'+when(r.at)+' · '+(r.side>0?'Tăng':r.side<0?'Giảm':'Đứng ngoài')+' · '+safe(r.status)+
             (r.trial?'<br>Nhận lúc '+when(r.trial.received)+(r.trial.origin==='csv'?' · CSV':''):'')+
             (r.price!=null?'<br>Vào '+when(r.trial.time)+' · Giá '+n(r.price)+' · SL '+n(r.stop)+' · TP '+n(r.target)+' · Lượng '+n(r.amount):'')+
             (r.end?'<br>Thoát '+when(r.end)+' · Ròng '+n(r.net)+' '+safe(g.currency)+' · '+n(r.r)+'R':'')+'</p>').join('')+'</details></section>'
       }).join('')
       save.disabled=false
       save.onclick=async()=>{
         save.disabled=true
         try{
           const body=JSON.stringify({schema:'TRACE-model-replay-1',seconds,help,groups,summary})
           const result=await call('save',{ext:'json',body})
           if(valid())status.textContent='Đã lưu '+result.path
         }catch(e){status.textContent=String(e)}finally{save.disabled=false}
       }
     }catch(e){if(valid())status.textContent=String(e)}
     finally{if(valid())run.disabled=span.disabled=false}
   }
 }
}
