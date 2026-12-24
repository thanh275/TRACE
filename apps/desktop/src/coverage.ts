// Calendar coverage is independent of the trading calendar. The end is
// exclusive, including when the displayed clock is in another time zone.
namespace MinuteHealth {
 const n=(x:number)=>x.toLocaleString('vi-VN')
 const time=(x:number)=>new Date(x*1000).toLocaleString('vi-VN')
 const day=86400
 export function empty(from:number){
   return {from,to:from,rows:0,marks:0,clear:0,settled:0,first:0,through:0,gaps:[] as number[][]}
 }
 export function merge(a,b){
   if(a.to!==b.from||b.to<=a.to)throw Error('Các khoảng đọc không liền nhau.')
   for(const k of ['rows','marks','clear','settled'])a[k]+=b[k]
   if(!a.first&&b.first)a.first=b.first
   if(b.through)a.through=b.through
   for(const [from,to] of b.gaps){
     const last=a.gaps.at(-1)
     if(last?.[1]===from)last[1]=to
     else a.gaps.push([from,to])
   }
   a.to=b.to
 }
 export async function show(t:Sim.Tab,revision:number,back){
   const s=t.download?.segments.find(x=>x.step===60&&x.first)
   const end=Math.max(t.latestBar||0,s?.last?s.last+60:0)
   const missing=t.download?.prefixMissing
   modal('Kiểm tra M1 · '+t.symbol,'<div id="mh"><div class="row"><b>'+safe(t.venue)+' · '+safe(t.product)+'</b><i></i><button id="mhBack">Giám sát</button></div>'+
    row('M1 trực tiếp gần nhất',t.latestBar?time(t.latestBar):'Chưa xác nhận')+
    row('Mốc cuối phần lịch sử',s?.last?time(s.last+60):'Chưa có')+
    (missing?'<p class="wsError">Thiếu tháng 09–12/2019. Phần này nằm ngoài kho đang kiểm tra.</p>':'')+
    '<div class="jrBar"><label>Khoảng kiểm tra<select id="mhDays"><option value="1">24 giờ</option><option value="7" selected>7 ngày</option><option value="30">30 ngày</option><option value="90">90 ngày</option>'+(s?'<option value="0">Từ đầu kho M1</option>':'')+'</select></label>'+
    '<label>Đến<select id="mhEnd"><option value="stored">Cuối dữ liệu đã lưu</option><option value="now">Phút vừa đóng</option></select></label>'+
    '<button id="mhRun" class="primary">Kiểm tra</button></div><p role="status" id="mhNote"></p><div id="mhResults"></div>'+
    '<p>Chỉ đọc M1 trên máy. Đếm theo phút lịch, tính cả thời gian nghỉ giao dịch và phần chưa tải. Không dùng nến M5, M15 hoặc H1 để lấp chỗ trống. Giờ máy, không tính mốc kết thúc.</p></div>')
   const host=el('mh'),out=el('mhResults'),note=el('mhNote'),run=el('mhRun')
   let token=0
   bind('mhBack',back)
   async function scan(){
     const id=++token,days=+el('mhDays').value
     const active=()=>host===el('mh')&&el('panel').open&&token===id
     const to=el('mhEnd').value==='now'?Math.floor(Date.now()/60000)*60:end
     const from=days?to-days*day:s?.first
     out.replaceChildren()
     if(!to||!from||from>=to){note.textContent='Chưa có nến M1 trong kho.';return}
     const a=empty(from)
     run.disabled=true
     try{
       while(a.to<to&&active()){
         note.textContent='Đang kiểm tra '+Math.floor(100*(a.to-from)/(to-from))+'% · Đóng để dừng.'
         const chunk=await call('space_coverage',{revision,key:t.key,from:a.to,to:Math.min(a.to+7*day,to)})
         if(!active())return
         merge(a,chunk)
       }
       if(!active())return
       const total=(to-from)/60
       if(a.rows+a.gaps.reduce((v,g)=>v+(g[1]-g[0])/60,0)!==total)throw Error('Số phút không khớp, hãy kiểm tra lại kho.')
       note.textContent=time(from)+' – '+time(to)
       const gapRows=a.gaps.slice(-50).reverse()
       out.innerHTML='<section class="wsCompare">'+row('Nến có trong kho',n(a.rows)+' / '+n(total)+' phút')+
         row('Phút không có nến',n(total-a.rows)+' · '+n(a.gaps.length)+' khoảng')+
         row('Khoảng trống dài nhất',n(a.gaps.reduce((max,g)=>Math.max(max,(g[1]-g[0])/60),0))+' phút')+
         (a.through?row('Nến cuối đóng lúc',time(a.through)):'')+'</section>'+
         (t.product==='futures'?'<section class="wsCompare"><b>Bằng chứng chi phí Futures</b>'+
           row('Có nến giá Mark',n(a.marks)+' / '+n(a.rows))+
           row('Có giá và tỷ lệ quyết toán funding',n(a.settled)+' phút')+
           row('Xác nhận không đến kỳ',n(a.clear)+' phút')+
           row('Chưa xác định đủ funding',n(a.rows-a.settled-a.clear)+' phút')+
           '<p>Nến Mark dùng cho mô phỏng ký quỹ. Chưa đủ thông tin tại kỳ thanh toán thì không thể xác nhận chi phí ròng.</p></section>':'')+
         (gapRows.length?'<h3>Khoảng trống gần nhất · '+gapRows.length+' / '+a.gaps.length+'</h3><table class="pfTable"><thead><tr><th>Từ</th><th>Đến</th><th>Phút</th></tr></thead><tbody>'+
          gapRows.map(([l,h])=>'<tr><td>'+time(l)+'</td><td>'+time(h)+'</td><td>'+n((h-l)/60)+'</td></tr>').join('')+'</tbody></table>':'<p>Đủ các phút trong khoảng đã chọn.</p>')
     }catch(e){if(active())note.textContent=String(e)}
     finally{if(active())run.disabled=false}
   }
   run.onclick=scan
   el('mhDays').onchange=el('mhEnd').onchange=scan
   return scan()
 }
}
