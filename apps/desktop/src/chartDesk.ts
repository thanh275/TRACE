namespace ChartDesk {
 const frames=[60,180,300,900,1800,3600,7200,14400,21600,43200,86400,259200,604800]
 const day=86400
 const ranges={'live':'Gần nhất','1':'1 ngày','5':'5 ngày','30':'30 ngày','90':'90 ngày','180':'180 ngày','ytd':'Đầu năm','365':'1 năm','all':'Toàn bộ','custom':'Tùy chọn…'}
 const zones={local:'Giờ máy',UTC:'UTC','Asia/Ho_Chi_Minh':'Việt Nam +7','Asia/Kuala_Lumpur':'Malaysia +8'}
 const opts=(o:any)=>Object.keys(o).map(v=>'<option value="'+v+'">'+o[v]+'</option>').join('')
 const select=(id:string,title:string,items:any)=>'<select id="cd-'+id+'" title="'+title+'" aria-label="'+title+'">'+opts(items)+'</select>'
 export function html(t:Sim.Tab,studies:string){
   return '<section id="chartDesk"><div class="cd-row cd-title"><b>'+safe(t.symbol)+'</b>'+
    select('frame','Khung nến hiển thị',Object.fromEntries(frames.map(f=>[f,Sim.label(f)])))+
    select('kind','Loại biểu đồ',{candle:'Nến Nhật',line:'Đường',area:'Vùng',bar:'Thanh OHLC'})+
    '<select aria-label="Chỉ báo" id="wsStudy">'+studies+'</select><button id="cd-lab">So chỉ báo</button><i></i><button id="wsImport">Nhập M1</button><button id="cd-expand" title="Phóng to biểu đồ" aria-label="Phóng to biểu đồ">⛶</button></div>'+
    '<div id="wsLayers" class="row modelActions"></div><div class="cd-row cd-range"><span>Xem</span>'+select('range','Khoảng thời gian',ranges)+'<button id="cd-dates">Từ – đến</button><button id="cd-now">↦ Mới nhất</button><i></i>'+select('zone','Múi giờ hiển thị',zones)+'<span>Sổ · '+Sim.label(t.frame)+'</span></div>'+
    '<div id="cd-archive" hidden></div><div class="cd-row cd-style">'+ChartInk.actions()+'</div><div id="cd-ohlc"></div><div class="cd-stage"><div class="cd-rail">'+ChartInk.rail()+'</div><div id="wsChart"></div></div>'+
    '<div class="cd-row cd-foot"><span role="status" id="cd-status"></span><i></i><button id="cd-fit">Vừa khung</button><button id="cd-log">Log</button></div><div id="wsFlow"></div></section>'
 }
 const $=(id:string)=>el('cd-'+id)
 type View={frame:number,range:string,kind:string,zone:string,start:string,end:string,log:boolean}
 type Page={bars:Sim.Candle[],partial:Set<number>,sources:Set<number>}
 let release=()=>{},generation=0
 let cache:{id:string,page:Page}
 const windows=new Map<string,any>()
 let expanded=false
 export let preview=(t:Sim.Tab,b:Sim.Candle,fresh:boolean,partial:boolean,candleOnly=false)=>{}
 // Only use the last fully closed minute of the current higher timeframe.
 export function closedPreview(rows:Sim.Candle[],f:number,now:number){
   const b=rows.at(-1),sec=Math.floor(now/1000)
   if(b&&f>60&&b[0]+60<=sec&&sec-b[0]<120&&floor(b[0],f)===floor(sec,f))return b
 }
 // Cache only confirmed M1s preceding this minute. Never mutate the research rows.
 export function forming(rows:Sim.Candle[],f:number){
   let time=-1,prefix:Sim.Candle,missing=false
   return (b:Sim.Candle)=>{
     const start=floor(b[0],f)
     if(time!==b[0]){
       time=b[0];prefix=null
       let expected=time-60
       for(let i=rows.length-1;i>=0&&rows[i][0]>=start;i--){
         const r=rows[i]
         if(r[0]>=time)continue
         if(r[0]!==expected)break
         expected-=60
         if(!prefix)prefix=r.slice()
         else{prefix[1]=r[1];prefix[2]=Math.max(r[2],prefix[2]);prefix[3]=Math.min(r[3],prefix[3])
           if(r.length>5){prefix[5]+=r[5];prefix[6]+=r[6]}}
       }
       missing=expected>=start
     }
     const out=b.slice();out[0]=start
     if(prefix){
       out[1]=prefix[1];out[2]=Math.max(out[2],prefix[2]);out[3]=Math.min(out[3],prefix[3])
       if(b.length>5&&prefix.length>5){out[5]+=prefix[5];out[6]+=prefix[6]}
     }
     return {out,missing}
   }
 }
 export function destroy(){preview=()=>{};generation++;release();release=()=>{}}
 function floor(t:number,f:number){
   const shift=f===604800?345600:0
   return Math.floor((t-shift)/f)*f+shift
 }
 function localDate(s:string,z:string){
   if(z==='local')return new Date(s+'T00:00:00').getTime()/1000
   return Date.parse(s+'T00:00:00Z')/1000-(z==='UTC'?0:z==='Asia/Ho_Chi_Minh'?7:8)*3600
 }
 function dayString(t:number,z:string){
   const d=new Date(t*1000)
   const offset=z==='local'?-d.getTimezoneOffset():z==='UTC'?0:z==='Asia/Ho_Chi_Minh'?420:480
   return new Date((t+offset*60)*1000).toISOString().slice(0,10)
 }
 // Aggregate only in chart space. Partial sessions are marked and excluded from research.
 function recent(rows:Sim.Candle[],frame:number,from:number,to:number):Page{
   const bars:Sim.Candle[]=[],partial=new Set<number>()
   let n=0
   for(const r of rows){
     const start=floor(r[0],frame)
     if(start<from||start+frame>to)continue
     let b=bars.at(-1)
     if(!b||b[0]!==start){
       if(b&&n*60!==frame)partial.add(b[0])
       b=r.slice();b[0]=start;bars.push(b);n=1
     }else{
       b[2]=Math.max(b[2],r[2]);b[3]=Math.min(b[3],r[3]);b[4]=r[4]
       if(r.length>5){b[5]+=r[5];b[6]+=r[6]}
       n++
     }
   }
   if(n&&n*60!==frame)partial.add(bars.at(-1)[0])
   return {bars,partial,sources:new Set([60])}
 }
 // Only the chart may read an archive when the live tail is absent.
 export function archiveEnd(t:Sim.Tab,rows:Sim.Candle[]){
   if(rows.length||!t.next||t.latestBar||t.venue!=='Binance')return 0
   const s=t.download?.segments?.[0]
   return s?.step===60&&s.first&&s.last>=s.first&&s.cursor>s.first?Math.min(s.last+60,s.cursor):0
 }
 export function mount(t:Sim.Tab,rows:Sim.Candle[],studies:{k:string,n:number}[],plan:any,revision:number,saveChart:(a:any)=>Promise<void>){
   const key='trace.chart.1.'+[t.venue,t.key,t.apiSlot||1,t.next?'market':'csv'].join('.')
   const v:View={frame:Math.max(60,t.frame),range:'live',zone:'local',kind:'candle',log:false,start:'',end:''}
   try{
     const a=JSON.parse(localStorage.getItem(key)||'{}')
     if(frames.includes(a.frame)&&Object.hasOwn(zones,a.zone)&&Object.hasOwn(ranges,a.range)&&['candle','line','area','bar'].includes(a.kind))Object.assign(v,a)
   }catch{}
   const archived=archiveEnd(t,rows)
   const last=rows.length?rows.at(-1)[0]+60:archived
   const banner=$('archive')
   banner.hidden=!archived
   if(archived)banner.textContent='Chỉ xem lịch sử · Kho đã lưu đến '+new Date(archived*1000).toLocaleString('vi-VN')+' (giờ máy). Chưa có M1 trực tiếp. Chọn Mới nhất để đọc lại kho.'
   const segments=(t.download?.segments||[]).filter(x=>x.first&&x.last)
   const earliest=Math.min(...segments.map(x=>x.first),rows[0]?.[0]||Infinity)
   const price=(p:number)=>p.toFixed(t.product==='forex'?5:t.product==='metal'?3:t.symbol==='BTCUSDT'?2:Math.abs(p)<1?8:5)
   const status=(str:string)=>set('cd-status',str)
   const remember=()=>{try{localStorage.setItem(key,JSON.stringify(v))}catch{toast('Không lưu được tùy chọn biểu đồ.')}}
   const controls=()=>{for(const k of ['frame','range','kind','zone'])$(k).value=v[k];$('log').classList.toggle('on',v.log);el('chartDesk').classList.toggle('expanded',expanded)}
   const redraw=async(reset=true)=>{
     destroy()
     const id=generation,host=el('wsChart')
     host.replaceChildren();set('cd-ohlc','');set('wsFlow','')
     for(const b of el('chartDesk').querySelectorAll('.cd-style button,.cd-rail button,#cd-fit,#cd-lab'))b.disabled=true
     controls()
     if(!last){status('Chưa có dữ liệu nến');return}
     const live=v.range==='live',custom=v.range==='custom'
     let from=live?(archived?Math.max(earliest,last-50000*60):rows[0][0]):custom?localDate(v.start,v.zone):v.range==='all'?earliest:v.range==='ytd'?localDate(dayString(last-1,v.zone).slice(0,4)+'-01-01',v.zone):last-day*Number(v.range)
     let to=last
     if(custom){
       const tomorrow=new Date(Date.parse(v.end+'T00:00:00Z')+day*1000).toISOString().slice(0,10)
       to=Math.min(last,localDate(tomorrow,v.zone))
     }
     from=Math.max(from,earliest)
     if(!valid(from)||!valid(to)||from>=to){status('Khoảng này nằm ngoài dữ liệu đã lưu. Chọn lại ngày hoặc Mới nhất.');return}
     const sourceSteps=segments.filter(x=>x.first<to&&x.last+x.step>from).map(x=>x.step)
     const requested=v.frame
     // Up to 30k points for explicit ranges. Never silently truncate the older end.
     if(!live){
       v.frame=frames.find(f=>f>=requested&&sourceSteps.every(n=>f%n===0)&&(to-from)/f<=30000)||604800
     }
     const f=v.frame
     // For calendar ranges use candle opening timestamps in the selected zone.
     // Never include a bar still forming at the live edge.
     if(custom){
       from=Math.max(floor(earliest,f),floor(localDate(v.start,v.zone)+f-1,f))
       to=Math.min(floor(last,f),floor(to+f-1,f))
     }else{from=floor(from,f);to=floor(to,f)}
     const viewKey=[key,f,v.range,v.start,v.end,v.zone].join('|')
     if(reset)windows.delete(viewKey)
     controls();remember()
     const note=requested!==f?'Đã đổi '+Sim.label(requested)+' → '+Sim.label(f)+' theo độ phân giải kho hoặc giới hạn 30.000 nến. ':''
     if(to<=from){status('Chưa đủ một nến '+Sim.label(f)+'. Hãy mở rộng thời gian xem.');return}
     const cacheKey=viewKey+'|'+from+'|'+to+'|'+t.download?.rows
     let page:Page
     if(!archived&&(live||!t.next||from>=rows[0][0]))page=recent(rows,f,from,to)
     else if(cache?.id===cacheKey)page=cache.page
     else{
       page={bars:[],partial:new Set(),sources:new Set()}
       const span=Math.min(18000,Math.floor(210*day/f))*f
       for(let a=from;a<to;a+=span){
         status('Đọc kho '+t.symbol+' · '+Math.floor(100*(a-from)/(to-from))+'%')
         const data=await call('space_chart',{key:t.key,revision,frame:f,from:a,to:Math.min(a+span,to)})
         if(id!==generation)return
         page.bars.push(...data.bars)
         data.partial.forEach(n=>page.partial.add(n));data.sources.forEach(n=>page.sources.add(n))
       }
       cache={id:cacheKey,page}
     }
     const {bars,partial,sources}=page
     if(!bars.length){status(note+'Không có nến trong khoảng này. Thử ngày khác hoặc khung lớn hơn.');return}
     const lib=(window as any).LightweightCharts
     const zone=v.zone==='local'?undefined:v.zone
     const fmt=(options:any)=>new Intl.DateTimeFormat('vi-VN',{timeZone:zone,...options})
     const date=fmt({day:'2-digit',month:'2-digit',year:'numeric'}),clock=fmt({hour:'2-digit',minute:'2-digit',hourCycle:'h23'})
     const stamp=(n:number)=>date.format(n*1000)+' '+clock.format(n*1000)
     const plot=lib.createChart(host,{autoSize:true,layout:{background:{color:'#0b1119'},textColor:mut},grid:{vertLines:{color:grid},horzLines:{color:grid}},
       localization:{locale:'vi-VN',timeFormatter:stamp},rightPriceScale:{mode:v.log?1:0},
       timeScale:{timeVisible:f<day,secondsVisible:false,minBarSpacing:.01,tickMarkFormatter:(n,type)=>type>=3?clock.format(n*1000):date.format(n*1000)}})
     let detach=()=>{}
     release=()=>{detach();plot.remove()}
     const base={priceFormat:{type:'custom',formatter:price,minMove:t.product==='forex'?.00001:t.product==='metal'?.001:.00000001}}
     const series=v.kind==='candle'?plot.addSeries(lib.CandlestickSeries,{...base,upColor:mint,downColor:red,borderVisible:false,wickUpColor:mint,wickDownColor:red}):
      v.kind==='bar'?plot.addSeries(lib.BarSeries,{...base,upColor:mint,downColor:red}):
      v.kind==='area'?plot.addSeries(lib.AreaSeries,{...base,lineColor:mint,topColor:'#51d9c54d',bottomColor:'#51d9c500'}):plot.addSeries(lib.LineSeries,{...base,color:mint,lineWidth:2})
     const dataset:Bar[]=bars.map(([time,o,h,l,c,total,buy])=>({time,o,h,l,c,ids:[],buy,sell:total==null?undefined:total-buy}))
     series.setData(dataset.map(b=>v.kind==='area'||v.kind==='line'?{time:b.time,value:b.c}:{time:b.time,open:b.o,high:b.h,low:b.l,close:b.c}))
     const lines:any[]=[]
     let worker:Worker,pending:Bar,computing=false
     const dispatch=()=>{
       if(!worker||computing||!pending)return
       computing=true;worker.postMessage(pending);pending=null
     }
     let pane=0
     studies.forEach(({k,n},index)=>{
       const values=calc({k,n},dataset),p=oscillator(k)?++pane:0
       values.forEach((vals,i)=>{
         const line=plot.addSeries(lib.LineSeries,{title:k+' '+n,color:[gold,mint,red,'#87aaff','#d99bff'][(index+i)%5],lineWidth:2,priceLineVisible:false,lastValueVisible:false},p)
         lines.push(line)
         line.setData(dataset.flatMap((b,j)=>valid(vals[j])?[{time:b.time,value:vals[j]}]:[]))
       })
     })
     const current=!!t.online&&!t.reviewFrom&&plan?.origin==='current'&&plan.time<=Date.now()/1000&&plan.valid_until>Date.now()/1000&&Date.now()/1000-last<150
     if(!archived&&live&&f===t.frame&&plan?.side&&plan.time===bars.at(-1)[0]+f&&(!t.next||current)){
       for(const [field,label,color] of [['price','Mô phỏng',gold],['stop','SL',red],['target','TP',mint]]){
         series.createPriceLine({price:plan[field],color,lineWidth:1,lineStyle:2,axisLabelVisible:true,title:label})
       }
     }
     let formingBar:Sim.Candle,hover:Sim.Candle,tag=''
     const show=(b:Sim.Candle)=>{
       const [n,o,h,l,c,vol,buy]=b
       $('ohlc').style.color=c>=o?mint:red
       set('cd-ohlc',stamp(n)+'   O '+price(o)+'   H '+price(h)+'   L '+price(l)+'   C '+price(c)+'   '+((c/o-1)*100).toFixed(2)+'%'+(partial.has(n)?'  · Thiếu nhịp':'')+(b===formingBar?tag:''))
       set('wsFlow',vol!=null?'Khối lượng '+money(vol)+'  ·  Mua chủ động '+money(buy)+'  ·  Bán chủ động '+money(vol-buy):'')
     }
     plot.subscribeCrosshairMove(e=>{hover=bars[e.logical];show(hover||formingBar||bars.at(-1))});show(bars.at(-1))
     if(live&&!archived&&t.online){
       const combine=forming(rows,f)
       if(lines.length&&!(window as any).__labTest){
         const fallback=()=>{
           worker?.terminate();worker=null
           if(id===generation)status('Chỉ báo tạm dùng nến đã đóng. Giá và nến trực tiếp vẫn cập nhật.')
         }
         try{
           worker=new Worker('indicatorWorker.js')
           worker.onerror=fallback
           worker.onmessage=({data})=>{
             if(id!==generation||!worker)return
             computing=false
             if(data.time===formingBar?.[0]&&signature)lines.forEach((line,i)=>{
               if(valid(data.values[i]))line.update({time:data.time,value:data.values[i]})
             })
             dispatch()
           }
           worker.postMessage({history:dataset,layers:studies})
         }catch{fallback()}
       }
       let signature=''
       preview=(source,b,fresh,incomplete,candleOnly=false)=>{
         if(id!==generation||Live.key(source)!==Live.key(t))return
         const closed=!fresh||!b
         if(closed){
           b=closedPreview(rows,f,Date.now())
           incomplete=false
         }
         if(!b){
           if(formingBar&&signature){tag=' · Tạm dừng cập nhật';signature='';if(!hover)show(formingBar)}
           return
         }
         const next=b.join('/')+incomplete+closed+candleOnly
         if(signature===next||b[0]<last-60||b[0]>last+60)return
         const {out,missing}=combine(b)
         if(out[0]<=bars.at(-1)[0]||out[0]<(formingBar?.[0]||0))return
         signature=next;formingBar=out
         tag=(closed?' · Tạm tính từ M1 đã đóng đến '+stamp(b[0]+60):candleOnly?' · Nến M1 từ sàn':' · Đang hình thành')+(missing||incomplete?' · Chưa đủ nhịp':'')
         const [time,open,high,low,close]=out
         series.update(v.kind==='area'||v.kind==='line'?{time,value:close}:{time,open,high,low,close})
         if(worker){
           pending={time,o:open,h:high,l:low,c:close,ids:[],buy:out[6],sell:out.length>5?out[5]-out[6]:undefined}
           dispatch()
         }
         if(!hover)show(out)
       }
     }
     const scale=plot.timeScale(),kept=windows.get(viewKey)
     if(kept?.start&&kept.start>=bars[0][0]&&kept.end<=bars.at(-1)[0])scale.setVisibleRange({from:kept.start,to:kept.end})
     else if(live)scale.setVisibleLogicalRange({from:Math.max(0,bars.length-(kept?.count||120)),to:bars.length+2})
     else scale.fitContent()
     for(const b of el('chartDesk').querySelectorAll('.cd-style button,.cd-rail button,#cd-fit,#cd-lab'))b.disabled=false
     detach=ChartInk.attach(key+'.ink',plot,series,bars,f,price,stamp)
     release=()=>{
       worker?.terminate();worker=null
       const r=scale.getVisibleRange(),l=scale.getVisibleLogicalRange()
       if(r&&l)windows.set(viewKey,live&&l.to>=bars.length-1?{count:l.to-l.from-2}:{start:r.from,end:r.to})
       detach();plot.remove()
     }
     $('fit').onclick=()=>{scale.fitContent();plot.priceScale('right').applyOptions({autoScale:true})}
     $('lab').onclick=()=>ChartLab.show(t,f,dataset,partial,studies,saveChart,key)
     status(note+bars.length.toLocaleString('vi-VN')+' nến '+Sim.label(f)+' · '+date.format(bars[0][0]*1000)+' – '+date.format(bars.at(-1)[0]*1000)+' · Nguồn '+Array.from(sources).sort((a,b)=>a-b).map(Sim.label).join('/')+(partial.size?' · '+partial.size+' nến thiếu nhịp hoặc nghỉ phiên':''))
   }
   function render(reset=true){return redraw(reset).catch(e=>{if(el('chartDesk')===desk)status(String(e))})}
   const desk=el('chartDesk')
   function dates(){
     $('range').value=v.range
     if(!last)return
     const end=dayString(last-1,v.zone),start=dayString(earliest,v.zone)
     modal('Khoảng thời gian xem · '+safe(t.symbol),'<p>'+start+' – '+end+' · '+zones[v.zone]+'. Tính cả ngày cuối. Chọn theo giờ mở nến. Nến gộp theo mốc UTC. Khoảng dài tự chọn khung đủ lớn.</p><form id="cd-form"><div class="wsGrid"><label>Từ ngày<input required type="date" id="cd-a"></label><label>Đến ngày<input required type="date" id="cd-b"></label></div><p id="cd-err"></p><button class="primary">Xem khoảng này</button></form>')
     $('a').value=v.start||dayString(Math.max(earliest,last-7*day),v.zone);$('b').value=v.end||end
     $('a').min=$('b').min=start;$('a').max=$('b').max=end
     $('form').onsubmit=e=>{
       e.preventDefault()
       if(!$('a').value||!$('b').value||$('a').value>$('b').value){set('cd-err','Ngày bắt đầu phải trước hoặc bằng ngày kết thúc.');return}
       v.start=$('a').value;v.end=$('b').value;v.range='custom';el('panel').close();return render()
     }
   }
   $('dates').onclick=dates
   $('range').onchange=()=>{if($('range').value==='custom')return dates();v.range=$('range').value;return render()}
   $('frame').onchange=()=>{v.frame=+$('frame').value;return render()}
   $('kind').onchange=()=>{v.kind=$('kind').value;return render(false)}
   $('zone').onchange=()=>{v.zone=$('zone').value;return render()}
   $('log').onclick=()=>{v.log=!v.log;return render(false)}
   $('now').onclick=()=>{
     v.range='live';remember()
     if(archived&&archiveEnd(t,rows)>last)return mount(t,rows,studies,plan,revision,saveChart)
     return render()
   }
   $('expand').onclick=()=>{expanded=!expanded;controls()}
   return render(false)
 }
 const money=(x:number)=>x.toLocaleString('vi-VN',{maximumFractionDigits:6})
}
