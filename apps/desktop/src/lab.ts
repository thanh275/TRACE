// M5 is deliberately scoped to the active replay. Monetary inputs stay
// decimal strings until converted into integer units at the UI boundary.
function labUnits(key:string,decimals=4){
 const s=el(key).value.trim().replace(',','.')
 if(!/^\d+(\.\d+)?$/.test(s))throw Error('Nhập số không âm, không dùng dấu tách hàng nghìn.')
 const [a,b='']=s.split('.')
 const n=Number(a+b.padEnd(decimals,'0'))
 if(b.length>decimals||!Number.isSafeInteger(n))throw Error('Số quá lớn hoặc quá '+decimals+' chữ số thập phân.')
 return n
}
const labMoney=(n:number)=>new Intl.NumberFormat('vi-VN',{minimumFractionDigits:2,maximumFractionDigits:4}).format(n/10000)
const labInput=(key,label,value='')=>'<label>'+label+'<input inputmode="decimal" autocomplete="off" id="'+key+'" value="'+safe(value)+'"></label>'
const labAccounts=['Của tôi','Đối chứng A','Đối chứng B']
const labTriggers={stop:'Cắt lỗ',target:'Chốt lời'}
const labKinds={reserve:'Giữ chỗ',fill:'Khớp mua',cancel:'Hủy chờ',close:'Đóng hết'}
const labLimits={position:'Một vị thế',portfolio:'Tổng rủi ro',daily:'Lỗ trong ngày'}
async function paperLab(selectedRun?:number,study?:number,research=false){
 pause()
 const id=state.meta.id,gen=state.gen,at=state.frame.at,symbol=state.meta.symbol
 const currency=symbol==='BTCUSDT'?'USDT':'USD'
 const step=symbol==='BTCUSDT'?'0,01 BTC':'0,01 oz vàng'
 modal('Tài khoản ảo · M5','<div id="paperLab">Đang đọc sổ…</div>')
 const pane=el('paperLab')
 let info:any,account=0,busy=false
 const current=()=>pane===el('paperLab')&&el('panel').open&&state.gen===gen&&state.frame.at===at
 async function request(op,params={},done?:(v:any)=>void){
   if(!current()){toast('Phiên đã thay đổi. Mở lại bảng.');return}
   if(busy)return
   busy=true;pane.inert=true
   try{
     const v=await call(op,{id,at,latest:info?.latest,revision:info?.revision,...params})
     if(!current()||v.id!==id||v.gen!==gen||v.at!==at){toast('Mốc đã thay đổi. Mở lại bảng.');return}
     if(v.suggestion){
       const a=v.suggestion
       el('labProposal').innerHTML='<p class="warn">Yêu cầu '+a.requested+' bước vượt hạn mức. Tối đa '+a.allowed+' bước, rủi ro dự kiến '+labMoney(a.allowed*a.risk)+' '+currency+'. Giữ giá dừng '+fmt(a.stop/100,2)+' và chốt lời '+fmt(a.target/100,2)+'.</p><div class="row"><button id="labReduce" class="primary">Xác nhận '+a.allowed+' bước</button><button id="labSkip">Bỏ qua</button></div>'
       link('labSkip',wallets)
       link('labReduce',()=>request('lab_action',{run:v.run,cmd:{...(params as any).cmd,accept_steps:a.allowed}}))
       return
     }
     if(done)done(v)
     else{info=v;draw()}
   }catch(e){toast(String(e.message||e))}
   finally{busy=false;pane.inert=false}
 }
 function link(key,fn){
   bind(key,async()=>{try{await fn()}catch(e){toast(String(e.message||e))}})
 }
 function create(){
   if(!info.quote){
     set('labBody','Cần báo giá Bid/Ask đã biết. Kiểm tra kênh nguồn và mốc phát lại.');return
   }
   el('labBody').innerHTML='<div class="labTitle">Tạo nhóm mới · 3 tài khoản độc lập</div>'+
    '<p>Nhập chung vốn, phí và ba giới hạn. Chọn '+currency+' để khớp đồng tiền của '+symbol+'. Từng nhóm dùng múi giờ đã chọn suốt phiên.</p>'+
    '<div class="row"><label>Múi giờ nhóm'+zoneOptions('labZone','UTC',info.zones)+'</label>'+
     (info.run&&!info.readonly&&!info.before?'<label>Khi tạo nhóm mới<select id="labSeal"><option value="keep">Giữ nhóm '+info.run+' hoạt động</option><option value="seal">Chốt nhóm '+info.run+' tại '+at+' ms · Hủy chờ và bán hết ở Bid</option></select></label>':'')+'</div>'+
    '<div class="labCols">'+labInput('labCapital','Vốn mỗi tài khoản')+
    '<label>Đồng tiền<select id="labCurrency"><option value="">Chọn đồng tiền</option><option>USD</option><option>USDT</option></select></label>'+
    labInput('labFee','Phí mỗi bước mỗi chiều')+'</div><div class="labCols">'+
    Object.entries(labLimits).map(([k,label])=>'<label>'+label+'<span><input inputmode="decimal" autocomplete="off" aria-label="'+label+'" id="lab'+k+'">'+
     '<select aria-label="Đơn vị '+label+'" id="mode'+k+'"><option value="amount">'+currency+'</option><option value="pct">%</option></select></span></label>').join('')+
    '</div><div class="guardOptions">'+labInput('labStreak','Cảnh báo sau số lần lỗ liên tiếp')+labInput('labFall','Trần sụt giảm từ đỉnh (%)')+'</div>'+
    '<p>Hai ô trên có thể để trống để chỉ theo dõi. Các ngưỡng dùng chung, mỗi sổ tính riêng. Chuỗi thua chỉ cảnh báo. Chạm trần sụt giảm sẽ khóa tăng rủi ro đến hết phiên, kể cả khi sang ngày mới.</p>'+
    '<p>Một bước bằng '+step+'. Nhập 0 nếu thử miễn phí khớp. Trần vị thế và tổng theo vốn đầu phiên, lỗ ngày theo giá trị đầu ngày. Các mức được khóa khi tạo nhóm.</p>'+
    '<div class="row"><button class="primary" id="labLock">Khóa và tạo nhóm</button><button id="labBack">Quay lại</button></div>'
   link('labBack',draw)
   link('labLock',async()=>{
     const config:any={zone:el('labZone').value,capital:labUnits('labCapital'),currency:el('labCurrency').value,fee:labUnits('labFee')}
     if(el('labStreak').value.trim())config.loss_streak=labUnits('labStreak',0)
     if(el('labFall').value.trim())config.drawdown_bps=labUnits('labFall',2)
     for(const k of Object.keys(labLimits)){
       const mode=el('mode'+k).value
       config[k]={mode,value:labUnits('lab'+k,mode==='pct'?2:4)}
     }
     account=0
     await request('lab_create',{config,source_run:info.run,seal:el('labSeal')?.value==='seal'})
   })
 }
 function ai(){
    el('labBody').innerHTML='<div id="aiBudget" class="budgetForm"></div>'+
     '<section><div class="labTitle">Hỏi nhanh tại máy</div><p>Tính từ đầu phiên tới mốc đang xem, không gửi dữ liệu ra ngoài.</p>'+
     '<button id="labAsk">Khối lượng mua và bán chủ động là bao nhiêu?</button><div id="labAnswer"></div></section>'+
     '<section><div class="labTitle">Đối chiếu một lần · DeepSeek Flash</div><p>Chỉ gửi tổng mua, tổng bán và số giao dịch mô phỏng cho DeepSeek để kiểm tra phép trừ. Mỗi lần xác nhận gửi giữ trước 0,001536 USD. TRACE chỉ hoàn phần dư khi đối chiếu được số token theo giá cao điểm. Chi phí thực theo nhà cung cấp.</p>'+
     '<div id="labAvailable"></div><div class="row"><button id="labProbe" disabled>Kiểm tra và xác nhận trên Mac…</button></div><p id="labOutcome" role="status"></p></section>'
    function capacity(){
      const u=info.capacity
      set('labAvailable',u?'Còn '+u.remaining+' lượt thử':'Tạm khóa ngân sách. Kiểm tra lại đồng hồ và sổ chi phí.')
      el('labProbe').disabled=!u?.remaining||!state.frame.volume
      if(!state.frame.volume)set('labOutcome','Cần kênh khớp lệnh và ít nhất một giao dịch tại mốc này.')
    }
    budgetForm(el('aiBudget'),info,capacity)
    capacity()
    link('labProbe',async()=>{
      const requestId=Date.now()
      set('labOutcome','Chờ xác nhận riêng trên Mac. Nếu hủy, không trừ hạn mức.')
      el('labProbe').disabled=true
      await request('ask_deepseek',{version:info.budget.version,date:info.capacity.date,request:requestId},v=>{
        if(v.answer.scope.request!==requestId)return
        info.capacity=v.capacity;info.budget=v.budget
        budgetForm(el('aiBudget'),info,capacity)
        capacity()
        const cost=v.receipt?'Đã tính '+billMoney(v.receipt.charge)+' USD · Hoàn '+billMoney(v.receipt.released)+' USD. ':'Chưa đủ bằng chứng đối soát, giữ dự phòng. '
        set('labOutcome',cost+(v.verified?'DeepSeek đã trả đúng số liệu. ':'Chưa xác nhận được phản hồi DeepSeek. Số liệu tại máy vẫn có thể xem. ')+v.answer.text)
      })
      if(current()&&el('labOutcome')?.textContent.startsWith('Chờ xác nhận')){
        set('labOutcome','Chưa xác nhận kết quả. Mở lại bảng để cập nhật hạn mức.')
      }
    })
    link('labAsk',async()=>{
      if(!state.frame.volume){set('labAnswer','Chưa có dữ liệu khớp lệnh tại mốc này. Không suy ra khối lượng từ báo giá.');return}
      const requestId=Date.now()
      await request('lab_flow',{request:requestId},v=>{
        const a=v.answer
        if(a.scope.request!==requestId||a.scope.tape!==id||a.scope.at_ms!==at)return
        el('labAnswer').innerHTML='<p>'+safe(a.text)+'</p><details><summary>Dữ liệu gốc · '+safe(a.scope.source)+' · '+a.records.length+' giao dịch</summary><pre>'+safe(a.records.join(', '))+'</pre></details>'
      })
    })
 }
 function wallets(){
   const {result:r,config:c,run,latest,quote}=info
   const body=el('labBody')
   body.innerHTML='<div class="row"><button id="labNew" class="primary" '+(!quote?'disabled':'')+'>＋ Tạo nhóm</button><i></i>'+
     '<button id="labPrev" '+(run<=1?'disabled':'')+'>‹ Trước</button><b>Nhóm '+run+' / '+latest+'</b><button id="labNext" '+(run>=latest?'disabled':'')+'>Sau ›</button></div><div id="labSheet"></div>'
   link('labNew',create)
   link('labPrev',()=>request('lab_read',{run:run-1}))
   link('labNext',()=>request('lab_read',{run:run+1}))
   const sheet=el('labSheet')
   if(!r){
     sheet.innerHTML='<section><div class="labTitle">'+(info.before?'Mốc này ở trước lúc tạo nhóm':quote?'Bắt đầu với một nhóm thử':'Chưa có Bid/Ask tại mốc này')+'</div>'+
      '<p>Ba sổ vốn độc lập cùng xem một nguồn giá. Bạn điều khiển cả ba để thử các kịch bản. Không gửi lệnh ra sàn. Mở kênh Bid/Ask và chọn mốc có báo giá để tạo nhóm.</p></section>'
     return
   }
   const desc=Object.entries(labLimits).map(([k,l],i)=>l+' '+(c[k].mode==='pct'?fmt(c[k].value/100,2)+'% = ':'')+labMoney(k==='daily'?r.daily_limits[account]:r.limits[i])).join(' · ')
   const a=r.balances[account],latestRow=r.log[r.log.length-1]
   const card=(w,i)=>'<button id="wallet'+i+'" class="wallet '+(account===i?'picked':'')+'"><span>'+labAccounts[i]+' · '+(r.protection[i].session_locked?'Khóa phiên':w.locked?'Khóa ngày':r.protection[i].warning?'Cảnh báo thua':w.filled?'Đang giữ':w.pending?'Đang chờ':'Trống')+'</span><b>'+labMoney(w.equity)+' '+c.currency+'</b><span>Ròng '+labMoney(w.equity-c.capital)+' · Chờ '+w.pending+' · Khớp '+w.filled+'</span></button>'
   sheet.innerHTML='<p>'+safe(c.zone||'UTC')+' · '+r.day+' · Vốn đầu '+labMoney(c.capital)+' '+c.currency+' · Phí '+labMoney(c.fee)+' mỗi bước mỗi chiều<br>'+desc+'</p>'+
     '<div class="labCols">'+r.balances.map(card).join('')+'</div>'+
     guardPanel(r.protection[account],c)+
     '<p>Số dư '+labMoney(a.balance)+' · Chưa chốt '+labMoney(a.floating)+' · Phí '+labMoney(a.fee)+' · Sụt giảm lớn nhất '+labMoney(a.drawdown)+'<br>Vốn giữ chỗ '+labMoney(a.held)+' · Rủi ro dự kiến '+labMoney(a.risk)+'</p>'+
     (a.stop?'<p>Cắt lỗ '+fmt(a.stop/100,2)+' · Chốt lời '+fmt(a.target/100,2)+'</p>':'')+
     (info.readonly?'<p class="warn">'+(info.sealed!=null?'Đã chốt nhóm ở '+info.sealed+' ms.':'Chỉ đọc ở mốc lịch sử này.')+'</p>':
     '<section><div class="labTitle">'+labAccounts[account]+' · Một bước = '+step+'</div><div class="row">'+labInput('labQty','Số bước')+labInput('labRisk','Rủi ro mỗi bước · '+c.currency)+
     Object.entries(labKinds).map(([k,l])=>'<button id="lab'+k+'">'+l+'</button>').join('')+'</div>'+
     '<details id="labStops"><summary>Giữ chỗ với cắt lỗ và chốt lời</summary><div class="row">'+labInput('labProtectedQty','Số bước mua')+labInput('labStop','Giá cắt lỗ')+labInput('labTarget','Giá chốt lời')+'<button id="labProtect">Kiểm tra và giữ chỗ</button></div><p>Rủi ro mỗi bước gồm khoảng từ Ask đến giá dừng và phí hai chiều. Khi Bid chạm một trong hai giá, hủy chờ và đóng phần đã mua tại Bid quan sát được. Giá nhảy có thể làm lỗ nhiều hơn dự kiến.</p><div id="labProposal"></div></details>'+
     '<p>Giữ chỗ ở Ask hiện tại, sau đó nhập số bước muốn khớp. Giá khớp mua không vượt giá giữ chỗ. Hủy phần chờ trước khi đóng toàn bộ ở Bid. Rủi ro khai báo không tự tạo lệnh dừng lỗ.</p></section>')+
     (latestRow?'<p class="'+(latestRow.result==='Đã ghi'?'':'warn')+'" role="status">'+labAccounts[latestRow.account]+' · '+(labKinds[latestRow.kind]||labTriggers[latestRow.kind])+' · '+safe(latestRow.result)+'</p>':'')+
     '<details><summary>Nhật ký · '+r.log.length+' thao tác</summary>'+benchTable(['Mốc (ms)','Sổ','Thao tác','Bước','Bid / Ask','Kết quả'],r.log.slice().reverse().map(e=>
       '<tr><td>'+e.at+'</td><td>'+labAccounts[e.account]+'</td><td>'+(labKinds[e.kind]||labTriggers[e.kind])+'</td><td>'+(e.steps??'—')+'</td><td>'+fmt(e.bid/100,2)+' / '+fmt(e.ask/100,2)+'</td><td>'+safe(e.result)+'</td></tr>'))+'</details>'
   guardReport(info,account,link)
   for(let i=0;i<3;i++)link('wallet'+i,()=>{account=i;wallets()})
   if(!info.readonly){
     if(a.locked)for(const key of ['labreserve','labfill','labProtect'])el(key).disabled=true
     for(const k of ['labProtectedQty','labStop','labTarget'])bind(k,()=>set('labProposal',''),'oninput')
     link('labProtect',()=>{set('labProposal','');return request('lab_action',{run,cmd:{kind:'reserve',account,steps:labUnits('labProtectedQty',0),stop:labUnits('labStop',2),target:labUnits('labTarget',2)}})})
   }
   if(!info.readonly)for(const kind of Object.keys(labKinds))link('lab'+kind,()=>{
      const cmd:any={kind,account}
      if(kind==='reserve'||kind==='fill')cmd.steps=labUnits('labQty',0)
      if(kind==='reserve')cmd.risk=labUnits('labRisk')
      return request('lab_action',{run,cmd})
   })
 }
 function draw(){
    pane.innerHTML='<div class="row pathTabs"><button id="labBooks" class="on">Sổ vốn ảo</button><button id="labExits">So cách thoát</button><button id="labResearch">Nhóm nghiên cứu</button><button id="labAI">Trợ lý và ngân sách</button><i></i><small>Mô phỏng · '+symbol+' · '+at+' ms'+(info.sealed!=null?' · Giá chốt':'')+(info.quote?' · Bid '+fmt(info.quote[0]/100,2)+' / Ask '+fmt(info.quote[1]/100,2):'')+'</small></div><div id="labBody"></div>'
    link('labBooks',draw)
    link('labExits',()=>exitStudy(info,request,link,reopen))
    link('labResearch',()=>researchPanel(info,request,link,reopen))
    link('labAI',()=>{el('labResearch').classList.remove('on');el('labExits').classList.remove('on');el('labBooks').classList.remove('on');el('labAI').classList.add('on');ai()})
    wallets()
 }
 async function reopen(ms,run,n,research=false){
   if(!current())return
   el('panel').close()
   await jump(ms)
   if(state.gen===gen&&state.frame.at===ms)await paperLab(run,n,research)
 }
 await request('lab_read',{run:selectedRun})
 if(current()&&info&&study!=null)await (research?researchPanel:exitStudy)(info,request,link,reopen,study)
}
bind('paperOpen',()=>paperLab())
