// One connection belongs to the native host. Every window reads the same snapshot.
let feedTimer:number
async function syncFeedBadge(){
 clearTimeout(feedTimer)
 if(state.meta)return
 const f=await call('feed_read',{check_alert:true})
 if(state.meta)return
 set('modeBadge',f.active?'BINANCE':'GIẢ LẬP')
 set('state',f.active?'BTCUSDT · Đang kiểm tra nguồn':'0 mã · Ngoại tuyến')
 set('feedOpen',f.active?'BTCUSDT · Xem hoặc dừng phiên trực tiếp':'Binance Spot · BTCUSDT · Kiểm tra trực tiếp')
 const message=frameAlert(f)
 if(message)deskNotices({symbol:'BTCUSDT',cfg:f.frame_alert,items:[{priority:1,message}]})
 if(f.active)feedTimer=window.setTimeout(syncFeedBadge,1500)
}
const feedPrice=(x)=>x==null?'—':fmt(Number(x)/1e8,2)
const feedRoles={research:'Nghiên cứu',final:'Tập cuối',shadow:'Chạy song song',compare:'Đối chiếu đa khung',preview:'Chỉ xem'}
function liveSimulation(f,now=Date.now()){
 if(!f.active||!f.fresh||f.history||!f.data?.frame?.ready||!['research','preview'].includes(f.purpose))return ''
 const valid=(f.visible||[]).filter(v=>v.issued_ms<=now&&now<v.issued_ms+1000&&now<v.expires_ms)
 if(!valid.length)return '<small>Chưa có trạng thái mô phỏng đủ điều kiện hiển thị.</small>'
 const members=(['mid','trade'] as const).flatMap(b=>(f.frames?.[b]?.frames||[]).map(h=>valid.find(v=>v.basis===b&&v.horizon_s===h)))
 const complete=members.length>0&&members.every(Boolean)
 const rows=valid.map(v=>'<div data-until="'+Math.min(v.expires_ms,v.issued_ms+1000)+'">'+
   row((v.basis==='mid'?'Giá giữa':'Giá khớp')+' · '+benchTime(v.horizon_s),v.participate?'Đủ điều kiện mô phỏng mua':'Đứng ngoài')+'</div>')
 return '<section><h3>Trạng thái mô phỏng · BTCUSDT</h3>'+rows.join('')+
   (complete?'<div data-until="'+Math.min(...members.map(v=>Math.min(v.issued_ms+1000,v.expires_ms)))+'">'+frameNotice(f.frames)+'</div>':new Set(valid.map(v=>v.horizon_s)).size>1?'<small>Chưa có kiểm chứng trên mốc chung. Chưa thể so sánh các khung.</small>':'')+'</section>'
}
function feedTable(f,points){
 const frame=f.data?.frame
 const label=f.active?f.data?.note||f.note:f.data?.state||f.note
 const text='<p>'+safe(label)+' · '+(f.data?.elapsed||0)+' giây</p>'
 if(f.purpose==='final'||f.purpose==='shadow'||f.purpose==='compare')return text+'<p>'+feedRoles[f.purpose]+' · Đã khóa. Ẩn giá và các số liệu cho đến khi đánh giá.</p>'
 if(!f.fresh||!frame?.ready){
   return text+'<p>Chưa có dữ liệu đồng bộ. Đã ẩn số liệu giá.</p>'
 }
 const a=frame.quote?.[2]??frame.asks[0]?.[0],b=frame.quote?.[0]??frame.bids[0]?.[0]
 const last=frame.last_price
 const value=last??(a!=null&&b!=null?(a+b)/2:null)
 if(value!=null&&!f.history)points.push(value)
 if(points.length>180)points.shift()
 let low=Math.min(...points),high=Math.max(...points)
 const line=points.map((v,i)=>i*680/Math.max(1,points.length-1)+','+(95-80*(v-low)/Math.max(1,high-low))).join(' ')
 const sum=(arr)=>arr.reduce((acc,level)=>acc+level[1],0)
 const bid=sum(frame.bids),ask=sum(frame.asks)
 return text+liveSimulation(f)+signalTable(f.data?.signals)+'<div class="metricsDesk">'+
   row('Giá khớp · USDT',feedPrice(last))+row('Bid / Ask',feedPrice(b)+' / '+feedPrice(a))+
   row('Chênh giá · USDT',a!=null&&b!=null?feedPrice(a-b):'—')+'</div>'+
   (points.length>1?'<small>'+(last!=null?'Giá khớp':'Giá giữa')+(f.history?' · các mốc đã ghi':' · lấy mẫu khi đang xem')+'</small><svg viewBox="0 0 690 110"><polyline points="'+line+'" fill="none" stroke="#68e6c0" stroke-width="2"/></svg>':'')+
   (f.mask&1?'<h3>Khớp chủ động tích lũy · BTC</h3>'+row('Mua / Bán',fmt(+frame.buy/1e8,8)+' / '+fmt(+frame.sell/1e8,8))+
    row('Delta',fmt((+frame.buy- +frame.sell)/1e8,8))+row('Giao dịch · bù trễ tách riêng',frame.stats.trades+' · '+frame.stats.repaired):'')+
   (f.mask&4?row('Mất cân bằng 10 mức · khối lượng chờ',bid+ask?fmt(100*(bid-ask)/(bid+ask),2)+'%':'—')+
     benchTable(['Lượng mua','Bid','Ask','Lượng bán'],frame.bids.map((p,i)=>researchRow(fmt(p[1]/1e8,8),feedPrice(p[0]),feedPrice(frame.asks[i]?.[0]),fmt(frame.asks[i]?.[1]/1e8,8)))):'')+
   row('Khoảng thiếu / số lần đặt lại',frame.stats.gap_count+' / '+frame.stats.resets)
}
async function feedPanel(){
 if(state.meta)return
 modal('Binance Spot · BTCUSDT','<div id="feedPanel">Đang kiểm tra trạng thái…</div>')
 const pane=el('feedPanel')
 const current=()=>el('feedPanel')===pane&&el('panel').open&&!state.meta
 let points=[],epoch=-1
 async function refresh(op='feed_read',args={}){
   if(!current())return
   try{
     const f=await call(op,{epoch,...args})
     if(!current())return
     if(epoch!==f.epoch||!f.fresh||!f.data?.frame?.ready)points=[]
     epoch=f.epoch
     if(f.active){
       if(!el('feedStop')){
         pane.innerHTML='<div class="row"><b>Trực tiếp · BTCUSDT</b><i></i><button id="feedStop">Dừng nguồn</button></div><small>Đóng bảng vẫn chạy đến hết phiên. Thoát TRACE để dừng.</small><div id="feedData"></div>'
         bind('feedStop',()=>refresh('feed_stop'))
       }
       el('feedData').innerHTML=feedTable(f,points)
       for(const line of el('feedData').querySelectorAll('[data-until]')){
         window.setTimeout(()=>line.remove(),Math.max(0,+line.dataset.until-Date.now()))
       }
       const run=epoch
       window.setTimeout(()=>{if(current()&&el('feedStop')&&epoch===run)void refresh()},500)
     }else{
       const history=await call('archive_list')
       if(!current())return
       pane.innerHTML=(f.note?'<p>'+safe(f.data?.state||f.note)+' · '+safe(f.note)+'</p>':'')+
        '<p>Chỉ đọc kênh công khai được chọn. TRACE lưu nhật ký kỹ thuật tại máy. Không dùng khóa API hoặc đưa giá vào mẫu nghiên cứu.</p>'+
        '<div class="row" id="feedMask"><label><input type="checkbox" value="1"> Khớp lệnh</label><label><input type="checkbox" value="2"> Bid/Ask</label><label><input type="checkbox" value="4"> Độ sâu</label></div>'+
        '<p>Với kênh khớp, đối chiếu tối đa 500 giao dịch gần nhất mỗi yêu cầu. Với độ sâu, lấy ảnh sổ để đồng bộ.</p>'+
        '<label>Thời lượng <select id="feedSpan"><option value="30">30 giây</option><option value="900">15 phút</option><option value="3600">60 phút · thử ngắt và phục hồi</option></select></label>'+
        '<p><label><input type="checkbox" id="feedRecord"> Lưu bản tin trên máy</label> <select id="feedCap" aria-label="Dung lượng tối đa"><option value="16777216">16 MiB</option><option value="67108864">64 MiB</option><option value="268435456">256 MiB</option></select></p>'+
        '<p id="purposeRow" hidden><label>Mục đích <select id="feedPurpose"><option value="">Chọn trước khi ghi</option><option value="research">Nghiên cứu</option><option value="final">Tập cuối</option><option value="shadow">Chạy song song</option><option value="compare">Đối chiếu đa khung</option></select></label> · Không thể đổi sau khi bắt đầu. Chỉ phiên nghiên cứu cho xem giá và phát lại.</p>'+
        '<p id="planTargetRow" hidden><label>Gắn phiên vào lịch đã khóa <select id="planTarget"><option value="">Chỉ lưu riêng</option>'+
          (history.schedules||[]).map(p=>'<option data-purpose="'+p.purpose+'" data-mask="'+p.mask+'" value="'+safe(p.key)+'">'+benchTime(p.horizon)+' · Kế hoạch '+p.version+' · '+['Khớp','Bid/Ask','Sổ'].filter((_,i)=>p.mask&(1<<i)).join(' + ')+' · '+new Date(p.next).toLocaleString('vi-VN')+'</option>').join('')+'</select></label></p>'+
        '<small>Lưu riêng các kênh đã bật. Dừng khi chạm giới hạn. Có thể ghim để giữ khi dọn SSD.</small>'+
        '<p id="spotAttach" hidden><label><input id="spotUse" type="checkbox"> <span id="spotChosen"></span></label> · Lưu trạng thái mô phỏng riêng. Không lưu bản tin thô nếu chưa chọn lưu.</p>'+
        '<p><label><input id="feedFrameAlert" type="checkbox"> Nhắc đổi khung một lần trong phiên này nếu vượt khung cá nhân</label> · Cần bật nhắc BTCUSDT ở Phân tích → Cảnh báo. Chỉ áp dụng khi xem hoặc nghiên cứu.</p>'+
        '<p><label><input id="feedConsent" type="checkbox"> Tôi đã xác nhận quyền đọc và lưu thử miễn phí, đồng ý kết nối BTCUSDT ngay.</label></p>'+
        '<button id="feedStart" disabled class="primary">Kết nối Binance</button><div id="feedHistory"></div>'
       drawArchive(history.items)
       const mask=()=>Array.from(pane.querySelectorAll('#feedMask input:checked')).reduce((m:number,b:any)=>m+Number(b.value),0) as number
       const allowed=()=>mask()&&el('feedConsent').checked&&(!el('feedRecord').checked||el('feedPurpose').value&&(el('feedPurpose').value!=='compare'||el('planTarget').value))
       let starting=false
       pane.onchange=e=>{
         if(!el('feedStart'))return
         if(el('feedHistory').contains(e.target))return
         if(e.target!==el('feedConsent')&&e.target!==el('spotUse')&&e.target!==el('feedFrameAlert'))el('spotUse').checked=false
         if(e.target!==el('feedConsent'))el('feedConsent').checked=false
         el('purposeRow').hidden=!el('feedRecord').checked
         const target=el('planTarget')
         let count=0
         for(const opt of target.options){
           if(!opt.value)continue
           opt.disabled=opt.hidden=opt.dataset.purpose!==el('feedPurpose').value||+opt.dataset.mask!==mask()
           if(!opt.disabled)count++
         }
         if(target.selectedOptions[0]?.disabled)target.value=''
         el('planTargetRow').hidden=el('purposeRow').hidden||!count
         if(el('planTargetRow').hidden)el('planTarget').value=''
         el('feedStart').disabled=starting||!allowed()
       }
       bind('feedStart',()=>{
         if(starting||!allowed())return
         const use=el('spotUse')
         if(use.checked&&(mask()!==+use.dataset.mask||el('feedRecord').checked&&el('feedPurpose').value!=='research')){
           toast('Chọn đúng kênh và chỉ xem hoặc lưu nghiên cứu để chạy sổ.');return
         }
         starting=true
         el('feedStart').disabled=true
         return refresh('feed_start',{paper_version:use.checked?+use.dataset.version:null,paper_ack:use.checked?'SIMULATE_ONLY':null,frame_alert:el('feedFrameAlert').checked,plan:el('planTarget').value||null,purpose:el('feedRecord').checked?el('feedPurpose').value:'preview',mask:mask(),seconds:+el('feedSpan').value,record:el('feedRecord').checked,limit:+el('feedCap').value,consent:'BTCUSDT_SPOT_PUBLIC'})
       })
       void syncFeedBadge()
     }
   }catch(e){if(current()){pane.innerHTML='<p>'+safe(e)+'</p><button id="feedReload">Xem trạng thái</button>';bind('feedReload',()=>refresh())}}
 }
 await refresh()
}
bind('feedOpen',feedPanel)

