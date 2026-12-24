// The desktop only presents a frozen, as-of report. Every label comes from Rust.
const labelHorizons=(sec:number)=>sec<60?sec+' giây':sec<3600?sec/60+' phút':sec<86400?sec/3600+' giờ':sec/86400+' ngày'
const labelTime=(ms:number)=>ms>=3600000?labelHorizons(Math.floor(ms/3600000)*3600)+' '+clock(ms%3600000).slice(0,5):clock(ms).slice(0,5)
const halfCent=(n:number)=>valid(n)?fmt(n/200):'—'
const priceName={mid:'Giá giữa',trade:'Giá khớp'}
const labelReasons={channel:'Kênh tắt',start:'Thiếu giá gốc',target:'Thiếu giá đích',stale:'Giá quá cũ',invalid:'Giá lỗi',closed:'Đóng cửa',pending:'Chưa đến hạn',outside:'Ngoài mẫu'}
function directionTag(s:any,method:string){
 const key=s[method]
 if(!key)return '<span class="dim">'+(labelReasons[s.status]||'Thiếu lịch sử')+'</span>'
 return '<b class="'+({up:'buy',down:'sell',flat:'flat'})[key]+'">'+({up:'↑ Tăng',down:'↓ Giảm',flat:'Đi ngang'})[key]+'</b>'
}
function resultTable(r:any,d:any){
 const lines=['mid','trade'].map(k=>{
    const s=r[k]
    const change=valid(s.change)?(s.change>0?'+':'')+halfCent(s.change):'—'
    return '<tr><th>'+priceName[k]+'</th><td>'+halfCent(s.start?.price)+'</td><td>'+halfCent(s.end?.price)+'</td><td>'+change+'</td><td>'+directionTag(s,'fixed')+'</td><td>'+directionTag(s,'adaptive')+'<small>'+(valid(s.adaptive_band)?'±'+halfCent(s.adaptive_band):'')+'</small></td></tr>'
 }).join('')
 return '<div class="labelScroll"><table class="comparison"><thead><tr><th>USDT</th><th>Giá gốc</th><th>Giá đích</th><th>Thay đổi</th><th>Cố định<small>±'+halfCent(d.fixed_band)+'</small></th><th>Thích nghi</th></tr></thead><tbody>'+lines+'</tbody></table></div>'
}
async function renderLabels(d:any,active='target',method='fixed'){
 const comparisons={basis_fixed:'Hai giá · Cố định',basis_adaptive:'Hai giá · Thích nghi',mid_bands:'Hai biên · Giá giữa',trade_bands:'Hai biên · Giá khớp'}
 const last=d.rows.filter(r=>r.target_ms<=d.as_of_ms).at(-1)||d.rows[0]
 const pairs=Object.entries(comparisons).map(([key,title])=>{
    const s=d.summary[key]
    return '<button data-pair="'+key+'" '+(s.changed_ms.length?'':'disabled')+'><span>'+title+'</span><b>'+(s.paired?s.changed_ms.length+' / '+s.paired:'Không đủ cặp')+'</b></button>'
 }).join('')
 const pane=el('labReport')
 pane.innerHTML='<div class="row"><span class="kicker">BTCUSDT · MÔ PHỎNG</span><i></i>Đã biết tới '+clock(d.as_of_ms)+'</div>'+
 '<div class="row pickTime"><label>Thời hạn <select id="horizon">'+d.horizons_s.map(h=>'<option value="'+h+'">'+labelHorizons(h)+'</option>').join('')+'</select></label><label>Mốc gốc <select id="anchor">'+d.rows.map(r=>'<option value="'+r.issue_ms+'">'+labelTime(r.issue_ms)+'</option>').join('')+'</select></label><i></i><b id="due"></b></div>'+
 '<div class="row pathTabs"><button id="atTarget">Tại đích</button><button id="alongRoute">Đường đi và biên</button><button id="probTab">Dự báo mẫu</button><button id="compareBench">So khung ↗</button></div><section id="probView" hidden></section><section id="pathView" hidden></section><section id="labelsView"><div id="labelDetail"></div><h3>Số lần khác nhãn / số lần đủ dữ liệu</h3><div class="pairGrid">'+pairs+'</div>'+
 '<p id="pairHint">Chọn ô có khác biệt để lần lượt xem từng mốc. Có '+d.summary.all_four+' mốc đủ cả bốn kết quả.</p>'+
 '<details><summary>Cách tính và giới hạn</summary><p>Giá giữa bằng trung bình Bid và Ask. Giá khớp lấy từ giao dịch. Mỗi hàng dùng cùng một loại giá ở cả hai đầu. Tính từ giây 1, mỗi giây một mốc. Chỉ dùng dữ liệu đã nhận tại từng đầu mốc.</p>'+
 '<p>Biên cố định thử 10 bước giá. Biên thích nghi lấy trung bình độ lớn của 8 thay đổi giá gần nhất, cách nhau 250 ms và làm tròn lên theo bước 0,01 USDT. Chạm đúng biên vẫn tính đi ngang. Hai giây đầu chưa đủ lịch sử cho biên thích nghi.</p>'+
 '<p>Mẫu dài 2 phút. Thời hạn vượt phần còn lại sẽ ghi ngoài mẫu. Các đoạn có thể chồng lấn. Đây là nhãn của biến động đã xảy ra, chưa đo độ chính xác dự báo hay lợi thế giao dịch.</p></details></section>'+
 '<div class="row labelSave"><label><input id="wholeSample" type="checkbox"> Kèm tất cả các mốc đã xem được</label><i></i><button id="previewLabels">Xem trước và lưu</button></div><div id="labelExport" hidden></div>'
 const anchor=el('anchor'),horizon=el('horizon')
 horizon.value=d.horizon_s
 if(last)anchor.value=String(last.issue_ms)
 anchor.disabled=!last
 el('previewLabels').disabled=!last
 const clearExport=()=>{el('labelExport').hidden=true;el('labelExport').innerHTML=''}
 const selectedRow=()=>d.rows.find(r=>r.issue_ms===+anchor.value)
 const drawPath=pathControls(d,selectedRow,clearExport)
 const demo=setupDemo(d,selectedRow,clearExport,method)
 function tab(name){
    active=name
    clearExport()
    demo.stop()
    for(const [key,view,button] of [['target','labelsView','atTarget'],['route','pathView','alongRoute'],['prob','probView','probTab']]){
       el(view).hidden=name!==key
       el(button).classList.toggle('on',name===key)
    }
    if(name==='route')drawPath()
    if(name==='prob')return demo.show()
 }
 bind('compareBench',()=>benchLab(d.horizon_s))
 bind('alongRoute',()=>tab('route'))
 bind('atTarget',()=>tab('target'))
 bind('probTab',()=>tab('prob'))
 function selectRow(){
    if(active==='route')drawPath()
    clearExport()
    const r=selectedRow()
    if(!r){set('labelDetail','Hãy tua đến giây thứ nhất để có mốc gốc.');return}
    set('due','Đích '+labelTime(r.target_ms))
    const source=['mid','trade'].map(k=>{
       const s=r[k]
       const point=p=>p?safe(p.id)+' · '+clock(p.known_ms):'—'
       return row(priceName[k],point(s.start)+' → '+point(s.end))
    }).join('')
    el('labelDetail').innerHTML=resultTable(r,d)+'<details><summary>Bản ghi và thời điểm nhận</summary>'+source+'</details>'
 }
 selectRow()
 anchor.onchange=()=>{selectRow();if(active==='prob')return demo.show()}
 el('wholeSample').onchange=clearExport
 horizon.onchange=async()=>{
    const h=+horizon.value
    horizon.disabled=true
    try{await labelLab(h,active,demo.method())}finally{horizon.disabled=false}
 }
 for(const b of pane.querySelectorAll('[data-pair]')){
    let index=0
    const matches=d.summary[b.dataset.pair].changed_ms
    b.onclick=()=>{
      anchor.value=String(matches[index])
      selectRow()
      set('pairHint',comparisons[b.dataset.pair]+' · Mốc khác nhau '+(index+1)+' / '+matches.length+' · Nhấn lại để xem mốc tiếp theo.')
      index=(index+1)%matches.length
    }
 }
 bind('previewLabels',()=>{
    const r=selectedRow(),all=el('wholeSample').checked
    const probability=demo.data(all,r.issue_ms)
    const data={...d,probability,selected_ms:r.issue_ms,rows:all?d.rows:[r],summary:all?d.summary:undefined}
    const body=JSON.stringify(data,null,all?0:2)
    const box=el('labelExport')
    box.hidden=false
    box.innerHTML='<pre>'+safe(body)+'</pre><div class="row"><button id="saveLabelJSON">Lưu JSON</button><button id="saveLabelHTML">Lưu HTML</button></div><p id="labelPath"></p>'
    const html='<!doctype html><html lang="vi"><meta charset="utf-8"><title>TRACE · M4</title><style>body{font:15px system-ui;margin:4%}table{border-collapse:collapse}td,th{padding:8px;border:1px solid #aaa}small{display:block}pre{white-space:pre-wrap;overflow-wrap:anywhere}.probCards{display:flex;gap:30px}.probLine{display:flex;gap:8px}.demoScores span{margin-right:16px}</style><h1>BTCUSDT · Nhãn mô phỏng</h1><p>'+labelTime(r.issue_ms)+' → '+labelTime(r.target_ms)+' · Thời hạn '+labelHorizons(d.horizon_s)+' · Đã biết tới '+clock(d.as_of_ms)+'</p>'+resultTable(r,d)+pathHTML(r,d)+demoExport(probability,r.issue_ms)+'<p>Chỉ dùng kiểm tra dữ liệu mô phỏng.</p><details><summary>Dữ liệu đối chiếu</summary><pre>'+safe(body)+'</pre></details></html>'
    for(const ext of ['html','json'])bind('saveLabel'+ext.toUpperCase(),async()=>{
       const dest=el('labelPath')
       const saved=await call('save',{ext,body:ext==='json'?body:html})
       dest.textContent='Đã lưu tại '+saved.path
    })
    box.scrollIntoView({block:'nearest'})
 })
 await tab(active)
}
async function labelLab(horizon?:number,active='target',method='fixed'){
 pause()
 const gen=state.gen,id=state.meta.id,at=state.frame.at
 modal('Đối chiếu hướng · M4','<div id="labReport">Đang tính nhãn…</div>')
 const root=el('labReport')
 try{
    const v=await call('labels',{at,id,horizon})
    if(root!==el('labReport')||!el('panel').open||state.gen!==gen)return
    if(state.frame.at!==at){root.textContent='Mốc phát đã thay đổi. Hãy mở lại bảng.';return}
    await renderLabels(v.labels,active,method)
 }catch(e){root.textContent=String(e)}
}
bind('labelLab',()=>labelLab())
