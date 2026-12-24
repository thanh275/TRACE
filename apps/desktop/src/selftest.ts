// Only the native host may enable these tests, in a separate scratch directory.
const checkQA=(ok,msg)=>{if(!ok)throw Error(msg)}
const waitQA=(ms)=>new Promise(r=>setTimeout(r,ms))
const logQA=(value,done=false)=>call('result',{value,done})
async function pollQA(fn,timeout=10000){
    const start=performance.now()
    while(performance.now()-start<timeout){
        const v=await fn()
        if(v)return v
        await waitQA(75)
    }
    throw Error('Quá thời gian chờ '+fn.toString().slice(0,70))
}
async function traceConflict(){
    try{
        await sync()
        await labelLab(5,'prob')
        const cards=el('probBody').querySelectorAll('.pairNotice.conflict').length
        const alerts=el('probBody').querySelectorAll('[role="alert"]').length
        await call('test_ready',{sample:{cards,alerts,issue:el('anchor').value}})
    }catch(e){await call('test_ready',{sample:{error:String(e)}})}
}
async function traceBench(engine:string){
    try {
        await sync()
        el('engine').value=engine
        changeEngine()
        fit()
        const frame=()=>new Promise<void>((resolve,reject)=>{
            const id=setTimeout(()=>reject(Error('WKWebView không vẽ khung hình')),5000)
            requestAnimationFrame(()=>{clearTimeout(id);resolve()})
        })
        await frame()
        const expected=bars()
        checkQA(expected.length===300,'Thiếu nến')
        const ms=[],cpu=[]
        for(let j=0;j<16;j++){
            const t=performance.now()
            if(j%4===0){
                // Same logical range for both renderers.
                if(chart)chart.timeScale().setVisibleLogicalRange({from:120,to:270})
                else {step=(geom.W-20)/150;offset=29*step;paint()}
            }else if(j%4===1){
                if(chart)chart.setCrosshairPosition(expected[200].c,200,candles)
                else {hover={x:geom.X(200),y:geom.Y(expected[200].c)};paint()}
            }else if(j%4===2){
                prefs.studies[0].n=j%8===2?15:20
                refreshStudies()
            }else{
                chart?.clearCrosshairPosition()
                fit()
            }
            cpu.push(+(performance.now()-t).toFixed(2))
            await frame()
            ms.push(+(performance.now()-t).toFixed(2))
        }
        let maxError=0
        if(chart){
            const data=candles.data()
            checkQA(data.length===expected.length,'Số nến LWC')
            expected.forEach((b,i)=>{
                const d=data[i]
                checkQA(d.time===b.time,'Sai mốc')
                maxError=Math.max(maxError,Math.abs(b.c-d.close),Math.abs(b.h-d.high),Math.abs(b.l-d.low),Math.abs(b.o-d.open))
            })
        }else{
            expected.forEach((b,i)=>{
                checkQA(geom.I(geom.X(i))===i,'Sai trục thời gian')
                for(const price of [b.o,b.h,b.l,b.c])maxError=Math.max(maxError,Math.abs(geom.P(geom.Y(price))-price))
            })
        }
        checkQA(maxError<1e-8,'Lệch trục hoặc giá')
        await call('test_ready',{sample:{engine,ms,cpu,maxError,size:[el('chart').clientWidth,el('chart').clientHeight],count:expected.length}})
    }catch(e){await call('test_ready',{sample:{error:String(e)}})}
}
async function selftest(){
    if((window as any).__resumeTest){
        checkQA(state.meta?.id==='Q'&&state.frame.at===1000&&!playing,'Mở lại sai phiên')
        await logQA({reopened:true,core:(await call('test_check')).core})
        await sync('home')
        await openTape('T')
        checkQA(state.frame.volume.delta===.016,'T')
        await report()
        const raw=el('content').querySelectorAll('input')[2]
        raw.click()
        checkQA(el('preview').textContent.includes('Nến và ID'),'Thiếu trường báo cáo')
        await el('json').onclick()
        await el('html').onclick()
        el('panel').close()
        await sync('home')
        await logQA({ok:true},true)
        return
    }
    const sample=async (windows)=>{
        for(const engine of ['canvas','lwc']){
            await call('test_sample',{engine})
            const result=await pollQA(async()=>{
                const r=await call('test_check')
                return Object.keys(r.samples).length===windows?r:null
            })
            await logQA({windows,engine,...result})
            for(const s of Object.values(result.samples) as any[])checkQA(s.engine===engine,s.error||'Bộ vẽ khác')
        }
    }
    checkQA(!state.meta,'Phải bắt đầu trống')
    await Workspace.show(true)
    el('wsDownloadsOpen').click()
    checkQA(!!el('wsBoth')&&!el('wsCheckFutures'),'Không được thử Futures khi chưa bật')
    el('panel').close()
    el('wsQuick').click()
    checkQA(!!el('probeBTC')&&!el('probeUM'),'Không được dùng tab Spot để thử Futures')
    el('panel').close()
    el('wsFutures').click()
    checkQA(el('ws-product').value==='futures'&&!el('ws-leverage').disabled,'Mở nhanh Futures')
    el('ws-symbol').value='BTCUSDT'
    el('ws-symbol').onchange()
    checkQA(el('ws-fee').value==='0.05'&&el('ws-sell').value==='0.05','Phí taker USDⓈ-M')
    el('panel').close()
    el('wsAdd').click()
    checkQA(!el('new')&&el('ws-symbol').tagName==='SELECT','Một cửa sổ và danh mục')
    el('ws-symbol').value='BTCUSDT'
    el('ws-symbol').onchange()
    checkQA(el('ws-leverage').disabled&&el('ws-fee').value==='0.1','Phí Spot và khóa đòn bẩy')
    checkQA(el('ws-apiSlot').value==='0'&&!!el('ws-addAPI'),'Hồ sơ Binance công khai')
    el('ws-fee').value='0.7'
    el('ws-apiSlot').value='2'
    el('ws-apiSlot').onchange()
    checkQA(el('ws-fee').value===''&&el('ws-symbol').value==='BTCUSDT','Đổi API xóa phí')
    el('ws-unit').value='VND'
    el('ws-unit').oninput()
    checkQA(!el('ws-exchange').hidden && el('ws-rate').required,'Cần tỷ giá VND')
    el('ws-unit').value='USDT'
    el('ws-unit').oninput()
    el('ws-capital').value='10000'
    el('ws-risk').value='1'
    el('ws-rr').value='2'
    el('ws-paper').checked=true
    await el('wsForm').onsubmit({preventDefault(){}})
    checkQA(!!el('wsEdit'),'Chưa lưu tab')
    await el('wsOnline').onclick()
    checkQA(!!el('wsConsent'),'Thiếu xác nhận lưu dữ liệu')
    el('panel').close()
    const demo=(await call('space_read')).space
    checkQA(demo.active==='spot-BTCUSDT'&&demo.tabs[0].key===demo.active,'Cặp đang xem phải khớp khóa sổ')
    checkQA(demo.tabs[0].apiSlot===2,'Gắn đúng hồ sơ API')
    const now=Date.now(),testTab={...demo.tabs[0],product:'futures',online:true}
    const previewValue=await new Promise<number>((resolve,reject)=>{
      const w=new Worker('indicatorWorker.js')
      const timeout=setTimeout(()=>{w.terminate();reject(Error('Hết hạn chỉ báo trực tiếp'))},3000)
      w.onerror=()=>{clearTimeout(timeout);w.terminate();reject(Error('Không khởi động được luồng chỉ báo'))}
      w.onmessage=({data})=>{clearTimeout(timeout);w.terminate();resolve(data.values[0])}
      w.postMessage({history:[{time:60,c:1},{time:120,c:2}],layers:[{k:'SMA',n:3}]})
      w.postMessage({time:180,c:6})
    })
    checkQA(previewValue===3,'Sai phép tính chỉ báo trên nến đang chạy')
    const pulseSample={symbol:'BTCUSDT',product:'futures',received:now,
      'ticker/24hr':{closeTime:now,lowPrice:'90',highPrice:'120',lastPrice:'101',priceChangePercent:'1',volume:10,quoteVolume:1000,count:10},
      premiumIndex:{time:now,indexPrice:'100',markPrice:'101',lastFundingRate:'0.0001',nextFundingTime:now+600000},
      openInterest:{time:now,openInterest:'329'},depth:{bids:[[100,2]],asks:[[101,1]]},
      trades:[{price:101,qty:3,isBuyerMaker:false,time:now}]}
    Pulse.snapshot(testTab,[[60,1,2,1,2,10,6]],pulseSample,'Mẫu nội bộ')
    checkQA(el('pulseDesk').querySelectorAll('.plSide').length===2&&el('pulseDesk').textContent.includes('329')&&el('pulseDesk').textContent.includes('Mua 101')&&el('pulseStrip').textContent.includes('Số khớp'),'Dữ liệu Futures')
    Pulse.snapshot({...testTab,product:'spot'},[],pulseSample,'Mẫu nội bộ')
    checkQA(!el('pulseDesk').querySelector('.plSide')&&!el('pulseDesk').textContent.includes('329'),'Không trộn Spot và Futures')
    const values=Array.from({length:1800},(_,i)=>[1700000100+i*60,100+i,102+i,99+i,101+i])
    await call('space',{action:'import',revision:demo.revision,key:demo.active,bars:values})
    await Workspace.show(true)
    checkQA(el('wsChart').querySelector('canvas')&&el('wsBooks').textContent.includes('M15'),'Thiếu biểu đồ M15')
    el('cd-frame').value='60'
    await el('cd-frame').onchange()
    el('cd-range').value='1'
    await el('cd-range').onchange()
    checkQA(el('cd-status').textContent.includes('M1 ·')&&el('cd-status').textContent.includes('1.440'),'Khoảng 1 ngày · '+el('cd-status').textContent)
    el('cd-lab').click()
    checkQA(!!el('cd-add'),'Đối chiếu cuốn chiếu')
    el('panel').close()
    await waitQA(100)
    el('ink-trend').click()
    const host=el('wsChart'),rect=host.getBoundingClientRect()
    const mark=(type,x,y)=>host.dispatchEvent(new PointerEvent(type,{pointerId:1,clientX:rect.left+x,clientY:rect.top+y,bubbles:true,cancelable:true}))
    mark('pointerdown',60,120);mark('pointermove',150,80);mark('pointerup',150,80)
    checkQA(!el('ink-delete').disabled,'Nét vẽ mới')
    el('ink-undo').click()
    checkQA(!el('ink-redo').disabled,'Hoàn tác')
    el('ink-redo').click()
    el('cd-frame').value='900'
    await el('cd-frame').onchange()
    checkQA(el('ink-help').textContent.includes('1 hình')&&(await call('space_read')).space.tabs[0].frame===900,'Giữ nét và khung sổ')
    el('ink-undo').click()
    el('cd-zone').value='UTC'
    await el('cd-zone').onchange()
    el('cd-dates').click()
    el('cd-a').value=el('cd-b').value='2023-11-15'
    await el('cd-form').onsubmit({preventDefault(){}})
    checkQA(el('cd-status').textContent.includes('96 nến M15'),'Ngày UTC tùy chọn · '+el('cd-status').textContent)
    el('cd-zone').value='local'
    await el('cd-zone').onchange()
    await el('cd-now').onclick()
    const stats={observed:1,abstained:0,right:1,predicted:1,baseline:0,flat:0,breaks:0}
    const adaptiveHTML=AdaptiveDesk.render(demo.tabs[0],{ready:true,frame:900,from:1,through:901,cutoff:901,bars:1,changes:1,gaps:0,incomplete:0,
      selection:{method:'sma8'},plan:null,history:stats,forward:stats,book:{blocked:false,settled:0,fixed:0,managed:0,drawdowns:[0,0]},
      scores:[],pages:1,log:[{kind:'break',at:1,method:'sma8'}]})
    checkQA(adaptiveHTML.includes('SMA 8')&&adaptiveHTML.includes('Dự báo khi đang chạy')&&adaptiveHTML.includes('Bỏ mốc')&&adaptiveHTML.includes('adLog'),'Tách lịch sử và dự báo mới')
    checkQA(el('wsOutlook').textContent.includes('Kịch bản mua')&&el('wsImport').disabled===false,'Đối chiếu đa khung')
    checkQA(el('studyAI').textContent.includes('Hai sổ cùng điểm vào')&&!!el('benchModel'),'Hai sổ 198C')
    for(const [name,n] of [['EMA',10],['RSI',14]]){
      el('wsStudy').value=name
      el('wsStudy').onchange()
      el('wsPeriod').value=n
      await el('wsLayerAdd').onclick()
    }
    checkQA(el('wsLayers').querySelectorAll('button').length===2,'Hai chỉ báo')
    await el('advisorMode').onclick()
    const ports=Array.from(el('aiMode').options,(o:HTMLOptionElement)=>o.value).sort().join(',')
    checkQA(el('aiMode').value==='off'&&ports==='anthropic,antigravity,chatgpt,claude,cloud,codex,local,off,openai','Cổng AI · '+ports+' · '+el('aiMode').value)
    el('aiMode').value='codex'
    el('aiMode').onchange()
    checkQA(el('modeInfo').textContent.includes('hạn mức Codex')&&el('localSetting').hidden,'ChatGPT theo từng lần')
    el('aiMode').value='chatgpt'
    await el('applyMode').onclick()
    el('wsChat').click()
    checkQA(!!el('tcInput'),'Thiếu chat riêng')
    el('tcInput').value='Giải thích mốc hiện tại'
    await el('tcSend').onclick()
    checkQA(el('tcInput').value.includes('BTCUSDT'),'Chat đọc sai mã')
    el('tcClose').click()
    await el('runModel').onclick()
    checkQA(el('externalPrompt').value.includes('recent_hits_misses'),'Thiếu gói đối chiếu')
    el('externalOutput').value='{"weights":[0,0,0,0]}'
    await el('externalApply').onclick()
    checkQA(!!el('externalError').textContent,'Công thức 0 phải bị chặn')
    el('externalOutput').value='{"weights":[1,1,2,0]}'
    await el('externalApply').onclick()
    checkQA(el('studyAI').textContent.includes('nhập thủ công')&&!!el('modelExport'),'Thiếu kết quả thủ công')
    const choiceInput=el('wsManual').querySelector('input')
    checkQA(!!choiceInput,'Thiếu lựa chọn cá nhân')
    choiceInput.checked=true
    await el('wsManual').onchange({target:choiceInput})
    await Workspace.show(true)
    checkQA(el('wsManual').querySelector('input').checked,'Sổ cá nhân không được lưu')
    await el('studyLoad').onclick()
    checkQA(el('studyLog').textContent.includes('mốc'),'Nhật ký 199C')
    await el('monitor').onclick()
    checkQA(el('wsOverview').textContent.includes('CSV ngoại tuyến'),'Giám sát nhầm nguồn')
    el('panel').close()
    await el('report').onclick()
    checkQA(!!el('jrSave'),'Xuất nhầm báo cáo')
    el('panel').close()
    await el('wsInbox').onclick()
    checkQA(el('jrSeen').disabled&&!el('jrList').querySelector('.jrCard'),'Không nhắc dữ liệu nhập')
    el('panel').close()
    await el('wsRehearse').onclick()
    await el('rhGo').onclick()
    checkQA(el('rhResults').querySelectorAll('.jrCard').length===2&&!el('rhSave').disabled,'Diễn tập M15, H1 '+el('rhResults').textContent.slice(0,120))
    await el('rhSave').onclick()
    checkQA(el('rhStatus').textContent.includes('Đã lưu'),'Xuất diễn tập')
    el('rhDays').value='1'
    el('rhDays').onchange()
    checkQA(el('rhSave').disabled&&!el('rhResults').textContent,'Không xuất kết quả cũ')
    el('panel').close()
    await el('wsJournal').onclick()
    checkQA(el('jrFrame').value==='900'&&el('jrRows').querySelector('.jrPair'),'Nhật ký hai sổ M15')
    await el('jrAnalyze').onclick()
    checkQA(el('jrPerformance').querySelector('canvas')&&el('jrPerformance').querySelector('.pfTable'),'Đồ thị kết quả hai nhánh '+el('jrPerformance').textContent.slice(0,140))
    const card=el('jrRows').querySelector('.jrCard')
    card.open=true
    await card.querySelector('.jrReplay').onclick()
    checkQA(card.querySelector('.jrPlot canvas')&&card.querySelector('[data-info]').textContent.includes(' · O '),'Xem lại M1 '+card.textContent.slice(-130))
    card.querySelector('[data-home]').click()
    const slider=card.querySelector('input[type=range]')
    const index=+slider.value
    card.querySelector('[data-step]').click()
    checkQA(+slider.value===Math.min(index+1,+slider.max),'Tiến từng phút')
    await el('jrSave').onclick()
    checkQA(el('jrStatus').textContent.includes('Đã lưu'),'Xuất nhật ký')
    el('jrOrigin').value='current'
    await el('jrOrigin').onchange()
    checkQA(!el('jrPerformance').textContent,'Không giữ đường lũy kế cũ')
    await el('jrAnalyze').onclick()
    checkQA(!el('jrRows').querySelector('.jrCard')&&el('jrPerformance').textContent.includes('Chưa có cặp'),'Lẫn lịch sử và nến mới')
    el('jrOrigin').value='csv'
    el('jrKind').value='signal'
    el('jrFrame').value='60'
    await el('jrFrame').onchange()
    checkQA(!el('jrOld').disabled&&el('jrRows').childElementCount===80,'Phân trang gợi ý')
    await el('jrOld').onclick()
    checkQA(!el('jrNew').disabled&&el('jrRows').textContent.includes('CSV'),'Trang tiếp theo')
    await el('jrRR').onclick()
    await el('rrRun').onclick()
    checkQA(el('jrRows').querySelector('.rrBoard')&&el('jrRows').querySelectorAll('.jrCard').length===80&&!el('jrSave').disabled,'Đối chứng RR theo trang '+el('jrStatus').textContent)
    await el('jrSave').onclick()
    checkQA(el('jrStatus').textContent.includes('Đã lưu đối chứng'),'Xuất trang đối chứng RR')
    el('rrLevels').value='1 1'
    await el('rrRun').onclick()
    checkQA(el('jrSave').disabled&&!el('jrRows').querySelector('.rrBoard'),'RR trùng không giữ kết quả cũ')
    el('panel').close()
    await el('wsCopy').onclick()
    checkQA(el('ws-account').value==='2'&&el('ws-advisor').value==='off','Phải dùng tài khoản mới và tự chọn AI')
    el('ws-account').value='1'
    await el('wsForm').onsubmit({preventDefault(){}})
    checkQA(el('wsError').textContent.includes('đã có tab'),'Chặn trùng tài khoản')
    el('ws-account').value='2'
    el('ws-advisor').value='claude'
    await el('wsForm').onsubmit({preventDefault(){}})
    checkQA(el('wsCount').textContent.includes('1800')&&el('wsLayers').querySelectorAll('button').length===0,'Nến chung và chỉ báo riêng')
    await el('wsCompare').onclick()
    checkQA(el('mcStats')?.querySelectorAll('.wsCompare').length===2&&el('mcBooks').querySelectorAll('.mcBook').length===2&&!el('wsExport').disabled,'Thiếu bảng so sánh '+el('mcStatus').textContent)
    checkQA(!el('mtRun').disabled,'Thiếu dự báo để đối chứng')
    await el('mtRun').onclick()
    checkQA(!el('mtSave').disabled&&el('mtResults').querySelectorAll('.wsCompare').length===2,'Đối chứng sau phản hồi '+el('mtStatus').textContent)
    el('mtSpan').onchange()
    checkQA(el('mtSave').disabled&&!el('mtResults').textContent,'Không dùng kết quả cũ sau đổi thời hạn')
    await el('wsExport').onclick()
    checkQA(el('mcStatus').textContent.includes('Đã lưu'),'Xuất so AI')
    el('panel').close()
    await el('wsClose').onclick()
    checkQA(el('advisorMode').textContent.includes('ChatGPT')&&el('wsLayers').querySelectorAll('button').length===2,'Tab gốc phải giữ nguyên')
    await el('wsClose').onclick()
    checkQA(!!el('wsBegin'),'Đóng tab')
    el('wsGuide').onclick()
    checkQA(!!el('guideBench')&&el('content').textContent.includes('Xuất kết quả'),'Hướng dẫn thử AI')
    el('panel').close()
    await Workspace.show(false)
    await logQA({workspace:true})
    await el('feedOpen').onclick()
    checkQA(el('feedStart').disabled,'Chưa xác nhận Binance')
    el('planBox').open=true
    await el('planMask').onchange()
    checkQA(el('planTime').options.length===17&&el('planEstimate').disabled,'153C không suy đoán khi thiếu phiên')
    checkQA(el('studyWalk').disabled,'Không có phiên thì không nhận ứng viên')
    const studyFixture={run:1,walk:{mask:3,checked:true,folds:[{count:12},{count:10},{count:10}],
      rules:[{id:1,basis:'trade',rule:'trend',band:'fixed',hits:[4,5]}],
      slippage:{sessions:3,moves:50,proposal:{normal:[1,2],adverse:[3,4]}}}}
    el('studyResults').innerHTML=studyView(studyFixture)
    el('studyResults').querySelector('input[name=studyId]').checked=true
    el('studySlip').value='accepted'
    el('studyBuy').value='0,1'
    checkQA(studyRequest(studyFixture).costs===null,'Thiếu phí bán chỉ chấm hướng')
    el('studySell').value='0,02'
    checkQA(studyRequest(studyFixture).costs.fees.join(',')==='1000,200'&&studyRequest(studyFixture).costs.slippage.adverse[1]===4,'Phí và đề xuất đã duyệt')
    el('studyQty').value='0,001'
    el('studyStop').value='1,25'
    checkQA(studyRequest(studyFixture).quantity==='0.001'&&studyRequest(studyFixture).stop_ppm===12500,'166C khóa khoảng dừng')
    checkQA(finalResults({}, {state:'consumed'}).includes('Không mở lại'),'Không chấm lại sau gián đoạn')
    el('studySlip').value='manual'
    checkQA(studyRequest(studyFixture).costs===null,'Không dùng lại ước tính khi chuyển sang tự nhập')
    el('studyClear').click()
    const reviewed=parallelView({registration:{candidates:studyFixture.walk.rules}},null,
        {reviews:{trade:{state:'review',ranked:[{id:1,gain:0.1,execution:0.5}],choices:[1],excluded:[]}}},null)
    checkQA(reviewed.includes('Duyệt hiển thị')&&reviewed.includes('Theo đà'),'169C chờ duyệt đúng ứng viên')
    const statusFixture={active:true,fresh:true,purpose:'preview',data:{frame:{ready:true}},visible:[
      {basis:'mid',horizon_s:5,issued_ms:1000,expires_ms:1600,participate:true},
      {basis:'trade',horizon_s:10,issued_ms:1000,expires_ms:3000,participate:false}]}
    checkQA(liveSimulation(statusFixture,1200).includes('Chưa thể so sánh')&&liveSimulation(statusFixture,1200).includes('mô phỏng mua'),'174C thiếu mốc chung')
    checkQA(!liveSimulation(statusFixture,1600).includes('mô phỏng mua')&&!liveSimulation(statusFixture,2000).includes('Đứng ngoài'),'173C hết hạn')
    checkQA(!liveSimulation({...statusFixture,purpose:'shadow'},1200)&&!liveSimulation({...statusFixture,fresh:false},1200),'172C tách lượt kín')
    checkQA(!liveSimulation({...statusFixture,purpose:'compare'},1200)&&feedTable({...statusFixture,purpose:'compare'},[]).includes('Ẩn giá'),'175C giữ kín giá')
    drawComparison()
    checkQA(el('compareMask').value==='2'&&el('feedPurpose').querySelector('option[value=compare]'),'175C lịch riêng')
    const common={frames:[5,10],leader:5}
    checkQA(frameNotice({mid:common,trade:{...common,leader:10},common:null}).includes('Chưa có khung chung')&&frameNotice({mid:common,trade:common,common:5}).includes('Khung chung ·'),'116C tách khung')
    checkQA(frameNotice({mid:{frames:[5,10],leader:null}}).includes('Chưa phân định'),'176C thiếu bằng chứng')
    const personalFixture={...statusFixture,frame_alert:{enabled:true},frames:{personal_s:15,mid:{frames:[5],leader:5,beats_personal:true}}}
    const longer={...personalFixture,visible:[{...statusFixture.visible[0],horizon_s:900}],frames:{personal_s:15,mid:{frames:[900],leader:900,beats_personal:true}}}
    checkQA(!frameAlert(personalFixture,1200)&&frameAlert(longer,1200).includes('Giá giữa')&&!frameAlert(longer,1800)&&!frameAlert({...longer,purpose:'compare'},1200),'192C giới hạn nhắc khung phụ')
    checkQA(!frameAlert({...personalFixture,frames:null},1200)&&!frameAlert({...personalFixture,frames:{personal_s:15,mid:common}},1200)&&!el('feedFrameAlert').checked,'179C chưa kiểm chứng lại')
    drawSpot([])
    checkQA(el('spotMask').value==='2'&&signalTable({stamp:Date.now(),primary:12,rows:[{book:'main',delay_s:12,horizon_s:15}]}).includes('Trễ chính 12'),'182C sổ trễ chính')
    const paperFixture={version:1,seals:[{}],group:{capital:10000,step:'0.1',zone:'UTC'},report:{gaps:1,books:[{role:'main',delay:1,counts:{},blocked:true,fills:[],balance_e8:'100000000'}]}}
    checkQA(spotReport(paperFixture).includes('Cô lập'),'184C khóa khi thiếu dữ liệu')
    checkQA(!el('spotUse').checked&&el('spotAttach').hidden&&recoveryTable({before:paperFixture.report,after:paperFixture.report}).includes('Chênh USDT'),'186C–188C tách quyền lưu và duyệt')
    await logQA({recover188:true,spot185:true,personal179:true,frames177:true,study164:true,parallel171:true,visibility174:true,comparison175:true})
    el('planBox').open=false
    el('feedMask').querySelector('input').click()
    checkQA(el('feedStart').disabled,'Bật kênh chưa cho phép kết nối')
    el('feedRecord').click()
    el('feedConsent').click()
    checkQA(el('feedStart').disabled,'149C thiếu mục đích')
    el('feedPurpose').value='final'
    el('feedPurpose').dispatchEvent(new Event('change',{bubbles:true}))
    checkQA(!el('feedConsent').checked,'149C đổi mục đích cần xác nhận lại')
    el('feedConsent').click()
    checkQA(!el('feedStart').disabled,'149C đã chọn mục đích')
    const protectedText=feedTable({purpose:'final',active:true,fresh:true,data:{frame:{ready:true,last_price:9512345600000}}},[])
    checkQA(protectedText.includes('Đã khóa')&&!protectedText.includes('95123'),'149C ẩn bảng giá')
    el('panel').close()
    await el('settings').onclick()
    checkQA(!el('labDay').value&&!el('labMonth').value,'129C cài đặt trống')
    el('labDay').value='0';el('labMonth').value='1,23';el('budgetZone').value='Asia/Kuala_Lumpur'
    await el('labSaveBudget').onclick()
    await el('budgetReload').onclick()
    checkQA(!state.meta&&el('budgetZone').value==='Asia/Kuala_Lumpur'&&el('labMonth').value==='1,23','129C ngân sách không có cặp')
    el('panel').close()
    await logQA({budgetHome:true})
    const snapshot=await call('init')
    checkQA((await sourcePanel()).status==='wait','Phải chờ khi chưa rõ')
    const fillSource=async (answers)=>{
        for(const [k,v] of Object.entries(answers))el('check_'+k).value=v
        return evaluateSource()
    }
    const permitted={access:'read_only',fee:'free',retention:'allowed',symbol:'XAUUSDm',evidence:'support'}
    checkQA(!(await fillSource(permitted)).plan,'Hậu tố chưa xác nhận')
    el('check_confirmed').click()
    checkQA((await evaluateSource()).plan.symbol==='XAUUSDm','Mã đã xác nhận')
    checkQA((await fillSource({access:'technical'})).status==='wait','Không đổi khi lỗi')
    checkQA((await fillSource({access:'confirmed_no'})).show_backup,'Kiểm tra nguồn B')
    checkQA((await fillSource({backup:'eligible',backup_evidence:'provider'})).status==='review_b','Phạm vi B')
    checkQA((await sourcePanel()).status==='wait','Đặt lại biểu mẫu')
    el('panel').close()
    const after=await call('init')
    checkQA(snapshot.gen===after.gen&&!after.meta&&!after.segments.length,'Biểu mẫu làm thay đổi phiên')
    await logQA({preflight:true})
    await el('marketTape').onclick()
    checkQA(state.meta.id==='M'&&bars().length===45&&el('basis').disabled,'M3 khởi tạo')
    const levels=()=>el('depthRows').querySelectorAll('.pair').length
    checkQA(levels()===10&&!el('marketRail').hidden,'10 mức M3')
    el('levels').value='5';el('levels').onchange()
    checkQA(levels()===5,'5 mức M3')
    el('levels').value='10'
    for(const engine of ['canvas','lwc']){
        el('engine').value=engine
        changeEngine()
        await jump(60000)
        checkQA(!levels()&&bars().length===60&&state.frame.volume.buy>0,'Sổ không ẩn')
        await jump(63000)
        checkQA(levels()===10&&bars().length===63&&state.frame.market.snapshots===2,'Sổ chưa hồi')
        if(engine==='lwc'){
            checkQA(lines.length===2&&lines[0].data().length===63,'Lượng trên LWC')
            checkQA(lines[1].data().every((v,i)=>v.value===-bars()[i].sell),'Sai bán chủ động')
        }
        await jump(45000)
        checkQA(levels()===10&&!state.frame.market.gaps,'Tua lùi sổ')
        await logQA({m3:engine,levels:levels(),rewind:true,recovered:true})
    }
    await monitor()
    checkQA(el('content').innerText.includes('ID báo giá'),'Giám sát M3')
    el('panel').close()
    await report()
    checkQA(el('preview').textContent.includes('Sổ lệnh và báo giá'),'Xuất M3')
    el('panel').close()
    for(let mask=1;mask<=7;mask++){
        chooseChannels()
        for(const input of el('maskPick').querySelectorAll('input')){
            input.checked=!!(mask&Number(input.value))
            input.onchange()
        }
        checkQA(!el('useMask').disabled,'Không chọn được kênh '+mask)
        await el('useMask').onclick()
        checkQA(state.meta.mask===mask&&state.frame.at===45000,'Giữ mốc '+mask)
        checkQA(el('flowPanel').hidden===!(mask&1)&&el('ladder').hidden===!(mask&4),'Hiện đúng kênh '+mask)
        if(mask&4){
            if(!depthMode)el('depthToggle').click()
            const populated=()=>el('depthPlot').querySelectorAll('circle').length===20
            checkQA(populated()&&el('incidentStrip').hidden,'Đường độ sâu '+mask)
            await jump(60000)
            checkQA(!el('incidentStrip').hidden&&!el('depthPlot').querySelector('svg')&&!el('incidentStrip').classList.contains('resolved'),'Chặn sổ cũ '+mask)
            await jump(63000)
            checkQA(populated()&&el('incidentStrip').classList.contains('resolved'),'Hồi phục '+mask)
            await jump(45000)
            checkQA(el('incidentStrip').hidden,'Cảnh báo tương lai '+mask)
            if(mask!==4)el('depthToggle').click()
        }
        if(mask!==4){
            library()
            checkQA(!!el('content').querySelector('[data-add="CVD"]')===!!(mask&1),'Quyền thêm CVD '+mask)
            el('panel').close()
            for(const seconds of [5,1]){
                el('interval').value=String(seconds)
                await el('interval').onchange()
                checkQA(bars().length===45/seconds&&state.frame.at===45000,'Khung nến '+mask)
            }
        }else checkQA(!bars().length&&el('ind').hidden,'Độ sâu tạo nến')
        await logQA({build6:true,mask,channels:true})
    }
    await monitor()
    el('compare').click()
    checkQA(el('peer').options.length===6&&el('difference').innerText.includes('Kênh khác nhau'),'Gợi ý mẫu')
    el('peer').value='4'
    el('peer').onchange()
    checkQA(!el('pairResult').innerText&&el('difference').innerText.includes('Khác cơ sở giá'),'Giải thích khác biệt')
    await el('runPair').onclick()
    checkQA(el('pairResult').innerText.includes('Không có nến')&&state.frame.at===45000,'Đối chiếu')
    el('suggest').click()
    checkQA(el('peer').selectedIndex===0&&!el('pairResult').innerText,'Đặt lại gợi ý')
    el('panel').close()
    library()
    el('content').querySelector('[data-add="CVD"]').click()
    await el('apply').onclick()
    checkQA(Math.abs(computed.at(-1).data[0].at(-1)-state.frame.volume.delta)<1e-8,'CVD tại mốc')
    el('interval').value='5'
    await el('interval').onchange()
    checkQA(!computed.length,'CVD khác khung')
    el('interval').value='1'
    await el('interval').onchange()
    checkQA(computed.at(-1)?.k==='CVD','CVD đã lưu')
    await logQA({compare:true,cvd:true})
    await el('labelLab').onclick()
    checkQA(el('horizon').options.length===17&&el('anchor').value==='40000','M4 thời hạn')
    el('content').querySelector('[data-pair="basis_fixed"]').click()
    const labels=()=>el('labelDetail').innerText
    checkQA(el('anchor').value==='3000'&&labels().includes('Tăng')&&labels().includes('Đi ngang'),'M4 bốn nhãn')
    el('alongRoute').click()
    const routeText=()=>el('routeTable').innerText
    checkQA(!el('pathView').hidden&&routeText().includes('6,760')&&routeText().includes('Chưa đặt'),'M4 đỉnh đáy')
    checkQA(el('routePlot').querySelectorAll('circle').length===4,'M4 chạm hai biên')
    el('pathUp').value='0,005'
    el('pathDown').value='2'
    await el('pathApply').onclick()
    checkQA(el('routeSaved').innerText.includes('hai số dương'),'M4 sai bước giá')
    el('pathUp').value='1,50'
    await el('pathApply').onclick()
    checkQA(el('routeLayer').value==='personal'&&el('routePlot').querySelectorAll('circle').length===3,'M4 cá nhân')
    el('routeBasis').value='trade'
    el('routeBasis').onchange()
    checkQA(routeText().includes('6,960'),'M4 đổi loại giá')
    await el('pathReset').onclick()
    checkQA(routeText().includes('Chưa đặt')&&!el('pathDown').value,'M4 bỏ biên')
    el('pathUp').value='1.50'
    el('pathDown').value='2,00'
    await el('pathApply').onclick()
    await logQA({path114:true})
    el('atTarget').click()
    el('anchor').value='44000'
    el('anchor').onchange()
    checkQA(labels().includes('Chưa đến hạn'),'M4 lộ tương lai')
    el('alongRoute').click()
    checkQA(!el('routePlot').querySelector('svg')&&routeText().includes('Chưa đến hạn'),'M4 đường giá tương lai')
    el('atTarget').click()
    el('horizon').value='300'
    await el('horizon').onchange()
    checkQA(labels().includes('Ngoài mẫu')&&!el('pathUp').value,'M4 mốc dài')
    el('horizon').value='5'
    await el('horizon').onchange()
    checkQA(el('pathUp').value==='1,50'&&el('pathDown').value==='2,00','M4 lưu theo hạn')
    el('anchor').value='3000'
    el('anchor').onchange()
    await el('probTab').onclick()
    const alertCount=()=>el('probBody').querySelectorAll('[role="alert"]').length
    checkQA(alertCount()===1&&el('probBody').innerText.includes('0,245')&&el('probBody').innerText.includes('0,945'),'115C bất đồng và điểm')
    const originalHorizon=el('horizon').value
    const edge=el('edgeCase')
    for(const i of [0,1,2,3,0]){
        edge.value=String(i)
        edge.onchange()
        const msg=el('edgeResult').textContent
        checkQA(el('edgeResult').querySelectorAll('.edgeNotice').length===1&&msg.includes(i===1?'Khung chung · 5 phút':'Chưa có khung chung'),'116C khung chung')
        checkQA(msg.includes(['15 phút','5 phút','Đồng hạng','Thiếu bằng chứng'][i])&&el('horizon').value===originalHorizon,'116C giữ khung')
    }
    checkQA(el('calibrationView').textContent.includes('8 đoạn không chồng lấn')&&el('calibrationView').querySelectorAll('table').length===2,'52B tổng hợp')
    await logQA({paired116:true})
    await el('probTab').onclick()
    checkQA(!alertCount()&&el('probBody').querySelectorAll('.probCards section').length===2,'115C lặp')
    await el('nextConflict').onclick()
    checkQA(el('anchor').value==='5000'&&alertCount()===1,'115C chuyển mốc')
    for(const [issue,cls] of [[4000,'agree'],[2000,'tie'],[44000,'agree']] as const){
        el('anchor').value=String(issue)
        await el('anchor').onchange()
        checkQA(el('probBody').querySelector('.pairNotice.'+cls)&&!alertCount(),'115C nhận diện '+issue)
    }
    checkQA(el('probBody').innerText.includes('Chưa đến hạn'),'115C điểm tương lai')
    el('anchor').value='1000'
    await el('anchor').onchange()
    el('probRule').value='adaptive'
    await el('probRule').onchange()
    checkQA(el('probBody').innerText.includes('Thiếu lịch sử')&&!alertCount(),'115C thiếu lịch sử')
    el('probRule').value='fixed'
    await el('probRule').onchange()
    el('anchor').value='3000'
    await el('anchor').onchange()
    el('previewLabels').click()
    const previewM4=()=>JSON.parse(el('labelExport').querySelector('pre').textContent)
    checkQA(previewM4().rows.length===1&&!previewM4().summary,'M4 xuất riêng')
    el('wholeSample').click()
    el('previewLabels').click()
    checkQA(previewM4().rows.length===45&&previewM4().summary.all_four===38,'M4 xuất chung')
    await el('saveLabelJSON').onclick()
    await el('saveLabelHTML').onclick()
    checkQA(state.frame.at===45000&&state.frame.seconds===1,'M4 thay đổi mốc hoặc nến')
    el('panel').close()
    await logQA({m4:true,choices:17,paired:38})
    await el('benchOpen').onclick()
    const benchText=()=>el('benchLab').textContent
    checkQA(el('benchStandard').value==='300'&&benchText().includes('Khung của tôi · Chưa đặt'),'117C mặc định')
    el('benchPersonal').value='60'
    el('benchPersonal').onchange()
    checkQA((await call('bench_read',{id:state.meta.id})).prefs.personal_s===null,'118B xem thử')
    await el('benchChoose').onclick()
    await el('benchRun').onclick()
    checkQA(benchText().includes('Chuẩn 5 phút · Cá nhân 1 phút'),'117C khóa chuẩn')
    el('benchStandard').value='180'
    el('benchStandard').onchange()
    checkQA(el('benchRun').disabled,'117C không chấm với thay đổi chưa lưu')
    await el('benchSave').onclick()
    checkQA(benchText().includes('Chuẩn 5 phút · Cá nhân 1 phút'),'117C lượt trước')
    await el('benchRun').onclick()
    checkQA(!el('benchBadge').hidden&&el('benchBadge').textContent.includes('1 và 3 giây')&&!el('benchLab').querySelector('[role="alert"]'),'120B không nhắc')
    await el('benchPrev').onclick()
    checkQA(benchText().includes('Lượt 1 · BTCUSDT · Chuẩn 5 phút'),'117C lịch sử')
    await el('benchNext').onclick()
    checkQA(!el('valPane').hidden&&el('valGraph').querySelectorAll('rect').length===48,'52B phiên mô phỏng')
    for(const key of ['personal','standard','control','cash']){
        el('valTarget').value=key
        el('valTarget').onchange()
        checkQA(el('valPairs').querySelectorAll('tbody tr').length===8,'52B bảng kết quả')
    }
    for(const i of ['0','1','2']){
        el('valBlock').value=i
        el('valBlock').onchange()
        checkQA(el('valStable').querySelectorAll('tbody tr').length===8&&el('valStable').textContent.includes('p Holm'),'52B độ nhạy')
    }
    el('valDelay').value='3'
    el('valDelay').onchange()
    checkQA(el('valGraph').textContent.includes('Trễ 10 giây'),'54C đổi độ trễ')
    el('singleTab').click()
    checkQA(el('valPane').hidden&&!el('singlePane').hidden,'Mẫu cũ')
    await logQA({validation12:true})
    el('benchDelay').value='3'
    el('benchDelay').onchange()
    checkQA(benchText().includes('Đứng ngoài')&&benchText().includes('Hết hạn')&&el('benchDelay').options.length===4,'119C và 121C')
    el('benchPreview').click()
    await el('benchJSON').onclick()
    await el('benchHTML').onclick()
    await el('cfOpen').onclick()
    el('cfMargin').value='0,02'
    el('cfMainRate').value='70'
    el('cfRefRate').value='65'
    await el('cfLock').onclick()
    checkQA(el('cfSize').textContent.includes('0 / 32')&&el('cfCandidate').options.length===2,'145C khóa cả nhóm')
    checkQA(el('cfCases').textContent.includes('chưa khóa phản ứng')&&el('cfCases').textContent.includes('Đứng ngoài'),'157C báo cáo và 160C ba mẫu số')
    el('cfCandidate').value='2'
    el('cfCandidate').onchange()
    el('cfPreview').click()
    checkQA(!el('cfExport').textContent.includes('"series"'),'99C bỏ chi tiết')
    el('cfDays').click()
    el('cfPreview').click()
    await el('cfJSON').onclick()
    await el('cfHTML').onclick()
    await el('cfBack').onclick()
    await el('benchRun').onclick()
    await el('cfOpen').onclick()
    el('cfMode').value='rehearsal'
    el('cfMode').onchange()
    await el('cfLock').onclick()
    checkQA(el('cfError').textContent&&!el('cfAck'),'146C cần sai số')
    el('cfAlpha').value='1,5'
    await el('cfLock').onclick()
    checkQA(el('cfOpenOnce').disabled&&!el('cfCases'),'148C chờ mở')
    el('cfAck').click()
    await el('cfOpenOnce').onclick()
    checkQA(el('cfCases').textContent.includes('Chỉ báo cáo')&&!el('cfOpenOnce'),'147C không đặt ngưỡng')
    await el('cfPrev').onclick()
    checkQA(el('cfSize').textContent.includes('0 / 32'),'145C xem lại')
    el('cfExercise').open=true
    await el('cfObserve').onclick()
    checkQA(!!el('responseOpen')&&!el('responseOpen').disabled,el('reactionBody')?.innerText||'Không hiển thị được thông báo')
    await el('responseOpen').onclick()
    await el('responseStay').onclick()
    checkQA(el('cfExercise').textContent.includes('1 quyết định'),'159C ghi quyết định')
    await el('cfObserve').onclick()
    await el('responseSkip').onclick()
    checkQA(el('cfExercise').textContent.includes('1 chưa phản hồi'),'159C tách không phản hồi')
    await logQA({confirmation20:true,response159:true})
    el('panel').close()
    await el('deskOpen').onclick()
    checkQA(el('deskBody').textContent.includes('Lịch sử tương tự'),'Có bảng so thời điểm')
    const before=prefs.studies.length
    el('tempStudy').value='ALMA'
    el('tryStudy').click()
    checkQA(computed.length===before+1&&prefs.studies.length===before,'Xem thử tách riêng')
    el('clearPreview').click()
    checkQA(computed.length===before,'Bỏ lớp thử')
    await el('deskOpen').onclick()
    await el('desk_alerts').onclick()
    checkQA(!el('notice_enabled').checked,'Mặc định không báo')
    await el('noticeSave').onclick()
    await el('desk_calendar').onclick()
    el('topic_calendar').click()
    el('topic_official').click()
    await el('topicSave').onclick()
    checkQA(el('deskBody').textContent.includes('25 / 23')&&!el('deskBody').textContent.includes('140 /'),'Tin đúng mốc')
    await el('desk_notes').onclick()
    el('deskAsk').value='Mua bán'
    el('deskQuery').click()
    checkQA(el('deskAnswer').textContent.includes('BTC'),'Tra cứu có nguồn')
    await el('deskPreview').onclick()
    checkQA(el('deskSend')&&el('deskPacket').textContent.includes('mua bán'),'151C xem trước ngoại tuyến')
    el('deskAsk').value='Mua bán 123'
    el('deskAsk').dispatchEvent(new Event('input'))
    checkQA(!el('deskSend'),'151C hủy xem trước khi sửa')
    await el('deskPreview').onclick()
    checkQA(!el('deskSend')&&el('deskPacket').textContent.includes('tại máy'),'151C chặn định danh')
    el('deskAsk').value='Mua bán'
    await el('deskRemember').onclick()
    await el('forget0').onclick()
    checkQA(!el('forget0'),'Quên ghi chú')
    await el('desk_layouts').onclick()
    el('layoutName').value='Kiểm tra'
    await el('deskSave').onclick()
    checkQA(!el('restoreDesk0').disabled,'Lưu bố cục')
    await el('restoreDesk0').onclick()
    await el('deskOpen').onclick()
    await el('desk_shadow').onclick()
    await el('shGo').onclick()
    el('panel').close()
    await jump(55000)
    await deskPanel('shadow')
    checkQA(el('deskBody').textContent.includes('5 đã chấm'),'Chạy song song')
    await el('shGo').onclick()
    el('panel').close()
    await jump(45000)
    await deskPanel('shadow')
    checkQA(!el('deskBody').querySelector('tbody tr td:nth-child(6)'),'Ẩn tương lai')
    await logQA({desk:true,studies:Object.keys(catalog).length,preview:true,alerts:true})
    el('panel').close()
    await el('labelLab').onclick()
    await el('compareBench').onclick()
    checkQA(benchText().includes('Khung của tôi · 1 phút') && el('benchPersonal').value==='5','118B đổi cửa sổ không đổi cấu hình')
    await el('benchClear').onclick()
    checkQA(benchText().includes('Khung của tôi · Chưa đặt'),'118B bỏ chọn')
    el('panel').close()
    await logQA({bench121:true})
    await el('paperOpen').onclick()
    await el('labNew').onclick()
    const blank=()=>!el('labCapital').value&&!el('labCurrency').value
    checkQA(blank(),'124A vốn và đồng tiền trống')
    for(const [id,val] of Object.entries({labCapital:'10000',labCurrency:'USDT',labFee:'0,01',labposition:'1,25',modeposition:'pct',labportfolio:'200',labdaily:'3',modedaily:'pct'}))el(id).value=val
    await el('labLock').onclick()
    const m5text=()=>el('paperLab').textContent
    checkQA(m5text().includes('125,00')&&m5text().includes('300,00'),'125C tỷ lệ')
    el('labQty').value='2';el('labRisk').value='10'
    await el('labreserve').onclick()
    el('labQty').value='1'
    await el('labfill').onclick()
    checkQA(el('wallet0').textContent.includes('Chờ 1 · Khớp 1')&&el('wallet1').textContent.includes('Khớp 0'),'57C khớp riêng')
    await el('labcancel').onclick()
    await el('labclose').onclick()
    checkQA(m5text().includes('Phí 0,02')&&el('wallet0').textContent.includes('Khớp 0'),'M5 đóng')
    await el('labNew').onclick()
    checkQA(blank()&&el('labSeal').value==='keep','126C giữ hoạt động')
    for(const [id,val] of Object.entries({labCapital:'10000',labCurrency:'USDT',labFee:'0,01',labposition:'2',labportfolio:'200',labdaily:'100',labZone:'Asia/Ho_Chi_Minh'}))el(id).value=val
    await el('labLock').onclick()
    checkQA(m5text().includes('Asia/Ho_Chi_Minh'),'127C múi giờ nhóm')
    await el('labPrev').onclick()
    checkQA(!!el('labreserve'),'126C nhóm trước vẫn hoạt động')
    await el('labNext').onclick()
    async function offer(){
       el('labStops').open=true
       el('labProtectedQty').value='6';el('labStop').value='63980';el('labTarget').value='64200'
       await el('labProtect').onclick()
       checkQA(m5text().includes('Tối đa 4 bước')&&el('wallet0').textContent.includes('Chờ 0'),'128C chưa đổi số bước')
    }
    await offer()
    await el('labSkip').onclick()
    await offer()
    await el('labReduce').onclick()
    checkQA(el('wallet0').textContent.includes('Chờ 4')&&m5text().includes('63980,00'),'128C xác nhận')
    el('labQty').value='1'
    await el('labfill').onclick()
    await el('labNew').onclick()
    for(const [id,val] of Object.entries({labCapital:'5000',labCurrency:'USDT',labFee:'0',labposition:'5',labportfolio:'20',labdaily:'60',labSeal:'seal'}))el(id).value=val
    await el('labLock').onclick()
    await el('labPrev').onclick()
    checkQA(m5text().includes('Đã chốt nhóm')&&el('wallet0').textContent.includes('Chờ 0 · Khớp 0'),'126C chốt nhóm')
    await logQA({protected128:true})
    await el('labAI').onclick()
    checkQA(el('budgetZone').value==='Asia/Kuala_Lumpur'&&el('labMonth').value==='1,23','129C dùng chung sổ')
    el('labDay').value='0';el('labMonth').value='1,23'
    await el('labSaveBudget').onclick()
    const blockedBudget=await call('budget_read')
    checkQA(m5text().includes('Chưa gửi yêu cầu nào')&&el('labProbe').disabled&&blockedBudget.capacity.remaining===0&&blockedBudget.capacity.pending_day===0&&blockedBudget.capacity.day===0,'123B')
    el('labDay').value='0,10'
    await el('labSaveBudget').onclick()
    checkQA(!el('labProbe').disabled&&m5text().includes('Còn 65 lượt thử'),'123B giới hạn thấp hơn')
    let gated=false
    try{await call('ask_deepseek',{id:'M',at:45000})}catch(e){gated=String(e).includes('QA không dùng mạng')}
    checkQA(gated,'QA không kết nối')
    await logQA({deepseekBlocked:true})
    await el('labAsk').onclick()
    checkQA(m5text().includes('1,039 BTC')&&m5text().includes('180 giao dịch'),'73C')
    el('panel').close()
    await logQA({paper125:true})
    await el('paperOpen').onclick()
    await el('labExits').onclick()
    for(const [id,val] of Object.entries({exitSeconds:'30',exitStop:'64000',exitTarget:'64035',exitWindow:'80',exitMultiple:'5',exitTrigger:'0,25',exitGap:'0,25'}))el(id).value=val
    await el('exitLock').onclick()
    checkQA(m5text().includes('Chưa tới đích')&&!el('exitGap')&&el('exitCase').textContent.includes('Đang chờ'),'Khóa lượt 132C')
    await el('exitEnd').onclick()
    checkQA(state.frame.at===75000&&el('exitCase').querySelectorAll('tbody tr').length>=5&&m5text().includes('Đối chứng · Cùng khối lượng'),'So sánh 130C')
    await el('exitDelay5').onclick()
    checkQA(el('exitCase').textContent.includes('Đỉnh đáy')&&el('exitCase').textContent.includes('Biến động'),'131C')
    el('exitEvery').click()
    el('exitMoves').click()
    await el('exitPreview').onclick()
    const limited=JSON.parse(el('exitExport').querySelector('pre').textContent)
    checkQA(limited.cases.length===1&&limited.cases[0].delay===5&&!limited.config.capital&&!limited.cases[0].rows[4].changes,'99C chọn trường')
    el('exitEvery').click()
    el('exitMoves').click()
    checkQA(!el('exitJSON'),'99C bỏ bản xem cũ')
    await el('exitPreview').onclick()
    await el('exitJSON').onclick()
    await el('exitHTML').onclick()
    await el('exitStart').onclick()
    checkQA(state.frame.at===45000&&!el('exitCase').querySelector('table')&&m5text().includes('Đang chờ'),'Tua lại không lộ kết quả')
    await el('exitNew').onclick()
    checkQA(el('exitTrigger').value===''&&el('exitGap').value==='','Lượt mới')
    el('panel').close()
    await logQA({exits132:true})
    await el('paperOpen').onclick()
    await el('labNew').onclick()
    checkQA(!el('labStreak').value&&!el('labFall').value,'133C và 136C để trống')
    for(const [id,val] of Object.entries({labCapital:'1500',labCurrency:'USDT',labFee:'0,15',labposition:'5',labportfolio:'20',labdaily:'0,152',labStreak:'1',labFall:'0,01'}))el(id).value=val
    await el('labLock').onclick()
    el('labQty').value='2';el('labRisk').value='1'
    await el('labreserve').onclick()
    el('labQty').value='1'
    await el('labfill').onclick()
    checkQA(el('labreserve').disabled&&el('labfill').disabled&&el('labProtect').disabled&&!el('labclose').disabled,'Khóa chỉ tăng rủi ro')
    checkQA(el('wallet0').textContent.includes('Chờ 0 · Khớp 1')&&el('guardJournal').textContent.includes('Đã hủy 1 bước chờ'),'135A')
    await el('labclose').onclick()
    checkQA(el('riskGuard').textContent.includes('Cảnh báo chuỗi thua')&&el('riskGuard').textContent.includes('Khóa tăng rủi ro đến hết phiên'),'133C và 136C')
    el('guardJournal').open=true
    await el('guardPreview').onclick()
    const brief=JSON.parse(el('guardExport').querySelector('pre').textContent)
    checkQA(brief.events.length>0&&brief.events.every(e=>!("peak" in e))&&!brief.balance&&!brief.curve&&!brief.peak,'99C ẩn đường vốn')
    el('guardCurve').click()
    checkQA(!el('guardJSON'),'Bỏ báo cáo cũ')
    await el('guardPreview').onclick()
    checkQA(!!el('guardJournal').querySelector('svg'),'Đường vốn')
    await el('guardJSON').onclick()
    await el('guardHTML').onclick()
    await el('wallet1').onclick()
    checkQA(!el('labreserve').disabled&&!el('riskGuard').textContent.includes('Cảnh báo chuỗi thua'),'Cô lập cảnh báo')
    el('panel').close()
    await logQA({guard136:true})
    await el('paperOpen').onclick()
    await el('labNew').onclick()
    for(const [id,val] of Object.entries({labCapital:'10000',labCurrency:'USDT',labFee:'0,01',labposition:'125',labportfolio:'200',labdaily:'300'}))el(id).value=val
    await el('labLock').onclick()
    await el('labResearch').onclick()
    el('rsSteps').value='1';el('rsDistance').value='40';el('rsExtra').value='0,01'
    await el('rsLock').onclick()
    checkQA(el('rsSignals').querySelectorAll('details').length===1&&el('rsJournal').textContent.includes('Đang chờ'),'Chưa lộ tương lai')
    await el('rsEnd').onclick()
    checkQA(el('rsJournal').textContent.includes('Cùng chiều')&&el('rsJournal').textContent.includes('Ngược chiều'),'139A')
    await el('rsRoleearly').onclick()
    checkQA(el('rsJournal').textContent.includes('Thoát sớm')&&el('rsSignals').querySelectorAll('details').length===10,'140C')
    await el('rsDelay5').onclick()
    el('rsAll').click()
    await el('rsPreview').onclick()
    const small=JSON.parse(el('rsExport').querySelector('pre').textContent)
    checkQA(!small.signals&&small.cases.length===1&&small.cases[0].delay===5&&!small.cases[0].accounts[0].events,'99C báo cáo gọn')
    el('rsAll').click();el('rsScores').click();el('rsEvents').click()
    checkQA(!el('rsJSON'),'Xóa bản xem trước')
    await el('rsPreview').onclick()
    await el('rsJSON').onclick()
    await el('rsHTML').onclick()
    await el('rsDelay1').onclick()
    await el('rsSeries').onclick()
    checkQA(el('multiPath').querySelectorAll('circle').length===3&&el('multiList').querySelectorAll(':scope > details').length===2,'142C hai phiên')
    checkQA(el('multiBars').querySelectorAll('rect').length===2&&el('multiStable').textContent.includes('p Holm'),'53C bảng ổn định')
    el('multiBlock').value='0'
    el('multiBlock').onchange()
    checkQA(el('multiStable').textContent.includes('Khối 1 phiên'),'52B đổi khối')
    await el('multiDelay3').onclick()
    await el('multiPreview').onclick()
    const compact=JSON.parse(el('multiExport').querySelector('pre').textContent)
    checkQA(compact.cases.length===1&&compact.cases[0].delay===3&&!compact.signals&&!compact.cases[0].whole.paired.positions&&!compact.cases[0].sessions[0].reset.accounts.reduced.reduced,'99C ẩn vị thế')
    checkQA(compact.family.size===96&&compact.family.computed===0&&!compact.family.approved,'53C không thu nhỏ nhóm phép thử')
    el('multiRole').value='adaptive';el('multiRole').onchange()
    checkQA(!el('multiHTML')&&el('multiPath').textContent.includes('Tự chọn khung'),'143C chọn đường vốn')
    el('multiAll').click();el('multiTrades').click()
    await el('multiPreview').onclick()
    const multi=JSON.parse(el('multiExport').querySelector('pre').textContent)
    checkQA(multi.cases[0].whole.delta===-3&&multi.cases[0].whole.paired.delta===848,'141C cả lượt khác cùng điểm vào')
    await el('multiJSON').onclick()
    await el('multiHTML').onclick()
    await el('multiBack').onclick()
    await el('rsStart').onclick()
    checkQA(state.frame.at===45000&&el('rsSignals').querySelectorAll('details').length===1,'Tua lại nghiên cứu')
    el('panel').close()
    await logQA({research140:true})
    await el('paperOpen').onclick()
    await el('labResearch').onclick()
    await el('rsNew').onclick()
    el('rsSteps').value='16';el('rsDistance').value='40';el('rsExtra').value='0,01'
    await el('rsLock').onclick()
    await el('rsSeries').onclick()
    checkQA(el('multiList').textContent.includes('Chưa đủ')&&!el('multiPath'),'Chưa đủ phiên')
    await el('multiBack').onclick()
    await el('rsEnd').onclick()
    await el('rsSeries').onclick()
    checkQA(el('multiWhole').textContent.includes('Trong hạn mức'),'144C lịch sử giảm')
    el('multiTrades').click()
    await el('multiPreview').onclick()
    const limitedBooks=JSON.parse(el('multiExport').querySelector('pre').textContent).cases[0].whole.accounts
    checkQA(limitedBooks.main.buys===0&&limitedBooks.reduced.reduced[0].steps===15,'144C chỉ nhánh giảm')
    await el('multiBack').onclick()
    await el('rsStart').onclick()
    el('panel').close()
    await logQA({series144:true,stability19:true})
    await call('window')
    await call('window')
    await waitQA(900)
    await call('test_conflict')
    const checks:any=await pollQA(async()=>{
        const data=Object.values((await call('test_check')).samples)
        return data.length===3?data:null
    })
    await logQA({multi115:checks})
    checkQA(checks.every(x=>x.cards===1&&x.issue==='40000')&&checks.reduce((a,x)=>a+x.alerts,0)===1,'115C ba cửa sổ')
    await call('test_close')
    await waitQA(350)
    el('panel').close()
    await sync('home')
    checkQA(el('marketRail').hidden&&el('channels').hidden,'Rò sang phiên khác')
    await openTape('L')
    await jump(300000)
    prefs.studies=['SMA','EMA','RSI'].map((k,j)=>({k,n:j===2?14:20,color:gold}))
    await persist()
    for(const basis of ['mid','bid','ask']){
        await view(300000,basis)
        await logQA({basis,values:computed.map(s=>s.data[0].at(-1).toFixed(8)),close:bars().at(-1).c})
    }
    for(const engine of ['canvas','lwc']){
        el('engine').value=engine
        changeEngine()
        trendMode(true)
        pick({t:40,p:100})
        pick({t:99,p:102})
        await persist()
        await sync('home')
        await openTape('L')
        checkQA(prefs.lines[0][1].t===99,'Thiếu đường')
        prefs.lines[0][1]={t:111,p:101.5}
        await persist()
        await sync()
        checkQA(prefs.lines[0][1].t===111,'Không sửa được đường')
        prefs.lines=[]
        await persist()
        await sync()
        checkQA(prefs.lines.length===0,'Không xóa được đường')
        await logQA({trend:engine,stored:true})
    }
    await view(300000,'mid')
    await sample(1)
    await call('window')
    await call('window')
    await waitQA(950)
    checkQA((await call('metrics')).windows===3,'3 cửa sổ')
    await sample(3)
    await call('test_close')
    await waitQA(500)
    checkQA((await call('metrics')).windows===1,'1 cửa sổ')
    await sync('home')
    await openTape('Q')
    for(const speed of ['.5','1','2','5']){
        el('speed').value=speed
        await jump(1000)
        checkQA(bars()[0].c===100.2,'q6 xuất hiện sớm')
        await play()
        await pollQA(()=>!playing)
        checkQA(state.frame.at===1200&&bars()[0].c===100.7,'Q '+speed)
        await jump(1000)
        await el('next').onclick()
        checkQA(state.frame.at===1020,'q5')
        await el('next').onclick()
        checkQA(state.frame.at===1110,'q6')
        await el('prev').onclick()
        checkQA(bars()[0].c===100.2,'Tua lùi')
        await logQA({speed,q:true})
    }
    for(const at of [1000,1100,1200,1000]){
        el('seek').value=at
        el('seek').oninput()
    }
    await pollQA(()=>!seeking)
    checkQA(state.frame.at===1000&&bars()[0].c===100.2,'Tua nhanh')
    await monitor()
    const ram=el('content').innerText.includes('MiB')
    checkQA(ram,'RAM')
    el('panel').close()
    await logQA({seek:true,monitor:ram})
    const second=await call('test_single')
    checkQA(second.exit===0,'Mở lần hai '+JSON.stringify(second))
    await waitQA(400)
    await call('test_last')
}
async function start(){
    await sync()
    await Workspace.refresh()
    if((window as any).__labTest){
        ;(window as any).traceBench=traceBench
        ;(window as any).traceConflict=traceConflict
        if((window as any).__labTest===1){
            try{await selftest()}
            catch(e){await logQA({error:String(e)},true)}
        }
    }
}
start().catch(e=>{set('restore','Lỗi khởi động · '+String(e));el('start').hidden=false;toast(String(e))})