const coverageHorizons=[1,3,5,10,15,30,60,180,300,900,1800,3600,14400,43200,86400,259200,604800]
async function drawLiquidity(area,item){
 area.innerHTML='<h3>Khả năng khớp tại giá tốt nhất · '+safe(item.origin)+'</h3>'+
   '<p>Thử từng cơ hội mua ở Ask, bán ở Bid, lấy báo giá cuối mỗi giây đã đóng. Cả hai phía phải đủ lượng. Không dùng mức sâu hơn. Chưa tính trượt giá hay độ trễ thực tế.</p>'+
   '<div class="budgetForm"><label>Giữ trong <select id="liqTime">'+coverageHorizons.map(h=>'<option value="'+h+'">'+benchTime(h)+'</option>').join('')+'</select></label>'+
   labInput('liqSize','Khối lượng BTC')+labInput('liqFee','Phí mỗi chiều (%)')+'</div>'+
   '<details><summary>Đối chiếu với khung chuẩn · cùng khối lượng</summary><div id="liqConditions"></div></details>'+
   '<button disabled id="liqRun">Đo trên phiên nghiên cứu</button><div id="liqResult"></div>'
 const out=el('liqResult'),form=el('liqConditions')
 let profile
 try{
   const data=await call('archive_plan',{mask:item.mask,horizon_s:+el('liqTime').value})
   if(!form.isConnected)return
   profile=data.profile
   form.innerHTML=reactionSummary(profile)+executionForm('liq',profile)
   el('liqRun').disabled=false
 }catch(e){out.textContent=String(e);return}
 let rev=0
 const reset=()=>{rev++;out.replaceChildren();el('liqRun').disabled=false}
 form.oninput=reset
 for(const k of ['liqSize','liqFee','liqTime'])el(k).oninput=reset
 bind('liqRun',async()=>{
   const n=++rev
   el('liqRun').disabled=true
   try{
     const v=await call('archive_liquidity',{...executionArgs('liq',profile),key:item.id,horizon_s:+el('liqTime').value,fee_ppm:labUnits('liqFee',4),quantity:el('liqSize').value.trim().replace(',','.')})
     if(n!==rev||!out.isConnected)return
     const directions=a=>a.some(x=>x)?a.join(' / '):'Thiếu mốc'
     const result=v.comparison
     const bucket=(side,valid,ok)=>side.expired?'Hết hạn':!valid?'—':side.executed+'/'+valid+(ok==null?'':ok?' · Đạt':' · Thiếu')
     out.innerHTML='<p>Biến động thô · tăng / giảm / bằng giá</p>'+
      row('Giá giữa',directions(v.mid))+row('Giá khớp',directions(v.trade))+
      row('Đủ lượng hai chiều',v.executable)+row('Thiếu khi mua',v.short_entry)+row('Đủ khi mua, thiếu khi bán',v.short_exit)+
      row('Ròng ước tính mỗi cơ hội đủ lượng',v.avg_net_e8==null?'Chưa đủ bằng chứng':fmt(Number(v.avg_net_e8)/1e8,8)+' USDT')+
      '<small>Các cơ hội có thể chồng lấn. Không cộng thành lãi lỗ tài khoản hay coi là đã khớp.</small>'+
      '<h3>Đối chiếu '+benchTime(v.horizon_s)+' với chuẩn '+benchTime(result.standard_s)+'</h3>'+
      '<p>Cùng lượng BTC. Mỗi mốc đủ báo giá đều giả định muốn mua. Tỷ lệ thực hiện và tỷ lệ khớp có cùng mẫu số trong bài này. Mốc thoát giữ nguyên. Δ ròng là chênh lệch trung bình trên cơ hội chung.</p>'+
      benchTable(['Trễ','Độ phủ','Đã chọn','Chuẩn','Chung','Δ ròng USDT'],result.cases.map(c=>{
        const a=c.opportunities
        return researchRow(c.delay_s+' giây',a.valid+'/'+c.scheduled,bucket(a.main,a.valid,c.rates.main),bucket(a.standard,a.valid,c.rates.standard),c.count,
          c.delta_net_e8==null?'—':fmt(Number(c.delta_net_e8)/1e8,8))
      }))+'<small>Đối chứng nghiên cứu · không cấp quyền hiển thị dự báo.</small>'
   }catch(e){if(n===rev)out.textContent=String(e)}
   finally{if(n===rev&&out.isConnected)el('liqRun').disabled=false}
 })
}
function drawArchive(items){
 const box=el('feedHistory')
 box.innerHTML='<details id="planBox"><summary>Lập kế hoạch đánh giá · BTCUSDT</summary><div id="planForm"></div></details><details id="compareBox"><summary>Đối chiếu đa khung · BTCUSDT</summary><div id="compareForm"></div></details><details id="spotBox"><summary>Sổ mô phỏng · Phát lại BTCUSDT</summary><div id="spotForm"></div></details><h3>Lịch sử Binance · '+items.length+'</h3>'+items.slice().reverse().map(x=>
   '<div class="row"><small>'+safe(x.origin)+' · '+(feedRoles[x.purpose]||'Cũ · chỉ phát lại')+' · '+fmt(x.bytes/1048576,2)+' MiB · '+['Khớp','Bid/Ask','Sổ'].filter((_,i)=>x.mask&(1<<i)).join(' + ')+'</small><i></i>'+
   (x.purpose==='research'&&(x.mask&2)?'<button id="liq'+x.id+'">Khả năng khớp</button>':'')+
   (x.purpose==='research'?'<button id="ready'+x.id+'">Kiểm tra độ phủ</button>':'')+
   '<button id="see'+x.id+'" '+(x.purpose&&x.purpose!=='research'?'disabled':'')+'>Phát lại</button><button id="pin'+x.id+'">'+(x.pin?'Bỏ ghim':'Ghim')+'</button><button id="del'+x.id+'" '+(x.pin?'disabled':'')+'>Xóa</button></div>').join('')+'<div id="feedPast"></div>'
 const area=el('feedPast')
 drawPlan(items)
 el('spotBox').ontoggle=()=>{if(el('spotBox')?.open)drawSpot(items)}
 el('compareBox').ontoggle=()=>{if(el('compareBox')?.open)drawComparison()}
 for(const x of items){
   const key=x.id
   async function change(op,args){
     const v=await call(op,{key,...args})
     if(box===el('feedHistory'))drawArchive(v.items)
   }
   bind('pin'+key,()=>change('archive_pin',{expected:x.pin}))
   bind('del'+key,()=>{
     area.innerHTML='<p>Xóa phiên Binance '+safe(x.origin)+' và toàn bộ bản tin của phiên này?</p><button id="deleteLog">Xóa phiên</button> <button id="cancelLog">Hủy</button>'
     bind('deleteLog',()=>change('archive_delete',{confirm:true}))
     bind('cancelLog',()=>area.innerHTML='')
   })
   if(x.purpose==='research')bind('liq'+key,()=>drawLiquidity(area,x))
   if(x.purpose==='research')bind('ready'+key,async()=>{
     const note=document.createElement('section')
     area.replaceChildren(note)
     note.textContent='Đang kiểm tra nến đã đóng…'
     try{
       const v=await call('archive_readiness',{key})
       note.innerHTML='<b>'+safe(x.origin)+' · Mốc có dữ liệu liên tục đến đích</b><br>Chỉ tính giây đã đóng có bản tin mới. Các mốc có thể chồng lấn. Dấu — nghĩa là thiếu kênh hoặc dữ liệu không đạt. Chưa chấm sau phí hay huấn luyện.'+
         (v.trade_gap?'<br>Đã loại kênh khớp vì mất bản tin hoặc có dữ liệu bù trễ.':'')+
         benchTable(['Thời hạn','Giá khớp','Giá giữa','Cả hai'],v.horizons.map(h=>researchRow(benchTime(h.seconds),h.pairs??'—',h.mid??'—',h.common??'—')))
     }catch(e){note.textContent='Chưa đủ điều kiện. '+String(e)}
   })
   bind('see'+key,async()=>{
     area.innerHTML='<h3>Đã lưu · '+safe(x.origin)+'</h3><label>Mốc nhận <input id="pastTime" type="range" min="0" value="0"></label><div id="pastSnapshot"></div>'
     const slider=el('pastTime'),view=el('pastSnapshot')
     const seek=async(ms)=>{
        slider.disabled=true
        try{
          const v=await call('archive_replay',{key,ms})
          if(slider!==el('pastTime'))return
          if(ms===4200000){
            slider.max=v.at
            slider.min=v.points[0]?.[0]||0
          }
          slider.value=v.at
          const points=v.points.filter(p=>p[2]&&p[1]!=null).map(p=>p[1]).slice(-180)
          view.innerHTML='<p>Phát lại theo thời điểm nhận · '+v.at+' ms · '+v.records+' bản ghi.'+(v.partial?' Phần cuối chưa hoàn chỉnh đã được cách ly.':'')+'</p>'+
            feedTable({active:false,history:true,fresh:true,mask:x.mask,data:{frame:v.frame,elapsed:Math.floor(v.at/1000),state:'Lịch sử'}},points)+
            (v.bars.length?'<h3>Nến giây đã đóng · theo thời điểm nhận</h3>'+benchTable(['Giây','Mở','Cao','Thấp','Đóng','Mua BTC','Bán BTC'],v.bars.slice(-60).reverse().map(([s,b])=>researchRow(s,...b.slice(0,4).map(feedPrice),fmt(b[4]/1e8,8),fmt(b[5]/1e8,8)))):'')
        }catch(e){view.textContent='Không thể phát lại mốc này. '+String(e)}
        finally{slider.disabled=false}
     }
     slider.onchange=()=>seek(+slider.value)
     await seek(4200000)
   })
 }
}

