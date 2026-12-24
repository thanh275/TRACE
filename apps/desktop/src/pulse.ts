// Read-only view. The order book, recent fills and candle flow have different
// windows and must never be combined as evidence of executable liquidity.
namespace Pulse {
 type Level=[number,number]
 const number=(v:any)=>typeof v==='number'||typeof v==='string'&&v.trim()!==''?Number(v):NaN
 const positive=(v:any)=>number(v)>0&&Number.isFinite(number(v))?number(v):NaN
 const formats=new Map<number,Intl.NumberFormat>()
 const fmt=(v:number,prec=8)=>{
   if(!Number.isFinite(v))return '—'
   if(!formats.has(prec))formats.set(prec,new Intl.NumberFormat('vi-VN',{maximumFractionDigits:prec}))
   return formats.get(prec).format(v)
 }
 const clock=(v:number)=>Number.isFinite(v)?new Date(v).toLocaleTimeString('vi-VN'):'—'
 const color=(v:number)=>v>0?'up':v<0?'down':''
 const pct=(v:number)=>Number.isFinite(v)?(v>0?'+':'')+fmt(v,5)+'%':'—'
 const tile=(k:string,v:string,cls='')=>'<div><small>'+safe(k)+'</small><b class="'+cls+'">'+safe(v)+'</b></div>'
 const metric=(k:string,v:number,cls='')=>tile(k,fmt(v),cls)
 let generation=0, timer=0
 export let stream=(data:any)=>{}
 export function stop(){stream=()=>{};savedFlow=null;generation++;window.clearTimeout(timer)}
 export function flow(rows:Sim.Candle[]){
   const last=rows.at(-1)?.[0]
   const part=rows.slice(-60).filter(r=>r[0]>last-3600)
   if(!part.length||part.some(r=>!Number.isFinite(r[5])||!Number.isFinite(r[6])||r[6]<0||r[5]<r[6]))return null
   const total=part.reduce((s,r)=>s+r[5],0),buy=part.reduce((s,r)=>s+r[6],0)
   return {n:part.length,buy,sell:total-buy,delta:2*buy-total,ratio:total?100*buy/total:NaN}
 }
 function levels(rows:any,sign:number):Level[]{
   const out:Level[]=[]
   if(!Array.isArray(rows)||rows.length>10)return []
   for(const r of rows){
     if(!Array.isArray(r))return []
     const p=positive(r[0]),q=positive(r[1])
     if(!p||!q||out.length&&(p-out.at(-1)[0])*sign<=0)return []
     out.push([p,q])
   }
   return out
 }
 export function book(d:any){
   const bid=levels(d?.bids,-1),ask=levels(d?.asks,1)
   if(!bid.length||!ask.length||bid[0][0]>=ask[0][0])return null
   const spread=ask[0][0]-bid[0][0]
   const sum=(a:Level[])=>a.reduce((s,x)=>s+x[1],0)
   return {bid,ask,spread,bp:20000*spread/(bid[0][0]+ask[0][0]),ratio:100*sum(bid)/(sum(bid)+sum(ask))}
 }
 const recent=(ms:any,now:number)=>Number.isSafeInteger(ms)&&now-ms<120000&&now-ms>=-10000
 export function tape(data:any,now:number){
   if(!Array.isArray(data))return []
   return data.slice(-20).filter(x=>positive(x?.price)&&positive(x.qty)&&typeof x.isBuyerMaker==='boolean'&&recent(x.time,now))
     .map(x=>({buy:!x.isBuyerMaker,p:+x.price,q:+x.qty,at:x.time})).reverse()
 }
 let savedFlow:{rows:Sim.Candle[],end:number,length:number,html:string}
 function chartFlow(rows:Sim.Candle[]){
   if(savedFlow?.rows===rows&&savedFlow.length===rows.length&&savedFlow.end===rows.at(-1)?.[0])return savedFlow.html
   const html=renderFlow(rows)
   savedFlow={rows,end:rows.at(-1)?.[0],length:rows.length,html}
   return html
 }
 function renderFlow(rows:Sim.Candle[]){
   const last=rows.at(-1)?.[0]
   const data=new Map(rows.slice(-60).map(r=>[r[0],r]))
   const bars=Array.from({length:60},(_,i)=>data.get(last-(59-i)*60))
   const peak=Math.max(...bars.map(b=>b?.[5]||0),1e-12)
   return '<div class="plVolume" role="img" aria-label="Mua và bán chủ động từng phút trong một giờ">'+bars.map(r=>{
     if(!r)return '<div class="plGap" title="Thiếu M1"></div>'
     const sell=r[5]-r[6]
     return '<div title="'+clock(r[0]*1000)+' · Mua '+fmt(r[6])+' · Bán '+fmt(sell)+'"><span style="height:'+100*sell/peak+'%"></span><span style="height:'+100*r[6]/peak+'%"></span></div>'
   }).join('')+'</div>'
 }
 function depth(title:string,a:Level[],max:number,cls:string){
   return '<div class="plSide"><b class="'+cls+'">'+title+'</b><small>Giá · Khối lượng</small>'+a.map(([p,q])=>
     '<div style="--size:'+100*q/max+'%" class="'+cls+'"><span>'+fmt(p)+'</span><span>'+fmt(q)+'</span></div>').join('')+'</div>'
 }
 export function snapshot(t:Sim.Tab,rows:Sim.Candle[],data:any,status:string){
   const bin=t.venue==='Binance',um=t.product==='futures',base=t.symbol.slice(0,-t.currency.length)
   const now=Date.now(),last=rows.at(-1),end=(last?.[0]+60)*1000
   const bars=rows.slice(-1440).filter(r=>r[0]*1000>=end-86400000)
   const high=bars.length?Math.max(...bars.map(r=>r[2])):NaN,low=bars.length?Math.min(...bars.map(r=>r[3])):NaN
   const fresh=bin&&t.online&&data?.symbol===t.symbol&&data?.product===t.product&&recent(data?.received,now)&&now-data.received<45000?data:null
   const raw=fresh?.['ticker/24hr']
   const live=recent(raw?.closeTime,now)&&positive(raw?.lastPrice)&&positive(raw?.lowPrice)&&positive(raw?.highPrice)&&+raw.highPrice>=+raw.lastPrice&&+raw.lowPrice<=+raw.lastPrice?raw:null
   const move=live?number(live.priceChangePercent):(last?.[4]/bars[0]?.[1]-1)*100
   const interval=live?'24h':bars.length===1440?'24h M1':bars.length?bars.length+' nến M1':'chưa có M1'
   const info=book(fresh?.depth),fills=tape(fresh?.trades,now)
   const localVolume=bin&&bars.length&&bars.every(b=>Number.isFinite(b[5]))?bars.reduce((s,b)=>s+b[5],0):NaN
   const lastTime=live?.closeTime||end
   const age=Number.isFinite(lastTime)&&!recent(lastTime,now)?new Date(lastTime).toLocaleDateString('vi-VN')+' ':''
   const caption=(live?'Giá theo thống kê 24h':bin?'Đóng M1':t.next?'Bid M1':'Đóng M1')+' · '+age+clock(lastTime)
   const strip=el('pulseStrip')
   const stripHtml=(!bin&&t.online?'<div><small>Bid trực tiếp</small><b id="plLiveBid">—</b></div>':'')+metric(caption,live?+live.lastPrice:last?.[4],color(move))+tile('Thay đổi · '+interval,pct(move),color(move))+
     metric('Cao · '+interval,live?+live.highPrice:high)+metric('Thấp · '+interval,live?+live.lowPrice:low)+
     (live?metric('KL 24h · '+base,number(live.volume))+metric('Giá trị 24h · '+t.currency,number(live.quoteVolume))+metric('Số khớp 24h',number(live.count)):
       metric('Biên độ '+interval,high-low)+metric('Mở M1',last?.[1])+(bin?metric('KL · '+base+' / '+interval,localVolume):''))
   if(!el('plJump'))strip.innerHTML='<button id="plJump">Thị trường ↓</button>'
   if(strip.dataset.last!==stripHtml){
     while(strip.firstChild!==el('plJump'))strip.firstChild.remove()
     strip.insertAdjacentHTML('afterbegin',stripHtml);strip.dataset.last=stripHtml
   }
   el('plJump').onclick=()=>el('pulseDesk').scrollIntoView({block:'start'})
   const flow60=bin?flow(rows):null
   let html='<div class="row plHead"><h3>Thị trường · '+safe(t.symbol)+(um?' / USDⓈ-M':bin?' / Spot':' / Exness')+'</h3><i></i><small>'+safe(status)+'</small>'+(bin&&t.online?'<button id="plRefresh">Cập nhật</button>':'')+'</div>'
   if(um){
     const m=fresh?.premiumIndex,oi=fresh?.openInterest
     const mark=recent(m?.time,now)?positive(m.markPrice):NaN,index=mark?positive(m.indexPrice):NaN
     html+='<div class="plGrid">'+metric('Mark · giá đánh dấu',mark)+metric('Index · giá chỉ số',index)+
       tile('Mark so với Index',pct((mark/index-1)*100))+tile('Funding gần nhất',pct(mark?100*number(m.lastFundingRate):NaN))+
       tile('Funding kế tiếp',mark&&Number.isSafeInteger(m.nextFundingTime)&&m.nextFundingTime>now?new Date(m.nextFundingTime).toLocaleString('vi-VN'):'—')+
       metric('Hợp đồng mở · '+base,recent(oi?.time,now)?number(oi.openInterest):NaN)+'</div><small>Funding là số tham khảo của sàn. Sổ chỉ tính kỳ đã xác minh từ lịch sử funding.</small>'
   }
   if(flow60){
     const f=flow60
     html+='<div class="plGrid">'+metric('Mua chủ động · '+base,f.buy,'up')+metric('Bán chủ động · '+base,f.sell,'down')+metric('Delta · '+base,f.delta,color(f.delta))+tile('Tỷ lệ mua',fmt(f.ratio,2)+(Number.isFinite(f.ratio)?'%':''))+
       metric('Spread · '+t.currency,info?.spread)+tile('Chênh lệch · bp',fmt(info?.bp,3))+'</div><small>Khối lượng đã khớp · '+f.n+'/60 nến M1 kết thúc lúc '+clock(end)+'. Delta = mua trừ bán. Spread lấy từ sổ lệnh. Rê chuột trên cột để xem từng phút.</small>'+chartFlow(rows)
   }
   if(bin&&t.online){
     const max=info?Math.max(...[...info.bid,...info.ask].map(x=>x[1])):1
     html+='<div class="plMarket"><div><h4>Sổ lệnh · '+safe(base)+'</h4>'+(info?
       '<div class="plScale"><span style="width:'+info.ratio+'%"></span></div><small>Khối lượng chờ mua '+fmt(info.ratio,1)+'% · chờ bán '+fmt(100-info.ratio,1)+'% trong tối đa 10 mức mỗi bên</small><div class="plBook">'+
       depth('Bid · Mua',info.bid,max,'up')+depth('Ask · Bán',info.ask,max,'down')+'</div>':'<small>Chưa có độ sâu hợp lệ.</small>')+
       '</div><div><h4>Khớp gần đây · bên chủ động</h4>'+(fills.length?'<small>Giờ địa phương · Giá · Lượng '+safe(base)+'</small><div class="plTape">'+fills.map(f=>
         '<div class="'+(f.buy?'up':'down')+'"><span>'+clock(f.at)+'</span><span>'+(f.buy?'Mua':'Bán')+' '+fmt(f.p)+'</span><span>'+fmt(f.q)+'</span></div>').join('')+'</div>':'<small>Chưa có khớp mới trong hai phút.</small>')+'</div></div>'
   }
   if(!bin||!t.online){
     html+='<div class="plGrid">'+[5,15,60,240,1440].map(n=>{
       const r=rows.at(-n),v=r&&r[0]+n*60===end/1000?(last[4]/r[1]-1)*100:NaN
       return tile('Biến động '+Sim.label(n*60),pct(v),color(v))
     }).join('')+'</div><small>Dựa trên nến M1 đã đóng. Thiếu nến trong khoảng thì bỏ trống.'+(!bin?' Nguồn này không có sổ lệnh và khối lượng mua/bán chủ động của toàn thị trường.':'')+'</small>'
   }
   const desk=el('pulseDesk'),btn=el('plRefresh'),scroll=desk.querySelector('.plTape')?.scrollTop
   if(!btn)desk.innerHTML=html
   else{
     const body=document.createElement('div')
     body.innerHTML=html
     const head=desk.firstElementChild
     head.querySelector('small').textContent=body.querySelector('small').textContent
     body.firstElementChild.remove()
     const existing=Array.from(desk.children as HTMLCollection).slice(1)
     const children=Array.from(body.children)
     children.forEach((node,i)=>{
       if(!existing[i])desk.append(node)
       else if(!node.isEqualNode(existing[i]))existing[i].replaceWith(node)
     })
     for(const node of existing.slice(children.length))node.remove()
     if(scroll&&desk.querySelector('.plTape'))desk.querySelector('.plTape').scrollTop=scroll
   }
 }
 // Update only the live quote cell. The historical statistics remain closed M1.
 export function bid(price:number){
   const value=el('plLiveBid')
   if(!value)return
   const text=price>0?fmt(price):'—'
   if(value.textContent!==text)value.textContent=text
 }
 export function mount(t:Sim.Tab,rows:Sim.Candle[]){
   stop()
   const id=generation
   const enabled=t.online&&t.venue==='Binance'&&!(window as any).__labTest
   snapshot(t,rows,null,enabled?'Đang cập nhật…':'Từ kho trên máy')
   if(!enabled)return
   let busy=false,rest:any=null,message='Đang cập nhật…',last=0,feed:any,signature=''
   const render=()=>{
     if(id!==generation)return
     last=Date.now()
     const cached=last-rest?.received<45000?rest:null
     const ws=feed&&(feed.depth||feed.trades||feed['ticker/24hr']||feed.premiumIndex)
     const data=ws?{...feed,openInterest:cached?.openInterest}:cached
     const status=ws?'WebSocket · '+(feed.depth?'10 mức giá':'chờ sổ lệnh')+(t.product==='futures'?' · Hợp đồng mở theo ảnh chụp':''):message
     snapshot(t,rows,data,status)
     const button=el('plRefresh')
     if(button){button.onclick=refresh;button.disabled=busy;button.textContent=busy?'Đang đọc…':'Cập nhật'}
   }
   stream=data=>{
     if(data.symbol!==t.symbol||data.product!==t.product)return
     feed=data
     if(Date.now()-last<100)return
     const next=[data.depth?.lastUpdateId||data.depth?.u,data['ticker/24hr']?.closeTime,
       data.premiumIndex?.time,data.trades?.at(-1)?.time,data.trades?.at(-1)?.price,Date.now()-rest?.received<45000].join('|')
     if(next===signature)return
     signature=next;render()
   }
   async function refresh(event?:Event){
     if(id!==generation||busy)return
     if(!event&&t.product==='spot'&&feed?.depth&&feed?.['ticker/24hr']&&Date.now()-feed.received<3000){
       timer=window.setTimeout(refresh,15000);return
     }
     busy=true
     window.clearTimeout(timer)
     const button=el('plRefresh')
     if(button){button.disabled=true;button.textContent='Đang đọc…'}
     let data:any=null,issue=''
     try{
       data=await call('market_info',{kind:'pulse',key:t.key})
       const errors=Object.entries(data.errors||{})
       issue=errors.length&&errors.every(([,v])=>v===-1001)?'HTTPS quá thời gian chờ':errors.length&&errors.every(([,v])=>v===-1003||v===-1006)?'Chưa phân giải được tên miền Binance':errors.map(([k,v])=>k+' '+v).join(' · ')
     }catch(e){issue=String(e).slice(0,100)}
     busy=false
     if(id!==generation)return
     const has=data?.depth||data?.['ticker/24hr']||data?.trades||data?.premiumIndex||data?.openInterest
     if(data?.ws)issue='Nến M1, sổ lệnh và khối lượng mở chưa được xác nhận qua HTTPS'
     else if(data?.http===403||data?.http===451)issue='Sàn từ chối truy cập'
     else if(data?.ws===false)issue='Cả HTTPS và WebSocket chưa trả báo giá'
     rest=data
     message=data?.ws?'Báo giá WebSocket · '+clock(data.received):data?.retry?'Sàn giới hạn lượt đọc':has?'Ảnh chụp · '+clock(data.received)+' · dự phòng':'Chưa có bảng giá mới · dùng nến đã lưu'
     if(issue)message+=' · '+issue
     render()
     timer=window.setTimeout(refresh,Math.max(has?15000:30000,Math.min(86400,data?.retry||0)*1000))
   }
   void refresh()
 }
}
