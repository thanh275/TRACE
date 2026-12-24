// Display native study evidence. A provider can propose weights, never order instructions.
namespace ReviewAI {
 export const modes={off:'Tại máy · không gọi LLM',local:'Ollama · Qwen 27B MLX',cloud:'DeepSeek API · Flash',hybrid:'Hybrid · Ollama + DeepSeek',
   openai:'OpenAI API · GPT-5 mini',anthropic:'Claude API · Haiku 4.5',
   codex:'ChatGPT Login · Codex trên Mac',chatgpt:'ChatGPT Login · thủ công',claude:'Claude Code Login · thủ công',antigravity:'Antigravity Login · thủ công'}
 export const single=()=>Object.entries(modes).filter(([k])=>k!=='hybrid')
 const manual=(mode:string)=>['chatgpt','claude','antigravity'].includes(mode)
 function modelHelp(mode:string){
   if(mode==='codex')return 'Dùng Codex CLI đã đăng nhập ChatGPT trên Mac. Khi anh bấm gửi, TRACE chuyển một gói thống kê tổng hợp. Tính vào hạn mức Codex của anh, tách khỏi ngân sách API. Không tự gọi nền.'
   if(manual(mode))return 'Đăng nhập trong ứng dụng của nhà cung cấp. Sao chép gói thử và dán kết quả JSON trở lại TRACE. Không nhập mật khẩu hay token vào TRACE. Phí bên ngoài do anh tự quản lý.'
   if(mode==='off')return 'Lõi tại máy vẫn phân tích. Không gọi mô hình ngôn ngữ.'
   const local='Qwen 27B MLX trên Mac. Mặc định chỉ chạy khi bấm yêu cầu. Không tự tải model.'
   if(mode==='local')return local
   return (mode==='hybrid'?local+' Chỉ gửi thêm trọng số cho DeepSeek khi bấm yêu cầu. ':'')+'Cần đặt ngân sách ngày và tháng. Chỉ gửi khi anh xác nhận từng lần. Khóa API chỉ dùng một lần.'
 }
 const names=['Xu hướng','Động lượng','Vị trí trong biên','Dòng khớp chủ động']
 const num=(n:number)=>Number.isFinite(n)?n.toLocaleString('vi-VN',{maximumFractionDigits:8}):'—'
 const date=(n:number)=>n?new Date(n*1000).toLocaleString('vi-VN'):'Chưa có nến'
 const weights=(w:number[])=>w?.map((x,i)=>x?names[i]+' × '+x:'').filter(Boolean).join(' · ')||'Chưa chọn công thức'
 function factors(data:any){
   const w=data.provider?.engine===data.mode?data.provider.weights:null
   if(!w)return ''
   const older=[...(data.state.forecasts||[])].reverse().find(f=>f.engine===data.mode&&f.at<data.provider.at)
   return '<section class="wsFactors"><small>ĐỀ XUẤT GẦN NHẤT · '+safe(modes[data.mode])+' · '+date(data.provider.at)+'</small>'+
     '<div class="wsLevels">'+names.map((name,i)=>{
       const n=w[i],previous=older?.weights[i]
       return row(name,(previous!=null&&previous!==n?'× '+previous+' → ':'')+(n===0?'Tắt':'× '+n))
     }).join('')+'</div><p>Trọng số âm đảo hướng chỉ báo. Lõi chấm công thức trên các nến tiếp theo trước khi chọn dùng. Các lớp anh vẽ trên biểu đồ vẫn giữ nguyên.</p></section>'
 }
 const side=(s:number)=>s===1?'Mua thử':s===-1?'Bán khống thử':'Đứng ngoài'
 const event=(e:any)=>'<div class="row"><span>'+date(e.at)+' · '+(e.frame?Sim.label(e.frame):'Chính')+'</span><i></i>'+
    (e.exit?'Đóng cặp so sánh · '+num(e.exit.fixed)+' / '+num(e.exit.managed):side(e.decision.side)+' · '+weights(e.decision.weights))+'</div>'
 export async function show(t:Sim.Tab,save:(mode:string,autoLocal:boolean)=>Promise<void>,read?:any){
   const host=el('studyAI')
   const data=read||await call('study_read',{key:t.key})
   if(host!==el('studyAI'))return
   AdaptiveDesk.mount(t,data,()=>show(t,save))
   const s=data.state,d=s.decision,book=s.pair,trade=book.last_trade
   const captured=!t.reviewFrom&&s.last&&t.online&&s.last<=Date.now()/1000&&Date.now()/1000-s.last<125&&(!d.side||d.valid_until>Date.now()/1000)
   const active=s.frame<60?'Cần dữ liệu dưới một phút.':d.status==='gap'?'Đứt chuỗi nến. Đang tích lũy lại lịch sử.':
     d.status==='warmup'||!d.samples?'Chưa có công thức đủ mẫu và điểm dương.':
     d.side?'Phương pháp có điểm theo dõi cao nhất đang nghiêng về một hướng.':'Chưa phù hợp với sản phẩm hoặc mức RR đã đặt.'
   const stamp=data.stamp
   const entry=book.position
   const source=data.provider
   host.innerHTML='<div class="row"><small>HOẠT ĐỘNG AI · '+(captured?(t.venue==='Exness'?'NẾN EXNESS · BID':'NẾN BINANCE'):'NGHIÊN CỨU LỊCH SỬ')+'</small><i></i><button id="advisorMode">'+safe(modes[data.mode])+' ▾</button></div>'+
    factors(data)+'<h2>'+side(d.side)+' · '+Sim.label(t.frame)+'</h2><p>'+active+'</p>'+
    (data.packet.technical?'<details><summary>Chỉ báo trên 20 nến đã đóng · '+Sim.label(t.frame)+'</summary>'+
      row('RSI Cutler 14',data.packet.technical.cutlerRSI14x10/10)+row('Giá so với SMA 20',data.packet.technical.closeVsSMA20Bp+' bp')+
      row('Biên độ thực trung bình 14',data.packet.technical.meanTrueRange14Bp+' bp')+row('Độ lệch chuẩn hóa 20',data.packet.technical.closeZ20x100/100)+
      '<p>100 bp = 1%. RSI Cutler dùng trung bình đơn giản, có thể khác RSI Wilder trên biểu đồ. Gói AI chỉ dùng khung của sổ.</p></details>':'')+
    '<div class="wsLevels">'+row('Nến đã nghiên cứu',s.count)+row('Công thức đang thử',s.candidates.length)+row('Lần đổi công thức',s.changes)+row('Khoảng thiếu',s.gaps)+'</div>'+
    '<p>'+weights(d.weights)+' · '+num(d.samples||0)+' lần đối chiếu · '+date(d.time||s.last)+'</p>'+
    (d.side?'<div class="wsLevels">'+row('Giá tham chiếu',num(d.price))+row('Cắt lỗ',num(d.stop))+row('Chốt lời',num(d.target))+row('RR','1 : '+num(d.rr))+row('Lượng tham chiếu',num(d.qty))+row('Đến hết mốc',date(d.valid_until))+'</div>':'')+
    '<p>Kết quả thử nghiệm. Chưa kiểm định lợi thế. Điểm đo diễn biến nến sau, không phải xác suất thắng.</p>'+
    (t.paper?'<h3>Hai sổ cùng điểm vào · '+safe(t.currency)+'</h3><div class="wsLevels">'+row('Giữ SL / TP',num(book.fixed))+row('Quản lý chủ động',num(book.managed))+row('Chênh lệch',num(book.managed-book.fixed))+row('Cặp lệnh đã đóng',book.settled)+row('Sụt giảm tối đa · cố định',num(book.drawdowns[0]))+row('Sụt giảm tối đa · chủ động',num(book.drawdowns[1]))+'</div>'+
      '<p>'+MarketForm.costLabel(t)+'.'+' Dùng vốn đối chứng riêng. Giả định khớp ở giá mở nến kế tiếp, chưa tính độ sâu hoặc phí tài trợ. Chỉ cộng khi cả hai cùng đóng.</p>'+
      (book.blocked?'<p class="wsError">Cô lập vị thế · '+safe(book.hold_reason||'Thiếu nến hoặc chưa rõ thứ tự chạm SL và TP')+'</p>':entry?'<p>Đang theo dõi từ '+date(entry.issued)+' · Vào '+num(entry.entry)+' · SL gốc '+num(entry.initial)+' · SL chủ động '+num(entry.managed.stop)+' · TP '+num(entry.target)+(t.short?' · Funding / swap '+num(entry.fixed.carry??0)+' / '+num(entry.managed.carry??0)+(entry.fixed.warned||entry.managed.warned?' · Cảnh báo ký quỹ':''):'')+'</p>':book.pending?'<p>Đang chờ giá mở nến tiếp theo.</p>':'')+
      (trade?'<p>Lần gần nhất · '+safe(trade.trade.fixed.reason)+' / '+safe(trade.trade.managed.reason)+' · '+date(trade.at)+'</p>':''):'<p>Sổ giả lập của cặp đang tắt. TRACE vẫn nghiên cứu chỉ báo.</p>')+
    '<details><summary>AI theo từng khung · '+(data.frames||[]).length+' sổ nghiên cứu</summary><p>Mỗi khung thử riêng. Chưa đủ căn cứ xếp hạng lợi thế. Sụt giảm tính theo số tiền sau khi đóng cả hai vị thế.</p>'+
    (data.frames||[]).map(x=>'<details><summary>'+Sim.label(x.frame)+(x.frame===t.frame?' · Chính':'')+' · '+(x.blocked?'Đang cô lập':x.decision.samples?side(x.decision.side):'Đang nghiên cứu')+' · '+x.count+' nến</summary><p>'+date(x.decision.time)+' · '+weights(x.decision.weights)+'</p>'+
     (x.decision.side?'<p>Giá '+num(x.decision.price)+' · SL '+num(x.decision.stop)+' · TP '+num(x.decision.target)+' · lượng '+num(x.decision.qty)+' · hiệu lực đến '+date(x.decision.valid_until)+'</p>':'')+
     (t.paper?'<p>Đã đóng '+x.closed+' cặp · cố định '+num(x.fixed)+' · chủ động '+num(x.managed)+' '+safe(t.currency)+'</p>':'')+'</details>').join('')+'</details>'+
    '<details><summary>Nhật ký, chỉ báo và bằng chứng</summary><p>Trí nhớ riêng · '+safe(data.scope)+' · '+(data.seq||0)+' lượt ghi. Kho của tài khoản gồm '+data.library.length+' công thức bổ sung. Mỗi cặp tự chấm trên nến mới.</p>'+
    '<div class="wsRecords">'+s.candidates.map(c=>row(weights(c.weights),num(c.hits)+' / '+num(c.evaluated)+' lần dương')).join('')+'</div>'+
    '<h3>Mốc gần nhất</h3><div class="wsRecords">'+[...(data.events||[])].reverse().map(event).join('')+'</div>'+
    (data.seq?'<label>Lượt ghi <input type="number" id="studyPage" min="1" max="'+data.seq+'" value="'+data.seq+'"></label> <button id="studyLoad">Xem</button><div class="wsRecords" id="studyLog"></div>':'')+
    '<p>Thứ tự đặc trưng · xu hướng, động lượng, vị trí giá, dòng mua bán. Chuẩn hóa theo 1.000. Mỗi cặp số dưới đây đếm dự báo đúng và sai hướng ở tối đa 64 nến gần đây, trước phí. Bỏ qua giá đi ngang và tín hiệu bằng 0.</p>'+
    data.packet.recent_hits_misses.map(([hit,miss],i)=>row(names[i],hit+' đúng · '+miss+' sai')).join('')+'<code>'+safe(JSON.stringify(data.packet))+'</code></details>'+
    (source?'<p>Đề xuất thử · '+safe(source.model)+' · '+num(source.ms)+' ms · '+weights(source.weights)+' · '+date(source.at)+'</p>':'')+
    (Object.keys(s.trials||{}).length?'<h3>Đối chiếu theo chế độ</h3>'+Object.keys(s.trials).map(k=>{
       const a=s.trials[k]
       return '<p>'+safe(modes[k])+' · '+num(a.attempts)+' lượt · '+(manual(k)?'nhập thủ công':k==='codex'?num(Math.round(a.total_ms/a.attempts))+' ms · hạn mức ChatGPT':num(Math.round(a.total_ms/a.attempts))+' ms bình quân · '+(a.nano_usd/1e9).toFixed(9)+' USD API ước tính')+' · đúng hướng '+a.correct+'/'+a.tested+' · bỏ qua '+a.skipped+(a.pending?' · đang chờ nến':'')+'</p>'
    }).join('')+'<p>Chỉ chấm dự báo đầu tiên cho nến trọn vẹn kế tiếp theo mỗi chế độ. Liệt kê các đề xuất đã lưu. Thời điểm thử có thể khác nhau. Chưa dùng để chọn model thắng.</p>':'')+
    Object.entries(s.matched||{}).map(([key,n])=>{
       const [a,b]=key.split('/')
       return '<p>'+safe(modes[a])+' và '+safe(modes[b])+' · '+n[0]+' mốc trùng · đúng lần lượt '+n[1]+' và '+n[2]+' · khác kết quả '+n[3]+' lần</p>'
    }).join('')+
    '<div class="row modelActions"><button id="benchModel">Thử Ollama bằng dữ liệu giả</button>'+(!t.reviewFrom&&data.mode!=='off'?'<button class="primary" id="runModel">'+(data.mode==='codex'?'Gửi thống kê tới ChatGPT một lần':manual(data.mode)?'Trao đổi thủ công':'Đề xuất công thức mới')+'</button>':'')+
    '<button id="modelExport">Xuất kết quả thử AI</button></div><p role="status" id="advisorResult"></p>'
   bind('modelExport',async()=>{
      const status=el('advisorResult')
      const info=await call('study_read',{key:t.key})
      if(info.scope!==data.scope){status.textContent='Cấu hình đã đổi. Mở lại cặp.';return}
      const a=info.state
      const body=JSON.stringify({format:'TRACE-review-v1',pair:t.symbol,venue:t.venue,product:t.product,source:t.next?(t.venue==='Exness'?'Exness Demo Bid M1':'Binance M1'):'CSV',
        account:t.account||1,...MarketForm.evidence(t),selectedModel:info.mode,frame:t.frame,frames:info.frames,slipBp:t.slipBp??null,scope:info.scope,end:a.last,providers:modes,summary:a.trials,matched:a.matched,
        adaptiveResearch:info.adaptive,latest128:a.forecasts,pairedSimulation:{closed:a.pair.settled,fixed:a.pair.fixed,managed:a.pair.managed,feeBp:t.feeBp??null},
        note:'Thử nghiệm. So hướng trên nến trọn vẹn kế tiếp. Hai sổ dùng chiến lược của lõi, không gán lợi nhuận cho model. Không gồm khóa hay bản tin thô.'},null,2)
      try{const res=await call('save',{ext:'json',body});status.textContent='Đã lưu '+res.path}catch(e){status.textContent=String(e)}
   })
   bind('advisorMode',()=>{
     modal('Trợ lý · '+t.symbol,'<p>Lõi tại máy luôn theo dõi nến và so sánh công thức. Chọn thêm mô hình để đề xuất trọng số. Đổi chế độ chỉ áp dụng cho tab này. Để so sánh độc lập, tạo tab mới với tài khoản khác.</p>'+
     '<select aria-label="Chế độ trợ lý" id="aiMode">'+single().map(([k,label])=>'<option value="'+k+'" '+(data.mode===k?'selected':'')+'>'+safe(label)+'</option>').join('')+'</select>'+
     '<label id="localSetting"><input type="checkbox" id="autoLocal" '+(data.autoLocal?'checked':'')+'> Tự hỏi Ollama khi nến chính đóng và cặp đang đồng bộ</label>'+
     '<p id="modeInfo">'+modelHelp(data.mode)+'</p><details><summary>Gói tổng hợp mẫu</summary><code>'+safe(JSON.stringify(data.packet))+'</code></details><p><button class="primary" id="applyMode">Lưu chế độ</button></p>')
     el('aiMode').onchange=()=>{
       const v=el('aiMode').value
       set('modeInfo',modelHelp(v));el('localSetting').hidden=!['local','hybrid'].includes(v)
     }
     el('aiMode').onchange()
     bind('applyMode',()=>save(el('aiMode').value,el('autoLocal').checked))
   })
   if(el('studyLoad'))bind('studyLoad',async()=>{
     const node=el('studyLog'),index=+el('studyPage').value
     const page=await call('study_page',{key:t.key,index,scope:data.scope})
     if(node===el('studyLog'))node.innerHTML='<p>'+date(page.to)+' · '+page.events.length+' mốc. Hiện 100 mốc cuối.</p>'+page.events.slice(-100).reverse().map(event).join('')
   })
   bindBenchmark()
   if(el('runModel'))bind('runModel',async()=>{
     const status=el('advisorResult')
     if(!data.packet.ready){status.textContent='Cần 20 nến liên tiếp đã đóng trên khung chính.';return}
     if(manual(data.mode)){
       const prompt='Using only this JSON data, propose one indicator for paper research. No tools or trading. Features x1000: trend, momentum, range location, buyer imbalance. recent_hits_misses counts prior correct and wrong directions per feature. Choose four integer weights from -4 to 4 with at least one nonzero. Return only JSON with key "weights" and that array. Data '+JSON.stringify(data.packet)
       modal(modes[data.mode],'<p>'+modelHelp(data.mode)+'</p><label>1. Gửi nội dung sau trong ứng dụng đã đăng nhập<textarea rows="6" id="externalPrompt" readonly></textarea></label><button id="externalCopy">Sao chép gói</button>'+
         '<p>2. Dán kết quả khi mốc nến vẫn còn hiệu lực. Chỉ nhận JSON chứa bốn trọng số.</p><textarea id="externalOutput" rows="3" maxlength="256" autocomplete="off" spellcheck="false"></textarea><p id="externalError" role="status"></p><button id="externalApply" class="primary">Kiểm tra và lưu thử</button>')
       el('externalPrompt').value=prompt
       bind('externalCopy',async()=>{
         el('externalPrompt').select()
         try{await navigator.clipboard.writeText(prompt);set('externalError','Đã sao chép.')}catch{set('externalError','Nhấn ⌘C để sao chép phần đang chọn.')}
       })
       bind('externalApply',async()=>{
         let x
         try{x=JSON.parse(el('externalOutput').value)}catch{}
         if(!x||Object.keys(x).length!==1||!Array.isArray(x.weights)||x.weights.length!==4||!x.weights.every(v=>Number.isInteger(v)&&Math.abs(v)<=4)||!x.weights.some(Boolean)){
            set('externalError','Cần đối tượng JSON chỉ chứa weights gồm bốn số nguyên từ −4 đến 4, ít nhất một số khác 0.');return
         }
         try{
           await call('study_manual',{key:t.key,mode:data.mode,packet:data.packet,stamp,weights:x.weights})
           el('panel').close()
           if(el('studyAI')===host)await show(t,save)
         }catch(e){set('externalError',String(e))}
       })
       return
     }
     status.textContent='Đang kiểm tra quyền và gói dữ liệu…'
     try{
       const r=await call('advisor_call',{key:t.key,stamp,consent:data.mode==='codex'?'CHATGPT_ONCE':undefined})
       if(el('studyAI')!==host)return
       await show(t,save)
       if(el('studyAI')!==host)return
       el('advisorResult').textContent='Đã lưu giả thuyết để chấm trên nến mới · '+r.model+' · '+num(r.ms)+' ms · '+weights(r.weights)
     }catch(e){status.textContent=String(e)}
   })
 }
 export function bindBenchmark(id='benchModel',out='advisorResult'){
   const button=el(id),status=el(out)
   bind(id,async()=>{
     button.disabled=true
     status.style.whiteSpace='pre-line'
     status.textContent='Đang thử Qwen 27B trên Mac với ba chuỗi nến giả…'
     try{
       const r=await call('advisor_bench')
       const lines=r.rows.map((m,i)=>['Tăng','Giảm','Dao động'][i]+' · '+(m.status?(m.status==='length'?'Quá dài':'Công thức không hợp lệ sau hai lượt'):num(m.ms)+' ms (nạp '+num(m.load_ms)+' ms) · '+m.tokens+' token · '+weights(m.weights)+(m.loaded_bytes?' · '+(m.loaded_bytes/1e9).toFixed(2)+' GB':'')+(m.attempts>1?' · đã thử lại':'')))
       status.textContent=['qwen3.8:27b-mlx · '+r.rows.filter(m=>!m.status).length+'/3 công thức được lõi tiếp nhận',...lines,'Bộ nhớ theo Ollama. Chưa đánh giá hiệu quả giao dịch.'].join('\n')
     }catch(e){status.textContent=String(e)}
     finally{button.disabled=false}
   })
 }
}