function studyName(r){
 const name={flat:'Đi ngang',trend:'Theo đà',reverse:'Đảo chiều'}
 return (r.basis==='trade'?'Khớp':'Giữa')+' · '+name[r.rule]+' · '+(r.band==='fixed'?'10 bước giá':'Thích nghi')
}
function studyRate(ppm){return fmt(ppm/10000,4)+'%'}
function studyPair(a){return a.map(studyRate).join(' / ')}
function studySummary(p){
 const g=p.registration
 if(!g)return '<p>Chỉ lập lịch độ phủ. Chưa đăng ký ứng viên.</p>'
 const c=g.costs
 return '<h4>Nhóm từ lượt '+g.run+' · '+g.candidates.length+' cấu hình</h4><p>'+
   g.candidates.map(studyName).join('<br>')+'</p><p>Chuẩn '+benchTime(g.standard_s)+' · Cá nhân '+(g.personal_s?benchTime(g.personal_s):'chưa đặt')+'</p>'+
   (g.sizing?'<p>'+fmt(Number(g.sizing.quantity_e8)/1e8,8)+' BTC · Cắt lỗ '+studyRate(g.sizing.stop_ppm)+' · 1R theo chi phí thường. Lịch cố định mỗi '+g.coverage_span_s+' giây. Hai bên chỉ mua khi cùng quy tắc dự báo tăng.</p>':'')+
   (g.direction_only?'<p>Chỉ chấm hướng. Không tính ròng.</p>':'')+
   (c?'<p>Mua / bán · Phí '+studyPair(c.fees)+' · Trượt thường '+studyPair(c.slippage.normal)+' · Bất lợi '+studyPair(c.slippage.adverse)+
    ' · '+(c.mode==='accepted'?'Đã duyệt ước tính':'Tự nhập')+'. Chênh lệch đã nằm trong Bid/Ask.</p>':'')+
   '<small>Chi phí thường cần ròng dương và vượt mức cải thiện. Khi bất lợi cần bằng chứng ròng dương, báo riêng mức cải thiện.</small>'
}
function studyView(result){
 const w=result.walk,s=w.slippage,proposal=s.proposal
 const intro='<p>Lượt '+result.run+' · Mẫu đầu '+w.folds[0].count+' mốc · Hai cửa sổ kế tiếp '+w.folds[1].count+' và '+w.folds[2].count+' mốc.</p>'
 if(!w.checked)return intro+'<p>Chưa đủ dữ liệu. Cần ít nhất ba phiên, mỗi phần có đủ lịch sử và kết quả liên tục.</p>'
 const rows=w.rules.map(r=>researchRow('<label><input type="checkbox" name="studyId" value="'+r.id+'"> '+studyName(r)+'</label>',
    ...r.hits.map((n,i)=>n+'/'+w.folds[i+1].count)))
 return intro+'<p>Chọn các quy tắc đã kiểm tra. So giá với một giây trước. Biên thích nghi lấy trung bình biến động tuyệt đối của 8 giây trước, làm tròn lên theo bước giá.</p>'+
   benchTable(['Cấu hình','Đúng · lượt 1','Đúng · lượt 2'],rows)+
   (!(w.mask&2)?'<p>Thiếu Bid/Ask. Chỉ chấm hướng.</p>':
   '<h4>Quy mô mô phỏng</h4><div class="budgetForm">'+labInput('studyQty','Khối lượng BTC')+labInput('studyStop','Khoảng cắt lỗ (%)')+'</div><small>1R là lỗ dự kiến theo chi phí thường. Giữ nguyên khi tăng chi phí. Cả hai bên chỉ mua khi dự báo tăng, so ròng theo khung dài hơn.</small><h4>Chi phí · phần trăm mỗi chiều</h4><p>Chênh lệch đã nằm trong Bid/Ask. Để trống thông số thì chỉ chấm hướng.</p>'+
   '<div class="budgetForm">'+labInput('studyBuy','Phí mua (%)')+labInput('studySell','Phí bán (%)')+'</div>'+
   (proposal?'<p>Ước tính từ '+s.moves+' biến động bất lợi trong một giây, tính cả mức 0, trên '+s.sessions+' phiên. Mua / bán theo trung vị '+studyPair(proposal.normal)+', phân vị 95 '+studyPair(proposal.adverse)+'. Đây là biến động cùng phía báo giá, chưa đo được trượt khi khớp.</p>':
    '<p>Chưa có ước tính phù hợp. Cần ít nhất '+s.minimum+' cặp báo giá liên tiếp từ hai phiên.</p>')+
   '<label>Trượt giá <select id="studySlip"><option value="">Chỉ chấm hướng</option>'+
   (proposal?'<option value="accepted">Duyệt hai mức ước tính</option>':'')+'<option value="manual">Tự nhập cả hai mức</option></select></label>'+
   '<div id="studyManual" hidden><div class="budgetForm">'+labInput('normalBuy','Thường · mua (%)')+labInput('normalSell','Thường · bán (%)')+
   labInput('adverseBuy','Bất lợi · mua (%)')+labInput('adverseSell','Bất lợi · bán (%)')+'</div></div>')
}
function studyRequest(result){
 if(!result?.walk.checked)return null
 const ids=Array.from(el('studyResults').querySelectorAll('input[name=studyId]:checked'),(v:any)=>+v.value)
 if(!ids.length)throw Error('Chọn ít nhất một cấu hình đã kiểm tra hoặc chuyển về chỉ lập lịch.')
 const mode=el('studySlip')?.value
 let costs=null
 const fees=['studyBuy','studySell'],manual=['normalBuy','normalSell','adverseBuy','adverseSell']
 if(mode&&[...fees,...(mode==='manual'?manual:[])].every(k=>el(k).value.trim())){
   const read=k=>labUnits(k,4)
   const slippage=mode==='accepted'?result.walk.slippage.proposal:{normal:manual.slice(0,2).map(read),adverse:manual.slice(2).map(read)}
   costs={fees:fees.map(read),mode,slippage}
 }
 const quantity=el('studyQty')?.value.trim().replace(',','.')||null
 const stop_ppm=el('studyStop')?.value.trim()?labUnits('studyStop',4):null
 return {run:result.run,ids,costs,quantity,stop_ppm}
}

