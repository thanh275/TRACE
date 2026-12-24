let queue:Promise<unknown>=Promise.resolve()
let state:any={},prefs:any,selected:number=null,playing=false,seq=0,timer=0,fault='',level=0,acked=false,historyLog:string[]=[]
const bind=(id,fn,event='onclick')=>el(id)[event]=fn
const safe=(s:any)=>String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const row=(a,b)=>'<div class="row">'+a+'<i></i><b>'+b+'</b></div>'
const set=(id,text)=>el(id).textContent=text
function toast(msg){let t=el('toast');(el('panel').open?el('panel'):document.body).append(t);t.hidden=false;t.textContent=msg;clearTimeout(timer);timer=window.setTimeout(()=>t.hidden=true,5200)}
async function call(op,data={}){
 // Keep request order across quick seeks, price switches and play/pause.
 const payload={v:1,gen:state.gen,op,...data}
 if(['market_info','probe_binance','tab_chat','advisor_call','advisor_bench'].includes(op)){
    const v=await (window as any).__TAURI_INTERNALS__.invoke('relay',{payload})
    if(v.error)throw Error(v.error)
    return v
 }
 const reply=queue.then(()=>(window as any).__TAURI_INTERNALS__.invoke('relay',{payload}))
 queue=reply.catch(()=>undefined)
 const v=await reply
 if(v.error)throw Error(v.error)
 return v
}
window.onunhandledrejection=e=>{pause();toast(String(e.reason))}
function pause(){playing=false;seq++;set('play','▶ Phát')}
function resetSession(){
 depthMode=false;selected=null;editing=-1;drag=null;trendMode(false);fault='';level=0;acked=false;historyLog=[]
 studyPreview=null;el('engine').value='canvas';chart?.remove();chart=null;canvas.hidden=false;el('lwc').hidden=true
}
async function sync(op='init',data={}){
 let v=await call(op,data)
 if(v.gen<state.gen)return
 let changed=v.gen!==state.gen
 if(changed){pause();resetSession();computed=[];query++;el('panel').close()}
 state=v;prefs=v.prefs||{studies:[],lines:[],favorites:[]}
 el('start').hidden=!!v.meta;el('lab').hidden=!v.meta
 set('state',v.meta?'1 mã · '+v.meta.symbol+' · Ngoại tuyến':'0 mã · Ngoại tuyến')
 if(!v.meta)void syncFeedBadge()
 set('restore',v.notice||'');set('notice',v.notice||'')
 const market=!!v.meta?.mask
 if(!v.meta)configureChoices(v.lastMask)
 if(v.meta){
   el('shadowFlag').hidden=true
   if(v.shadow)showShadowFlag(v.shadow)
   updateBenchBadge(v.bench)
   const mask=v.meta.mask
   depthMode=mask===4 || (depthMode && !!(mask&4))
   el('depthToggle').hidden=!(mask&4)||mask===4
   el('interval').disabled=!v.meta.multi
   el('interval').value=v.frame.seconds
   el('flowPanel').hidden=!(mask&1)
   el('noTrades').hidden=!!(mask&1)
   el('quotePanel').hidden=!(mask&6)
   el('ladder').hidden=el('levels').hidden=!(mask&4)
   set('ladderName',mask&4?'Sổ lệnh':'Báo giá')
   applyPlotMode()
 }
 el('incidentStrip').hidden=true
 el('marketRail').hidden=el('channels').hidden=!market
 el('stats').hidden=market
 el('lab').classList.toggle('spot',market)
 if(v.meta){el('seek').max=v.meta.duration;el('basis').disabled=market?!!(v.meta.mask&1):v.meta.product==='spot'
 set('symbol',v.meta.symbol);set('source',v.meta.source+(v.meta.mask===4?'  /  ĐỘ SÂU':'  /  '+v.frame.seconds+' S'))
 const marks=market?(v.meta.mask&4?[0,45000,60000,63000,120000]:[0,30000,60000,90000,120000]):v.meta.id==='Q'?[0,1000,1200]:v.meta.id==='L'?[0,60000,150000,240000,300000]:[0,1000]
 el('marks').innerHTML=marks.map(m=>'<button data-ms="'+m+'">'+(market?(m===60000&&(v.meta.mask&4)?'60s · Đứt sổ':m===63000?'63s · Khôi phục':clock(m).slice(0,5)):v.meta.id==='L'?clock(m).slice(0,5):m+' ms')+'</button>').join('')+'<i></i><span id="progress"></span>'
 el('marks').querySelectorAll('button').forEach(b=>b.onclick=()=>jump(+b.dataset.ms))
 render();if(changed)fit()
 }
}
let syncing=false,again=false
;(window as any).traceRefresh=async()=>{pause();if(syncing){again=true;return}syncing=true;try{do{again=false;await sync();await Workspace.refresh()}while(again)}finally{syncing=false}}
async function openTape(id,at=null){
 pause()
 await sync('open',{id})
 await jump(at??(state.meta.mask?45000:id==='L'?180000:1000))
 fit()
}
async function view(ms,basis=state.frame.basis){
 if(level>=2&&ms>state.frame.at){pause();el('seek').value=state.frame.at;toast('Tạm dừng vì '+fault);return}
 let v=await call('view',{at:Math.round(ms),basis:['last','depth'].includes(basis)?'mid':basis})
 if(v.gen!==state.gen)return
 state.frame=v.frame;render();if(v.notices)deskNotices(v.notices)
}
async function jump(ms){pause();await view(ms)}
function render(){
 let {frame:f,meta:m}=state,b=bars().at(-1)
 if(state.health){fault=state.health.reason;level=state.health.rank;acked=state.health.ack;historyLog=state.health.log}
 el('seek').value=f.at;el('basis').value=f.basis
 set('clock',clock(f.at));set('progress',(m.mask===4?'':bars().length+' nến · ')+f.count+(m.mask&1?' giao dịch':' cập nhật'))
 set('price',b?fmt(b.c):'—');ohlc(b)
 if(m.mask){
   renderMarket(f)
   set('hint',depthMode?'Lượng chờ cộng dồn · BTC':m.mask&1?'Mua phía trên · Bán phía dưới · BTC mỗi nến':'Nến từ báo giá · Không có lượng khớp')
 }
 if(m.id==='Q')set('hint','Xem Đóng nến 1 ở bên phải · Chọn Giá giữa để đối chiếu q6')
 let ticks=m.ticks.filter(x=>x<=f.at)
 el('stats').innerHTML=row('Mốc nhận cuối',ticks.length?clock(ticks.at(-1)):'—')+row('Sự kiện hợp lệ',f.count)+(f.volume?row('Mua · BTC',fmt(f.volume.buy))+row('Bán · BTC',fmt(f.volume.sell))+row('Chênh lệch',''+fmt(f.volume.delta)):row('Mua / bán',m.id==='T'?'Chưa có':'Thiếu dữ liệu'))
 refreshStudies();showStudies()
 if(selected!=null&&!bars().some(b=>b.time===selected))selected=null
 inspect(selected??(m.id==='Q'?0:b?.time),false)
 set('state',fault?'⚠ '+fault+(acked?' · Đã xem':''):'1 mã · '+m.symbol+' · Ngoại tuyến')
}
let query=0
function rawRows(rows){return rows.map(e=>'<div><b>'+safe(e.id)+'</b> · '+(e.a==null?'Sổ lệnh · '+(e.market.ready?'Đồng bộ':'Chờ ảnh mới'):e.maker===null?fmt(e.a/100,2)+' / '+fmt(e.b/100,2):(e.maker?'Bán ':'Mua ')+fmt(e.b/1000)+' BTC · '+fmt(e.a/100,2))+'<br>Gốc '+e.event+' · Biết '+e.known+' ms</div>').join('')||'<p>Chưa có bản ghi tại mốc này.</p>'}
async function inspect(time,fixed=true){
 let q=++query
 if(fixed)selected=time
 let b=bars().find(b=>b.time===time);set('evidence',b?'Nến '+(time/state.frame.seconds+1)+' · Đóng '+fmt(b.c):'Bằng chứng')
 el('raw').innerHTML=''
 if(!b)return
 let v=await call('inspect',{time});if(q===query&&v.gen===state.gen)el('raw').innerHTML=rawRows(v.rows)
}
async function persist(){refreshStudies();showStudies();await call('settings',{prefs})}
async function play(){
 if(playing)return pause()
 if(state.frame.at===state.meta.duration)await jump(0)
 playing=true;set('play','Ⅱ Dừng');let token=++seq,last=performance.now()
 const loop=async()=>{
 if(!playing||token!==seq)return
 let now=performance.now(),next=Math.min(state.meta.duration,state.frame.at+(now-last)*+el('speed').value)
 last=now;await view(next)
 if(token!==seq)return
 if(state.frame.at>=state.meta.duration)pause()
 else setTimeout(loop,48)
 }
 await loop()
}
bind('marketTape',()=>openTape(marketId(picked(el('channelPick')))))
bind('levels',()=>{updateBook();if(depthMode)plotDepth()},'onchange')
bind('interval',async()=>{
 pause()
 const previous=el('engine').value
 await sync('interval',{seconds:+el('interval').value})
 if(previous==='lwc'){el('engine').value=previous;changeEngine()}
},'onchange')
bind('editChannels',chooseChannels)
bind('depthToggle',()=>{depthMode=!depthMode;applyPlotMode();render();if(!depthMode)fit()})
bind('large',()=>openTape('L'));bind('late',()=>openTape('Q'));bind('trade',()=>openTape('T'))
bind('back',()=>sync('home'));bind('play',play)
bind('basis',()=>{pause();return view(state.frame.at,el('basis').value)},'onchange')
let seeking=false,pendingSeek:{gen:number,at:number}|null=null
bind('seek',async()=>{
 pause()
 pendingSeek={gen:state.gen,at:+el('seek').value}
 if(seeking)return
 seeking=true
 try{
   while(pendingSeek){
     const target=pendingSeek
     pendingSeek=null
     if(target.gen===state.gen&&state.meta)await view(target.at)
   }
 }finally{seeking=false}
},'oninput')
bind('prev',()=>jump([...state.meta.ticks].reverse().find(v=>v<state.frame.at)??0))
bind('next',()=>jump(state.meta.ticks.find(v=>v>state.frame.at)??state.meta.duration))
bind('fit',fit);bind('engine',changeEngine,'onchange')
bind('draw',()=>{pause();trendMode(!drawing)})
bind('removeLine',()=>{if(prefs.lines.length){prefs.lines.splice(editing,1);editing=-1;persist()}else toast('Chưa vẽ đường xu hướng')})
bind('after',async()=>{pause();let v=await call('after');modal('Sau '+clock(state.frame.at),'<p>Tối đa 10 sự kiện tiếp theo. Biểu đồ giữ nguyên mốc đang xem.</p><div id="rawAfter">'+rawRows(v.after)+'</div>')})
bind('close',()=>el('panel').close())
for(let i=0;i<52;i++){let y=62-i*.64+Math.sin(i*.34)*13+Math.cos(i*2)*4,c=i%5<3?mint:red;el('spark').innerHTML+='<path stroke="'+c+'" d="M'+(i*7.8)+' '+(y-12)+'v24"/><rect x="'+(i*7.8-2.4)+'" y="'+(y-7)+'" width="4.8" height="14" fill="'+c+'"/>'}
