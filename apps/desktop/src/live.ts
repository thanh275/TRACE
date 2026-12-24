// Visual layer only. No provisional prices enter the store, AI or paper ledger.
namespace Live {
 type Tab=Sim.Tab
 const valid=(v:any)=>(typeof v==='number'||typeof v==='string')&&+v>0&&Number.isFinite(+v)
 const recent=(ms:number,now:number)=>Number.isSafeInteger(ms)&&ms>0&&ms<=now+2000&&now-ms<3000
 export const key=(t:Tab)=>[t.product,t.symbol,t.venue==='Exness'?t.apiSlot||1:0].join(':')
 export function urls(t:Tab){
   if(!t.online||t.venue!=='Binance'||!/^[A-Z0-9]{5,22}$/.test(t.symbol))return []
   const s=t.symbol.toLowerCase(),common=s+'@ticker/'+s+'@kline_1m',book=s+'@depth10@100ms'
   if(t.product==='spot')return ['wss://data-stream.binance.vision/stream?streams='+s+'@trade/'+common+'/'+book]
   if(t.product==='futures')return ['wss://fstream.binance.com/market/stream?streams='+s+'@aggTrade/'+common+'/'+s+'@markPrice@1s',
     'wss://fstream.binance.com/public/stream?streams='+book]
   return []
 }
 export class State {
   constructor(public tab:Tab){}
   price=0; at=0; received=0; depthAt=0; depthId=0; tradeId=0; candleAt=0
   depth:any; ticker:any; mark:any; trades:any[]=[]; bar:Sim.Candle; partial=true
   bucket=0;count=0;rate=0
   // Spot publishes a cumulative M1 snapshot every few seconds. Extend it
   // only across contiguous trade IDs. Drop interim sums on any gap.
   private volumeId=0
   retryAt={market:0,book:0}
   view(now:number){
     const tick=recent(this.at,now)&&recent(this.received,now)
     const candle=recent(this.candleAt,now)&&this.bar?.[0]===Math.floor(now/60000)*60
     const source=tick&&this.bar?.[0]===Math.floor(this.at/60000)*60?(this.tab.venue==='Exness'?'bid':'trade'):candle?'M1':''
     const retry=(at:number)=>at>now?' · thử lại sau '+Math.ceil((at-now)/1000)+'s':''
     return {source,market:retry(this.retryAt.market),book:retry(this.retryAt.book)}
   }
   private tail:{id:number,q:number,buy:number}[]=[]
   private tailStart=0
   private addVolume(id:number,q:number,buy:number){
     if(!this.volumeId||id<=this.volumeId)return
     if(id!==this.volumeId+1){this.volumeId=0;this.bar.length=5;return}
     this.bar[5]+=q;this.bar[6]+=buy;this.volumeId=id
   }
   issue='Đang kết nối'; stops:(()=>void)[]=[]
   quote(bid:number,ask:number,at:number,now:number){
     if(!valid(bid)||!valid(ask)||ask<bid||!recent(at,now)||at<this.at)return false
     this.depth={bids:[[bid]],asks:[[ask]]};this.depthAt=at
     this.tick(bid,at,now)
     return true
   }
   private tick(p:number,ts:number,now:number){
     const sec=Math.floor(now/1000)
     if(sec!==this.bucket){this.rate=sec===this.bucket+1?this.count:0;this.count=0;this.bucket=sec}
     this.count++
     this.price=p;this.at=ts;this.received=now;this.issue=''
     const minute=Math.floor(ts/60000)*60,b=this.bar
     if(!b||minute>b[0]){this.bar=[minute,p,p,p,p];this.partial=true;this.volumeId=0;this.tail=[];this.tailStart=0}
     else if(minute===b[0]){b[2]=Math.max(p,b[2]);b[3]=Math.min(p,b[3]);b[4]=p}
   }
   accept(packet:any,now:number){
     const d=packet?.data,s=this.tab.symbol,um=this.tab.product==='futures'
     if(!d||d.s!==undefined&&d.s!==s)return false
     const channel=(name:string)=>packet.stream===s.toLowerCase()+'@'+name
     if(channel('depth10@100ms')){
       const id=um?d.u:d.lastUpdateId,depth=um?{bids:d.b,asks:d.a,u:id}:d
       if(!Number.isSafeInteger(id)||id<=this.depthId||um&&!recent(d.E,now)||!Pulse.book(depth))return false
       this.depthId=id;this.depth=depth;this.depthAt=um?d.E:now
       return true
     }
     if(d.s!==s||!recent(d.E,now))return false
     if(channel(um?'aggTrade':'trade')){
       const id=um?d.a:d.t
       if(!Number.isSafeInteger(id)||id<=this.tradeId||!valid(d.p)||!valid(d.q)||typeof d.m!=='boolean'||!recent(d.T,now)||d.T<this.at)return false
       this.tradeId=id
       this.trades.push({price:+d.p,qty:+d.q,time:d.T,isBuyerMaker:d.m})
       if(this.trades.length>20)this.trades.shift()
       const included=!um&&id<=this.volumeId&&this.bar?.[0]===Math.floor(d.T/60000)*60
       const close=this.bar?.[4]
       this.tick(+d.p,d.T,now)
       if(included)this.bar[4]=close
       if(!um&&this.bar[0]===Math.floor(d.T/60000)*60){
         const q=+d.q,buy=d.m?0:q
         this.addVolume(id,q,buy)
         this.tail.push({id,q,buy})
         if(this.tail.length-this.tailStart>8192)this.tailStart++
         if(this.tailStart>4096){this.tail=this.tail.slice(this.tailStart);this.tailStart=0}
       }
     }else if(channel('kline_1m')){
       const k=d.k
       if(!k||k.s!==s||k.i!=='1m'||k.t%60000||!Number.isSafeInteger(k.t)||k.t>now+2000||now-k.t>=63000||
         d.E<=this.candleAt||k.t/1000<(this.bar?.[0]||0)||![k.o,k.h,k.l,k.c].every(valid)||
         +k.h<Math.max(+k.c,+k.o)||+k.l>Math.min(+k.c,+k.o)||!(+k.v>=+k.V&&+k.V>=0&&Number.isFinite(+k.v)))return false
       this.candleAt=d.E
       const b=this.bar?.[0]===k.t/1000?this.bar:null
       this.bar=[k.t/1000,+k.o,Math.max(+k.h,b?.[2]||0),Math.min(+k.l,b?.[3]||Infinity),b&&this.at>=k.t&&(um?this.at>=d.E:!(k.L>this.tradeId))?this.price:+k.c,+k.v,+k.V]
       if(!um&&Number.isSafeInteger(k.L)&&k.L>0){
         if(!b){this.tail=[];this.tailStart=0}
         this.volumeId=k.L
         while(this.tailStart<this.tail.length&&this.tail[this.tailStart].id<=k.L)this.tailStart++
         for(let i=this.tailStart;i<this.tail.length&&this.volumeId;i++){
           const x=this.tail[i];this.addVolume(x.id,x.q,x.buy)
         }
       }else this.volumeId=0
       this.partial=false
     }else if(channel('ticker')&&valid(d.c)&&d.E>(this.ticker?.closeTime||0)){
       this.ticker={lastPrice:d.c,priceChangePercent:d.P,highPrice:d.h,lowPrice:d.l,volume:d.v,quoteVolume:d.q,count:d.n,closeTime:d.E}
     }else if(um&&channel('markPrice@1s')&&valid(d.p)&&d.E>(this.mark?.time||0)){
       this.mark={markPrice:d.p,indexPrice:d.i,lastFundingRate:d.r,nextFundingTime:d.T,time:d.E}
     }else return false
     return true
   }
   snapshot(now:number){
     const data:any={symbol:this.tab.symbol,product:this.tab.product,received:now}
     if(recent(this.depthAt,now))data.depth=this.depth
     if(recent(this.at,now))data.trades=this.trades
     if(recent(this.ticker?.closeTime,now))data['ticker/24hr']=this.ticker
     if(recent(this.mark?.time,now))data.premiumIndex=this.mark
     return data
   }
 }
 const states=new Map<string,State>()
 let active:string,frame=0,watch=0
 function queue(){if(!frame)frame=requestAnimationFrame(paint)}
 function connect(state:State,url:string){
   let socket:WebSocket,timer=0,attempt=0,stopped=false,last=0
   const lane=url.includes('/public/stream?')?'book':'market'
   function retry(){
     if(stopped)return
     socket=null
     if(lane==='market')state.issue='Đang nối lại'
     const wait=Math.min(30000,1000*2**attempt++)+Math.random()*350
     state.retryAt[lane]=Date.now()+wait
     timer=window.setTimeout(open,wait)
     queue()
   }
   function open(){
     if(stopped)return
     state.retryAt[lane]=0
     try{socket=new WebSocket(url)}catch{return retry()}
     const ws=socket
     last=Date.now()
     ws.onmessage=e=>{
       if(ws!==socket||stopped||typeof e.data!=='string'||e.data.length>65536)return
       let msg:any
       try{msg=JSON.parse(e.data)}catch{return}
       const now=Date.now()
       if(!state.accept(msg,now))return
       attempt=0;last=now
       if(active===key(state.tab)||msg.data?.e==='trade'||msg.data?.e==='aggTrade')queue()
     }
     ws.onclose=()=>{if(socket===ws)retry()}
     ws.onerror=()=>ws.close()
   }
   const watchdog=window.setInterval(()=>{
     if(socket&&Date.now()-last>15000){const old=socket;retry();old.close()}
   },1000)
   state.stops.push(()=>{stopped=true;clearInterval(watchdog);clearTimeout(timer);socket?.close()})
   open()
 }
 export function sync(tabs:Tab[]){
   if(typeof window==='undefined'||(window as any).__labTest)return
   const want=new Map(tabs.filter(t=>t.online).map(t=>[key(t),t]))
   for(const [k,state] of states)if(!want.has(k)){
     state.stops.forEach(stop=>stop());states.delete(k)
   }
   for(const [k,t] of want)if(!states.has(k)){
     const state=new State(t);states.set(k,state)
     for(const url of urls(t))connect(state,url)
   }
   if(!states.size){clearInterval(watch);watch=0}
   else if(!watch)watch=window.setInterval(queue,400)
 }
 if(typeof window!=='undefined'){
   (window as any).traceLive=(e:any)=>{
     const state=states.get([e.product,e.symbol,e.slot].join(':'))
     if(!state||state.tab.venue!=='Exness')return
     if(e.issue){state.issue=e.issue;state.at=state.depthAt=0;state.bar=null}
     else if(!state.quote(e.bid,e.ask,e.at,Date.now()))return
     queue()
   }
 }
 export function unbind(){active=null}
 export function bind(t:Tab){
   active=t&&key(t)
   const band=el('liveBand')
   if(!band)return
   band.hidden=!states.has(active)
   if(band.hidden)return
   band.innerHTML='<b id="lvState"></b><strong id="lvPrice"></strong><span id="lvBook"></span><span id="lvFlow"></span><small id="lvClock"></small>'
   queue()
 }
 const fmt=new Intl.NumberFormat('vi-VN',{maximumFractionDigits:8})
 const stamp=(ts:number)=>new Date(ts).toTimeString().slice(0,8)+'.'+String(ts%1000).padStart(3,'0')
 function paint(){
   frame=0
   const s=states.get(active),now=Date.now()
   if(!active)return
   for(const node of Array.from(document.querySelectorAll<HTMLElement>('#wsDownloads [data-live]'))){
     const st=states.get(node.dataset.live)
     const text=st&&recent(st.at,now)?'  ● '+fmt.format(st.price):''
     if(node.textContent!==text)node.textContent=text
   }
   if(!s||!el('lvState')||el('liveBand')?.hidden)return
   const view=s.view(now),live=view.source==='trade'||view.source==='bid',book=recent(s.depthAt,now),ex=s.tab.venue==='Exness'
   const write=(id:string,text:string)=>{const node=el(id);if(node.textContent!==text)node.textContent=text}
   const badge=el('lvState')
   badge.className=live?'fresh':'waiting'
   write('lvState',live?'● LIVE':view.source==='M1'?'Nến M1 · chờ khớp':(s.issue||'Chờ giá mới')+view.market)
   write('lvPrice',live?(ex?'Bid ':'Khớp ')+fmt.format(s.price):view.source==='M1'?'C '+fmt.format(s.bar[4]):'—')
   write('lvBook',book?(ex?'':'Bid '+fmt.format(+s.depth.bids[0][0])+'   ')+'Ask '+fmt.format(+s.depth.asks[0][0])+(ex?'   Spread '+fmt.format(+s.depth.asks[0][0]-s.price):''):'Chờ Bid / Ask'+view.book)
   const b=s.bar
   write('lvFlow',view.source&&b?.length===7&&recent(s.candleAt,now)?'M1  Mua '+fmt.format(b[6])+'   Bán '+fmt.format(b[5]-b[6]):'')
   const current=Math.floor(now/1000)
   const rate=s.bucket===current?s.rate:s.bucket===current-1?s.count:0
   write('lvClock',view.source==='M1'?'M1 · '+stamp(s.candleAt):s.received?(live?rate+' bản tin giá/s · ':'')+'Nhận '+stamp(s.received)+(live?'':' · '+Math.max(0,Math.floor((now-s.received)/1000))+' giây trước'):'Chưa nhận giá')
   ChartDesk.preview(s.tab,b,!!view.source,s.partial,view.source==='M1')
   if(ex)Pulse.bid(live?s.price:0)
   else Pulse.stream(s.snapshot(now))
 }
}