function finalResults(p,receipt){
 if(!receipt)return ''
 if(receipt.state!=='complete')return '<p>Đã mở nhưng lượt chấm bị gián đoạn. Không mở lại. Cần tập mới.</p>'
 const r=receipt.result,g=p.registration
 const rows=r.directions.map((v,i)=>researchRow(i+1,studyName(g.candidates.find(c=>c.id===v.id)),v.hits+'/'+v.count,v.up))
 const headings='<h3>Đã mở một lần · '+r.sessions+' phiên</h3><p>Kết quả đã lưu tại máy.</p>'+
    benchTable(['STT','Quy tắc','Đúng / đã chấm','Dự báo tăng'],rows)
 if(r.direction_only)return headings+'<p>Chỉ chấm hướng.</p>'
 const verdict={no_pairs:'Thiếu mốc chung',nonpositive:'Ròng chưa dương',below_margin:'Chưa vượt mức',unconfirmed:'Thiếu bằng chứng',execution:'Thiếu tỷ lệ thực hiện',passed:'Đạt điều kiện của dòng'}
 const amount=n=>n==null?'—':fmt(n,6)
 const side=(s,valid)=>s.executed+'/'+valid+' · '+s.executed+'/'+s.intent+' · '+s.stopped+' · '+(s.short_entry+s.short_exit)+' · '+s.expired
 return headings+'<p>So ròng mỗi '+r.spacing_s+' giây. '+r.blocks+' khối đủ độ dài, còn '+r.tail+' phiên lẻ. Mỗi bên lần lượt ghi thực hiện / hợp lệ, khớp / muốn mua, số lần thoát tại dừng, thiếu lượng và hết hạn.</p>'+
   benchTable(['STT','Trễ','Chi phí','Phủ','Chính','Đối chiếu','Chung','Ròng R','Đối chiếu R','Δ R','Holm ròng','Holm Δ','Kết quả'],
   r.cases.map(c=>researchRow(c.candidate+(c.against==null?'':' · so với quy tắc đang dùng'),c.delay_s+'s',c.stress?'Cao':'Thường',c.opportunities.valid+'/'+c.scheduled,
   side(c.opportunities.main,c.opportunities.valid),side(c.opportunities.standard,c.opportunities.valid),c.count,
   amount(c.main_r),amount(c.standard_r),amount(c.gain_r),stabilityNumber(c.net.holm),stabilityNumber(c.gain.holm),verdict[c.status])))+
   (p.purpose==='shadow'?'<p>So trực tiếp dùng cùng lịch. Đứng ngoài tính 0R, thiếu thanh khoản thì bỏ mốc của cả hai.</p>':r.shadow_candidates.length?'<p>Đủ điều kiện kiểm tra song song trên dữ liệu mới · '+g.candidates.filter(c=>r.shadow_candidates.includes(c.id)).map(studyName).join(', ')+'</p>':'<p>Chưa có ứng viên đủ điều kiện chạy song song.</p>')
}

function parallelView(p,shadow,follow,display){
 let html=''
 const name=id=>studyName(p.registration.candidates.find(c=>c.id===id))
 const reasons={owner_approved:'Chủ dự án duyệt',beat_standard_and_incumbent:'Đã vượt chuẩn và ứng viên cũ',rollback:'Đã quay lại'}
 const decisions={insufficient:'Không có ứng viên đạt',retain:'Giữ ứng viên hiện tại',review:'Chờ duyệt lần đầu',upgrade:'Đã thay sau đối chiếu trực tiếp',stale:'Ứng viên đang dùng đã đổi. Không tự thay.'}
 for(const basis of ['trade','mid']){
   const record=display?.[basis],v=follow?.reviews?.[basis]
   const active=record?.expires_ms>Date.now()?record:null
   if(record&&!active)html+='<p>'+studyName(record.rule)+' · Hết hiệu lực. Cần lượt kiểm chứng mới.</p>' 
   if(!active&&!v)continue
   html+='<h4>'+(basis==='mid'?'Giá giữa':'Giá khớp')+'</h4>'
   if(active)html+='<p>Đang dùng · '+studyName(active.rule)+' · Kế hoạch '+active.version+' · '+reasons[active.reason]+' · Đến '+new Date(active.expires_ms).toLocaleString('vi-VN')+'</p>'
   if(!v)continue
   html+='<p>'+(v.state==='review'&&active?'Đã có lựa chọn hiển thị':decisions[v.state])+'</p>'
   if(v.ranked.length)html+=benchTable(['Xếp hạng','Δ thấp nhất (R)','Thực hiện thấp nhất','Vượt ứng viên cũ'],v.ranked.map(x=>researchRow(name(x.id),fmt(x.gain,6),fmt(x.execution*100,2)+'%',v.incumbent==null||v.incumbent===x.id?'—':x.direct_pass?'Đạt':'Chưa đạt')))
   for(const x of v.excluded)html+='<p>'+name(x.id)+' · '+(x.quarantined?'Cách ly':'Chưa đủ bằng chứng')+' · Cần tập mới.</p>'
   if(v.state==='review'&&!active&&(!record||shadow?.locked_ms>=record.expires_ms&&record.key!==shadow.key)){
     html+=labInput('validMinutes'+basis,'Hiệu lực từ lúc duyệt (phút)')+'<small>Chỉ hiện trạng thái mô phỏng. Nâng cấp tự động giữ cùng thời lượng.</small>'
     for(const id of v.choices)html+='<button data-review="'+basis+'" data-id="'+id+'">Duyệt hiển thị · '+name(id)+'</button>'
   }
   if(active?.key===shadow?.key&&active?.previous?.expires_ms>Date.now())html+='<button data-review="'+basis+'">Quay lại · '+studyName(active.previous.rule)+'</button>'
 }
 return html
}
function parallelForm(){
 return '<h4>Lịch chạy song song</h4><p>Chỉ dùng dữ liệu mới sau khi khóa. Giữ nguyên số phiên, độ phủ, chi phí và ngưỡng. Dự phòng chỉ dùng khi thiếu độ phủ. Lịch không tự kết nối.</p>'+
   '<label>Hạn chính <input id="followDue" type="datetime-local"></label> <label>Dự phòng <input id="followReserve" type="datetime-local"></label> <button id="followLock">Duyệt và khóa lịch song song</button>'
}

