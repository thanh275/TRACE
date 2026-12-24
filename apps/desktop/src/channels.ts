// A selection starts a separate, immutable synthetic tape. Nothing subscribes to an exchange.
let depthMode=false
const channelNames=['Khớp lệnh','Bid/Ask','Độ sâu']
function picked(root:HTMLElement):number{
 return Array.from(root.querySelectorAll<HTMLInputElement>('input:checked')).reduce((m,x)=>m|Number(x.value),0)
}
function marketId(mask:number){return mask===7?'M':'M'+mask}
function describeMask(m:number){
 if(!m)return 'Chọn ít nhất một kênh'
 return [m&1?'Nến giá khớp và lượng mua/bán':m&2?'Nến báo giá':'Chỉ sổ lệnh',m&3&&m&4?'Độ sâu':'',m&1&&m&2?'Bid/Ask':''].filter(Boolean).join(' · ')
}
function configureChoices(mask:number){
 const root=el('channelPick')
 const update=()=>{
   const m=picked(root)
   set('channelIntro',describeMask(m))
   el('marketTape').disabled=!m
 }
 for(const input of root.querySelectorAll('input')){input.checked=!!(+input.value&mask);input.onchange=update}
 update()
}
function chooseChannels(){
 pause()
 const gen=state.gen,at=state.frame.at
 modal('Kênh BTCUSDT · Mô phỏng','<p>Áp dụng sẽ mở mẫu riêng ở cùng mốc và giữ lịch sử mẫu cũ. Không kết nối mạng.</p><div id="maskPick">'+
 channelNames.map((name,i)=>'<label><input type="checkbox" value="'+(1<<i)+'" '+(state.meta.mask&(1<<i)?'checked':'')+'> '+name+'</label>').join('')+
 '</div><p id="chosenMask"></p><button class="primary" id="useMask">Áp dụng</button>')
 const root=el('maskPick')
 function change(){
   const m=picked(root)
   set('chosenMask',describeMask(m))
   el('useMask').disabled=!m||m===state.meta.mask
 }
 for(const input of root.querySelectorAll('input'))input.onchange=change
 change()
 bind('useMask',async()=>{
   if(gen!==state.gen)return
   const m=picked(root)
   if(m)await openTape(marketId(m),at)
 })
}
function applyPlotMode(){
 el('depthPlot').hidden=!depthMode
 canvas.hidden=depthMode||!!chart
 el('lwc').hidden=depthMode||!chart
 for(const id of ['interval','basis','ind','draw','fit','engine','removeLine'])el(id).hidden=depthMode
 set('depthToggle',depthMode?'Biểu đồ nến':'Đường độ sâu')
 el('depthToggle').classList.toggle('on',depthMode)
 if(depthMode){trendMode(false);drag=null;hover=null}
}
function channelSummary(book:any,mask=state.meta.mask){
 return channelNames.map((label,i)=>{
    const on=mask&(1<<i),gap=i===2&&on&&book&&!book.ready
    return '<span class="'+(!on?'off':gap?'warn':'')+'">'+(on?'● ':'○ ')+label+
       (!on?' · Tắt':!book?' · Chờ':gap?' · Chờ ảnh mới':i===2?' · Đồng bộ':'')+'</span>'
 }).join('')
}
function issueText(issue:any){
 if(!issue)return ''
 return clock(issue.start)+' · Mất đồng bộ độ sâu'+(issue.restored?' → '+clock(issue.restored)+' · Đã khôi phục':' · Chờ ảnh sổ mới')
}
function marketMetrics(info:any){
 const m=info.meta,book=info.frame?.market,issue=info.frame?.incident
 if(!m?.mask)return ''
 return '<h3>BTCUSDT · '+m.stream.split('+').length+' kênh mô phỏng</h3><div class="healthRow">'+channelSummary(book,m.mask)+'</div>'+
   (book?.update?row('ID báo giá',book.update):'')+
   (book?.matched!=null?row('Cùng ID khớp / lệch',book.matched+' / '+book.mismatch):'')+
   (book?.gaps!=null?row('Đứt chuỗi độ sâu',book.gaps)+row('Ảnh sổ đã đọc',book.snapshots):'')+
   (issue?'<p class="'+(issue.restored?'buy':'warn')+'">'+issueText(issue)+'</p>':'')+
   '<p>'+describeMask(m.mask)+'. Lượng chờ được tách khỏi khối lượng khớp.</p>'
}
function showIssue(issue:any){
 const panel=el('incidentStrip')
 panel.hidden=!issue
 panel.classList.toggle('resolved',!!issue?.restored)
 panel.textContent=issueText(issue)
}
// A single display surface, derived exclusively from the verified levels at the replay cursor.
function plotDepth(){
 const m=state.frame.market,root=el('depthPlot')
 if(!m?.ready){
   root.innerHTML='<p class="warn">'+(m?'Đã ẩn sổ cũ · Đang chờ đồng bộ lại':'Chưa có sổ lệnh tại mốc này')+'</p>'
   return
 }
 const n=+el('levels').value
 const accumulate=(levels:number[][])=>{
   let total=0
   return levels.slice(0,n).map(([p,q])=>({p:p/100,q:q/1000,sum:(total+=q)/1000}))
 }
 const bids=accumulate(m.bids),asks=accumulate(m.asks)
 const left=bids.at(-1).p,right=asks.at(-1).p,cap=Math.max(bids.at(-1).sum,asks.at(-1).sum)
 const x=p=>62+678*(p-left)/(right-left),y=q=>316-258*q/cap
 const path=(a,color)=>{
    const line='M'+x(a[0].p)+' 316'+a.map(l=>'H'+x(l.p)+'V'+y(l.sum)).join('')
    return '<path d="'+line+'V316Z" fill="'+color+'" opacity=".15"/><path d="'+line+'" fill="none" stroke="'+color+'" stroke-width="2"/>'+
    a.map(v=>'<circle cx="'+x(v.p)+'" cy="'+y(v.sum)+'" r="4" fill="'+color+'"><title>'+fmt(v.p,2)+' USDT · '+fmt(v.q)+' BTC · Lũy kế '+fmt(v.sum)+' BTC</title></circle>').join('')
 }
 root.innerHTML='<div class="depthTitle"><b class="buy">Mua chờ '+fmt(bids.at(-1).sum)+' BTC</b><span>'+n+' mức mỗi bên</span><b class="sell">Bán chờ '+fmt(asks.at(-1).sum)+' BTC</b></div>'+
 '<svg viewBox="0 0 800 370" role="img" aria-label="Khối lượng lũy kế theo giá">'+
 [0,1,2,3,4].map(i=>'<path d="M62 '+y(cap*i/4)+'H740" stroke="#293849"/><text x="8" y="'+(y(cap*i/4)+4)+'">'+fmt(cap*i/4)+'</text>').join('')+
 path(bids,mint)+path(asks,red)+
 '<text x="8" y="31">BTC</text><text x="62" y="345">'+fmt(left,2)+'</text><text x="401" y="345" text-anchor="middle">Chênh '+fmt(asks[0].p-bids[0].p,2)+' USDT</text><text x="740" y="345" text-anchor="end">'+fmt(right,2)+'</text></svg>'
}

