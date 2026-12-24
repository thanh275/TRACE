// Read-only presentation. The core alone classifies closes and applies locks.
const guardPercent=(ppm:number)=>fmt(ppm/10000,4)+'%'
function guardEvent(e){
 switch(e.kind){
  case 'settled':return (labTriggers[e.reason]||'Đóng vị thế')+' · Ròng '+labMoney(e.net)+' · Liên tiếp '+e.strict+' · Chưa thắng '+e.since_win
  case 'streak':return 'Cảnh báo · Đủ '+e.threshold+' lần lỗ liên tiếp'
  case 'streak_end':return 'Kết thúc cảnh báo chuỗi thua'
  case 'limit':return [e.daily?'Chạm trần lỗ ngày':'',e.session?'Chạm trần sụt giảm phiên':'',
    e.cancelled?'Đã hủy '+e.cancelled+' bước chờ':'', 'Sụt giảm '+guardPercent(e.fall_ppm)].filter(Boolean).join(' · ')
  case 'day_end':return 'Sang ngày mới · '+(e.locked?'Vẫn khóa tăng rủi ro':'Hết khóa ngày')+' · Không tự đặt lại'
  default:return 'Chưa xác định'
 }
}
function guardPanel(g,c){
 const alert=[g.session_locked?'Khóa tăng rủi ro đến hết phiên do sụt giảm từ đỉnh.':'',
   g.day_locked?'Đã chạm trần lỗ ngày.':'',g.warning?'Cảnh báo chuỗi thua. Kiểm tra giá khớp, phí và nguyên nhân trước lượt sau.':''].filter(Boolean).join(' ')
 const field=(name,value,caption)=>'<div><small>'+name+'</small><b>'+value+'</b><small>'+caption+'</small></div>'
 const events=g.events.slice().reverse().map(e=>'<tr><td>'+clock(e.at)+'</td><td>'+safe(guardEvent(e))+'</td></tr>')
 return '<div id="riskGuard">'+
   (alert?'<p class="warn" role="status">'+alert+((g.session_locked||g.day_locked)?' Vẫn cho đóng và xử lý bảo vệ.':'')+'</p>':'')+
   '<div class="guardGrid">'+field('Lỗ liên tiếp',g.strict,c.loss_streak?'Cảnh báo từ '+c.loss_streak:'Chỉ thống kê')+
   field('Lỗ chưa có lần thắng',g.since_win,'Hòa giữ bộ đếm này')+
   field('Sụt giảm từ đỉnh',guardPercent(g.fall_ppm),c.drawdown_bps?'Trần '+fmt(c.drawdown_bps/100,2)+'%':'Chỉ theo dõi')+
   field('Sụt giảm lớn nhất',guardPercent(g.max_fall_ppm),'Đỉnh '+labMoney(g.peak)+' '+c.currency)+'</div>'+
   '<details id="guardJournal"><summary>Nhật ký bảo vệ · '+g.wins+' thắng · '+g.flat+' hòa · '+g.losses+' lỗ · Đã hủy '+g.cancelled+' bước chờ do giới hạn</summary>'+
   '<p>Chuỗi lỗ dài nhất '+g.longest+'. Tính một lần khi đóng hết vị thế, sau mọi phí. Hòa vốn ngắt chuỗi liên tiếp. Đỉnh gồm cả lãi lỗ chưa chốt.</p>'+
   (events.length?benchTable(['Mốc','Diễn biến · '+c.currency],events):'<p>Chưa có sự kiện.</p>')+'</details></div>'
}

