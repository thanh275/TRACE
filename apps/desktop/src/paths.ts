// Research and personal barriers are evaluated separately by Rust, never by the chart.
const pathTitles={fixed:'Cố định',adaptive:'Thích nghi',personal:'Cá nhân'}
const pathReasons={...labelReasons,gap:'Thiếu dữ liệu giữa đường',order:'Không xác định được thứ tự cập nhật'}
function pathBands(z,d){
 const symmetric=n=>n>0?{upper:n,lower:n}:null
 return {fixed:symmetric(d.fixed_band),adaptive:symmetric(z.adaptive_band),personal:d.personal}
}
function hitTime(hit){
 return hit?'<span title="'+safe(hit.id)+' · Phát sinh '+clock(hit.event_ms)+' · Giá '+halfCent(hit.price)+'">'+clock(hit.known_ms)+'</span>':'—'
}
function pathTable(z,d){
 const p=z.path
 if(p?.status!=='complete')return '<p class="warn">'+(pathReasons[p?.status||z.status]||'Chưa đủ dữ liệu đường đi')+'</p>'
 const bands=pathBands(z,d)
 const cols=Object.keys(bands).map(k=>{
   const pair=bands[k],hit=p[k]
   const unavailable=k==='personal'?'Chưa đặt':z.adaptive_band===0?'Biên bằng 0':'Thiếu lịch sử'
   return '<tr><th>'+pathTitles[k]+'</th>'+(!hit?'<td colspan="4">'+unavailable+'</td>':
    '<td>+'+halfCent(pair.upper)+' / −'+halfCent(pair.lower)+'</td><td>'+hitTime(hit.upper)+'</td><td>'+hitTime(hit.lower)+'</td><td class="'+({upper:'buy',lower:'sell',neither:'dim'})[hit.first]+'">'+({upper:'Trên',lower:'Dưới',neither:'Chưa chạm'})[hit.first]+'</td>')+'</tr>'
 }).join('')
 return '<div class="pathStats"><span>Tăng tối đa <b class="buy">+'+halfCent(p.rise)+'</b></span><span>Giảm tối đa <b class="sell">'+(p.decline?'−':'')+halfCent(p.decline)+'</b></span><span>Cuối đoạn <b>'+halfCent(z.change)+'</b> USDT</span></div>'+
    '<div class="labelScroll"><table class="comparison"><thead><tr><th>Biên</th><th>Khoảng · USDT</th><th>Chạm trên</th><th>Chạm dưới</th><th>Trước</th></tr></thead><tbody>'+cols+'</tbody></table></div>'
}
function pathPlot(r,d,basis,layer){
 const z=r[basis],p=z.path
 if(p?.status!=='complete')return ''
 const band=pathBands(z,d)[layer],hit=p[layer]
 const points=[0,...p.deltas],n=points.length-1
 const amplitude=Math.max(2,p.rise,p.decline)
 const extend=v=>v<=amplitude*2?v:0
 const top=Math.max(p.rise,extend(band?.upper)),bottom=Math.max(p.decline,extend(band?.lower))
 const x=i=>20+573*i/n,y=v=>20+122*(top-v)/Math.max(1,top+bottom)
 const trail=points.map((v,i)=>x(i)+','+y(v)).join(' ')
 const line=(v,color,caption)=>'<path d="M20 '+y(v)+' H595" stroke="'+color+'" stroke-dasharray="4 4"/><text x="603" y="'+(y(v)+4)+'" fill="'+color+'">'+caption+'</text>'
 const marker=(i,color,text)=>'<circle cx="'+x(i)+'" cy="'+y(points[i])+'" r="4.5" fill="'+color+'" stroke="#0b141c" stroke-width="2"><title>'+text+'</title></circle>'
 const dot=(h,color)=>h?marker((h.known_ms-r.issue_ms)/d.step_ms,color,clock(h.known_ms)+' · '+halfCent(h.price)+' USDT'):''
 let levels='',outside=false
 if(band){
    for(const [value,color] of [[band.upper,mint],[-band.lower,red]] as [number,string][]){
       if(Math.abs(value)>2*amplitude){outside=true;continue}
       const caption=Math.abs(y(value)-y(0))<15?'':(value>0?'+':'')+halfCent(value)
       levels+=line(value,color,caption)
    }
 }
 return '<svg viewBox="0 0 690 172" role="img" aria-label="Biến động '+priceName[basis]+' so với giá gốc theo thời điểm nhận">'+
    line(0,'#91a9bb','Gốc')+levels+
    '<polyline fill="none" stroke="#a7cfff" stroke-width="2" stroke-linejoin="round" points="'+trail+'"/>'+
    marker(0,'#a7cfff',halfCent(z.start.price))+marker(n,'#fff',halfCent(z.end.price))+
    dot(hit?.upper,mint)+dot(hit?.lower,red)+
    '<text x="19" y="165">'+clock(r.issue_ms)+'</text><text x="595" text-anchor="end" y="165">'+clock(r.target_ms)+'</text></svg>'+
    (outside?'<small>Biên xa nằm ngoài vùng vẽ. Xem khoảng cụ thể trong bảng.</small>':'')
}
function pathHTML(r,d){
 return ['mid','trade'].map(k=>'<h2>Đường đi · '+priceName[k]+'</h2>'+pathTable(r[k],d)).join('')+
 '<p>Thời điểm ghi nhận lần chạm đầu tiên của mỗi phía. Dấu — nghĩa là chưa chạm. Khoảng cách tính từ giá gốc bằng USDT.</p>'
}
function personalValue(text:string){
 const parts=/^(\d+)(?:[.,](\d{1,2}))?$/.exec(text.trim())
 if(!parts)return null
 const n=(Number(parts[1])*100+Number((parts[2]||'').padEnd(2,'0')))*2
 return n>0&&Number.isSafeInteger(n)?n:null
}
function pathControls(d,getRow,clearExport){
 const startBasis=d.channels.includes('bookTicker')?'mid':'trade'
 const field=(id,title,key)=>'<label>'+title+' <input id="'+id+'" inputmode="decimal" autocomplete="off" placeholder="USDT" value="'+(d.personal?fmt(d.personal[key]/200,2):'')+'"></label>'
 el('pathView').innerHTML='<div class="row pathTools"><select aria-label="Loại giá" id="routeBasis"><option value="mid">Giá giữa</option><option value="trade">Giá khớp</option></select>'+
 '<select aria-label="Biên trên hình" id="routeLayer"></select><i></i><span>Thời điểm nhận · USDT</span></div><div id="routePlot"></div><div id="routeTable"></div>'+
 '<div class="pathForm"><div class="row"><b>Biên cá nhân · '+d.symbol+' · '+labelHorizons(d.horizon_s)+'</b><i></i><span id="routeSaved"></span></div><div class="row">'+
 field('pathUp','Tăng','upper')+field('pathDown','Giảm','lower')+'<button id="pathApply" class="primary">Lưu biên</button><button id="pathReset">Bỏ biên</button></div>'+
 '<small>Nhập hai khoảng dương theo bước 0,01 USDT. Lưu để tính lại trên mẫu này. Nhãn tại đích giữ nguyên.</small></div>'+
 '<details><summary>Đỉnh, đáy và cách tính</summary><div id="pathExtremes"></div><p>Đường nối các điểm nhận mỗi 250 ms. Chấm màu là lần chạm đầu tiên của từng phía. Chạm đúng mức cũng tính. Dấu — nghĩa là chưa chạm. Nếu thiếu dữ liệu giữa đường, TRACE không suy đoán thứ tự.</p><p>Với chiều mua, MFE là mức tăng lớn nhất và MAE là mức giảm lớn nhất. Với chiều bán, hai mức đảo vai trò. Chỉ đo khoảng biến động giá, chưa tính lãi lỗ.</p></details>'
 const basis=el('routeBasis'),layer=el('routeLayer'),up=el('pathUp'),down=el('pathDown'),apply=el('pathApply'),reset=el('pathReset')
 basis.value=startBasis
 reset.disabled=!d.personal
 function draw(){
    const r=getRow()
    if(!r){set('routePlot','');set('routeTable','Hãy tua tới giây thứ nhất để có mốc gốc.');return}
    const z=r[basis.value],p=z.path
    const old=layer.value
    layer.innerHTML=Object.entries(pathTitles).map(([k,title])=>'<option value="'+k+'" '+(!p?.[k]?'disabled':'')+'>'+title+'</option>').join('')
    layer.disabled=p?.status!=='complete'
    layer.value=p?.[old]?old:'fixed'
    el('routePlot').innerHTML=pathPlot(r,d,basis.value,layer.value)
    el('routeTable').innerHTML=pathTable(z,d)
    el('pathExtremes').innerHTML=p?.status==='complete'?row('Đỉnh',halfCent(p.peak.price)+' · '+hitTime(p.peak))+row('Đáy',halfCent(p.trough.price)+' · '+hitTime(p.trough)):''
 }
 basis.onchange=layer.onchange=draw
 const edited=()=>{set('routeSaved','Chưa lưu');clearExport()}
 up.oninput=down.oninput=edited
 async function save(personal){
    const gen=state.gen
    if(state.meta?.id!==d.scope||state.frame?.at!==d.as_of_ms)return toast('Mốc xem đã đổi. Mở lại bảng M4.')
    apply.disabled=reset.disabled=up.disabled=down.disabled=el('horizon').disabled=true
    try{
       const res=await call('set_path',{id:d.scope,at:d.as_of_ms,horizon:d.horizon_s,previous:d.personal,personal})
       if(gen!==state.gen||el('pathApply')!==apply)return
       Object.assign(d,res.labels)
       clearExport()
       up.value=personal?fmt(personal.upper/200,2):''
       down.value=personal?fmt(personal.lower/200,2):''
       set('routeSaved',personal?'Đã lưu':'Đã bỏ')
       draw()
       if(personal&&getRow()?.[basis.value]?.path?.personal){layer.value='personal';draw()}
    }catch(e){set('routeSaved',String(e))}
    finally{
       if(el('pathApply')===apply){
         apply.disabled=up.disabled=down.disabled=el('horizon').disabled=false
         reset.disabled=!d.personal
       }
    }
 }
 apply.onclick=()=>{
    const upper=personalValue(up.value),lower=personalValue(down.value)
    if(!upper||!lower){set('routeSaved','Cần hai số dương, tối đa hai chữ số thập phân.');return}
    return save({upper,lower})
 }
 reset.onclick=()=>save(null)
 return draw
}
