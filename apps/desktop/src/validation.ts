// Read-only presentation of a locked validation report. Legacy runs keep their original fields.
const validationTargets={cash:'Đứng ngoài',standard:'Khung chuẩn',personal:'Khung của tôi',control:'Đối chứng khi im lặng'}
function validationMean(v,risk){
 return v.count?fmt((v.main_cents-v.other_cents)/v.count/risk,4):'—'
}
function validationBand(b){
 return b?fmt(b[0]/1e6,4)+' … '+fmt(b[1]/1e6,4):'Thiếu mẫu'
}
function validationTable(r,key){
 const lines=r.validation.cases.map(c=>{
   const v=c[key]
   return '<tr><td>'+c.delay_s+' giây</td><td>'+(c.stress?'Bất lợi':'Thường')+'</td><td>'+v.count+' / '+c.scheduled+'</td>'+
     '<td class="mainResult">'+validationMean(v,r.risk_cents)+'</td><td>'+v.positive_sessions+' / '+v.sessions+'</td><td>'+validationBand(v.blocks[1])+'</td></tr>'
 })
 return benchTable(['Độ trễ','Chi phí','Mốc chung','Δ trung bình (R)','Phiên Δ > 0','Khoảng 95% · khối 2'],lines)
}
function validationChart(r,key,i){
 const normal=r.validation.cases[i*2][key],stress=r.validation.cases[i*2+1][key]
 if(!normal.count)return '<p class="sampleStrip">Chưa có mốc so được. Kiểm tra khung đã lưu, thời hạn và độ trễ của lượt này.</p>'
 const series=[normal,stress].map(s=>s.series.map(([n,a,b])=>n?(a-b)/n/r.risk_cents:null))
 const max=Math.max(0.0001,...series.flat().map(Math.abs))
 let svg='<svg viewBox="0 0 740 143" role="img" aria-label="Chênh lệch R theo phiên, thường và bất lợi"><line x1="50" y1="64" x2="738" y2="64" stroke="#738699"/>'+
    '<g fill="#a8b9c9" font-size="11"><text x="2" y="14">'+fmt(max,3)+'</text><text x="31" y="68">0</text><text x="0" y="121">−'+fmt(max,3)+'</text></g>'
 for(let j=0;j<normal.series.length;j++){
   const x=50+j*28.6
   svg+='<text x="'+(x+13)+'" y="139" text-anchor="middle" fill="#a8b9c9" font-size="11">'+(j+5)+'</text>'
   for(const k of [0,1]){
      const v=series[k][j]
      if(v===null)continue
      const h=54*v/max
      svg+='<rect x="'+(x+4+k*10)+'" y="'+(64-Math.max(0,h))+'" width="8" height="'+Math.abs(h)+'" fill="'+(k?'#f6bf70':'#68e6c0')+'"><title>Phiên '+(j+5)+' · '+(k?'Bất lợi':'Thường')+' · '+fmt(v,5)+'R</title></rect>'
   }
 }
 return '<div class="valPlot"><div><b>Δ theo phiên · R</b><span>● Thường</span><span>● Bất lợi</span></div>'+svg+'</svg></div>'+
  '<details><summary>Độ nhạy theo độ dài khối</summary>'+benchTable(['Khối','Thường · R','Bất lợi · R'],[1,2,4].map((k,j)=>
    '<tr><td>'+k+' phiên</td><td>'+validationBand(normal.blocks[j])+'</td><td>'+validationBand(stress.blocks[j])+'</td></tr>'))+'</details>'
}
function validationNotes(r){
 const v=r.validation
 return '<details><summary>Cách tách phiên và tính khoảng</summary><p>Bài thử riêng gồm 32 phiên mô phỏng, mỗi phiên 2 giờ. Bốn phiên đầu làm lịch sử. Sáu vòng sau chấm 24 phiên. Bốn phiên cuối được tách riêng. Xem tình trạng trong Xác nhận theo nhóm. Một mốc thiếu dữ liệu mỗi phiên. Nhãn của cả nhóm phải sẵn sàng trước ranh giới. Không huấn luyện mô hình.</p>'+
 benchTable(['Phiên đánh giá','Mốc quá khứ','Mốc chấm','Đã loại lũy kế'],v.splits.map(f=>'<tr><td>'+f.first+'–'+f.last+'</td><td>'+f.past+'</td><td>'+f.score+'</td><td>'+f.excluded_to_date+'</td></tr>'))+
 '<p>Lịch đặt sẵn gồm 5 giây, 5 phút, 1 giờ và các mốc im lặng. Phiên dùng đường giá mô phỏng khác nhau. So trên đúng các mốc cả hai phương án chấm được. Chi phí cho cả lượt mua và bán là 0,06 hoặc 0,20 đơn vị tiền định giá, gồm chênh lệch và phí. 1R = 10 đơn vị. Đứng ngoài có chi phí bằng 0.</p>'+
 '<p>Lấy mẫu lại 2.000 lần theo khối 1, 2 và 4 phiên liền nhau, nối cuối về đầu. Mỗi lần giữ nguyên các cặp kết quả rồi chia tổng chênh lệch cho tổng số mốc chung. Khoảng giữa 95% chỉ mô tả độ dao động trên mẫu. Khoảng này chưa đủ để công nhận lợi thế.</p></details>'
}
function validationExport(r){
 if(!r.validation)return ''
 return '<h2>Kiểm định 24 phiên · Mô phỏng</h2><p>Δ = nhánh chính trừ phương án so sánh, đơn vị R. Chưa có bằng chứng thị trường.</p>'+
 Object.entries(validationTargets).map(([key,label])=>'<h3>'+label+'</h3>'+validationTable(r,key)).join('')+validationNotes(r)+
 '<h2>Độ ổn định qua các phiên</h2>'+stabilityOverview(r.validation.family,false)+
 (r.validation.family?Object.keys(validationTargets).map(k=>[0,1,2].map(i=>benchmarkStability(r,k,i)).join('')).join(''):'')
}
function validationPanel(r){
 if(!r.validation)return '<p>Lượt cũ chỉ có mẫu 2 giờ. Chạy lượt mới để xem thêm kiểm định nhiều phiên.</p>'
 return '<section id="validationPanel"><div class="row"><b>24 phiên · 6 vòng kiểm định</b><i></i><select id="valTarget" aria-label="Phương án so sánh">'+
 Object.entries(validationTargets).map(([key,label])=>'<option value="'+key+'">'+label+'</option>').join('')+
 '</select><select id="valDelay" aria-label="Độ trễ đồ thị">'+[1,3,5,10].map((s,i)=>'<option value="'+i+'">'+s+' giây</option>').join('')+'</select></div>'+
 '<p>Δ = nhánh chính trừ phương án đã chọn. Mỗi phiên có 12 cơ hội. Đây là mô phỏng, chưa có bằng chứng thị trường.</p>'+
 '<div id="valGraph"></div><div id="valPairs"></div>'+validationNotes(r)+
 (r.validation.family?stabilityControls('valBlock'):'')+stabilityOverview(r.validation.family,false)+'<div id="valStable"></div></section>'
}
function wireValidation(r){
 const target=el('valTarget'),delay=el('valDelay')
 if(!target)return
 function draw(){
    const c=r.validation.cases[+delay.value*2]
    el('valGraph').innerHTML=validationChart(r,target.value,+delay.value)+
      '<p>Trễ '+c.delay_s+' giây · Nhánh chính có '+c.cash.count+' mốc chấm được, '+c.missing+' thiếu dữ liệu, '+c.expired+' hết hạn, '+c.outside+' ngoài mẫu, '+c.unset+' chưa đặt khung.</p>'
    el('valPairs').innerHTML=validationTable(r,target.value)
    if(el('valBlock'))el('valStable').innerHTML=benchmarkStability(r,target.value,+el('valBlock').value)
 }
 target.onchange=delay.onchange=draw
 if(el('valBlock'))el('valBlock').onchange=draw
 draw()
}