// The horizontal axis is replay time unless all observations share one timestamp.
function guardGraph(g,end){
 const points=g.curve
 const start=points[0][0],timed=end>start
 const low=points.reduce((v,p)=>Math.min(v,p[1]),g.peak)
 const y=(v)=>g.peak===low?58:14+88*(g.peak-v)/(g.peak-low)
 const x=(t,i)=>12+700*(timed?(t-start)/(end-start):i/Math.max(1,points.length-1))
 let line='M12 '+y(points[0][1])
 let peak=points[0][1],high=line
 for(let i=1;i<points.length;i++){
   const [t,v]=points[i]
   peak=Math.max(peak,v)
   const segment=' H'+x(t,i)+' V'
   line+=segment+y(v)
   high+=segment+y(peak)
 }
 const marks=timed?g.events.filter(e=>e.kind==='limit').map(e=>'<path d="M'+x(e.at,0)+' 5v105" stroke="#f6bf70" stroke-dasharray="3 3"><title>'+clock(e.at)+' · '+safe(guardEvent(e))+'</title></path>').join(''):''
 return '<div class="guardPlot"><div class="row"><b>Giá trị tài khoản</b><i></i>Đỉnh '+labMoney(g.peak)+' · Thấp nhất '+labMoney(low)+'</div>'+
  '<svg role="img" aria-label="Đường vốn và đỉnh lũy kế" viewBox="0 0 724 116" width="100%">'+
  '<path d="'+line+' H712 V115 H12 Z" fill="#68e6c014"/><path d="'+high+' H712" fill="none" stroke="#9bb5db" stroke-dasharray="6 4"/>'+
  '<path d="'+line+' H712" fill="none" stroke="#68e6c0" stroke-width="2"/>'+marks+'</svg>'+
  '<div class="row"><small>'+clock(start)+'</small><i></i><small>'+(timed?'Nét đứt xanh nhạt là đỉnh, vạch vàng là lần chạm trần.':'Cùng mốc, xếp theo thứ tự thao tác.')+'</small><i></i><small>'+clock(end)+'</small></div></div>'
}
function guardReport(info,account,link){
 const g=info.result.protection[account],end=info.sealed??info.at
 const target=el('guardJournal')
 target.insertAdjacentHTML('beforeend',guardGraph(g,end)+'<p>Tổng thời gian dưới đỉnh '+clock(g.underwater_ms)+' · Tính theo thời gian phát lại.</p>'+
  '<div class="row guardFields"><label><input id="guardEvents" type="checkbox" checked> Sự kiện</label>'+
  '<label><input id="guardCurve" type="checkbox"> Đường vốn và số dư</label><button id="guardPreview">Xem trước báo cáo sổ này</button></div><div id="guardExport"></div>')
 for(const k of ['guardEvents','guardCurve'])bind(k,()=>el('guardExport').replaceChildren(),'onchange')
 link('guardPreview',()=>{
   const {curve,events,peak,...summary}=g
   const report:any={version:'M5-guard-1',tape:info.id,group:info.run,account:labAccounts[account],start:info.start,end,
      currency:info.config.currency,unit:'0.0001',zone:info.config.zone||'UTC',summary}
   if(el('guardEvents').checked)report.events=el('guardCurve').checked?events:events.map(({peak,...event})=>event)
   if(el('guardCurve').checked)Object.assign(report,{curve,peak,balance:info.result.balances[account]})
   const raw=JSON.stringify(report,null,2)
   const html='<!doctype html><html lang="vi"><meta charset="utf-8"><title>TRACE · Nhật ký bảo vệ</title><style>body{max-width:840px;margin:4% auto;padding:16px;font:16px/1.5 system-ui}.guardPlot{background:#10202d;color:white;padding:16px}.row{display:flex;justify-content:space-between}pre{white-space:pre-wrap}</style><h1>Nhật ký bảo vệ · '+report.account+'</h1>'+
    '<p>Mô phỏng · Nhóm '+info.run+' · '+report.currency+' · '+clock(info.start)+' – '+clock(end)+'</p>'+
    '<p>Liên tiếp '+g.strict+' · Lỗ chưa có lần thắng '+g.since_win+' · Sụt giảm lớn nhất '+guardPercent(g.max_fall_ppm)+' · Dưới đỉnh '+clock(g.underwater_ms)+'</p>'+
    (report.curve?guardGraph(g,end):'')+(report.events?events.map(e=>'<p>'+clock(e.at)+' · '+safe(guardEvent(e))+'</p>').join(''):'')+
    '<details><summary>Đối chiếu</summary><pre>'+safe(raw)+'</pre></details></html>'
   el('guardExport').innerHTML='<pre>'+safe(raw)+'</pre><button id="guardJSON">Lưu JSON</button> <button id="guardHTML">Lưu HTML</button><p id="guardPath"></p>'
   for(const ext of ['html','json'])link('guard'+ext.toUpperCase(),async()=>{
     const node=el('guardPath')
     const saved=await call('save',{ext,body:ext==='json'?raw:html})
     node.textContent=saved.path
   })
 })
}
