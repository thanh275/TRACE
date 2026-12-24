namespace MarketForm {
 type Tab=Sim.Tab
 const field=(k:string)=>el('ws-'+k)
 const value=(k:string)=>field(k).value
 const item=(key:string,title:string)=>'<option value="'+safe(key)+'">'+safe(title)+'</option>'
 const quote=(prod:string,s:string)=>prod==='metal'?'USD':prod==='forex'?s.slice(3):'USDT'
 const money=(n:number)=>n.toLocaleString('vi-VN',{maximumFractionDigits:8})
 const decimals=(bp:number)=>bp==null?'':String(+((bp/100).toFixed(10)))
 const fallback={spot:['BTCUSDT','ETHUSDT','SOLUSDT','BNBUSDT','XRPUSDT'],futures:['BTCUSDT','ETHUSDT','BNBUSDT'],metal:['XAUUSD','XAGUSD','XPTUSD','XPDUSD'],forex:['EURUSD','USDJPY','GBPUSD','USDCHF','AUDUSD','USDCAD','NZDUSD','EURJPY']}
 const names={BTC:'Bitcoin',ETH:'Ethereum',XAU:'Vàng',XAG:'Bạc',XPT:'Bạch kim',XPD:'Palladium',SOL:'Solana',BNB:'BNB',EUR:'Euro',USD:'Đô la Mỹ',GBP:'Bảng Anh',AUD:'Đô la Úc',CAD:'Đô la Canada',JPY:'Yên Nhật'}
 const cache=new Map<string,{at:number,rows:string[]}>()
 const numSlot=(n:number)=>'API '+String(n).padStart(2,'0')
 export function apiLabel(t:Tab){
   return (t.apiSlot??1)?t.venue+' · '+numSlot(t.apiSlot??1):(t.venue==='Exness'?'Chưa gắn API Exness':'Binance · Chỉ dữ liệu công khai')
 }
 export function profileFields(){
   return '<div class="mfWide mfProfile"><label>Tài khoản API của sàn<select id="ws-apiSlot"></select></label>'+
     '<button type="button" id="ws-addAPI">＋ Thêm API</button><small id="ws-apiNote" role="status"></small></div>'
 }
 export function pairFields(t?:Tab){
   return '<label>Cặp giao dịch<select id="ws-symbol" required>'+(t?item(t.symbol,t.symbol):'')+'</select></label>'+
    (t?'':'<div class="mfWide mfCatalog"><input aria-label="Lọc danh mục" type="search" id="ws-filter" placeholder="Tìm theo mã hoặc tên, ví dụ Bitcoin"><button id="ws-refresh" type="button">Tải lại danh mục</button><small role="status" id="ws-catalog"></small></div>')
 }
 export function capitalFields(t?:Tab){
    return '<label>Đòn bẩy mô phỏng<select id="ws-leverage"></select></label><small class="mfWide" id="ws-marginNote"></small><label>Đồng tiền vốn<select id="ws-unit"></select></label><label>Vốn mô phỏng<input required id="ws-capital" step="0.01" min="0.01" type="number" value="'+(t?(t.fundAmount??t.capital)/100:'')+'"></label>'+
      '<div id="ws-exchange" class="mfWide" hidden><label><span id="ws-rateName"></span><input type="number" step="any" min="0.000000000001" max="1000000000000" id="ws-rate" placeholder="Nhập tỷ giá dùng cho lần mô phỏng này"></label><span id="ws-equivalent"></span></div>'
 }
 export function costFields(t?:Tab){
   const entry=(key:string,label:string,n:number)=>'<label>'+label+'<input id="ws-'+key+'" type="number" step="any" min="0" max="100" placeholder="Chưa xác định" value="'+decimals(n)+'"></label>'
   return '<div class="mfWide mfCosts"><div class="row"><b>Chi phí mô phỏng</b><i></i><button type="button" id="ws-published">Dùng phí công bố</button><button type="button" id="ws-fees">Đọc phí tài khoản</button><button type="button" id="ws-estimate">Đo trượt giá</button></div><button hidden type="button" id="ws-spread">Đo riêng spread · 5 nến M1</button>'+
     (t?'':'<div class="mfAuto"><label><input type="checkbox" id="ws-autoSlip" checked> Tự đo khi chọn cặp</label><label><input type="checkbox" id="ws-autoFee"> Tự đọc phí bằng khóa đã lưu khi chọn cặp</label></div>')+
     '<div class="mfRates">'+entry('fee','Phí mua (%)',t?.feeBp)+entry('sell','Phí bán (%)',t?.sellBp??t?.feeBp)+entry('slip','Trượt giá mỗi chiều (%)',t?.slipBp)+'</div>'+
     '<div id="ws-swaps" hidden><div class="mfRates"><label>Swap mua<input type="number" step="any" id="ws-swapLong" value="'+(t?.swapLong??'')+'"></label><label>Swap bán<input type="number" step="any" id="ws-swapShort" value="'+(t?.swapShort??'')+'"></label></div><small id="ws-rollover"></small></div>'+
     '<div id="ws-maint" hidden><label>Ký quỹ duy trì cố định (%) · tùy chọn<input id="ws-maintenancePct" type="number" step="any" min="0.000001" max="99" placeholder="Theo bậc BTCUSDT" value="'+(t?.maintenancePct??'')+'"></label><small>Để trống dùng biểu BTCUSDT tháng 6/2025. Mã khác cần nhập tỷ lệ. Nhập tay sẽ thay thế toàn bộ bậc cho mô phỏng.</small></div>'+
     '<small id="ws-reference"></small><small id="ws-feeStatus" role="status"></small><small id="ws-slipStatus" role="status"></small>'+
     '<small>Ưu tiên phí tài khoản khi đọc thành công. Phí công bố là mức tham khảo. TK 01, TK 02… là sổ ảo. Mục còn trống sẽ bị bỏ qua trong kết quả. Có thể nhập tay.</small></div>'
 }
 export function evidence(t:Tab){
    return {swapLong:t.swapLong,swapShort:t.swapShort,maintenancePct:t.maintenancePct,leverage:Sim.leverage(t),apiSlot:t.apiSlot??1,feeBp:t.feeBp,sellBp:t.sellBp??t.feeBp,flatFee:t.flatFee,feeOrigin:t.feeOrigin,slipBp:t.slipBp,spreadCost:t.spreadCost,spreadBp:t.spreadBp,sampleMs:t.sampleMs,sampleN:t.sampleN,sampleWindow:t.sampleWindow,sampleTime:t.sampleTime,fundCurrency:t.fundCurrency,fundAmount:t.fundAmount,fx:t.fx}
 }
 export function marginLabel(t:Tab,p:number,n:number){
    if(!t.short||!(p>0&&n>0))return ''
    return row('Giá trị vị thế',money(p*n)+' '+t.currency)+row('Ký quỹ ước tính · '+Sim.leverage(t)+'×',money(Sim.margin(t,p,n))+' '+t.currency)+(t.symbol==='XAUUSD'?row('Lot lý thuyết',money(n/100)):'')
 }
 export function costLabel(t:Tab){
   return (t.flatFee!=null?money(t.flatFee)+' '+t.currency+'/đơn vị mỗi chiều':t.feeBp==null?'Chưa trừ phí':'Phí mua '+decimals(t.feeBp)+'% · bán '+decimals(t.sellBp??t.feeBp)+'%')+
     (t.feeOrigin==='spotSchedule'||t.feeOrigin==='umSchedule'?' (taker công bố)':t.feeOrigin==='proSchedule'?' (ước tính theo biểu phí Pro)':t.feeOrigin==='account'?' theo tài khoản':t.feeBp!=null?' (nhập tay)':'')+
     (t.slipBp==null?' · chưa tính trượt giá':' · trượt giá '+decimals(t.slipBp)+'%'+(t.sampleMs==null?' (nhập tay)':t.slipBp===0?' (chưa thấy trong mẫu)':' (ước tính)'))+
     (t.spreadCost!=null&&t.venue==='Exness'?' · spread '+(t.sampleMs==null?'M1':'trực tiếp')+' '+decimals(t.spreadCost)+'% mỗi chiều':'')
 }
 function reading(sample:any){
    if(sample?.spreadCost!=null&&sample.sampleMs==null)return 'Spread M1 '+decimals(sample.spreadBp)+'% · trung vị 5 nến đến '+new Date(sample.sampleTime*1000).toLocaleString('vi-VN')+'. Cộng một nửa mỗi chiều. Trượt giá tính riêng.'
    return sample?.sampleMs!=null?'RTT '+sample.sampleMs+' ms · '+sample.sampleN+' mẫu · khoảng quan sát '+sample.sampleWindow+' ms · spread '+decimals(sample.spreadBp)+'%'+(sample.spreadCost?' (chia hai chiều)':'')+' · '+new Date(sample.sampleTime*1000).toLocaleString('vi-VN')+'. Ước tính theo giá tốt nhất, chưa xét độ sâu.'+(sample.slipBp===0?' Mẫu chưa thấy giá đi bất lợi. Khi khớp vẫn có thể trượt giá.':''):'Đo mức biến động bất lợi của Bid/Ask trong vài giây. Chưa có giá khớp thật.'
 }
 export function attach(t:Tab,copy:boolean,peers:Tab[]){
   const form=el('wsForm')
   const active=()=>el('wsForm')===form && el('panel').open
   let product=value('product'),symbols:string[]=[],version=0,feeSeq=0,slipSeq=0
   let flat=t?.flatFee,origin=t?.feeOrigin,source:any=t?.sampleTime!=null?evidence(t):null
   const exness=()=>product==='metal'||product==='forex'
   const slot=()=>+value('apiSlot')
   const locked=!!t&&!copy&&exness()&&!!t.next
   let profileSeq=0,slots:number[]=[],adding=false
   const selected=()=>quote(value('product'),value('symbol'))
   const put=(k:string,s:string)=>field(k).textContent=s
   const schedule=()=>product==='spot'?'spotSchedule':product==='futures'?'umSchedule':'proSchedule'
   const published=()=>{
     if(!value('symbol')||exness()&&!slot())return
     feeSeq++;flat=null;origin=schedule()
     field('fees').disabled=false
     field('fee').value=field('sell').value=exness()?'0':product==='spot'?'0.1':'0.05'
     labels()
   }
   field('published').onclick=published
   const labels=()=>{put('feeStatus',origin===schedule()&&!exness()?'Dùng phí taker công bố cho cả hai chiều. Chưa xác minh ưu đãi riêng.':flat!=null?'Theo sàn · '+money(flat)+' '+selected()+'/đơn vị mỗi chiều':origin==='proSchedule'?'Ước tính theo biểu phí Pro, chưa có phí riêng của mã.':origin==='account'?'Đã lưu mức phí từ sàn.':(value('fee')!==''?'Phí đã nhập, chưa xác minh. ':'')+'Chọn Đọc phí tài khoản để lấy mức hiện tại.');put('slipStatus',reading(source))}
   function controls(){
     field('spread').hidden=!exness()
     const q=selected(),shared=value('shared')==='shared'
     const wallet=shared&&peers.find(x=>x.shared&&x.currency===q&&(x.account||1)===+value('account')&&(copy||x.key!==t?.key))
     const units=[...new Set([q,'VND','USD','USDT','EUR','MYR','JPY','GBP','AUD','SGD','THB',t?.fundCurrency].filter(Boolean))]
     if(field('unit').dataset.quote!==q){
       field('unit').innerHTML=units.map(x=>item(x,x)).join('')
       field('unit').dataset.quote=q
       field('unit').value=t?.fundCurrency||q
       field('rate').value=t?.fx&&t.fundCurrency!==q?t.fx:''
     }
     field('capital').readOnly=field('unit').disabled=!!wallet
     if(wallet){field('unit').value=q;field('capital').value=wallet.capital/100}
     const fx=value('unit')!==q
     field('exchange').hidden=!fx
     field('rate').required=fx;field('rate').disabled=!fx
     put('rateName','1 '+q+' tương ứng bao nhiêu '+value('unit')+'?')
     put('equivalent',+value('rate')>0?'Vốn tính lệnh ≈ '+money(Math.round(+value('capital')*100/+value('rate'))/100)+' '+q:'Không tự giả định tỷ giá. Sổ lệnh dùng '+q+'.')
     field('swaps').hidden=!exness()
     field('maint').hidden=product!=='futures'
     put('rollover',q+(value('symbol')==='XAUUSD'?' / lot 100 oz':' / đơn vị cơ sở')+' mỗi đêm. Số âm là trả, dương là nhận. Chỉ nhập 0 khi đã xác nhận miễn phí. Để trống sẽ cô lập lệnh qua đêm. Lịch thường 21/22 UTC, gấp ba '+(value('symbol')==='USDCAD'?'thứ Năm':'thứ Tư')+'. Chưa điều chỉnh ngày lễ.')
     const lev=field('leverage')
     const capital=Math.round(+value('capital')*100/(fx?+value('rate'):1))/100
     const cap=product==='spot'?1:product==='futures'?125:q!=='USD'?2000:capital>=100000?500:capital>=30000?1000:2000
     if(lev.dataset.product!==product||lev.dataset.cap!==String(cap)){
       const old=lev.dataset.product===product?+lev.value:t?.product===product?Sim.leverage(t):1
       const list=exness()?[1,2,5,10,20,50,100,200,400,500,1000,2000]:[1,2,3,5,10,20,25,50,75,100,125]
       lev.innerHTML=list.filter(n=>n<=cap).map(n=>item(String(n),n===1?'1× · vốn tự có':exness()?'1:'+n:n+'×')).join('')
       lev.value=String(old<=cap&&list.includes(old)?old:1)
       lev.dataset.product=product;lev.dataset.cap=String(cap)
     }
     lev.disabled=product==='spot'
     const terms=exness()?'Pro · không hoa hồng. Spread biến động, swap theo mức đã nhập. Chỉ áp dụng nếu là tài khoản Pro.':(product==='spot'?'Spot · maker 0,10% · taker 0,10%':'USDⓈ-M vĩnh cửu · maker 0,02% · taker 0,05%')+' · hạng thường, chưa tính VIP, BNB, thuế hoặc ưu đãi theo cặp.'
     put('reference',terms)
     field('published').disabled=!value('symbol')||exness()&&!slot()
     field('published').textContent=exness()?'Dùng phí Pro':'Dùng phí công bố'
     put('marginNote',product==='spot'?'Spot dùng vốn tự có.':('Ký quỹ ban đầu ước tính '+money(100/+lev.value)+'% giá trị vị thế. Giới hạn rủi ro giữ nguyên. '+(exness()?'Mức thật tùy vốn và pháp nhân. '+(value('symbol')==='XAUUSD'?'1 lot = 100 oz. Khi tăng ký quỹ (HMR), giới hạn có thể còn 1:200–1:1000. ':'')+'Chưa áp dụng HMR tự động. ':'Ký quỹ riêng, thanh lý theo Mark Price, funding theo kỳ đã xác nhận. Chưa gồm phí thanh lý. ' )+'Chỉ thay đổi sổ ảo.'))
     field('rr').disabled=value('rrMode')==='auto'
     set('wsHint',(wallet?'Dùng vốn chung '+q+' cùng '+wallet.symbol+'. ':'')+(product==='spot'?'Spot chỉ mua và bán lượng đã có.':'Mô phỏng hai chiều khi sản phẩm hỗ trợ.')+(+value('frame')<60?' Nến M1 không đủ cho khung giây.':''))
   }
   function clearCosts(){
     feeSeq++;slipSeq++;flat=origin=source=null
     for(const k of ['fee','sell','slip','swapLong','swapShort','maintenancePct'])field(k).value=''
     for(const k of ['fees','estimate','spread'])field(k).disabled=!value('symbol')
     labels();controls()
   }
   function filter(){
      const query=value('filter').trim().toUpperCase(),previous=value('symbol')
      const rows=symbols.map(x=>{const q=quote(product,x),b=x.slice(0,-q.length);return [x,b+' / '+q+(names[b]?' · '+names[b]:'')]}).filter(([x,name])=>x.includes(query)||name.toUpperCase().includes(query))
      field('symbol').innerHTML=item('',rows.length?'Chọn trong '+rows.length+' cặp':'Không tìm thấy mã')+rows.map(([k,v])=>item(k,v)).join('')
      if(rows.some(x=>x[0]===previous))field('symbol').value=previous
      if(previous!==value('symbol'))clearCosts()
   }
   async function load(refresh=false){
      const id=++version
      product=value('product')
      field('filter').value=''
      // A catalogue refresh must not reset manually entered costs on an unchanged pair.
      if(!refresh){symbols=fallback[product];filter();clearCosts()}
      if(exness()&&!slot()){put('catalog','Chọn API Exness để tải danh mục. Hiện đang dùng mẫu ngoại tuyến.');return}
      const cacheKey=product+'·'+(exness()?slot():0)
      const cached=cache.get(cacheKey)
      if(!refresh && cached && Date.now()-cached.at<600000){symbols=cached.rows;filter();put('catalog','Danh mục sàn · '+symbols.length+' mã');return}
      if((window as any).__labTest){put('catalog','Mẫu kiểm thử');return}
      put('catalog',refresh?'Đang cập nhật danh mục…':'Đang hỏi sàn · đang hiển thị danh sách ngoại tuyến.')
      try{
        const r=await call('market_info',{kind:'catalog',product,apiSlot:slot()})
        if(id!==version||!active())return
        symbols=r.symbols;cache.set(cacheKey,{at:Date.now(),rows:symbols});filter()
        put('catalog','Danh mục sàn · '+symbols.length+' mã'+(product==='spot'||product==='futures'?' định giá USDT':' thuộc tài khoản thử nghiệm'))
      }catch(e){if(id===version&&active())put('catalog',(refresh?'Giữ danh sách trước. ':'Danh sách ngoại tuyến · chưa xác minh với sàn. ')+String(e))}
   }
   // Group fee and latency requests into one Exness session. Keep separate
   // sequence numbers so editing either field invalidates only that result.
   function request(fees:boolean,estimate:boolean){
      if(!active()||!value('symbol'))return
      if(fees&&estimate&&exness()&&slot()){
        const both=call('market_info',{kind:'costs',symbol:value('symbol'),product,apiSlot:slot()})
        read(true,both);read(false,both)
      }else{
        if(fees)read(true)
        if(estimate)read(false)
      }
   }
   async function read(fee:boolean,both?:Promise<any>){
      const symbol=value('symbol'),id=fee?++feeSeq:++slipSeq,button=field(fee?'fees':'estimate'),status=fee?'feeStatus':'slipStatus'
      if(!symbol)return
      if((fee||exness())&&!slot()){button.disabled=false;put(status,'Chọn hoặc thêm API của sàn trước.');return}
      const valid=()=>active()&&(fee?feeSeq:slipSeq)===id
      button.disabled=true
      if(!fee)field('spread').disabled=true
      put(status,fee?'Đang đọc biểu phí của mã này…':'Đang đo giá và thời gian phản hồi…')
      try{
        const kind=fee?'fees':'estimate'
        const r=both?(await both)[kind]:await call('market_info',{kind,symbol,product,apiSlot:slot()})
        if(r.error)throw Error(r.error)
        if(!valid())return
        if(fee){
          origin=r.schedule?'proSchedule':'account';flat=r.flat??null
          field('fee').value=decimals(r.buy);field('sell').value=decimals(r.sell)
          put(status,r.note+(flat!=null?' '+money(flat)+' '+selected()+'/đơn vị.':''))
        }else{
          field('slip').value=decimals(r.slip)
          source={slipBp:r.slip,sampleMs:r.rtt,sampleWindow:r.window,sampleN:r.samples,sampleTime:Math.floor(Date.now()/1000),spreadBp:r.spread,spreadCost:r.spreadCost}
          put(status,reading(source))
        }
      }catch(e){if(valid())put(status,'Chưa cập nhật. Giữ nguyên ô hiện có. '+String(e))}
      finally{if(valid()){button.disabled=false;if(!fee)field('spread').disabled=false}}
   }
   for(const k of ['shared','frame','rrMode','account','capital','unit','rate','leverage'])field(k).oninput=controls
   field('unit').oninput=()=>{field('rate').value='';controls()}
   for(const k of ['fee','sell'])field(k).oninput=()=>{feeSeq++;flat=null;origin='manual';field('fees').disabled=false;put('feeStatus','Phí nhập thủ công. Cần đủ cả hai chiều.')}
   field('slip').oninput=()=>{
     slipSeq++
     if(source?.sampleMs!=null)source=null
     field('spread').disabled=field('estimate').disabled=false
     put('slipStatus',source?reading(source):'Trượt giá thủ công. Chưa cộng spread riêng.')
   }
   field('spread').onclick=async()=>{
     const symbol=value('symbol')
     if(!symbol||!slot()||!exness()){put('slipStatus','Chọn cặp và API Exness trước.');return}
     const id=++slipSeq
     field('spread').disabled=field('estimate').disabled=true
     put('slipStatus','Đang đối chiếu 5 nến M1 Bid và Ask…')
     try{
       const r=await call('market_info',{kind:'spread',product,symbol,apiSlot:slot()})
       if(!active()||id!==slipSeq)return
       if(source?.sampleMs!=null)field('slip').value=''
       source={sampleN:5,sampleWindow:60000,sampleTime:r.end,spreadBp:r.spread,spreadCost:r.spreadCost}
       put('slipStatus',reading(source))
     }catch(e){if(active()&&id===slipSeq)put('slipStatus','Giữ nguyên chi phí hiện có. '+String(e))}
     finally{if(active()&&id===slipSeq)field('spread').disabled=field('estimate').disabled=false}
   }
   field('fees').onclick=()=>read(true);field('estimate').onclick=()=>read(false)
   if(!t){
     field('product').onchange=()=>{
       product=value('product');version++;field('symbol').value='';field('autoFee').checked=false
       clearCosts();profiles();load()
     }
     function auto(fees=true,estimate=true){
       if((window as any).__labTest||!value('symbol'))return
       const f=feeSeq,s=slipSeq
       const feeOn=()=>fees&&field('autoFee').checked&&f===feeSeq
       const slipOn=()=>estimate&&field('autoSlip').checked&&s===slipSeq
       if(feeOn())field('fees').disabled=true
       if(slipOn())field('spread').disabled=field('estimate').disabled=true
       setTimeout(()=>{if(active())request(feeOn(),slipOn())},400)
     }
     for(const fee of [false,true]){
       const toggle=field(fee?'autoFee':'autoSlip')
       toggle.onchange=()=>{
         if(toggle.checked){auto(fee,!fee);return}
         if(fee)feeSeq++;else {slipSeq++;field('spread').disabled=!value('symbol')}
         field(fee?'fees':'estimate').disabled=!value('symbol')
         put(fee?'feeStatus':'slipStatus',fee?'Đã tắt tự đọc phí. Giữ giá trị hiện có.':reading(source))
       }
     }
     field('symbol').onchange=()=>{clearCosts();if(!exness())published();auto()}
     field('filter').oninput=filter
     field('refresh').onclick=()=>load(true)
   }
   function renderProfiles(chosen:number){
     const title=exness()?'Exness Demo':'Binance'
     const choices=[...new Set([...slots,chosen])].filter(Boolean).sort((a,b)=>a-b)
     field('apiSlot').innerHTML=item('0',exness()?'Ngoại tuyến · chưa chọn API':'Công khai · không dùng khóa')+
       choices.map(n=>item(String(n),title+' · '+numSlot(n)+(slots.includes(n)?'':' · chưa xác minh'))).join('')
     field('apiSlot').value=String(chosen)
     field('apiSlot').disabled=locked||adding
     field('addAPI').disabled=locked||adding||slots.length>=99
     if(!t){field('autoFee').disabled=!chosen;if(!chosen)field('autoFee').checked=false}
     put('apiNote',locked?'Đã gắn lịch sử Exness. Dùng tab mới để đổi nguồn giá.':(chosen?
       'Chỉ dùng API này cho dữ liệu tài khoản của tab. Có thể chọn lại ở cặp khác.':
       exness()?'Cần khóa Demo chỉ đọc để truy vấn danh mục và giá.':'Xem giá không cần khóa. Chọn API để tra phí tài khoản.'))
   }
   function changeProfile(n:number){
     renderProfiles(n)
     if(!t)field('autoFee').checked=false
     clearCosts()
     if(!t&&exness()){field('symbol').value='';load()}
   }
   function preferred(){
     const account=+value('account')
     const venue=exness()?'Exness':'Binance'
     const ids=new Set(peers.filter(x=>x.venue===venue&&(x.account||1)===account).map(x=>x.apiSlot??1))
     const n=ids.size===1?[...ids][0]:account
     return slots.includes(n)?n:0
   }
   async function profiles(){
     const id=++profileSeq,initial=t&&!copy?(t.apiSlot??1):0
     slots=[];renderProfiles(initial);field('addAPI').disabled=true
     if((window as any).__labTest){slots=[1,2];renderProfiles(initial);return}
     try{
       const result=await call('market_info',{kind:'profiles',product,apiSlot:0})
       if(id!==profileSeq||!active())return
       slots=result.slots
       const chosen=t&&!copy?initial:preferred()
       if(slot()!==chosen){
         const useSchedule=!exness()&&origin===schedule()
         changeProfile(chosen)
         if(useSchedule)published()
       }
       else renderProfiles(chosen)
     }catch(e){if(id===profileSeq&&active())put('apiNote','Chưa kiểm tra được Keychain. '+String(e))}
   }
   field('apiSlot').onchange=()=>changeProfile(slot())
   field('account').oninput=()=>{
     if(!locked&&preferred()!==slot())changeProfile(preferred())
     controls()
   }
   field('addAPI').onclick=async()=>{
     if(adding||locked)return
     const n=Array.from({length:99},(_,i)=>i+1).find(x=>!slots.includes(x))
     if(!n)return
     const old=slot()
     adding=true;renderProfiles(old)
     field('product').disabled=field('account').disabled=true
     put('apiNote','Nhập '+numSlot(n)+' trong hộp thoại bảo mật của TRACE-Vault. Khóa được lưu trên Mac.')
     try{
       const r=await call('market_info',{kind:'addProfile',product,apiSlot:n})
       if(!active())return
       adding=false
       if(r.saved){slots.push(n);changeProfile(n);put('apiNote','Đã lưu '+numSlot(n)+' trên Mac. Bấm Lưu tab để gắn với cặp này.')}
       else renderProfiles(old)
     }catch(e){if(active()){adding=false;renderProfiles(old);put('apiNote',String(e))}}
     finally{if(active()){field('product').disabled=!!t;field('account').disabled=!!t&&!copy}}
   }
   profiles()
   if(!t)load()
   if(copy)clearCosts()
   controls();labels()
   return (tab:any)=>{
     controls()
     if(adding)throw Error('Hoàn tất hoặc hủy nhập API.')
     tab.apiSlot=slot()
     tab.leverage=+value('leverage')
     for(const k of ['swapLong','swapShort','maintenancePct']){
       if((k==='maintenancePct'?product==='futures':exness())&&value(k)!=='')tab[k]=+value(k)
       else delete tab[k]
     }
     if(!tab.symbol)throw Error('Chọn cặp trong danh sách sàn.')
     if(field('fees').disabled||field('estimate').disabled)throw Error('Đang tra dữ liệu. Chờ kết quả trước khi lưu.')
     if((value('fee')==='')!==(value('sell')===''))throw Error('Cần nhập đủ phí mua và phí bán hoặc bỏ trống cả hai.')
     const bp=k=>value(k)===''?null:+(+value(k)*100).toFixed(8)
     const unit=value('unit'),fx=unit===selected()?1:+value('rate')
     if(!(fx>0))throw Error('Cần tỷ giá quy đổi vốn.')
     const amount=Math.round(+value('capital')*100)
     Object.assign(tab,{fundCurrency:unit,fundAmount:amount,fx,capital:Math.round(amount/fx),feeBp:bp('fee'),sellBp:bp('sell'),slipBp:bp('slip'),flatFee:flat??null,feeOrigin:origin??null})
     if(source)for(const k of ['sampleMs','sampleWindow','sampleTime','sampleN','spreadBp','spreadCost'])tab[k]=source[k]
   }
 }
}
