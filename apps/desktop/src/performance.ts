// Work with the two realized legs of each settled pair, never the open position.
// Records arrive newest first and pages may end in the middle of a month.
namespace PerformanceView {
 const legs=['fixed','managed'] as const
 const n=(x:number)=>Number.isFinite(x)?x.toLocaleString('vi-VN',{maximumFractionDigits:4}):'—'
 const date=(at:number)=>new Date(at*1000).toLocaleString('vi-VN')
 export const costs=(p,k)=>p.qty*(p.entry*p.fee+p[k].price*(p.exit_fee??p.fee)+2*(p.flat||0))
 export const risk=p=>p.qty*(Math.abs(p.entry-p.initial)+p.entry*p.fee+p.initial*(p.exit_fee??p.fee)+2*(p.flat||0))
 const blank=()=>({net:0,peak:0,drawdown:0,won:0,lost:0,wins:0,losses:0,flat:0,streak:0,longestLoss:0,
   rTotal:0,rCount:0,fees:0,carry:0,profitFactor:null as number|null,meanR:null as number|null})
 export function ledger(){
   const samples:{at:number,fixed:number,managed:number}[]=[]
   const books={fixed:blank(),managed:blank()}
   const buckets=new Map<string,{group:string,count:number,fixed:number,managed:number}>()
   let better=0,worse=0
   function push(item){
     const p=item.trade,at=item.at
     if(!Number.isFinite(at)||!p||legs.some(k=>!Number.isFinite(item[k])||!Number.isFinite(costs(p,k))))throw Error('Bản ghi chưa đủ dữ liệu chi phí.')
     if(samples.length&&samples.at(-1).at<at)throw Error('Nhật ký không đúng thứ tự thời gian.')
     const unit=risk(p)
     samples.push({at,fixed:item.fixed,managed:item.managed})
     if(item.managed>item.fixed)better++
     if(item.managed<item.fixed)worse++
     const day=new Date(at*1000)
     for(const group of [p.side>0?'Mua':'Bán khống',day.getFullYear()+'-'+String(day.getMonth()+1).padStart(2,'0')]){
       const b=buckets.get(group)||{group,count:0,fixed:0,managed:0}
       b.count++;b.fixed+=item.fixed;b.managed+=item.managed;buckets.set(group,b)
     }
     for(const k of legs){
       const b=books[k],v=item[k]
       if(v>0){b.won+=v;b.wins++}else if(v<0){b.lost-=v;b.losses++}else b.flat++
       b.streak=v<0?b.streak+1:0
       b.longestLoss=Math.max(b.longestLoss,b.streak)
       b.fees+=costs(p,k);b.carry+=p[k].carry||0
       if(unit>0&&Number.isFinite(unit)){b.rTotal+=v/unit;b.rCount++}
     }
   }
   function finish(){
     const curve=[{at:0,fixed:0,managed:0}]
     const result={fixed:{...books.fixed},managed:{...books.managed}}
     for(let i=samples.length-1;i>=0;i--){
       const point={...samples[i]}
       for(const k of legs){
         const b=result[k]
         b.net+=point[k];b.peak=Math.max(b.peak,b.net)
         b.drawdown=Math.max(b.drawdown,b.peak-b.net)
         b.profitFactor=b.lost?b.won/b.lost:null
         b.meanR=b.rCount?b.rTotal/b.rCount:null
         point[k]=b.net
       }
       curve.push(point)
     }
     return {curve,summary:{count:samples.length,...result,better,worse,equal:samples.length-better-worse,
       difference:result.managed.net-result.fixed.net,groups:Array.from(buckets.values())}}
   }
   return {push,finish}
 }
 export function render(host,result,currency){
   const {curve,summary:s}=result
   if(!s.count){host.textContent='Chưa có cặp lệnh đã đóng trong bộ lọc.';return}
   const f=s.fixed,m=s.managed
   const card=(b,title)=>'<section><b>'+title+'</b>'+row('Lãi/lỗ đã đóng',n(b.net))+row('Sụt giảm lớn nhất',n(b.drawdown))+
     row('Thắng / thua / hòa',[b.wins,b.losses,b.flat].join(' / '))+row('Tỷ lệ thắng',n(100*b.wins/s.count)+'%')+
     row('Chuỗi thua dài nhất',b.longestLoss)+row('Tổng lãi / tổng lỗ',b.lost?n(b.profitFactor):'Chưa có lỗ')+
     row('R trung bình · '+b.rCount+' lệnh',n(b.meanR??NaN))+row('Chi phí hai chiều',n(b.fees))+row('Funding / swap ghi nhận',n(b.carry))+'</section>'
   host.innerHTML='<h3>Theo bộ lọc · '+s.count+' cặp đã đóng · '+safe(currency)+'</h3><div class="pfChart"><div class="row"><b>Giữ SL / TP</b><b>Chủ động</b><i></i>Lãi/lỗ lũy kế</div><canvas role="img" aria-label="Hai đường lãi lỗ theo thứ tự đóng cặp"></canvas>'+
    '<input type="range" min="0" max="'+s.count+'" value="'+s.count+'" aria-label="Xem kết quả đến lệnh"><output></output></div>'+
    '<p>Chủ động trừ cố định <b>'+n(s.difference)+' '+safe(currency)+'</b> · Tốt hơn '+s.better+' · Kém hơn '+s.worse+' · Bằng nhau '+s.equal+'</p>'+
    '<div class="jrPair">'+card(f,'Giữ SL / TP')+card(m,'Chủ động')+'</div>'+
    '<details><summary>Theo hướng và tháng đóng · giờ máy</summary><table class="pfTable"><thead><tr><th>Nhóm</th><th>Số lệnh</th><th>Cố định</th><th>Chủ động</th><th>Chênh lệch</th></tr></thead><tbody>'+
    s.groups.map(g=>'<tr><td>'+safe(g.group)+'</td><td>'+g.count+'</td><td>'+n(g.fixed)+'</td><td>'+n(g.managed)+'</td><td>'+n(g.managed-g.fixed)+'</td></tr>').join('')+
    '</tbody></table></details><p>Lũy kế từ 0 theo thứ tự đóng cả hai nhánh, chỉ trên lệnh đã lọc. Sụt giảm đo từ đỉnh lũy kế, chưa tính vị thế mở. Chi phí đã nằm trong kết quả. R dùng rủi ro ban đầu. Swap hoặc funding bằng 0 có thể do thiếu dữ liệu.</p>'
   const canvas=host.querySelector('canvas'),slider=host.querySelector('input'),out=host.querySelector('output')
   const width=Math.max(360,Math.floor(host.clientWidth)-32),height=156,scale=window.devicePixelRatio||1
   canvas.width=width*scale;canvas.height=height*scale
   const ctx=canvas.getContext('2d')
   ctx.scale(scale,scale)
   const lo=curve.reduce((v,p)=>Math.min(v,p.fixed,p.managed),0),hi=Math.max(f.peak,m.peak)
   const x=i=>8+(width-16)*i/s.count,y=v=>hi===lo?height/2:10+(height-20)*(hi-v)/(hi-lo)
   function update(){
     const i=+slider.value,p=curve[i]
     out.textContent=(i?'#'+i+' · '+date(p.at):'Đầu kỳ')+' · '+n(p.fixed)+' / '+n(p.managed)+' '+currency
     ctx.clearRect(0,0,width,height);ctx.lineWidth=1;ctx.strokeStyle='#506276'
     ctx.beginPath();ctx.moveTo(0,y(0));ctx.lineTo(width,y(0));ctx.moveTo(x(i),0);ctx.lineTo(x(i),height);ctx.stroke()
     for(const k of legs){
       ctx.lineWidth=2;ctx.strokeStyle=k==='fixed'?'#69aaff':'#65e3be'
       ctx.setLineDash(k==='fixed'?[]:[6,3]);ctx.beginPath()
       curve.forEach((a,j)=>ctx.lineTo(x(j),y(a[k])));ctx.stroke();ctx.setLineDash([])
     }
   }
   slider.oninput=update
   canvas.onpointerdown=e=>{slider.value=String(Math.round((e.offsetX/canvas.clientWidth*width-8)*s.count/(width-16)));update()}
   update()
 }
}
