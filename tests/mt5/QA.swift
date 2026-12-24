// Compiled only into the dedicated test app. No OS UI automation or live terminal.
import Foundation
import WebKit
import AppKit

final class QA {
    let base=URL(fileURLWithPath:ProcessInfo.processInfo.environment["TRACE_QA_FIXTURE"]!,isDirectory:true)
    weak var host:TraceHost?
    var running=false
    var tests:[(String,String,String)]=[]
    var index=0
    var retries=0
    var snapshots=[String]()
    func failed(_ reason:String) {
        FileHandle.standardError.write(Data(("QA failed: "+String(reason.prefix(300))+"\n").utf8))
        host?.child.terminate()
        exit(1)
    }
    func ready(_ h:TraceHost) {
        if running { return }
        host=h
        running=true
        let ok="document.body.scrollWidth<=innerWidth+1"
        tests=[
            ("","typeof S==='object' && S.offline && S.view==='activity' && !S.safety.enabled && !$('#activity').hidden && "+ok,"activity"),
            ("$('[data-do=guide]')?.click()","!$('#panel').open||$('#dialogContent').innerText.includes('Navigator')",""),
            ("hide(); $('[data-do=settings]').click()","$('#panel').open && $('#dialogContent').innerText.includes('Đăng'.toLowerCase())","settings"),
            ("$('#dialogContent [data-do=sources]').click()","$('#sourceDetails').innerText.includes('Dukascopy') && $('#sourceDetails').innerText.includes('Lịch kinh tế USD') && $('#sourceDetails').innerText.includes('Lịch đối chiếu của Mỹ') && $('#sourceDetails [data-value=linkReference]').disabled","research-sources"),
            ("const old=S.public_calendar,svc=S.calendar.service; S.calendar.service={message:'Mã MT5 5401.',stamp:1767200000}; S.public_calendar={active:true,total:3,figures:{Fed:1,BEA:1},latest:[{publisher:'Fed',known:1767200000,when:1735711200,metric:'rate_range',low:3.75,high:4},{publisher:'BEA',known:1767200000,when:1735711200,metric:'trade_balance',value:-4.9,period:'2025-03'}],by:{Fed:{count:1,past:1,first:1735711200},BEA:{count:2,past:1,first:1735711200}},feeds:{bls:{error:403}},report:{checked:1767200000,complete:1,eligible:1,overlap:0,same_time:0,paired:0,has_reference:false,until:1767200000,items:[{when:1735711200,source:'Fed',series:'FOMC',qty:1,released:true,figures:[{metric:'rate_range',low:3.75,high:4}],exness:{before:-2.01,m5:3.05,m15:0,h1:1.1}}]}};updateSources();S.public_calendar=old;S.calendar.service=svc;const list=$('#sourceDetails [data-id=public-reactions]');list.open=true;list.scrollIntoView({block:'center'})","$('#sourceDetails').innerText.includes('Chờ dữ liệu Dukascopy') && $('#sourceDetails').innerText.includes('5401') && $('#sourceDetails').innerText.includes('403') && $('#sourceDetails').innerText.includes('+3,05') && $('#sourceDetails').innerText.includes('3,75–4%') && $('#sourceDetails [data-id=public-figures]').textContent.includes('-4,9 tỷ USD') && !S.safety.enabled && "+ok,"economic-reactions"),
            ("$('#sourceDetails [data-id=ref-help]').open=true;updateSources()","$('#sourceDetails').innerText.includes('TraceReference.java') && $('#sourceDetails').innerText.includes('XAUUSD.csv')",""),
            ("$('#dialogContent [data-do=settings]').click()","!!$('#dialogContent details')",""),
            ("$('#dialogContent details').open=true","$('#dialogContent').innerText.includes('Tình trạng từng nguồn') && $('#dialogContent').innerText.includes('arXiv') && S.feeds.length>=5","feed-status"),
            ("$('[data-do=telegram]').click()","activeDialog==='telegram' && !!$('#tgDetails [data-action=pair]') && $('#tgDetails [data-action=manual_on]').disabled && !$('#tgDetails input') && !S.telegram.paired && !('token' in S.telegram) && "+ok,"telegram"),
            ("$('#tgDetails [data-action=pair]').click()","$('#tgDetails').innerText.includes('Mẫu cách ly') && !S.telegram.paired && !S.settings.manual",""),
            ("$('#tgDetails details').open=true","$('#tgDetails').innerText.includes('/close') && $('#tgDetails').innerText.includes('/confirm') && !S.safety.enabled",""),
            ("hide(); $('[data-view=trades]').click()","S.view==='trades'&&!$('#trades').hidden&&$('#trades').innerText.includes('Demo')&&"+ok,"trades"),
            ("$('[data-do=approval]').click()","$('#panel').open&&!$('#cap-position')","limits"),
            ("const proof=$('#dialogContent details[data-id=wire-proof]'); proof.open=true; proof.scrollIntoView({block:'center'})","S.receipt.wire.cases.length===19 && S.receipt.wire.cases.includes('learn_size') && S.receipt.wire.cases.includes('learn') && S.receipt.wire.cases.includes('learn_frames') && $('#dialogContent').innerText.includes('H1 từ nến M1') && $('#dialogContent').innerText.includes('Mất quyền đóng') && $('#dialogContent').innerText.includes('Chưa xác nhận khớp')","wire"),
            ("const before=S;S={...S,account:{...S.account,alias:'Mẫu',server:'Exness-MT5Trial14',equity:9750,connected:true,positions:[],orders:[]},frame_demo:{revision:'fake',current:1,approved:[],lot:.01,reasons:[],notes:{},choices:[1,5,15,30,60].map((minutes,i)=>({minutes,examples:[104,124,84,2,19][i],available:true,adaptive:true,stop:1.2+i*.2,take:1.875+i*.3125}))}};S.frame_demo.choices[2].available=false; S.frame_demo.reasons=['Chờ phản hồi mới của AI']; approval();S=before","!!$('#panel [data-do=allFrames]:disabled') && !!$('#chooseFrames input:disabled') && !!$('#panel [data-do=approveFrames]:disabled') && $('#chooseStatus').innerText.includes('Chờ phản hồi mới')",""),
            ("const before=S;S={...S,account:{...S.account,alias:'Mẫu',server:'Exness-MT5Trial14',equity:9750,connected:true,positions:[],orders:[]},frame_demo:{revision:'fake',current:1,approved:[],lot:.01,reasons:[],notes:{},choices:[1,5,15,30,60].map((minutes,i)=>({minutes,examples:[104,124,84,2,19][i],available:true,adaptive:true,stop:1.2+i*.2,take:1.875+i*.3125}))}};S.frame_demo.size_ready=true;approval(false,{draftLot:true});$('#panel [data-do=allFrames]').click();frameStatus();S=before","$('#autoLot').checked && !$('#autoLot').disabled && markedFrames().join(',')==='1,5,15,30,60' && $('#chooseFrames').innerText.includes('SL 1,2 ATR') && $('#chooseFrames').innerText.includes('TP 3,125 ATR') && $('#panel [data-do=approveFrames]').innerText==='Duyệt 5 khung' && $('#dialogContent').scrollWidth<=$('#dialogContent').clientWidth+1 && !S.safety.enabled","frame-study"),
            ("$('#watchEditor').scrollIntoView({block:'center'})","readWatch().mode==='off'&&!readWatch().adapt&&!readWatch().exit && $('#watchLimits').hidden && $('#watchMode').options.length===7",""),
            ("$('#watchMode').value='tick'; $('#watchLimits').hidden=false;$('#watchExit').checked=true;$('#watchAdapt').checked=true;$('#watchCalls').value='25';$('#watchEditor').scrollIntoView({block:'center'})","readWatch().calls===25 && readWatch().adapt && readWatch().exit && readWatch().mode==='tick'&&$('#dialogContent').scrollWidth<=$('#dialogContent').clientWidth+1","watch-choices"),
            ("const before=S;S={...S,assistant:{...S.assistant,enabled:true},service:{...S.service,provider:'deepseek',calls:100,budget:1,reconnect:true},account:{...S.account,alias:'Mẫu',server:'Exness-MT5Trial14',equity:9750,connected:true,positions:[],orders:[]},frame_demo:{revision:'fake',current:1,approved:[],lot:.01,reasons:[],notes:{},choices:[1,5,15,30,60].map(minutes=>({minutes,examples:100,available:true,adaptive:true,stop:1.2,take:1.8}))}};approval();$('#panel [data-do=allFrames]').click();const w=readWatch();$('#planOptions').dataset.initial=String(!w.plans&&!w.backup_ai&&$('#planBackup').disabled);$('#planCheck').click();$('#planBackup').click();frameStatus();$('#planOptions').dataset.both=String(readWatch().plans&&readWatch().backup_ai);$('#planOptions').scrollIntoView({block:'center'});S=before","$('#planOptions').dataset.initial==='true'&&$('#planOptions').dataset.both==='true'&&$('#dialogContent').scrollWidth<=$('#dialogContent').clientWidth+1&&!S.safety.enabled","r23-options"),
            ("const before=S;S={...S,assistant:{...S.assistant,enabled:true},service:{...S.service,provider:'deepseek',calls:100,budget:1,reconnect:true},account:{...S.account,alias:'Mẫu',server:'Exness-MT5Trial14',equity:9750,connected:true,positions:[],orders:[]},frame_demo:{revision:'fake',current:1,approved:[],lot:.01,reasons:[],notes:{},choices:[1,5,15,30,60].map(minutes=>({minutes,examples:100,available:true,adaptive:true,stop:1.2,take:1.8}))}};approval();$('#panel [data-do=allFrames]').click();$('#planCheck').click();$('#planBackup').click();$('#planCheck').click();frameStatus();S=before","$('#planBackup').disabled&&!$('#planBackup').checked&&!readWatch().plans&&!readWatch().backup_ai",""),
            ("const old=S;S={...S,plans:{on:true,permitted:true,backup:true,backup_ready:false,ready:true,message:'Mẫu chờ tick',target:S.now+20,frames:[]}};const stub=document.createElement('div');stub.innerHTML=planLine();document.body.dataset.scoped=String(!!stub.querySelector('[data-do=planToggle][aria-checked=true]')&&stub.innerText.includes('Dự phòng'));S=old","document.body.dataset.scoped==='true'",""),
            ("const before=S;S={...S,account:{...S.account,alias:'Mẫu',server:'Exness-MT5Trial14',equity:9750,connected:true,positions:[],orders:[]},frame_demo:{revision:'fake',current:1,approved:[],lot:.01,reasons:[],notes:{},choices:[1,5,15,30,60].map((minutes,i)=>({minutes,examples:[104,124,84,2,19][i],available:true,adaptive:true,stop:1.2+i*.2,take:1.875+i*.3125}))}};approval();$('#panel [data-do=allFrames]').click();$('#chooseFrames input').click();frameStatus();const held=markedFrames().length===4;S.frame_demo.revision='other';frameStatus();$('#chooseStatus').dataset.held=String(held);S=before","$('#chooseStatus').dataset.held==='true' && $('#chooseStatus').innerText.includes('thay đổi') && !!$('#panel [data-do=approveFrames]:disabled')",""),
            ("const old=S;S={...S,viewed_minutes:1,frames:S.frames.map(f=>({...f,paper_only:f.minutes===1})),safety:{...S.safety,enabled:true,active:true,learning:true,paused:false},frame_demo:{approved:[5,15,30,60],practice:{1:{bars:14,closed:3,wins:1,losses:2,last:100,review:{at:90,state:'consistent',note:'Phân tích giả lập.'}}}}};quickControls();const held=!$('#tradeToggle').checked&&$('#frameStrip button').innerText.includes('AI · Lệnh ảo')&&progressNote().includes('2 lỗ')&&progressNote().includes('Phân tích giả lập.')&&all('#frameStrip button').filter(b=>b.innerText.includes('Demo bật')).length===4;S=old;quickControls();$('#chooseStatus').dataset.practice=String(held)","$('#chooseStatus').dataset.practice==='true'",""),
            ("const old=S;S={...S,account:null,frame_demo:null,safety:{...S.safety,enabled:true,active:false,paused:false,approved_frames:[1,5,15,30,60],link:'Chờ xác nhận'}};const testBar=document.createElement('div');testBar.innerHTML=frameBar(5);const wait=testBar.querySelectorAll('button').length===5&&[...testBar.querySelectorAll('button small')].every(b=>b.textContent==='Demo chờ');S.account={connected:true};S.frame_demo={approved:[5],diagnostics:{5:{style:'Thử M5',averages:['EMA 8','EMA 34'],score:.12,threshold:.36,reason:'Dưới ngưỡng',at:1}}};const line=insight({minutes:5,insight:{ema:'trên',rsi:53,atr:1}});S=old;$('#chooseStatus').dataset.link=String(wait&&line.includes('EMA 8, EMA 34')&&line.includes('Tham chiếu M5')&&line.includes('Dưới ngưỡng'))","$('#chooseStatus').dataset.link==='true'",""),
            ("const before=S;S={...S,account:{...S.account,alias:'Mẫu',server:'Exness-MT5Trial14',equity:9750,connected:true,positions:[],orders:[]},frame_demo:{revision:'fake',current:1,approved:[],lot:.01,reasons:[],notes:{},choices:[1,5,15,30,60].map((minutes,i)=>({minutes,examples:[104,124,84,2,19][i],available:true,adaptive:true,stop:1.2+i*.2,take:1.875+i*.3125}))}};S.viewed_minutes=30;S.safety={...before.safety,enabled:true,learning:true,active:true,paused:false};S.frame_demo.approved=[1,5,15,30,60];quickControls();const checked=$('#tradeToggle').checked&&all('#frameStrip button').every(b=>b.innerText.includes('Demo bật'));S=before;quickControls();$('#chooseStatus').dataset.test=String(checked)","$('#chooseStatus').dataset.test==='true' && !S.safety.enabled && !$('#tradeToggle').checked",""),
            ("const old=S.learning,a=S.account; S.account={server:'Exness-MT5Trial14',alias:'Mẫu',equity:9750,connected:true}; S.learning={lot:0.01,style:'Mẫu học',examples:104,reasons:['TraceGuard chưa sẵn sàng']};approval();S.learning=old;S.account=a","$('#panel').open && $('#panel').innerText.includes('Học trực tiếp trên Demo') && $('#panel').innerText.includes('TraceGuard chưa sẵn sàng') && !!$('#panel [data-do=learnDemo]:disabled') && !S.safety.enabled","learning-block"),
            ("const old=S.learning,a=S.account; S.account={server:'Exness-MT5Trial14',alias:'Mẫu',equity:9750,connected:true}; S.learning={lot:0.01,style:'Mẫu học',examples:104,reasons:[]};approval();S.learning=old;S.account=a","$('#panel').innerText.includes('104 giao dịch') && !!$('#panel [data-do=learnDemo]:enabled') && !$('#panel input') && !S.safety.enabled","learning-ready"),
            ("$('#panel [data-do=standardDemo]').click()","$('#dialogContent').innerText.includes('Ba giới hạn rủi ro')&&!S.safety.enabled",""),
            ("$('[data-do=guardGuide]').click()","!!$('[data-value=prepareGuard]')&&$('#dialogContent').innerText.includes('InpEnableDemo = false')","guard-guide"),
            ("hide(); $('[data-view=reports]').click()","S.view==='reports'&&$('#reports').innerText.includes('Sụt giảm')&&"+ok,"reports"),
            ("$('.desk-report').scrollIntoView({block:'center'})","$('.desk-report').innerText.includes('Thư viện công thức') && all('.desk-counts strong').length===4 && !S.reviews.some(x=>x.kind==='28C')","research-desk"),
            ("$('[data-do=reportFrame][data-minutes=\"30\"]').click()","$('#reports').innerText.includes('M30 · A') && S.viewed_minutes===1 && !S.safety.enabled","frame-report"),
            ("$('[data-period=month]').click()","S.report.period==='month'",""),
            ("$('[data-period=all]').click()","S.report.period==='all'",""),
            ("$('[data-view=activity]').click()","S.view==='activity'",""),
            ("","taskStatus({state:'running',id:1}).includes('ĐANG CHẠY') && taskStatus({state:'waiting',id:1}).includes('ĐANG CHỜ') && !taskStatus({state:'done',id:1})",""),
            ("inputMode('task'); $('#prompt').value='Thử nghiệm <b>mẫu riêng</b>'; submit()","S.tasks.some(t=>t.title.includes('mẫu riêng')) && $('#tasklist').innerText.includes('<b>mẫu riêng</b>') && $('#tasklist [data-do=manage] span')?.innerText==='ĐANG CHỜ'","task"),
            ("$('#tasklist [data-do=manage]').click()","S.tasks.some(t=>t.state==='paused'&&t.owner) && $('#tasklist [data-do=manage] span')?.innerText==='ĐANG DỪNG'","task-paused"),
            ("$('#tasklist [data-do=manage]').click()","S.tasks.some(t=>t.state==='queued'&&t.owner) && $('#tasklist [data-do=manage] span')?.innerText==='ĐANG CHỜ'",""),
            ("inputMode('ask'); $('#prompt').value='Nếu đóng bây giờ thì sao?'; submit()","S.messages.length>=2&&!S.safety.paused&&!S.safety.locks.length",""),
            ("(()=>{const prior=S; S={...S,chat_resting:true,history_open:false,messages:[]};conversation();const pass=$('#messages').innerText.includes('Hội thoại đã nghỉ')&&!$('#messages').innerText.includes('Nếu đóng');S=prior;conversation();window.restChecked=pass})()","window.restChecked&&$('#messages').innerText.includes('Nếu đóng')",""),
            ("$('#prompt').value='Bản nháp';$('#foldChat').click()","S.context_panel?.provider==='ollama'&&$('#composer').hidden&&$('#messages').hidden&&$('#tokens').offsetWidth===0&&$('#contextPanel').innerText.includes(S.service.model+' · API Ollama')&&$('#contextPanel').innerText.includes('0 GB')&&all('#contextPanel [data-lane]').length===11&&$('#contextPanel').scrollWidth<=$('#contextPanel').clientWidth+1","context-lanes"),
            ("(()=>{const old=S;const v=S.context_panel;const rows={...v.rows,watch:{active:true,tokens:478,heap:2048,bytes:1434,last:{tokens:355,stamp:S.now,window:{before:2147483648,peak:4294967296,end:3221225472,after:2147483648,samples:6,pid:321}}}};renderContexts({...v,rows,total:478,heap:2048,model:{stamp:S.now,bytes:68719476736,delta:100000000,seconds:10},process:{stamp:S.now,pid:321,physical:3221225472}});window.ctxLocal=$('[data-lane=watch]').innerText.includes('478')&&$('[data-lane=watch]').innerText.includes('355')&&$('.sharedModel').innerText.includes('64,00 GB')&&$('.ctxTrace').innerText.includes('4,00 GB')&&$('.ctxStamp').innerText.includes('478')&&$('#contextPanel').scrollWidth<=$('#contextPanel').clientWidth+1;window.ctxCloud=['deepseek','chatgpt'].every(provider=>{S={...old,service:{...old.service,provider}};renderContexts({...v,provider,rows});return !$('#contextPanel').innerText.includes('GB')&&$('[data-lane=watch]').innerText.includes('478')});S=old;renderContexts(v)})()","window.ctxLocal&&window.ctxCloud&&!$('[data-lane=watch]').innerText.includes('478')",""),
            ("""
            const pane=$('#contextPanel'),v=S.context_panel;
            const beforeLock=S;
            S={...S,safety:{...S.safety,locks:[{key:'quality',text:'Đang xác minh cờ tick'}]},recovery:false};
            approval();
            const locked=$('#dialogContent').innerText;
            hide();S=beforeLock;
            if(!locked.includes('Chưa thể bật Demo')||!locked.includes('Đang xác minh cờ tick')||locked.includes('Ba giới hạn rủi ro'))throw Error('Data lock dialog');
            renderContexts({...v,model:{bytes:8192,limit:4096,stamp:S.now,expires:S.now+15,unloaded:S.now-30,last_size:4096},short_idle:true});
            if(!$('.sharedModel').innerText.includes('dự kiến giữ')||!$('.sharedModel').innerText.includes('Mẫu cuối'))throw Error('Model expiry');
            const report=memoryWindow({pid:20,before:1,peak:3000000000,end:2,samples:1},21);
            if(!report.includes('Mẫu cũ')||!report.includes('từ đỉnh'))throw Error('Historical PID');
            if(!$('.sharedModel').innerText.includes('15 giây'))throw Error('Idle policy');
            const p={pid:21,physical:3072,stamp:S.now,start:S.now-5,base:4096,changes:{idle:-1536,research:512}};
            renderContexts({...v,process:p});
            $('.ctxBalance').open=true;
            renderContexts({...v,process:{...p,physical:3073,changes:{idle:-1535,research:512}}});
            if(!$('.ctxBalance').open||!$('.ctxBalance').innerText.includes('3.073 byte')||!$('.ctxBalance').innerText.includes('Nghiên cứu'))throw Error('Process accounting');
            renderContexts(v);
            pane.style.maxHeight='280px';
            const lane=()=>$('[data-lane=research]'), y=()=>lane().getBoundingClientRect().top-pane.getBoundingClientRect().top;
            pane.scrollTop=y()-48;
            const y0=y(),top=pane.scrollTop;
            const extra={tokens:33,stamp:S.now,window:{before:22,peak:26,end:23,after:23,pid:876,samples:4}};
            const withDetail={...v,stamp:v.stamp+2,rows:{...v.rows,entry:{...v.rows.entry,last:extra}}};
            renderContexts(withDetail);
            const y1=y();
            renderContexts(null);void pane.offsetHeight;
            renderContexts(withDetail);
            const y2=y();
            pane.scrollTop=pane.scrollHeight;
            renderContexts({...withDetail,rows:{...withDetail.rows,watch:{...v.rows.watch,last:extra}}});
            const gap=pane.scrollHeight-pane.scrollTop-pane.clientHeight;
            pane.style.maxHeight='';pane.scrollTop=0;renderContexts(v);
            if(top<=0||Math.abs(y0-y1)>1||Math.abs(y0-y2)>1||gap>1)throw Error('Scroll top / initial / inserted / restored / bottom gap: '+[top,y0,y1,y2,gap])
            ""","true",""),
            ("$('#foldChat').click()","!S.context_panel&&!$('#messages').hidden&&$('#contextPanel').hidden&&$('#prompt').value==='Bản nháp'&&$('#messages').innerText.includes('Nếu đóng')",""),
            ("$('#prompt').value='';$('[data-do=memory]').click()","S.history_open&&$('#panel').open&&$('#memory-list').innerText.includes('Nếu đóng')&&$('#mem-brief').innerText.includes('5 phút')","memory"),
            ("$('[data-do=note]').click();$('#noteText').value='Ưu tiên giải thích bằng tiếng Việt';$('[data-do=saveNote]').click()","S.memories.length===1 && S.memories[0].pinned && $('#mem-brief').innerText.includes('token') && $('#memory-list').innerText.includes('Ưu tiên')","note"),
            ("$('[data-do=shareNote][data-provider=openai]').click()","$('#panel').innerText.includes('OpenAI API')&&!!$('[data-action=share_note]')",""),
            ("$('[data-do=cancel]').click();memory();$('[data-tab=notes]').click()","!S.memories[0].share && $('#memory-list').innerText.includes('Chỉ trên Mac')",""),
            ("$('[data-do=shareNote][data-provider=claude]').click()","$('#panel').innerText.includes('Claude')&&!!$('[data-action=share_note]')",""),
            ("$('[data-do=cancel]').click();memory();$('[data-tab=notes]').click()","!S.memories[0].share && $('#memory-list').innerText.includes('Chỉ trên Mac')",""),
            ("$('[data-do=shareNote][data-provider=gemini]').click()","$('#panel').innerText.includes('Gemini')&&!!$('[data-action=share_note]')",""),
            ("$('[data-do=cancel]').click();memory();$('[data-tab=notes]').click()","!S.memories[0].share && $('#memory-list').innerText.includes('Chỉ trên Mac')",""),
            ("$('[data-do=shareNote][data-provider=chatgpt]').click()","$('#panel').innerText.includes('ChatGPT')&&!!$('[data-action=share_note]')",""),
            ("$('[data-do=cancel]').click();memory();$('[data-tab=notes]').click()","!S.memories[0].share && $('#memory-list').innerText.includes('Chỉ trên Mac')",""),
            ("$('[data-do=shareNote][data-provider=deepseek]').click()","$('#panel').innerText.includes('DeepSeek')&&!!$('[data-action=share_note]')",""),
            ("$('[data-do=cancel]').click();memory();$('[data-tab=notes]').click()","!S.memories[0].share && $('#memory-list').innerText.includes('Chỉ trên Mac')",""),
            ("$('#memory-list [data-do=pin]').click()","!S.memories[0].pinned",""),
            ("hide(); $('[data-do=chatHelp]').click()","$('#panel').open&&$('#panel').innerText.includes('Lệnh chat')",""),
            ("$('#panel [data-do=fillCommand]').click()","!$('#panel').open&&$('#prompt').value.startsWith('Trạng thái Demo')",""),
            ("hide(); $('#prompt').value='Tạm dừng giao dịch'; submit()","$('#panel').open&&!!$('[data-do=confirm]')&&!S.safety.paused",""),
            ("$('[data-do=confirm]').click()","S.safety.paused&&!$('#panel').open",""),
            ("$('[data-do=emergency]').click()","!S.safety.enabled&&S.safety.locks.some(l=>l.key==='emergency')","stop"),
            ("$('#filter').value='risk'; $('#filter').dispatchEvent(new Event('change'))","S.event_filter==='risk' && S.events.some(e=>e.kind==='danger') && S.events.every(e=>e.kind!=='task')",""),
            ("$('#filter').value='all'; $('#filter').dispatchEvent(new Event('change'))","S.event_filter==='all' && S.events.some(e=>e.kind==='task')",""),
            ("$('#alert [data-action=reset_stop]').click()","$('#panel').open&&!!$('[data-do=confirm]')",""),
            ("$('[data-do=confirm]').click()","!S.safety.locks.length && !S.safety.enabled",""),
            ("","innerWidth<=930 && "+ok,"small")
        ]
        if FileManager.default.fileExists(atPath:base.appendingPathComponent("full").path) {
            tests.remove(at:1)
            tests.insert(contentsOf:[
            ("$('#prompt').value='Đặt RR 2,35 và SL 1,5 ATR M5';submit()","$('#panel').open&&!!$('#panel [data-action=chat_profile]')&&$('#panel').innerText.includes('2,35')&&$('#panel').innerText.includes('1,5 ATR')",""),
            ("$('#panel [data-do=cancel]').click()","!$('#panel').open&&S.frames.find(f=>f.minutes===5).profile.rr!==2.35",""),

                ("$('#tokens').click()","$('#usageDetail')?.innerText.includes('200 token') && $('#usageDetail').innerText.includes('DeepSeek') && S.usage.cost>0","usage"),
                ("$('[data-action=reset_usage]').click()","!!$('[data-do=confirm]')&&$('#panel').innerText.includes('hạn mức ngày')",""),
                ("$('[data-do=confirm]').click()","!$('#panel').open && S.usage.tokens===0 && S.usage.today.deepseek.calls===1 && S.usage.today.deepseek.reserved>0",""),
                ("","S.info.bars>=1400 && S.trials.length>0 && !!$('[data-do=evidence]')","evidence-list"),
                ("document.querySelector('[data-ref='+JSON.stringify(S.trials[0].id)+']').click()","$('#panel').open&&$('#dialogContent').innerText.includes('So sánh trên')","study"),
                ("const orders=$('#dialogContent details[data-id=historic-orders]');orders.open=true; orders.querySelector('[data-do=replay]').click();$('#replay-0').scrollIntoView({block:'center'})","!$('#replay-0').hidden&&$('#replay-0').innerText.includes('Cắt lỗ gốc')&&$('#replay-0').innerText.includes('Phút dùng nến M1')&&$('#dialogContent').innerText.includes('lãi lỗ thả nổi')&&"+ok,"replay-detail"),
                ("$('#dialogContent [data-do=replay]').click()","$('#replay-0').hidden && $('#dialogContent [data-do=replay]').getAttribute('aria-expanded')==='false'",""),
                ("$('#dialogContent [data-page=\"1\"]').click()","$('#dialogContent details[data-id=historic-orders]').open&&!!$('#dialogContent [data-page=\"0\"]')",""),
                ("$('#dialogContent [data-page=\"0\"]').click()","$('#dialogContent details[data-id=historic-orders]').open&&!!$('#dialogContent [data-page=\"1\"]')",""),
                ("$('#hypotheses')?.scrollIntoView({block:'center'})","$('#hypotheses')?.innerText.includes('Tương quan với biến động giá') && $('#hypotheses').innerText.includes('0,12') && $('#hypotheses').innerText.includes('Mẫu không chồng lấn')","forecasts"),
                ("const p=$('#dialogContent details[data-id=input-profile]');p.open=true;p.scrollIntoView({block:'center'})","$('#dialogContent').innerText.includes('Đại lượng') && $('#dialogContent').innerText.includes('Cùng hướng') && $('#dialogContent').innerText.includes('Chưa trừ chi phí')","input-profile"),
                ("hide();const f=$('#timeline details[data-id^=diagnostic]');f.open=true","$('#timeline').innerText.includes('safeio.read_bytes')",""),
                ("dataPanel()","$('#dialogContent').innerText.includes('Chi tiết khoảng ngắt M1') && $('#dialogContent').innerText.includes('Đối chiếu tick với nến M1')",""),
                ("const gap=$('#dialogContent details');gap.open=true","S.reader_gap.seconds===33&&$('#dialogContent').innerText.includes('33 giây')&&feeNotice({connected:true}).includes('duyệt riêng')",""),
                ("$('#dialogContent details[data-id=next-test]').open=true","S.test_window.last>0 && S.test_window.needed===402 && S.test_window.remaining===402 && $('#dialogContent').innerText.includes('Mốc đã dùng') && $('#summary').innerText.includes('nến M1 mới')",""),
                ("all('#dialogContent details').forEach(d=>d.open=true);$('#dialogContent details:last-of-type').scrollIntoView({block:'center'})","$('#dialogContent').innerText.includes('Phút khớp') && $('#dialogContent').innerText.includes('Qua cuối tuần')","data-quality"),
                ("hide();$('[data-view=trades]').click()","S.orders.length>0 && !!$('[data-do=order]') && !!$('.capital-note')","orders"),
                ("$('[data-do=order]').click()","$('#panel').open && $('#dialogContent').innerText.includes('Cắt lỗ')","order"),
                ("orderDetail({...S.orders[0],preview:true})","$('#dialogContent').innerText.includes('Không tính vào bằng chứng')",""),
                ("const before=S;traceReceive({state:{...before,market_epoch:before.market_epoch+1}});traceReceive({state:before})","!$('#panel').open&&$('#toast').innerText.includes('đổi nguồn')",""),
                ("hide(); document.querySelectorAll('[data-do=order]')[1].click()","$('#panel').open && $('#dialogContent').innerText.includes('Đối chiếu với mô phỏng') && $('#dialogContent').innerText.includes('7,66') && $('#dialogContent').innerText.includes('Chốt lời')","demo-evidence"),
                ("orderDetail({...S.orders[1],analysis:{note:'Đã kiểm tra spread.',model:'Mẫu'},model_check:{result:{note:'Đo lại phí.',model:'Mẫu'},state:'done',at:1700000010}})","$('#dialogContent').innerText.includes('Phân tích trước lệnh') && $('#dialogContent').innerText.includes('Đo lại phí.') && !$('#dialogContent [data-do=reviewOutcome]')",""),
                ("const cases={n:2,wins:1,unknown:0,mean_r:.33};orderDetail({...S.orders[1],entry_check:{sample:{minutes:15,side:-1,training:{total:84,same_side:cases,adjusted:cases,stressed:cases,cost_multiple:2},indicators:{macd_atr:.1,macd_hist_atr:.02,band_z:1.5},feedback:{n:0}}}})","$('#dialogContent').innerText.includes('MACD / ATR') && $('#dialogContent').innerText.includes('84 giao dịch mô phỏng') && $('#dialogContent').innerText.includes('Mẫu Demo cùng hướng') && $('#dialogContent').innerText.includes('Chưa có mẫu phù hợp')",""),
                ("orderDetail({...S.orders[1],model_check:{state:'uncertain',basis:'mock'}})","$('#dialogContent').innerText.includes('Chưa nhận kết quả') && $('#dialogContent [data-do=reviewOutcome]').dataset.basis==='mock'",""),
                ("hide(); $('[data-view=reports]').click()","S.view==='reports'&&S.reviews.some(x=>x.kind==='4B')","research-report"),
                ("const m=$('#reports [data-id=memory-weights]'); m.open=true; m.scrollIntoView({block:'center'})","!!$('#reports [data-id=ticks-learn]') && !!$('#reports [data-id=case-audit]') && $('#reports').innerText.includes('Trí nhớ và độ tin cậy')","experience"),
                ("const old=S; S={...S,adaptation:{authorized:true,active:['5'],recent:[{minutes:5,state:'active',at:1767200000,old:1,new:6,stressed:4,wins:12,blocks:12},{minutes:15,state:'frozen',progress:130,need:1080,at:1767200000}]},tick_learning:{fresh:true,seen:700,scored:696,forecast:.54,supported:false,brier:.27,baseline:.25,gaps:1,ties:12}}; reportView(); S=old;const e=$('#reports [data-id=strategy-test]');e.open=true;e.scrollIntoView({block:'center'})","$('#reports [data-id=strategy-test]').textContent.includes('M5') && $('#reports [data-id=strategy-test]').textContent.includes('130 / 1.080') && $('#reports [data-id=ticks-learn]').textContent.includes('Chưa dùng dự báo hướng') && !$('#reports [data-id=ticks-learn]').textContent.includes('54%') && "+ok,"strategy-test"),
                ("const old=S;S={...S,study_lab:{\"matched\":16,\"open\":3,\"unknown\":2,\"stamp\":1798106334,\"criteria\":{\"closed\":4,\"mean_r\":0.22,\"mfe\":1.3,\"mae\":-0.62},\"paths\":2,\"models\":[{\"model\":\"ollama\",\"frames\":8,\"measured\":3,\"seconds\":5,\"approved\":1,\"avoided\":1,\"missed\":1,\"mean_r\":0.21}],\"windows\":{\"1\":{\"n\":4,\"mean_r\":0.1,\"wins\":2},\"7\":{\"n\":9,\"mean_r\":0.3,\"wins\":3},\"30\":{\"n\":12,\"mean_r\":0.34,\"wins\":8}},\"compare\":{\"r22\":{\"n\":3,\"gain\":0.125,\"supported\":false}},\"missed\":{\"competing\":{\"n\":6,\"wins\":4,\"mean_r\":0.06}},\"portfolio\":{\"limit\":1,\"cap\":10,\"suggested\":null,\"trials\":[{\"slots\":2,\"mix\":\"mixed\",\"n\":3,\"net\":0.7,\"peak\":6,\"stress\":2,\"same\":1,\"opposite\":1}]},\"history\":[],\"reading\":{\"rows\":[],\"counts\":{}},\"suggestions\":[\"Chờ dữ liệu mới.\"]}};reportView();const e=$('#reports [data-id=compare-shadow]');e.open=true;e.scrollIntoView({block:'center'});S=old","$('#reports [data-id=compare-shadow]').textContent.includes('R22.1')&&$('#reports [data-id=risk-shadow]').textContent.includes('một vị thế')&&$('#reports').textContent.includes('Cạnh tranh')&&document.body.scrollWidth<=innerWidth+1","r23-progress"),
                ("reportView()","!!$('#reports [data-id=strategy-test]') && !S.adaptation.authorized && $('#reports [data-id=strategy-test]').textContent.includes('Chưa cấp quyền')",""),
                ("const list=$('#reports [data-id=library-rows]');list.open=true;list.scrollIntoView({block:'center'})","S.workshop.rows.length===1 && S.scalping.versions===25 && $('#reports [data-id=library-rows]').innerText.includes('động lượng') && !S.reviews.some(x=>x.kind==='28C')","library"),
                ("$('#reports [data-id=library-rows] [data-do=evidence]').click()","$('#panel').open && $('#dialogContent').innerText.includes('Học tăng cường') && !$('#dialogContent [data-do=review]')","library-revision"),
                ("hide();send('evidence',{ref:S.scalping.ref})","$('#dialogContent').innerText.includes('Trễ giả định') && $('#dialogContent').innerText.includes('Thử nội bộ') && !$('#dialogContent [data-do=review]')","scalping"),
                ("hide();document.querySelector('#reports [data-ref='+JSON.stringify(S.model_comparison.ref)+']').click()","$('#panel').open&&$('#dialogContent').innerText.includes('Đối chiếu ba chế độ')","compare"),
                ("hide();send('evidence',{ref:S.reviews.find(x=>x.kind==='4B').id})","$('#panel').open && !!$('[data-do=review]')","proposal"),
                ("$('[data-value=reject_proposal]').click()","$('#panel').open && !!$('[data-do=confirm]') && $('#dialogContent').innerText.includes('Phạm vi')","proposal-confirm"),
                ("$('[data-do=confirm]').click()","!$('#panel').open&&S.reviews.find(x=>x.kind==='4B').state==='reject'&&!S.safety.enabled",""),
                ("hide();$('[data-view=activity]').click()","S.view==='activity'","")
            ],at:1)
        }
        if FileManager.default.fileExists(atPath:base.appendingPathComponent("review").path) {
            tests=[
                ("","typeof S==='object' && S.offline && !!S.offer && !S.safety.enabled",""),
                ("$('[data-view=trades]').click()","S.view==='trades'&&S.preflight.length>0",""),
                ("$('[data-do=approval]').click()","$('#panel').open&&!!$('#cap-position')&&$('[data-do=approve]').disabled&&"+ok,"review"),
                ("$('#dialogContent details').open=true","$('#dialogContent').innerText.includes('Bước khối lượng')","review-facts"),
                ("const p=$('#cap-position');p.value='0.01';p.dispatchEvent(new Event('input',{bubbles:true}))","$('#limit-result').innerText.includes('Tính lại') && $('#reviewed').disabled && !$('[data-do=simulate]').disabled",""),
                ("$('[data-do=simulate]').click()","$('#limit-result').innerText.includes('Không có khối lượng') && $('#reviewed').disabled && !S.safety.enabled",""),
                ("const f=$('#cap-position');f.value='5.25';$('#cap-total').value='12';$('#cap-daily').value='17';f.dispatchEvent(new Event('input',{bubbles:true}));$('[data-do=simulate]').click()","$('#limit-result').innerText.includes('Ròng sau thử bất lợi') && $('#limit-result').innerText.includes('Giảm từ đỉnh') && !$('#reviewed').disabled && !S.safety.enabled",""),
                ("$('#limit-result').scrollIntoView({block:'center'})","$('#limit-result').innerText.includes('Trong đó do khóa ngày') && $('[data-do=approve]').disabled && "+ok,"review-edited"),
                ("$('#reviewed').click();const f=$('#cap-position');f.value='15';f.dispatchEvent(new Event('input',{bubbles:true}))","!$('#reviewed').checked && $('#reviewed').disabled && $('[data-do=simulate]').disabled && $('#limit-result').innerText.includes('không được cao hơn')",""),
                ("$('[data-value=review_risk]').click()","!!$('[data-do=confirm]')&&$('#dialogContent').innerText.includes('Phiếu giới hạn')","review-confirm"),
                ("$('[data-do=confirm]').click()","!$('#panel').open&&S.offer.decision?.action==='review_risk'&&!S.safety.enabled",""),
                ("$('[data-do=approval]').click()","$('#cap-position').disabled&&!$('[data-do=approve]')&&$('#dialogContent').innerText.includes('nghiên cứu lại')",""),
                ("hide();$('[data-view=activity]').click()","S.view==='activity'&&S.tasks.some(t=>t.owner&&t.title.includes('ba trần'))&&"+ok,""),
                ("$('#summary').dispatchEvent(new WheelEvent('wheel',{deltaX:66,bubbles:true,cancelable:true}))","S.viewed_minutes===5 && S.frames.length===5 && $('#frameStrip button[aria-pressed=true] b')?.innerText==='M5' && !$('#tradeToggle').checked && !S.safety.enabled","five-frames"),
                ("$('[data-do=profile]').click()","$('#cfg-frame')?.value==='5'&&$('#frame').value==='5'&&$('#cfg-adaptive').checked","profile"),
                ("$('#cfg-rr').value='2,5';$('#panel').dispatchEvent(new WheelEvent('wheel',{deltaX:88,bubbles:true,cancelable:true}))","$('#cfg-frame').value==='15'&&!$('#cfg-rr').value",""),
                ("$('#configFrames button[data-minutes=\"5\"]').click()","$('#cfg-frame').value==='5' && $('#cfg-rr').value==='2,5'",""),
                ("$('#cfg-rr').value='2,5';$('#cfg-position').value=5;$('[data-do=profileSave]').click()","$('#cfg-error').innerText.includes('ba mức')",""),
                ("$('#cfg-stop').value='1.35';$('#cfg-total').value='9';$('#cfg-daily').value='20';$('[data-do=profileSave]').click()","!!$('[data-do=confirm]')&&$('#panel').innerText.includes('M5')&&$('#panel').innerText.includes('2,5')","profile-confirm"),
                ("$('[data-do=confirm]').click()","!$('#panel').open && S.profile.minutes===5 && S.profile.adaptive && S.profile.limits?.total===9 && $('#frame').value==='5' && S.test_window.frame==='M5' && !S.safety.enabled && !S.offer && !$('#tradeToggle').checked","profile-saved"),
                ("$('#frameStrip button:first-child').click()","S.viewed_minutes===1 && S.profile.rr==null && !S.profile.adaptive && !S.safety.enabled",""),
                ("$('#frameStrip button:nth-child(2)').click()","S.viewed_minutes===5 && S.profile.rr===2.5 && S.profile.limits.daily===20 && !S.safety.enabled && "+ok,"")
            ]
        }
        if FileManager.default.fileExists(atPath:base.appendingPathComponent("draft").path) {
            tests=[
                ("","typeof S==='object' && S.offline && S.tasks.length===6 && S.more_events && S.more_tasks && !S.safety.enabled",""),
                ("$('#tasklist [data-do=evidence]').click()","$('#panel').open && $('#dialogContent').innerText.includes('Phác thảo ban đầu') && $('#dialogContent').innerText.includes('Co hẹp biên độ') && $('#dialogContent').innerText.includes('Mã JavaScript dự kiến')","draft"),
                ("all('#dialogContent details').forEach(d=>d.open=true)","$('#dialogContent').innerText.includes('Chưa chạy mã.') && $('#dialogContent').innerText.includes('Bài đọc mẫu') && $('#dialogContent').innerText.includes('close-open')","draft-open"),
                ("hide();$('#timeline [data-do=evidence]').click()","$('#panel').open && $('#dialogContent').innerText.includes('Thử nghiệm nội bộ') && $('#dialogContent').innerText.includes('Phương pháp mẫu')","exploration"),
                ("const week=$('#dialogContent details[data-id=weekly]');week.open=true; week.scrollIntoView({block:'center'})","$('#dialogContent').innerText.includes('Tuần đủ dữ kiện') && $('#dialogContent').innerText.includes('Công thức và RL')","study-weeks"),
                ("hide();$('#tasklist [data-section=tasks][data-page=\"1\"]').click()","S.task_page===1 && S.tasks.length===4 && "+ok,""),
                ("$('#timeline [data-section=events][data-page=\"1\"]').click()","S.event_page===1 && !S.more_events",""),
                ("$('#filter').value='risk'; $('#filter').dispatchEvent(new Event('change'))","S.event_page===0 && !S.events.length && $('#timeline').innerText.includes('Chưa có sự kiện')",""),
                ("$('[data-view=reports]').click()","S.view==='reports' && S.report.ideas===1 && S.report.experiments===0 && !!$('#training-report')",""),
                ("$('#training-report details').open=true;$('#training-report').scrollIntoView({block:'center'})","$('#training-report').innerText.includes('1 chưa rõ') && $('#training-report').innerText.includes('-2,10') && $('#training-report').innerText.includes('Chưa kiểm chứng độc lập')","training"),
                ("$('#training-report [data-do=evidence]').click()","$('#panel').open && $('#dialogContent').innerText.includes('Thử nghiệm nội bộ') && !!$('#dialogContent details[data-id=weekly]')",""),
                ("hide();$('[data-view=activity]').click()","S.view==='activity'&&S.service.provider==='deepseek' && !S.assistant.enabled && !S.safety.enabled",""),
                ("$('[data-do=providers]').click()","$('#panel').open && $('#assistantRow button').getAttribute('aria-checked')==='false' && !$('#assistantRow button').disabled && !!$('#dayBudget')",""),
                ("const b=$('#dayBudget');window.budgetNode=b;b.value='0,';b.dispatchEvent(new Event('input',{bubbles:true}));$('#assistantRow button').click()","S.assistant.enabled && $('#assistantRow button').getAttribute('aria-checked')==='true' && $('#assistantRow button').innerText.includes('ĐANG BẬT') && $('#dayBudget')===window.budgetNode && $('#dayBudget').value==='0,' && S.service.provider==='deepseek' && !S.safety.enabled && "+ok,"assistant-on"),
                ("$('#assistantRow button').click()","!S.assistant.enabled && $('#assistantRow button').innerText.includes('ĐANG TẮT') && $('#dayBudget').value==='0,' && S.service.provider==='deepseek' && S.usage.tokens===0 && !S.safety.enabled","")
            ]
        }
        if !["full","draft","review"].contains(where:{ FileManager.default.fileExists(atPath:base.appendingPathComponent($0).path) }) {
            tests.insert(contentsOf:[
                ("$('#language').value='en';$('#language').dispatchEvent(new Event('change'))","document.documentElement.lang==='en' && $('#mode').previousElementSibling.contains($('#language')) && $('header .emergency').textContent.includes('Emergency stop') && !S.safety.enabled && "+ok,"activity-en"),
                ("S.monitor={environment:'real',server:'Fixture EU',alias:'ABCD1234',currency:'EUR',positions:2,orders:0,utc:S.now};overview();tradeView()","$('#tradeToggle').disabled && !$('#tradeToggle').checked && $('#summary [data-monitor]').innerText.includes('Real') && $('#trades').innerText.includes('ABCD1234') && !$('#trades [data-do=approval]')",""),
                ("S.monitor=null;overview()","!$('#summary [data-monitor]') && !$('#tradeToggle').disabled",""),
                ("$('#language').value='es';$('#language').dispatchEvent(new Event('change'))","$('header .emergency').textContent.includes('Parada urgente') && $('header .emergency').getBoundingClientRect().right<=innerWidth && !S.safety.enabled",""),
                ("$('#language').value='ja';$('#language').dispatchEvent(new Event('change'))","$('header .emergency').textContent.includes('緊急停止') && $('#language').value==='ja' && !S.safety.enabled",""),
                ("$('#language').value='zh-Hans';$('#language').dispatchEvent(new Event('change'))","$('header .emergency').textContent.includes('紧急停止') && $('#mode').textContent.includes('沙盒') && !S.safety.enabled",""),
                ("$('#language').value='vi';$('#language').dispatchEvent(new Event('change'))","$('header .emergency').textContent.includes('Dừng khẩn cấp') && !S.safety.enabled",""),
                ("$('#tradeToggle').click()","$('#panel').open && $('#panel').innerText.includes('Phê duyệt Demo') && !$('#tradeToggle').checked && !S.safety.enabled",""),
                ("hide();$('#runAI').click()","$('[data-do=confirm]')?.dataset.action==='research_off'",""),
                ("$('[data-do=confirm]').click()","!S.settings.research && $('#runAI span').innerText==='ĐANG DỪNG' && !S.safety.enabled","paused"),
                ("$('#runAI').click()","$('[data-do=confirm]')?.dataset.action==='research_on'",""),
                ("$('[data-do=confirm]').click()","S.settings.research && !S.safety.enabled && $('#runAI span').innerText==='ĐANG CHẠY'",""),
                ("S.local_models=null; S.service.effort='default'; cloudAction=''; $('[data-do=providers]').click()","$('#panel').open && cloudAction==='' && !cloudBusy","ai-picker"),
                ("$('#language').value='en';$('#language').dispatchEvent(new Event('change'))","$('#panel').open && $('#dialogContent').innerText.includes('Choose an AI model') && !S.safety.enabled && $('[data-do=chooseModel]').disabled","ai-picker-en"),
                ("$('#language').value='vi';$('#language').dispatchEvent(new Event('change'))","$('#dialogContent').innerText.includes('Chọn mô hình AI')",""),
                ("S.service.effort='off';S.local_models=[{name:S.service.model,size:19000000000,efforts:['off','low']},{name:'family/test:8b',size:5000000000,efforts:['on']}];providerOptions()","$('#reasoningChoice').value==='off' && !$('[data-do=chooseModel]').disabled",""),
                ("$('#modelChoice').value='family/test:8b';$('#modelChoice').dispatchEvent(new Event('change'));providerOptions()","$('#modelChoice').value==='family/test:8b' && all('#reasoningChoice option').map(x=>x.value).join(',')==='default,on' && S.service.model!=='family/test:8b'",""),
                ("const c=S.service; S.service={provider:'deepseek',model:'deepseek-v4-pro'};showCurrentProvider();S.service=c","$('#assistantRow')?.innerText.includes('Ollama hỗ trợ') && !S.assistant.enabled && $('#assistantRow button').getAttribute('aria-checked')==='false'","assistant-mac"),
                ("$('[data-provider=deepseek]').click()","$('#cloudNote')?.innerText.includes('Mẫu cách ly') && !!$('[data-method=key]') && !$('#providerOptions input[type=password]') && $('[data-do=chooseModel]').disabled && $('#modelChoice').options.length===2&&all('#reasoningChoice option').map(x=>x.value).join(',')==='default,off,low,high,max'","deepseek"),
                ("$('#dayBudget').value='3,5';$('#callLimit').value='10';$('#reasoningChoice').value='max';providerOptions()","$('#dayBudget').value==='3,5' && $('#callLimit').value==='10' && $('#reasoningChoice').value==='max'",""),
                ("const b=$('#dayBudget');window.savedBudget=b;b.value='3,';b.focus();b.setSelectionRange(2,2);b.dispatchEvent(new Event('input',{bubbles:true}));cloudReceive({cloudLoading:true});cloudReceive({cloud:{hasDeep:false,saved:[]}});const s=S;for(let i=0;i<18;i++) traceReceive({state:{...s,ai_busy:i%2===0}});traceReceive({state:s})","window.savedBudget===$('#dayBudget')&&document.activeElement===window.savedBudget&&window.savedBudget.selectionStart===2&&window.savedBudget.value==='3,'&&$('#callLimit').value==='10'&&$('#reasoningChoice').value==='max'",""),
                ("const s=S;traceReceive({state:{...s,market_epoch:s.market_epoch+1}});traceReceive({state:s});const b=$('#dayBudget');b.value='0,25';b.dispatchEvent(new Event('input',{bubbles:true}))","$('#panel').open && $('#dayBudget')===window.savedBudget && $('#draftHint')?.innerText.includes('0,25') && $('#retryAI').checked","ai-draft"),
                ("const i=$('#callLimit');i.value='';i.focus();i.dispatchEvent(new Event('input',{bubbles:true}));cloudReceive({cloudError:'Thử dữ liệu đến muộn'})","document.activeElement===$('#callLimit') && $('#callLimit').value==='' && $('#dayBudget').value==='0,25' && $('#cloudNote').innerText.includes('đến muộn')",""),
                ("$('#callLimit').value='500';$('#modelChoice').value='deepseek-v4-pro';$('#modelChoice').dispatchEvent(new Event('change'));$('#reasoningChoice').value='max';$('#retryAI').checked=false;$('[data-provider=ollama]').click();$('[data-provider=deepseek]').click()","$('#callLimit').value==='500' && $('#dayBudget').value==='0,25' && $('#modelChoice').value==='deepseek-v4-pro' && $('#reasoningChoice').value==='max' && !$('#retryAI').checked",""),
                ("$('[data-provider=openai]').click()","$('#modelChoice').value==='gpt-5.4-mini' && !!$('#dayBudget') && !$('#retryAI').checked && !$('#providerOptions [data-method=login]') && $('[data-do=chooseModel]').disabled","openai-api"),
                ("$('#dayBudget').value='2';$('[data-provider=claude]').click()","$('#modelChoice').value==='claude-sonnet-4-6' && !$('#dayBudget').value && !!$('[data-method=portal]') && $('#dialogContent').scrollWidth<=$('#dialogContent').clientWidth+1","claude-api"),
                ("$('[data-provider=gemini]').click();cloudReceive({cloud:{keys:{gemini:true},saved:[]}})","$('#modelChoice').value==='gemini-3.1-flash-lite' && !$('#providerOptions input[type=password]') && !$('#dayBudget').value && !$('[data-do=chooseModel]').disabled && $('#providerOptions').innerText.includes('Antigravity')","gemini-api"),
                ("$('[data-provider=openai]').click()","$('#dayBudget').value==='2' && $('[data-do=chooseModel]').disabled",""),
                ("$('[data-provider=chatgpt]').click()","$('[data-method=login]').innerText.includes('Continue with ChatGPT') && !!$('[data-method=usage]') && $('[data-do=chooseModel]').disabled","chatgpt"),
                ("cloudReceive({cloud:{hasDeep:false,saved:[{id:'qa',label:'ChatGPT 1',signedIn:true,canUse:true}],handle:'qa',models:[{slug:'test',name:'Mô hình mẫu'}]}})","$('#modelChoice')?.value==='test' && !$('[data-do=chooseModel]').disabled",""),
                ("$('[data-do=chooseModel]').click()","$('#cloudNote').innerText.includes('số nguyên') && S.service.provider==='ollama'",""),
                ("hide();$('#prompt').value='Vẫn giữ nội dung'","S.view==='activity' && $('#prompt').value.length>0","background-check")
            ],at:1)
        }
        DispatchQueue.main.asyncAfter(deadline:.now()+0.15){ self.step() }
    }

