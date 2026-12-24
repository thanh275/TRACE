// Descriptive, out-of-sample direction checks. Never orders or a strategy switch.
namespace ChartLab {
 type Spec={k:string,n:number}
 export function evaluate(rows:Bar[],frame:number,partial:Set<number>){
   const specs:Spec[]=[{k:'EMA',n:10},{k:'EMA',n:30},{k:'SMA',n:20},{k:'RSI',n:14},{k:'MACD',n:9},{k:'BB',n:20}]
   if(rows.every(b=>valid(b.buy)&&valid(b.sell)))specs.push({k:'VWMA',n:20})
   const signals=specs.map(s=>{
     const lines=calc(s,rows)
     return rows.map((b,i)=>Math.sign(s.k==='MACD'?lines[2][i]:s.k==='RSI'?lines[0][i]-50:s.k==='BB'?lines[0][i]-b.c:b.c-lines[0][i]))
   })
   const observations=[] as {i:number,dir:number}[]
   let run=0
   for(let i=0;i<rows.length-1;i++){
     if(i&&rows[i].time!==rows[i-1].time+frame)run=0
     run=partial.has(rows[i].time)?0:run+1
     const dir=Math.sign(rows[i+1].c-rows[i].c)
     if(run>=40&&rows[i+1].time===rows[i].time+frame&&!partial.has(rows[i+1].time)&&dir&&signals.every(s=>valid(s[i])))observations.push({i,dir})
   }
   const hits=specs.map(()=>0),chosen=specs.map(()=>0)
   const warm=Math.floor(observations.length/2)
   let correct=0,baseline=0
   const best=()=>hits.reduce((a,x,j)=>x>hits[a]?j:a,0)
   for(let j=0;j<observations.length;j++){
     const {i,dir}=observations[j]
     if(j>=warm){
       const pick=best()
       chosen[pick]++
       correct+=Number(signals[pick][i]===dir)
       baseline+=Number(Math.sign(rows[i].c-rows[i-1].c)===dir)
     }
     // Update only after scoring the frozen prediction for the next closed bar.
     signals.forEach((s,k)=>hits[k]+=Number(s[i]===dir))
   }
   return {specs,hits,chosen,pick:specs[best()],tested:observations.length-warm,total:observations.length,correct,baseline}
 }
 export function show(t:Sim.Tab,f:number,data:Bar[],partial:Set<number>,studies:Spec[],save:(a:Spec[])=>Promise<void>,key:string){
   const r=evaluate(data,f,partial),title='So chỉ báo · '+t.symbol+' · '+Sim.label(f)
   if(r.tested<20){modal(title,'<p>Chưa đủ mẫu để so sánh. Hãy mở rộng khoảng xem. Mỗi đoạn cần 40 nến liên tiếp trước mốc dự báo, bỏ qua nến thiếu nhịp và giá đóng không đổi.</p>');return}
   const label=(s:Spec)=>s.k+' '+s.n
   const pct=(n:number)=>n+' / '+r.tested+' · '+(100*n/r.tested).toFixed(1)+'%'
   const name=key+'.research.'+f
   let previous=''
   try{
     const record={from:data[0].time,to:data.at(-1).time,pick:label(r.pick),tested:r.tested,correct:r.correct,baseline:r.baseline}
     const history=JSON.parse(localStorage.getItem(name)||'[]').filter(h=>h.from!==record.from||h.to!==record.to).slice(-9)
     const old=history.at(-1)
     if(old)previous='<p>Lần xem trước đến '+safe(new Date(old.to*1000).toLocaleString('vi-VN'))+' · '+safe(old.pick)+' · '+safe(old.correct)+' / '+safe(old.tested)+'</p>'
     localStorage.setItem(name,JSON.stringify([...history,record]))
   }catch{previous='<p>Không lưu được tóm tắt tại máy.</p>'}
   const already=studies.some(s=>label(s)===label(r.pick))
   modal(title,'<small>NGHIÊN CỨU TẠI MÁY · '+data.length+' NẾN ĐÃ NẠP</small><h2>'+label(r.pick)+' dẫn đầu khi kết thúc mẫu</h2>'+
     '<p>Nửa đầu dùng để so sánh. Từ nửa sau, mỗi bước chọn chỉ báo có nhiều dự báo đúng nhất đến thời điểm đó rồi mới kiểm tra hướng đóng cửa nến kế tiếp. Điểm dưới đây thuộc chuỗi lựa chọn thay đổi theo thời gian.</p>'+
     row('Chọn cuốn chiếu',pct(r.correct))+row('Giữ hướng nến trước',pct(r.baseline))+
     '<details><summary>Số lần chọn từng chỉ báo</summary>'+r.specs.map((s,i)=>row(label(s),r.chosen[i])).join('')+
     '<p>MA so với giá đóng, RSI so với 50, MACD theo dấu histogram, BB theo hướng trở về giữa dải. Khi hòa ưu tiên theo thứ tự trên. Chỉ chấm khi đủ 40 nến liền trước, nến sau đủ nhịp và giá thay đổi. Dự báo trung tính tính là chưa đúng.</p></details>'+
     '<p>Chưa tính phí hay lợi nhuận. Chỉ thêm lớp hiển thị, giữ nguyên AI và sổ mô phỏng.</p>'+previous+
     '<button class="primary" id="cd-add" '+(already||studies.length>=8?'disabled':'')+'>'+(already?'Đã có trên biểu đồ':studies.length>=8?'Đã đủ 8 chỉ báo':'Thêm '+label(r.pick))+'</button>')
   el('cd-add').onclick=()=>save([...studies,r.pick]).catch(e=>toast(String(e)))
 }
}
