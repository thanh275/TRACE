// Display the Rust comparison verbatim. The direction is fixed at issue time.
const demoNames={up:'Tăng',flat:'Đi ngang',down:'Giảm'}
const demoState={...labelReasons,history:'Thiếu lịch sử'}
const metricText=v=>v==='infinity'?'∞':valid(v)?fmt(v,3):'—'
function demoResult(pair:any){
 const a=pair.mid,b=pair.trade
 const mid=demoNames[a.direction],trade=demoNames[b.direction]
 switch(pair.comparison){
   case 'conflict':return ['Hai dự báo khác hướng','Giá giữa nghiêng về '+mid.toLowerCase()+', giá khớp nghiêng về '+trade.toLowerCase()+'. Hai cơ sở giá cho hướng khác nhau nên TRACE chưa kết luận hướng chung.']
   case 'agree':return ['Cùng hướng · '+mid,'Hai dự báo mẫu cùng hướng. Xác suất và điểm của từng loại giá được giữ riêng.']
   case 'tie':return ['Chưa xác định được hướng','Có nhiều hướng cùng xác suất cao nhất. Chưa đủ cơ sở để kết luận đồng thuận hay bất đồng.']
   default:return ['Chưa đủ hai dự báo',['mid','trade'].filter(k=>!pair[k].p).map(k=>priceName[k]+' · '+demoState[pair[k].state]).join(' / ')+'. Chỉ chấm phần có dữ liệu hợp lệ.']
 }
}
function demoCards(pair:any){
 return ['mid','trade'].map(k=>{
   const s=pair[k]
   if(!s.p)return '<section><b>'+priceName[k]+'</b><p>'+demoState[s.state]+'</p></section>'
   const dist=['up','flat','down'].map((key,i)=>{
      const percent=Math.round(100*s.p[i])
      return '<div class="probLine '+key+'"><span>'+demoNames[key]+'</span><div><i style="width:'+percent+'%"></i></div><b>'+percent+'%</b></div>'
   }).join('')
   const verdict=s.state==='scored'?demoNames[s.outcome]:demoState[s.state]
   return '<section><div class="row"><b>'+priceName[k]+'</b><i></i><strong class="'+(s.direction||'tie')+'">'+
      (demoNames[s.direction]||'Đồng hạng')+'</strong></div><small>'+safe(s.input_id)+' · '+clock(s.cutoff_ms)+' · Biên ±'+halfCent(s.band)+' USDT</small>'+
      dist+'<div class="row actual">Kết quả<i></i><b>'+verdict+'</b></div><div class="demoScores"><span>Brier <b>'+metricText(s.brier)+'</b></span><span>Log loss <b>'+metricText(s.log_loss)+'</b></span></div></section>'
 }).join('')
}
function demoExport(review:any,issue:number){
 if(!review)return ''
 const pair=review.rows.find(r=>r.issue_ms===issue)
 const message=demoResult(pair)
 return '<h2>Dự báo mẫu · '+pathTitles[review.method]+'</h2><p>Kịch bản kiểm thử với xác suất đặt sẵn, không dùng AI.</p><h3>'+message[0]+'</h3><p>'+message[1]+'</p>'+
  '<div class="probCards">'+demoCards(pair)+'</div>'+horizonHTML(review,false)+reliabilityHTML(review.summary)
}
function setupDemo(d,getRow,clearExport,method){
 const pane=el('probView')
 pane.innerHTML='<div class="row"><select aria-label="Quy tắc biên" id="probRule"><option value="fixed">Biên cố định</option><option value="adaptive">Biên thích nghi</option></select><i></i><small>Kịch bản thử · Xác suất đặt sẵn · AI tắt</small></div><div id="probBody"></div>'
 const rule=el('probRule'),body=el('probBody')
 rule.value=method
 let request=0,review=null
 function stop(){
    ++request
    review=null
    body.innerHTML=''
    el('previewLabels').disabled=!getRow()
 }
 async function show(){
    const r=getRow(),serial=++request
    clearExport()
    review=null
    el('previewLabels').disabled=true
    if(!r){body.textContent='Hãy tua đến giây thứ nhất để xem mẫu.';return}
    body.textContent='Đang đối chiếu…'
    const issue=r.issue_ms
    try{
      const v=await call('review',{id:d.scope,at:d.as_of_ms,horizon:d.horizon_s,method:rule.value,issue})
      if(serial!==request||pane!==el('probView')||!el('panel').open||pane.hidden)return
      if(v.gen!==state.gen||d.as_of_ms!==state.frame.at){body.textContent='Mốc phát đã đổi. Mở lại bảng M4.';return}
      review=v.review
      const pair=review.rows.find(x=>x.issue_ms===issue)
      const [title,message]=demoResult(pair)
      const s=review.summary
      const conflicts=review.rows.filter(x=>x.comparison==='conflict')
      const next=conflicts.find(x=>x.issue_ms>issue)||conflicts[0]
      body.innerHTML='<div class="pairNotice '+pair.comparison+'" '+(v.announce?'role="alert"':'')+'><b>'+title+'</b><p>'+message+'</p></div>'+
       '<div class="probCards">'+demoCards(pair)+'</div>'+
       '<div class="row"><small>'+conflicts.length+' mốc khác hướng trong '+review.rows.length+' mốc gốc</small><i></i>'+
       '<button id="nextConflict" '+(!next||next.issue_ms===issue?'disabled':'')+'>Mốc bất đồng tiếp theo →</button></div>'+
       horizonHTML(review,true)+reliabilityHTML(s)+
       '<details><summary>Điểm trung bình · '+s.paired+' mốc đã chấm đủ hai phía</summary>'+
       ['mid','trade'].map(k=>row(priceName[k],'Brier '+metricText(s[k].brier)+' · Log loss '+metricText(s[k].log_loss))).join('')+
       '<p>Điểm thấp hơn cho thấy xác suất gán gần kết quả hơn. Hai cơ sở giá có thể cho nhãn khác nhau. Đây là phép thử công thức, chưa dùng để chọn mô hình.</p></details>'+
       '<details><summary>Cách đọc dự báo mẫu</summary><p>Ứng dụng lặp 5 bộ xác suất đặt sẵn theo giây gốc. Hướng là phương án có xác suất cao nhất duy nhất. Quy tắc biên quyết định nhãn ở đích. Bất đồng giữa hai dự báo được nhắc chung một lần cho cùng mốc và quy tắc.</p>'+
       '<p>Chỉ ghi thẻ xem lại vào kho mẫu trên máy. Mỗi phía có điểm riêng khi đến hạn. Brier cộng bình phương sai số của cả ba xác suất. Log loss là âm logarit tự nhiên của xác suất gán cho kết quả quan sát được.</p></details>'
      const picker=el('edgeCase')
      if(picker)picker.onchange=()=>{
         clearExport()
         el('edgeResult').innerHTML=edgeNotice(review.horizon_examples[Number(picker.value)])
      }
      el('previewLabels').disabled=false
      bind('nextConflict',async()=>{el('anchor').value=String(next.issue_ms);await el('anchor').onchange()})
    }catch(e){if(serial===request)body.textContent=String(e)}
 }
 rule.onchange=show
 return {show,stop,method:()=>rule.value,data:(all,issue)=>{
    if(!review||pane.hidden)return undefined
    return {...review,example_index:Number(el('edgeCase')?.value||0),rows:all?review.rows:review.rows.filter(x=>x.issue_ms===issue),summary:all?review.summary:undefined}
 }}
}