function drawPlan(items){
 const form=el('planForm')
 const horizons=coverageHorizons
 const option=(v,label)=>'<option value="'+v+'">'+safe(label)+'</option>'
 form.innerHTML='<p>Ước tính chỉ dùng các phiên nghiên cứu đã chọn. Mở tập cuối hoặc lượt song song cần xác nhận riêng khi đủ độ phủ.</p>'+
   '<div class="row"><label>Kênh <select id="planMask">'+[1,2,3,5,6,7].map(v=>option(v,['Khớp','Bid/Ask','Sổ'].filter((_,i)=>v&(1<<i)).join(' + '))).join('')+'</select></label>'+
   '<label>Thời hạn <select id="planTime">'+horizons.map(v=>option(v,benchTime(v))).join('')+'</select></label></div>'+
   '<div id="planLast"></div><div id="planConditions"></div><div class="row"><label>Từ <select id="planFirst"></select></label><label>Đến <select id="planEnd"></select></label></div>'+
   '<div class="row"><button id="studyWalk">Kiểm tra cuốn chiếu</button><button id="studyClear" hidden>Chỉ lập lịch độ phủ</button></div><div id="studyResults" role="status"></div>'+
   '<div class="budgetForm">'+labInput('planAlpha','Sai số cả nhóm (%)')+labInput('planGain','Cải thiện tối thiểu (R)')+labInput('planConfigs','Số cấu hình dự kiến')+'</div>'+
   '<p><label>Hạn chính <input type="datetime-local" id="planDeadline"></label> <label>Hạn dự phòng, có thể trống <input type="datetime-local" id="planReserve"></label></p><small>Giờ trên máy. Chỉ tính phiên tập cuối gắn trước với lịch này, kết thúc trước hạn. Kiểm tra kỹ thuật khi mở bảng sau hạn. Không tự kết nối nguồn.</small>'+
   '<button id="planEstimate">Ước tính trên máy</button><div id="planView" role="status"></div>'
 const records=items.filter(x=>x.purpose==='research'&&(x.mask&3))
 el('planMask').value=String(records.at(-1)?.mask||1)
 el('planTime').value='300'
 const last=el('planLast'),out=el('planView'),conditions=el('planConditions')
 let profile=null,loading=0,study=null
 let serial=0
 const here=()=>form===el('planForm')
 const scope=()=>({mask:+el('planMask').value,horizon_s:+el('planTime').value})
 const stages={scheduled:'Đợi đến hạn',reserve:'Thiếu độ phủ · dùng lịch dự phòng',covered:'Đủ độ phủ kỹ thuật',insufficient:'Đã đóng · chưa đủ bằng chứng'}
 const summary=p=>'<h3>'+(p.status==='locked'?'Đã khóa · Kế hoạch '+p.version:'Dự kiến')+' · '+benchTime(p.horizon_s)+'</h3>'+
   '<p>'+p.deadlines.map(ms=>new Date(ms).toLocaleString('vi-VN')).join(' · Dự phòng ')+'</p>'+
   studySummary(p)+
   (p.technical?'<p>'+stages[p.technical.state]+(p.technical.sessions!=null?' · '+p.technical.sessions+' phiên, phủ '+fmt((p.technical.coverage_ppm||0)/10000,4)+'%, thiếu chỉ mục '+p.technical.missing:'')+'</p>':'')+
   '<p>Nghiên cứu · '+p.files+' phiên · '+p.joined+' lần nối · '+p.skipped+' phiên loại. Có '+p.usable+' / '+p.possible+' mốc đủ kênh. Giá khớp '+(p.trade??'—')+' · Giá giữa '+(p.mid??'—')+'.</p>'+
   (p.coverage_window_s?'<p>Cửa sổ cần phủ '+p.coverage_window_s+' giây, gồm 8 giây lịch sử trước mốc.</p>':'')+
   (p.min_sessions?'<p>Tối thiểu '+p.min_sessions+' phiên, độ phủ '+fmt(p.coverage_ppm/10000,4)+'% và '+p.min_blocks+' khối có kết quả phân định. Sai số '+fmt(p.alpha_bp/100,2)+'% · '+p.configurations+' cấu hình · Δ phải vượt '+fmt(p.margin_milli_r/1000,3)+' R.</p>'+
    '<small>Ước tính theo độ phủ quan sát, hai phiên trở lên mỗi khối và '+p.comparisons+' phép thử. Đây là mức sàn lý thuyết, chưa bảo đảm đủ sức kiểm định. Khóa kế hoạch không mở tập cuối hay duyệt mô hình.</small>':
    '<p>Chưa đủ bằng chứng. Cần ít nhất hai phiên nghiên cứu và có mốc liên tục đủ thời hạn.</p>')
 const reset=()=>{
   serial++;out.replaceChildren()
   const count=el('studyResults').querySelectorAll('input[name=studyId]:checked').length
   el('planConfigs').readOnly=!!study
   if(study)el('planConfigs').value=String(count)
   el('studyWalk').disabled=!profile||!el('planFirst').value
   el('planEstimate').disabled=el('studyWalk').disabled||!!study&&!count
   if(el('studyManual'))el('studyManual').hidden=el('studySlip').value!=='manual'
 }
 const clearStudy=()=>{
   if(study)el('planConfigs').value=''
   study=null;el('studyResults').replaceChildren();el('studyClear').hidden=true;reset()
 }
 bind('studyClear',clearStudy)
 bind('studyWalk',async()=>{
   clearStudy()
   const n=serial
   el('studyWalk').disabled=el('planEstimate').disabled=true
   el('studyResults').textContent='Đang kiểm tra các phiên nghiên cứu…'
   try{
     const checked=await call('archive_walk',{...scope(),first:el('planFirst').value,last:el('planEnd').value})
     if(!here()||serial!==n)return
     study=checked
     el('studyResults').innerHTML=studyView(study)
     el('studyClear').hidden=false
   }catch(e){if(here()&&serial===n)el('studyResults').textContent=String(e)}
   finally{if(here()&&serial===n)reset()}
 })
 const choose=async(version=null)=>{
   const s=scope(),run=++loading
   profile=null;conditions.replaceChildren();clearStudy()
   const list=records.filter(x=>x.mask===s.mask)
   const options=list.map(x=>option(x.id,x.origin)).join('')||option('','Chưa có phiên')
   el('planFirst').innerHTML=el('planEnd').innerHTML=options
   el('planEnd').value=list.at(-1)?.id||''
   reset()
   last.textContent=''
   el('planEstimate').disabled=true
   try{
     const {plan,profile:p,receipt,latest,shadow,follow,display}=await call('archive_plan',{...s,version:typeof version==='number'?version:null})
     if(!here()||run!==loading)return
     profile=p
     conditions.innerHTML=reactionSummary(p)+executionForm('coverage',p)
     reset()
     if(!plan){last.innerHTML='<p>Chưa khóa kế hoạch cho phạm vi này.</p>';return}
     const current=shadow||plan
     const canOpen=!(shadow?follow:receipt)&&current.registration?.scoring==='spot-v1'&&current.technical?.state==='covered'
     last.innerHTML=(plan.version>1?'<button id="planPrev">Kế hoạch trước</button>':'')+(plan.version<latest?'<button id="planNext">Kế hoạch sau</button>':'')+
       summary(plan)+executionSummary(plan.execution)+finalResults(plan,receipt)+
       (shadow?'<h3>Chạy song song · Dữ liệu mới</h3>'+summary(shadow)+finalResults(shadow,follow):receipt?.result?.shadow_candidates?.length?parallelForm():'')+
       parallelView(plan,shadow,follow,display)+'<p id="followMsg" role="status"></p>'+
       (canOpen?'<p><label><input id="finalConsent" type="checkbox"> Tôi đã kiểm tra kế hoạch '+plan.version+' và đồng ý mở '+(shadow?'lượt song song':'tập cuối')+' này một lần. Nếu bị gián đoạn phải dùng tập mới.</label></p><button disabled id="finalOpen">Mở một lần và chấm tại máy</button><p role="status" id="finalState"></p>':'')
     if(el('planPrev'))bind('planPrev',()=>choose(plan.version-1))
     if(el('planNext'))bind('planNext',()=>choose(plan.version+1))
     const send=async(op,fields,button)=>{
       if(!here()||run!==loading||button.disabled)return
       const msg=el('followMsg')
       button.disabled=true
       try{
         await call(op,{...s,version:plan.version,...fields})
         if(here()&&run===loading)await choose(plan.version)
       }catch(e){msg.textContent=String(e);button.disabled=false}
     }
     if(el('followLock'))bind('followLock',()=>{
       const due=el('followDue').value,spare=el('followReserve').value
       if(!due){el('followMsg').textContent='Cần hạn chính.';return}
       return send('archive_parallel',{ack:'LOCK_SHADOW',preview:plan,deadlines:[due,...(spare?[spare]:[])].map(v=>new Date(v).getTime())},el('followLock'))
     })
     for(const button of last.querySelectorAll('button[data-review]')){
       const {id,review}=button.dataset
       button.onclick=()=>{
         const minutes=id?Number(el('validMinutes'+review).value.trim()):null
         if(id&&(!Number.isSafeInteger(minutes)||minutes<1)){el('followMsg').textContent='Nhập số phút hiệu lực nguyên dương.';return}
         return send('archive_display',{basis:review,expected:display,ack:id?'APPROVE_FIRST':'ROLLBACK_DISPLAY',id:id?+id:null,valid_minutes:minutes},button)
       }
     }
     if(canOpen){
       el('finalConsent').onchange=()=>{el('finalOpen').disabled=!el('finalConsent').checked}
       bind('finalOpen',async()=>{
         if(!here()||run!==loading||!el('finalConsent').checked||el('finalOpen').disabled)return
         el('finalConsent').disabled=el('finalOpen').disabled=true
         const msg=el('finalState')
         msg.textContent='Đang chấm trên máy…'
         try{
           await call('archive_open',{...s,version:plan.version,preview:current,ack:shadow?'OPEN_SHADOW_ONCE':'OPEN_FINAL_ONCE'})
           if(here()&&run===loading)await choose(plan.version)
         }catch(e){msg.textContent=String(e)+' Đóng và mở lại bảng để xem trạng thái.'}
       })
     }
   }catch(e){if(here())last.textContent=String(e)}
 }
 form.oninput=(event)=>{
   if(['planFirst','planEnd','planMask','planTime'].includes(event.target.id)||!study&&el('studyWalk').disabled)clearStudy()
   else reset()
 }
 el('planMask').onchange=el('planTime').onchange=choose
 bind('planEstimate',async()=>{
   reset()
   const n=serial
   const valid=()=>here()&&serial===n
   try{
     const due=el('planDeadline').value,backup=el('planReserve').value
     if(!due)throw Error('Cần nhập hạn chính.')
     const deadlines=[due,...(backup?[backup]:[])].map(v=>new Date(v).getTime())
     const args={...scope(),...executionArgs('coverage',profile),registration:studyRequest(study),deadlines,first:el('planFirst').value,last:el('planEnd').value,alpha_bp:labUnits('planAlpha',2),margin_milli_r:labUnits('planGain',3),configurations:labUnits('planConfigs',0)}
     el('planEstimate').disabled=true
     out.textContent='Đang kiểm tra tính liên tục…'
     const {plan}=await call('archive_estimate',args)
     if(!valid())return
     out.innerHTML=summary(plan)+executionSummary(plan.execution)+(plan.status==='preview'?'<p><button id="planLock">Duyệt và khóa kế hoạch mới</button></p>':'')
     if(el('planLock'))bind('planLock',async()=>{
       if(!valid()||el('planLock').disabled)return
       el('planLock').disabled=true
       try{
         const saved=await call('archive_lock',{...args,preview:plan,ack:'LOCK_COVERAGE'})
         if(valid()){last.innerHTML=summary(saved.plan)+executionSummary(saved.plan.execution)+'<p>Đã khóa. Mở lại bảng Binance, chọn đúng mục đích và các kênh trước khi gắn phiên.</p>';reset()}
       }catch(e){if(valid())out.textContent=String(e)}
     })
   }catch(e){if(valid())out.textContent=String(e)}
   finally{if(valid())el('planEstimate').disabled=false}
 })
 el('planBox').ontoggle=()=>{if(here()&&el('planBox').open)void choose()}
}

