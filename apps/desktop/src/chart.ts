type Study={k:string,n:number,color:string,off?:boolean}
type Point={t:number,p:number}
const el=(id:string)=>document.getElementById(id) as any
const canvas=el('plot') as HTMLCanvasElement,ctx=canvas.getContext('2d')!
const mint='#68e6c0',red='#ff8692',gold='#f6bf70',mut='#99aec3',grid='#1c2b3a'
let step=8,offset=0,shift=0,scaleY=1,hover:any,drag:any,drawing=false,first:Point,editing=-1
let chart:any,candles:any,lines:any[]=[],geom:any,computed:any[]=[]
const fmt=(p:number,d=3)=>!valid(p)?'—':p.toFixed(d).replace('.',',')
const clock=(ms:number)=>String(Math.floor(ms/60000)).padStart(2,'0')+':'+String(Math.floor(ms/1000)%60).padStart(2,'0')+','+String(ms%1000).padStart(3,'0')
const bars=():Bar[]=>state.frame?.bars||[]
const oscillator=k=>!['SMA','WMA','HMA','EMA','BB','DC','KC','DEMA','TEMA','VWMA','RMA','TRIMA','ZLEMA','ALMA','LINREG','MIDPOINT','MEDIAN','HL2','TYP'].includes(k)
function fit(){step=Math.max(2,(canvas.clientWidth-110)/Math.max(8,bars().length));step=Math.min(step,54);offset=shift=0;scaleY=1;hover=null;chart?.timeScale().fitContent();paint()}
function segment(x,y,x2,y2,color,w=1){ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(x2,y2);ctx.lineWidth=w;ctx.strokeStyle=color;ctx.stroke()}
function word(v,x,y,color=mut){ctx.fillStyle=color;ctx.fillText(v,x,y)}
function ohlc(b:Bar){el('ohlc').textContent=b?clock(b.time*1000)+'   O '+fmt(b.o)+'   H '+fmt(b.h)+'   L '+fmt(b.l)+'   C '+fmt(b.c)+flowLabel(b):'Đang chờ sự kiện đầu tiên'}
function refreshStudies(){
 computed=prefs.studies.map((s:Study)=>({...s,data:calc(s,bars())}))
 if(studyPreview&&studyPreview.gen===state.gen)computed.push({...studyPreview,data:calc(studyPreview,bars())})
 if(chart&&!depthMode)renderTV()
 paint()
}
function changeEngine(){
 chart?.remove();chart=null;lines=[];canvas.hidden=el('engine').value==='lwc';el('lwc').hidden=!canvas.hidden
 if(canvas.hidden){
 const lib=(window as any).LightweightCharts
 chart=lib.createChart(el('lwc'),{autoSize:true,layout:{background:{color:'#0b1119'},textColor:mut},grid:{vertLines:{color:grid},horzLines:{color:grid}},timeScale:{timeVisible:true,secondsVisible:true,tickMarkFormatter:(x)=>clock(x*1000).slice(0,5)},localization:{timeFormatter:x=>clock(x*1000)},rightPriceScale:{autoScale:false}})
 candles=chart.addSeries(lib.CandlestickSeries,{upColor:mint,downColor:red,borderVisible:false,wickUpColor:mint,wickDownColor:red,priceFormat:{type:'price',precision:3,minMove:.001}})
 chart.subscribeCrosshairMove(p=>ohlc(bars().find(b=>b.time===p.time)??bars().at(-1)))
 chart.subscribeClick(e=>{if(e.time!=null&&e.point) pick({t:e.time,p:candles.coordinateToPrice(e.point.y)})})
 renderTV();chart.timeScale().fitContent()
 }else fit()
}
function renderTV(){
 const lib=(window as any).LightweightCharts
 candles.setData(bars().map(b=>({time:b.time,open:b.o,high:b.h,low:b.l,close:b.c})))
 for(const series of lines)chart.removeSeries(series)
 lines=[]
 const add=(data,color,pane)=>{let s=chart.addSeries(lib.LineSeries,{color,lineWidth:2,priceLineVisible:false,lastValueVisible:false},pane);s.setData(data);lines.push(s)}
 let pane=0
 for(const s of computed.filter(s=>!s.off)){
 let j=oscillator(s.k)?++pane:0
 for(const data of s.data)add(data.flatMap((value,i)=>valid(value)?[{time:bars()[i].time,value}]:[]),s.color,j)
 }
 if(state.meta.mask&1)volumeTV(lib,++pane)
 for(let l of prefs.lines)if(l.every(a=>a.t<=bars().at(-1)?.time))add(l.map(a=>({time:a.t,value:a.p})).sort((a,b)=>a.time-b.time),gold,0)
}
function paint(){
 if(!state.meta||canvas.hidden)return
 const w=canvas.clientWidth,h=canvas.clientHeight,d=devicePixelRatio||1
 if(!w||!h)return
 if(canvas.width!==Math.round(w*d)||canvas.height!==Math.round(h*d)){canvas.width=Math.round(w*d);canvas.height=Math.round(h*d)}
 ctx.setTransform(d,0,0,d,0,0);ctx.clearRect(0,0,w,h);ctx.font='11px ui-monospace,monospace'
 let data=bars(),osc=computed.filter(s=>!s.off&&oscillator(s.k)),W=w-82,H=h-28,flow=state.meta.mask&1?H*.23:0,body=H-flow,top=osc.length?body*.69:body
 if(!data.length){geom=null;word('Bấm Phát để xem nến đầu tiên',40,60);return}
 const end=W-Math.max(20,step/2)+offset
 const X=i=>end+(i-data.length+1)*step,I=x=>Math.round((x-end)/step)+data.length-1
 let start=Math.max(0,I(0)-1),stop=Math.min(data.length,I(W)+2)
 let range=data.slice(start,stop);if(!range.length)range=data
 let lo=Math.min(...range.map(b=>b.l)),hi=Math.max(...range.map(b=>b.h)),dy=top*.80*scaleY/Math.max(.06,hi-lo),mid=(lo+hi)/2
 const Y=p=>top/2+shift+(mid-p)*dy,P=y=>mid+(top/2+shift-y)/dy
 geom={X,I,Y,P,W,top}
 for(let j=1;j<=6;j++){let y=top*j/7;segment(0,y,W,y,grid);if(Math.abs(y-Y(data.at(-1).c))>15)word(fmt(P(y)),W+8,y+4)}
 let gap=Math.ceil(92/step)
 for(let i=Math.ceil(start/gap)*gap;i<stop;i+=gap){let x=X(i);segment(x,0,x,H,grid);word(clock(data[i].time*1000).slice(0,5),Math.max(3,x-14),H+17)}
 ctx.save();ctx.beginPath();ctx.rect(0,0,W,top);ctx.clip()
 for(let i=start;i<stop;i++){
 let b=data[i],x=X(i),bw=Math.min(36,Math.max(1,step*.72)),color=b.c>=b.o?mint:red
 segment(x,Y(b.h),x,Y(b.l),color);ctx.fillStyle=color;ctx.fillRect(x-bw/2,Math.min(Y(b.c),Y(b.o)),bw,Math.max(1,Math.abs(Y(b.c)-Y(b.o))))}
 function path(a,color,yFn,alpha){ctx.beginPath();let prev=false;for(let i=start;i<stop;i++){if(valid(a[i])){if(!prev)ctx.moveTo(X(i),yFn(a[i]));else ctx.lineTo(X(i),yFn(a[i]));prev=true}else prev=false}
 ctx.strokeStyle=color;ctx.globalAlpha=alpha;ctx.lineWidth=1.55;ctx.stroke();ctx.globalAlpha=1}
 for(const s of computed.filter(s=>!s.off&&!oscillator(s.k)))s.data.forEach((a,j)=>path(a,s.color,Y,j?.7:1))
 prefs.lines.forEach(([a,b],j)=>{if(Math.max(a.t,b.t)>data.at(-1).time)return
 segment(X(a.t/state.frame.seconds),Y(a.p),X(b.t/state.frame.seconds),Y(b.p),gold,2);for(const p of [a,b]){ctx.fillStyle=j===editing?'white':gold;ctx.beginPath();ctx.arc(X(p.t/state.frame.seconds),Y(p.p),4,0,7);ctx.fill()}})
 if(first&&hover)segment(X(first.t/state.frame.seconds),Y(first.p),hover.x,hover.y,gold)
 ctx.restore()
 let last=data.at(-1),yy=Y(last.c)
 if(yy>8&&yy<top-8){ctx.setLineDash([3,4]);segment(0,yy,W,yy,'#488d80');ctx.setLineDash([]);word(fmt(last.c),W+8,yy+4,mint)}
 osc.forEach((s,j)=>{
 let size=(body-top)/osc.length,y0=top+j*size,values=s.data.flat().filter(valid),min=Math.min(...values),max=Math.max(...values)
 segment(0,y0,W,y0,grid);word(s.k+(cumulative(s.k)?'':' '+s.n)+'   '+fmt(s.data[0].at(-1)),12,y0+13,s.color)
 if(!values.length)return
 ctx.save();ctx.beginPath();ctx.rect(0,y0,W,size);ctx.clip()
 s.data.forEach((a,k)=>path(a,s.color,v=>y0+size*.94-(v-min)*size*.74/Math.max(.00001,max-min),k?.55:1));ctx.restore()
 })
 if(flow)volumePane(data,start,stop,X,W,body,flow)
 let i=hover?I(hover.x):-1;ohlc(data[i]||last)
 if(hover&&hover.x<W){ctx.setLineDash([4,3]);segment(hover.x,0,hover.x,H,mut);segment(0,hover.y,W,hover.y,mut);ctx.setLineDash([]);if(hover.y<top)word(fmt(P(hover.y)),W+8,hover.y,'white')}
}
function trendMode(on){drawing=on;first=null;el('draw').classList.toggle('on',on);el('hint').textContent=on?'Chọn hai nến khác nhau để vẽ':'Kéo hai chiều · Cuộn để thu phóng · Nhấp nến để xem nguồn'}
function pick(p:Point){
 if(!bars().some(b=>b.time===p.t))return
 if(!drawing){inspect(p.t);return}
 if(!first){first=p;return}
 if(p.t===first.t)return toast('Chọn một nến khác')
 prefs.lines.push([first,p]);editing=prefs.lines.length-1;trendMode(false);persist()
}
function clampX(){offset=Math.min(Math.max(offset,-geom.W*.78),Math.max(0,(bars().length-1)*step-geom.W*.14))}
canvas.onpointerdown=e=>{
 if(!geom||!bars().length)return
 pause();canvas.setPointerCapture(e.pointerId)
 drag={x:e.offsetX,y:e.offsetY,offset,shift,scaleY}
 prefs.lines.forEach((l,j)=>l.forEach((p,k)=>{if(!drawing&&Math.hypot(geom.X(p.t/state.frame.seconds)-e.offsetX,geom.Y(p.p)-e.offsetY)<10){drag.node=p;drag.other=l[1-k];editing=j}}))
}
canvas.onpointermove=e=>{
 const x=e.offsetX,y=e.offsetY;hover={x,y}
 if(drag&&geom){
 let dx=x-drag.x,dy=y-drag.y
 if(Math.hypot(dx,dy)>3)drag.moved=true
 if(drag.node){let i=geom.I(x);if(bars()[i]&&bars()[i].time!==drag.other.t)drag.node.t=bars()[i].time;drag.node.p=geom.P(y)}
 else if(drag.x>geom.W)scaleY=Math.min(20,Math.max(.1,drag.scaleY*Math.exp(-dy/150)))
 else if(!drawing){offset=drag.offset+dx;shift=drag.shift+dy;clampX()}
 }
 paint()
}
canvas.onpointerleave=()=>{hover=null;paint()}
canvas.onpointerup=e=>{if(drag?.node)persist()
 else if(drag&&!drag.moved&&e.offsetY<geom.top)pick({t:geom.I(e.offsetX)*state.frame.seconds,p:geom.P(e.offsetY)})
 drag=null}
canvas.onpointercancel=()=>{drag=null}
canvas.onwheel=e=>{e.preventDefault();if(!geom)return
 if(e.offsetX>geom.W)scaleY=Math.max(.1,Math.min(20,scaleY*Math.exp(-e.deltaY*.005)))
 else{let end=geom.X(bars().length-1),old=step;step=Math.max(2,Math.min(70,step*Math.exp(-e.deltaY*.005)));offset+=(end-e.offsetX)*(step/old-1);clampX()}
 paint()}
new ResizeObserver(()=>paint()).observe(canvas)