function reliabilityHTML(summary:any){
 if(!summary)return ''
 return '<details id="calibrationView"><summary>Độ phủ và xác suất theo từng hướng</summary>'+
 '<p>Mỗi dòng so sánh xác suất mẫu với số lần hướng đó xảy ra. Các dự báo có thể dùng chung đoạn giá. Kể cả các đoạn không chồng lấn vẫn có thể phụ thuộc nhau.</p>'+
 ['mid','trade'].map(k=>{
   const r=summary.reliability[k]
   if(!r.scored)return '<h4>'+priceName[k]+' · Chưa có điểm</h4>'
   return '<h4>'+priceName[k]+' · '+r.scored+' mốc có điểm · '+r.covered_ms/1000+' giây được phủ · '+r.non_overlapping+' đoạn không chồng lấn</h4>'+
   '<table><thead><tr><th>Hướng</th><th>Xác suất mẫu</th><th>Số lần xảy ra</th><th>Tỷ lệ quan sát</th></tr></thead><tbody>'+
   r.bins.map(b=>'<tr><th>'+demoNames[b.class]+'</th><td>'+fmt(100*b.p,0)+'%</td><td>'+b.hits+' / '+b.count+'</td><td>'+fmt(100*b.hits/b.count,1)+'%</td></tr>').join('')+'</tbody></table>'
 }).join('')+'<p>Chỉ có một phiên mô phỏng. Chưa đủ bằng chứng để đánh giá mô hình.</p></details>'
}
const horizonCases=['Khác khung','Cùng khung','Đồng hạng','Thiếu bằng chứng']
function edgeNotice(example:any){
 function verdict(v){
    if(v.state==='confirmed')return labelHorizons(v.seconds)
    if(v.state==='tied')return 'Đồng hạng · '+v.leaders.map(labelHorizons).join(' và ')
    return v.state==='disabled'?'Kênh đang tắt':'Thiếu bằng chứng'
 }
 const head=example.common_s?'Khung chung · '+labelHorizons(example.common_s):'Chưa có khung chung'
 return '<section class="edgeNotice"><strong>'+head+'</strong>'+
   ['mid','trade'].map(k=>'<div class="row"><span>'+priceName[k]+'</span><i></i><b>'+verdict(example[k])+'</b></div>').join('')+'</section>'
}
function horizonHTML(review:any,interactive:boolean){
 const cases=review.horizon_examples
 const chosen=review.example_index??0
 const control=cases.length>1 ? interactive ? '<select aria-label="Tình huống minh họa" id="edgeCase">'+
    horizonCases.map((name,i)=>'<option value="'+i+'">'+name+'</option>').join('')+'</select>' : '<b>'+horizonCases[chosen]+'</b>' : ''
 return '<details id="edgeView"><summary>Gợi ý khung · Ví dụ minh họa</summary>'+
  '<p>Giả định đã có kết quả kiểm chứng lợi thế ròng sau chi phí. Các ví dụ đặt sẵn tách riêng khỏi mẫu giá 2 phút. Khung đang xem được giữ nguyên.</p>'+
  control+'<div id="edgeResult" aria-live="polite">'+edgeNotice(cases[chosen])+'</div></details>'
}
