// Chart annotations are local to this instrument, data source and paper tab.
// Store UTC timestamps and market prices, never pixels or trading instructions.
namespace ChartInk {
 type Anchor={t:number,p:number}
 type Mark={tool:string,a:Anchor,b:Anchor,color:string,width:number,text?:string}
 const tools={
   select:['Chọn và di chuyển · Esc','M5 3l14 10-7 1-4 7Z'],
   trend:['Đường xu hướng','M5 18L19 6 M3 16h4v4H3z M17 4h4v4h-4z'],
   ray:['Tia xu hướng','M4 18L21 5 M4 16a2 2 0 1 1 0 4a2 2 0 1 1 0-4'],
   level:['Đường ngang','M3 12h18M10 10h4v4h-4z'],
   date:['Đường dọc','M12 3v18M10 10h4v4h-4z'],
   box:['Vùng giá','M3 5h18v14H3z'],
   fib:['Fibonacci thoái lui','M3 4h18M3 9h13M3 13h16M3 16h13M3 20h18'],
   arrow:['Mũi tên','M4 19L20 5M10 5h10v10'],
   measure:['Đo thời gian và giá','M2 16L16 2l6 6L8 22zM8 11l3 3m1-7l3 3M5 15l2 2'],
   note:['Ghi chú','M4 7V4h16v3M12 4v16M8 20h8']
 }
 const icon=(id:string,label:string,d:string)=>'<button type="button" id="ink-'+id+'" title="'+label+'" aria-label="'+label+'"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="'+d+'"/></svg></button>'
 export const rail=()=>Object.keys(tools).map(k=>icon(k,tools[k][0],tools[k][1])).join('')+
   icon('snap','Hút điểm vào giá OHLC','M4 4v10a8 8 0 0 0 16 0V4h-5v10a3 3 0 1 1-6 0V4zM4 8h5m6 0h5')
 export const actions=()=>'<input id="ink-color" type="color" title="Màu nét" aria-label="Màu nét"><select id="ink-width" aria-label="Độ dày nét"><option value="1">1 px</option><option value="2">2 px</option><option value="3">3 px</option></select>'+
   icon('undo','Hoàn tác · ⌘Z','M10 5L3 12l7 7M3 12h12q6 0 6 6')+icon('redo','Làm lại · ⇧⌘Z','M14 5l7 7-7 7M21 12H9q-6 0-6 6')+
   icon('lock','Khóa các hình vẽ','M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0v3M12 14v3')+
   icon('hide','Ẩn hoặc hiện nét vẽ','M2 12Q12-3 22 12Q12 27 2 12M15 12a3 3 0 1 1-6 0a3 3 0 1 1 6 0')+
   icon('delete','Xóa hình đã chọn · Delete','M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7')+'<span id="ink-help"></span>'
 let active=false
 export function busy(){return active}
 function finish(){
   if(!active)return
   active=false
   queueMicrotask(()=>window.dispatchEvent(new Event('trace-ink-idle')))
 }
 const sessions=new Map<string,ReturnType<typeof load>>()
 function load(key:string){
   let marks:Mark[]=[]
   try{
     const data=JSON.parse(localStorage.getItem(key)||'[]')
     if(Array.isArray(data))marks=data.filter(m=>m&&Object.hasOwn(tools,m.tool)&&[m.a?.t,m.b?.t,m.a?.p,m.b?.p].every(valid)&&/^#[0-9a-f]{6}$/i.test(m.color)&&[1,2,3].includes(m.width))
   }catch{toast('Không đọc được hình vẽ đã lưu.')}
   return {marks,undo:[] as Mark[][],redo:[] as Mark[][],hidden:false,locked:false,snap:false,color:'#62dbc3',width:2}
 }
 export function attach(key:string,plot:any,series:any,rows:Sim.Candle[],frame:number,price:(n:number)=>string,stamp:(n:number)=>string){
   const host=el('wsChart'),canvas=document.createElement('canvas'),c=canvas.getContext('2d')
   canvas.id='chartInk';host.append(canvas)
   if(!sessions.has(key))sessions.set(key,load(key))
   const s=sessions.get(key),scale=plot.timeScale(),btn=(id:string)=>el('ink-'+id)
   let mode='select',selected=-1,preview:Mark=null,down:Anchor=null,origin:Mark=null,handle=0,waiting=false
   let width=0,height=0,raf=0,last='',disposed=false
   const index=(t:number)=>{
     let l=0,r=rows.length
     while(l<r){const m=(l+r)>>1;if(rows[m][0]<=t)l=m+1;else r=m}
     const i=Math.max(0,l-1)
     return i+(t-rows[i][0])/(rows[i+1]?rows[i+1][0]-rows[i][0]:frame)
   }
   const xy=({t,p}:Anchor)=>[scale.logicalToCoordinate(index(t)),series.priceToCoordinate(p)]
   const dist=(x:number,y:number,[a,b]:number[])=>Math.hypot(x-a,y-b)
   function endpoints(m:Mark){
     const [x,y]=xy(m.a),[u,v]=xy(m.b)
     if(m.tool==='level')return [0,y,width,y]
     if(m.tool==='date')return [x,0,x,height]
     const k=m.tool==='ray'?Math.max(1,Math.hypot(width,height)*3/(Math.hypot(u-x,v-y)||1)):1
     return [x,y,x+(u-x)*k,y+(v-y)*k]
   }
   function hit(x:number,y:number){
     if(s.hidden||s.locked)return -1
     for(let i=s.marks.length-1;i>=0;i--){
       const m=s.marks[i],[a,b,u,v]=endpoints(m)
       if(dist(x,y,xy(m.a))<8||dist(x,y,xy(m.b))<8)return i
       if(m.tool==='note'){if(x>=a&&x<a+c.measureText(m.text).width+14&&Math.abs(y-b)<15)return i;continue}
       if(['box','fib','measure'].includes(m.tool)){
         if(x>=Math.min(a,u)-4&&x<=Math.max(a,u)+4&&y>=Math.min(b,v)-4&&y<=Math.max(b,v)+4)return i
         continue
       }
       const k=Math.min(1,Math.max(0,((x-a)*(u-a)+(y-b)*(v-b))/((u-a)**2+(v-b)**2||1)))
       if(dist(x,y,[a+k*(u-a),b+k*(v-b)])<6)return i
     }
     return -1
   }
   function paint(m:Mark,focus:boolean){
     const [x,y,u,v]=endpoints(m)
     if(m.tool!=='level'&&(m.tool==='date'||m.tool==='note')&&(x<0||x>width))return
     const line=(x,y,u,v)=>{c.beginPath();c.moveTo(x,y);c.lineTo(u,v);c.stroke()}
     const label=(a,b,str)=>{
       const w=c.measureText(str).width+12
       a=Math.min(width-w,Math.max(0,a));b=Math.max(10,Math.min(height-10,b))
       c.fillStyle='#0c1724f5';c.fillRect(a,b-10,w,20);c.fillStyle=m.color;c.fillText(str,a+6,b+4)
     }
     c.strokeStyle=m.color;c.lineWidth=m.width
     if(['box','measure','fib'].includes(m.tool)){
       c.fillStyle=m.color+'20';c.fillRect(x,y,u-x,v-y)
       if(m.tool==='fib'){
         for(const f of [0,.236,.382,.5,.618,.786,1]){
           const b=v+f*(y-v)
           line(x,b,u,b)
           if(Math.abs(y-v)>140||f===0||f===1)label(Math.min(x,u),b,f+' · '+price(m.b.p+f*(m.a.p-m.b.p)))
         }
       }else{
         c.strokeRect(x,y,u-x,v-y)
         if(m.tool==='measure'){
           const d=m.b.p-m.a.p,minutes=Math.round(Math.abs(m.b.t-m.a.t)/60)
           label(Math.min(x,u),Math.min(y,v)-12,price(d)+'  ('+(100*d/m.a.p).toFixed(2)+'%) · '+Math.abs(Math.round(index(m.b.t)-index(m.a.t)))+' nến · '+Math.floor(minutes/60)+'g '+minutes%60+'p')
         }
       }
     }else if(m.tool==='note')label(x,y,m.text)
     else{
       line(x,y,u,v)
       if(m.tool==='arrow'){
         const a=Math.atan2(v-y,u-x)
         for(const d of [-.48,.48])line(u,v,u-13*Math.cos(a+d),v-13*Math.sin(a+d))
       }
       if(m.tool==='level'&&y>=0&&y<=height)label(6,y,price(m.a.p))
       if(m.tool==='date')label(x+3,15,stamp(m.a.t))
     }
     if(focus)for(const p of [m.a,m.b]){
       const [a,b]=xy(p);c.beginPath();c.fillStyle='#0b1119';c.arc(a,b,4,0,Math.PI*2);c.fill();c.stroke()
     }
   }
   function redraw(){
     if(disposed)return
     const pane=plot.paneSize(0),r=devicePixelRatio||1
     width=pane.width;height=pane.height
     if(canvas.width!==Math.round(width*r)||canvas.height!==Math.round(height*r)){
       canvas.width=Math.round(width*r);canvas.height=Math.round(height*r)
       canvas.style.width=width+'px';canvas.style.height=height+'px'
     }
     c.setTransform(r,0,0,r,0,0);c.clearRect(0,0,width,height);c.font='12px -apple-system, sans-serif'
     if(s.hidden)return
     s.marks.forEach((m,i)=>{if(!origin||i!==selected)paint(m,i===selected)})
     if(preview)paint(preview,true)
   }
   function follow(){
     if(s.marks.length&&!s.hidden||preview){
       const signature=[scale.logicalToCoordinate(0),scale.logicalToCoordinate(rows.length),series.priceToCoordinate(rows[0][1]),series.priceToCoordinate(rows.at(-1)[4]+1),plot.paneSize().width,plot.paneSize().height,devicePixelRatio].join('/')
       if(signature!==last){last=signature;redraw()}
     }
     raf=requestAnimationFrame(follow)
   }
   function controls(){
     for(const k of Object.keys(tools)){btn(k).classList.toggle('on',k===mode);btn(k).disabled=k!=='select'&&(s.hidden||s.locked)}
     for(const [id,on] of [['hide',s.hidden],['lock',s.locked],['snap',s.snap]] as const)btn(id).classList.toggle('on',on)
     btn('undo').disabled=s.locked||!s.undo.length;btn('redo').disabled=s.locked||!s.redo.length
     btn('delete').disabled=selected<0||s.locked
     btn('color').value=s.marks[selected]?.color||s.color;btn('width').value=s.marks[selected]?.width||s.width
     btn('help').textContent=s.hidden?'Đang ẩn':s.locked?'Đã khóa':mode==='select'?(selected>=0?'Kéo điểm để sửa':s.marks.length+' hình vẽ'):tools[mode][0]+' · Esc để hủy'
     host.classList.toggle('inking',mode!=='select');redraw()
   }
   function reset(tool='select',id=-1){finish();mode=tool;selected=id;origin=preview=down=null;waiting=false;controls()}
   function save(){
     try{localStorage.setItem(key,JSON.stringify(s.marks))}catch{toast('Không lưu được nét vẽ trên đĩa.')}
   }
   function commit(marks:Mark[],id=-1){
     s.undo.push(s.marks);if(s.undo.length>50)s.undo.shift()
     s.redo=[];s.marks=marks;save();reset('select',id)
   }
   for(const k of Object.keys(tools))btn(k).onclick=()=>reset(k)
   btn('snap').onclick=()=>{s.snap=!s.snap;controls()}
   btn('hide').onclick=()=>{s.hidden=!s.hidden;reset()}
   btn('lock').onclick=()=>{s.locked=!s.locked;reset()}
   btn('delete').onclick=()=>commit(s.marks.filter((_,i)=>i!==selected))
   for(const op of ['undo','redo']){
     btn(op).onclick=()=>{s[op==='undo'?'redo':'undo'].push(s.marks);s.marks=s[op].pop();save();reset()}
   }
   for(const k of ['color','width'])btn(k).onchange=()=>{
     s.color=btn('color').value;s.width=+btn('width').value
     if(selected>=0)commit(s.marks.map((m,i)=>i===selected?{...m,color:s.color,width:s.width}:m),selected)
   }
   function pointer(e:PointerEvent){
     const rect=host.getBoundingClientRect(),x=e.clientX-rect.left,y=e.clientY-rect.top
     if(e.type==='pointerdown'&&(e.button!==0||x<0||y<0||x>=plot.paneSize().width||y>=plot.paneSize().height))return
     const i=Math.max(0,Math.min(rows.length-1,Math.round(scale.coordinateToLogical(x))))
     let p=series.coordinateToPrice(y)
     if(!valid(p))return
     if(s.snap)p=rows[i].slice(1,5).reduce((a,b)=>Math.abs(a-p)<Math.abs(b-p)?a:b)
     const a={t:rows[i][0],p}
     if(e.type==='pointerdown'){
       if(mode==='select'){
         const id=hit(x,y)
         if(id<0){if(selected>=0)reset();return}
         selected=id;origin=s.marks[id]
         handle=dist(x,y,xy(origin.a))<9?1:dist(x,y,xy(origin.b))<9?2:0
         if(['date','level','note'].includes(origin.tool))handle=0
         preview=origin
       }else if(!waiting)preview={tool:mode,a,b:a,color:s.color,width:s.width}
       active=true
       if(!waiting)down=a
       if(e.isTrusted)host.setPointerCapture(e.pointerId)
     }
     if(!down)return
     e.preventDefault();e.stopImmediatePropagation()
     if(e.type==='pointercancel'){reset();return}
     if(origin){
       const move=(q:Anchor)=>({t:q.t+a.t-down.t,p:q.p+a.p-down.p})
       preview={...origin,a:handle===2?origin.a:handle===1?a:move(origin.a),b:handle===1?origin.b:handle===2?a:move(origin.b)}
     }else preview={...preview,b:['note','level','date'].includes(mode)?down:a}
     if(e.type!=='pointerup'){redraw();return}
     if(origin){if(dist(x,y,xy(down))<3)reset('select',selected);else commit(s.marks.map((m,i)=>i===selected?preview:m),selected);return}
     if(mode==='note'){
       const note=preview;reset()
       modal('Ghi chú trên biểu đồ','<form id="ink-form"><input id="ink-text" maxlength="90" required autofocus placeholder="Nội dung"><button class="primary">Gắn vào giá</button></form>')
       el('ink-form').onsubmit=ev=>{ev.preventDefault();const text=el('ink-text').value.trim();if(!text)return;commit([...s.marks,{...note,text}],s.marks.length);el('panel').close()}
       return
     }
     if(!['level','date'].includes(mode)&&!waiting&&dist(x,y,xy(down))<4){waiting=true;return}
     commit([...s.marks,preview],s.marks.length)
   }
   function keys(e:KeyboardEvent){
     if(el('panel').open||/INPUT|TEXTAREA|SELECT/.test((e.target as HTMLElement).tagName))return
     if(e.key==='Escape'){reset();return}
     if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='z'){e.preventDefault();btn(e.shiftKey?'redo':'undo').click()}
     if(['Delete','Backspace'].includes(e.key)&&selected>=0){e.preventDefault();btn('delete').click()}
   }
   const events=['pointerdown','pointermove','pointerup','pointercancel']
   for(const e of events)host.addEventListener(e,pointer,true)
   window.addEventListener('keydown',keys);controls();follow()
   return ()=>{finish();disposed=true;cancelAnimationFrame(raf);canvas.remove();window.removeEventListener('keydown',keys);for(const e of events)host.removeEventListener(e,pointer,true)}
 }
}