function frameAlert(f,now=Date.now()){
 if(!f.frame_alert?.enabled||!f.active||!f.fresh||!f.data?.frame?.ready||!['preview','research'].includes(f.purpose)||!f.frames?.personal_s)return ''
 const bases=['mid','trade']
 const eligible=b=>f.frames[b]?.beats_personal===true&&f.frames[b].leader>300&&f.frames[b].leader!==f.frames.personal_s
 if(!bases.some(eligible))return ''
 if(!bases.every(b=>!f.frames[b]||f.frames[b].frames.every(h=>f.visible?.some(v=>v.basis===b&&v.horizon_s===h&&v.issued_ms<=now&&now<Math.min(v.issued_ms+1000,v.expires_ms)))))return ''
 const note=b=>eligible(b)?benchTime(f.frames[b].leader):'chưa xác nhận đổi'
 return 'So với '+benchTime(f.frames.personal_s)+' · Giá giữa '+note('mid')+' · Giá khớp '+note('trade')+' · '+
   (bases.every(eligible)&&f.frames.common?'Khung chung '+benchTime(f.frames.common):'Chưa có khung chung')+' · Giữ nguyên khung đang xem.'
}
function frameNotice(frames){
 const byBasis=b=>{
   const f=frames[b]
   if(!f)return 'Chưa đối chiếu'
   return f.leader?benchTime(f.leader)+(!frames.personal_s?' · chưa đặt khung cá nhân':f.leader===frames.personal_s?' · trùng khung cá nhân':f.beats_personal?' · vượt khung cá nhân':' · chưa vượt khung cá nhân'):'Chưa phân định · '+f.frames.map(h=>benchTime(h)).join(', ')
 }
 return '<section><h3>Đối chiếu trên mốc chung</h3>'+row('Giá giữa',byBasis('mid'))+row('Giá khớp',byBasis('trade'))+
   '<p>'+(frames.common?'Khung chung · '+benchTime(frames.common):'Chưa có khung chung')+' · Giữ nguyên khung đang xem.</p></section>'
}
function comparisonEvidence(p,result){
 const pct=(n,d)=>d?fmt(100*n/d,2)+'%':'—'
 const amount=n=>n==null?'—':fmt(n,4)
 const states={passed:'Đạt',execution:'Thiếu tỷ lệ thực hiện',no_pairs:'Thiếu mốc',nonpositive:'Ròng không dương',below_margin:'Chưa vượt ngưỡng',unconfirmed:'Chưa đủ bằng chứng'}
 return '<details><summary>Chi tiết mốc chung · '+result.sessions+' phiên</summary><p>Đứng ngoài tính 0R. Thiếu thanh khoản ở một khung thì bỏ mốc ròng cho cả nhóm cùng cơ sở giá. Tỷ lệ thực hiện vẫn tính riêng. Dấu * chỉ độ trễ bắt buộc.</p>'+
   p.members.map((m,i)=>{
     const rows=result.cases.filter(v=>v.id===i)
     return '<details><summary>'+(m.basis==='mid'?'Giá giữa':'Giá khớp')+' · '+benchTime(m.horizon_s)+'</summary>'+
       benchTable(['So với','Trễ','Phí','Mốc ròng','Thực hiện','Khớp / muốn mua','Ròng R','Chênh R','Kết quả'],rows.map(v=>{
         const a=v.opportunities.main
         return researchRow(v.against==null?'Cá nhân · '+benchTime(p.registration.personal_s)+' · cùng điểm vào':benchTime(p.members[v.against].horizon_s),v.delay_s+'s'+(p.execution.required.includes(v.delay_s)?'*':''),v.stress?'Bất lợi':'Thường',v.count+'/'+v.opportunities.valid,pct(a.executed,v.opportunities.valid),pct(a.executed,a.intent),amount(v.main_r),amount(v.gain_r),states[v.status])
       }))+'</details>'
   }).join('')+'</details>'
}
function compareSummary(p){
 const g=p.registration
 return '<h3>'+(p.status==='locked'?'Đã khóa':'Xem trước')+' · Lượt '+p.version+'</h3>'+
   p.members.map(m=>row(benchTime(m.horizon_s)+' · '+studyName(m.rule),'Duyệt lần '+m.version+' · hết hạn '+new Date(m.expires_ms).toLocaleString('vi-VN'))).join('')+
   '<p>Chuẩn '+benchTime(g.standard_s)+' · cá nhân '+benchTime(g.personal_s)+' · cách mốc '+benchTime(g.coverage_span_s)+' · '+p.min_sessions+' phiên trở lên · độ phủ tối thiểu '+fmt(p.coverage_ppm/10000,4)+'%</p>'+
   '<p>'+g.sizing.quantity_e8/1e8+' BTC · dừng '+fmt(g.sizing.stop_ppm/10000,4)+'% · phí vào/ra '+g.costs.fees.join('/')+' ppm · trượt thường '+g.costs.slippage.normal.join('/')+' ppm · bất lợi '+g.costs.slippage.adverse.join('/')+' ppm</p>'+
   '<p>'+p.comparisons+' phép thử · hiệu chỉnh Holm · sai số '+p.alpha_bp/100+'% · cải thiện trên '+p.margin_milli_r/1000+'R</p>'+
   executionSummary(p.execution)+'<p>Hạn chính và dự phòng (nếu có) · '+p.deadlines.map(t=>new Date(t).toLocaleString('vi-VN')).join(' · ')+'</p>'
}
function drawComparison(){
 const form=el('compareForm')
 form.innerHTML='<p>Chọn các khung đã duyệt cùng chuẩn, rủi ro, chi phí và độ trễ. Lượt này chỉ dùng phiên mới gắn đúng lịch. Giữ nguyên khung đang xem.</p>'+
   '<label>Kênh <select id="compareMask">'+[2,3,6,7].map(m=>'<option value="'+m+'">'+['Khớp','Bid/Ask','Sổ'].filter((_,i)=>m&(1<<i)).join(' + ')+'</option>').join('')+'</select></label><div id="compareData"></div>'
 const area=el('compareData')
 let serial=0
 async function loadGroup(version?:number){
   const turn=++serial,mask=+el('compareMask').value
   const here=()=>turn===serial&&form===el('compareForm')
   area.textContent='Đang đọc lịch tại máy…'
   try{
     const {plan:p,options,current,receipt,prefs,latest,personal_current}=await call('archive_compare',{mask,action:'read',version:typeof version==='number'?version:null})
     if(!here())return
     const t=p?.technical
     const pending=current&&!receipt&&t?.state!=='insufficient'
     const labels={scheduled:'Chờ hạn chính',reserve:'Thiếu độ phủ, chờ hạn dự phòng',insufficient:'Chưa đủ bằng chứng',covered:'Đủ độ phủ kỹ thuật'}
     area.innerHTML=p?compareSummary(p)+'<p>'+labels[t.state]+(t.sessions!=null?' · '+t.sessions+' phiên · '+fmt(t.coverage_ppm/10000,4)+'%':'')+'</p>'+
       (!current?'<p>Quy tắc đã thay đổi hoặc hết hạn. Kết quả cũ hết hiệu lực.</p>':'')+
       '<button id="compareRefresh">Kiểm tra lại lịch</button>':''
     const historical=p&&p.version!==latest
     area.insertAdjacentHTML('afterbegin','<p><label>Khung cá nhân BTCUSDT <select id="personalFrame"><option value="">Chưa đặt</option>'+coverageHorizons.map(h=>'<option value="'+h+'" '+(prefs.personal_s===h?'selected':'')+'>'+benchTime(h)+'</option>').join('')+'</select></label> <button id="personalSave">Đặt làm khung của tôi</button></p>'+
       '<small>Đổi khung sẽ ngừng nhắc cho đến khi có lượt mới được kiểm chứng. TRACE giữ nguyên kết quả cũ.</small><p role="status" id="personalMsg"></p>'+
       (latest>1?'<p><button id="comparePrev" '+(p.version===1?'disabled':'')+'>Lượt trước</button> <button id="compareNext" '+(!historical?'disabled':'')+'>Lượt sau</button> <button id="compareLatest">Mới nhất</button></p>':'')+
       (p&&(!personal_current||historical)?'<p>Chỉ tra cứu · Kết quả theo khung đã khóa, không dùng để nhắc đổi khung.</p>':''))
     if(latest>1){
       bind('comparePrev',()=>loadGroup(p.version-1))
       bind('compareNext',()=>loadGroup(p.version+1))
       bind('compareLatest',()=>loadGroup())
     }
     bind('personalSave',async()=>{
       const seconds=+el('personalFrame').value||null
       if(seconds===prefs.personal_s){el('personalMsg').textContent='Khung cá nhân không đổi.';return}
       try{
         await call('archive_compare',{mask,action:'personal',expected:prefs,seconds,ack:'SET_PERSONAL'})
         if(here())await loadGroup()
       }catch(e){if(here())el('personalMsg').textContent=String(e)}
     })
     if(p)bind('compareRefresh',()=>loadGroup(p.version))
     if(receipt?.state==='complete')area.insertAdjacentHTML('beforeend',frameNotice(receipt.frames)+comparisonEvidence(p,receipt.result))
     if(receipt?.state==='consumed')area.insertAdjacentHTML('beforeend','<p>Lượt mở bị gián đoạn. Cần khóa lượt mới.</p>')
     if(historical)return
     if(pending&&t.state==='covered'){
       area.insertAdjacentHTML('beforeend','<p><label><input type="checkbox" id="compareConsent"> Tôi đồng ý mở đúng lượt đa khung này một lần. Nếu gián đoạn cần dùng tập mới.</label></p><button disabled id="compareOpen">Mở và chấm tại máy</button><p role="status" id="compareMsg"></p>')
       const button=el('compareOpen'),consent=el('compareConsent')
       consent.onchange=()=>button.disabled=!consent.checked
       bind('compareOpen',async()=>{
         if(!here()||!consent.checked||button.disabled)return
         button.disabled=consent.disabled=true
         el('compareMsg').textContent='Đang chấm lượt '+p.version+'…'
         try{
           await call('archive_compare',{mask,action:'open',preview:p,ack:'OPEN_COMPARE_ONCE'})
           if(here())await loadGroup()
         }catch(e){if(here())el('compareMsg').textContent=String(e)+' · Kiểm tra lại lịch.'}
       })
     }
     if(pending&&personal_current)return
     if(pending)area.insertAdjacentHTML('beforeend','<p>Khóa lượt mới sẽ kết thúc lịch cũ. Lượt cũ chưa mở sẽ chỉ còn thông tin lịch để tra cứu.</p>')
     const hs=Array.from(new Set<number>(options.map(m=>m.horizon_s)))
     if(hs.length<2){area.insertAdjacentHTML('beforeend','<p>Cần ít nhất hai khung đã duyệt còn hiệu lực cùng kênh.</p>');return}
     area.insertAdjacentHTML('beforeend','<fieldset id="comparePick"><legend>Chọn nhóm mới</legend>'+
       hs.map(h=>'<p><label><input type="checkbox" name="h" value="'+h+'"> '+benchTime(h)+' · '+options.filter(m=>m.horizon_s===h).map(m=>studyName(m.rule)).join(', ')+'</label></p>').join('')+
       '<label><input type="checkbox" name="b" value="mid"> Giá giữa</label> <label><input type="checkbox" name="b" value="trade"> Giá khớp</label>'+
       '<p><label>Hạn chính <input type="datetime-local" id="compareEnd"></label> <label>Dự phòng tùy chọn <input type="datetime-local" id="compareExtra"></label></p></fieldset>'+
       '<button id="comparePreview">Kiểm tra nhóm</button><div id="compareView" role="status"></div>')
     const view=el('compareView'),pick=el('comparePick')
     let rev=0
     pick.oninput=()=>{rev++;view.textContent=''}
     bind('comparePreview',async()=>{
       const n=++rev
       const selected=name=>Array.from(pick.querySelectorAll('input[name='+name+']:checked'),(v:any)=>v.value)
       const request={mask,horizons:selected('h').map(Number),bases:selected('b'),deadlines:['compareEnd','compareExtra'].map(k=>el(k).value).filter(Boolean).map(t=>new Date(t).getTime())}
       view.textContent=''
       if(!el('compareEnd').value){view.textContent='Nhập hạn chính.';return}
       try{
         const {plan}=await call('archive_compare',{...request,action:'preview'})
         if(!here()||n!==rev)return
         view.innerHTML=compareSummary(plan)+'<button id="compareLock">Duyệt và khóa danh sách cùng lịch</button>'
         bind('compareLock',async()=>{
           if(!here()||n!==rev)return
           pick.disabled=true
           el('compareLock').disabled=true
           try{
             await call('archive_compare',{...request,action:'lock',preview:plan,ack:'LOCK_COMPARE'})
             if(here())view.textContent='Đã khóa. Mở lại bảng Binance để gắn phiên mới vào lịch đối chiếu đa khung.'
           }catch(e){if(here()){pick.disabled=false;view.textContent=String(e)}}
         })
       }catch(e){if(here()&&n===rev)view.textContent=String(e)}
     })
   }catch(e){if(here())area.textContent=String(e)}
 }
 el('compareMask').onchange=()=>loadGroup()
 void loadGroup()
}

