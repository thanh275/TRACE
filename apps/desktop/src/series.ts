// A comparison is a read-only projection of an existing locked study.
const seriesLabels={...researchNames,candidate:'C · Cùng khung B',adaptive:'C · Tự chọn khung',reduced:'Thử giảm bước'}
const seriesRoles=['main','early','candidate','adaptive','reduced','personal','stress','mid','trade','silent']
const seriesCash=(v)=>v==null?'—':labMoney(v)
const seriesDiff=(v)=>v==null?'—':(v>0?'+':'')+labMoney(v)
const seriesValue=a=>a&&['ok','pending'].includes(a.status)?a.net:null
function seriesPairs(result){
 const p=result.paired
 const more=p.positions?benchTable(['Cùng điểm vào','B đóng','B ròng','Thoát thử','Thử ròng','Chênh lệch'],p.positions.map(x=>researchRow(
    clock(x.main.at)+' · '+x.main.steps+' bước',clock(x.main.out),labMoney(x.main.net),clock(x.early.out),labMoney(x.early.net),seriesDiff(x.delta)))):''
 return '<p>'+p.count+' cặp đã đóng · Chỉ B có '+p.main_only+' · Chỉ nhánh thoát sớm có '+p.early_only+'.</p>'+(p.count?more:'')
}
function seriesResults(result){
 const books=result.accounts
 const pending=books.main.status==='pending'||books.early.status==='pending'
 const labels={unset:'Chưa đặt',outside:'Ngoài đoạn',no_capital:'Dừng nối vốn',pending:'Chưa đóng hết'}
 const table=benchTable(['Sổ','Mua','Quá trần','Hết hạn','Giảm bước','Phí','Ròng','So với B'],seriesRoles.filter(k=>books[k]).map(k=>{
   const a=books[k],net=seriesValue(a)
   return researchRow(seriesLabels[k]+(a.session_lock?' · Khóa phiên':'')+(a.day_lock?' · Khóa ngày':'')+
     (labels[a.status]?'<br><small>'+labels[a.status]+'</small>':''),a.buys??'—',a.rejected??'—',a.expired??'—',
     a.reduced?.length??a.reductions??'—',seriesCash(a.fees),seriesCash(net),net==null||k==='main'?'—':seriesDiff(net-books.main.net))
 }))
 const reductions=books.reduced.reduced||[]
 return '<div class="exitPair"><div>Thoát sớm trừ B · '+(pending?'Tạm tính':'Cả lượt')+'<b>'+seriesDiff(result.delta)+'</b></div>'+
   '<div>Cùng điểm vào · '+result.paired.count+' cặp<b>'+seriesDiff(result.paired.delta)+'</b></div></div>'+
   '<p>Đánh giá chiến lược bằng cả lượt. Các cặp trùng mốc phát, lúc mua, giá và số bước chỉ giải thích phần giao dịch chung.</p>'+
   seriesPairs(result)+table+(reductions.length?'<h3>Nhánh giảm bước · Trong hạn mức</h3>'+benchTable(['Mốc mua','Yêu cầu','Tối đa','Thử','Ask','Dừng'],reductions.map(e=>researchRow(clock(e.at),e.requested,e.max,e.steps,exitPrice(e.ask),exitPrice(e.stop)))):'')
}
function seriesSignals(rows){
 const vote=x=>x==null?'—':x>0?'Tăng':x<0?'Giảm':'Ngang'
 const pair=x=>vote(x.mid)+' / '+vote(x.trade)
 return '<details><summary>Hướng và khung của C · '+rows.length+' tín hiệu</summary><p>Giá giữa / giá khớp. Khi im lặng, dùng khung cá nhân đã khóa nếu có.</p>'+
 benchTable(['Mốc','Hướng B','Hướng C','Khung B và C cùng khung','C tự chọn'],rows.map(s=>researchRow(clock(s.at),pair(s.base),pair(s.candidate),
    s.h?benchTime(s.h):'Im lặng',s.own_h?benchTime(s.own_h):'Im lặng')))+'</details>'
}
function seriesCurve(points){
 if(points.length<2)return ''
 const lo=Math.min(...points),hi=Math.max(...points)
 const xy=points.map((v,i)=>[108+548*i/(points.length-1),hi===lo?71:19+105*(hi-v)/(hi-lo)])
 const y0=xy[0][1]
 return '<svg viewBox="0 0 690 160" role="img" aria-label="Vốn nối tiếp đầu lượt và cuối từng phiên" style="width:100%;max-height:200px;background:#101f30;border-radius:10px;margin-top:10px">'+
   '<path d="M108 '+y0+' H656" stroke="#8396aa" stroke-dasharray="4 5"/>'+
   '<polyline fill="none" stroke="#68e6c0" stroke-width="2.5" points="'+xy.map(q=>q.join(',')).join(' ')+'"/>'+
   '<g font-size="12" fill="#d9e9f4" text-anchor="end"><text x="99" y="23">'+labMoney(hi)+'</text>'+(hi===lo?'':'<text x="99" y="128">'+labMoney(lo)+'</text>')+'</g>'+
   xy.map(([x,y],i)=>'<circle cx="'+x+'" cy="'+y+'" r="4" fill="#68e6c0"><title>'+labMoney(points[i])+'</title></circle><text x="'+x+'" y="148" text-anchor="middle" fill="#d9e9f4" font-size="12">'+(i?'P'+i:'Đầu')+'</text>').join('')+'</svg>'
}
function seriesPath(r,c,role){
 const points=[r.capital],nets=[]
 const rows=c.sessions.map((s,i)=>{
   const a=s.reset.accounts[role],b=s.carry.accounts[role]
   const value=seriesValue(a)
   if(value!=null)nets.push(value)
   if(seriesValue(b)!=null&&points.length===i+1)points.push(b.end)
   return researchRow('P'+(i+1)+' · '+clock(s.start),seriesCash(a.start),seriesCash(value),seriesCash(b.start),seriesCash(seriesValue(b)),seriesValue(b)==null?'—':labMoney(b.end))
 })
 return '<h3>'+seriesLabels[role]+' · '+c.sessions.length+' phiên trọn vẹn</h3>'+
   '<div class="exitPair"><div>Cùng vốn · Tổng ròng '+nets.length+' phiên<b>'+seriesDiff(nets.length?nets.reduce((a,b)=>a+b,0):null)+'</b></div>'+
   '<div>Nối vốn · Thay đổi cuối chuỗi<b>'+seriesDiff(points.length===rows.length+1?points.at(-1)-r.capital:null)+'</b></div></div>'+
   seriesCurve(points)+benchTable(['Phiên · Từ','Vốn đặt lại','Ròng chính','Vốn nối đầu','Ròng nối','Vốn nối cuối'],rows)
}
function seriesDetail(s,i){
 return '<details><summary>Phiên '+(i+1)+' · '+clock(s.start)+' đến trước '+clock(s.until)+'</summary>'+
 (s.signals?seriesSignals(s.signals):'')+'<h3>Cùng vốn đầu phiên</h3>'+seriesResults(s.reset)+'<h3>Nối số dư riêng</h3>'+seriesResults(s.carry)+'</details>'
}
function seriesPanel(box,r,link,back,delay){
 let c=r.cases.find(x=>x.delay===delay),role='main'
 for(const d of r.cases)for(const item of [d.whole,...d.sessions.flatMap(s=>[s.reset,s.carry])]){
   item.paired.count=item.paired.positions.length
   for(const a of Object.values<any>(item.accounts))a.reductions=a.reduced?.length
 }
 const header='<h2>So nhiều phiên · '+safe(r.asset)+' · '+r.currency+'</h2><p>Nhóm '+r.group+' · Lượt '+r.study+' · '+clock(r.start)+' → '+clock(r.as_of)+' · Mẫu ngoại tuyến · '+researchMode(r)+'</p>'
 const note='<p>C cùng khung chỉ đổi hướng. C tự chọn dùng quy tắc mẫu 10 giây khi giá giữa dự báo tăng, 3 giây khi giảm hoặc ngang. B giữ số bước gốc hoặc bỏ qua. Chỉ nhánh giảm bước thử khối lượng nhỏ hơn. Chưa xếp hạng.</p>'
 const scope='<p>Mỗi phiên mô phỏng gồm 30 giây không chồng lấn, phát lại lịch tín hiệu từ đầu. Chỉ dùng phiên đã kết thúc. Đường nối vốn dùng số dư riêng của mỗi sổ và giữ trần lỗ trong cùng ngày. Không cộng gộp với lượt gốc.</p>'
 box.innerHTML=header+'<div class="row exitButtons"><b>Trễ</b>'+r.cases.map(x=>'<button id="multiDelay'+x.delay+'">'+x.delay+' giây</button>').join('')+
   '<i></i><button id="multiBack">Về nhật ký</button></div><div id="multiWhole"></div>'+note+
   stabilityControls('multiBlock')+stabilityOverview(r.family,true)+'<div id="multiStable"></div><div id="multiBars"></div>'+
   '<h2>Cùng vốn và nối vốn</h2>'+scope+'<div id="multiList"></div>'+
   '<div class="row exitButtons exitOptions"><label><input id="multiAll" type="checkbox"> Bốn độ trễ</label><label><input id="multiTrades" type="checkbox"> Chi tiết vị thế và tín hiệu</label><button id="multiPreview">Xem trước báo cáo</button></div><div id="multiExport"></div>'
 const reset=()=>el('multiExport').innerHTML=''
 function draw(){
   reset()
   for(const item of r.cases)el('multiDelay'+item.delay).classList.toggle('on',item===c)
   el('multiWhole').innerHTML='<h3>Lượt gốc · '+(r.as_of<r.end?'Tới mốc đang xem':'Đến cuối mẫu')+'</h3>'+seriesResults(c.whole)+seriesSignals(r.signals)
   const stable=()=>el('multiStable').innerHTML=seriesStability(r,c,+el('multiBlock').value)
   el('multiBlock').onchange=stable
   stable()
   if(!c.sessions.length){set('multiList','Chưa đủ 30 giây từ khi khóa. Về nhật ký để tua tới cuối mẫu.');return}
   el('multiList').innerHTML='<label>Đường vốn <select id="multiRole">'+seriesRoles.filter(k=>c.whole.accounts[k]).map(k=>'<option value="'+k+'">'+seriesLabels[k]+'</option>').join('')+'</select></label><div id="multiPath"></div>'+c.sessions.map(seriesDetail).join('')
   el('multiRole').value=role
   function path(){reset();role=el('multiRole').value;el('multiPath').innerHTML=seriesPath(r,c,role);el('multiBars').innerHTML=seriesBars(r,c,role)}
   el('multiRole').onchange=path
   path()
 }
 link('multiBack',back)
 for(const item of r.cases)link('multiDelay'+item.delay,()=>{c=item;draw()})
 for(const id of ['multiAll','multiTrades'])el(id).onchange=reset
 link('multiPreview',()=>{
   const copy=JSON.parse(JSON.stringify({...r,curve:role,cases:el('multiAll').checked?r.cases:[c]}))
   if(!el('multiTrades').checked){
     delete copy.signals
     for(const d of copy.cases){
       for(const s of d.sessions)delete s.signals
       for(const v of [d.whole,...d.sessions.flatMap(s=>[s.reset,s.carry])]){
          delete v.paired.positions
          for(const a of Object.values<any>(v.accounts))delete a.reduced
       }
     }
   }
   const raw=JSON.stringify(copy)
   const html='<!doctype html><html lang="vi"><meta charset="utf-8"><title>TRACE · So nhiều phiên</title><style>body{max-width:980px;margin:3% auto;font:15px system-ui}table{width:100%}th,td{padding:6px;border-bottom:1px solid #ccc;text-align:left}summary{padding:8px;cursor:pointer}b{margin-left:12px}pre{white-space:pre-wrap;overflow-wrap:anywhere}</style>'+
      header+note+scope+'<h2>Độ ổn định qua các phiên</h2>'+stabilityOverview(copy.family,true)+(copy.signals?seriesSignals(copy.signals):'')+copy.cases.map(d=>'<h2>Trễ '+d.delay+' giây · Lượt gốc</h2>'+seriesResults(d.whole)+
      (d.sessions.length?[0,1,2].map(i=>seriesStability(copy,d,i)).join('')+seriesBars(copy,d,role)+seriesPath(copy,d,role)+d.sessions.map(seriesDetail).join(''):'<p>Chưa đủ một phiên.</p>')).join('')+
      '<details><summary>Dữ liệu đã chọn</summary><pre>'+safe(raw)+'</pre></details></html>'
   el('multiExport').innerHTML='<p>'+copy.cases.length+' mức trễ · Đường vốn '+seriesLabels[role]+' · Gồm số dư mô phỏng của các sổ nghiên cứu.</p><pre>'+safe(JSON.stringify(copy,null,2))+'</pre><button id="multiJSON">Lưu JSON</button> <button id="multiHTML">Lưu HTML</button><p id="multiPathOut"></p>'
   for(const ext of ['html','json'])link('multi'+ext.toUpperCase(),async()=>{
     const saved=await call('save',{ext,body:ext==='json'?raw:html})
     if(el('multiPathOut'))set('multiPathOut',saved.path)
   })
 })
 draw()
}
