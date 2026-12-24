// Display only the family already computed by the core. Filters never recalculate it.
const stabilityNumber=(p)=>p==null?'—':p>0&&p<0.0001?'<span>&lt;0,0001</span>':fmt(p,4)
function stabilityOverview(f,m5){
 if(!f)return '<p>Lượt cũ chưa có số liệu độ ổn định. Giữ nguyên lịch sử, chạy lượt mới để xem.</p>'
 const scope=m5?'Từng nhánh trừ B trên các phiên cùng vốn. Không đưa đường nối vốn và sổ tăng phí D vào kiểm định.':
 'Nhánh chính trừ phương án đang chọn. Mỗi dòng dùng các mốc chung của hai bên.'
 const state=!f.finalized?'Chưa đến cuối mẫu. Chỉ hiển thị số liệu mô tả.':f.computed?
  'Tính được '+f.computed+' / '+f.size+' phép thử của lượt này.':'Chưa đủ khối có chênh lệch để tính p.'
 return '<p>'+scope+'</p><p class="stabilityNotice">'+state+' Mẫu giả lập, chưa công nhận lợi thế.</p>'+
   '<details><summary>Cách đọc kết quả · '+f.size+' phép so sánh đã định trước</summary>'+
   '<p>Độ phủ là số phiên có thể so trên tổng số phiên. Cột bỏ phiên tốt nhất lấy tổng chênh lệch trừ phiên có chênh lệch cao nhất. Dấu — nghĩa là thiếu dữ liệu hoặc không áp dụng.</p>'+
   '<p>Chia theo thứ tự thời gian thành khối 1, 2 hoặc 4 phiên, không chồng lấn. Bỏ cả khối nếu thiếu phiên và bỏ phần cuối chưa đủ khối. Cộng chênh lệch trong từng khối. Dấu +, =, − đếm khối tốt hơn, hòa và kém hơn.</p>'+
   '<p>Kiểm định dấu hai phía giả định các dấu độc lập và có cơ hội tăng, giảm ngang nhau. Loại hòa và chỉ tính từ '+f.min_decisive+' khối khác hòa trong bài thử. Các phiên liền nhau có thể còn phụ thuộc. p không cho biết xác suất có lãi.</p>'+
   '<p>Holm hiệu chỉnh trên cả '+f.size+' phép so sánh của một lượt, gồm cả các độ trễ và độ dài khối không hiển thị. Không gộp các lượt khác. Khoảng 95% dùng 2.000 lần lấy mẫu lại theo khối, chỉ mô tả độ dao động.</p></details>'
}
function stabilityTable(rows,idx,m5){
 const money=v=>v==null?'—':m5?seriesDiff(v):((v>0?'+':'')+fmt(v/100,2))
 return benchTable([m5?'Nhánh':'Trễ · Phí','Độ phủ','Tổng Δ','Bỏ tốt nhất','+ / = / −','p gốc','p Holm'],rows.map(([label,v])=>{
   const b=v.blocks[idx],fragile=v.total>0&&v.without_best!=null&&v.without_best<=0
   return '<tr><td>'+label+'</td><td>'+v.available+' / '+v.scheduled+'</td><td>'+money(v.total)+'</td>'+
    '<td'+(fragile?' class="fragile"':'')+'>'+money(v.without_best)+(fragile?' *':'')+'</td>'+
    '<td>'+b.up+' / '+b.ties+' / '+b.down+'</td><td>'+stabilityNumber(b.p)+'</td><td>'+stabilityNumber(b.holm)+'</td></tr>'
 }))+(rows.some(([,v])=>v.total>0&&v.without_best!=null&&v.without_best<=0)?
 '<p class="stabilityNotice">* Tổng chênh lệch không còn dương khi bỏ phiên tốt nhất.</p>':'')
}
function stabilityControls(id){
 return '<div class="row"><h3>Độ ổn định qua các phiên</h3><i></i><label>Khối <select id="'+id+'">'+
 [1,2,4].map((n,i)=>'<option value="'+i+'" '+(i===1?'selected':'')+'>'+n+' phiên</option>').join('')+'</select></label></div>'
}
function benchmarkStability(r,key,idx){
 const v=r.validation
 if(!v.family)return ''
 return '<p>'+validationTargets[key]+' · Tổng Δ theo đồng tiền định giá · Khối '+v.family.lengths[idx]+' phiên</p>'+
  stabilityTable(v.cases.map(c=>[c.delay_s+' giây · '+(c.stress?'Bất lợi':'Thường'),c.stability[key]]),idx,false)
}
function seriesStability(r,c,idx){
 if(!r.family||!c.sessions.length)return ''
 const rows=r.family.targets.map(k=>[seriesLabels[k],c.stability[k]])
 const band=b=>b?seriesCash(b[0])+' … '+seriesCash(b[1]):'—'
 return '<p>Trễ '+c.delay+' giây · Khối '+r.family.lengths[idx]+' phiên · '+r.currency+'</p>'+stabilityTable(rows,idx,true)+
  '<details><summary>Độ dao động và khối bị loại</summary>'+
  benchTable(['Nhánh','Δ thấp nhất','Δ cao nhất','Khoảng 95% · Δ TB mỗi phiên','Khối thiếu','Phiên dư'],
    rows.map(([label,v])=>researchRow(label,seriesCash(v.worst),seriesCash(v.best),band(v.intervals[idx]),v.blocks[idx].missing,v.blocks[idx].tail)))+'</details>'
}
function seriesBars(r,c,role){
 if(!r.family||!c.sessions.length)return ''
 const key=role==='main'?'early':role
 if(key==='stress')return '<p>D thay đổi chi phí nên chỉ dùng để thử phí bất lợi.</p>'
 const diffs=c.sessions.map(s=>{
   const a=s.reset.accounts
   return a[key].status==='ok'&&a.main.status==='ok'?a[key].net-a.main.net:null
 })
 if(!diffs.some(x=>x!=null))return '<p>Không có phiên chung hợp lệ cho nhánh này.</p>'
 const max=Math.max(1,...diffs.map(x=>Math.abs(x??0))),width=660/diffs.length
 const cells=diffs.map((v,i)=>{
    const x=30+width*(i+0.5),w=Math.min(width*0.54,58),height=Math.abs(v??0)*44/max
    const color=v==null?'#b4c6db':v>0?'#68e6c0':v<0?'#ff8692':'#b4c6db'
    const y=v>0?69-height:69
    return '<g><rect fill="'+color+'" x="'+(x-w/2)+'" y="'+y+'" width="'+w+'" height="'+(v==null?0:Math.max(1,height))+'"/>'+
       '<text x="'+x+'" y="'+(v<0?y+height+14:y-7)+'" fill="'+color+'">'+seriesDiff(v)+'</text><text fill="#bdd1e5" x="'+x+'" y="149">P'+(i+1)+'</text></g>'
 }).join('')
 return '<h3>'+seriesLabels[key]+' trừ B · Cùng vốn · '+r.currency+'</h3><svg viewBox="0 0 720 160" role="img" aria-label="Chênh lệch ròng theo phiên" style="background:#101f30;border-radius:10px;width:100%;max-height:184px">'+
  '<path d="M15 69 H705" stroke="#66849e"/><g font-size="11" text-anchor="middle">'+cells+'</g></svg>'
}