function signalTable(s){
 if(!s?.rows?.length||Date.now()>=s.stamp+1000)return ''
 return '<section data-until="'+(s.stamp+1000)+'"><h3>Sổ tín hiệu · '+(s.primary?'Trễ chính '+s.primary+' giây':'Chỉ diễn tập')+'</h3>'+
   '<p>'+(s.change?'Cùng xác nhận khung mới':s.split?'Khác khung · xét khung cá nhân':'Xét khung cá nhân')+' · '+s.gap+' giây thiếu. Chỉ đếm tín hiệu, chưa tính khớp.</p>'+
   benchTable(['Sổ','Khung','Trễ','Đủ điều kiện','Đứng ngoài','Thiếu xác nhận','Bất đồng','Hết hạn'],s.rows.map(x=>researchRow(researchNames[x.book],benchTime(x.horizon_s),x.delay_s+'s'+(x.primary?' *':''),x.buy,x.outside,x.missing,x.disagree,x.expired)))+'</section>'
}
const spotName=role=>role==='reduced'?'Đối chứng giảm lượng':researchNames[role]
const spotAmount=x=>fmt(Number(x)/1e8,8)
function spotReport(run){
 const books=run.report.books
 const stamp=t=>new Date(t).toLocaleString('vi-VN')+'.'+String(t%1000).padStart(3,'0')
 return '<h3>Nhóm '+run.version+' · '+(run.seals?run.seals.length+' phiên':'Sổ nguồn mới')+' · '+run.report.gaps+' khoảng trống</h3>'+
   '<p>'+(run.seals?'Diễn tập trên lịch sử nghiên cứu':'Mô phỏng độc lập · '+(run.updated?new Date(run.updated).toLocaleString('vi-VN'):'Chưa ghi nhận giây đóng'))+' · '+labMoney(run.group.capital)+' USDT mỗi sổ · '+safe(run.group.zone)+' · bước '+safe(run.group.step)+' BTC. Số dư đã thực hiện chưa gồm vị thế mở. Dấu * chỉ sổ chính.</p>'+
   benchTable(['Sổ','Trễ','Trạng thái','Mua','Thiếu xác nhận','Vượt hạn mức','Giảm lượng','Thiếu Ask','Đúng hạn','Thoát trễ','Lỗ liên tiếp / chưa thắng','Số dư USDT'],books.map(b=>{
     const c=b.counts
     return researchRow(spotName(b.role)+(b.primary?' *':''),b.delay+'s',b.blocked?'Cô lập · thiếu dữ liệu':c.cancelled_expiry||c.exit_only||c.rule_expired?(b.open?'Hết hiệu lực · chỉ thoát':'Hết hiệu lực · hủy chờ '+(c.cancelled_expiry||0)):b.open?.due?'Chờ đủ Bid':b.open?'Đang giữ':b.pending?'Chờ vào':b.risk_locked?'Khóa rủi ro':'Trống',c.bought||0,c.missing||0,c.risk||0,c.reduced||0,c.short_entry||0,c.on_time||0,c.delayed||0,b.streak+' / '+b.unwon+(b.warning?' · cảnh báo':''),spotAmount(b.balance_e8))
   }))+'<p>Lần thoát trễ chỉ tính vào số dư mô phỏng, loại khỏi so đúng hạn. Nhánh giảm lượng dùng giới hạn vốn và bước riêng, không dùng để xác nhận lợi thế.</p>'+
   books.filter(b=>b.fills.length||b.open).map(b=>'<details><summary>'+spotName(b.role)+' · '+b.delay+' giây · '+b.fills.length+' vị thế đã đóng</summary>'+
    (b.open?'<p>'+spotAmount(b.open.qty_e8)+' BTC · hạn '+stamp(b.open.end)+(b.open.due?' · chờ từ '+stamp(b.open.due[0]):'')+'</p>':'')+
    benchTable(['Vào','BTC','Giá vào','Lý do','Thoát','Chờ (ms)','Giá thoát','Ròng USDT'],b.fills.map(x=>researchRow(stamp(x.entered),spotAmount(x.qty_e8),spotAmount(x.entry_e8),x.stop?'Dừng':'Đến hạn',stamp(x.exit),x.wait_ms,spotAmount(x.price_e8),spotAmount(x.net_e8))))+'</details>').join('')
}
function drawSpot(items){
 const form=el('spotForm')
 form.innerHTML='<p>Chỉ đọc phiên nghiên cứu đã lưu. Không mở tập cuối hoặc kết nối sàn. Để nối phiên cần giữ nguyên các tệp gốc.</p>'+
   '<label>Kênh <select id="spotMask">'+[2,3,6,7].map(m=>'<option value="'+m+'">'+['Khớp','Bid/Ask','Sổ'].filter((_,i)=>m&(1<<i)).join(' + ')+'</option>').join('')+'</select></label><div id="spotBody"></div>'
 const area=el('spotBody')
 let token=0
 async function draw(version=null){
   const t=++token,mask=+el('spotMask').value
   const here=()=>form===el('spotForm')&&token===t
   area.textContent='Đọc sổ trên máy…'
   try{
     const {run,latest,available,plan,zones,sizing}=await call('archive_paper',{action:'read',mask,version})
     if(!here())return
     const records=items.filter(x=>x.purpose==='research'&&x.mask===mask)
     const select=(key,list)=>'<select id="'+key+'">'+list.map(x=>'<option value="'+x.id+'">'+safe(x.origin)+'</option>').join('')+'</select>'
     const later=run?records.filter(x=>x.id>run.last):[]
     area.innerHTML='<p id="spotMsg" role="status"></p>'+
       (latest>1?'<button id="spotPrev" '+(run.version===1?'disabled':'')+'>Nhóm trước</button><button id="spotNext" '+(run.version===latest?'disabled':'')+'>Nhóm sau</button>':'')+
       (run?'<button id="spotChoose">Chọn cấu hình nhóm '+run.version+' cho phiên mới</button><div id="spotLive"></div><details><summary>Kết quả phát lại</summary>'+spotReport(run)+'</details>':'')+
       (later.length?'<p>Nối đến hết '+select('spotEnd',later)+' <button id="spotExtend">Kiểm tra và nối sổ</button></p>':'')+
       (!available?'<p>Cần kết quả đối chiếu đa khung còn hiệu lực để tạo nhóm mới.</p>':!records.length?'<p>Chưa có phiên nghiên cứu cùng kênh.</p>':
        '<h3>Tạo nhóm diễn tập · '+spotAmount(sizing.quantity_e8)+' BTC · dừng '+fmt(sizing.stop_ppm/10000,4)+'%</h3>'+
        '<p>Phí và trượt giá theo lượt đối chiếu đã khóa. Nếu đổi lượng để vừa hạn mức, chỉ sổ đối chứng được thử.</p>'+
        '<p>Từ '+select('spotFirst',records)+' đến '+select('spotLast',records)+'</p>'+
        '<div class="labCols">'+labInput('spotCapital','Vốn mỗi sổ')+'<label>Đồng tiền<select id="spotCurrency"><option value="">Chọn</option><option>USDT</option></select></label>'+labInput('spotStep','Bước BTC')+'</div>'+
        '<div class="labCols">'+Object.entries(labLimits).map(([k,title])=>'<label>'+title+'<input inputmode="decimal" id="spot'+k+'"><select id="spotMode'+k+'"><option value="amount">USDT</option><option value="pct">%</option></select></label>').join('')+'</div>'+
        '<div class="labCols"><label>Múi giờ '+zoneOptions('spotZone','UTC',zones)+'</label>'+labInput('spotLoss','Cảnh báo chuỗi lỗ (tùy chọn)')+labInput('spotDraw','Trần sụt giảm % (tùy chọn)')+'</div><button id="spotStart">Khóa cấu hình và phát lại</button>')
     if(run){
       bind('spotChoose',()=>{
         const use=el('spotUse')
         use.checked=false
         use.dataset.version=String(run.version)
         use.dataset.mask=String(mask)
         for(const input of Array.from(document.querySelectorAll<HTMLInputElement>('#feedMask input')))input.checked=!!(mask&+input.value)
         el('feedMask').dispatchEvent(new Event('change',{bubbles:true}))
         set('spotChosen','Chạy sổ ảo nhóm '+run.version+' · '+labMoney(run.group.capital)+' USDT · '+(run.seals.length)+' phiên nguồn cấu hình')
         el('spotAttach').hidden=false
         el('spotAttach').scrollIntoView({block:'center'})
       })
       const info=await call('archive_live',{action:'read',mask,version:run.version})
       if(!here())return
       if(info.run)drawLiveBook(info.run,mask,records,()=>draw(run.version))
     }
     if(latest>1){bind('spotPrev',()=>draw(run.version-1));bind('spotNext',()=>draw(run.version+1))}
     async function submit(extend){
       const btn=el(extend?'spotExtend':'spotStart')
       btn.disabled=true
       try{
         const args:any={mask,latest,ack:'REPLAY_ONLY',action:extend?'extend':'start'}
         if(extend)Object.assign(args,{version:run.version,length:run.seals.length,last:el('spotEnd').value})
         else{
           const group:any={capital:labUnits('spotCapital'),currency:el('spotCurrency').value,zone:el('spotZone').value,step:el('spotStep').value.trim().replace(',','.')}
           for(const k in labLimits){
             const mode=el('spotMode'+k).value
             group[k]={mode,value:labUnits('spot'+k,mode==='pct'?2:4)}
           }
           if(el('spotLoss').value.trim())group.loss_streak=labUnits('spotLoss',0)
           if(el('spotDraw').value.trim())group.drawdown_bps=labUnits('spotDraw',2)
           Object.assign(args,{plan,group,first:el('spotFirst').value,last:el('spotLast').value})
         }
         const saved=await call('archive_paper',args)
         if(here())await draw(saved.run.version)
       }catch(e){if(here()){btn.disabled=false;el('spotMsg').textContent=String(e)}}
     }
     if(later.length)bind('spotExtend',()=>submit(true))
     if(available&&records.length)bind('spotStart',()=>submit(false))
   }catch(e){if(here())area.textContent=String(e)}
 }
 el('spotMask').onchange=()=>draw()
 void draw()
}

