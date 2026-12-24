// Offline OHLC replay only. No model approval, notifications or external orders.
namespace Sim {
 export type Tab={key:string,study?:number,swapLong?:number,swapShort?:number,maintenancePct?:number,leverage?:number,download?:any,latestBar?:number,account?:number,apiSlot?:number,advisor?:string,autoLocal?:boolean,product:string,symbol:string,frame:number,capital:number,currency:string,shared:boolean,wallet:string,risk:number,rr:number|null,rrMode:string,short:boolean,notify:boolean,paper:boolean,market:string,venue:string,count:number,fundCurrency?:string,fundAmount?:number,fx?:number,flatFee?:number,sellBp?:number,spreadCost?:number,spreadBp?:number,sampleMs?:number,sampleWindow?:number,sampleN?:number,sampleTime?:number,feeOrigin?:string,feeBp?:number,slipBp?:number,researchAlerts?:boolean,indicators?:{k:string,n:number}[],online?:boolean,reviewFrom?:number,next?:number,sourceError?:string}
 export type Candle=number[] // UTC opening second, open, high, low, close
 export type Idea={tab:Tab,time:number,side:number,distance:number,rr:number}
 export type Trade=Idea & {entry:number,qty:number,stop:number,target:number,exit?:number,end?:number,pnl?:number,status:string,carry?:number,collateral?:number,warned?:boolean,maintenance?:number}
 export const frames=[1,3,5,10,15,30,60,180,300,900,1800,3600,14400,43200,86400,259200,604800]
 export function label(n:number){return n<60?n+'s':n<3600?'M'+n/60:n<86400?'H'+n/3600:n===604800?'W1':'D'+n/86400}
 export function canNotify(t:Tab,frame:number){return t.notify && (frame===t.frame||frame>300)}
 export function aggregate(rows:Candle[],seconds:number){
   const result:Candle[]=[]
   if(seconds<60)return result
   const shift=seconds===604800?345600:0
   let bar:Candle=null,prev=0
   for(const [time,o,h,l,c,volume,buy] of rows){
     if(time!==prev+60)bar=null
     if((time-shift)%seconds===0)bar=[time,o,h,l,c]
     prev=time
     if(!bar)continue
     bar[2]=Math.max(bar[2],h);bar[3]=Math.min(bar[3],l);bar[4]=c
     if(volume!=null){bar[5]=(bar[5]||0)+volume;bar[6]=(bar[6]||0)+buy}
     if(time+60===bar[0]+seconds){result.push(bar);bar=null}
   }
   return result
 }
 // A simple reference for exercising the books. Only completed candles are visible.
 export function ideas(tab:Tab,rows:Candle[]):Idea[]{
   const out:Idea[]=[]
   let streak=0
   for(let i=0;i<rows.length;i++){
     const [time,,,,price]=rows[i]
     streak=i&&time===rows[i-1][0]+tab.frame?streak+1:1
     if(streak<21)continue
     let high=0,low=Infinity,range=0
     for(let j=i-20;j<i;j++){
       high=Math.max(high,rows[j][2]);low=Math.min(low,rows[j][3])
       range+=rows[j][2]-rows[j][3]
     }
     const side=price>high?1:price<low&&tab.short?-1:0
     const distance=range/20
     if(!side||distance<=0)continue
     const estimate=Math.round((high-low)/distance*100)/100
     const rr=tab.rrMode==='fixed'?tab.rr/100:Math.max(estimate,tab.rrMode==='minimum'?tab.rr/100:0)
     if(rr>0)out.push({tab,time:time+tab.frame,side,distance,rr})
   }
   return out
 }
 export function costs(t:Tab,side:number){
   const buy=((t.feeBp||0)+(t.slipBp||0)+(t.spreadCost||0))/10000
   const sell=buy+((t.sellBp??t.feeBp??0)-(t.feeBp||0))/10000
   return [side>0?buy:sell,side>0?sell:buy,t.flatFee||0]
 }
 // Each invocation is one independent quote-currency wallet. Do not count unsettled
 // proceeds or a close during a minute as money available at that minute's open.
 export function leverage(t:Tab){
   return ['metal','forex','futures'].includes(t.product)?Math.max(1,t.leverage||1):1
 }
 export const margin=(t:Tab,price:number,qty:number)=>price*qty/leverage(t)
 // Same paper convention as advisor/financing.rs, evaluated on raw M1 only.
 export function maintenance(t:Tab,n:number){
   if(t.maintenancePct!=null)return n*t.maintenancePct/100
   if(t.symbol!=='BTCUSDT')return NaN
   let prev=0,total=0
   for(const [limit,bp] of [[.3,40],[.8,50],[3,65],[12,100],[70,200],[100,250],[230,500],[480,1000],[600,1250],[800,1500],[1200,2500],[1800,5000]]){
     total+=(Math.min(n,limit*1e6)-prev)*bp/10000
     if(n<=limit*1e6)return total
     prev=limit*1e6
   }
   return NaN
 }
 export function nights(time:number,code:string){
   const d=new Date(time*1000),day=d.getUTCDay(),month=d.getUTCMonth()+1,sun=d.getUTCDate()-day
   const summer=month===3?sun>=8:month===11?sun<1:month>=4&&month<=10
   if(!day||day===6||d.getUTCMinutes()!==0||d.getUTCHours()!==(summer?21:22))return 0
   return day===(code==='USDCAD'?4:3)?3:1
 }
 function financing(p:Trade,c:Candle,touched:boolean){
   const t=p.tab,um=t.product==='futures',long=p.side===1,held=c[0]>p.time
   if(!um&&t.product!=='metal'&&t.product!=='forex')return
   const m=um?c[7] as unknown as number[]:c.slice(1,5)
   if(!Array.isArray(m)||![4,6].includes(m.length)||!m.every(Number.isFinite)){p.status='Thiếu Mark Price M1';return}
   if(held&&um){
     if(m.length!==6){p.status='Chưa xác minh funding';return}
     p.carry-=p.side*p.qty*m[4]*m[5]
   }else if(held){
     const mult=nights(c[0],t.symbol),per=long?t.swapLong:t.swapShort
     if(mult&&per==null){p.status='Chưa xác nhận swap';return}
     if(mult)p.carry+=mult*per*p.qty/(t.symbol==='XAUUSD'?100:1)
   }
   const equity=(x:number)=>p.collateral+p.carry+p.qty*p.side*(x-p.entry)
   const mm=(x:number)=>um?maintenance(t,x*p.qty):0
   let safe=m[0],hit=m[long?2:1]
   p.maintenance=mm(hit)
   if(!Number.isFinite(p.maintenance)){p.status='Thiếu bậc ký quỹ';return}
   if(!um&&equity(hit)<=.3*margin(t,p.entry,p.qty))p.warned=true
   if(equity(hit)>p.maintenance)return
   if(touched){p.status='Chưa rõ thứ tự thoát và thanh lý';return}
   if(equity(safe)<=mm(safe))hit=safe
   else for(let i=0;i<54;i++){
     const mid=(safe+hit)/2
     if(equity(mid)<=mm(mid))hit=mid
     else safe=mid
   }
   p.maintenance=mm(hit)
   p.exit=hit
   p.status=um?'Thanh lý ước tính':'Stop out ước tính'
 }
 export function replay(capital:number,history:Map<string,Candle[]>,signals:Idea[]){
   const orders:Trade[]=[]
   const open:Trade[]=[]
   const cursors=new Map<string,number>()
   let cash=capital
   function advance(key:string,until:number){
     const rows=history.get(key)||[]
     let i=cursors.get(key)||0
     const p=open.find(t=>t.tab.key===key)
     if(!p||p.status!=='Mở')return
     while(i<rows.length&&rows[i][0]<until){
       const [time,o,h,l]=rows[i]
       if(time!==p.time&&(!i||rows[i-1][0]!==time-60)){p.status='Thiếu nến';break}
       const buy=p.side===1
       const stopped=buy?l<=p.stop:h>=p.stop,hit=buy?h>=p.target:l<=p.target
       const gapStop=buy?o<=p.stop:o>=p.stop,gapTarget=buy?o>=p.target:o<=p.target
       financing(p,rows[i++],stopped||hit)
       if(p.exit==null&&p.status!=='Mở')break
       if(p.exit==null&&!stopped&&!hit)continue
       if(stopped&&hit&&!gapStop&&!gapTarget){p.status='Chạm cả hai';break}
       p.exit??=gapStop?o:gapTarget||hit?p.target:p.stop
       p.end=time+60
       const [rate,out,flat]=costs(p.tab,p.side)
       p.pnl=((p.exit-p.entry)*p.side-p.entry*rate-p.exit*out-2*flat)*p.qty+p.carry
       if(p.status==='Mở')p.status=gapStop||!gapTarget&&stopped?'SL':'TP' 
       cash+=p.qty*(p.entry*(1/leverage(p.tab)+rate)+flat)+p.pnl
       open.splice(open.indexOf(p),1)
       break
     }
     cursors.set(key,i)
   }
   for(const idea of [...signals].sort((a,b)=>a.time-b.time||a.tab.key.localeCompare(b.tab.key))){
     const {tab,time,side,distance,rr}=idea
     if(!tab.paper||(!tab.short&&side<0)||![1,-1].includes(side)||distance<=0||rr<=0)continue
     for(const p of [...open])advance(p.tab.key,time)
     if(open.some(p=>p.tab.key===tab.key)||cash<=0)continue
     const rows=history.get(tab.key)||[]
     let i=cursors.get(tab.key)||0
     while(i<rows.length&&rows[i][0]<time)i++
     cursors.set(tab.key,i)
     if(rows[i]?.[0]!==time)continue
     const entry=rows[i][1],stop=entry-side*distance,target=entry+side*distance*rr
     const [rate,out,flat]=costs(tab,side)
     const qty=Math.min(cash/(entry*(1/leverage(tab)+rate)+flat),Math.min(cash,capital)*(tab.risk/10000)/(distance+entry*rate+stop*out+2*flat))
     if(![stop,target,qty].every(x=>Number.isFinite(x)&&x>0))continue
     const trade={...idea,entry,stop,target,qty,carry:0,collateral:tab.product==='futures'?margin(tab,entry,qty):cash-qty*(entry*rate+flat),status:'Mở'}
     cash=Math.max(0,cash-qty*(entry*(1/leverage(tab)+rate)+flat))
     open.push(trade);orders.push(trade)
   }
   for(const p of [...open])advance(p.tab.key,Infinity)
   return orders
 }
}

