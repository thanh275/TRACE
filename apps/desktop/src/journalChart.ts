// Isolated playback inside the journal. Never changes the chart viewport,
// selected frame, or the state of the simulation.
namespace JournalChart {
 const fmt=(n:number)=>n.toLocaleString('vi-VN',{maximumSignificantDigits:9})
 const clock=(s:number)=>new Date(s*1000).toLocaleString('vi-VN',{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'})
 export function mount(host:HTMLElement,records:any[],t:Sim.Tab,data:any,frame:number,orders:boolean){
   let job=0,remove=()=>{},active:HTMLElement
   const panel=el('panel')
   function clear(){
     job++
     remove();remove=()=>{}
     if(active)active.replaceChildren()
     active=null
   }
   function dispose(){clear();panel.removeEventListener('close',dispose)}
   panel.addEventListener('close',dispose)
   host.querySelectorAll<HTMLDetailsElement>('.jrCard').forEach((card,i)=>{
     const item=records[i],p=orders?item.trade:null
     const start=orders?p.issued:item.time
     if(!(start>0))return
     const button=document.createElement('button'),slot=document.createElement('div')
     button.textContent='Xem lại trên nến M1'
     button.className='jrReplay'
     card.append(button,slot)
     card.ontoggle=()=>{if(!card.open&&active===slot)clear()}
     button.onclick=async()=>{
       if(active===slot){clear();return}
       clear()
       active=slot
       const id=job
       const valid=()=>job===id&&slot.isConnected&&panel.open
       slot.textContent='Đang đọc nến gốc…'
       try{
         const from=Math.max(0,start-60*60)
         const max=Math.min(data.state.last,from+604800)
         const end=Math.min(max,orders?item.at+15*60:start+Math.max(frame*4,3600))
         if(end<=from)throw Error('Không có M1 trong thời gian này.')
         const page=await call('study_window',{key:t.key,scope:data.scope,seq:data.seq,start:from,end})
         if(!valid())return
         const rows:Sim.Candle[]=page.bars
         if(!rows.length)throw Error('Kho không còn nến M1 tương ứng. Nhật ký được giữ nguyên.')
         const index=rows.findIndex(r=>r[0]>=start)
         const first=index<0?rows.length:index
         const limited=orders&&item.at>end
         const complete=rows.some(r=>r[0]===start)
         // Whitespace points keep gaps visible. Do not synthesize price or
         // advance a position through an interval with no evidence.
         const gap=rows.some((r,i)=>i&&r[0]!==rows[i-1][0]+60)
         slot.innerHTML='<div class="jrPlayback"><div class="row"><b>M1 · '+(orders?'Lệnh ảo':'Gợi ý')+'</b><i></i><button data-home>Mốc đầu</button><button data-step>+1 nến</button><button data-all>Xem hết</button></div>'+
           '<div class="jrPlot"></div><input type="range" aria-label="Nến cuối hiển thị" min="1" max="'+rows.length+'"><p data-info></p>'+
           '<small>Giờ máy · '+(orders?'Hai nhánh cùng giá vào. Mũi tên thoát chỉ nến đóng vị thế.':'Các mức giá là kế hoạch khi phát gợi ý.')+
           (gap?' Có khoảng thiếu M1.':'')+(!complete?' Chưa có nến tại mốc vào.':'')+(limited?' Chỉ hiện phần đầu trong giới hạn 7 ngày.':'')+'</small></div>'
         const lib=(window as any).LightweightCharts
         const plot=lib.createChart(slot.querySelector('.jrPlot'),{autoSize:true,layout:{background:{color:'#0b1119'},textColor:mut},grid:{vertLines:{color:grid},horzLines:{color:grid}},
           localization:{locale:'vi-VN',timeFormatter:clock},timeScale:{timeVisible:true,secondsVisible:false,minBarSpacing:.01,tickMarkFormatter:clock}})
         remove=()=>plot.remove()
         const series=plot.addSeries(lib.CandlestickSeries,{upColor:mint,downColor:red,wickUpColor:mint,wickDownColor:red,borderVisible:false,priceLineVisible:false,lastValueVisible:false,priceFormat:{type:'custom',formatter:fmt,minMove:1e-8}})
         const pins=lib.createSeriesMarkers(series,[])
         const lines=[[orders?p.entry:item.price,orders?'Vào':'Tham chiếu',gold],[orders?p.initial:item.stop,'SL gốc',red],[orders?p.target:item.target,'TP',mint]]
         for(const [price,title,color] of lines)if(price>0)series.createPriceLine({price,title,color,lineStyle:2,lineWidth:1,axisLabelVisible:true})
         const slider=slot.querySelector('input'),info=slot.querySelector<HTMLElement>('[data-info]')
         const step=slot.querySelector<HTMLButtonElement>('[data-step]')
         const times=new Set(rows.map(r=>r[0]))
         const values=rows.map(([time,open,high,low,close])=>({time,open,high,low,close}))
         const pinsAt=(until:number)=>{
           const list=[]
           const add=(time:number,text:string,color:string,buy:boolean)=>{
             if(time<=until&&times.has(time))list.push({time,text,color,position:buy?'belowBar':'aboveBar',shape:buy?'arrowUp':'arrowDown'})
           }
           const long=(orders?p.side:item.side)>0
           add(orders?start:start-60,orders?'Vào':'Gợi ý',gold,long)
           if(orders){
             for(const [e,label] of [[p.fixed,'Cố định'],[p.managed,'Chủ động']])add(e.when-60,label+' '+fmt(e.price),e.price===p.entry?gold:(e.price>p.entry)===long?mint:red,!long)
           }
           return list.sort((a,b)=>a.time-b.time)
         }
         const show=(n:number)=>{
           const size=Math.max(1,Math.min(n,values.length)),last=values[size-1]
           const points:any[]=[]
           for(let j=0;j<size;j++){
             if(j&&values[j].time!==values[j-1].time+60)points.push({time:values[j-1].time+60})
             points.push(values[j])
           }
           pins.setMarkers([])
           series.setData(points)
           pins.setMarkers(pinsAt(last.time))
           plot.timeScale().fitContent()
           slider.value=String(size);step.disabled=size===values.length
           info.textContent=clock(last.time)+' · O '+fmt(last.open)+' · H '+fmt(last.high)+' · L '+fmt(last.low)+' · C '+fmt(last.close)+' · '+size+' / '+values.length
         }
         slider.oninput=()=>show(+slider.value)
         step.onclick=()=>show(+slider.value+1)
         slot.querySelector<HTMLButtonElement>('[data-home]').onclick=()=>show(first+(orders?1:0))
         slot.querySelector<HTMLButtonElement>('[data-all]').onclick=()=>show(values.length)
         show(values.length)
         slot.scrollIntoView({block:'nearest'})
       }catch(e){if(valid()){remove();remove=()=>{};slot.textContent=String(e)}}
     }
   })
   return dispose
 }
}