function recoveryTable(review){
 return benchTable(['Sổ','Trễ','Trước','Sau','Chênh USDT','Vị thế sau đối chiếu'],review.before.books.flatMap((b,i)=>{
   const a=review.after.books[i]
   return b.blocked?[researchRow(spotName(b.role),b.delay+'s',spotAmount(b.balance_e8),spotAmount(a.balance_e8),spotAmount(Number(a.balance_e8)-Number(b.balance_e8)),a.open?'Đang giữ':'Trống')]:[]
 }))
}
function drawLiveBook(run,mask,records,refresh){
 const box=el('spotLive')
 const options=records.map(x=>'<option value="'+x.id+'">'+safe(x.origin)+'</option>').join('')
 box.innerHTML=spotReport(run)+(run.history||[]).map(h=>'<details><summary>Đã duyệt · '+new Date(h.approved_ms).toLocaleString('vi-VN')+'</summary>'+recoveryTable(h.review)+'</details>').join('')+
   (run.anchor?'<h3>Kiểm tra khoảng trống</h3><p>Cần chuỗi nghiên cứu cùng nguồn và kênh từ '+new Date(run.anchor).toISOString()+' tới '+new Date(run.proof).toISOString()+'. Chỉ các sổ bị cô lập được xét.</p>'+
      (records.length?'<label>Từ <select id="recoverFirst">'+options+'</select></label> <label>Đến <select id="recoverLast">'+options+'</select></label><button id="recoverCheck">Phát lại riêng</button><div id="recoverDiff" role="status"></div>':'<p>Chưa có dữ liệu đối chiếu. Giữ khóa.</p>'):'')
 if(!run.anchor||!records.length)return
 const view=el('recoverDiff')
 let serial=0
 for(const k of ['recoverFirst','recoverLast'])el(k).onchange=()=>{serial++;view.textContent=''}
 bind('recoverCheck',async()=>{
   const n=++serial
   view.textContent='Đang đối chiếu…'
   const args={mask,version:run.version,first:el('recoverFirst').value,last:el('recoverLast').value}
   try{
     const {preview}=await call('archive_live',{...args,action:'preview'})
     if(n!==serial||box!==el('spotLive'))return
     view.innerHTML=recoveryTable(preview)+'<button id="recoverApprove">Duyệt chênh lệch và mở khóa '+preview.changed+' sổ</button>'
     bind('recoverApprove',async()=>{
       if(n!==serial)return
       el('recoverApprove').disabled=true
       try{
         await call('archive_live',{...args,action:'approve',ack:'APPROVE_RECOVERY',preview})
         if(box===el('spotLive'))await refresh()
       }catch(e){view.textContent=String(e)}
     })
   }catch(e){if(n===serial)view.textContent=String(e)}
 })
}