    private func backgroundCheck(_ h:TraceHost,_ remaining:Int) {
        guard remaining>0 else { failed("No engine response while hidden");return }
        DispatchQueue.main.asyncAfter(deadline:.now()+0.13) {
            guard h.lastState["view"] as? String=="trades" else { self.backgroundCheck(h,remaining-1);return }
            h.showMain()
            guard h.backgroundItem==nil,h.window.isVisible,h.child.isRunning else { self.failed("restore");return }
            self.tests.insert(contentsOf:[
                ("","S.view==='trades' && $('#prompt').value==='Vẫn giữ nội dung'",""),
                ("$('#prompt').value='';$('[data-view=activity]').click()","S.view==='activity'","")
            ],at:self.index)
            self.step()
        }
    }

    func step() {
        guard let h=host else { failed("No app");return }
        if index>=tests.count {
            // Exercise quitting just as fresh machine status is queued.
            h.send(h.machine())
            print("Native UI OK · \(index) checks · \(snapshots.count) snapshots")
            fflush(stdout)
            h.permitExit=true
            NSApp.terminate(nil)
            return
        }
        let (action,check,name)=tests[index]
        if name=="small" && retries==0 {
            h.window.setContentSize(NSSize(width:902,height:637))
        }
        let js="(()=>{"+(retries==0 ? action+";" : "")+"return Boolean("+check+");})()"
        h.web.evaluateJavaScript(js){value,error in
            if let err=error { let d=(err as NSError).userInfo["WKJavaScriptExceptionMessage"] as? String; self.failed("step \(self.index) "+(d ?? err.localizedDescription)); return }
            guard let ok=value as? Bool,ok else {
                self.retries+=1
                if self.retries>55 { self.failed("step \(self.index) "+check); return }
                DispatchQueue.main.asyncAfter(deadline:.now()+0.12){self.step()}
                return
            }
            self.retries=0
            self.index+=1
            if name=="background-check" {
                h.window.performClose(nil)
                guard !h.window.isVisible,h.backgroundItem != nil,h.child.isRunning,h.working != nil,h.awake==nil else { self.failed("window close");return }
                h.send(["op":"view","view":"trades"])
                self.backgroundCheck(h,20)
                return
            }
            if name.isEmpty { self.step(); return }
            DispatchQueue.main.asyncAfter(deadline:.now()+0.12){
                let conf=WKSnapshotConfiguration()
                conf.snapshotWidth=NSNumber(value:h.web.frame.width)
                h.web.takeSnapshot(with:conf){ image,error in
                    guard let img=image,let tiff=img.tiffRepresentation,
                          let rep=NSBitmapImageRep(data:tiff),let data=rep.representation(using:.png,properties:[:]) else {
                        self.failed("snapshot "+name);return
                    }
                    do { try data.write(to:self.base.appendingPathComponent(name+".png")); self.snapshots.append(name) }
                    catch { self.failed("Cannot write snapshot"); return }
                    self.step()
                }
            }
        }
    }
}
