namespace Workspace {
 type Tab=Sim.Tab
 type Space={tabs:Tab[],closed:Tab[],active:string|null,revision:number}
 const products={spot:'Binance Spot',futures:'Binance Futures USDⓈ-M · Vĩnh cửu',metal:'Exness · Kim loại',forex:'Exness · Forex'}
 const money=(x:number)=>x.toLocaleString('vi-VN',{maximumFractionDigits:6})
 const time=(x:number)=>new Date(x*1000).toLocaleString('vi-VN')
 let w:Space, quota=0,used=0,serial=0,visible=false,seen=false
 const history=new Map<string,Sim.Candle[]>()
 const notices=new Map<string,string>()
 const historyNotes=new Map<string,string>()

 const all=()=>[...w.tabs,...w.closed]
 const option=(v,title,on=false)=>'<option value="'+safe(v)+'" '+(on?'selected':'')+'>'+safe(title)+'</option>'
 const fields=['product','symbol','frame','capital','risk','shared','rr','rrMode','notify','paper']
 const input=(key)=>el('ws-'+key)
 const choice=(key,title,options)=>'<label>'+title+'<select id="ws-'+key+'">'+options+'</select></label>'
 const number=(key,title,v)=>'<label>'+title+'<input required type="number" step="0.01" min="0.01" id="ws-'+key+'" value="'+v+'"></label>'
 function update(v){w=v.space;quota=v.quota;used=v.used;Live.sync(w.tabs)}
 async function write(action:string,args:any={},revision=w.revision){
   const data=await call('space',{revision,action,...args})
   update(data);el('panel').close()
   await draw()
 }
 const instrument=(x:Tab)=>x.product+'-'+x.symbol
 const account=(x:Tab)=>'TK '+String(x.account||1).padStart(2,'0')
 const peersOf=(x:Tab)=>w.tabs.filter(y=>instrument(y)===instrument(x)&&(x.venue!=='Exness'||(x.apiSlot??1)===(y.apiSlot??1)))
 const titleAI=(x:Tab)=>ReviewAI.modes[x.advisor||'off']
 function edit(t?:Tab,copy=false,initial='spot'){
   const accounts=Array.from({length:99},(_,i)=>i+1)
   const next=copy?accounts.find(n=>!all().some(x=>instrument(x)===instrument(t)&&(x.account||1)===n)):t?.account||1
   if(!next){toast('Đã dùng hết 99 tài khoản cho cặp này.');return}
   const rev=w.revision
   modal(copy?'Thêm AI · '+t.symbol:t?'Cài đặt · '+t.symbol:'Thêm tab giao dịch',
     '<form id="wsForm"><div class="wsGrid">'+
     choice('product','Sản phẩm',Object.entries(products).map(([k,v])=>option(k,v,k===(t?.product||initial))).join(''))+
     choice('account','Tài khoản mô phỏng',accounts.map(n=>option(n,'TK '+String(n).padStart(2,'0'),n===next)).join(''))+
     MarketForm.profileFields()+MarketForm.pairFields(t)+
     choice('advisor','AI của tab',ReviewAI.single().map(([k,v])=>option(k,v,k===(copy?'off':t?.advisor||'off'))).join(''))+
     choice('shared','Phân bổ vốn',option('private','Vốn riêng')+option('shared','Chung theo TK và đồng tiền',!copy&&t?.shared))+
     MarketForm.capitalFields(t)+
     number('risk','Rủi ro tối đa mỗi lệnh (%)',t?t.risk/100:'')+
     choice('frame','Khung chính',Sim.frames.map(n=>option(n,Sim.label(n),n===(t?.frame||900))).join(''))+
     choice('rrMode','Lợi nhuận / rủi ro',option('fixed','RR cố định')+option('minimum','RR tối thiểu',t?.rrMode==='minimum')+option('auto','AI đề xuất',t?.rrMode==='auto'))+
     number('rr','RR · 1 trên',t?.rr?t.rr/100:'')+MarketForm.costFields(t)+'</div>'+
     '<p id="wsHint"></p><label><input id="ws-paper" type="checkbox" '+(t?.paper?'checked':'')+'> Mô phỏng tự động khi phát lại</label><br>'+
     '<label><input id="ws-notify" type="checkbox" '+(t?.notify?'checked':'')+'> Cho phép nhắc cơ hội khi có nguồn đã kiểm chứng</label>'+
     '<br><label><input id="ws-alert" type="checkbox" '+(t?.researchAlerts?'checked':'')+'> Nhắc trong app khi có hướng mô phỏng mới trên nến vừa đóng. Bỏ qua khung phụ đến M5.</label>'+
     '<p>Đổi phí, đòn bẩy hoặc cấu hình rủi ro sẽ mở sổ nghiên cứu mới, giữ lại nến. Mỗi tài khoản chỉ mở một tab cho cùng cặp và sản phẩm. Mỗi sổ có thể gắn một API sàn cho cặp này. Giá Exness tách theo API. Lưu cấu hình không gọi AI.</p><p class="wsError" role="alert" id="wsError"></p><button class="primary">Lưu tab</button></form>')
   input('product').disabled=input('symbol').disabled=!!t
   input('account').disabled=!!t&&!copy
   input('risk').max=100;input('capital').max=9e13;input('rr').max=1000
   const populate=MarketForm.attach(t,copy,w.tabs)
   el('wsForm').onsubmit=async e=>{
     e.preventDefault()
     const tab:any={}
     for(const k of fields)tab[k]=input(k).value
     tab.shared=tab.shared==='shared';tab.symbol=tab.symbol.toUpperCase()
     for(const k of ['paper','notify'])tab[k]=input(k).checked
     for(const k of ['capital','risk','rr'])tab[k]=Math.round(+tab[k]*100)
     tab.researchAlerts=el('ws-alert').checked
     try{populate(tab)}catch(e){set('wsError',String(e));return}
     if(tab.rrMode==='auto')tab.rr=null
     tab.frame=+tab.frame
     tab.account=+input('account').value
     const mode=input('advisor').value
     const args={tab,mode,create:!t||copy,consent:'ADVISOR',autoLocal:!copy&&mode===t?.advisor&&!!t?.autoLocal}
     const key=instrument(tab)+(tab.account===1?'':'~'+tab.account)
     const old=all().find(x=>x.key===key)
     if(args.create&&old){set('wsError',account(old)+' đã có tab này. Chọn tài khoản khác hoặc mở lại tab đã đóng.');return}
     const market=['spot','futures'].includes(tab.product)?'crypto':tab.product
     const existing=[...new Map(all().filter(x=>x.market===market).map(x=>[instrument(x),x])).values()]
     try{
       if(!existing.some(x=>instrument(x)===instrument(tab))&&existing.length>=3){
         modal('Đã có '+existing.length+' cặp trong thị trường này',
          '<p>Đang dùng '+money(used/1e9)+' / '+money(quota/1e9)+' GB. Chọn giữ thêm hoặc thay một cặp. Chỉ xóa nến M1 và cấu hình của cặp được thay.</p>'+
          '<button class="primary" id="wsKeep">Giữ tất cả và thêm '+safe(tab.symbol)+'</button>'+
          existing.filter(x=>all().filter(y=>instrument(y)===instrument(x)).length===1).map(x=>'<p><button data-replace="'+x.key+'">Thay '+x.symbol+' · '+products[x.product]+' · '+x.count+' nến</button></p>').join('')+
          '<button id="wsCancel">Hủy</button>')
         el('wsKeep').disabled=used+65536>=quota
         bind('wsCancel',()=>el('panel').close())
         bind('wsKeep',()=>write('save',{...args,keep:true},rev))
         el('content').querySelectorAll('[data-replace]').forEach(b=>b.onclick=()=>remove(b.dataset.replace,rev,args))
       }else await write('save',args,rev)
     }catch(err){set('wsError',String(err))}
   }
 }
 function remove(key:string,rev:number,tab?:any){
   modal('Xác nhận xóa '+key,'<p>Xóa cấu hình tab. Chỉ xóa nến M1 khi không còn tab nào khác của cặp này, kể cả tab đã đóng. Giữ nguyên kho nghiên cứu và sổ đã kiểm chứng.</p><button id="wsDelete">Xóa '+key+'</button> <button id="wsStop">Hủy</button>')
   bind('wsStop',()=>el('panel').close())
   bind('wsDelete',()=>tab?write('save',{...tab,replace:key,confirm:'REMOVE_HISTORY'},rev):write('forget',{key,confirm:'REMOVE_CLOSED'},rev))
 }
 function load(t:Tab){
   const rev=w.revision
   modal('Nhập lịch sử · '+t.symbol,'<p>Chọn CSV chứa nến M1 đã đóng của '+products[t.product]+' · '+t.symbol+'. Mỗi dòng gồm mã, giây Unix UTC đầu phút, mở, cao, thấp, đóng. Dùng dấu phẩy tách cột, dấu chấm thập phân.</p><code>symbol,time,open,high,low,close</code><p>Tối đa 50.000 nến mỗi cặp trong chế độ phát lại. Tất cả tài khoản của cùng sản phẩm và mã sẽ nhận nến này. Dữ liệu nhập tay chỉ dùng thử, không xác nhận nguồn hay hiệu quả.</p><input type="file" accept=".csv" id="wsCSV"><p role="alert" id="wsImportError"></p>')
   el('wsCSV').onchange=async e=>{
     try{
       const file=e.target.files[0];if(!file)return
       if(file.size>10e6)throw Error('Tệp quá lớn')
       const lines=(await file.text()).trim().split(/\r?\n/)
       if(lines[0].trim().toLowerCase()==='symbol,time,open,high,low,close')lines.shift()
       const bars=lines.map((line,i)=>{
         const [symbol,...values]=line.trim().split(',')
         if(symbol!==t.symbol||values.length!==5||values.some(v=>!/^\d+(\.\d+)?$/.test(v))||(+values[0]+60)*1000>Date.now())throw Error('Sai mã, thời gian hoặc giá ở dòng dữ liệu '+(i+1))
         return values.map(Number)
       })
       await write('import',{key:t.key,bars},rev)
     }catch(err){if(el('wsImportError'))set('wsImportError',String(err))}
   }
 }
 function results(trades:Sim.Trade[],caption:string){
   const closed=trades.filter(x=>x.end)
   const pnl=closed.reduce((s,x)=>s+x.pnl,0)
   return '<h3>'+caption+'</h3><p>'+trades.length+' lệnh · '+closed.length+' đã đóng · '+closed.filter(x=>x.pnl>0).length+' thắng · '+money(pnl)+' sau chi phí đã nhập</p>'+
   (trades.length?'<div class="wsRecords">'+[...trades].reverse().slice(0,100).map(p=>'<div class="row"><span>'+time(p.time)+' · '+(p.side===1?'Mua':'Bán khống')+' '+money(p.qty)+' × '+money(p.entry)+(p.tab.short?' · ký quỹ ≈ '+money(Sim.margin(p.tab,p.entry,p.qty))+' '+p.tab.currency+(p.carry?' · qua kỳ '+money(p.carry):'')+(p.warned?' · cảnh báo ký quỹ':''):'')+'</span><i></i>SL '+money(p.stop)+' · TP '+money(p.target)+' <b>'+p.status+' '+(p.end?money(p.pnl):'')+'</b></div>').join('')+'</div>':'')
 }
 function toggle(t:Tab){
   const rev=w.revision
   if(t.online)return write('online',{key:t.key,enabled:false},rev)
   const ex=t.venue==='Exness'
   if(ex&&t.apiSlot===0){toast('Gắn API Exness trong Cài đặt cặp trước khi bật.');return}
   const days=ex?[7,30,90,180,365]:[7,30,90,180,365,730]
   const windows=[5,60,360,1440,...days.map(n=>n*1440)]
   const range=n=>n===5?'5 phút · thử nhanh':n<1440?n/60+' giờ':n/1440+' ngày'
   const help=ex?'Chỉ tài khoản Exness Demo đã được phép đọc miễn phí. TRACE-Vault ký yêu cầu trên Mac, tải nến Bid của đúng mã. Không có khối lượng mua/bán chủ động. Phiên nghỉ và dữ liệu thiếu để trống. Khi có lỗi, TRACE dừng đồng bộ Exness.':'Nến Binance công khai đã đóng, không dùng khóa tài khoản.'
   modal('Bật '+products[t.product]+' · '+t.symbol,'<p>'+MarketForm.apiLabel(t)+' · '+help+'</p>'+
     (t.reviewFrom?'<p>Tiếp tục đọc lịch sử từ '+time(t.reviewFrom)+'.</p>':
       '<label>'+(t.next?'Dữ liệu khi mở lại':'Lịch sử ban đầu')+'<select id="wsDays">'+(t.next?option(0,'Tiếp tục sổ hiện tại',true):'')+
       (t.product==='futures'&&!t.download?option(-1,'Toàn bộ lịch sử USDⓈ-M · tải nền và đồng bộ M1'):'')+
       windows.filter(n=>!t.next||n>5).map(n=>option(n,(t.next?'Nghiên cứu lại · ':'')+range(n),!t.next&&n===5)).join('')+'</select></label>'+
       (t.next?'<p id="wsNewReview" hidden>Đọc lại nến đã lưu và tải phần trước đó nếu thiếu. Bắt đầu sổ nghiên cứu mới ở tab này, không chuyển vị thế hay kết quả cũ. Hãy xuất kết quả cũ trước nếu cần so sánh. Các tài khoản khác giữ nguyên.</p>':'<p>5 phút chỉ để kiểm tra. Có thể tắt rồi bật lại đồng bộ để chọn lịch sử dài hơn. Biểu đồ hiển thị tối đa 50.000 nến M1 gần nhất.</p>'))+
     '<p>Lưu trên Mac, tự bù khi mở lại. Spot và Futures có kho riêng. Tab Binance đang xem đọc thêm bảng giá, độ sâu và khớp gần nhất khoảng 15 giây một lần. Giá Exness tách theo API. AI chỉ chạy tự động nếu bật riêng. Đóng tab hoặc tắt đồng bộ để dừng tab đó. Không đặt lệnh.</p><button class="primary" id="wsConsent">Bật và lưu nến M1</button>')
   if(t.next&&!t.reviewFrom)el('wsDays').onchange=()=>{
      const fresh=+el('wsDays').value>0
      el('wsNewReview').hidden=!fresh
      set('wsConsent',fresh?'Bật và bắt đầu sổ nghiên cứu mới':'Bật và lưu nến M1')
   }
   bind('wsConsent',()=>{
      const archive=!t.reviewFrom&&el('wsDays').value==='-1'&&t.product==='futures'
      const n=t.reviewFrom?0:archive?(t.next?0:5):+el('wsDays').value
      const extend=!!t.next&&n>0
      notices.delete(t.key);historyNotes.delete(t.key)
      return write('online',{key:t.key,enabled:true,allHistory:archive,extend,confirm:extend?'NEW_REVIEW':undefined,days:n>1440?n/1440:undefined,minutes:n>0&&n<=1440?n:undefined,consent:ex?'EXNESS_DEMO_BID_M1':t.product==='spot'?'PUBLIC_M1':'PUBLIC_UM_M1'},rev)
   })
 }
 function outlook(t:Tab,rows:Sim.Candle[]){
   const views=[t.frame,...Sim.frames.filter(n=>n!==t.frame&&n>=60)].map(frame=>{
     const candles=Sim.aggregate(rows,frame)
     const end=candles.at(-1)?.[0]+frame
     const idea=Sim.infer({...t,frame},candles)
     const state=idea.status==='short'?'Thiếu lịch sử':idea.side>0?'Kịch bản mua':idea.side<0?'Kịch bản bán khống':'Đứng ngoài'
     const stale=end&&(Date.now()/1000-end>=frame||!t.online)
     const label=state+(idea.n?' · '+idea.n+' mẫu':'')
     const levels=idea.side?'<div class="wsLevels">'+row('Giá đóng tham chiếu',money(idea.entry))+row('Dừng lỗ',money(idea.stop))+row('Chốt lời',money(idea.target))+row('RR','1 : '+money(idea.rr))+row('Lượng tối đa theo vốn ban đầu',money(idea.qty))+MarketForm.marginLabel(t,idea.entry,idea.qty)+'</div>':''
     return '<details '+(frame===t.frame?'open':'')+'><summary>'+Sim.label(frame)+' · '+label+'</summary>'+
       (end?'<p>'+time(end)+(stale?' · Lịch sử':' · Nến đã đóng')+'</p>':'')+levels+'</details>'
   })
   return '<small>NGHIÊN CỨU TẠI MÁY · CHƯA KIỂM CHỨNG</small><h2>Đối chiếu tình huống tương tự</h2><p>So 20 nến gần nhất với các đoạn trước đó theo động lượng, vị trí giá, xu hướng và tỷ lệ mua nếu có. Quan sát 4 nến tiếp theo của từng mẫu cũ. Giá tham chiếu và lượng lý thuyết tính theo chi phí đã khai báo, chưa xét vị thế khác hay thanh khoản. Kết quả tách khỏi sổ phát lại bên dưới.</p>'+views[0]+'<details><summary>Xem các khung khác</summary>'+views.slice(1).join('')+'</details>'
 }
 function run(t:Tab,study:any){
   const rows=history.get(t.key)||[]
   Pulse.mount(t,rows)
   const candles=Sim.aggregate(rows,t.frame)
   const studies=(t.indicators||[]).filter(x=>Object.hasOwn(catalog,x.k)&&((t.next&&t.venue==='Binance')||!needsVolume(x.k)))
   const rev=w.revision
   const saveChart=(indicators)=>write('chart',{key:t.key,indicators},rev)
   void ChartDesk.mount(t,rows,studies,study.state.decision,rev,saveChart)
   el('wsLayers').innerHTML=studies.map(({k,n},i)=>'<button data-layer="'+i+'" title="Bỏ chỉ báo">'+safe(k)+' '+n+' ×</button>').join('')
   el('wsLayers').querySelectorAll('[data-layer]').forEach(b=>b.onclick=()=>saveChart(studies.filter((_,i)=>i!==+b.dataset.layer)))
   el('wsStudy').onchange=()=>{
     const k=el('wsStudy').value
     el('wsStudy').value=''
     if(!k)return
     modal('Thêm chỉ báo · '+k,'<p>'+safe(catalog[k])+'</p><label>Chu kỳ (một số chỉ báo có kỳ cố định) <input type="number" id="wsPeriod" value="20" min="2" max="200"></label><p id="layerError" role="alert"></p><button class="primary" id="wsLayerAdd">Thêm vào biểu đồ</button>')
     bind('wsLayerAdd',async()=>{
       const n=+el('wsPeriod').value
       try{await saveChart([...studies,{k,n}])}catch(e){set('layerError',String(e))}
     })
   }
   el('wsOutlook').innerHTML=outlook(t,rows)
   const peers=w.tabs.filter(x=>x.wallet===t.wallet&&x.paper)
   const signals=(tabs:Tab[])=>tabs.flatMap(x=>Sim.ideas(x,Sim.aggregate(history.get(x.key)||[],x.frame)))
   const main=Sim.replay(t.capital/100,history,signals(peers)).filter(x=>x.tab.key===t.key)
   set('wsCount',ChartDesk.archiveEnd(t,rows)?'Lịch sử chỉ dùng để xem và nghiên cứu · chờ nến mới cho mô phỏng':rows.length+' nến M1 gần nhất cho mô phỏng'+(t.next&&t.venue==='Exness'?' · Bid'+(rows.length?' · Nến cuối '+time(rows.at(-1)[0]):'') :''))
   const frames=Sim.frames.filter(n=>n>=60&&n!==t.frame)
   const extra=frames.map(frame=>{
     const sub={...t,frame}
     return {frame,orders:Sim.replay(t.capital/100,history,signals([sub]))}
   }).filter(x=>x.orders.length)
   el('wsBooks').innerHTML=(t.paper?results(main,'Khung chính · '+Sim.label(t.frame)):'<p>Đang tắt mô phỏng tự động.</p>')+
    extra.map(x=>'<details><summary>Sổ đối chứng · '+Sim.label(x.frame)+' · '+x.orders.length+' lệnh</summary>'+results(x.orders,'Vốn độc lập')+'</details>').join('')+
    '<details><summary>Sổ cá nhân · Chọn tín hiệu để thử riêng</summary><div id="wsManual"></div><div id="wsOwn"></div></details>'
   const available=signals([{...t,paper:true}])
   const personal=available.slice(-100)
   const picks=new Set<number>(study.personal?.picks||[])
   let version=study.personal?.version||0
   el('wsManual').innerHTML=personal.map((s,i)=>'<label><input type="checkbox" '+(picks.has(s.time)?'checked':'')+' value="'+i+'">'+time(s.time)+' · '+(s.side===1?'Mua':'Bán khống')+' · RR 1:'+money(s.rr)+'</label>').join('')||'<p>Chưa có tín hiệu mẫu.</p>'
   const own=el('wsOwn'),manual=el('wsManual')
   const render=()=>{
      const selected=available.filter(x=>picks.has(x.time))
      own.innerHTML=results(Sim.replay(t.capital/100,history,selected),'Sổ cá nhân · '+picks.size+' mốc đã lưu')+
       (selected.length<picks.size?'<p>'+(picks.size-selected.length)+' mốc ngoài lịch sử hiện có. Chưa cộng vào kết quả.</p>':'')
   }
   manual.onchange=async e=>{
      const box=e.target,item=personal[+box.value]
      if(!item)return
      const boxes=manual.querySelectorAll('input')
      boxes.forEach(x=>x.disabled=true)
      if(box.checked)picks.add(item.time);else picks.delete(item.time)
      try{
         const v=await call('study_picks',{key:t.key,stamp:study.stamp,version,picks:Array.from(picks).sort((a,b)=>a-b)})
         version=v.version;render()
      }catch(e){
         if(box.checked)picks.delete(item.time);else picks.add(item.time)
         box.checked=!box.checked;toast(String(e))
      }finally{boxes.forEach(x=>x.disabled=false)}
   }
   render()
 }
 const researchByTab=new Map<string,{scope:string,bars:number}>()
 export function showProgress(event:any){
   if(event.progress)researchByTab.set(event.key,{scope:event.scope,bars:event.progress.bars})
   else if(event.ready||event.error)researchByTab.delete(event.key)
   if(visible)progress()
 }
 function progress(){
   const host=el('wsDownloads')
   if(!host||!w)return
   const active=w.tabs.filter(t=>t.download)
   host.hidden=!active.length
   host.innerHTML=active.map(t=>{
     const d=t.download,s=d.segments[d.part]
     const partial=researchByTab.get(t.key)
     const prefix=partial?.scope==='study-'+t.key+'-'+(t.study||0)?'<br><small>Đã nghiên cứu '+money(partial.bars)+' nến '+Sim.label(t.frame)+' · lịch sử</small>':'' 
     const end=t.product==='futures'&&t.symbol==='BTCUSDT'?ChartDesk.archiveEnd(t,[]):0
     const caughtUp=end>0&&end>=Math.floor(Date.now()/86400000)*86400
     const label=d.error?safe(d.error)+(t.product==='futures'?' Tắt và bật lại đồng bộ để tiếp tục.':' Bấm Kho dữ liệu để thử lại.'):t.online&&caughtUp?'Đã lưu đến '+time(end)+' · chờ nối trực tiếp':d.done?(d.missing?'Đã quét xong, có khung thiếu dữ liệu':'Đã tải xong lịch sử'):
      !t.online?'Đã tạm dừng lịch sử':historyNotes.has(t.key)?safe(historyNotes.get(t.key)):s?'Đang tải '+Sim.label(s.step)+(s.last?' đến '+time(s.last):' · chờ dữ liệu'):'Đang kiểm tra'
     const live=!t.online?(t.sourceError?safe(t.sourceError):'Đã tắt đồng bộ'):t.latestBar?'M1 đóng lúc '+time(t.latestBar):end?'Chỉ xem lịch sử':'Chờ nến M1 mới'
     const status=notices.get(t.key)
     return '<div><b>'+products[t.product]+' · '+t.symbol+'</b>'+(t.online?'<span class="liveMini" data-live="'+safe(Live.key(t))+'"></span>':'')+'　'+label+' · '+money(d.rows)+' nến lịch sử'+(d.prefixMissing?' · thiếu 09–12/2019':'')+(d.rejected?' · '+money(d.rejected)+' nến cách ly':'')+'<br><small>'+live+(t.online?(t.latestBar&&Date.now()/1000-t.latestBar<150?' · Tự đồng bộ':status||!t.latestBar?'':' · Chưa xác nhận M1 mới'):'')+(t.online&&status?' · '+safe(status):'')+'</small>'+prefix+'</div>'
   }).join('')
 }
 function downloads(){
   const pairs=[['spot','BTCUSDT'],['metal','XAUUSD']]
   const um=w.tabs.filter(t=>t.product==='futures'&&t.symbol==='BTCUSDT')
   const info=um.map(t=>{
     const stored=t.download?.segments?.[0]?.last
     const through=stored?time(stored+60):'chưa có'
     return '<p><b>BTCUSDT · '+account(t)+'</b> · '+(t.online?'Bật đồng bộ':'Tạm dừng')+'<br>Lịch sử M1 đến '+through+' · '+money(t.download?.rows||0)+' nến'+(t.download?.prefixMissing?' · thiếu 09–12/2019':'')+'<br>M1 trực tiếp · '+(t.latestBar?time(t.latestBar):'chưa nhận nến')+(t.online&&notices.get(t.key)?' · '+safe(notices.get(t.key)):'')+'</p>'
   }).join('')
   modal('Kho dữ liệu thị trường','<p>Tải lịch sử và đồng bộ nến M1 đã đóng. Dữ liệu nằm trên Mac theo sàn và cặp. Thoát app sẽ tạm dừng, mở lại để tiếp tục. Đóng tab sẽ tắt đồng bộ của tab đó.</p>'+
    '<p>BTCUSDT dùng Binance Spot công khai từ nến M1 đầu tiên. XAUUSD dùng giá Bid Exness Demo, ưu tiên M1, phần cũ lưu riêng M5, M15 và H1 theo giới hạn sàn. Thời gian nghỉ được để trống. Nến cũ chỉ lưu vào kho, không phát tín hiệu trực tiếp.</p>'+
    pairs.map(([product,symbol])=>{
      const t=w.tabs.find(t=>t.key===product+'-'+symbol)
      return '<p>'+products[product]+' · '+symbol+' · '+(t?account(t):'Tạo tab M15 chỉ theo dõi')+(t?.download?' · '+money(t.download.rows)+' nến lịch sử':'')+'</p>'
    }).join('')+
    '<button class="primary" id="wsBoth">Tải lịch sử và đồng bộ hai cặp</button><p role="status" id="wsBothStatus"></p>'+
    (info?'<h3>Binance Futures USDⓈ-M · Vĩnh cửu</h3>'+info+'<p>Kho Futures tách riêng khỏi Spot. Khi chưa có nến trực tiếp đầu tiên, TRACE tiếp tục kiểm tra tệp lịch sử sau mỗi ngày UTC nếu đã bật tải toàn bộ. Có thể diễn tập trên kho đã lưu.</p>'+(um.some(t=>t.online)?'<button id="wsCheckFutures">Mở kiểm tra kết nối Futures</button>':''):''))
   if(el('wsCheckFutures'))bind('wsCheckFutures',()=>{el('panel').close();quick()})
   bind('wsBoth',async()=>{
     const btn=el('wsBoth'),status=el('wsBothStatus')
     btn.disabled=true
     try{
       update(await call('space_read'))
       for(const [product,symbol] of pairs){
         const key=product+'-'+symbol
         if(w.closed.some(t=>t.key===key))throw Error('Mở lại tab '+symbol+' trước.')
         let t=w.tabs.find(t=>t.key===key)
         if(!t){
           update(await call('space',{action:'save',revision:w.revision,create:true,mode:'off',consent:'ADVISOR',tab:{
             product,symbol,...(product==='spot'?{feeBp:10,sellBp:10,feeOrigin:'spotSchedule'}:{}),apiSlot:product==='spot'?0:1,account:1,frame:900,shared:false,capital:1000000,risk:100,rrMode:'auto',rr:null,notify:false,paper:false
           }}))
           t=w.tabs.find(t=>t.key===key)
         }
         if(t.online&&t.download&&!t.download.error)continue
         update(await call('space',{action:'online',revision:w.revision,key,enabled:true,minutes:5,allHistory:true,consent:product==='spot'?'PUBLIC_M1':'EXNESS_DEMO_BID_M1'}))
       }
       el('panel').close()
       await draw()
     }catch(e){status.textContent=String(e);btn.disabled=false}
   })
 }
 ;(window as any).traceDownloadRefresh=async()=>{
   update(await call('space_read'))
   progress()
 }
 function quick(){
   modal('Kiểm tra nhanh','<p>Chạy từng phép thử độc lập. Không lưu nến và không đặt lệnh. Binance công khai và Ollama không cần khóa sàn.</p>'+
     (w.tabs.some(x=>x.product==='futures'&&x.symbol==='BTCUSDT'&&x.online)?'<h3>Binance Futures USDⓈ-M · BTCUSDT</h3><button id="probeUM">Thử lại Futures · 5 nến M1</button><p id="umResult" role="status">Chỉ kiểm tra kết nối, không thay đổi kho hoặc sổ.</p>':'')+
     '<h3>Binance Spot · BTCUSDT</h3><button id="probeBTC">Tải 5 nến M1 vừa đóng</button><p role="status" id="btcResult"></p>'+
     '<h3>Khóa API · Binance và Exness</h3><p>Binance Spot dùng dữ liệu công khai kể cả khi máy chủ tài khoản không phản hồi. Tiện ích bên dưới kiểm tra API 01. Để thêm hoặc chọn API khác, mở Cài đặt cặp. Danh mục và báo giá Exness sử dụng khóa đã chọn. Có thể bật nến Bid trên từng tab Exness.</p><button id="wsVault">Mở TRACE-Vault</button><p id="vaultResult" role="status"></p>'+
     '<h3>ChatGPT Login · Codex trên Mac</h3><p>Chỉ gửi thống kê từ 60 nến giả, dùng hạn mức Codex của anh.</p><button id="quickChat">Gửi mẫu giả tới ChatGPT một lần</button><p id="chatStatus" role="status"></p>'+
     '<h3>Thử chat riêng</h3><p>Hai nến giả TESTUSDT, giá đóng mới nhất là 7. Không gửi dữ liệu tab. ChatGPT dùng hạn mức Codex.</p><button id="testLocalChat">Chat thử với Ollama</button> <button id="testLoginChat">Chat thử với ChatGPT</button><p role="status" id="dialogResult"></p>'+
     '<h3>Ollama · Qwen 27B MLX</h3><button id="quickBench">Thử ba tình huống giả lập</button><p id="quickStatus" role="status"></p>')
   for(const engine of ['local','codex']){
     const local=el('testLocalChat'),login=el('testLoginChat'),out=el('dialogResult')
     ;(engine==='local'?local:login).onclick=async()=>{
       local.disabled=login.disabled=true
       out.textContent='Đang hỏi bằng hai nến giả…'
       try{
         const reply=await call('tab_chat',{sample:true,engine,consent:'CHAT_ONCE'})
         out.textContent=(engine==='local'?'Qwen':'ChatGPT')+' trả lời · '+reply.answer
       }catch(e){out.textContent=String(e)}
       finally{local.disabled=login.disabled=false}
     }
   }
   bind('quickChat',async()=>{
     const btn=el('quickChat'),target=el('chatStatus')
     btn.disabled=true
     target.textContent='Đang thử bằng dữ liệu giả…'
     try{
       const m=(await call('advisor_bench',{engine:'codex',consent:'CHATGPT_ONCE'})).rows[0]
       target.textContent='Đã nhận và kiểm tra trọng số '+m.weights.join(', ')+' · '+m.ms+' ms'
     }catch(e){target.textContent=String(e)}
     finally{btn.disabled=false}
   })
   bind('wsVault',async()=>{
     const target=el('vaultResult')
     try{await call('open_market_vault');target.textContent='Chọn phép thử trong cửa sổ Khóa và kết nối.'}
     catch(e){target.textContent=String(e)}
   })
   const test=(button:string,result:string,product:string)=>{
   const b=el(button),out=el(result)
   if(!b)return
   bind(button,async()=>{
     b.disabled=true;out.textContent=product==='futures'?'Đang thử 5 nến M1 qua HTTPS. Nếu mất kết nối sẽ kiểm tra riêng báo giá WebSocket…':'Đang kiểm tra 5 phút đã đóng…'
     try{
       const r=await call('probe_binance',{product})
       if(r.ws){
         const quotes=[r.ticker?'Khớp gần nhất '+money(r.ticker)+' USDT':'',r.mark?'Mark '+money(r.mark)+' USDT':''].filter(Boolean)
         out.textContent=r.cause+'. WebSocket có báo giá · '+quotes.join(' · ')+'. Chưa xác minh 5 nến M1. Không ghi vào sổ.'
         return
       }
       out.textContent=r.bars+'/5 nến liên tục · '+time(r.start)+' → '+time(r.end)+' · Đóng '+money(r.close)+' USDT'
     }catch(e){out.textContent=String(e)}
     finally{b.disabled=false}
   })
   }
   test('probeBTC','btcResult','spot')
   test('probeUM','umResult','futures')
   ReviewAI.bindBenchmark('quickBench','quickStatus')
 }
 function guide(){
   modal('Dùng TRACE trên Mac','<h3>1 · Mở một cặp</h3><p>Chọn sản phẩm rồi chọn cặp trong danh mục sàn. Đọc phí từ khóa đã lưu và đo trượt giá trên báo giá hiện tại. Nếu vốn khác đồng định giá, nhập tỷ giá mô phỏng. Đặt vốn ảo, phần vốn tối đa có thể mất mỗi lệnh theo kế hoạch, khung chính và RR. Giá có thể nhảy qua điểm dừng.</p>'+
    '<p>Trong Thêm tab hoặc Cài đặt cặp, chọn tài khoản API của sàn hoặc bấm ＋ Thêm API. Dán khóa chỉ đọc trong TRACE-Vault rồi lưu tab. Mỗi sàn đánh số riêng. API 01 dùng khóa đã lưu từ trước. Đổi API sẽ xóa các ô chi phí cũ trong biểu mẫu. Dùng tab mới nếu muốn đổi tài khoản Exness sau khi đã tải giá.</p>'+
    '<h3>2 · Chọn dữ liệu</h3><p>Với Binance Spot hoặc Futures, bật đồng bộ M1 riêng từng tab. Vàng và Forex dùng Exness Demo Bid hoặc CSV M1 riêng biệt. Nến M1 không hỗ trợ phân tích khung giây. Đổi tab vẫn giữ đồng bộ, đóng tab sẽ tắt. Muốn đọc khoảng dài hơn, tắt rồi bật đồng bộ và chọn Nghiên cứu lại. Lựa chọn này mở sổ mới riêng cho tab đó.</p>'+
    '<h3>3 · Xem phân tích</h3><p>Hoạt động AI hiển thị kịch bản thử và hai sổ giả lập. Sổ cá nhân ở cuối trang cho phép chọn tín hiệu từ chiến lược đối chứng. Các kết quả dùng nhiều giả định và chỉ phục vụ nghiên cứu.</p>'+
    '<h3>4 · Tự so sánh model khi sẵn sàng</h3><p>Bấm Thêm AI để mở cùng cặp với tài khoản khác. Chọn AI ở từng tab và bật đồng bộ riêng nếu cần. Dùng CSV để giữ cùng một mốc. Bấm So sánh để xem các dự báo có cùng thời điểm. Dùng cùng cặp, khung, cấu hình và thêm nến mới sau khi nhận đủ phản hồi. TRACE chỉ chấm đề xuất đầu tiên cho từng chế độ. Bấm Xuất kết quả thử AI để lưu JSON trên Mac.</p><h3>5 · Theo dõi và gửi kết quả</h3><p>Bật nhắc mô phỏng trong Cài đặt cặp để nhận Thông báo. Mở Nhật ký mô phỏng, chọn khung và lọc Nến vừa đóng để tách kết quả mới khỏi lịch sử. Bấm Xuất kết quả JSON để lưu tất cả bản ghi đã lọc. Nếu có nhiều phần, gửi đủ các tệp của cùng lượt xuất.</p>'+
    '<p>OpenAI, Claude và DeepSeek dùng khóa API sau khi đặt ngân sách. Chọn ChatGPT Login · Codex trên Mac để gửi một gói thống kê mỗi lần bấm. ChatGPT cũng có chế độ thủ công như Claude Code và Antigravity. Ollama dùng Qwen 27B trên máy.</p><button id="guideBench">Thử Ollama bằng dữ liệu giả</button><p id="guideStatus" role="status"></p>')
   ReviewAI.bindBenchmark('guideBench','guideStatus')
 }
 async function draw(){
   const token=++serial
   Pulse.stop()
   ChartDesk.destroy()
   if(!visible)return
   const t=w.tabs.find(x=>x.key===w.active)
   TabChat.follow(t)
   const view=el('workspace')
   set('state',w.tabs.length+' tab · '+new Set(w.tabs.filter(x=>x.online).map(instrument)).size+' cặp bật đồng bộ')
   view.innerHTML='<div class="row wsTabs">'+w.tabs.map(x=>'<button data-tab="'+x.key+'" class="'+(x===t?'on':'')+'">'+x.symbol+' · '+Sim.label(x.frame)+' · '+account(x)+'<small>'+products[x.product]+' / '+safe(titleAI(x))+'</small></button>').join('')+'<button id="wsAdd">＋ Thêm tab</button><button id="wsFutures">＋ Futures USDⓈ-M</button><i></i><button id="wsDownloadsOpen">Kho dữ liệu</button><button id="wsInbox">Thông báo</button><button id="wsQuick">Thử nhanh</button><button id="wsHistory">Đã đóng ('+w.closed.length+')</button></div><div id="wsDownloads" hidden></div>'+
    (!t?'<div class="wsEmpty"><div class="kicker">TRACE &nbsp; / &nbsp; MÔ PHỎNG</div><h1>Chọn cặp đầu tiên</h1><p>Đặt vốn ảo, RR và khung chính. Để so sánh nhiều AI trên cùng lịch sử, thêm một tài khoản mô phỏng cho mỗi AI.</p><div><button class="primary" id="wsBegin">＋ Thêm tab</button> <button id="wsGuide">Cách sử dụng</button></div></div>':
    '<div id="liveBand" hidden></div><div id="pulseStrip"></div><div class="wsBody">'+ChartDesk.html(t,option('','Thêm chỉ báo')+Object.keys(catalog).filter(k=>(t.next&&t.venue==='Binance')||!needsVolume(k)).map(k=>option(k,k)).join(''))+
    '<section class="wsSide"><div class="kicker">'+products[t.product]+' · '+account(t)+'</div><div class="wsModel">'+safe(titleAI(t))+'</div><h2>'+money(t.capital/100)+' '+t.currency+'</h2>'+
    (t.fundCurrency&&t.fundCurrency!==t.currency?row('Vốn gốc',money(t.fundAmount/100)+' '+t.fundCurrency)+row('1 '+t.currency,money(t.fx)+' '+t.fundCurrency):'')+
    '<p class="mfSummary">'+MarketForm.apiLabel(t)+'<br>'+MarketForm.costLabel(t)+'</p>'+
    row('Vốn',t.shared?'Dùng chung':'Độc lập')+row('Rủi ro mỗi lệnh',money(t.risk/100)+'%')+row('RR',t.rrMode==='auto'?'AI đề xuất':(t.rrMode==='minimum'?'≥ ':'')+'1 : '+money(t.rr/100))+
    row('Hướng',t.short?'Long / Short':'Chỉ mua')+(t.short?row('Đòn bẩy ảo',Sim.leverage(t)+'×')+'<small>'+(t.product==='futures'?'Ký quỹ riêng · funding theo kỳ · thanh lý ước tính theo Mark Price. Chưa tính phí thanh lý. '+(t.maintenancePct!=null?'Duy trì '+money(t.maintenancePct)+'%':t.symbol==='BTCUSDT'?'Bậc BTCUSDT tham khảo 06/2025':'Thiếu bậc duy trì')+'':'Pro giả định · cảnh báo 30% · stop out 0%. Chưa áp dụng HMR. '+(t.swapLong!=null&&t.swapShort!=null?'Đã khai báo swap':'Kiểm tra swap trước khi giữ qua đêm')+'')+'</small>':'')+'<p id="wsCount"></p><p class="wsError" role="status" id="wsProblem"></p>'+
    (!t.count?'<button id="wsOnline">'+(t.online?'Tắt đồng bộ':t.venue==='Exness'?'Bật Exness M1 · Bid':t.product==='futures'?'Bật Futures M1':'Bật Binance M1')+'</button><p>'+(t.reviewFrom?(t.online?'Đang đọc lịch sử từ ':'Tạm dừng đọc lịch sử tại ')+time(t.reviewFrom):t.online?(Date.now()/1000-t.next>123?'Đang chờ bù dữ liệu từ ':'Đã kiểm tra tới ')+time(t.next):'Đồng bộ đang tắt.')+'</p>':'<p>Chế độ CSV ngoại tuyến.</p>')+
    '<div class="wsActions"><button class="primary" id="wsCopy">＋ Thêm AI</button><button id="wsCompare">So AI ('+peersOf(t).length+')</button></div>'+
    '<button class="wsChat" id="wsRehearse">Diễn tập trên lịch sử</button><button class="wsChat" id="wsJournal">Nhật ký mô phỏng</button>'+
    '<button class="wsChat" id="wsChat" disabled>'+(t.advisor&&t.advisor!=='off'?'Chat với AI':'Chọn AI để chat')+'</button>'+
    '<button id="wsEdit">Cài đặt cặp</button> <button id="wsClose">Đóng tab</button> <button id="wsHelp">Hướng dẫn</button></section></div>'+
    '<section id="pulseDesk" class="wsReview"></section><section class="wsReview" hidden id="adaptiveDesk"></section><section class="wsReview" id="studyAI"></section><section class="wsReview" id="wsOutlook"></section><section class="wsReview"><small>PHÁT LẠI · '+(t.next?products[t.product]:'CSV NGOẠI TUYẾN')+'</small><p>Quy tắc mẫu khi giá đóng vượt biên 20 nến. Vào ở giá mở nến tiếp theo, dừng theo biên độ trung bình. RR tự động dùng tỷ lệ biên độ 20 nến trên biên độ trung bình. Tính phí và trượt giá theo tỷ lệ đã nhập. Chưa tính độ sâu. Đây là quy tắc đối chứng, không dùng AI. Các sổ được tính lại khi thay cấu hình. Hiện tối đa 100 lệnh gần nhất.</p><div id="wsBooks"></div></section>')+
    '<p>Kho cục bộ · '+money(used/1e9)+' / '+money(quota/1e9)+' GB</p>'
   bind('wsDownloadsOpen',downloads)
   progress()
   bind('wsQuick',quick)
   bind('wsInbox',()=>Journal.inbox(w.tabs,key=>write('focus',{key})))
   Live.bind(t)
   void Journal.refresh()
   bind('wsAdd',()=>edit())
   bind('wsFutures',()=>edit(undefined,false,'futures'))
   if(!t){bind('wsBegin',()=>edit());bind('wsGuide',guide)}
   view.querySelectorAll('[data-tab]').forEach(b=>b.onclick=()=>write('focus',{key:b.dataset.tab}))
   bind('wsHistory',()=>{
     modal('Tab đã đóng',w.closed.map(x=>'<div class="row">'+x.symbol+' · '+products[x.product]+' · '+account(x)+' · '+safe(titleAI(x))+'<i></i><button data-open="'+x.key+'">Mở lại</button><button data-forget="'+x.key+'">Gỡ tab</button></div>').join('')||'<p>Chưa có tab đã đóng.</p>')
     el('content').querySelectorAll('[data-open]').forEach(b=>b.onclick=()=>edit(w.closed.find(x=>x.key===b.dataset.open)))
     el('content').querySelectorAll('[data-forget]').forEach(b=>b.onclick=()=>remove(b.dataset.forget,w.revision))
   })
   if(!t)return
   bind('wsCopy',()=>edit(t,true))
   bind('wsRehearse',()=>{
     const stored=t.download?.segments?.find(s=>s.step===60&&s.last)
     const last=Math.max(stored?stored.last+60:0,t.latestBar||0,(history.get(t.key)?.at(-1)?.[0]??-60)+60)
     AdaptiveDesk.rehearse(t,w.revision,last)
   })
   bind('wsJournal',()=>Journal.show(t))
   bind('wsCompare',()=>ModelComparison.show(t,peersOf(t),products[t.product],account))
   bind('wsHelp',guide)
   set('wsProblem',t.online?notices.get(t.key)||'':t.sourceError||'')
   if(el('wsOnline'))bind('wsOnline',()=>toggle(t))
   el('wsImport').disabled=!!t.next
   bind('wsEdit',()=>edit(t));bind('wsImport',()=>load(t));bind('wsClose',()=>write('close',{key:t.key}))
   history.clear()
   for(const x of w.tabs.filter(x=>x.wallet===t.wallet&&(x.count||x.next))){
     const data=await call('space_data',{key:x.key,revision:w.revision,purpose:'study'})
     if(token!==serial)return
     history.set(x.key,data.bars||[])
   }
   const studyData=await call('study_read',{key:t.key})
   if(token!==serial)return
   run(t,studyData)
   const rev=w.revision
   await ReviewAI.show(t,(mode,autoLocal)=>write('advisor',{mode,autoLocal,key:t.key,consent:'ADVISOR'},rev),studyData)
   if(token===serial)TabChat.bindTab(t,studyData)
 }
 async function overview(){
   const {entries,used,quota,revision}=await call('study_overview')
   const now=Date.now()/1000
   modal('Giám sát các cặp','<div id="wsOverview"><div class="row"><b>'+entries.filter(x=>x.tab.online).length+' / '+entries.length+' tab bật đồng bộ</b><i></i><button id="wsReload">Cập nhật</button></div>'+
     '<p>Kho '+money(used/1e9)+' / '+money(quota/1e9)+' GB · Kiểm tra lúc '+time(now)+'</p>'+
     (entries.map(x=>{
       const t:Tab=x.tab
       const delay=x.last?now-x.last:Infinity
       const status=t.sourceError||(t.online&&notices.get(t.key))||(t.reviewFrom?(t.online?'Đang đọc lại lịch sử':'Đang tạm dừng đọc lịch sử'):
         t.count?'CSV ngoại tuyến':!t.online?'Đồng bộ đang tắt':!x.last?'Đang chờ nến':delay<0?'Kiểm tra giờ máy':delay>125?'Chưa có nến mới':'Đã nhận nến gần đây')
       const warn=x.blocked?'Sổ bị cô lập. Kiểm tra khoảng thiếu hoặc thứ tự SL / TP.':!t.paper?'Mô phỏng đang tắt.':
         ((t.feeBp==null&&t.flatFee==null)||t.slipBp==null||t.venue==='Exness'&&t.spreadCost==null)?'Chi phí chưa đủ. Xem Cài đặt cặp.':''
       return '<section class="wsCompare"><div class="row"><b>'+t.symbol+' · '+Sim.label(t.frame)+' · '+account(t)+'</b><i></i><button data-visit="'+safe(t.key)+'">Mở tab</button>'+(t.next?'<button data-checkm="'+safe(t.key)+'">Kiểm tra M1</button>':'')+'<button data-book="'+safe(t.key)+'">Nhật ký</button></div>'+
        '<p>'+products[t.product]+' · '+safe(titleAI(t))+'</p>'+row('Nguồn',safe(status))+row('Nến M1 cuối',x.last?time(x.last):'Chưa có')+
        (x.research?row('Nghiên cứu kho',x.research.ready?money(x.research.bars)+' nến · '+x.research.predicted+' dự báo mới có kết quả':x.research.partialArchive?money(x.research.bars)+' nến · đã đọc tới '+time(x.research.through):'Chờ hoặc đang đọc'):'')+
        row('Nến khung chính / khoảng thiếu',(x.count||0)+' / '+(x.gaps||0))+
        (t.paper?row('Đã đóng · cố định / chủ động',x.closed?x.closed+' · '+money(x.fixed)+' / '+money(x.managed)+' '+t.currency:'Chưa có lệnh đóng'):'')+
        '<p>'+MarketForm.costLabel(t)+'</p>'+(warn?'<div class="wsError">'+warn+'</div>':'')+'</section>'
     }).join('')||'<p>Chọn Thêm tab để bắt đầu theo dõi.</p>')+'</div>')
   bind('wsReload',overview)
   el('wsOverview').querySelectorAll('[data-checkm]').forEach(b=>b.onclick=()=>MinuteHealth.show(entries.find(x=>x.tab.key===b.dataset.checkm).tab,revision,overview))
   el('wsOverview').querySelectorAll('[data-visit]').forEach(b=>b.onclick=()=>write('focus',{key:b.dataset.visit}))
   el('wsOverview').querySelectorAll('[data-book]').forEach(b=>b.onclick=()=>Journal.show(entries.find(x=>x.tab.key===b.dataset.book).tab))
 }
 export async function show(on:boolean){
   visible=on;seen=true
   bind('monitor',on?overview:monitor)
   bind('report',on?()=>{
     const t=w?.tabs.find(x=>x.key===w.active)
     return t?Journal.show(t):toast('Chọn cặp trước khi xuất nhật ký.')
   }:report)
   if(!on)TabChat.reset()
   el('workspace').hidden=!on
   el('start').hidden=on||!!state.meta
   el('lab').hidden=on||!state.meta
   set('wsToggle',on?'Phòng thử':'Cặp của tôi')
   if(on){pause();update(await call('space_read'));await draw()}
   else{serial++;Live.unbind();Pulse.stop();ChartDesk.destroy();if(state.meta)fit();else set('state','0 mã · Ngoại tuyến')}
 }
 export async function refresh(){
   if(visible||(!seen&&!state.meta&&!(window as any).__labTest))await show(true)
 }
 let pending=false,dirty=false
 window.addEventListener('trace-ink-idle',()=>{if(dirty)void catchUp()})
 // Keep the inspection snapshot stable, then catch up when the panel closes.
 el('panel').addEventListener('close',()=>{if(dirty)void catchUp()})
 const alerted=new Map<string,string>()
 ;(window as any).traceMinutes=async({key,note,alerts,stopped,download,archive,rolling})=>{
   if(archive&&note){historyNotes.set(key,note);progress();return}
   if(download)historyNotes.delete(key)
   if(download){
     const tab=w?.tabs.find(x=>x.key===key)
     if(tab){
       tab.download=download
       if(rolling&&download.segments?.[0]?.end)tab.next=download.segments[0].end
       progress()
       if(visible&&key===w.active&&!tab.latestBar&&!history.get(key)?.length&&el('cd-archive')?.hidden&&ChartDesk.archiveEnd(tab,[]))void draw()
       if(rolling&&download.done)toast(tab.symbol+' · Đã thêm lịch sử theo ngày. Vẫn chờ nến trực tiếp.')
       else if(download.done||download.error)toast(tab.symbol+' · '+(download.error||(download.missing?'Quét xong, có khung thiếu dữ liệu':(tab.latestBar?'Đã tải xong lịch sử. Tiếp tục đồng bộ M1.':'Đã quét xong kho lịch sử. Vẫn chờ M1 trực tiếp.'))))
     }
     return
   }
   if(stopped){
     notices.delete(key)
     if(visible){
       update(await call('space_read'))
       const tab=w.tabs.find(t=>t.key===key)
       if(tab?.sourceError)toast(tab.symbol+' · '+tab.sourceError)
       await draw()
     }
     return
   }
   const fresh=(alerts||[]).filter(a=>a.at<=Date.now()/1000&&Date.now()/1000-a.at<75&&(a.primary||a.frame>300))
   if(alerts?.length)void Journal.refresh()
   if(fresh.length){
     const signature=fresh.map(a=>a.frame+'-'+a.side).join(',')
     if(alerted.get(key)!==signature){
       toast('Nghiên cứu · '+(w?.tabs.find(x=>x.key===key)?w.tabs.filter(x=>x.key===key).map(x=>x.symbol+' · '+account(x)).join(''):key)+' · '+fresh.map(a=>Sim.label(a.frame)+(a.side>0?' mua thử':' bán khống thử')).join(' · '))
       alerted.set(key,signature)
     }
   }else if(!note)alerted.delete(key)
   notices.set(key,note)
   if(visible&&note)progress()
   if(visible&&key===w?.active&&el('wsProblem'))set('wsProblem',note)
   if(note)return
   await catchUp()
 }
 async function catchUp(){
   if(!visible)return
   if(pending||ChartInk.busy()||el('panel').open){dirty=true;return}
   dirty=false
   pending=true
   try{
     const fresh=await call('space_read')
     const current=w.tabs.find(x=>x.key===w.active)
     if(ChartInk.busy()||el('panel').open){dirty=true;return}
     if(!visible||!current||fresh.space.revision!==w.revision)return
     for(const t of w.tabs){
       const latest=fresh.space.tabs.find(x=>x.key===t.key)
       if(latest){t.latestBar=latest.latestBar;t.download=latest.download}
     }
     progress()
     if(!fresh.space.tabs.some(x=>x.wallet===current.wallet&&['next','reviewFrom'].some(k=>x[k]!==w.tabs.find(old=>old.key===x.key)?.[k])))return
     const expanded=Array.from(document.querySelectorAll('#workspace details')).map(d=>(d as HTMLDetailsElement).open)
     update(fresh)
     await draw()
     if(visible&&w.active===current.key&&el('wsStudy')){
       document.querySelectorAll('#workspace details').forEach((d,i)=>{if(expanded[i]!==undefined)(d as HTMLDetailsElement).open=expanded[i]})

     }
   }finally{pending=false;if(dirty&&visible&&!ChartInk.busy()&&!el('panel').open)void catchUp()}
 }
 bind('wsToggle',()=>show(!visible))
}
