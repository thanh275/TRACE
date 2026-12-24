// Charts retain their own candle length. This desk reads the frozen cursor.
let studyPreview:any=null
let alertContext:AudioContext
function deskNotices({symbol,cfg,items}){
 const d=new Date(),minutes=d.getHours()*60+d.getMinutes()
 const quiet=cfg.quiet&&(cfg.from<cfg.until?minutes>=cfg.from&&minutes<cfg.until:minutes>=cfg.from||minutes<cfg.until)
 if(quiet)return
 const msg=symbol+' · Mô phỏng · '+items.map(x=>x.message).join(' · ')
 toast(msg)
 if(cfg.system&&'Notification' in window&&Notification.permission==='granted'){
   try{new Notification('TRACE',{body:msg,silent:true})}catch{}
 }
 if(cfg.sound&&alertContext?.state==='running'){
   const beep=alertContext.createOscillator(),gain=alertContext.createGain()
   beep.frequency.value=items[0].priority===3?740:490
   gain.gain.setValueAtTime(.025,alertContext.currentTime)
   gain.gain.exponentialRampToValueAtTime(.0001,alertContext.currentTime+.25)
   beep.connect(gain).connect(alertContext.destination)
   beep.start();beep.stop(alertContext.currentTime+.26)
 }
}
function similarPeriods(source:Bar[],at:number,seconds:number){
 // Five returns as features. Require all subsequent five bars completed
 // before the comparison window. Candidate histories cannot overlap.
 const a=source.filter(b=>(b.time+seconds)*1000<=at)
 const prior=a.length-6
 if(prior<11)return []
 const validRun=(j,len)=>a.slice(j,j+len).every((b,i)=>b.c>0&&b.time===a[j].time+seconds*i)
 if(!validRun(prior,6))return []
 const changes=j=>a.slice(j+1,j+6).map((b,i)=>Math.log(b.c/a[j+i].c))
 const ref=changes(prior),options=[]
 for(let j=0;j+10<prior;j++){
    if(!validRun(j,11))continue
    const err=changes(j).reduce((v,x,i)=>v+(x-ref[i])**2,0)
    options.push({j,time:a[j+5].time,diff:100*Math.sqrt(err/5),next:100*(a[j+10].c/a[j+5].c-1)})
 }
 const picks=[]
 for(const v of options.sort((a,b)=>a.diff-b.diff||a.j-b.j)){
   if(picks.every(p=>Math.abs(p.j-v.j)>=11))picks.push(v)
   if(picks.length===3)break
 }
 return picks
}
function showShadowFlag(h){
 el('shadowFlag').hidden=!h
 set('shadowFlag',h?'Đang chạy song song · '+labelHorizons(h)+' · Mẫu':'')
}
const trialDirection={up:'↑ Tăng',flat:'→ Ngang',down:'↓ Giảm'}
function shadowTables(data,basis){
 const s=data.summary[basis]
 const names=['Đi ngang','Theo đà 1 giây','Đảo chiều 1 giây']
 const hit=(a,n)=>n?a+'/'+n+' · '+fmt(100*a/n,1)+'%':'—'
 return '<h3>'+priceName[basis]+' · '+s.scored+' đã chấm · '+s.pending+' chờ · '+s.missing+' thiếu</h3>'+
   benchTable(['Quy tắc','Đúng chung','Khi tăng','Khi giảm','Khi ngang'],names.map((name,j)=>
    researchRow(name,hit(s.hits[j],s.scored),...s.classes.map(c=>hit(c[j+1],c[0])))))+
   '<details><summary>Nhật ký gốc · '+data.rows.length+' mốc</summary>'+
   benchTable(['Phát → Đích','Đầu vào','Ngang','Theo đà','Đảo chiều','Thực tế'],data.rows.slice().reverse().map(r=>{
     const q=r[basis],score=r.score?.[basis],time=labelTime(r.issued_ms)+' → '+labelTime(r.due_ms)
     const y=q.directions?.map(x=>trialDirection[x])||['—','—','—']
     return researchRow(time,q.input?safe(q.input)+' · '+halfCent(q.start):'—',...y,trialDirection[score?.actual]||labelReasons[q.missing||score?.missing]||((q.missing||score?.missing)?'Thiếu lịch sử':'Chưa đến đích'))
   }))+'</details>'
}
// Only a bounded vocabulary leaves this field. Do not strip unknown words
// and silently reinterpret a question containing private information.
function filteredFlow(raw:string){
 const q=raw.normalize('NFC').toLowerCase().trim().replace(/[?]$/,'').trim().replace(/ +/g,' ')
 const words=q.split(' ')
 const allowed=new Set('mua bán chủ động khối lượng chênh lệch delta volume giao dịch đã khớp btc là bao nhiêu nhiều hơn ít mạnh yếu bên nào chiếm ưu thế ra sao như hiện tại từ đầu phiên đến giờ này tính cho biết giúp tôi xem hãy so sánh giữa và với tổng cộng hai phía dương âm hay bằng nhau không có mức trừ của đang được trong phần'.split(' '))
 if(!q||words.length>24||q.length>120||!words.every(w=>allowed.has(w)))return null
 const has=(w)=>words.includes(w)
 if(!(has('delta')||has('volume')||q.includes('khối lượng')||(has('mua')&&has('bán'))))return null
 const sum=has('tổng')||has('cộng')
 if(sum&&['delta','chênh','trừ','hơn'].some(has))return null
 return {question:q,formula:sum?'buy+sell':'buy-sell'}
}
async function deskPanel(tab='overview'){
 const {meta:m,frame:f,gen}=state
 const scope={id:m.id,at:f.at}
 modal('Phân tích · '+m.symbol+' · '+labelTime(f.at),'<div id="desk"><div class="row deskTabs"></div><div id="deskBody"></div><p id="deskStatus" role="status"></p></div>')
 const node=el('deskBody')
 const current=()=>node===el('deskBody')&&el('panel').open&&gen===state.gen&&state.frame.at===f.at
 const tabs={overview:'Tổng quan',shadow:'Chạy song song',calendar:'Sự kiện',alerts:'Cảnh báo',notes:'Hỏi & ghi nhớ',layouts:'Bố cục'}
 el('desk').querySelector('.deskTabs').innerHTML=Object.entries(tabs).map(([id,name])=>'<button id="desk_'+id+'" class="'+(id===tab?'on':'')+'">'+name+'</button>').join('')
 for(const key of Object.keys(tabs))bind('desk_'+key,()=>deskPanel(key))
 let data,events,serial=0
 async function load(op='desk_read',args={}){
   const request=++serial
   try{
     const v=await call(op,{...scope,rev:data?.rev,...args})
     if(!current()||request!==serial)return
     data=v.desk;events=v.events
     set('deskStatus','')
     if(tab==='calendar')calendar()
     if(tab==='layouts')layouts()
     if(tab==='alerts')alerts()
     if(tab==='notes')notes()
     if(tab==='overview')overview()
   }catch(e){if(current())set('deskStatus',String(e))}
 }
 function overview(){
   const v=f.volume,book=f.market,unit=f.basis==='last'?'Giá khớp':f.basis==='mid'?'Giá giữa':f.basis
   const sum=l=>l.reduce((s,q)=>s+q[1],0)
   const a=book?.ready?sum(book.asks||[]):0,b=book?.ready?sum(book.bids||[]):0
   node.innerHTML='<p>'+safe(m.source)+' · '+safe(unit)+' · Mô phỏng. Chưa có khung được xác nhận về lợi thế sau phí.</p>'+
    '<div class="metricsDesk">'+row('Mua chủ động',v?fmt(v.buy,5)+' BTC':'—')+row('Bán chủ động',v?fmt(v.sell,5)+' BTC':'—')+
    row('Chênh lệch',v?fmt(v.delta,5)+' BTC':'—')+row('Mất cân bằng lượng chờ',a+b?fmt((b-a)*100/(a+b),2)+'%':'—')+'</div>'+
    '<h3>Diễn biến đã biết · '+f.seconds+' giây mỗi nến</h3>'+
    benchTable(['Số nến','Từ mở tới đóng','Cao nhất','Thấp nhất','Mua − bán'],[1,3,5,10,15,30,60,120,240].map(n=>{
      const recent=bars().slice(-n)
      if(recent.length<n)return researchRow(n,'—','—','—','—')
      const start=recent[0].o,end=recent.at(-1).c
      return researchRow(n,start?fmt((end/start-1)*100,4)+'%':'—',fmt(Math.max(...recent.map(x=>x.h))),fmt(Math.min(...recent.map(x=>x.l))),
       recent.every(x=>valid(x.buy)&&valid(x.sell))?fmt(recent.reduce((s,x)=>s+x.buy-x.sell,0),5):'—')
    }))+'<p>Nến hiện tại có thể chưa đóng. Lượng chờ và khối lượng đã khớp được tính riêng. Dấu — chỉ dữ liệu chưa đủ hoặc chưa bật.</p>'
   const similar=similarPeriods(bars(),f.at,f.seconds)
   node.innerHTML+='<h3>Lịch sử tương tự · nến đã đóng</h3>'+
     (similar.length?benchTable(['Mốc trước','Sai lệch RMS · %','5 nến kế tiếp · %'],similar.map(x=>researchRow(labelTime(1000*x.time),fmt(x.diff,5),fmt(x.next,5))))+
     '<p>So 5 thay đổi giá logarit gần nhất. Chỉ lấy các đoạn không chồng lấn đã kết thúc trước đoạn đang xét. Đây là lịch sử, chưa phải dự báo.</p>':'<p>Chưa đủ nến liên tục để so sánh.</p>')+
     (m.multi?'<div class="row"><select id="tempStudy">'+Object.keys(catalog).filter(k=>!needsVolume(k)||m.mask&1).map(k=>'<option>'+k+'</option>').join('')+'</select><button id="tryStudy">Xem thử chỉ báo</button></div>':'')
   if(m.multi)bind('tryStudy',()=>{
     const k=el('tempStudy').value
     studyPreview={k,n:k==='MACD'?9:oscillator(k)?14:20,color:'#78c9ff',gen,preview:true}
     el('panel').close();refreshStudies();showStudies()
   })
 }
 async function shadow(op='shadow_read',extra={}){
   if(!m.multi){node.innerHTML='<p>Chọn phiên vàng dài hoặc BTCUSDT có khớp lệnh hoặc Bid/Ask.</p>';return}
   const req=++serial
   node.inert=true
   try{
     const v=await call(op,{...scope,...extra})
     if(!current()||req!==serial)return
     showShadowFlag(v.active)
     const running=v.h===v.active
     node.innerHTML='<p>Ba quy tắc nghiên cứu cùng dự báo mỗi giây, dùng biên ±0,10. Không phát tín hiệu, không thay đổi khung. Chưa tính lợi nhuận.</p>'+
       '<div class="row"><select id="shH" aria-label="Thời hạn chạy song song">'+v.horizons.map(h=>'<option value="'+h+'">'+labelHorizons(h)+'</option>').join('')+
       '</select><button class="primary" id="shGo" '+(v.active&&!running?'disabled':'')+'>'+(running?'Tạm dừng':v.start_ms?'Tiếp tục':'Bắt đầu từ mốc này')+'</button></div>'+
       '<p>'+(v.active?'Đang theo dõi '+labelHorizons(v.active)+'. ':'')+'Đóng bảng rồi phát hoặc tua tiến để ghi. Khi tiếp tục, TRACE phát lại phần đã bỏ qua từ lần ghi cuối. Tua lùi ẩn kết quả tương lai.</p>'+
       (v.h*1000+f.at>m.duration?'<p>Thời gian còn lại không đủ chấm dự báo mới ở thời hạn này.</p>':'')+
       ((m.mask&2)||m.id==='L'?shadowTables(v,'mid'):'')+(m.mask&1?shadowTables(v,'trade'):'')+
       '<small>Các mốc trùng khoảng thời gian. Tỷ lệ đúng chỉ mô tả mẫu. Chưa có phương án được duyệt.</small>'
     el('shH').value=String(v.h)
     bind('shH',()=>shadow('shadow_read',{h:+el('shH').value}),'onchange')
     bind('shGo',()=>shadow(running?'shadow_pause':'shadow_start',{h:v.h,expected:v.active}))
     set('deskStatus','')
   }catch(e){if(current())set('deskStatus',String(e))}
   finally{node.inert=false}
 }
 function alerts(){
   const a=data.alerts||{}
   const time=n=>String(Math.floor(n/60)).padStart(2,'0')+':'+String(n%60).padStart(2,'0')
   const opts={enabled:'Nhắc trong ứng dụng',sound:'Âm báo',system:'Thông báo hệ thống',quiet:'Giờ yên lặng'}
   const can='Notification' in window&&typeof Notification.requestPermission==='function'
   node.innerHTML='<p>'+m.symbol+' · Chỉ phát lại mẫu. Ưu tiên sự cố dữ liệu, khôi phục rồi tin đã bật. Không nhắc lại khi tua qua cùng sự kiện.</p>'+
     Object.entries(opts).map(([k,title])=>'<p><label><input type="checkbox" id="notice_'+k+'" '+(a[k]?'checked':'')+(k==='system'&&!can?' disabled':'')+'> '+title+'</label></p>').join('')+
     '<div class="row"><label>Từ <input type="time" id="quietStart" value="'+time(a.from??1320)+'"></label><label>Đến <input type="time" id="quietEnd" value="'+time(a.until??420)+'"></label><button id="noticeSave">Lưu cho cặp này</button></div>'+
     '<p>Theo giờ trên Mac. '+(can?'Phải cấp quyền trước khi hiện thông báo hệ thống.':'Cửa sổ này chưa hỗ trợ thông báo hệ thống. Dùng thông báo trong ứng dụng.')+'</p>'
   bind('noticeSave',async()=>{
      const setting:any=Object.fromEntries(Object.keys(opts).map(k=>[k,el('notice_'+k).checked]))
      if(setting.sound&&setting.enabled){
         alertContext??=new AudioContext()
         await alertContext.resume()
      }
      if(setting.system&&(!can||await Notification.requestPermission()!=='granted')){
         setting.system=false;el('notice_system').checked=false
         toast('Chưa có quyền báo hệ thống.')
      }
      setting.from=el('quietStart').valueAsNumber/60000
      setting.until=el('quietEnd').valueAsNumber/60000
      return load('desk_alerts',{alerts:setting})
   })
 }
 function calendar(){
   const opt={calendar:'Lịch mô phỏng',official:'Nội dung mẫu đã xác minh',rumors:'Hiện riêng tin chưa xác minh'}
   node.innerHTML='<p>Không kết nối nguồn tin. Các số liệu minh họa không tham gia dự báo.</p><div class="row">'+
     Object.entries(opt).map(([key,label])=>'<label><input type="checkbox" id="topic_'+key+'" '+(data.topics[key]?'checked':'')+'> '+label+'</label>').join('')+
     '<button id="topicSave">Lưu theo cặp</button></div>'+
     (events?.items||[]).map(x=>{
       const base=x.original,z=x.latest,unit=x.unit==='bp'?' điểm cơ bản':' nghìn'
       return '<section><b>'+x.name+' · '+labelTime(x.at)+' · '+({before:'Sắp công bố',waiting:'Chờ xác minh',during:'Đang công bố',after:'Sau công bố'})[x.phase]+'</b>'+
        (base?.text?'<p>'+safe(base.text)+'</p>':base?row('Công bố đầu / mới nhất',base.actual+' / '+z.actual+unit)+
         row('Kỳ trước / sửa đổi',base.previous+' / '+(z.revised??'—'))+
         row(x.reference?.kind==='model'?'Thiếu đồng thuận · mẫu đối chiếu':'Đồng thuận',x.reference?.value??'—')+
         row('Chênh lần đầu',x.gap??'—'):'')+
         (z?row('Đã biết lúc',labelTime(z.known)):'')+
         (x.unverified?'<p>Tin chưa xác minh · cách ly khỏi đánh giá</p>':'')+'</section>'
     }).join('')
   bind('topicSave',()=>load('desk_topics',{topics:Object.fromEntries(Object.keys(opt).map(k=>[k,el('topic_'+k).checked]))}))
 }
 function layouts(){
    const items=data.layouts.map((x,i)=>'<div class="row"><strong>'+safe(x.name)+'</strong><small>'+x.id+' · '+x.seconds+' giây · '+(x.engine==='lwc'?'Lightweight Charts':'Canvas')+'</small><i></i><button id="restoreDesk'+i+'" '+(m.id===x.id&&f.seconds===x.seconds?'':'disabled')+'>Áp dụng</button><button id="dropDesk'+i+'">Xóa</button></div>').join('')
    node.innerHTML='<p>Lưu chỉ báo, mục yêu thích, đường vẽ và bộ vẽ. Chọn lại đúng phiên và độ dài nến khi áp dụng. Áp dụng sẽ thay bố cục đang xem.</p>'+
     '<div class="row"><input id="layoutName" placeholder="Tên bố cục" maxlength="40"><button id="deskSave">Lưu mới</button></div>'+items+
     '<h3>Kéo để sắp xếp chỉ báo</h3>'+prefs.studies.map((s,i)=>'<div class="deskDrag" draggable="true" data-index="'+i+'">☰ &nbsp;'+safe(s.k)+' · '+s.n+'</div>').join('')
    bind('deskSave',()=>load('desk_save',{name:el('layoutName').value,engine:el('engine').value}))
    data.layouts.forEach((x,i)=>{
      bind('dropDesk'+i,()=>load('desk_drop',{index:i}))
      bind('restoreDesk'+i,async()=>{
        await call('desk_restore',{...scope,rev:data.rev,index:i})
        if(!current())return
        el('panel').close()
        await sync()
        if(state.gen===gen){el('engine').value=x.engine;changeEngine();fit()}
      })
    })
    let from=null
    node.querySelectorAll('.deskDrag').forEach((b,i)=>{
      b.ondragstart=()=>{from=i}
      b.ondragover=e=>e.preventDefault()
      b.ondrop=async e=>{
        e.preventDefault()
        if(from==null||!current())return
        prefs.studies.splice(i,0,prefs.studies.splice(from,1)[0]);from=null;await persist();layouts()
      }
    })
 }
 function notes(){
   node.innerHTML='<p>Tra cứu mặc định tại máy. Nhấn Enter chỉ tra cứu tại máy. Hỏi về giá, biên độ, khối lượng, chỉ báo hoặc nguồn. Chỉ ghi nhớ khi anh chọn lưu.</p>'+
    '<div class="row"><input id="deskAsk" maxlength="400" placeholder="Khối lượng mua bán thế nào?"><button id="deskQuery">Tra cứu</button><button id="deskRemember">Lưu ghi chú</button></div><p id="deskAnswer"></p>'+
    '<button id="deskPreview">Xem trước DeepSeek</button><small> · Chỉ kiểm tra khối lượng khớp chủ động, ví dụ “Mua hay bán nhiều hơn?”</small><div id="deskPacket" role="status"></div>'+
    data.notes.map(x=>'<section><small>'+safe(x.source)+' · '+labelTime(x.at)+' · Nến '+x.seconds+' giây</small><div class="row"><input id="note'+x.index+'" maxlength="400" value="'+safe(x.text)+'"><button id="editNote'+x.index+'">Sửa</button><button id="forget'+x.index+'">Quên</button></div></section>').join('')
   const ask=el('deskAsk')
   const packet=el('deskPacket')
   let revision=0
   const reset=()=>{revision++;packet.replaceChildren()}
   ask.oninput=()=>{reset();set('deskAnswer','')}
   bind('deskPreview',async()=>{
     reset()
     const intent=filteredFlow(ask.value),ticket=revision,input=ask.value
     const valid=()=>current()&&ask===el('deskAsk')&&input===ask.value&&ticket===revision
     if(!intent){packet.textContent='Câu này chỉ xử lý tại máy. Hãy hỏi riêng về tổng hoặc chênh lệch mua bán, bỏ số, tên và ký tự đặc biệt.';return}
     try{
       const request=Date.now()
       const v=await call('lab_flow',{...scope,request})
       if(!valid())return
       const b=await call('lab_read',scope)
       if(!valid()||v.gen!==gen||v.answer.scope.request!==request||v.at!==f.at)return
       const a=v.answer.aggregate,sum=intent.formula==='buy+sell'
       const message='DeepSeek Flash · Mẫu mô phỏng · “'+intent.question+'” · Mua '+a.buy+', bán '+a.sell+' (đơn vị 0,001 BTC). Kiểm tra '+(sum?'mua cộng bán':'mua trừ bán')+'.'
       packet.innerHTML='<p>'+safe(message)+'</p><small>Không gửi ghi chú, mốc, mã phiên hay lịch sử. Giữ trước 0,001536 USD. Còn '+(b.capacity?.remaining||0)+' lượt.</small> <button id="deskSend">Xác nhận trên Mac…</button> <button id="deskCancel">Hủy</button>'
       const send=el('deskSend')
       bind('deskCancel',reset)
       send.disabled=!b.capacity?.remaining
       if(send.disabled)packet.append(' Kiểm tra cả hai trần trong Cài đặt.')
       send.onclick=async()=>{
         if(send.disabled||!valid()||send!==el('deskSend'))return
         send.disabled=true
         packet.textContent='Chờ xác nhận riêng trên Mac…'
         try{
           const result=await call('ask_filtered',{...scope,request,...intent,consent:'ONCE',preview:{buy:a.buy,sell:a.sell},
             version:b.budget.version,date:b.capacity.date})
           if(!valid()||result.gen!==gen||result.answer.scope.request!==request)return
           const cost=result.receipt?'Chi phí đã đối chiếu '+billMoney(result.receipt.charge)+' USD. ':'Chưa đối soát, giữ dự phòng. '
           const answer=sum?'Tổng '+fmt((a.buy+a.sell)/1000,3)+' BTC. ':
             (a.buy===a.sell?'Hai bên bằng nhau. ':(a.buy>a.sell?'Mua':'Bán')+' nhiều hơn '+fmt(Math.abs(a.buy-a.sell)/1000,3)+' BTC. ')
           packet.textContent=cost+(result.verified?'Đã đối chiếu. '+answer:'Chưa xác nhận được câu trả lời. ')+m.source+' · '+labelTime(f.at)
         }catch(e){if(valid())packet.textContent=String(e)}
       }
     }catch(e){if(valid())packet.textContent=String(e)}
   })
   bind('deskQuery',()=>{
     reset()
     const q=ask.value.trim().toLowerCase(),v=f.volume,b=bars().at(-1)
     let answer='Chưa có dữ liệu phù hợp với câu hỏi này.'
     if(filteredFlow(q)?.formula==='buy+sell'&&v)answer='Tổng mua và bán '+fmt(v.buy+v.sell,5)+' BTC.'
     else if(/mua|bán|delta|khối lượng|volume/.test(q))answer=v?'Từ đầu phiên, mua '+fmt(v.buy,5)+' BTC, bán '+fmt(v.sell,5)+' BTC. Mua trừ bán = '+fmt(v.delta,5)+' BTC.':'Thiếu kênh khớp lệnh. Không suy ra lượng mua bán từ báo giá.'
     else if(/chỉ báo|rsi|ema|sma/.test(q))answer=computed.map(s=>s.k+' '+s.n+' = '+fmt(s.data[0].at(-1),4)).join(' · ')||'Chưa thêm chỉ báo.'
     else if(/giá|biên độ|nến/.test(q)&&b)answer='Nến cuối, mở '+fmt(b.o)+', cao '+fmt(b.h)+', thấp '+fmt(b.l)+', đóng '+fmt(b.c)+'. Biên độ '+fmt(b.h-b.l)+'.'
     else if(/nguồn|thời gian/.test(q))answer='Mẫu ngoại tuyến. '+f.count+' sự kiện đã biết.'
     set('deskAnswer',answer+' · '+m.source+' · '+m.symbol+' · '+labelTime(f.at))
   })
   ask.onkeydown=e=>{if(e.key==='Enter')el('deskQuery').click()}
   bind('deskRemember',()=>load('desk_note',{text:ask.value}))
   data.notes.forEach(x=>{
     bind('editNote'+x.index,()=>load('desk_note',{index:x.index,text:el('note'+x.index).value}))
     bind('forget'+x.index,()=>load('desk_forget',{index:x.index}))
   })
 }
 if(tab==='shadow')await shadow()
 else await load()
}
bind('deskOpen',()=>deskPanel())
bind('layoutOpen',()=>deskPanel('layouts'))