// Rank only by the active inputs. Both sides are immutable fixtures with the same clock.
function compareSamples(info:any){
 const active=info.meta.mask, at=info.frame.at
 const basis=(mask:number)=>mask&1?'Giá khớp':mask&2?({mid:'Giá giữa',bid:'Bid',ask:'Ask'})[info.quoteBasis]:'Không có nến'
 const names=(m:number)=>channelNames.filter((_,i)=>m&(1<<i)).join(' + ')
 const different=(m:number)=>names(m^active)
 const candidates=[1,2,3,4,5,6,7].filter(m=>m!==active&&info.segments.some(s=>s.id===marketId(m)))
 const cost=(m:number)=>Number(basis(m)!==basis(active))*4+channelNames.filter((_,i)=>(active^m)&(1<<i)).length
 candidates.sort((a,b)=>cost(a)-cost(b)||b-a)
 if(!candidates.length){
    modal('So sánh phiên','<p>Chưa có mẫu BTCUSDT thứ hai cùng nguồn và mốc gốc. Chọn Kênh trên biểu đồ, đổi một kênh rồi mở lại phần so sánh.</p>')
    return
 }
 modal('So sánh phiên · BTCUSDT','<p>Mẫu đang xem · '+names(active)+'</p><div class="row"><select id="peer">'+
 candidates.map(m=>'<option value="'+m+'">'+names(m)+'</option>').join('')+'</select><button id="suggest">Dùng gợi ý</button></div>'+
 '<p>Ưu tiên cùng loại giá, sau đó chọn mẫu có ít kênh khác nhất.</p><p id="difference"></p><button class="primary" id="runPair">Đối chiếu tại '+clock(at)+'</button><div id="pairResult"></div>')
 const select=el('peer')
 function explain(){
   const m=+select.value
   set('pairResult','')
   set('difference','Kênh khác nhau · '+different(m)+'. '+basis(active)+' / '+basis(m)+'. '+
     (basis(m)!==basis(active)?'Khác cơ sở giá, không tính chênh lệch giá. ':'')+
     'Cùng thời điểm gốc, khung '+info.frame.seconds+' giây nếu có nến. Chỉ đọc phần đã biết ở mốc chọn.')
 }
 explain()
 select.onchange=explain
 bind('suggest',()=>{select.selectedIndex=0;explain()})
 bind('runPair',async()=>{
   const mask=+select.value
   const result=await call('compare',{id:marketId(mask),at,basis:info.quoteBasis})
   if(info.gen!==state.gen||select!==el('peer')||+select.value!==mask)return
   const {left,right}=result
   const pair=(name,fn)=>'<tr><th>'+name+'</th><td>'+fn(left)+'</td><td>'+fn(right)+'</td></tr>'
   const status=s=>!(s.mask&4)?'Tắt':s.ready==null?'Chưa có':!s.ready?'Đang chờ':s.incident?.restored?'Đã khôi phục':'Đồng bộ'
   el('pairResult').innerHTML='<table class="comparison"><thead><tr><th>Tại '+clock(result.at)+'</th><th>Đang xem</th><th>Mẫu đã lưu</th></tr></thead><tbody>'+
    pair('Cơ sở giá',s=>basis(s.mask))+pair('Số nến',s=>s.mask===4?'—':s.bars)+pair('Đóng gần nhất · USDT',s=>fmt(s.close))+
    pair('Mua chủ động · BTC',s=>fmt(s.volume?.buy))+pair('Bán chủ động · BTC',s=>fmt(s.volume?.sell))+
    pair('Chênh mua bán · BTC',s=>fmt(s.volume?.delta))+pair('Độ sâu',status)+'</tbody></table><p>— &nbsp; Chưa có dữ liệu tương ứng. Hai mẫu dùng chung kịch bản mô phỏng.</p>'
 })
}