namespace Sim {
 // Local similarity analysis. Every candidate and its full outcome must precede
 // the query window. Results are descriptive, never a validation receipt.
 export function infer(tab:Tab,rows:Candle[]){
   const last=rows.length-1,span=20,wait=4
   const none={status:'short',side:0,entry:0,target:0,stop:0,qty:0,rr:0,n:0,move:0}
   if(last<2*span+wait)return none
   let start=last
   while(start>0&&rows[start][0]-rows[start-1][0]===tab.frame&&last-start<4000)start--
   if(last-start<2*span+wait)return none
   function features(i:number){
     const close=rows[i][4]
     let total=0,buys=0,gain=0,loss=0,width=0,max=0,min=Infinity
     for(let j=i-span+1;j<=i;j++){
       const [,o,h,l,c,v,b]=rows[j],delta=c-(j>i-span+1?rows[j-1][4]:o)
       gain+=Math.max(delta,0);loss+=Math.max(-delta,0)
       max=Math.max(max,h);min=Math.min(min,l)
       width+=h-l;total+=v||0;buys+=b||0
     }
     const unit=width/span
     return {unit,x:[gain+loss?gain/(gain+loss):.5,max>min?(close-min)/(max-min):.5,
       unit?Math.tanh((close-rows[i-4][4])/(4*unit)):0,
       unit?Math.tanh((close-rows[i-19][1])/(19*unit)):0,
       total?buys/total:.5]}
   }
   const query=features(last)
   if(!query.unit)return {...none,status:'flat'}
   const pool:{i:number,d:number,unit:number}[]=[]
   for(let i=start+span-1;i<=last-span-wait;i++){
      const f=features(i)
      if(f.unit>0)pool.push({i,d:f.x.reduce((s,v,j)=>s+(v-query.x[j])**2,0),unit:f.unit})
   }
   pool.sort((a,b)=>a.d-b.d||b.i-a.i)
   const neighbors:typeof pool=[]
   for(const p of pool){
     if(neighbors.every(q=>Math.abs(q.i-p.i)>=wait))neighbors.push(p)
     if(neighbors.length>=Math.ceil(Math.sqrt(pool.length)))break
   }
   if(neighbors.length<8)return none
   function median(v:number[]){
     v.sort((a,b)=>a-b)
     return (v[Math.floor((v.length-1)/2)]+v[Math.floor(v.length/2)])/2
   }
   const moves=neighbors.map(({i,unit})=>(rows[i+wait][4]-rows[i][4])/unit)
   const move=median(moves)
   const side=Math.sign(move)
   const summary={...none,status:'watch',n:neighbors.length,move}
   if(!side||side<0&&!tab.short||moves.reduce((s,x)=>s+x,0)*side<=0)return summary
   const excursions=neighbors.map(({i,unit})=>{
     const prices=rows.slice(i+1,i+wait+1)
     const high=Math.max(...prices.map(x=>x[2]))-rows[i][4]
     const low=rows[i][4]-Math.min(...prices.map(x=>x[3]))
     return {loss:(side===1?low:high)/unit,gain:(side===1?high:low)/unit}
   })
   const risk=Math.max(1,median(excursions.map(x=>x.loss)))
   const estimate=median(excursions.map(x=>x.gain))/risk
   const rr=tab.rrMode==='fixed'?tab.rr/100:Math.floor(estimate*100)/100
   if(rr<=0||tab.rrMode==='minimum'&&rr<tab.rr/100)return summary
   const entry=rows[last][4],distance=risk*query.unit
   const stop=entry-side*distance,target=entry+side*distance*rr
   const [rate,out,flat]=costs(tab,side)
   const qty=Math.min(tab.capital/100/(entry*(1/leverage(tab)+rate)+flat),tab.capital/100*tab.risk/10000/(distance+entry*rate+stop*out+2*flat))
   if(![stop,target,qty].every(x=>isFinite(x)&&x>0))return summary
   return {...summary,status:'scenario',side,entry,stop,target,qty,rr}
 }
}
