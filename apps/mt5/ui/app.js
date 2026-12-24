
"use strict";
const $=s=>document.querySelector(s);
const all=s=>Array.from(document.querySelectorAll(s));
const icons={
 collapse:"M4 6h16M6 12l6 6 6-6",
 activity:"M3 4h18v13H9l-5 4v-4H3z M8 9h8 M8 13h5",
 trade:"M3 7h17l-4-4 M21 17H4l4 4 M20 7l-4 4 M4 17l4-4",
 report:"M5 3h10l4 4v14H5z M14 3v5h5 M9 12h6 M9 16h6",
 stop:"M7 3h10l4 4v10l-4 4H7l-4-4V7z M9 9h6v6H9z",
 spark:"M10 3l2.5 6.5L19 12l-6.5 2.5L10 21l-2.5-6.5L1 12l6.5-2.5z M19 2v5m-2.5-2.5h5 M20 16v4m-2-2h4",
 sliders:"M4 6h8m4 0h4M4 12h3m4 0h9M4 18h10m4 0h2 M12 4h4v4h-4z M7 10h4v4H7z M14 16h4v4h-4z",
 message:"M4 4h16v13H9l-5 4z M9 10h.1 M12 10h.1 M15 10h.1",
 history:"M3 11a9 9 0 1 1 2 7M3 5v6h5 M12 7v6l3 2",
 flask:"M9 3h6M10 3v6L4 19q-1 2 2 2h12q3 0 2-2L14 9V3 M8 14h8",
 up:"M12 20V4m-7 7 7-7 7 7",arrow:"M4 12h16m-7-7 7 7-7 7",
 arrowup:"M5 19 19 5 M7 5h12v12",close:"M6 6l12 12M18 6 6 18",
 info:"M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M12 11v5 M12 8h.01",
 ok:"M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M8 12l3 3 5-6",
 mt:"M3 4h18v13H3z M12 17v4m-5 0h10 M7 9h3m4 0h3M7 12h10",
 chip:"M5 5h14v14H5z M9 9h6v6H9z M9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3",
 shield:"M12 2l8 3v6q0 7-8 11-8-4-8-11V5z M9 12l2 2 4-5",
 play:"M7 4v16l13-8z",pause:"M7 5v14 M17 5v14",
 clock:"M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M12 6v6l4 2",
 book:"M12 6Q7 3 3 5v14q4-2 9 1 5-3 9-1V5q-4-2-9 1v14",
 inbox:"M3 15l4-10h10l4 10v5H3z M3 15h6l1 2h4l1-2h6"
};
function icon(name){return `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="${icons[name]||icons.info}"/></svg>`}
all("[data-icon]").forEach(i=>i.innerHTML=icon(i.dataset.icon));
const esc=s=>String(s??"").replace(/[&<>"']/g,x=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[x]));
function send(op,params={}){window.webkit.messageHandlers.trace.postMessage({op,...params,...(S?{market_epoch:S.market_epoch}:{})})}
const fmt=(val,n=2)=>typeof val==="number"?val.toLocaleString("vi-VN",{maximumFractionDigits:n}):"—";
const money=v=>typeof v==="number"?v.toLocaleString("vi-VN",{minimumFractionDigits:2,maximumFractionDigits:2}):"—";
const signed=v=>`<span class="num ${v>0?"positive":v<0?"negative":""}">${v>0?"+":""}${money(v)}</span>`;
const date=(t,full=false,utc=false)=>t?new Date(t*1000).toLocaleString("vi-VN",{...(full?{day:"2-digit",month:"2-digit",year:"numeric"}:{}),hour:"2-digit",minute:"2-digit",second:"2-digit",hour12:false,...(utc?{timeZone:"UTC"}:{})}):"—";
const badge=(s,c="")=>`<span class="badge ${c}">${esc(s)}</span>`;
const btn=(doer,title,extra="",cls="",ic="")=>`<button data-do="${doer}" class="${cls}" ${extra}>${ic?icon(ic):""}${esc(title)}</button>`;
const request=(action,title,cls="",ic="")=>btn("request",title,`data-action="${action}"`,cls,ic);
const evidence=(id,title="Xem bằng chứng")=>id?btn("evidence",title,`data-ref="${esc(id)}"`,"link"):"";
const kv=(pairs)=>`<dl>${pairs.map(([key,value])=>`<dt>${esc(key)}</dt><dd>${esc(value??"—")}</dd>`).join("")}</dl>`;
const empty=(title,text,logo="inbox")=>`<div class="panel empty"><div class="mark">${icon(logo)}</div><h3>${esc(title)}</h3><p>${esc(text)}</p></div>`;
const fold=(title,body,id="")=>`<details class="fold" data-id="${esc(id||title)}"><summary>${esc(title)}</summary><div>${body}</div></details>`;
const titled=(title,body)=>`<div class="section-heading"><h2>${esc(title)}</h2></div>${body}`;
const table=(cols,rows)=>`<div class="panel table-wrap"><table><thead><tr>${cols.map(x=>`<th>${esc(x)}</th>`).join("")}</tr></thead><tbody>${rows.join("")}</tbody></table></div>`;
const tr=cols=>`<tr>${cols.map(s=>`<td>${s}</td>`).join("")}</tr>`;
const para=s=>`<p>${esc(s)}</p>`;
const labelMap={queued:"Đang chờ",running:"Đang chạy",paused:"Đang dừng",waiting:"Chờ dữ liệu",review:"Cần xem lại",done:"Hoàn tất",cancelled:"Đã hủy",ready:"Sẵn sàng",open:"Đang mở",closed:"Đã đóng",unknown:"Chưa rõ",skipped:"Đứng ngoài",prepared:"Đã ghi ý định",accepted:"Đã nhận",rejected:"Bị từ chối",partial:"Khớp một phần",partial_final:"Khớp một phần",filled:"Đã khớp",tp:"Chốt lời",time:"Đến hạn",sl:"Cắt lỗ",reverse:"Đổi chiều",gap_or_swap:"Thiếu giá hoặc phí",unclear:"Chưa rõ thứ tự",horizon:"Đến hạn",research:"Nghiên cứu",qualified:"Qua lịch sử",retired:"Đã loại"};
const human=x=>labelMap[x]||x||"—";
let S,mode="ask",activeDialog="",lastModal="",toastTimer,fatal="",lastMessages="",modalRefresh=null;
function set(selector,html){
 const el=$(selector);
 if(el._value===html)return;
 const saved=Array.from(el.querySelectorAll("details[open]")).map(d=>d.dataset.id);
 el.innerHTML=html;el._value=html;
 el.querySelectorAll("details").forEach(d=>{if(saved.includes(d.dataset.id))d.open=true});
}
function toast(s){
 const el=$("#toast");el.textContent=s;el.hidden=false;
 clearTimeout(toastTimer);toastTimer=setTimeout(()=>el.hidden=true,5500);
}
function hide(){if($("#panel").open)$("#panel").close();activeDialog="";modalRefresh=null}
function modal(title,body,footer="",extra="",name="detail"){
 const d=$("#panel");activeDialog=name;d.className=extra;
 $("#dialogContent").innerHTML=`<div class="dialog-head"><h2>${esc(title)}</h2>${S.safety.enabled?btn("emergency","Dừng khẩn cấp","","emergency"):""}<button class="icon-btn" data-do="hide" aria-label="Đóng">${icon("close")}</button></div><div class="dialog-body">${body}</div>${footer?`<div class="dialog-foot">${footer}</div>`:""}`;
 if(!d.open)d.showModal();d.scrollTop=0;
}
function welcome(){
 return `<div class="welcome"><span class="hero">${icon("spark")}</span><h2>Anh muốn tìm hiểu điều gì?</h2>
 <p>Hỏi về một quyết định hoặc giao cho AI kiểm chứng một ý tưởng trên dữ liệu vàng.</p>
 ${["AI đang nghiên cứu điều gì?","So sánh hai cách quản lý vị thế","Tìm dấu hiệu đảo chiều sau biến động lớn"].map((x,i)=>
 `<button data-do="example" class="suggest" data-kind="${i?"task":"ask"}" data-text="${esc(x)}">${icon(i?"flask":"message")}${esc(x)}${icon("arrowup")}</button>`).join("")}</div>`
}

function pager(section,page,more){
 if(!page&&!more)return "";
 const go=(delta,label,ok)=>btn("page",label,`data-section="${section}" data-page="${page+delta}" ${ok?"":"disabled"}`);
 return `<div class="pager">${go(-1,"Trước",page)} Trang ${page+1} ${go(1,"Sau",more)}</div>`;
}
const frameName=m=>Number(m)===60?"H1":"M"+Number(m||1);
const apiCatalog={
 deepseek:{title:"DeepSeek",models:[["deepseek-flash","DeepSeek Flash"],["deepseek-v4-pro","DeepSeek V4 Pro"]],note:"Đăng nhập DeepSeek Platform để quản lý khóa. TRACE dùng API riêng với ứng dụng chat."},
 openai:{title:"OpenAI API",models:[["gpt-5.4-mini","GPT-5.4 mini"]],note:"Thanh toán riêng qua OpenAI Platform. Để dùng gói ChatGPT, chọn ChatGPT ở hàng trên."},
 claude:{title:"Claude",models:[["claude-sonnet-4-6","Claude Sonnet 4.6"]],note:"Đăng nhập Claude Platform để quản lý khóa. Gói Claude.ai cá nhân không cấp quyền API cho TRACE."},
 gemini:{title:"Gemini",models:[["gemini-3.1-flash-lite","Gemini 3.1 Flash-Lite"]],note:"Đăng nhập Google AI Studio để dùng Gemini API. Phiên Antigravity không chuyển sang TRACE. Google có thể dùng dữ liệu gói miễn phí để cải thiện sản phẩm."}
};
const isAPI=k=>Object.hasOwn(apiCatalog,k);
const humanService=v=>isAPI(v)?apiCatalog[v].title:({ollama:"Ollama",chatgpt:"ChatGPT"})[v]||"Chưa chọn";
const currentModel=()=>S.service.provider==="ollama"?S.service.model:humanService(S.service.provider);
const costText=n=>n>0&&n<0.000001?"<0,000001 USD":fmt(n||0,6)+" USD";
const numberInput=(id,label,value,example)=>`<label>${esc(label)}<input id="${id}" value="${esc(value??"")}" inputmode="decimal" autocomplete="off" maxlength="10" placeholder="${esc(example)}"></label>`;
const numberValue=id=>{
 const input=$("#"+id),v=input.value.trim();
 if(!v)return null;
 if(!/^(?:\d+([.,]\d{1,2})?|[.,]\d{1,2})$/.test(v)){input.focus();throw Error("Nhập số dương, tối đa hai chữ số thập phân.")}
 return Number(v.replace(",","."));
};
function currentFrame(minutes=S.viewed_minutes){
 return S.frames.find(x=>x.minutes===Number(minutes))||S.frames.find(x=>x.main);
}
function usesDemo(f){
 const x=S.frame_demo;
 const approved=x?.approved||S.safety.approved_frames;
 return Boolean(S.safety.enabled&&(x||approved?.length?approved.includes(f.minutes):f.main));
}
function demoFramesLabel(){
 return (S.frame_demo?.approved||S.safety.approved_frames)?.map(frameName).join(" · ")||frameName(S.profile.minutes);
}
function protectionText(c){
 const p=c.profile||c;
 const target=p.rr?"RR tối thiểu "+fmt(p.rr,2):"TP "+fmt(c.take,4)+" ATR";
 return "SL "+fmt(c.stop,4)+" ATR · "+target+" · "+(p.adaptive?"Tự điều chỉnh":"Giữ ban đầu");
}
function capsText(c){
 return c?["Mỗi lệnh "+money(c.position),"Tổng "+money(c.total),"Lỗ ngày "+money(c.daily)].join(" · ")+" USD":"";
}
function markedFrames(){
 return Array.from(document.querySelectorAll("#chooseFrames input:checked"),el=>Number(el.value));
}
const watchModes={off:"Tắt",auto:"Tự chọn thời điểm",tick:"Mỗi tick mới khi AI rảnh","5":"5 giây","10":"10 giây","30":"30 giây","60":"60 giây"};
const watchStatus={checking:"Đang phân tích",hold:"Giữ vị thế",uncertain:"Chưa rõ hướng",requested:"Đã đề nghị EA đóng sớm",advisory:"Chỉ ghi nhận",expired:"Hết hiệu lực",interrupted:"Bị ngắt",incomplete:"Chưa đủ dữ liệu",budget:"Chờ hạn mức",blocked:"Đã chặn"};
function watchEditor(){
 const c=S.oversight?.extras||{},mode=c.mode||"off",deep=S.service.provider==="deepseek";
 const modes=["off","auto","5","10","30","60","tick"].map(k=>`<option value="${k}" ${k===mode?"selected":""}>${esc(watchModes[k])}</option>`).join("");
 return `<div class="pad watch-editor" id="watchEditor">
 <h3>Quyền bổ sung của phiên</h3>
 <label class="retry-ai"><input id="autoLot" type="checkbox" ${S.frame_demo?.auto_lot?"checked":""} ${S.frame_demo?.size_ready?"":"disabled"}>AI tự tính lot theo rủi ro</label>
 <small class="sub">${S.frame_demo?.size_ready?"AI chọn tỷ lệ ngân sách sau khi nến đóng. TRACE tính lot theo SL, chi phí và ký quỹ. Không đủ lô nhỏ nhất thì bỏ qua. Tắt để dùng lô nhỏ nhất.":"Cần phiên học đang chạy và TraceGuard 23.11 để đổi cách tính lot."}</small>
 <div id="planOptions">
 ${deep?`<label class="retry-ai"><input id="planCheck" type="checkbox" ${c.plans?"checked":""}>DeepSeek lập kế hoạch trước khi đóng nến</label>
 <small class="sub">Có thể phát sinh thêm phí. Gộp các khung đóng cùng lúc trong một lượt. TRACE giữ lại ít nhất một lượt và 25% ngân sách ngày cho việc khác.</small>
 <small class="sub">Khi mất kết nối, Mac chỉ xét kế hoạch hợp lệ trong 15 giây đầu sau khi đóng nến. Tick phải xác nhận, vẫn kiểm tra EA, lịch USD, giá và rủi ro.</small>
 <label class="retry-ai"><input id="planBackup" type="checkbox" ${c.backup_ai?"checked":""} disabled>Cho phép Ollama lập kế hoạch dự phòng</label>
 <small id="backupHint" class="sub">Cần Tự kết nối và Ollama hỗ trợ. Mỗi phiên bản phải đạt kiểm tra riêng trên từng khung.</small>`:
 '<small class="sub">Lập kế hoạch trước chỉ có khi anh chọn DeepSeek.</small>'}
 </div>
 <label>AI chính xem lại khi có vị thế TRACE<select id="watchMode">${modes}</select></label>
 <div id="watchLimits" ${mode==="off"?"hidden":""}>
 <div class="two">${numberInput("watchCalls","Tối đa lượt / giờ",c.calls||Math.min(12,S.service.calls||12),"12")}
 ${isAPI(S.service.provider)?numberInput("watchUsd","Ngân sách riêng / ngày UTC · USD",c.usd||Math.min(.5,S.service.budget), "0,50"):""}</div>
 <label class="retry-ai"><input type="checkbox" id="watchExit" ${c.exit?"checked":""}>Cho phép đóng sớm nếu căn cứ vào lệnh mất hiệu lực</label>
 <small class="sub">Chỉ xét vị thế đã xác minh, tối đa một phân tích cùng lúc. Khi AI bận, dữ liệu mới nhất thay các tick chờ. Từng lượt có thể tính phí. Giữ lại ít nhất một lượt và 10% ngân sách ngày cho việc khác.</small>
 </div>
 <small class="sub" id="watchHelp">Mac phân tích từng tick MT5 đã nhận trong lúc nghiên cứu. Tắt suy luận bổ sung vẫn giữ TP/SL.</small>
 <label class="retry-ai"><input type="checkbox" id="watchAdapt" ${c.adapt?"checked":""}>Cho phép đổi và khôi phục chiến lược đã kiểm chứng</label>
 <small class="sub">Chỉ đổi trong khung anh chọn khi tài khoản trống. Giữ nguyên rủi ro, lô và quyền EA. Phương pháp thoát mới cần cả quyền đổi chiến lược, đóng sớm và tự điều chỉnh TP/SL.</small></div>`;
}
function readWatch(){
 const mode=$("#watchMode").value,on=mode!=="off",calls=on?numberValue("watchCalls"):0;
 const usd=on&&$("#watchUsd")?numberValue("watchUsd"):0;
 if(on&&(!Number.isInteger(calls)||calls<1||calls>Math.min(3600,S.service.calls||3600)))throw Error("Kiểm tra số lượt theo dõi mỗi giờ và giới hạn đã chọn.");
 if(on&&$("#watchUsd")&&(!(usd>=.01)||usd>S.service.budget))throw Error("Ngân sách riêng phải từ 0,01 USD và nằm trong hạn mức ngày.");
 const plans=Boolean($("#planCheck")?.checked),backup_ai=Boolean(plans&&$("#planBackup")?.checked&&!$("#planBackup").disabled);
 return {mode,calls,usd,exit:on&&$("#watchExit").checked,adapt:$("#watchAdapt").checked,plans,backup_ai};
}
function planLine(){
 const p=S.plans;
 if(!p?.permitted)return "";
 const label=!p.on?"Kế hoạch trước đang tắt":p.waiting?"Đang chờ tick xác nhận":p.ready?"Đã có kế hoạch trước":"Lập kế hoạch trước";
 const qualified=(p.frames||[]).filter(v=>v.qualified).map(v=>frameName(v.minutes)).join(", ");
 const status=p.backup?(!S.assistant?.enabled?"Ollama hỗ trợ đang tắt":qualified||"chưa đủ bằng chứng"):"chưa cấp quyền";
 const timing=p.ready?" · Hết hạn "+date(p.target+15):"";
 return `<div class="watch-line plan-line"><div><b>${esc(label)}</b>
 <small class="sub">${esc(p.message)}${esc(timing)}</small>
 <small class="sub">Dự phòng Ollama · ${esc(status)}</small></div>
 ${btn("planToggle",p.on?"ĐANG BẬT":"ĐANG TẮT",`role="switch" aria-label="Lập kế hoạch trước" aria-checked="${p.on}"`,p.on?"live":"")}</div>`;
}
function watchLine(){
 const w=S.oversight,c=w?.extras,t=S.tick_learning;
 if(!c)return "";
 const on=c.mode!=="off";
 const text=t?.seen?(t.fresh?"Đã theo dõi "+fmt(t.seen)+" tick trên Mac":t.backlog?"Đang đọc tiếp các tick":"Chờ giá mới"):"Chờ dữ liệu tick MT5";
 const detail=on?(w.on?(S.safety.protected?w.message:"Chờ vị thế TRACE."):"Đã tắt theo dõi bổ sung.") :S.plans?.on?"Đã bật lập kế hoạch. Tắt suy luận bổ sung khi giữ lệnh.":"AI chính chỉ xét tín hiệu và kết quả lệnh.";
 return `<div class="watch-line"><div><b>${esc(text)}</b>
 <small class="sub">${esc(detail)}${on?" · "+fmt(w.usage.hour)+"/"+fmt(c.calls)+" lượt AI xem lại vị thế trong giờ qua":""}</small></div>
 ${on?btn("watchToggle",w.on?"ĐANG BẬT":"ĐANG TẮT",`role="switch" aria-label="AI xem lại vị thế" aria-checked="${w.on}"`,w.on?"live":""):""}</div>`;
}
function watchFacts(r){
 const f=r.facts;
 return `<div class="watch-note"><b>${date(r.start,true)} · ${esc(watchStatus[r.state]||"Đang kiểm tra")}</b>
 <small class="sub">${frameName(f.minutes)} · Giá đi ${fmt(f.move_r,3)} R · Còn ${fmt(f.remaining_sl_r,3)} R đến SL · ${fmt(f.remaining_tp_r,3)} R đến TP</small>
 ${r.result?para(r.result.note):""}</div>`;
}
function frameStatus(){
 if(activeDialog!=="chooseFrames")return;
 const menu=S.frame_demo,box=$("#chooseFrames"),save=$('#panel [data-do="approveFrames"]');
 if(!box||!save)return;
 const changed=!menu||menu.revision!==box.dataset.revision;
 const pending=markedFrames();
 const issues=changed?["Thông tin khung đã thay đổi. Cập nhật trước khi duyệt."]:[...menu.reasons];
 const onlyPaper=!changed&&!pending.length&&menu.multi&&!S.safety.paused&&S.safety.enabled;
 if(onlyPaper){
  set("#chooseStatus",para("Tạm dừng mở Demo trên tất cả các khung. Giữ nguyên cấu hình đã duyệt để có thể tiếp tục. AI vẫn phân tích, nghiên cứu và học từ lệnh ảo khi được bật."));
  save.disabled=Boolean(fatal)||box.dataset.sending==="1";
  save.textContent="Tạm dừng mở lệnh Demo";
  return;
 }
 if(!changed&&!pending.length)issues.push("Chọn ít nhất một khung để bật Demo.");
 if(!changed&&pending.some(m=>!menu.choices.some(x=>x.minutes===m&&x.available)))issues.push("Chờ có mẫu học cho các khung đã chọn.");
 let sameExtras=true;
 if($("#watchMode")){
  $("#watchLimits").hidden=$("#watchMode").value==="off";
  const fallback=$("#planBackup");
  if(fallback){
   const ok=S.service.provider==="deepseek"&&S.service.reconnect&&S.assistant?.enabled;
   fallback.disabled=!ok||!$("#planCheck").checked;
   if(fallback.disabled)fallback.checked=false;
   $("#backupHint").textContent=(ok?"":"Cần bật Tự kết nối và Ollama hỗ trợ. ")+"Chỉ khi DeepSeek mất kết nối và Ollama đã đạt kiểm tra riêng cho chiến lược, khung và phiên bản. Chưa đủ mẫu thì đứng ngoài.";
  }
  try{
   const val=readWatch(),prev=S.oversight?.extras;
   sameExtras=prev?Object.keys(val).every(k=>val[k]===(prev[k]??false)):val.mode==="off"&&!val.adapt&&!val.plans;
  }catch(e){issues.push(e.message)}
 }
 const autoLot=!!$("#autoLot")?.checked;
 if(autoLot&&$("#planCheck")?.checked)issues.push("Tự tính lot cần AI xét sau khi đóng nến. Hãy tắt lập kế hoạch trước nếu chọn chế độ này.");
 const same=!changed&&autoLot===!!menu.auto_lot&&menu.multi&&!menu.upgrade&&sameExtras&&JSON.stringify(pending)===JSON.stringify(menu.approved);
 const status=issues.length?issues.map(para).join(""):same?"Đang giữ nguyên lựa chọn đã duyệt.":"Sẵn sàng để anh xem lại trên Mac.";
 set("#chooseStatus",status+(changed?btn("approval","Cập nhật","","link"):S.model.needs_owner?btn("providers","Chọn AI","","link"):""));
 save.disabled=Boolean(fatal)||Boolean(issues.length)||same||box.dataset.sending==="1";
 save.textContent=pending.length?"Duyệt "+pending.length+" khung":"Duyệt khung";
}
function chooseFrames(toggle=false,proposal=null){
 const x=S.frame_demo,s=S.safety,a=S.account,m=S.viewed_minutes;
 if(!x||!a)return;
 const draft=new Set(proposal?.draftFrames||x.approved);
 if(!draft.size)draft.add(m);
 else if(toggle&&!x.upgrade){
  if(draft.has(m))draft.delete(m);else draft.add(m);
 }
 const items=x.choices.map(c=>{
  const chosen=draft.has(c.minutes)&&c.available;
  const description=c.available?protectionText(c):"Chờ dữ liệu hoặc mẫu học phù hợp";
  const examples=c.available?fmt(c.examples)+" lệnh mô phỏng":"Chưa sẵn sàng";
  return `<label class="demo-choice"><input type="checkbox" value="${c.minutes}" aria-label="${frameName(c.minutes)}" ${chosen?"checked":""} ${c.available?"":"disabled"}>
    <b>${frameName(c.minutes)}</b><span>${esc(description)}${c.limits?"<small>"+esc(capsText(c.limits))+"</small>":""}</span>
    <small>${esc(examples)}</small></label>`;
 }).join("");
 const all=x.choices.length===5&&x.choices.every(c=>c.available);
 const body=`<div class="line"><h3>XAUUSD · ${esc(a.server)}</h3>${badge((x.auto_lot?"Lot theo AI":fmt(x.lot,4)+" lot")+" · Tiền ảo","live")}</div>
 ${para("AI phân tích, nghiên cứu và học trên cả 5 khung. Chỉ khung được chọn mới có thể mở lệnh MT5 Demo. Thay đổi có hiệu lực sau khi xác nhận. Tối đa một vị thế XAUUSD, luôn có TP và SL.")}
 ${x.upgrade?'<div class="pad"><b>Cần duyệt lại các khung</b>'+para("Phiên cũ và đỉnh vốn được giữ nguyên. TRACE chưa được mở lệnh mới trên bản này.")+'</div>':""}
 <div class="line"><b>Khung được phép vào lệnh</b>${btn("allFrames","Chọn cả 5 khung",all?"":"disabled","link")}</div>
 <div id="chooseFrames" data-revision="${esc(x.revision)}">${items}</div>
 ${watchEditor()}
 <div id="chooseStatus" class="pad" aria-live="polite"></div>
<small class="sub">ATR đo biến động trên từng khung. Khoảng thực tế còn tùy bước giá, chênh lệch mua bán và giới hạn của sàn. Tự điều chỉnh chỉ được siết SL.</small>
 ${kv([["Tài khoản",a.alias],["Vốn MT5",money(a.equity)+" USD"],["Mô hình",S.model.name||currentModel()],["Dừng khẩn cấp","Giảm 30% từ đỉnh"],...(s.enabled?[["Phiên hiện tại",s.session],["Mốc vốn",money(s.base)+" USD"],["Giới hạn chung",capsText(s.caps)]]:[])])}
 ${para("Mẫu học chỉ là mô phỏng, chưa được kiểm định độc lập. AI nhận thống kê cùng hướng, tách riêng với lịch sử lệnh Demo của TRACE. Mỗi lượt phân tích có thể tính phí trong hạn mức đã chọn.")}
 ${s.paused?para("Phiên đang dừng mở mới và vẫn dừng sau khi đổi khung."):""}
 ${fold("Kiểm tra bảo vệ",checks([]),"frame-checks")}`;
 const other=s.enabled?entryStatus(s):btn("standardDemo","Xem chế độ kiểm định","","bare");
 modal("Vào lệnh Demo",body,other+btn("hide","Đóng")+btn("approveFrames","Duyệt khung","disabled","primary"),"wide","chooseFrames");
 if(typeof proposal?.draftLot==="boolean"&&!$("#autoLot").disabled)$("#autoLot").checked=proposal.draftLot;
 if(proposal?.draftTick)$("#watchMode").value="tick";
 $("#chooseFrames").addEventListener("change",frameStatus);
 $("#watchEditor").addEventListener("change",frameStatus);
 $("#watchEditor").addEventListener("input",frameStatus);
 frameStatus();
}
function frameBar(minutes,dialog=false){
 return S.frames.map(f=>{
  const name=frameName(f.minutes),current=minutes===f.minutes,w=f.test_window;
  const mode=dialog?(f.profile.rr?"RR "+fmt(f.profile.rr):"Theo AI"):
    S.monitor?"Chỉ đọc":f.paper_only?(S.settings.research?"AI · Lệnh ảo":"Demo tắt"):usesDemo(f)?(S.frame_demo?.upgrade?"Chờ duyệt":S.safety.paused?"Demo dừng":S.safety.active&&!S.frame_demo?.blocked?.[f.minutes]?"Demo bật":"Demo chờ"):
    !S.settings.research?"Đã dừng":f.busy?"Nghiên cứu":!S.account?.fresh?"Chờ giá":
    f.proposed?"Có đề xuất":w.size<900?"Chờ nến":f.observation.active?"Lệnh ảo":"Quan sát";
  return `<button data-do="${dialog?"configFrame":"focusFrame"}" data-minutes="${f.minutes}" aria-pressed="${current}"
    title="${name} · ${esc(mode)}"><b>${name}</b><small>${esc(mode)}</small></button>`;
 }).join("");
}
let panDirection=0,framePending=false;
function selectFrame(minutes){
 if(framePending||S.viewed_minutes===minutes)return;
 framePending=true;
 panDirection=minutes>S.viewed_minutes?1:-1;
 send("frame_select",{minutes});
}
function shiftFrame(direction,dialog){
 if(!S||dialog&&activeDialog!=="profile"||!dialog&&$("#panel").open)return;
 const index=S.frames.findIndex(x=>x.minutes===(dialog?+$("#cfg-frame").value:S.viewed_minutes));
 const next=S.frames[(index+direction+S.frames.length)%S.frames.length].minutes;
 if(dialog)profileDialog(next);else selectFrame(next);
}
function attachSwipe(el,dialog){
 let amount=0,stamp=0,moved=false,origin=null;
 const allowed=()=>dialog?activeDialog==="profile":!$("#panel").open;
 el.addEventListener("wheel",e=>{
  if(!allowed()||e.ctrlKey||Math.abs(e.deltaX)<=Math.abs(e.deltaY)*1.35)return;
  e.preventDefault();
  const at=performance.now();
  if(at-stamp>195){amount=0;moved=false}
  stamp=at;
  if(moved)return;
  amount+=e.deltaX*(e.deltaMode?16:1);
  if(Math.abs(amount)>42){moved=true;shiftFrame(Math.sign(amount),dialog)}
 },{passive:false});
 el.addEventListener("pointerdown",e=>{
  if(!allowed()||!e.isPrimary||e.button!==0||e.target.closest("input,select,button,textarea,a,label"))return;
  origin={x:e.clientX,y:e.clientY,id:e.pointerId};
 });
 el.addEventListener("pointerup",e=>{
  if(!origin||e.pointerId!==origin.id)return;
  const dx=origin.x-e.clientX,dy=origin.y-e.clientY;
  origin=null;
  if(Math.abs(dx)>55&&Math.abs(dx)>Math.abs(dy)*1.6)shiftFrame(Math.sign(dx),dialog);
 });
 el.addEventListener("pointercancel",()=>{origin=null});
 el.addEventListener("keydown",e=>{
  if(!allowed()||e.target.closest("input,select,textarea")||!["ArrowLeft","ArrowRight"].includes(e.key))return;
  e.preventDefault();shiftFrame(e.key==="ArrowLeft"?-1:1,dialog);
 });
}
attachSwipe($("#summary"),false);
attachSwipe($("#frameStrip"),false);
attachSwipe($("#panel"),true);
function showFrames(){
 const focused=$("#frameStrip").contains(document.activeElement);
 set("#frameStrip",frameBar(S.viewed_minutes));
 if(focused)$('#frameStrip [aria-pressed="true"]').focus({preventScroll:true});
}
function insight(f){
 const x=f.insight;
 if(!x||!S.account?.connected)return "";
 const hint=x.ema==="bằng"?"bằng":("nằm "+x.ema);
 const d=S.frame_demo?.diagnostics?.[f.minutes];
 const baseline=`<div class="frame-data">Tham chiếu ${frameName(f.minutes)} · Giá đóng ${hint} EMA 20 · RSI 14 <b>${fmt(x.rsi,1)}</b> · ATR 14 <b>${fmt(x.atr,3)}</b></div>`;
 if(!d||S.frame_demo.upgrade||!usesDemo(f))return baseline;
 const ma=d.averages?.length?"MA trực tiếp · "+d.averages.join(", "):d.averages?"Không có MA trực tiếp trong công thức":"Chưa xác định được MA";
 const last=Number.isFinite(d.score)?`<br><small class="sub">Lần xét ${date(d.at)} · Điểm ${fmt(Math.abs(d.score)<.00005?0:d.score,4)} · Ngưỡng ±${fmt(d.threshold,4)} · ${esc(d.reason)}</small>`:"";
 return `<div class="frame-data"><b>${esc(d.style)}</b> · ${esc(ma)}${last}</div>`+baseline;
}
function runStatus(state,hint){
 return `<span>${esc(state)}</span><small>${esc(hint)}</small>`;
}
function taskBoundary(t){
 const b=t.boundary;
 if(!b)return "";
 const pending=b.through>=b.required?"Đã tới mốc, chờ lượt kiểm tra.":b.left>0?
   `Cần thêm khoảng ${fmt(b.left)} nến ${frameName(t.minutes)} đóng. `:"";
 return `<small class="boundary">Mẫu học đến ${date(b.through,true)} · Cần đến ${date(b.required,true)}. ${pending}</small>`;
}
function taskStatus(t){
 if(["done","cancelled"].includes(t.state))return "";
 if(fatal)return '<span class="run-state held">'+runStatus("MẤT KẾT NỐI","Chưa rõ trạng thái")+'</span>';
 const held=["paused","review"].includes(t.state);
 const state=held?(t.state==="review"?"CẦN XEM LẠI":"ĐANG DỪNG"):
    !S.settings.research?"ĐANG DỪNG":t.state==="running"?"ĐANG CHẠY":"ĐANG CHỜ";
 const hint=held?(t.state==="review"?"Bấm để thử lại":"Bấm để tiếp tục"):"Bấm để dừng";
 if(!S.settings.research&&!held)return `<span class="run-state held">${runStatus(state,"AI đang dừng")}</span>`;
 return `<button data-do="manage" class="run-state ${held?"held":t.state==="running"?"working":"queued"}"
   data-id="${t.id}" data-value="${held?"queued":"paused"}">${runStatus(state,!S.settings.research?"Bấm để xếp hàng":hint)}</button>`;
}
function entryStatus(s){
 const state=s.paused?"ĐANG DỪNG":s.active?"ĐANG CHẠY":"ĐANG CHỜ";
 const hint=s.paused?"Bấm để tiếp tục mở mới":"Bấm để dừng mở mới";
 return `<button data-do="request" data-action="${s.paused?"resume":"pause"}" class="run-state ${s.paused?"held":s.active?"working":"queued"}">
  ${runStatus(state,hint)}</button>`;
}
function quickControls(){
 const on=S.settings.research,permitted=usesDemo(currentFrame())&&!S.safety.paused&&!S.frame_demo?.upgrade;
 showFrames();
 const waiting=on&&Boolean(S.research_wait)&&!(S.machine?.light_cloud&&S.safety.active&&!S.model.checking);
 set("#runAI",fatal?runStatus("MẤT KẾT NỐI","Chưa rõ trạng thái"):runStatus(!on?"ĐANG DỪNG":waiting?"ĐANG CHỜ":"ĐANG CHẠY",on?"Bấm để dừng":"Bấm để chạy"));
 const run=$("#runAI");
 run.disabled=Boolean(fatal);run.className="run-state "+(!on||fatal?"held":waiting?"queued":"working");
 run.setAttribute("aria-pressed",String(on));
 run.title=fatal||S.research_wait||(on?"Dừng nghiên cứu và mở mới. Vẫn bảo vệ vị thế.":"Tiếp tục nghiên cứu. Giữ quyền giao dịch hiện có.");
 const check=$("#tradeToggle");
 check.disabled=Boolean(fatal)||(!S.frame_demo&&!currentFrame().main);
 check.parentElement.title=check.disabled?"Phiên Demo gắn với "+frameName(S.profile.minutes)+". Đổi khung xem không đổi quyền.":"Bật lần đầu cần duyệt trên Mac.";
 if(S.frame_demo)check.parentElement.title="Bỏ chọn và xác nhận để ngừng mở lệnh Demo. AI vẫn phân tích và học từ lệnh ảo. Chuyển thẻ chỉ thay đổi khung xem.";
 if(S.monitor){
  check.disabled=true;
  check.checked=false;
  check.parentElement.title="Chỉ đọc";
  check.parentElement.classList.remove("armed");
 }else{
  check.checked=permitted;
  check.parentElement.classList.toggle("armed",permitted);
 }
 const f=$("#frame");
 f.disabled=false;
 if(f.value!==String(S.viewed_minutes))f.value=String(S.viewed_minutes);
 const u=S.usage;
 const fees=S.service.provider==="chatgpt"?"Theo gói ChatGPT":u.cost||isAPI(S.service.provider)?"API ≈ "+costText(u.cost):"API 0 USD";
 $("#tokens").textContent="Mức sử dụng · "+fees+(u.pending?" · Đang gọi":u.unknown?" · Thiếu số liệu":"");
}
function progressNote(){
 const f=currentFrame(),w=f.test_window,v=f.preview,o=f.observation;
 if(f.paper_only){
  const v=S.frame_demo?.practice?.[f.minutes],r=v?.review;
  const states={checking:"Đang phân tích",consistent:"Đồng thuận",abstain:"Đứng ngoài",interrupted:"Gián đoạn",unavailable:"Chưa có kết quả"};
  return '<div class="pad"><strong>Sổ ảo B · '+frameName(f.minutes)+'</strong>'+
    (r?para("AI · "+date(r.at)+" · "+(states[r.state]||"Đã xét"))+(r.note?para(r.note):""):para("Chưa có tín hiệu ảo được AI xét."))+
    (v?para(fmt(v.bars)+" nến đã xét · "+fmt(v.closed)+" lệnh đã đóng có đủ chi phí · "+fmt(v.wins)+" lãi · "+fmt(v.losses)+" lỗ")+
    '<small>Lần xét gần nhất · '+date(v.last)+'</small>':para("Chờ nến đóng và công thức phù hợp."))+'</div>';
 }
 if(S.safety.learning&&usesDemo(f))return analysisProgress(f.minutes);
 if(!w||(!S.info.bars&&!v))return "";
 const label=w.last?"nến "+w.frame+" mới":"nến "+w.frame+" khởi tạo";
 const detail=w.ready?"Đủ nến để kiểm tra":S.info.conflicts?"Chờ đối chiếu":w.last?"Còn "+fmt(w.remaining)+" nến cho lần kiểm tra độc lập":"Cần lịch sử cho khung này";
 return `<div class="counts">
 <div><b>${fmt(w.available)}/${fmt(w.needed)} ${esc(label)}</b>
 <small>${esc(detail)}${w.last_close?" · Nến gần nhất đóng lúc "+date(w.last_close):""}</small></div>
 ${v?`<div><b>${fmt(v.n)}/${fmt(v.limit)} quyết định ảo</b> <span>${esc(f.paper_strategy)}</span>
 <small>${esc(o.reason)} ${o.deadline?(o.deadline>S.now?"Hạn theo dõi "+date(o.deadline)+". ":"Chờ đối chiếu tick. "):""}${o.last?"Lượt trước "+date(o.last)+(o.status==="skipped"?" · Đứng ngoài":""):""}</small></div>`:""}</div>`;
}
function profileFields(x){
 return [["Khung phân tích và vào lệnh",frameName(x.minutes)],["RR tối thiểu khi vào",x.rr==null?"Theo chiến lược":"1 ∶ "+fmt(x.rr)],
  ["Khoảng cắt lỗ",x.stop==null?"Theo chiến lược":fmt(x.stop)+" ATR"],["Bảo vệ",x.adaptive?"Tự điều chỉnh TP/SL":"Giữ TP/SL gốc"],
  ...[["Từng lệnh","position"],["Tổng đang mở","total"],["Lỗ ngày","daily"]].map(([name,k])=>[name,x.limits?money(x.limits[k])+" USD":"AI đề xuất, chờ duyệt"])];
}
let profileDrafts={};
function profileDialog(change){
 if(activeDialog==="profile"&&$("#cfg-frame")){
  profileDrafts[$("#cfg-frame").value]=Object.fromEntries(all("#panel input[id^=cfg-]").map(n=>[n.id,n.type==="checkbox"?n.checked:n.value]));
 }else profileDrafts={};
 const x=currentFrame(change||S.viewed_minutes).profile;
 modal("Cài đặt giao dịch",`<div class="line"><h3>Khung ${frameName(x.minutes)}</h3><select hidden id="cfg-frame" aria-label="Chọn khung">${$("#frame").innerHTML}</select></div>
 <div id="configFrames" class="frame-strip" role="group" aria-label="Cài đặt từng khung">${frameBar(x.minutes,true)}</div>
 <p>Chỉ lưu thay đổi của khung đang xem. Nến do TRACE tổng hợp từ M1 đã đóng của MT5. Đổi cấu hình cần kiểm chứng lại trước khi sử dụng. Vẫn giữ kết quả của từng lần thử.</p>
 ${S.account?.positions.length||S.account?.orders.length?'<p class="hint">Đang có vị thế hoặc lệnh chờ trên MT5. Anh vẫn xem được cài đặt. TRACE chỉ lưu thay đổi khi tài khoản trống và đã dừng mở mới.</p>':""}
 <div class="two fields">${numberInput("cfg-rr","RR tối thiểu · lợi nhuận / rủi ro",x.rr,"AI chọn · 0,1 đến 20")}
 ${numberInput("cfg-stop","Khoảng SL · số lần ATR",x.stop,"AI chọn · 0,5 đến 6")}</div>
 <p class="sub">Để trống RR hoặc SL để dùng thông số của phương pháp đang chọn cho khung này. RR bằng 2 nghĩa là mục tiêu lời ít nhất gấp đôi khoảng lỗ trước phí. ATR đo biên độ biến động.</p>
 <label class="confirmbox"><input type="checkbox" id="cfg-adaptive" ${x.adaptive?"checked":""}>Tự điều chỉnh TP/SL khi giá thay đổi</label>
 <p class="sub">Mọi lệnh phải có cả chốt lời và cắt lỗ. Khi bật, TRACE có thể dời mục tiêu cùng lúc siết cắt lỗ. Không nới cắt lỗ. Thay đổi còn tùy giá và quy định của sàn.</p>
 <h3>Trần rủi ro · USD</h3>
 <p>Khi để trống cả ba ô, chế độ học trực tiếp dùng lô nhỏ nhất trừ khi đã bật AI tự tính lot. Chế độ kiểm định sẽ chờ AI đề xuất ba trần để anh duyệt. Nếu tự đặt, hãy nhập đủ ba mức.</p>
 ${capitalNotice(S.account,S.safety)}
 <div class="three fields">${numberInput("cfg-position","Từng lệnh",x.limits?.position,"AI đề xuất")}
 ${numberInput("cfg-total","Tổng đang mở",x.limits?.total,"AI đề xuất")}
 ${numberInput("cfg-daily","Lỗ trong ngày",x.limits?.daily,"AI đề xuất")}</div>
 <p class="sub">Chế độ kiểm định yêu cầu duyệt các trần đã thử. Trượt giá và khoảng nhảy giá có thể làm lỗ thực tế vượt dự kiến.</p>
 <p class="hint" id="cfg-error" role="alert"></p>`,btn("hide","Hủy")+btn("profileSave","Kiểm tra và lưu","","primary"),"","profile");
 $("#cfg-frame").value=String(x.minutes);
 for(const [key,value] of Object.entries(profileDrafts[x.minutes]||{})){
  const el=$("#"+key);if(el.type==="checkbox")el.checked=value;else el.value=value;
 }
 $("#cfg-frame").addEventListener("change",e=>{const m=+e.target.value;e.target.value=x.minutes;profileDialog(m)});
}
function saveProfile(){
 try{
  const [position,total,daily]=["position","total","daily"].map(k=>numberValue("cfg-"+k));
  const rr=numberValue("cfg-rr"),stop=numberValue("cfg-stop");
  if(rr!=null&&(rr<.1||rr>20)||stop!=null&&(stop<.5||stop>6))throw Error("RR từ 0,1 đến 20 và SL từ 0,5 đến 6 ATR.");
  const limits=[position,total,daily].every(v=>v===null)?null:{position,total,daily};
  if(limits&&(![position,total,daily].every(v=>v>0&&v<S.account?.equity)||position>Math.min(total,daily)))throw Error("Nhập đủ ba mức dương và nhỏ hơn vốn thực hiện tại. Mỗi lệnh cần nằm trong tổng rủi ro và trần ngày.");
  send("request",{action:"profile",params:{minutes:+$("#cfg-frame").value,rr,stop,limits,adaptive:$("#cfg-adaptive").checked}});
 }catch(e){$("#cfg-error").textContent=e.message}
}
$("#frame").addEventListener("change",e=>{
 if(!S)return;
 selectFrame(+e.target.value);
});
$("#tradeToggle").addEventListener("change",e=>{
 if(!S)return;
 const s=S.safety;
 e.target.checked=Boolean(usesDemo(currentFrame())&&!s.paused&&!S.frame_demo?.upgrade);
 if(S.frame_demo&&!s.locks.length){chooseFrames(!s.paused);return}
 if(!s.enabled||s.locks.length&&s.paused){approval();return}
 send("request",{action:s.paused?"resume":"pause"});
});

function showUsage(){
 modal("Token và chi phí","<div id='usageDetail'></div>",btn("providers","Chọn AI")+request("reset_usage","Đặt lại bộ đếm token"),"wide","usage");
 refreshUsage();
}
function usageJobs(u){
 const names={chat:"Trò chuyện",bot:"Telegram",explore:"Thử công thức",study:"Nghiên cứu",idea:"Giả thuyết",probe:"Kiểm tra kết nối",compare:"Đối chứng",improve:"Cải tiến",entry:"Xét tín hiệu",practice:"Phân tích tín hiệu ảo",watch:"Theo dõi vị thế",outlook:"Kế hoạch trước",peer:"Phản biện kế hoạch",outcome:"Rút kinh nghiệm"};
 const rows=(u.by_job||[]).map(x=>{
  const side=x.kind.startsWith("assistant_"),name=names[x.kind.replace(/^assistant_/,"")]||"Khác";
  return tr([esc(name)+"<small>"+esc(humanService(x.provider))+(side?" hỗ trợ":"")+"</small>",fmt(x.counted)+" / "+fmt(x.calls),fmt(x.tokens),isAPI(x.provider)?esc(costText(x.cost)):"—",x.reserved?esc(costText(x.reserved)):"—"]);
 });
 return rows.length?fold("Chi phí theo công việc",table(["Công việc","Đã tính / lượt","Token","Ước tính","Giữ chỗ"],rows)+para("Token cục bộ tính riêng. Số token đó không quy đổi trực tiếp thành tiền tiết kiệm.")):"";
}
function refreshUsage(){
 if(activeDialog!=="usage"||!$("#usageDetail"))return;
 const u=S.usage,c=S.service;
 const top=`<h3>${fmt(u.tokens)} token · API ≈ ${esc(costText(u.cost))}</h3>
 <p>${u.since?"Từ "+date(u.since,true):"Từ khi bắt đầu đếm trên Mac này"}. Tính cả trò chuyện, nghiên cứu và kiểm tra mô hình.</p>`;
 const rows=u.by_model.map(x=>tr([
  esc(humanService(x.provider))+`<small>${esc(x.model)}</small>`,fmt(x.calls),fmt(x.input),fmt(x.output),
  x.provider==="deepseek"?fmt(x.hit)+(x.uncached_estimate?"*":""):"—",
  isAPI(x.provider)?"≈ "+esc(costText(x.amount)):x.provider==="chatgpt"?"Theo gói":"Cục bộ"]));
 const stats=rows.length?table(["Mô hình","Lượt","Vào","Ra","Trúng cache","Chi phí"],rows):para("Chưa ghi nhận lần gọi nào trong kỳ.");
 const caution=u.unknown+u.pending?`<p class="hint">${fmt(u.pending)} lượt đang chạy · ${fmt(u.unknown)} lượt chưa đủ số liệu. Tổng trên chưa tính token và chi phí chưa xác định.</p>`:"";
 const remaining=kv(Object.entries(u.today).filter(([k,t])=>t.calls||c.provider===k).flatMap(([k,t])=>{
  const selected=c.provider===k;
  const lines=[[humanService(k)+" · lượt",fmt(t.calls)+(selected?" / "+fmt(c.calls):"")]];
  if(isAPI(k))lines.push(["Ước tính kể cả khoản giữ chỗ",costText(t.reserved)+(selected?" / "+money(c.budget)+" USD":"")]);
  return lines;
 }));
 set("#usageDetail",top+stats+caution+usageJobs(u)+`<div class="pad"><h3>Hôm nay · ngày UTC</h3>${remaining}
 <small>Đặt lại chỉ xóa số hiển thị trong kỳ. Giới hạn ngày, khoản dự phòng cho lượt chưa rõ và hóa đơn vẫn giữ nguyên.</small></div>
 <p>Ước tính theo biểu giá API ${esc(u.revision)}. Chỉ DeepSeek áp dụng khung giờ. Khi thiếu dữ liệu cache (*), tính theo giá đầu vào đầy đủ. Chưa trừ ưu đãi ngày lễ. Đối chiếu với hóa đơn của nhà cung cấp.</p>
 <p>ChatGPT dùng hạn mức gói hoặc tín dụng. TRACE không quy đổi token của gói sang USD. ${cloudButton("usage","Quản lý mức sử dụng ChatGPT","","link")}</p>`);
}
// Keep input nodes mounted while account metadata and quotes are arriving.
let cloud={saved:[],hasDeep:false},cloudAction="",cloudBusy=false,cloudTab="",cloudHandle="",cloudModels=[];
let drafts=new Map(),draftSequence=0,pausedRender=false;
const cloudButton=(action,title,id="",cls="")=>btn("cloud",title,`data-method="${action}" data-account="${esc(id)}"`,cls);
function cloudSend(action,account){
 if(!["cancelLogin","usage"].includes(action))cloudAction=action;
 send("cloud",{action,account,provider:cloudTab});
}
function saveDraft(){
 const key=$("#providerOptions")?.dataset.tab;
 if(!key||(key==="ollama"&&!$("#modelChoice")))return;
 drafts.set(key,{calls:$("#callLimit")?.value,budget:$("#dayBudget")?.value,effort:$("#reasoningChoice")?.value,
   model:$("#modelChoice")?.value,retry:$("#retryAI")?.checked});
}
function checkDraft(){
 if(activeDialog!=="providers"||!$("#callLimit"))return;
 const id=++draftSequence;
 $("#draftHint").textContent="";
 send("cloud",{action:"draft",id,provider:cloudTab,count:$("#callLimit").value,amount:$("#dayBudget")?.value||""});
}
function assistantRow(){
 const a=S.assistant;
 if(!a)return "";
 const on=a.enabled,main=S.service.provider==="ollama";
 return `<div class="line setting"><div><b>Ollama hỗ trợ</b>
 <small class="sub">${esc(a.message)} · ${fmt(a.completed)} lượt · ${fmt(a.tokens)} token cục bộ</small></div>
 ${btn("assistant",on?"ĐANG BẬT":"ĐANG TẮT",`aria-label="Ollama hỗ trợ" role="switch" aria-checked="${on}" ${main&&!on?"disabled":""}`,on?"primary":"", "chip")}</div>
 <small class="sub">Qwen nghiên cứu trên Mac khi rảnh. Nếu anh duyệt kế hoạch trước, Qwen có thể phản biện độc lập. Lập kế hoạch dự phòng cần quyền riêng. Tắt hỗ trợ sẽ chuyển nhiệm vụ tiếp theo cho AI chính và có thể tính phí.</small>`;
}
function showProviders(){
 drafts=new Map();
 cloudTab=S.service.provider;
 modal("Chọn mô hình AI",`<div id="serviceTabs" class="switch" aria-label="Dịch vụ AI">
 <div><span>Máy Mac</span>${btn("providerTab","Ollama",'data-provider="ollama"')}
 <span>Đăng nhập</span>${btn("providerTab","ChatGPT",'data-provider="chatgpt"')}</div>
 <div><span>Khóa API</span>${Object.keys(apiCatalog).map(k=>btn("providerTab",humanService(k),`data-provider="${k}"`)).join("")}</div></div>
 <div class="pad" id="providerState"></div>
 <div id="assistantRow">${assistantRow()}</div>
 <div id="providerOptions"></div>
 <p role="status" class="hint" id="cloudNote"></p>
 <p class="sub">Thoát hẳn TRACE thì lần sau cần xác nhận lại dịch vụ ngoài. Chỉ chuyển mô hình khi đã hết lượt AI và an toàn để đổi.</p>`,
 btn("usage","Token và chi phí","","link")+btn("hide","Đóng")+btn("chooseModel","Sử dụng","","primary"),"","providers");
 providerOptions();
 if(cloudTab==="ollama")send("levels");
 else if(!cloudBusy)cloudSend("status","");
}
const effortNames={default:"Mặc định của mô hình",off:"Tắt",none:"Không suy luận",on:"Bật",minimal:"Tối thiểu",low:"Thấp",medium:"Trung bình",high:"Cao",xhigh:"Rất cao",max:"Tối đa"};
function reasoningMenu(prior){
 const el=$("#reasoningOptions");
 if(!el)return;
 const model=$("#modelChoice")?.value;
 const levels=cloudTab==="ollama"?(S.local_models?.find(m=>m.name===model)?.efforts||[]):cloudTab==="chatgpt"?(cloudModels.find(x=>x.slug===model)?.efforts||"").split(",").filter(Boolean):S.efforts[cloudTab]||[];
 const values=["default",...levels.filter(k=>Object.hasOwn(effortNames,k))];
 const previous=prior??(cloudTab===S.service.provider&&(!model||S.service.model===model)?S.service.effort:cloudTab==="chatgpt"?"default":"off");
 const selected=values.includes(previous)?previous:"default";
 const signature=JSON.stringify([cloudTab,model,values]);
 if(el.dataset.choices===signature)return;
 el.dataset.choices=signature;
 el.innerHTML=`<label class="model-choice">Mức suy luận<select id="reasoningChoice" ${levels.length?"":"disabled"}>
  ${values.map(k=>`<option value="${esc(k)}" ${k===selected?"selected":""}>${esc(effortNames[k])}${k==="default"?"":" · "+esc(k)}</option>`).join("")}
 </select></label><small class="sub">${levels.length?"Mức cao có thể tăng thời gian và token. Thay đổi có hiệu lực sau khi bấm Sử dụng.":"Chưa có danh sách mức suy luận cho mô hình này. TRACE dùng mặc định của nhà cung cấp."}</small>`;
}
function providerOptions(){
 if(activeDialog!=="providers"||!$("#providerOptions"))return;
 all("#serviceTabs button").forEach(b=>{
  b.classList.toggle("selected",cloudTab===b.dataset.provider);
  b.setAttribute("aria-pressed",String(cloudTab===b.dataset.provider));
 });
 const c=S.service,api=apiCatalog[cloudTab],tabActive=c.provider===cloudTab;
 saveDraft();
 const area=$("#providerOptions"),same=area.dataset.tab===cloudTab,draft=drafts.get(cloudTab)||{};
 const count=draft.calls??(tabActive?c.calls:""),budget=draft.budget??(tabActive?c.budget:"");
 const previous=draft.model||(tabActive?c.model:""),effort=draft.effort;
 const reconnect=draft.retry??(tabActive?c.reconnect??true:["deepseek","chatgpt"].includes(cloudTab));
 let enabled=true,options="";
 const select=models=>`<label class="model-choice">Mô hình<select id="modelChoice">${models.map(m=>`<option value="${esc(m.slug)}" ${m.slug===previous?"selected":""}>${esc(m.name)}</option>`).join("")}</select></label>`;
 if(cloudTab==="ollama"){
  const models=S.local_models||[];
  enabled=models.length>0;
  const list=models.map(m=>({slug:m.name,name:m.name+" · "+fmt(m.size/1e9,1)+" GB"}));
  if(previous&&!models.some(m=>m.name===previous)){
   list.unshift({slug:"",name:"Model không còn trên máy · Chọn lại"});
  }
  options=`<div class="line"><b>Trên máy Mac</b>${btn("localRefresh","Làm mới","","link")}</div>
   ${enabled?select(list):para(S.local_models?"Chưa thấy mô hình tạo văn bản cục bộ. Kiểm tra Ollama và làm mới.":"Đang đọc danh sách Ollama…")}
   <small class="sub">Dung lượng tệp model trên máy. TRACE chỉ dùng model tạo văn bản cục bộ, không tải thêm. Khi đổi model, tạm dừng mở lệnh và duyệt lại khung Demo cho model mới.</small>`;
 }else{
  if(api){
   enabled=cloud.keys?.[cloudTab]===true;
   options=`<div class="line setting"><b>${enabled?"Đã lưu khóa trên Mac":"Chưa có khóa API"}</b><span class="cluster">${cloudButton("key",enabled?"Thay khóa":"Nhập khóa API")}${enabled?cloudButton("remove","Xóa","","link"):""}</span></div>
    <p>${esc(api.note)} ${cloudButton("portal","Đăng nhập để lấy khóa ↗","","link")}</p>
    <small class="sub">Chỉ nhập khóa trong cửa sổ bảo mật của Mac. TRACE lưu vào Chuỗi khóa. Không nhập vào chat.</small>
    ${select(api.models.map(([slug,name])=>({slug,name})))}`;
  }else{
   const signed=cloud.saved.find(k=>k.id===cloudHandle&&k.signedIn&&k.canUse);
   enabled=Boolean(signed&&cloudModels.length);
   options=`<div class="line setting">${cloudButton("login","Continue with ChatGPT","","chatgpt-login")}${cloudButton("usage","Quản lý mức sử dụng","","link")}</div>
   <p>Đăng nhập trong trình duyệt chính thức. Cần gói ChatGPT đủ điều kiện và cấp quyền sử dụng gói. Chi phí tính theo hạn mức hoặc tín dụng ChatGPT.</p>
   ${cloud.saved.map(k=>`<div class="line setting"><div><b>${esc(k.label)}</b><small class="sub">${k.signedIn?k.canUse?"Có quyền dùng gói":"Thiếu quyền dùng gói":"Đã đăng xuất"}</small></div>
   <span class="cluster">${k.canUse?cloudButton("catalog",k.id===cloudHandle?"Làm mới danh sách":"Lấy mô hình",k.id):cloudButton("login","Đăng nhập lại",k.id)}
   ${k.signedIn?cloudButton("logout","Đăng xuất",k.id,"link"):""}</span></div>`).join("")}
   ${enabled?`<b>${esc(signed.label)}</b>${select(cloudModels)}`:""}`;
  }
 }
 showCurrentProvider();
 if(!same){
  ++draftSequence;
  area.dataset.tab=cloudTab;
  area.innerHTML='<div id="providerCatalog"></div><div id="reasoningOptions"></div>';
  if(cloudTab!=="ollama"){
   area.insertAdjacentHTML("beforeend",`<div class="two fields">${numberInput("callLimit","Lượt tối đa / ngày UTC",count,"1 đến 10.000")}
    ${api?numberInput("dayBudget","Ngân sách / ngày UTC · USD",budget,"0,01 đến 10.000"):""}</div>
    <small id="draftHint" class="sub" role="status"></small>
    <label class="retry-ai"><input id="retryAI" type="checkbox" ${reconnect?"checked":""}>Tự kết nối và gửi lại phân tích khi mạng gián đoạn</label>
    <small class="sub">Mỗi lần thử có thể tính phí và được kiểm tra hạn mức. TRACE giữ dự phòng khi chưa rõ phí. Nếu hết độ dài trả lời, TRACE bỏ kết quả dở và kiểm tra bằng lượt mới. Không gửi lại lệnh MT5.</small>
    <details class="fold" data-id="service-info"><summary>Dữ liệu và chi phí khi chạy nền</summary>
    <p>TRACE có thể gọi ${humanService(cloudTab)} khi chạy nền. Gửi câu hỏi, ghi chú đã duyệt, chủ đề, thống kê mẫu học, mã thử và các tỷ lệ ẩn danh để phân tích từng lệnh Demo. Giữ sổ lệnh, số tài khoản và giá gốc trên Mac. ${api?"Chi phí chỉ là ước tính.":""}</p></details>`);
   checkDraft();
  }
 }
 const catalog=$("#providerCatalog");
 const signature=JSON.stringify(cloudTab==="chatgpt"?[cloud.saved,cloudModels,cloudHandle]:cloudTab==="ollama"?[cloudTab,S.local_models]:[cloudTab,cloud.keys?.[cloudTab]]);
 if(catalog.dataset.key!==signature){
  catalog.innerHTML=options;
  catalog.dataset.key=signature;
  $("#modelChoice")?.addEventListener("change",()=>reasoningMenu());
 }
 reasoningMenu(effort);
 $("[data-do=chooseModel]").disabled=!enabled||cloudBusy;
 all("#providerOptions [data-do=cloud]").forEach(x=>x.disabled=cloudBusy&&x.dataset.method!=="usage");
 $("#cloudNote").innerHTML=cloudBusy?(cloudAction==="login"?"Đang chờ trình duyệt… "+cloudButton("cancelLogin","Hủy đăng nhập","","link"):"Đang xử lý…"):esc(cloud.note);
}
function showCurrentProvider(){
 if($("#assistantRow"))set("#assistantRow",assistantRow());
 const c=S.service;
 set("#providerState",`<b>Đang chọn · ${esc(humanService(c.provider))} / ${esc(c.model)} · ${esc(effortNames[c.effort]||effortNames.default)}</b><small class="sub">${esc(S.model.message)}${S.model.needs_owner&&S.safety.enabled&&!S.safety.paused&&!S.frame_demo?.upgrade?" · Tạm dừng mở lệnh ở Giao dịch trước khi xác nhận lại.":""}${S.ai_busy?" · Đang có lượt AI":""}</small>`);
}
function chooseModel(){
 const local=cloudTab==="ollama",api=apiCatalog[cloudTab];
 try{
  const calls=local?0:numberValue("callLimit"),budget=api?numberValue("dayBudget"):0;
  if(local&&!$("#modelChoice")?.value)throw Error("Chọn một mô hình có sẵn trên máy.");
  if(!local&&(!Number.isInteger(calls)||calls<1||calls>10000))throw Error("Nhập 1 đến 10.000 lượt, dùng số nguyên.");
  if(api&&(budget<.01||budget>10000))throw Error("Nhập ngân sách từ 0,01 đến 10.000 USD.");
  send("cloud",{action:"choose",provider:cloudTab,model:$("#modelChoice").value,account:cloudTab==="chatgpt"?cloudHandle:"",calls,budget,reconnect:local||$("#retryAI").checked,effort:$("#reasoningChoice").value});
 }catch(e){$("#cloudNote").textContent=e.message}
}
function cloudReceive(p){
 if(p.draftHint&&activeDialog==="providers"&&p.draftHint.id===draftSequence&&$("#draftHint")){
  $("#draftHint").textContent=p.draftHint.summary;
  return;
 }
 if(p.selectedModel){if(activeDialog==="providers")hide();toast("Đã chọn "+p.selectedModel);return}
 if(!p.cloudLoading&&!p.cloud&&!p.cloudError)return;
 cloudBusy=Boolean(p.cloudLoading);
 if(p.cloud){
  cloud=p.cloud;
  if(cloud.handle!==undefined){cloudHandle=cloud.handle;cloudModels=cloud.models||[]}
  if(!cloud.saved.some(k=>k.id===cloudHandle&&k.canUse)){cloudHandle="";cloudModels=[]}
 }
 if(p.cloudError)cloud.note=p.cloudError;
 if(activeDialog==="providers")providerOptions();
 else if(!cloudBusy&&cloud.note)toast(cloud.note);
}

function otherOffers(){
 if(!S.other_reviews.length)return "";
 return `<div class="review-callout"><p>Có đề xuất giới hạn Demo trên khung khác. Chọn để kiểm tra.</p>
  <div class="cluster">${S.other_reviews.map(x=>btn("focusFrame","Xem "+x.frame,`data-minutes="${x.minutes}"`)).join("")}</div></div>`;
}
function monitorCard(m){
 const reason=m.environment==="real"?"TRACE không giao dịch bằng tiền thật.":({
  switch:"Quyền Demo vẫn gắn với tài khoản đã duyệt.",
  symbol:"Chọn đúng XAUUSD trong Market Watch.",
  indicators:"MT5 chưa tính được chỉ báo.",
  quote:"Chưa có giá hai chiều."
 })[m.reason]||"Giao dịch Demo cần Exness USD và XAUUSD.";
 return `<section class="panel card" data-monitor><div class="line">
  <h2>MT5 · ${m.environment==="real"?"Real":"Demo"}</h2>${badge("Chỉ đọc","amber")}</div>
  ${para(reason)}${kv([["Máy chủ",m.server],["Tài khoản rút gọn",m.alias],["Tiền tệ",m.currency],
   ["Vị thế",fmt(m.positions)],["Lệnh chờ",fmt(m.orders)],["Cập nhật",date(m.utc,true)]])}
  ${S.safety.protection_warning?para(S.safety.protection_warning):""}</section>`;
}
function overview(){
 quickControls();
 const s=S.safety,a=S.account,connected=a?.connected,fresh=a?.fresh,locked=s.locks.length>0;
 const f=currentFrame();
 const task=S.current_task?.minutes===f.minutes?S.current_task:null;
 let title=locked?"Đang khóa mở vị thế mới":!S.settings.research?"AI đã dừng":S.research_wait?"Đang chờ để nghiên cứu":task?task.title:!connected?"Chờ dữ liệu từ MT5":!fresh?"Chờ báo giá mới":f.test_window.size<900?"Đang nhận lịch sử XAUUSD":"Đang theo dõi XAUUSD";
 let note=locked?s.locks.map(x=>x.text).join(" "):task?task.reason:!connected?S.market:
   S.current_task?"Đang theo dõi "+frameName(f.minutes)+". AI đang nghiên cứu "+frameName(S.current_task.minutes)+".":S.activity;
 if(!task&&!locked&&connected){
  if(S.checking)note="Đang kiểm tra lại nến và tick đã lưu. Tạm khóa mở vị thế mới.";
  else if(S.info.conflicts)note="Có dữ liệu MT5 chưa thống nhất. Cần đối chiếu trước khi kiểm chứng.";
  else if(!S.settings.research)note=f.observation.reason;
  else if(!S.model.ready)note=S.model.message;
 }
 const setup=!connected&&!locked;
 if(setup&&note.includes("TraceReader"))note="Trong MT5, mở Navigator → Services → TraceReader → Add Service rồi chọn Start nếu bộ đọc chưa chạy.";
 if(!locked&&S.research_wait)note=S.research_wait;
 if(setup&&S.mt5_setup&&(S.installing||!S.mt5_setup.startsWith("Đã kiểm tra")))note=S.mt5_setup;
 if(s.learning&&usesDemo(f)&&!locked&&S.settings.research){
  title=s.protected?"Đang bảo vệ vị thế Demo":s.paused?"Đã dừng mở lệnh Demo":S.model_reviews.entry?"AI đang phân tích tín hiệu":s.pending?"Đang chờ MT5 xác nhận":"Học trực tiếp trên Demo";
  const x=S.frame_demo,owner=x?frameName(x.current):frameName(S.profile.minutes);
  if(x?.upgrade)title="Chờ duyệt lại khung Demo";
  else if(s.protected||S.model_reviews.entry||s.pending)title+=" · "+owner;
  note=s.protected?"TraceGuard đã xác nhận TP và SL.":s.reasons[0]||x?.blocked?.[f.minutes]||x?.waiting||x?.notes?.[f.minutes]||"Đang chờ tín hiệu từ nến đã đóng. AI phân tích trước mỗi lệnh.";
 }
 if(!locked&&!s.link&&S.info.pending_flags&&S.info.pending_flags===S.info.conflicts&&S.quality.state==="ok"&&fresh&&S.settings.research){
  title="Đang đối chiếu cờ tick với nến M1";
  note="Giá mua và bán không đổi. Chờ nến đóng và đủ tick. Tạm chặn mở mới trong lúc kiểm tra.";
 }
 if(!locked&&s.link){
  title=connected?"Đang đối chiếu lại phiên Demo":"Đang kết nối lại MT5";
  note=s.link+" "+(s.paused?"Giữ tạm dừng theo yêu cầu của anh.":S.settings.research?"Tự tiếp tục xét tín hiệu khi đủ điều kiện.":"AI đang dừng.");
 }
 if(f.paper_only&&!locked&&connected&&!s.link&&S.settings.research&&!S.info.conflicts&&!S.checking){
  title="AI · Lệnh ảo · "+frameName(f.minutes);
  note="AI vẫn phân tích tín hiệu, nghiên cứu công thức và học từ lệnh ảo. Không mở lệnh MT5 Demo trên khung này."+(s.paused?" Đang tạm dừng mở Demo trên toàn bộ khung.":"");
 }
 let body=`<div class="focus ${locked?"danger":!fresh?"waiting":""}">
 <div class="line"><div class="kicker"><span class="dot"></span>${locked?"Khóa mở mới":!S.settings.research?"Đã dừng AI":f.paper_only?"AI · Lệnh ảo":S.research_wait?"Đang chờ":task?"Nghiên cứu":!fresh?"Chờ kết nối":s.active&&usesDemo(f)&&!S.frame_demo?.blocked?.[f.minutes]?"Đang giám sát":"Đang quan sát"}</div><small>XAUUSD · ${frameName(f.minutes)} · Exness Demo</small></div>
 <h2>${esc(title)}</h2>${para(note)}
 ${S.machine?.light_cloud&&S.settings.research&&S.research_wait&&S.research_wait!==note?para(S.research_wait):""}
 ${s.protection_warning?para(s.protection_warning):""}
 ${S.review?`<div class="review-callout">${para(S.review.title)} ${btn("approval","Xem để duyệt","","primary")}</div>`:""}
 ${otherOffers()}
 ${insight(f)}
 ${!f.paper_only&&f.minutes===S.panel?.minutes?panelInfo(S.panel):""}
 ${!f.paper_only&&S.frame_demo?.auto_lot?fold("AI tự tính lot · "+(S.frame_demo.size_ready?"Theo rủi ro":"Chờ EA 23.11"),
 para("AI chọn 1–100% ngân sách sau điều chỉnh, 0 khi đứng ngoài. Ngân sách gốc lấy mức thấp nhất giữa các trần còn lại và 1/30 khoảng vốn đến ngưỡng dừng khẩn cấp. Mẫu ít, chuỗi lỗ, biến động và chi phí có thể làm giảm ngân sách.")+
 para("Lot được làm tròn xuống theo bước sàn. Lỗ thực tế có thể vượt dự tính vì giá khớp. Xem phép tính từng lệnh trong Giao dịch."),"lot-info"):""}
 ${watchLine()}
 ${planLine()}
 ${progressNote()}
 ${outsideNotice(a,s)}
 <div class="cluster">${setup?btn("guide","Hướng dẫn kết nối","","","mt"):btn("data","Xem tình trạng","","","info")}
 ${s.locks.length===1&&s.locks[0].key==="emergency"&&!s.enabled?request("reset_stop","Gỡ dừng cục bộ","bare"):""}
 ${S.frame_demo&&!locked?btn("approval",S.frame_demo.upgrade?"Duyệt lại khung Demo":"Chọn khung Demo","",S.frame_demo.upgrade?"primary":""):""}
 ${s.enabled&&locked?btn("investigate","Điều tra sự cố"):""}</div></div>`;
 const conn=(ic,main,txt,cls)=>`<div class="connection"><span class="mark ${cls}">${icon(ic)}</span><div><b>${esc(main)}</b><small>${esc(txt)}</small></div></div>`;
 body+=`<div class="connections">${conn("chip",currentModel(),S.model.ready&&!S.model.checking&&S.service.provider==="ollama"?"Sẵn sàng":S.model.message,S.model.ready&&!S.model.checking?"live":"warn")}
 ${conn("mt","MetaTrader 5",connected?fresh?"Đã kết nối"+(S.ping_us>0?" · "+fmt(S.ping_us/1000,1)+" ms":""):"Chờ giá mới":"Chưa có tín hiệu",fresh?"live":"warn")}
 ${conn("shield","Giao dịch",f.paper_only?"AI · Lệnh ảo":!usesDemo(f)&&s.enabled?"Khung này chỉ quan sát":locked?"Đang khóa":S.frame_demo?.blocked?.[f.minutes]?"Chờ kiểm tra":s.active?(S.settings.manual?"Theo xác nhận":"Đang bật"):!s.enabled?"Chưa bật":s.paused?"Đang dừng":"Chờ kiểm tra",locked?"danger":s.active?"live":"")}</div>`;
 set("#summary",S.monitor?monitorCard(S.monitor):body);
 const taskRows=S.tasks.map(t=>`<div class="card panel task"><div class="line"><div class="task-source">${["done","cancelled"].includes(t.state)?badge(human(t.state)):""} ${t.owner?"Anh giao":t.origin==="starter"?"Chủ đề có sẵn":"AI đề xuất"} · ${frameName(t.minutes||1)} · <span title="Tiến độ các bước nghiên cứu của nhiệm vụ">Tiến độ ${fmt(t.progress)}%</span></div>
 ${taskStatus(t)}</div>
 <div class="title">${esc(t.title)}</div>${t.reason?`<small>${!S.settings.research&&["queued","waiting","running"].includes(t.state)?"Trước khi dừng · ":""}${esc(t.reason)}</small>`:""}${taskBoundary(t)}${evidence(t.ref)}</div>`);
 let tasks=(taskRows.length?titled("Nhiệm vụ",`<div class="stack">${taskRows.slice(0,2).join("")}${taskRows.length>2?fold("Các nhiệm vụ khác",`<div class="stack">${taskRows.slice(2).join("")}</div>`):""}</div>`):"");
 tasks+=pager("tasks",S.task_page,S.more_tasks);
 if(S.event_check){
   const c=S.event_check,v=c.event,b=c.stats;
   tasks+=`<article class="panel card"><h3>${c.allowed?"Đã có đối chứng riêng khi có tin":"Đứng ngoài khi có tin"}</h3>${para(c.reason||"Còn phải đáp ứng các điều kiện mở mới.")}
   ${c.cluster_end?para("Cụm tin USD dự kiến kết thúc lúc "+date(c.cluster_end,true)+" theo giờ Mac. TRACE sẽ kiểm tra lại lịch và các điều kiện mở lệnh."):""}
   ${fold("Bằng chứng · "+v.scope,para(v.titles.join(" · "))+kv([[v.calendar?"Giờ sự kiện":"Công bố",date(v.calendar?v.scheduled:v.published,true)],["AI biết lúc",date(v.seen??v.known,true)],["Mẫu riêng trước đó",b?.n??0],["Số ngày",b?.days??0],["Mẫu không rõ",b?.missing??0]]))}</article>`;
 }
 if(S.watching?.length)tasks+=`<div class="panel card">${fold("Ứng viên đang kiểm chứng · "+S.watching.length,
   para("Các quan sát nghiên cứu được tính riêng. Chỉ phương pháp đang chọn đi vào báo cáo hai sổ.")+
   S.watching.map(c=>`<article class="setting"><b>${esc(c.style)}</b><p>${fmt(c.n)} lượt · ${fmt(c.days)} ngày · ${fmt(c.missing)} chưa đủ bằng chứng</p>${evidence(c.id)}</article>`).join(""))}</div>`;
 set("#tasklist",tasks);
 const filter=S.event_filter,list=S.events;
 $("#filter").value=filter;
 const eventIcons={start:"play",market:"mt",research:"flask",idea:"spark",task:"book",trade:"trade",paper:"trade",source:"book",danger:"shield",recovery:"shield"};
 let news=S.papers.length?`<div class="panel card">${fold("Tin và tài liệu đã đọc",S.papers.map(n=>`<article class="setting"><b>${esc(n.title)}</b><p>${esc(n.publisher)} · Công bố ${date(n.published,true)} · Nhận ${date(n.known,true)}</p><div class="meta">${esc(n.url)}</div></article>`).join(""))}</div>`:"";
 set("#timeline",(list.map(e=>{
  const b=e.body,detail=b.hypothesis||b.title||b.result||b.reason||b.error||b.detail||(b.count?`${fmt(b.count)} mục${b.publisher?" · "+b.publisher:""}`:"");
  return `<article class="event"><span class="event-mark ${["danger","warning","failure"].includes(e.kind)?"negative":"positive"}">${icon(eventIcons[e.kind]||"info")}</span>
   <div class="event-body"><div class="line"><b>${esc(e.title)}</b><time title="${date(e.t,true)}">${date(e.t)}</time></div>${detail?para(detail):""}${b.where?fold("Vị trí cần kiểm tra",para([b.type,b.where].filter(Boolean).join(" · ")),"diagnostic-"+e.id):""}${evidence(e.ref)}</div></article>`;
 }).join("")||empty("Chưa có sự kiện","Các sự kiện phù hợp sẽ xuất hiện tại đây.","clock"))+pager("events",S.event_page,S.more_events)+(filter!=="risk"&&!S.event_page?news:""));
}
const laneLabels=[
 ["chat","Trò chuyện"],["watch","Theo dõi tick và vị thế"],["entry","Xét vào lệnh"],
 ["research","Nghiên cứu"],["outcome","Học từ lệnh đã đóng"],["feed","Đọc tài liệu"],
 ["plan","Lập kế hoạch"],["peer","Phản biện"],["compare","So sánh"],
 ["telegram","Telegram"],["probe","Kiểm tra AI"]
];
let folded=false,contextTimeout;
function foldChat(){
 folded=!folded;
 const button=$("#foldChat");
 button.setAttribute("aria-expanded",String(!folded));
 button.innerHTML=icon(folded?"message":"collapse")+(folded?"Mở chat":"Thu gọn");
 button.title=folded?"Mở lại cuộc trò chuyện":"Thu gọn chat và xem ngữ cảnh từng luồng";
 $("#chatTitle").textContent=folded?"Ngữ cảnh theo luồng":"Trò chuyện với AI";
 $("#messages").hidden=$("#composer").hidden=$(".meterbar").hidden=folded;
 $("#contextPanel").hidden=!folded;
 $("#contextPanel").classList.remove("ctxStale");
 clearTimeout(contextTimeout);
 set("#contextPanel",folded?para("Đang đọc ngữ cảnh…"):"");
 send("contextPanel",{open:folded});
}
const memoryUnit=2**30;
const processGB=n=>Number.isFinite(n)?money(n/memoryUnit)+" GB":"—";
const contextGB=n=>n?fmt(n/memoryUnit,10)+" GB":"0 GB";
function processBreakdown(p){
 if(!p?.changes)return "";
 const labels=new Map([...laneLabels,["idle","Giữa các yêu cầu"],["overlap","Nhiều yêu cầu cùng lúc"]]);
 const amount=n=>`<span title="${fmt(n)} byte">${n>0?"+":""}${fmt(n/memoryUnit,5)} GB</span>`;
 const lines=Object.entries(p.changes).map(([key,n])=>`<div class="line"><span>${labels.get(key)||"Khác"}</span>${amount(n)}</div>`).join("");
 return `<details class="ctxBalance" data-id="balance"><summary>Đối chiếu RAM từ ${date(p.start)}</summary>
 <div><div class="line"><b>Mốc đầu</b><b>${fmt(p.base/memoryUnit,5)} GB</b></div>
 ${lines}<div class="line"><b>Hiện tại</b><b>${fmt(p.physical/memoryUnit,5)} GB</b></div>
 <small>Mốc đầu cộng các thay đổi theo thời gian bằng số đo hiện tại. Mỗi khoảng chỉ tính một lần. Số âm là giảm. Các dòng cho biết lúc nào RAM thay đổi, kể cả hoạt động ngoài TRACE.</small>
 <small>${fmt(p.base)} ${p.physical>=p.base?"+":"−"} ${fmt(Math.abs(p.physical-p.base))} = ${fmt(p.physical)} byte</small></div></details>`;
}
function sharedModel(sample,process,total,shortIdle){
 const pressure={normal:"Bình thường",warning:"Cao",critical:"Rất cao"}[S.machine?.memory]||"Chưa rõ";
 const shift=sample?.seconds>=5?((sample.delta>0?"+":"")+fmt(sample.delta/memoryUnit,3)+" GB trong "+sample.seconds+" giây"):"Đang lấy mẫu";
 const note=sample?.bytes>0&&!total?"TRACE đã hết đầu vào. Model vẫn được nạp và có thể giữ bộ đệm.":"RAM của tiến trình và số đo model có phần trùng nhau.";
 return `<div class="sharedModel"><div class="line"><b>Ollama · macOS</b><strong>${processGB(process?.physical)}</strong></div>
 <small>${process?"Tiến trình lớn nhất · PID "+process.pid+" · "+date(process.stamp):"Chưa đo được tiến trình"} · Áp lực RAM · ${pressure}</small>
 <div class="line ctxModel"><b>${esc(S.service.model)} · API Ollama</b><b>${processGB(sample?.bytes)}</b></div>
 <small>${sample?shift+" · "+date(sample.stamp):"Chưa có số đo từ Ollama"}</small>
 <small>${sample?.bytes===0?"Ollama hiện không liệt kê model này trong các model đang nạp.":note}</small>
 ${sample?.limit&&sample.bytes>=sample.limit?`<small>Đã đến ngưỡng mềm ${processGB(sample.limit)}. ${shortIdle?"Lượt nghiên cứu tiếp theo sẽ yêu cầu giữ model 15 giây khi rảnh.":"Ưu tiên giữ model sẵn sàng cho phiên đang chạy."}</small>`:""}
 ${sample?.expires>sample?.stamp?`<small>Ollama dự kiến giữ model đến ${date(sample.expires)}. Yêu cầu mới có thể gia hạn.</small>`:""}
 ${sample?.unloaded?`<small>Model rời danh sách đang nạp · ${date(sample.unloaded)} · Mẫu cuối trước đó ${processGB(sample.last_size)}</small>`:""}</div>${processBreakdown(process)}`;
}
function memoryWindow(w,pid){
 if(!w)return "";
 const stop=w.after??w.end;
 const shift=stop-w.before;
 const values=[["Trước",w.before],["Đỉnh đo được",w.peak],["Khi xong",w.end],["Sau 2 giây",w.after]];
 return `<div class="ctxWindow">${values.map(([k,v])=>`<div><small>${k}</small><b>${processGB(v)}</b></div>`).join("")}</div>
 <small>${pid&&w.pid!==pid?"Mẫu cũ từ tiến trình khác":"Cả tiến trình"} · PID ${w.pid} · ${!w.overlap&&w.peak>stop?"Giảm "+processGB(w.peak-stop)+" từ đỉnh · ":""}${w.overlap?"Chạy chồng luồng, không quy riêng":(shift>0?"+":"")+fmt(shift/memoryUnit,4)+" GB so với trước"} · ${w.samples} mẫu giữa lượt</small>`;
}
// Keep the scroll container and the row under the reader in place, including
// when a completed call inserts a new measurement above the visible rows.
function patchContexts(pane,scope,html){
 if(pane.dataset.scope!==scope||!pane.querySelector(".ctxTable")){
  pane.dataset.scope=scope;
  set("#contextPanel",html);pane.scrollTop=0;return;
 }
 const top=pane.scrollTop;
 const atEnd=top>0&&pane.scrollHeight-pane.clientHeight-top<=1;
 const edge=pane.getBoundingClientRect().top+pane.querySelector("thead").offsetHeight;
 const anchor=top>0&&!atEnd&&pane.querySelector(".ctxTable").getBoundingClientRect().top<=edge&&Array.from(pane.querySelectorAll("tbody tr,.ctxHelp")).find(el=>el.getBoundingClientRect().top>=edge-1);
 const y=anchor&&anchor.getBoundingClientRect().top;
 const template=document.createElement("template");
 template.innerHTML=html;
 const next=template.content;
 function reconcile(parent,fresh){
  const key=n=>n.dataset.lane||n.dataset.trace||n.className;
  const previous=new Map(Array.from(parent.children,n=>[key(n),n]));
  let tail=null;
  for(const node of Array.from(fresh.children)){
   const cursor=previous.get(key(node));
   if(!cursor){parent.insertBefore(node,tail?tail.nextElementSibling:parent.firstElementChild);tail=node;continue}
   previous.delete(key(node));
   if(node.matches(".ctxTable"))reconcile(cursor.tBodies[0],node.tBodies[0]);
   else if(node.matches("details")){
    if(!cursor.firstElementChild.isEqualNode(node.firstElementChild))cursor.firstElementChild.textContent=node.firstElementChild.textContent;
    if(!cursor.lastElementChild.isEqualNode(node.lastElementChild))cursor.lastElementChild.replaceWith(node.lastElementChild);
   }else if(!cursor.isEqualNode(node)){
    cursor.className=node.className;
    cursor.replaceChildren(...node.childNodes);
   }
   tail=cursor;
  }
  for(const old of previous.values())old.remove()
 }
 reconcile(pane,next);
 pane._value=html;
 if(atEnd)pane.scrollTop=pane.scrollHeight;
 else if(anchor?.isConnected&&anchor.getBoundingClientRect().top!==y)pane.scrollTop+=anchor.getBoundingClientRect().top-y;
}
function renderContexts(view){
 if(!folded||S.view!=="activity")return;
 clearTimeout(contextTimeout);
 const target="#contextPanel",pane=$(target);
 const scope=JSON.stringify([S.service.provider,S.viewed_minutes,S.market_epoch]);
 const stale=()=>{
  if(pane.dataset.scope===scope&&pane.querySelector(".ctxTable"))pane.classList.add("ctxStale");
  else set(target,para("Đang đọc ngữ cảnh…"));
 };
 if(fatal){set(target,para("Đã mất kết nối với TRACE."));return}
 if(!view||view.provider!==S.service.provider||view.frame!==S.viewed_minutes){stale();return}
 pane.classList.remove("ctxStale");
 contextTimeout=setTimeout(stale,6000);
 const local=view.provider==="ollama";
 const rows=[...laneLabels,["shared","Văn bản chung"]].map(([lane,title])=>{
  const row=view.rows[lane];if(!row)return "";
  const note=lane==="shared"?"Đếm một lần":row.active?"Đang xử lý":row.resting?"Đã nén và nghỉ":row.compressed?"Đã rút gọn":row.tokens?"Đang giữ":
   row.ended?"Đã xong":lane==="watch"?"Tick xử lý trên Mac":lane==="feed"?"Không giữ hội thoại":"Không giữ";
  const last=row.last;
  const lastText=last?(last.estimated?"≈ ":"")+fmt(last.tokens):"—";
  const trail=local&&last?.window?`<tr class="ctxTrace" data-trace="trace-${lane}"><td colspan="3">${memoryWindow(last.window,view.process?.pid)}</td></tr>`:"";
  return `<tr data-lane="${lane}" class="${row.active?"inUse":""}"><th scope="row">${title}<small>${row.helper?"Ollama · ":""}${note}</small></th>
   <td title="${local?fmt(row.heap)+" byte đối tượng văn bản":""}">${row.tokens?"≈ "+fmt(row.tokens):"0"}${local?`<small>${contextGB(row.heap)}</small>`:""}</td>
   <td>${lastText}${last?`<small>${date(last.stamp)}</small>`:""}</td></tr>${trail}`;
 }).join("");
 patchContexts(pane,scope,`${local?sharedModel(view.model,view.process,view.total,view.short_idle):""}
 <div class="line ctxStamp"><b>Đầu vào TRACE · ${view.total?"≈ ":""}${fmt(view.total)} token</b><small>${frameName(view.frame)} · ${date(view.stamp)}</small></div>
 ${local?`<div class="ctxSum">Bộ nhớ văn bản TRACE · <b>${contextGB(view.heap)}</b> · ${fmt(view.heap)} byte</div>`:""}
 <table class="ctxTable"><thead><tr><th>Luồng</th><th>Đầu vào${local?" · văn bản":""}</th><th>Lượt gần nhất</th></tr></thead><tbody>${rows}</tbody></table>
 <div class="ctxHelp">Đầu vào gồm các yêu cầu hiện tại và ngữ cảnh chat sau nén. 0 nghĩa là TRACE không có đầu vào cần theo dõi. Lượt gần nhất là token đầu vào của lượt vừa xong, không cộng vào tổng. Dấu ≈ chỉ số ước tính.
 ${local?"Tổng GB theo luồng chỉ tính các đối tượng văn bản đầu vào trong TRACE, mỗi đối tượng tính một lần. Các mốc trước và sau là số đo cả tiến trình, gồm bộ đệm dùng chung. Không thể phân bổ chính xác RAM của MLX theo token. Dấu — là chưa có mẫu. 1 GB ở đây tính theo 2³⁰ byte như Activity Monitor.":"Chỉ tính ngữ cảnh TRACE đang giữ. Không đo bộ đệm trên máy chủ."}</div>`);
}
function chatHelp(){
 const m=frameName(S.viewed_minutes);
 const groups=[
  ["Xem và điều khiển Demo",["Trạng thái Demo "+m,"Bật vào lệnh Demo","Tắt vào lệnh Demo","Bật Demo cả 5 khung","Tắt Demo "+m,"Bật AI chọn lot","Tắt AI chọn lot","Quyền bổ sung"]],
  ["Lệnh mới · TP theo R, SL theo ATR",["Đặt RR 2 và SL 1,5 ATR "+m,"Đặt TP 2R "+m,"Đặt RR theo AI "+m,"Bật tự điều chỉnh TP/SL "+m,"Cài đặt giao dịch"]],
  ["Vị thế TRACE",["Bật theo dõi tick","Tắt theo dõi tick","Siết SL lệnh đang mở … và TP …","Đóng lệnh TRACE"]],
  ["AI và nghiên cứu",["Soạn lệnh ","Chọn AI","Bật nghiên cứu","Tắt nghiên cứu","Bật đọc tin","Tắt đọc tin","Bật Ollama hỗ trợ","Bật lập kế hoạch trước","Bật giữ máy thức"]]
 ];
 modal("Lệnh chat",para("Chọn mẫu để điền vào ô chat, sửa rồi gửi. Dùng “Soạn lệnh” kèm yêu cầu để AI viết bản nháp. Thao tác nhạy cảm cần anh xác nhận.")+
 groups.map(([label,items])=>`<h3>${esc(label)}</h3><div class="cluster">${items.map(v=>btn("fillCommand",v,`data-text="${esc(v)}"`,"suggest")).join("")}</div>`).join("")+
 para("Khi đổi cấu hình, TRACE tạm dừng mở mới và giữ mốc vốn. Với lệnh đang mở, nhập giá cụ thể. Chỉ đổi TP cùng lúc siết SL. Nút dừng khẩn cấp luôn hoạt động riêng."),btn("hide","Đóng"));
}
function draftButton(m){
 const prefix="Bản nháp chưa thực hiện · ";
 return m.role==="ai"&&m.text.startsWith(prefix)?btn("fillCommand","Xem và sửa",`data-text="${esc(m.text.slice(prefix.length))}"`,"suggest"):"";
}
function conversation(){
 if(folded)renderContexts(S.context_panel);
 set("#model",`<span class="dot ${S.model.ready&&!S.model.checking?"good":"wait"}"></span> ${esc(S.service.provider==="ollama"?S.service.model:currentModel()+" · "+S.service.model)}`);
 const area=$("#messages"),bottom=area.scrollHeight-area.scrollTop-area.clientHeight<60;
 if(!S.query&&!S.history_open){
  const sleeping=S.chat_resting?`<div class="welcome"><span class="hero">${icon("history")}</span>
   <h2>Hội thoại đã nghỉ</h2><p>Đã nén và lưu lịch sử trên Mac sau 5 phút. Anh có thể bắt đầu câu hỏi mới.</p>
   ${btn("memory","Xem lịch sử","","suggest")}
   ${S.service.provider==="ollama"?'<button class="suggest" data-do="example" data-kind="ask" data-text="Đọc lại tin nhắn trước về ">Đọc lại theo chủ đề</button>':""}</div>`:"";
  const markup=sleeping||S.messages.map(m=>`<div class="message ${m.role==="ai"?"ai":"owner"}">${m.role==="ai"?`<small>${icon("spark")} TRACE · ${date(m.t)}</small>`:""}${esc(m.text)}${draftButton(m)}</div>`).join("")||welcome();
  const extra=S.chat_busy?`<div class="message ai"><small>${icon("spark")} AI đang trả lời…</small></div>`:"";
  if(markup+extra!==lastMessages){
   set("#messages",markup+extra);
   if(!lastMessages||bottom||S.chat_busy)area.scrollTop=area.scrollHeight;
   lastMessages=markup+extra;
  }
 }
 if(activeDialog==="memory"&&$("#memory-list"))memoryItems();
}
function feeNotice(a){
 return a?.connected&&!S.observed?para("Chưa có mẫu phí mở và đóng trên tài khoản này. Sổ ảo tạm dùng ước tính. Nếu cần lệnh thử trên Demo để đối chiếu phí, anh sẽ duyệt riêng trước khi gửi."):"";
}
function dataPanel(){
 if(S.monitor)return modal("MetaTrader 5",monitorCard(S.monitor));
 const a=S.account,k=S.info,q=S.quality,b=k.breaks,z=k.tick_quality,w=S.test_window,g=S.reader_gap;
 modal("Kết nối và chất lượng dữ liệu",`<h3>MT5 Exness Demo</h3>${para(S.market+" "+S.guard)}
 ${kv([["Máy chủ",a?.server],["Tài khoản rút gọn",a?.alias],["Loại tài khoản",a?.mode==="hedging"?"Tách vị thế":a?"Gộp vị thế":null],
 ["Mã giao dịch",a?.symbol],["Bản MT5",a?.build],["Khối lượng tối thiểu",fmt(a?.minimum,4)],["Bước khối lượng",fmt(a?.step,4)],
 ["Nến M1 đã đóng",fmt(k.bars)],["Tick từ MT5",fmt(k.ticks)],["Nến đầu · giờ sàn",date(k.first,true,true)],
 ["Nến cuối · giờ sàn",date(k.last,true,true)],["Khoảng ngắt trên một phút",fmt(k.gaps)],["Khác biệt chưa giải quyết",fmt(k.conflicts)],
 ...(k.reviewed_flags?[["Khác cờ kỹ thuật · giá và nến M1 khớp",fmt(k.reviewed_flags)]]:[]),
 ["RSI, EMA, ATR",({ok:"Khớp mẫu",short:"Chưa đủ mẫu",mismatch:"Có khác biệt"})[q.state]||"Chưa kiểm tra"],
 ["Vị thế đã đối chiếu phí",S.observed?fmt(S.observed.receipts):"Chưa đủ bằng chứng"],["Phí cao nhất mỗi lot",S.observed?money(S.observed.roundtrip_per_lot)+" USD":"—"],["Số nến đối chiếu",fmt(q.n)],["Sai số lớn nhất",q.max_error?.map(x=>fmt(x,8)).join(" · ")],
 ["Kho trên Mac",`${fmt(S.used/1e6,1)} MB / 1 TB`],["Sao lưu sổ và bằng chứng",S.saving?"Đang lưu trên Mac":S.backup?date(S.backup,true):"Đang chờ"]])}<p class="sub">Khoảng ngắt có thể gồm thời gian thị trường đóng cửa. Không tự điền dữ liệu thiếu.</p>
 ${feeNotice(a)}
 ${g?fold("Lần gián đoạn đọc MT5 gần nhất",kv([["Lần đầu phát hiện",date(g.start,true)],
   [g.switched?"Đổi nguồn":"Nhận lại dữ liệu",g.end?date(g.end,true):"Chưa nối lại"],
   ["Thời gian quan sát",fmt(g.seconds??Math.max(0,S.now-g.start))+" giây"],["Tín hiệu",g.reason]])+
   para(g.switched?"TRACE đã chuyển nguồn. Chưa biết lúc nguồn này thực sự nối lại.":"Đo từ khi TRACE phát hiện gián đoạn, tách riêng với các khoảng trống trên nến M1.")):""}
 ${w?fold("Lần kiểm tra độc lập tiếp theo",kv([["Mốc đã dùng · giờ sàn",w.last?date(w.last,true,true):"Chưa dùng"],
   [w.last?"Nến "+w.frame+" mới sau mốc":"Nến "+w.frame+" đã nhận",fmt(w.available)+" / "+fmt(w.needed)],["Còn thiếu",fmt(w.remaining)],
   ["Đóng nến gần nhất · giờ Mac",date(w.last_close,true)],["Tình trạng",k.conflicts?"Chờ đối chiếu":w.ready?"Đủ số nến":"Đang chờ thêm nến"]])+
   para("Mỗi giai đoạn chỉ dùng một lần để kiểm tra độc lập. Chỉ đếm nến đã đóng, bỏ qua giờ nghỉ và dữ liệu trùng. Đủ nến vẫn phải kiểm chứng chiến lược và rủi ro."),"next-test"):""}
 ${fold("Vì sao bộ đếm có lúc đứng yên?",para("Nến chỉ tăng khi MT5 đã gửi đủ các phút của khung đang chọn. Mỗi lần kiểm tra cần một đoạn mới để tránh thử lại trên dữ liệu đã biết.")+
   para("Quyết định ảo gồm cả lần đứng ngoài. TRACE chờ hai sổ kết thúc trước lượt tiếp theo. Đủ 20 lượt có thể đổi công thức và đếm lại. Các lượt này chỉ dùng để nghiên cứu.")+
   kv([["Trạng thái",S.observation.reason],...(S.observation.deadline?[["Hạn theo dõi lệnh ảo",date(S.observation.deadline,true)]]:[]),["Quyết định gần nhất",date(S.observation.last,true)],["Kết quả",human(S.observation.status)],["Chi tiết",S.observation.decision||"—"]]),"wait-reason")}
 ${b?fold("Chi tiết khoảng ngắt M1",kv([["Lặp lại cùng giờ",fmt(b.repeated)],["Qua cuối tuần",fmt(b.weekend)],["Khoảng khác",fmt(b.other)]])+
    para("Phân nhóm theo thời gian quan sát. Cùng khung giờ lặp từ ba lần chỉ là dấu hiệu, chưa xác minh lịch nghỉ của sàn.")+
    (b.examples?.length?table(["Nến trước · giờ sàn","Nến sau · giờ sàn","Phút trống"],b.examples.map(v=>tr([date(v.before,true,true),date(v.after,true,true),fmt(v.missing)]))):"")):""}
 ${z?fold("Đối chiếu tick với nến M1",kv([["Gói đã xem",fmt(z.blocks)],["Phút khớp",fmt(z.verified)],["Phút chưa đủ bằng chứng",fmt(z.incomplete)]])+
    para("Đối chiếu các gói 15 phút. Chỉ dùng thứ tự tick khi giá Bid mở, cao, thấp, đóng và số tick đều khớp. Gói thiếu được đọc lại có giới hạn.")):""}
 ${btn("guide","Cách bật bộ đọc","","link")}`);
}
function guide(){
 modal("Bật bộ đọc trong MT5",`<div class="copy"><p>${esc(S.mt5_setup||"")} Bộ đọc chỉ trao đổi tệp cục bộ. Giữ nguyên cài đặt giao dịch tự động của MT5.</p>
 <ol><li>Mở MT5 trên Mac và chọn tài khoản <b>Exness Demo bằng USD</b>. Đảm bảo mã vàng XAUUSD có trong Market Watch.</li>
 <li>Trong <b>View → Navigator</b> mở <b>Services</b>. Nhấp phải và chọn <b>Refresh</b> nếu chưa thấy TraceReader.</li>
 <li>Nhấp phải <b>TraceReader → Add Service</b>. Chọn <b>Start</b> nếu dịch vụ chưa chạy.</li>
 <li>Thực hiện tương tự với <b>TraceCalendar</b> để nhận lịch USD. TraceGuard chỉ dùng khi giao dịch Demo.</li>
 <li>Quay lại TRACE. Khi nhận đủ bằng chứng, ứng dụng tự đổi trạng thái và bắt đầu kiểm tra dữ liệu.</li></ol>
 <div class="pad">Không cần mật khẩu trong TRACE. Nếu tên vàng có hậu tố, chọn đúng mã của tài khoản trong thuộc tính bộ đọc.</div>
 <div class="cluster">${btn("system","Xem TraceReader trong Finder",'data-value="reader"',"bare","mt")}
 ${!S.safety.enabled?btn("system","Chuẩn bị lại nếu thiếu",'data-value="prepareReader"',"link"):""}</div></div>`,btn("hide","Đã hiểu","","primary"));
}
function guardGuide(){
 const available=!S.safety.enabled&&!S.safety.broken;
 const body=`<div class="copy">
 <p>TraceReader thu nhận dữ liệu. TraceGuard là EA dành riêng cho XAUUSD trên tài khoản Exness Demo USD.</p>
 <ol><li>Kiểm tra đúng mã vàng và tài khoản Demo chuyên dụng trong MT5. Đối chiếu tên máy chủ và mã tài khoản rút gọn trong TRACE.</li>
 <li>Chọn <b>Chuẩn bị EA</b> và xác nhận trên Mac để chép TraceGuard.ex5 vào <b>MQL5/Experts</b>. TRACE giữ nguyên tệp đã có nếu khác phiên bản.</li>
 <li>Trong MT5, mở <b>Navigator → Expert Advisors → Refresh</b>. Gắn đúng một TraceGuard vào mã vàng tương ứng. Để <b>InpEnableDemo = false</b> khi kiểm tra chỉ đọc.</li>
 <li>Quay lại TRACE để đối chiếu tình trạng EA và bằng chứng. Lệnh thử trên Demo cần anh cho phép riêng.</li></ol>
 <div class="pad">Chỉ khi anh đã quyết định bật Demo mới xem xét quyền Algo Trading của MT5, quyền EA và InpEnableDemo. Kiểm tra các EA khác trước khi thay đổi quyền toàn terminal. Anh duyệt phiên trên Mac. Với chế độ học trực tiếp, hãy chọn Allow Algo Trading và InpEnableDemo = true trong TraceGuard 21.12.</div>
 <p class="sub">Nếu MT5 ngừng hoạt động hoặc máy ngủ, EA không thể tiếp tục theo dõi mức giảm 30%.</p></div>`;
 modal("Chuẩn bị TraceGuard",body,btn("hide","Đóng")+btn("system","Xem tệp EA",'data-value="guard"')+
   (available?btn("system","Chuẩn bị EA",'data-value="prepareGuard"',"primary"):""),"wide");
}
function feedHealth(){
 const feed=S.feeds||[];
 const status={pending:"Chờ lượt đọc",reading:"Đang đọc",empty:"Nguồn trả danh sách trống",undated:"Chưa có giờ công bố hợp lệ",failed:"Không đọc được",added:"Đã lưu bài mới",unchanged:"Không có thay đổi"};
 return fold("Tình trạng từng nguồn",feed.map(f=>`<article class="setting">
 <div class="line"><b>${esc(f.name)}</b>${badge(status[f.state]||"Chưa rõ",f.state==="failed"?"amber":f.state==="added"?"live":"")}</div>
 ${f.attempt?kv([["Lần kiểm tra",date(f.attempt,true)],["Lần đọc được",date(f.success,true)],["Bài đủ mốc thời gian",f.state==="failed"?"—":fmt(f.usable)+" / "+fmt(f.count)] ]):""}</article>`).join("")+
 para("Chỉ dùng tài liệu đã có vào thời điểm nghiên cứu. Nguồn trống hoặc mất kết nối không chứng minh thị trường không có tin."));
}
function linkName(t){
 if(t.busy)return "Đang kiểm tra…";
 if(t.scopeMismatch)return "Sai nguồn MT5";
 if(t.active)return "Đã kết nối";
 if(t.pair)return "Chờ ghép";
 return t.paired?"Đang ngắt":"Chưa ghép";
}
function telegramDetails(){
 if(activeDialog!=="telegram"||!$("#tgDetails"))return;
 const t=S.telegram||{},manual=S.settings.manual,locked=t.busy||t.scopeMismatch;
 const call=(action,title,primary=false,disabled=false)=>btn("telegramAction",title,`data-action="${action}" ${disabled||t.busy?"disabled":""}`,primary?"primary":"");
 const name=t.bot?"@"+t.bot:"Bot riêng cho TRACE";
 const controls=t.paired?`${call("rights","Đổi quyền",true,locked)}
      ${!t.active&&!t.scopeMismatch?call("retry","Thử kết nối lại"):""} ${call("remove","Ngắt và xóa")}`:
      t.pair?call("cancel","Hủy ghép"):call("pair","Nhập token và ghép bot",true);
 const setup=t.paired?kv([["Thông báo",t.alerts?"Đề xuất và trạng thái lệnh":"Tắt"],["Hỏi AI",t.ask?S.service.model:"Tắt"],["Điều khiển Demo",t.control?"Cho phép với phiên đã duyệt":"Tắt"]]):
    t.pair?`<label>Gửi tin này trong chat riêng với ${esc(name)} trước ${date(t.expires)}
      <input id="tg-pair" readonly aria-label="Mã ghép Telegram" value="${esc(t.pair)}"></label>
      <p>Chỉ xác nhận trên Mac nếu đúng tài khoản của anh. Không chia sẻ mã ghép này.</p>`:
    `<ol><li>Trên Telegram, vào @BotFather và dùng <b>/newbot</b> tạo bot riêng cho TRACE.</li>
       <li>Nhập token trong cửa sổ bảo mật của Mac. TRACE lưu kết nối đã duyệt trong Chuỗi khóa.</li>
       <li>Gửi mã ghép cho bot trong chat riêng. Kiểm tra mã người dùng và chọn quyền trên Mac.</li></ol>`;
 const limit=t.active&&t.control&&!locked;
 const mode=manual?"Chỉ mở sau khi anh xác nhận trên Telegram. Mất kết nối hoặc hết hạn sẽ bỏ qua tín hiệu.":
    "Tự động theo chiến lược khi đã duyệt và bật Demo. Để ra lệnh mở từ Telegram, bật xác nhận từng tín hiệu.";
 set("#tgDetails",`<div class="line"><h3>${esc(name)}</h3>${badge(linkName(t),t.active?"live":"")}</div>
  <p role="status">${esc(t.note||"Chỉ liên kết một người dùng Telegram với nguồn Demo hiện tại.")}</p>
  ${setup}<div class="cluster">${controls}</div>
  <div class="pad"><div class="line"><b>Xác nhận từng tín hiệu Demo</b>${btn("request",manual?"Tắt xác nhận":"Bật xác nhận",`data-action="manual_${manual?"off":"on"}" ${!manual&&!limit?"disabled":""}`)}</div>
  <p>${esc(mode)}</p>${!manual&&!limit?"<small>Cần ghép bot và cho phép điều khiển Demo trên Mac.</small>":""}</div>
  ${fold("Các lệnh trong Telegram",kv([["/status","Tình trạng TRACE và nguồn giá"],["/positions","Xem vị thế do TRACE quản lý"],
     ["/ask câu hỏi","Hỏi AI đã chọn, có thể dùng hạn mức API"],["/pause · /resume","Dừng hoặc tiếp tục mở mới trong phiên đã duyệt"],
     ["/open buy M1","Mở theo tín hiệu còn hạn. Dùng buy hoặc sell và đúng khung của tín hiệu."],
     ["/close","Đóng vị thế TRACE và dừng mở mới"],["/confirm mã · /cancel","Xác nhận một lần trong tối đa 45 giây hoặc hủy"]]),"telegram-help")}
  <small>Chỉ duyệt phiên Demo trên Mac. Telegram nhận nội dung anh cho phép qua bot. Không gửi khóa hoặc thông tin đăng nhập trong tin nhắn.</small>`);
}
function telegramPanel(){
 modal("Telegram",'<div id="tgDetails" class="stack"></div>',btn("settings","Quay lại điều khiển"),"","telegram");
 telegramDetails();
}

function releaseFigure(f){
 const period=f.period?" · "+f.period:"";
 const stages={advance:"sơ bộ",second:"lần hai",third:"lần ba",initial:"đầu tiên",updated:"cập nhật"};
 if(f.metric==="rate_range")return "Lãi suất mục tiêu "+fmt(f.low,3)+"–"+fmt(f.high,3)+"%";
 if(f.metric==="trade_balance")return "Cán cân thương mại "+fmt(f.value)+" tỷ USD"+period;
 if(f.metric==="gdp_annualized")return "GDP thực quy năm "+fmt(f.value)+"%"+period+" · "+(stages[f.edition]||"ước tính");
 if(f.metric==="pce_monthly")return "Giá PCE so với tháng trước "+fmt(f.value)+"%"+period;
 return "Chưa đủ dữ liệu";
}
function officialReleases(p){
 if(!p)return "";
 const r=p.report,b=p.by||{},feeds=p.feeds||{},figures=p.figures||{};
 const counts=(figures.Fed||0)+(figures.BEA||0);
 const latest=(p.latest||[]).map(f=>tr([date(f.when,true,true),esc(f.publisher),esc(releaseFigure(f)),date(f.known,true,true)]));
 const words={FOMC:"FOMC",TRADE:"Cán cân thương mại",GDP:"GDP",PCE:"Thu nhập và chi tiêu",CPI:"CPI",PPI:"PPI",COST:"Chi phí lao động",JOLTS:"JOLTS",NFP:"Việc làm"};
 const row=(title,source)=>[title,source?fmt(source.past)+" đã qua · "+fmt(source.count-source.past)+" sắp tới":"Chưa có"];
 const errors=Object.entries(feeds).filter(([,v])=>v.error).map(([k,v])=>({bls:"BLS",bea:"BEA",next:"BEA năm tới",meetings:"Fed"}[k]||"Nguồn")+" · "+v.error);
 const details=r?.items?.map(v=>{
  const name=v.qty>1?fmt(v.qty)+" tin trùng giờ":(words[v.series]||"Sự kiện");
  const lines=(v.figures||[]).map(f=>"<small class='sub'>"+esc(releaseFigure(f))+"</small>").join("");
  const label=v.qty>1?"Trùng giờ":v.released?"Giờ công bố":"Theo lịch";
  return tr([date(v.when,true,true),esc(v.source)+" · "+esc(name)+(lines||"<small class='sub'>"+label+"</small>"),
   signed(v.exness.before),signed(v.exness.m5),signed(v.exness.m15),signed(v.exness.h1),
   v.dukascopy?signed(v.dukascopy.m5):"—"]);
 })||[];
 return `<section class="panel card"><div class="line"><h3>Lịch đối chiếu của Mỹ</h3>${badge(p.reading?"Đang cập nhật":p.total?fmt(p.total)+" mục":p.active?"Chờ dữ liệu":"Đang dừng",p.total?"live":"")}</div>
 <p>Tách lịch dự kiến và số liệu đã công bố. Chỉ dùng để nghiên cứu trên Mac. Lịch này không thay thế lịch MT5 khi xét giao dịch.</p>
 ${kv([row("Fed · FOMC",b.Fed),row("BEA · Kinh tế Mỹ",b.BEA),row("BLS · Giá và lao động",b.BLS)])}
 ${counts?kv([["Đã có số liệu công bố",fmt(counts)+" mục · Fed "+fmt(figures.Fed)+" · BEA "+fmt(figures.BEA)]]):""}
 ${latest.length?fold("Số liệu mới nhất theo nhóm",table(["Giờ tin · UTC","Nguồn","Số liệu","TRACE ghi nhận · UTC"],latest)+para("Chỉ ghi số liệu khi khớp loại báo cáo, kỳ và giờ. GDP là mức tăng trưởng thực theo quý quy năm. PCE là mức thay đổi chỉ số giá theo tháng. Cán cân âm là thâm hụt. Số liệu tải sau ngày công bố chỉ dùng để đối chiếu hồi cứu.")+(p.unread?para(fmt(p.unread)+" báo cáo BEA chưa có giá trị riêng đủ rõ để sử dụng."):""),"public-figures"):""}
 ${!p.active?para("Tạm dừng cập nhật. Cần bật nghiên cứu và đọc nguồn công khai ở chế độ quan sát."):""}
 ${p.warning?para(p.warning):""}
 ${errors.length?para("Chưa cập nhật được "+errors.join(", ")+". Giữ dữ liệu đã xác minh. Không tự thử lại khi nguồn từ chối truy cập."):""}
 ${r?`<h4>Giá vàng trước và sau công bố</h4>
 ${kv([["Đủ một giờ mỗi phía trên M1",fmt(r.complete)+" / "+fmt(r.eligible)+" mốc"],["Nhiều tin cùng giờ",fmt(r.overlap)],["Cùng nhóm và giờ với lịch MT5",fmt(r.same_time)],["Đủ nến từ cả hai nguồn giá",r.has_reference?fmt(r.paired):"Chờ dữ liệu Dukascopy"]])}
 ${details.length?fold("Xem biến động · USD/oz",table(["Giờ UTC","Sự kiện","Trước 1 giờ","Sau 5 phút","15 phút","1 giờ","Dukascopy 5 phút"],details)+para("So với giá Bid đóng ngay trước mốc. Cột trước 1 giờ đo thay đổi đến mốc đó. Chỉ dùng đủ 121 nến M1 liên tục trong dữ liệu học. Tin trùng giờ tính chung một mốc."),"public-reactions"):""}
 <small>Mẫu học đến ${date(r.until,true,true)} UTC. Đối chiếu hồi cứu, chưa xác định nguyên nhân hoặc hiệu quả giao dịch.</small>`:""}
 ${fold("Thời gian và nguồn gốc",kv([["Fed từ",date(b.Fed?.first,true,true)],["BEA từ",date(b.BEA?.first,true,true)],["Thay đổi đã lưu",fmt(p.revisions||0)],["Thông báo Fed chờ đọc",fmt(p.pending||0)]])+para("Giờ UTC. Giữ thời điểm nhận của từng phiên bản. Các mốc quá khứ được tải sau ngày công bố không phải dữ kiện AI đã biết khi đó."),"us-origin")}</section>`;
}

function sources(){
 modal("Dữ liệu nghiên cứu",'<div class="stack" id="sourceDetails"></div>',btn("settings","Quay lại điều khiển"),"wide","sources");
 updateSources();
}
function updateSources(){
 if(activeDialog!=="sources"||!$("#sourceDetails"))return;
 const c=S.calendar,r=S.reference,q=S.info.tick_quality||{},disabled=S.safety.enabled||S.offline?"disabled":"";
 const system=(title,value,cls="")=>btn("system",title,`data-value="${value}" ${disabled}`,cls);
 const status=r.error||r.errors?.length?"Cần kiểm tra":!r.enabled?"Chưa liên kết":r.conflicts?"Xung đột":r.stamp?"Đã đọc":"Chờ đọc";
 const next=c.warning?c.service?"Đã kết nối · thiếu lịch":"Đang chờ":"Đã nhận lịch";
 const phase={before:"Trước tin",during:"Trong tin",after:"Sau tin"}[S.event_check?.event?.phase];
 const current=S.event_check;
 const match=S.cross;
 set("#sourceDetails",(S.monitor?monitorCard(S.monitor):"")+`<section class="panel card"><div class="line"><h3>MT5 · Exness Demo</h3>${badge(S.account?.connected?"Đã kết nối":"Chờ MT5",S.account?.connected?"live":"")}</div>
 <p>Giá duy nhất để kiểm chứng trước khi giao dịch và tính lệnh XAUUSD.</p>
 ${kv([["Nến M1 đã nhận",fmt(S.info.bars)],["M1 đầu · giờ sàn",date(S.info.first,true,true)],["Tick từ sàn",fmt(S.info.ticks)],["Phút khớp đủ giá và số tick",fmt(q.verified)],
 ["Chưa đủ bằng chứng",fmt(q.incomplete)+" phút"],["Còn chờ đối chiếu",fmt(q.waiting)+" gói 15 phút"],
 ["Tick đầu · giờ sàn",date(S.info.tick_first/1000,true,true)],["Tick mới nhất · giờ sàn",date(S.info.tick_last/1000,true,true)]])}
 ${S.info.extended?.attempted?kv([["Tick trước phạm vi M1",fmt(S.info.extended.ticks)],["Gói cũ có dữ liệu / đã hỏi",fmt(S.info.extended.received)+" / "+fmt(S.info.extended.attempted)],["Mốc đã hỏi · giờ sàn",date(S.info.extended.oldest,true,true)]]):""}
 <small>TRACE ưu tiên đối chiếu M1, sau đó hỏi tick cũ hơn theo từng gói 15 phút khi tài khoản trống, chưa bật Demo và máy đủ tài nguyên. Mục tiêu là 10 năm rồi mở rộng đến hết lịch sử khả dụng. Tick chưa khớp M1 chỉ để khảo sát. Khoảng thiếu không được lấp bằng nguồn khác.</small></section>
 <section class="panel card"><div class="line"><h3>Lịch kinh tế USD</h3>${badge(next,c.warning?"amber":"live")}</div>
 ${c.warning?`<p class="hint">${esc(c.warning)} Chưa mở lệnh mới. Nghiên cứu vẫn có thể tiếp tục.</p>`:""}
 ${kv([["Lần đọc · giờ Mac",date(c.stamp,true)],["Bản ghi và lần cập nhật",fmt(c.count)],
 ["Mốc đang đọc lịch cũ · giờ sàn",date(c.history,true,true)]])}
 ${c.service?kv([["Phản hồi TraceCalendar",date(c.service.stamp,true)],["Yêu cầu gần nhất",(c.service.past?"Lịch cũ · ":"")+c.service.message]]):""}
 ${!c.backfill?para(S.account?.positions.length||S.account?.orders.length?"Lịch hiện tại vẫn được yêu cầu. Tạm ngưng tải lịch cũ khi MT5 còn vị thế hoặc lệnh chờ.":"TRACE sẽ đọc lịch cũ khi chỉ quan sát và máy đủ tài nguyên."):""}
 ${!c.warning?c.upcoming.map(v=>`<div class="line setting"><div><b>${esc(v.title)}</b><small class="sub">${date(v.at,true)} · giờ Mac${v.exact?"":" · Chưa chốt giờ"}</small></div>${badge(v.level===3?"Cao":"Vừa",v.level===3?"amber":"")}</div>`).join(""):""}
 ${current?para((phase||"Có tin")+" · "+(current.reason||"Đã qua kiểm chứng riêng. Các giới hạn khác vẫn áp dụng.")):""}
 ${fold("Bật lịch trong MT5",para("Mở View → Navigator → Services, nhấp phải Refresh. Nếu TraceCalendar đã có phiên con, chọn Start ở phiên đó. Sau khi cập nhật, chọn Stop rồi Start riêng TraceCalendar. Chỉ dùng Add Service khi chưa có phiên. Giữ TraceReader chạy và giữ nguyên quyền giao dịch.")+
  system("Chép dịch vụ nếu thiếu","prepareCalendar"),"calendar-guide")}</section>
 ${officialReleases(S.public_calendar)}
 <section class="panel card"><div class="line"><h3>Dukascopy · XAU/USD</h3>${badge(status,r.conflicts||r.error?"amber":r.stamp?"live":"")}</div>
 <p>Chỉ đối chứng. Mục tiêu từ 10 năm, tiếp tục tới giới hạn lịch sử có quyền sử dụng.</p>
 ${r.error?para(r.error):""}${r.errors?.length?para("Chưa nhập được "+r.errors.join(", ")+". Đã giữ mốc để thử lại."):""}
 ${r.conflicts?para("Phát hiện dữ liệu thay đổi. Đã cách ly khác biệt và dừng đối chứng."):""}
 ${r.enabled?kv([["Đã đọc trong lần gần nhất",date(r.stamp,true)],["Tick",fmt(r.ticks)],["Số giờ có tick",fmt(r.hours-r.empty)],["Giờ không có tick",fmt(r.empty)],["Giờ chưa có tệp trong khoảng",fmt(r.missing)],
 ["Giờ đầu · UTC",date(r.first/1000,true,true)],["Giờ cuối · UTC",date(r.last/1000,true,true)],
 ["Kho tick đã nén",fmt(r.size/1e6,1)+" MB"],["SWFX · số lần quan sát",fmt(r.sentiment)],["SWFX · tỷ lệ mua gần nhất",r.longs!=null?fmt(r.longs)+"% · "+date(r.latest/1000,true):"Chưa có"],
 ["Mục lịch USD / tin tức",fmt(r.calendar)+" / "+fmt(r.news)],["Xung đột",fmt(r.conflicts)]]):""}
 ${walkPanel(r.walk)}
 ${match?`<div class="cluster">${badge(match.status==="compared"?"Đã đối chiếu":"Chờ mẫu trùng thời gian")}${evidence(match.ref,"Xem đối chứng")}</div>`:""}
 <div class="cluster">${system(r.enabled?"Đổi thư mục":"Chọn thư mục TraceXAU","linkReference","primary")}${r.enabled?system("Ngừng liên kết","unlinkReference","bare"):""}
 ${btn("system","Xem bộ xuất JForex",'data-value="showReference"',"link")}</div>
 ${fold("Cách kết nối và quyền dữ liệu",`<ol><li>Chỉ dùng dữ liệu anh được phép lưu. Nếu có JForex, đăng ký xem XAU/USD rồi mở và biên dịch TraceReference.java trong JForex. Xác nhận quyền phù hợp trong tham số. Không cần quyền giao dịch.</li>
 <li>Trong JForex, bật Live Economic Calendar và Market News nếu có quyền đọc tin. SWFX chỉ ghi khi nhận được tỷ lệ riêng của vàng. Trang web không được dùng để tạo kho.</li>
 <li>Chọn thư mục TraceXAU ghi ở Console của JForex. Bộ xuất lùi từng giờ, tự tiếp tục từ dữ liệu đã ghi. Dừng bộ xuất trong JForex khi muốn ngừng tải. Ngừng liên kết chỉ dừng TRACE đọc thư mục.</li></ol>
 <p>Với tệp được phép lưu, đặt XAUUSD.csv trong thư mục TraceXAU. Sắp xếp theo thời gian, dùng dấu phẩy hoặc chấm phẩy. Ví dụ dòng đầu Gmt time,Ask,Bid,AskVolume,BidVolume và giờ UTC 18.06.2025 09:30:00.001. Nếu dùng Local time, mỗi dòng phải ghi rõ múi giờ, ví dụ 18.06.2025 16:30:00.001 GMT+0700.</p>
 <p>Tệp swfx.tsv mỗi dòng gồm thời điểm nhận, thời điểm chỉ số (cả hai là mili giây UTC) và % mua XAU/USD, ngăn bằng tab.</p>`,"ref-help")}
 <small>Giới hạn tổng kho TRACE 1 TB. Thư mục xuất nguồn JForex riêng dừng ở 100 GB hoặc khi ổ đĩa còn dưới 20 GB.</small></section>`);
}

const stageName=s=>({queued:"Chờ kiểm tra",candidate:"Chờ kỳ độc lập",watch:"Theo dõi",excluded:"Cách ly"})[s]||s;
function deskReport(){
 const w=S.workshop,c=w.counts,r=S.scalping;
 const jobs={formula:"Đối chiếu công thức",ticks:"Mô phỏng từng tick",reaction:"Đo phản ứng giá",cross:"So sánh nguồn",past:"Thử lịch sử Exness",history:"Thử lịch sử Dukascopy",reference:"Nhập dữ liệu"};
 const label=jobs[S.desk]||"Kết quả gần nhất";
 return `<div class="section-heading"><h2>Nghiên cứu tự động</h2>${btn("sources","Nguồn dữ liệu","","bare","sliders")}</div>
 <div class="panel card desk-report"><div class="line"><h3>Thư viện công thức</h3>${badge(label,S.desk?"live":"")}</div>
 <p class="sub">AI tự kiểm tra trong phòng thử. Anh không cần duyệt từng công thức. Các kết quả dưới đây là toàn kỳ và chưa cấp quyền giao dịch.</p>
 <div class="desk-counts">${["queued","watch","candidate","excluded"].map(k=>`<div><strong>${fmt(c[k]||0)}</strong><small>${stageName(k)}</small></div>`).join("")}</div>
 ${w.rows.length?fold("Hồ sơ kiểm tra gần nhất",w.rows.map(x=>`<div class="line setting"><div><b>${esc(x.frame)} · ${esc(x.title)}</b><small class="sub">${stageName(x.state)} · ${esc(x.reason)}</small></div>${evidence(x.ref,"Hồ sơ")}</div>`).join(""),"library-rows"):""}
 <div class="line setting"><div><b>Scalping · XAUUSD</b><small class="sub">${r?fmt(r.n)+" tick · "+fmt(r.verified)+"/"+fmt(r.minutes)+" phút khớp · "+(r.action==="watch"?"Tiếp tục theo dõi":"Đứng ngoài"):"Chờ mẫu tick khớp với các nến M1 dùng để học."}</small></div>${r?evidence(r.ref,"Xem thử nghiệm"):""}</div>
 ${S.older_ticks?`<div class="line setting"><div><b>Lịch sử Exness · thử từng giờ</b><small class="sub">${fmt(S.older_ticks.usable)} / ${fmt(S.older_ticks.processed)} giờ đủ mẫu · ${fmt(S.older_ticks.watch)} giờ tiếp tục quan sát · ${fmt(S.older_ticks.ticks)} tick trong các mẫu. Mỗi giờ được thử riêng.</small></div>${evidence(S.older_ticks.ref,"Mẫu gần nhất")}</div>`:""}
 <div class="line setting"><div><b>Lịch USD và tin</b><small class="sub">${esc(S.calendar.warning||"Đã nhận lịch từ MT5")} · ${fmt(S.calendar.count)} bản ghi</small></div>${btn("sources","Chi tiết","","link")}</div>
 ${S.reactions?.length?fold("Kinh nghiệm quanh sự kiện",S.reactions.map(reactionView).join(""),"reaction-log"):""}
 ${S.cross?`<div class="line setting"><div><b>Đối chứng với Dukascopy</b><small class="sub">${fmt(S.cross.matched)} phút trùng thời gian · ${fmt(S.cross.n)} công thức</small></div>${evidence(S.cross.ref,"Chi tiết")}</div>`:""}</div>`;
}
function reactionView(item){
 const title=item.category+" · "+item.title;
 return fold(title,kv([["Thời điểm sự kiện",date(item.at,true)],["Đã biết lúc",date(item.known,true)],
 ["Trạng thái",item.history?"Ghi nhận sau sự kiện":"Theo dõi tại thời điểm nhận"],["Phút có dữ liệu",fmt(item.verified)+" / "+fmt(item.expected)],
 ["Thực tế trừ dự báo đã biết trước",fmt(item.surprise,6)]])+(item.points.length?table(["So với thời điểm tin","Đổi giá Bid","Spread lớn nhất","Tick","Ngắt > 5 giây"],item.points.map(x=>
 tr([(x.seconds<0?"Trước ":"Sau ")+(Math.abs(x.seconds)>=60?Math.abs(x.seconds)/60+" phút":x.seconds+" giây"),fmt(x.move,4),fmt(x.max_spread,4),fmt(x.n),fmt(x.gaps)]))):para("Thiếu tick hợp lệ quanh thời điểm này."))+
 para("Giá tính bằng USD/oz. Mức thay đổi đi theo chiều thời gian. Chưa kết luận nguyên nhân."),"rx"+item.uid+item.seq);
}
function walkPanel(w){
 if(!w?.processed)return "";
 const x=w.example;
 return fold("Đo riêng từng giờ Dukascopy",kv([["Đã kiểm tra",fmt(w.processed)+" giờ"],["Đủ mẫu để thử",fmt(w.usable)+" giờ"],
    ["Tiếp tục theo dõi",fmt(w.watch)+" giờ"],["Đứng ngoài dù đủ mẫu",fmt(w.usable-w.watch)+" giờ"]])+
    (x?para("Mẫu gần nhất · "+date(x.hour/1000,true,true)+" UTC · "+x.title+" · "+x.seconds+" giây")+microTable(x)+para(x.costs.basis):"")+
    para("Mỗi giờ được tính riêng trên giá Dukascopy. Chọn phương pháp trên 60% thời gian đầu, thử trên phần còn lại với giả định chi phí tại lúc kiểm tra. Không cộng dồn lãi lỗ giữa các giờ."),"walk");
}
function microTable(x){
 return table(["Mẫu","Lệnh","Chưa rõ","Ròng · USD","Sụt giảm · USD"],[["Học",x.train],["Thử nội bộ",x.test],["Gấp đôi phí và trễ",x.adverse]].map(([label,a])=>tr([label,fmt(a.n),fmt(a.unknown),signed(a.net),money(a.drawdown)])));
}

function settings(){
 const p=S.settings,m=S.machine;
 const item=(title,desc,action)=>`<div class="line setting"><div><b>${title}</b><small class="sub">${esc(desc)}</small></div>${action}</div>`;
 const feature=(key,on,off)=>request(key+(p[key]?"_off":"_on"),p[key]?off:on);
 modal("Điều khiển Hoạt động AI",`<h3>Trên Mac này</h3>
 ${item("Mô hình AI",humanService(S.service.provider)+" · "+S.service.model,btn("providers","Chọn AI"))}
 <div id="assistantRow">${assistantRow()}</div>
 ${item("Phân tích và giao dịch",frameName(S.viewed_minutes)+" · "+(currentFrame().profile.adaptive?"Tự điều chỉnh TP/SL":"Giữ TP/SL gốc"),btn("profile","Cài đặt"))}
 ${item("Chạy nền","Đóng cửa sổ bằng ⌘W hoặc để màn hình tắt. TRACE tiếp tục khi Mac thức. Mở lại từ thanh menu hoặc Dock. ⌘Q để thoát hẳn.",btn("background","Ẩn cửa sổ"))}
 ${item("Nghiên cứu tự động",p.research?"Bấm để dừng nghiên cứu và mở lệnh mới.":"Bấm để tiếp tục nghiên cứu.",feature("research","ĐANG DỪNG",$("#runAI span").textContent))}
 ${item("Dữ liệu nghiên cứu","Tick Exness, lịch USD và đối chứng Dukascopy.",btn("sources","Nguồn dữ liệu"))}
 ${item("Tài liệu công khai",p.web?"Fed, ECB, Liên Hợp Quốc và arXiv. Chỉ đọc.":"Không đọc tin bên ngoài.",feature("web","Bật đọc tin","Tắt đọc tin"))}
 ${feedHealth()}
 ${item("Tự mở khi đăng nhập",m.login?"Đã bật trong macOS.":"Chưa đăng ký với macOS.",btn("system",m.login?"Tắt":"Bật",'data-value="login"'))}
 ${item("Telegram",linkName(S.telegram||{})+" · Thông báo, hỏi AI và lệnh Demo.",btn("telegram","Thiết lập"))}
 ${item("Thông báo macOS",m.alerts?"Đã cho phép.":"Thông báo trong TRACE luôn khả dụng.",btn("system",m.alerts?"Cài đặt":"Cho phép",'data-value="notifications"'))}
 ${item("Giữ máy thức khi cắm sạc",(m.awake?"Đang giữ máy thức. ":p.keep_awake?"Đã bật. ":"")+"Áp dụng khi nghiên cứu hoặc giám sát. Màn hình vẫn tắt bình thường. TRACE sẽ tạm ngưng nếu Mac ngủ.",request(p.keep_awake?"keep_off":"keep_on",p.keep_awake?"Tắt":"Bật"))}
 <div class="pad">${para(m.reason||"Đang kiểm tra tài nguyên Mac.")}<small>${m.ac?"Nguồn ngoài":"Dùng pin"} · Pin ${fmt(m.battery)}% · ${fmt(S.used/1e6,1)} MB đã dùng</small></div>
 ${item("Kết nối MetaTrader 5",S.market,btn("data","Xem chi tiết"))}
 ${item("Mở vị thế mới",S.safety.enabled?"Kiểm tra các khóa trước khi tiếp tục.":"Demo chưa bật.",!S.safety.enabled?btn("approval","Điều kiện"):entryStatus(S.safety))}
 <p class="sub">Qwen chỉ được huấn luyện bổ sung sau từng lần anh duyệt. Không cho AI tự cài phần mềm hay tự nới quyền giao dịch.</p>`);
}

function interruption(s){
 const gap=s.interruption;
 if(!gap)return "";
 const outcome=s.gap?"Đang chờ đối chiếu.":gap.owner_exception?"Đã đối chiếu lệnh. Chủ dự án cho phép riêng lần thiếu tick này.":gap.reconciled?"Đã đối chiếu tick và lịch sử khớp với MT5.":gap.uncertain?"Chưa xác minh được toàn bộ rủi ro trong khoảng này.":gap.continuous?"EA xác nhận giám sát liên tục.":"Đã đối chiếu, chưa thấy rủi ro trong khoảng này.";
 return fold(s.gap?"Đang gián đoạn":"Gián đoạn gần nhất",kv([["Bắt đầu",date(gap.start,true)],["Nhận lại tín hiệu",gap.end?date(gap.end,true):"Đang chờ"],["Có rủi ro đã biết",gap.exposure?"Có":"Chưa ghi nhận"]])+para(outcome));
}
function checks(reasons=S.preflight){
 const s=S.safety,r=S.receipt;
 const cases=r.wire?.scope==="simulated-terminal"?r.wire.cases:[];
 const tested={learn_size:"AI chọn ngân sách, tính lot, EA đối chiếu và ghi kết quả Demo mô phỏng",learn_frames:"Duyệt 5 khung, mở theo H1 khi đang xem M1 và lưu kết quả đúng khung",learn:"Học trực tiếp, đối chiếu lô tối thiểu và lưu kết quả",normal:"Khớp đủ, dừng khẩn cấp và đối chiếu sổ",partial:"Khớp một phần, đóng đúng phần còn lại",reject:"Bị từ chối, không gửi lặp",lost_sl:"Thiếu cắt lỗ, yêu cầu đóng",lost_tp:"Thiếu chốt lời, yêu cầu đóng",frame_m5:"M5 từ nến M1, RR và hạn giữ theo khung",frame_m15:"M15 từ nến M1, RR và hạn giữ theo khung",frame_m30:"M30 từ nến M1, RR và hạn giữ theo khung",frame_h1:"H1 từ nến M1, RR và hạn giữ theo khung",improve:"Giá thuận, bảo vệ lợi nhuận và dời TP",adverse:"Giá ngược, thu hẹp TP và siết SL",threshold:"Giảm 30% từ đỉnh, giữ khóa",offline:"Mất kết nối, đối chiếu lại khi nối được",denied:"Mất quyền đóng, cảnh báo đến khi xử lý được",chat:"Yêu cầu đóng qua chat có xác nhận",expired:"Bỏ yêu cầu hết hạn"};
 return `${kv([["Kiểm thử cục bộ",r.tests?fmt(r.tests)+" ca":"Chưa có bằng chứng đóng gói"],
 ["MetaEditor",r.compiled?"Đã biên dịch":"Chưa xác minh"],["Bảo vệ trên tài khoản",s.enabled?"Theo trạng thái EA":"Chưa thử khớp lệnh"],
 ["Dừng khẩn cấp","Giảm 30% từ đỉnh giá trị tài khoản"],["Lệnh chờ mở mới","Không cho phép"]])}
 ${cases.length?fold("Diễn tập TRACE và EA · "+cases.length+" tình huống",para("Đã thử mã xử lý của EA với tài khoản và sàn giả lập trên Mac. Chưa xác nhận khớp hay đóng lệnh trên Exness.")+
   kv(cases.map(key=>[tested[key]||key,"Đã qua mô phỏng"])),"wire-proof"):""}
 ${s.enabled&&!s.locks.length?s.reasons.length?`<ul class="list">${s.reasons.map(x=>`<li>${icon("info")}${esc(x)}</li>`).join("")}</ul>`:"":reasons.length?`<ul class="list">${reasons.map(x=>`<li>${icon("info")}${esc(x)}</li>`).join("")}</ul>`:""}
 ${interruption(s)}
 <div class="cluster">${btn("data","Chi tiết kết nối","","link")}${btn("guardGuide","Hướng dẫn EA","","bare")}</div>`;
}
function outsideNotice(a,s){
 if(s.enabled||!a?.connected||(!a.positions.length&&!a.orders.length))return "";
 return '<div class="pad outside-note"><b>Có hoạt động ngoài TRACE</b>'+
    para("MT5 đang có vị thế hoặc lệnh chờ. TRACE không quản lý các lệnh này. Cần tài khoản Demo riêng cho AI trước khi bật giao dịch.")+'</div>';
}
function capitalNotice(a,s){
 if(!a?.connected||typeof a.equity!=="number")return "";
 return '<div class="pad capital-note"><b>Vốn thực MT5 · '+money(a.equity)+' USD</b>'+
    para(a.equity<=0?"Chờ vốn thực dương.":"Mỗi lần nghiên cứu lấy vốn tại thời điểm bắt đầu. Nếu lô nhỏ nhất vượt mức rủi ro cho phép, TRACE sẽ đứng ngoài.")+'</div>';
}
function demoProgress(){
 const d=S.demo_progress;
 if(S.safety.enabled||!d)return "";
 if(S.frame_demo)return '<div class="pad demo-progress"><b>Học trực tiếp trên Demo</b>'+para(S.frame_demo.reasons[0]||"Chọn một hoặc nhiều khung. Mỗi lần chỉ giữ một vị thế.")+btn("approval","Chọn khung Demo","","link")+'</div>';
 if(S.learning)return '<div class="pad demo-progress"><b>Học trực tiếp trên Demo · '+frameName(S.profile.minutes)+'</b>'+para(S.learning.reasons[0]||"Sẵn sàng để duyệt trên Mac. AI sẽ kiểm tra từng tín hiệu trước khi gửi sang MT5.")+btn("approval","Xem phiên học","","link")+'</div>';
 const status=d.proposed?"Có đề xuất giới hạn":d.history?"Kiểm tra trên giá mới":"Đang kiểm tra lịch sử";
 const desc=d.history?`${esc(d.selected)} · ${fmt(d.complete)} / ${fmt(d.required)} giao dịch ảo đủ dữ liệu · ${fmt(d.days)} / ${fmt(d.days_required)} ngày MT5${d.missing?" · "+fmt(d.missing)+" lượt chưa xác minh":""}`:
   "Sau khi một phương pháp vượt qua kiểm tra lịch sử, TRACE cần ít nhất "+fmt(d.required)+" giao dịch ảo đủ dữ liệu trong tối thiểu "+fmt(d.days_required)+" ngày MT5 cho chính phương pháp đó.";
 return `<div class="pad demo-progress"><b>${esc(status)} · ${frameName(S.profile.minutes)}</b><p>${desc}</p>
 ${d.reason?para(d.reason):""}
 <p>Mở lại TRACE sẽ tiếp tục từ kết quả đã lưu của cùng chiến lược. Ngày tắt máy không tự được tính thêm. ${d.until?"Bằng chứng cần kiểm định lại từ "+date(d.until,true)+".":"Mỗi lần kiểm định có hiệu lực tối đa 30 ngày."}</p>
 <small>Quyết định thử công thức và lượt đứng ngoài không tính vào số này. Còn phải kiểm tra kết quả sau chi phí, rủi ro và xin anh duyệt. TRACE sẽ báo khi có đề xuất và khi đủ điều kiện.</small></div>`;
}
function analysisProgress(minutes=null){
 const x=S.model_reviews;
 if(!x||(!x.total&&!x.entry&&!x.awaiting&&!S.safety.enabled))return "";
 const count=fmt(x.complete)+" / "+fmt(x.total)+" lệnh Demo đã đóng có phân tích";
 const title=S.plans?.waiting?"Đang chờ tick khớp kế hoạch. Chưa gửi lệnh.":x.entry?"AI đang kiểm tra tín hiệu. Chưa gửi lệnh.":x.awaiting?"Đã phân tích, chờ xác nhận tín hiệu.":"Phân tích từng lệnh Demo";
 const recent=minutes&&x.recent?.[minutes];
 const names={checking:"Đang phân tích",abstain:"Đứng ngoài",ready:"Chờ xác nhận",checked:"Đã kiểm tra",expired:"Hết hiệu lực",unavailable:"Không xác minh được"};
 const frame=S.frame_demo,at=frame?.current;
 const role={momentum:"Thuận thân nến",reversal:"Xét đảo chiều",neutral:"Thân nến trung tính"};
 const sources={demo:"Demo",declined:"Đã từ chối · ảo",expired:"Hết hạn · ảo",paper:"AI · Lệnh ảo"};
 const memory=Object.entries(recent?.lessons||{}).map(([k,v])=>para(esc(sources[k])+" · "+fmt(v.n)+" mẫu · "+fmt(v.wins)+" lãi · "+fmt(v.losses)+" lỗ · TB "+fmt(v.mean_r,3)+" R")).join("");
 const detail=recent?`<p><b>${frameName(minutes)} · ${date(recent.at)} · ${esc(names[recent.state]||"Đang đối chiếu")}</b></p>
 ${recent.setup?para(esc(role[recent.setup])):""}
 ${recent.note?para(recent.note):""}
 ${memory?fold("Bài học cùng kiểu tín hiệu",memory,"lessons-"+minutes):""}
 ${recent.n!=null?"<small>Cùng hướng · "+fmt(recent.n)+" mô phỏng trên mẫu học · "+fmt(recent.closed||0)+" lệnh Demo đã đóng</small>":""}`:"";
 return `<div class="pad"><strong>${at&&(x.entry||x.awaiting)?frameName(at)+" · ":""}${title}</strong>${detail}<p>${count}${x.review?" · "+fmt(x.review)+" cần xem lại":""}</p>
 <small>${frame?.approved?.length?(frame.upgrade?"Khung phiên trước · ":"Khung đã duyệt · ")+esc(demoFramesLabel())+" · Tối đa một vị thế. ":""}Chỉ xét tín hiệu còn hạn. Kết quả lệnh đã đóng được lưu để phân tích sau khi kết nối lại.</small></div>`;
}
function tradeView(){
 if(S.monitor){set("#trades",monitorCard(S.monitor));return}
 const a=S.account,s=S.safety,active=s.active,locked=Boolean(s.locks.length);
 const note=locked?s.locks.map(x=>x.text).join(" "):s.protected?"EA đã nhận diện vị thế AI và đã thấy cả TP và SL trên máy chủ.":s.enabled?(!s.accepted?"Đã duyệt trên Mac, đang chờ EA xác nhận phiên vốn và giới hạn.":s.reasons[0]||S.guard):
   S.learning?"Anh có thể chọn học trực tiếp với lô nhỏ nhất hoặc đợi chiến lược đạt kiểm định độc lập.":"Chỉ mở vị thế sau khi anh duyệt tài khoản, bằng chứng bảo vệ và cả ba giới hạn rủi ro.";
 const c=s.caps||S.offer||{};
 let live=`<div class="page-top"><div><h1>Giao dịch</h1><p>XAUUSD · Exness Demo${a?" · "+esc(a.alias):""}</p></div>
  <div class="cluster">${s.enabled?entryStatus(s):btn("profile","Cài đặt","","","sliders")}
  ${a?.positions.length&&s.enabled?request("close","Đóng vị thế AI","emergency"):""}</div></div>
  <div class="panel hero-card"><div class="line"><h2>${active?"AI đang theo dõi tài khoản":s.protected&&!locked?"EA đang theo dõi vị thế":locked?"Đang khóa mở mới":s.enabled?"Đang kiểm tra điều kiện":"Chưa bật giao dịch Demo"}</h2>
  ${badge(locked?"Bị khóa":active?"Đang bật":s.enabled&&s.paused?"Đang dừng":"Chỉ quan sát",locked?"danger":active?"live":"")}</div>
  ${para(note)}
  ${S.settings.manual?para("Mở từng lệnh theo tín hiệu, có xác nhận Telegram. "+(S.telegram?.active&&S.telegram?.control?"":"Chưa có kết nối đủ quyền. Đang chặn mở mới.")):""}
  ${S.review?para(S.review.title):""}${otherOffers()}${demoProgress()}${analysisProgress()}
  ${capitalNotice(a,s)}
  ${outsideNotice(a,s)}
  ${s.protection_warning?`<div class="pad">${badge("Cần chú ý","danger")}${para(s.protection_warning)}</div>`:""}
  ${interruption(s)}
  ${s.stop&&s.enabled?`<div class="pad">${s.stop.done?"Đã đối chiếu hết vị thế.":s.stop.ack?"EA đã nhận, chưa xác minh đóng hết.":"Chưa thấy EA xác nhận yêu cầu dừng."}</div>`:""}
  ${s.stop?.ack_ms!=null?kv([["EA nhận yêu cầu sau",fmt(s.stop.ack_ms)+" ms"],["Xác nhận hết vị thế sau",s.stop.flat_ms!=null?fmt(s.stop.flat_ms)+" ms":"Chưa xác minh"]]):""}
  <div class="cluster">${btn("approval",S.frame_demo&&!locked?"Chọn khung Demo":"Xem điều kiện và giới hạn","","","shield")}
  ${s.redeliver?request("redeliver","Gửi lại phê duyệt phiên"):""}
  ${locked&&s.enabled?btn("investigate","Điều tra và thử phục hồi"):""}
  ${locked&&!s.enabled&&!s.broken?request("reset_stop","Gỡ dừng cục bộ"):""}</div></div>`;
 if(a?.outside_positions||a?.outside_orders)live+=para(`Ngoài TRACE · Vị thế ${a.outside_positions} · Lệnh chờ ${a.outside_orders}`);
 if(a)live+=`<div class="three">${[["Giá trị tài khoản",a.equity],["Số dư",a.balance],["Đỉnh phiên",s.peak||null]].map(([label,v])=>`<div class="panel card"><p>${label}</p><div class="metric num">${money(v)} <small>USD</small></div></div>`).join("")}</div>`;
 if(a?.positions.length){
  live+=titled("Vị thế từ MT5",table(["Mã vị thế","Hướng","Khối lượng","Cắt lỗ","Chốt lời","Lãi lỗ thả nổi"],a.positions.map(x=>
  tr([x.ours&&x.gold?esc(x.id):"Chưa xác minh",x.side?"Bán":"Mua",fmt(x.volume,4),
    x.sl?fmt(x.sl,5):badge("Chưa có","danger"),x.tp?fmt(x.tp,5):badge("Chưa có","danger"),signed(x.profit)]))));
 }
 const trades=S.orders.length?table(["Thời điểm","Sổ","Hướng","Trạng thái","Kết quả ròng · USD",""],S.orders.map((r,i)=>{
  const demo=r.book==="demo",value=demo?signed(r.net):r.status==="closed"?`A ${signed(r.A.pnl)} · B ${signed(r.B.pnl)}`:"—";
  return `<tr data-index="${i}"><td>${date(r.created)}<small>${new Date(r.created*1000).toLocaleDateString("vi-VN")}</small></td>
  <td>${badge(r.learning?(demo?"Demo · Học":"Ảo · Đối chiếu"):demo?"Demo":r.preview?"Ảo · Thử nghiệm":"Ảo A và B",demo?"live":"")}<small>${frameName(r.profile?.minutes||r.costs?.profile?.minutes)}</small></td><td>${r.side>0?"Mua":r.side<0?"Bán":"—"}</td>
  <td>${badge(human(r.status),r.status==="unknown"?"amber":r.status==="open"?"live":"")}</td>
  <td>${value}</td><td>${btn("order","Chi tiết",`data-id="${i}"`,"link")}</td></tr>`;
 })):empty("Chưa có quyết định giao dịch","Mỗi lệnh Demo và mỗi lần thử trên giá mới sẽ có kết quả riêng. Những lần đứng ngoài cũng được ghi lại.","trade");
 set("#trades",live+titled("Lịch sử quyết định",trades)+pager("orders",S.page,S.more));
}
function riskFacts(x){
 return kv([["Phiên bản đề xuất",x.version.slice(0,12)],["Chiến lược",x.strategy],
 ["Mẫu đầu · giờ sàn",date(x.start,true,true)],["Mẫu cuối · giờ sàn",date(x.end,true,true)],
 ["Hạn xem xét · giờ Mac",date(x.until,true)],["Khối lượng mô phỏng",fmt(x.min_volume,4)+" – "+fmt(x.max_volume,4)+" lot"],
 ["Bước khối lượng",fmt(x.step,4)+" lot"],["Phí khứ hồi mỗi lot",money(x.fee)+" USD"],
 ["Trượt giá giả định mỗi chiều",fmt(x.slip,6)],["Lệnh xấu nhất",money(x.worst_trade)+" USD"],
 ["Cơ hội bỏ qua vì hạn mức",x.missed]])+
 (x.risk_version===2?para("Tính cả lãi lỗ thả nổi của sổ B theo tick quan sát, với mức trượt và phí ước tính khi thoát. Khóa phần còn lại của ngày dù giá hồi. Khi chạm ngưỡng 30%, mô phỏng dừng ở mức thấp đã quan sát, chưa xác nhận được giá khớp thực tế."):"")+
 para("Mô phỏng một vị thế tại một thời điểm, trừ thêm 15% mức rủi ro của mỗi lệnh. Điểm so sánh bằng kết quả ròng trừ hai lần mức sụt giảm và khoản lỗ của ngày xấu nhất.")+
 evidence(x.trial,"Xem thử nghiệm gốc");
}
const capFields=["position","total","daily"];
function capValues(){return Object.fromEntries(capFields.map(k=>[k,Number($("#cap-"+k).value)]))}
function limitResult(x){
 const outcome=!x.filled?"Không có khối lượng nào phù hợp.":x.stopped?"Chạm ngưỡng dừng 30%.":!x.suitable?
     "Kết quả sau khi tăng chi phí chưa dương.":"Đủ điều kiện mô phỏng, vẫn cần kiểm tra quyền và xác nhận.";
 return badge(outcome,x.suitable?"live":"amber")+kv([
    ["Ròng sau thử bất lợi",money(x.net)+" USD"],["Giảm từ đỉnh",money(x.drawdown)+" USD · "+fmt(x.max_pct,3)+"%"],
    ["Ngày xấu nhất · giờ sàn",x.worst_day_start?new Date(x.worst_day_start*1000).toLocaleDateString("vi-VN",{timeZone:"UTC"}):"—"],
    ["Mức thấp nhất so với đầu ngày",money(x.worst_day)+" USD"],["Lệnh mô phỏng",x.filled],
    ["Cơ hội bỏ qua",x.missed],["Trong đó do khóa ngày",x.blocked_day],["Số ngày chạm trần",x.hits],
    ["Lần lỗ vượt trần vị thế",x.overruns],["Khoảng khối lượng",x.filled?fmt(x.min_volume,4)+" – "+fmt(x.max_volume,4)+" lot":"—"]]);
}
function riskInputChanged(){
 const holder=$("#limit-result");
 if(!holder||!$("#panel").open)return;
 const caps=capValues();
 const v=holder.dataset.version,x=S.offer,valid=x&&x.version===v&&!x.decision;
 const button=$('#panel [data-do="approve"]'),review=$("#reviewed");
 const test=$('#panel [data-do="simulate"]');
 if(!button||!test)return;
 const same=valid&&capFields.every(k=>x[k]===caps[k]);
 const within=!S.profile.limits||capFields.every(k=>caps[k]<=S.profile.limits[k]);
 const ok=valid&&within&&capFields.every(k=>$("#cap-"+k).checkValidity()&&caps[k]>0&&caps[k]<x.equity)
     &&caps.position<=Math.min(caps.total,caps.daily);
 if(!valid||holder.dataset.values!==JSON.stringify(caps)){
  holder.dataset.values=JSON.stringify(caps);
  holder.dataset.suitable=same&&x.suitable?"1":"0";
  review.checked=false;
  holder.innerHTML=!valid?para("Đề xuất đã đổi. Đóng và mở lại phiếu để xem dữ liệu mới."):
    !within?para("Giá trị vượt trần đã đặt trong Cài đặt. Hãy nhập trong phạm vi đã chọn."):
    !ok?para("Nhập ba số dương dưới mốc vốn. Trần mỗi vị thế không được cao hơn hai trần còn lại."):
    same?limitResult(x):para("Chọn Tính lại để xem thử nghiệm với các mức vừa nhập.");
  capFields.forEach(k=>$("#pct-"+k).textContent=valid&&caps[k]>0?fmt(100*caps[k]/x.equity,4)+"% vốn":"—");
 }
 test.disabled=!ok;
 review.disabled=!ok||holder.dataset.suitable!=="1";
 button.disabled=review.disabled||!review.checked||!!S.preflight.length;
}
function showLimitEstimate(v){
 const el=$("#limit-result");
 if(!el||!$("#panel").open||el.dataset.version!==v.version||S.offer?.version!==v.version)return;
 const values=capValues();
 if(!capFields.every(k=>values[k]===v.caps[k]))return;
 el.innerHTML=limitResult(v.result);
 el.dataset.suitable=v.result.suitable?"1":"0";
 $("#reviewed").checked=false;
 riskInputChanged();
}
function learningStatus(){
 const l=S.learning,button=$('#panel [data-do="learnDemo"]'),box=$("#learnStatus");
 if(!button||!box||activeDialog!=="learn")return;
 button.disabled=Boolean(fatal)||!l||!l.examples||l.reasons.length>0;
 const problems=l?.reasons||["Cần đối chiếu lại tài khoản Trial14."];
 const info=problems.length?`<ul class="list">${problems.map(t=>`<li>${icon("info")}${esc(t)}</li>`).join("")}</ul>`:
   badge("Đủ điều kiện kỹ thuật để học trên Demo","live");
 set("#learnStatus",info+(l?.examples?para(l.style+" · "+fmt(l.examples)+" giao dịch trong mẫu học. Chưa kiểm chứng độc lập."):""));
}
function learnDialog(){
 const a=S.account,l=S.learning,s=S.safety;
 const body=`<div class="line"><h3>Học trực tiếp trên Demo</h3>${badge(frameName(S.profile.minutes)+" · XAUUSD","live")}</div>
 ${para("AI phân tích tín hiệu từ bài đã học. Nếu đồng ý và điều kiện còn phù hợp, TRACE gửi lệnh đến MT5 bằng tiền ảo. AI có thể đứng ngoài. Sau khi đóng lệnh, kết quả được dùng cho lần phân tích tiếp theo.")}
 ${kv([["Tài khoản Demo",a.server+" · "+a.alias],["Vốn hiện tại",money(a.equity)+" USD"],
  ["Mô hình",S.model.name||currentModel()],["Mỗi lệnh",fmt(l.lot,4)+" lot · lô nhỏ nhất"],
  ["Bảo vệ",S.profile.adaptive?"TP/SL tự điều chỉnh, chỉ siết SL":"Giữ TP/SL ban đầu"],["Dừng khẩn cấp","Giảm 30% từ đỉnh giá trị tài khoản"]])}
 <div class="pad" id="learnStatus" aria-live="polite"></div>
 ${!S.model.ready?btn("providers","Chọn AI","","link"):""}
 ${S.profile.limits?kv(profileFields(S.profile).slice(4)):para("Không cần nhập ba trần USD. Mỗi lần chỉ giữ một vị thế. Lô không tăng sau khi lỗ.")}
 ${para("Chế độ học không chờ đủ 60 giao dịch ảo trong 5 ngày. Mỗi lần phân tích có thể dùng hạn mức API đã chọn.")}
 ${fold("Chi tiết kiểm tra bảo vệ",checks([]),"learning-tests")}`;
 modal("Phê duyệt Demo",body,btn("standardDemo","Xem chế độ kiểm định","","bare")+btn("hide","Đóng")+
  btn("learnDemo","Duyệt học trực tiếp","disabled","primary"),"wide","learn");
 learningStatus();
}
function approval(standard=false,proposal=null){
 if(!standard&&S.safety.locks.some(x=>x.key==="quality")&&!S.recovery){
  modal("Phê duyệt Demo",'<h3>Chưa thể bật Demo</h3>'+S.safety.locks.map(x=>para(x.text)).join("")+
   kv([["Khác biệt chưa xác minh",fmt(S.info.conflicts)],["Cờ tick đã khớp",fmt(S.info.reviewed_flags)],
       ["Kiểm tra chỉ báo",S.quality.state==="ok"?fmt(S.quality.n)+" mẫu khớp":"Chưa đạt"]])+
   para("Đóng bảng để xem trạng thái mới. Khi hết khóa, chọn lại các khung Demo để duyệt."),
   btn("hide","Đóng"),"wide");
  return;
 }
 if(!standard&&S.frame_demo&&S.account&&!S.safety.locks.length)return chooseFrames(false,proposal);
 if(!standard&&S.learning&&S.account?.connected&&!S.safety.enabled)return learnDialog();
 if(S.safety.learning&&!S.safety.locks.length){
  modal("Demo học trực tiếp",kv([["Máy chủ",S.account?.server],["Khung",frameName(S.profile.minutes)],["Lô đã duyệt",fmt(S.safety.lot,4)],
   ["Mốc vốn",money(S.safety.base)+" USD"],["Phiên",S.safety.session]])+analysisProgress()+checks(),btn("hide","Đóng"),"wide");
  return;
 }
 const s=S.safety,x=S.offer,a=S.account;
 let body=`${para("Trên Trial14 hedging, TRACE chỉ quản lý lệnh của mình. Giới hạn vốn vẫn tính trên cả tài khoản Demo.")}
  ${kv([["Máy chủ",a?.server],["Mã tài khoản rút gọn",a?.alias],["Vốn quan sát · USD",money(a?.equity)],["Phiên vốn",s.session||"Chưa mở"]])}
  ${capitalNotice(a,s)}${feeNotice(a)}${kv(profileFields(S.profile))}
  <h3>Ba giới hạn rủi ro</h3>${s.caps?kv([["Mỗi vị thế",money(s.caps.position)+" USD"],["Tổng rủi ro",money(s.caps.total)+" USD"],["Lỗ ngày",money(s.caps.daily)+" USD"]]):""}`;
 if(x){
  body+=`<p>AI đề xuất sau ${fmt(x.observations)} mẫu trong ${fmt(x.days)} ngày. Dùng mốc ngày MT5, tính cả phần đang mở và chi phí. Đến trần ngày sẽ ngừng tăng rủi ro.</p>
  ${kv([["Cơ sở vốn",money(x.equity)+" USD"],["Ngày xấu nhất",money(x.worst_day)+" USD"],["Lần chạm trần",x.hits],
  ["Lần vượt mức ước tính",x.overruns],["Sụt giảm mô phỏng",money(x.drawdown)+" USD"]])}
  ${fold("Phạm vi, chi phí và cách tính",riskFacts(x))}
  ${x.decision?para(x.decision.action==="review_risk"?"Anh đã yêu cầu nghiên cứu lại.":"Anh đã từ chối đề xuất này."):""}
  <div class="three pad">${[["position","Mỗi vị thế"],["total","Tổng rủi ro"],["daily","Lỗ ngày"]].map(([k,t])=>
  `<label>${t} · USD<input id="cap-${k}" type="number" min="0.01" step="0.01" value="${x[k]}"><small id="pct-${k}">${fmt(x[k]/x.equity*100,3)}% vốn</small></label>`).join("")}</div>
  <div class="panel card">
   <div class="line"><h3>Thử ba mức đang nhập</h3>${!x.decision&&(!s.enabled||s.locks.length)?btn("simulate","Tính lại",`data-version="${x.version}"`):""}</div>
   <div id="limit-result" data-version="${x.version}" aria-live="polite">${limitResult(x)}</div>
  </div>
  ${fold("So sánh phương án mô phỏng",table(["Mỗi vị thế","Tổng","Ngày","Ròng","Ngày xấu nhất","Chạm"],x.options.map(o=>tr([money(o.position),money(o.total),money(o.daily),money(o.net),money(o.worst_day),o.stopped?"Dừng 30%":o.hits]))))}
  <p class="hint">Chỉ giao dịch khi có tin đã nhận diện nếu có đối chứng riêng đủ điều kiện. Trượt giá, thiếu thanh khoản hoặc mất kết nối có thể gây lỗ vượt ước tính. Phiên mới giữ nguyên kết quả cũ.</p>
  <label class="confirmbox"><input type="checkbox" id="reviewed">Tôi đã kiểm tra bằng chứng bảo vệ, xác nhận đây là tài khoản Demo chuyên dụng và đồng ý mốc vốn trên.</label>`;
 }else if(!s.caps)body+=`<div class="pad"><b>Chưa có mức đề xuất</b>${para("Cần đủ dữ liệu ngoài giai đoạn học, kết quả hai sổ và chi phí được đối chiếu. TRACE sẽ trình cả ba mức bằng USD và tỷ lệ trên cùng cơ sở vốn.")}</div>`;
 body+=`<h3>Kiểm tra trước khi bật</h3>${checks()}`;
 const editable=x&&!x.decision&&(!s.enabled||s.locks.length);
 const actions=editable?btn("risk","Từ chối",`data-value="reject_risk" data-version="${x.version}"`,"bare")+
   btn("risk","Nghiên cứu lại",`data-value="review_risk" data-version="${x.version}"`)+
   btn("approve",s.session?"Duyệt mở lại":"Duyệt bật Demo",`data-version="${x.version}" ${S.preflight.length?"disabled":""}`,"primary"):"";
 modal("Phê duyệt Demo",body,btn("hide","Đóng")+actions,"wide");
 if(!editable)all("#panel input").forEach(i=>i.disabled=true);
 else riskInputChanged();
}
function paperDetail(b,side,minutes=1){
 return `<div class="panel card"><h3>${side==="A"?"A · Giữ bảo vệ gốc":"B · Quản lý chủ động"}</h3>
  ${kv([["Giá vào",fmt(b.entry,5)],["Cắt lỗ gốc",fmt(b.original_sl,5)],["Chốt lời gốc",fmt(b.original_tp??b.tp,5)],["Chốt lời cuối",fmt(b.last_tp??b.tp,5)],["Cắt lỗ cuối",fmt(b.last_sl??b.sl,5)],["Giá thoát",fmt(b.exit,5)],
  ["Lý do thoát",human(b.reason)],["Chi phí dự tính",money(b.cost)],["Kết quả ròng",money(b.pnl)]])}
  ${b.verified_minutes!=null?kv([["Nến kết thúc",date(b.closed,true,true)],["Nến đủ tick",fmt(b.verified_minutes)],[minutes===1?"Phút dùng nến M1":"Nến "+frameName(minutes)+" ước tính",fmt(b.estimated_minutes)]]):""}
  ${b.floating&&b.status==="closed"?kv([["Đỉnh ước tính",money(b.floating.peak)],["Đáy ước tính",money(b.floating.low)],["Giảm từ đỉnh · USD",money(b.floating.drawdown)]]):""}
  ${b.adjustments?.length?fold("Cập nhật TP/SL",b.adjustments.map(x=>para(`${date(x[0]>1e11?x[0]/1000:x[0],true,true)} · SL ${fmt(x[1],5)}${x[2]?" · TP "+fmt(x[2],5):""}`)).join("")):""}</div>`;
}
function replayTable(r,id){
 const rows=r.orders.map((x,i)=>{
  const uid="replay-"+i;
  const action=btn("replay","Chi tiết",`aria-expanded="false" aria-controls="${uid}"`,"link");
  const row=tr([date(x.signal,true,true),x.side===1?"Mua":"Bán",signed(x.A.pnl),signed(x.B.pnl),
   `${esc(human(x.A.reason))} / ${esc(human(x.B.reason))}`,action]);
  const meta=kv([["Nến vào · giờ sàn",date(x.A.opened,true,true)],["Khối lượng · lot",fmt(x.lot,4)],
    ["Chênh lệch giá",fmt(x.spread,5)],["Điểm tín hiệu",fmt(x.score,5)],["Rủi ro dự tính · USD",money(x.A.risk)]]);
  return row+`<tr id="${uid}" hidden><td colspan="6">${meta}<div class="two">${paperDetail(x.A,"A",r.policy.profile?.minutes)}${paperDetail(x.B,"B",r.policy.profile?.minutes)}</div></td></tr>`;
 });
 const page=btn("evidence","Trước",`data-ref="${esc(id)}" data-page="${r.page-1}" ${r.page?"":"disabled"}`)+
  ` ${r.page+1} / ${r.pages} `+btn("evidence","Sau",`data-ref="${esc(id)}" data-page="${r.page+1}" ${r.page+1>=r.pages?"disabled":""}`);
 return fold("Quyết định phát lại trên lịch sử",table(["Giờ sàn","Hướng","A · USD","B · USD","Thoát A / B",""],rows)+
   `<div class="pager">${page}</div>`,"historic-orders");
}
function checkedSample(sample){
 if(!sample?.training||!sample.indicators)return "";
 const t=sample.training,i=sample.indicators,d=sample.feedback,show=(v,places=3)=>v==null?"—":fmt(v,places);
 const row=v=>fmt(v.n)+" đã đóng · "+fmt(v.wins)+" thắng · "+(v.mean_r==null?"Chưa có trung bình":"TB "+show(v.mean_r)+" R")+(v.unknown?" · "+fmt(v.unknown)+" chưa rõ":"");
 return titled("Dữ liệu gửi AI để kiểm tra tín hiệu",para(frameName(sample.minutes)+" · "+(sample.side===1?"Mua":"Bán")+" · "+fmt(t.total)+" giao dịch mô phỏng hai hướng trong mẫu học. Chưa kiểm định độc lập.")+
  kv([["Mô phỏng cùng hướng",row(t.same_side)],["Áp dụng TP/SL của khung",row(t.adjusted)],["Chi phí × "+fmt(t.cost_multiple)+" và chậm một nến",row(t.stressed)],
   ["Mẫu Demo cùng hướng",d?.n?row(d):"Chưa có mẫu phù hợp"],["MACD / ATR",show(i.macd_atr)],["MACD trừ đường tín hiệu / ATR",show(i.macd_hist_atr)],
   ["Vị trí trong dải Bollinger",show(i.band_z)+" σ"],["Độ dốc EMA 20 / ATR",show(i.ema_slope_atr)],["Hoạt động tick / trung bình",show(i.tick_activity)],
   ["ATR / trung bình",show(i.atr_ratio)],["Spread / ATR",show(sample.spread_atr)]])+
  para("R là rủi ro ban đầu. Ba kết quả mô phỏng dùng cùng dữ liệu nên không cộng dồn.")+
  (sample.ticks?para(sample.ticks.p_up==null?"Chỉ gửi nhịp và trạng thái giá. Chưa dùng dự báo hướng.":"Ước tính giá tăng sau 4 tick tại lúc xét "+fmt(sample.ticks.p_up*100,1)+"% · chỉ tham khảo."):"")+memoryRows(sample.memory)+panelInfo(sample.council)+
  (sample.missed?para("Tín hiệu bỏ qua cùng khung và hướng · "+fmt(sample.missed.n)+" mô phỏng · Trung bình "+fmt(sample.missed.mean_r,3)+" R."):""));
}
function orderDetail(r){
 if(!r)return;
 const demo=r.book==="demo";
 const side=r.side>0?"Mua":r.side<0?"Bán":"Đứng ngoài";
 const audit=kv([["Thời điểm",date(r.created,true)],["Khung",frameName(r.profile?.minutes||r.costs?.profile?.minutes)],["Mã quyết định",r.id],["Phiên bản",r.strategy],
   ["Điểm tín hiệu",fmt(r.score,4)],["Thời điểm nến gốc",r.signal?date(r.signal,true,true):null]]);
 let body="";
 if(demo){
  const exits={DEAL_REASON_TP:"Chốt lời",DEAL_REASON_SL:"Cắt lỗ",DEAL_REASON_SO:"Sàn đóng do thiếu ký quỹ",DEAL_REASON_EXPERT:"Yêu cầu từ chương trình MT5",DEAL_REASON_CLIENT:"Ứng dụng MT5",DEAL_REASON_MOBILE:"Ứng dụng di động",DEAL_REASON_WEB:"MT5 trên web",DEAL_REASON_ROLLOVER:"Chuyển ngày",DEAL_REASON_VMARGIN:"Điều chỉnh ký quỹ",DEAL_REASON_SPLIT:"Chia tách",DEAL_REASON_CORPORATE_ACTION:"Điều chỉnh của doanh nghiệp"};
  const reason=exits[r.origin]||(r.reason!=null?"MT5 · "+r.reason:r.status==="rejected"?(r.history?.at(-1)?.reason||"Chưa xác định bước từ chối"):"Chưa có xác nhận thoát");
  body=`<div class="line"><div><h2>${side} · XAUUSD</h2><small>${date(r.created,true)} · ${esc(r.rationale||"Chiến lược AI")}</small></div>${badge(human(r.status),r.status==="closed"?"live":"")}</div>
  <div class="three pad"><div><small>Ròng · USD</small><div class="metric">${signed(r.net)}</div></div>
  <div><small>Đã khớp · lot</small><div class="metric">${fmt(r.filled,4)}</div></div>
  <div><small>${r.status==="rejected"?"Lý do từ chối":"Lý do thoát"}</small><h3>${esc(reason)}</h3></div></div>
  <div class="two"><div class="card panel"><h3>Giá và bảo vệ</h3>${kv([["Giá dự kiến",fmt(r.price,5)],["Giá khớp bình quân",fmt(r.actual,5)],["Giá thoát bình quân",fmt(r.exit_price,5)],["Cắt lỗ gốc",fmt(r.sl,5)],["Chốt lời",fmt(r.tp,5)]])}</div>
  <div class="card panel"><h3>Chi phí và kết quả</h3>${kv([["Lãi lỗ trước phí",money(r.profit)],["Hoa hồng",money(r.commission)],["Phí",money(r.fee)],["Swap",money(r.swap)],["Trượt giá vào",fmt(r.slippage,5)]])}</div></div>`;
  if(r.comparison)body+=titled("Đối chiếu với mô phỏng",kv([["Sổ A · quy đổi",money(r.comparison.A)],["Sổ B · quy đổi",money(r.comparison.B)],["Demo so với B",money(r.comparison.net_delta)]])+para(r.comparison.note)+para(r.comparison.lesson));
  if(r.fills.length)body+=fold("Các lần khớp · "+r.fills.length,table(["Mã","Giờ máy chủ","Khối lượng","Giá","Lãi lỗ"],r.fills.map(f=>tr([esc(f.deal),date(f.time/1000,true,true),fmt(f.volume,4),fmt(f.price,5),money(f.profit)]))));
  if(r.protection?.length)body+=fold("Thay đổi bảo vệ",r.protection.map(x=>para(date(x.t,true)+" · "+({tighten:"Đã đề nghị siết",confirmed:"EA đã xác nhận",reduce:"Đề nghị đóng"})[x.phase]+" · SL "+fmt(x.target,5)+(x.target_tp?" · TP "+fmt(x.target_tp,5):"")+" · "+fmt(x.volume,4)+" lot")).join(""));
  if(r.history?.length)body+=fold("Phản hồi từ EA",r.history.map(x=>para(`${date(x.t)} · ${human(x.state)} · ${x.reason||(!x.code?"Chưa rõ bước xử lý":"")}${x.code?" · MT5 "+x.code:""}${x.checked_price?" · Giá EA "+fmt(x.checked_price,5)+" · "+(x.signed_drift<0?"Có lợi":x.signed_drift>0?"Bất lợi":"Chênh")+" "+fmt(x.drift,5):""}`)).join(""));
  const receipt=r.history?.find(x=>x.ea_ms!=null);
  if(r.execution)body+=fold("Giới hạn khi kiểm tra giá",kv([["Bất lợi",fmt(r.execution.adverse,5)],["Có lợi",fmt(r.execution.favorable,5)],["Spread",fmt(r.execution.spread,5)],["Biến động P90",fmt(r.execution.move90,5)],["Số mẫu",fmt(r.execution.samples)]]));
  if(r.timing)body+=fold("Thời gian quan sát trên Mac",kv([["AI · ms",fmt(r.timing.ai_ms)],["Ping MT5 · ms",fmt(r.execution?.ping_ms)],["EA · ms",fmt(receipt?.ea_ms)],["OrderSend · ms",fmt(receipt?.send_ms)],["Tuổi báo giá · ms",fmt(r.timing.quote_age_ms)],["Kiểm tra và lưu · ms",fmt(r.timing.prepare_ms)],["Chuyển sang EA · ms",fmt(r.timing.write_ms)],["Đến phản hồi đầu · ms",fmt(r.timing.response_ms)],["Đến đối chiếu xong · ms",fmt(r.timing.confirmed_ms)]])+para("Hai khoảng cuối tính từ lúc ghi xong yêu cầu, bao gồm thời gian chờ đọc. Chưa có số liệu nếu bị ngắt phiên."));
  if(r.sizing)body+=fold("Cách AI tính lot",kv([["Lệnh Demo tương tự",fmt(r.sizing.samples)],["Chuỗi lỗ",fmt(r.sizing.losses)],["Hệ số ngân sách",fmt(r.sizing.weight,4)],["Tỷ lệ AI chọn",fmt(r.sizing.share)+"%"],["Ngân sách",money(r.sizing.budget)+" USD"],["Rủi ro ước tính mỗi lot",money(r.sizing.per_lot)+" USD"],["Khối lượng gửi EA",fmt(r.sizing.volume,4)+" lot"]]));
  body+=fold("Quyết định gốc",audit+kv([["Vị thế",r.position],["Khối lượng dự kiến",fmt(r.volume,4)],["Còn lại",fmt(r.remaining,4)],["Rủi ro dự tính · USD",money(r.risk)],["Lý do MT5",r.reason]]));
 }else{
  body=`<div class="line"><h2>${side} · XAUUSD</h2>${badge(human(r.status))}</div>`;
  if(r.preview)body+=para("Quan sát công thức trên giá mới, chỉ dùng để nghiên cứu. Không tính vào bằng chứng xin bật Demo.");
  if(r.A)body+=`<div class="two">${paperDetail(r.A,"A")}${paperDetail(r.B,"B")}</div>${para(r.costs.basis)}`;
  if(r.floating)body+=fold("Lãi lỗ thả nổi ước tính của sổ B",kv([["Mức cao nhất",money(r.floating.peak)+" USD"],["Mức thấp nhất",money(r.floating.low)+" USD"],["Giảm từ đỉnh",money(r.floating.drawdown)+" USD"]])+para("Gồm mốc ban đầu và các tick đã thấy, đã tính phí và trượt giá ước tính."));
  if(r.lesson||r.reason)body+=para(r.lesson||r.reason);
  body+=fold("Quyết định gốc",audit+kv([["Khối lượng · lot",fmt(r.lot,4)],["Phương pháp",r.style],["Rủi ro dự tính · USD",money(r.risk)]]));
 }
 const check=r.model_check;
 const review=check?.result?.critique;
 if(demo&&review?.paper_r)body+=titled("Đối chứng tại lúc AI phân tích",kv([["Giữ TP/SL gốc · ảo",fmt(review.paper_r.hold,3)+" R"],["Điều chỉnh · ảo",fmt(review.paper_r.managed,3)+" R"]])+para("Dữ liệu đã có khi gửi yêu cầu. Diễn biến và phí thực tế có thể khác."));
 if(check?.expired_reason)body+=titled("Vì sao không vào lệnh",para(check.expired_reason));
 body+=checkedSample((demo?r.entry_check:check)?.sample);
 if(r.watch_reviews?.length)body+=titled("Theo dõi vị thế · gần nhất",r.watch_reviews.map(watchFacts).join(""));
 if(demo&&r.analysis){
  const a=r.analysis;
  const origin=a.route?(a.route==="ollama"?"Ollama dự phòng":"DeepSeek")+" · Kế hoạch lập lúc "+date(a.planned,true)+" · "+fmt(a.reviews)+" nhận định":a.model;
  body+=titled("Phân tích trước lệnh",para(a.note)+para(origin||a.version));
 }
 if(demo&&r.path)body+=titled("Biến động sau khớp",kv([["Thuận lợi nhất",fmt(r.path.mfe,3)+" R"],["Bất lợi nhất",fmt(r.path.mae,3)+" R"],["Số tick",fmt(r.path.ticks)]])+para("Đo theo khoảng SL ban đầu trước phí."));
 if(check){
  const labels={queued:"Đã xếp hàng",checking:"Đang phân tích",waiting:"Đợi kết nối lại",review:"Cần xem lại",
    uncertain:"Chưa nhận kết quả trước khi thoát",unsettled:"Đợi đối chiếu khớp lệnh",expired:"Tín hiệu hết hiệu lực",
    ready:"Chờ xác nhận",checked:"Đã kiểm tra",abstain:"Đứng ngoài",unavailable:"AI chưa xác minh được",done:"Đã phân tích"};
  const retry=demo&&["review","uncertain","waiting"].includes(check.state);
  body+=titled(demo?"Phân tích sau lệnh":"Kiểm tra trước khi mở Demo",badge(labels[check.state]||"Chờ kiểm tra",check.state==="done"?"live":"")+
    (check.result?para(check.result.note)+para((check.result.model||(check.result.route==="ollama"?"Ollama dự phòng":"Kế hoạch DeepSeek"))+" · "+date(check.at,true)):"")+
    (check.state==="waiting"&&check.due?para("Thử sớm nhất lúc "+date(check.due,true)):"")+
    (retry?btn("reviewOutcome","Xếp lại phân tích trong hạn mức",`data-id="${esc(r.id)}" data-basis="${esc(check.basis)}"`,"link"):""));
 }
 if(r.news?.length)body+=fold("Tin đã biết",r.news.map(para).join("")+(r.event?kv([["Nguồn",r.event.scope],[r.event.calendar?"Giờ sự kiện":"Công bố",date(r.event.calendar?r.event.scheduled:r.event.published,true)],["AI biết lúc",date(r.event.seen??r.event.known,true)],["Địa chỉ",r.event.url]]):""));
 modal(demo?"Chi tiết lệnh Demo":"Quyết định trên sổ ảo",body+evidence(r.ref),"","wide");
}

function metrics(title,k,estimate=false){
 return `<div class="panel card"><div class="line"><h3>${esc(title)}</h3>${badge(estimate?"Mô phỏng":"MT5",estimate?"":"live")}</div>
 <div class="metric">${signed(k.net)} <small>USD</small></div><p>Kết quả ròng đã đóng</p>
 ${kv([["Số lệnh đã đóng",fmt(k.trades)],["Có lãi",fmt(k.wins)],[k.fees!=null?"Phí và trượt giá":"Chi phí",money(k.cost??k.fees)],[k.estimated_minutes!=null?"Giảm từ đỉnh ước tính":"Sụt giảm theo lệnh",money(k.drawdown)],["Lệnh thấp nhất",money(k.worst)],...(k.estimated_minutes!=null?[["Nến thiếu tick",fmt(k.estimated_minutes)]]:k.open==null?[]:[["Đang mở",fmt(k.open)]]),["Chưa rõ",fmt(k.unknown)]])}</div>`;
}
function trainingTable(t,archive=false){
 if(!t?.recent?.length)return "";
 const rows=t.recent.map(v=>{
   const w=v.weeks;
   const sample=v.ref?(fmt(v.trades)+" đã đóng"+(v.unknown?" · "+fmt(v.unknown)+" chưa rõ":"")):"—";
   const end=w?fmt(w.positive)+" dương · "+fmt(w.negative)+" âm"+(w.complete>w.positive+w.negative?" · "+fmt(w.complete-w.positive-w.negative)+" hòa":"")+
               "<small>"+fmt(w.uncertain)+" tuần thiếu kết quả hoặc không có lệnh</small>":"—";
   return tr(["<strong>"+esc(v.title)+"</strong><small>"+frameName(v.minutes)+" · "+date(v.t,true)+"</small>",sample,signed(v.net),end,evidence(v.ref,"Chi tiết")]);
 });
 return `<div class="panel card" ${archive?"":'id="training-report"'}>${fold("Ý tưởng trên mẫu học · "+fmt(t.attempts),
  para("Có "+fmt(t.with_trades)+" lượt tạo được lệnh ảo, với "+fmt(t.distinct)+" công thức khác nhau. Hiển thị "+rows.length+" lượt gần nhất trong kỳ.")+
  para("Cột ròng chỉ tính các lệnh đã đóng của công thức gốc trên sổ B. Các lượt có thể dùng chung dữ liệu nên không cộng kết quả. Chưa kiểm chứng độc lập.")+
  table(["Ý tưởng","Lệnh sổ B","Ròng · USD","Học theo tuần",""],rows),"training")}</div>`;
}
let reportMinutes=0;
const lifecycle={active:"Đang dùng",learning:"Đang học",stale:"Đã cũ",suspended:"Tạm loại",withdrawn:"Rút bằng chứng"};
function memoryRows(data){
 if(!data)return "";
 return Object.entries(data).map(([k,v])=>`<div class="pad"><b>${k==="demo"?"Trường hợp tương tự trên Demo":"Tín hiệu từ chối · mô phỏng B"}</b>
 ${para(fmt(v.n)+" trường hợp · trung bình "+fmt(v.mean_r,3)+" R · thấp nhất "+fmt(v.worst_r,3)+" R · chuỗi lỗ "+fmt(v.loss_streak))}
 <small>Trọng số ${fmt(v.weight,3)}${v.provisional?" · Mẫu còn ít":""}</small></div>`).join("");
}
function strategyPanel(){
 const a=S.adaptation;
 if(!a)return "";
 const labels={active:"Đang áp dụng",frozen:"Chờ nến mới",qualified:"Đã kiểm chứng, chưa áp dụng",rejected:"Giữ chiến lược gốc",restored:"Đã quay lại bản gốc",withdrawn:"Dừng so sánh",past:"Phiên cũ",replaced:"Đã thay thế",missing:"Thiếu nến",unconfirmed:"Chưa xác minh"};
 const state=a.authorized?(a.active.length?"Đang dùng chiến lược mới trên "+a.active.map(frameName).join(", "):"Đã cho phép · Đang giữ chiến lược đã duyệt"):"Chưa cấp quyền tự đổi chiến lược trong phiên này.";
 const rows=a.recent.map(r=>tr([frameName(r.minutes)+"<br><small>"+date(r.at,true)+"</small>",badge(labels[r.state]||"Đang kiểm tra",r.state==="active"?"live":""),
 r.state==="frozen"?fmt(r.progress)+" / "+fmt(r.need)+" nến":r.blocks?fmt(r.wins)+" / "+fmt(r.blocks)+" nhóm tốt hơn":"—",
 r.blocks?signed(r.old)+" / "+signed(r.new):"—",r.blocks?signed(r.stressed):"—"]));
 const detail=rows.length?table(["Khung","Kết quả","So sánh","Cũ / mới · USD","Tăng phí · USD"],rows):para("Chưa có lượt so sánh phù hợp.");
 return fold("Đối chứng và thay chiến lược",para(state)+(a.message?para(a.message):"")+detail+
 para("Chốt hai phương án trước khi có nến kiểm tra. Sổ mô phỏng dùng cùng vốn và điều kiện, sau đó thử lại với chi phí tăng và vào chậm một nến. Cột tăng phí là kết quả phương án mới.")+
 para("Chỉ đổi khi tài khoản trống và còn quyền. Tự quay về bản đã duyệt nếu ba lệnh gần nhất cùng lỗ hoặc tổng tối đa tám lệnh gần nhất giảm từ 3 R, sau khi có ít nhất ba lệnh đã đối chiếu."),"strategy-test");
}
function experiencePanel(){
 const x=S.experience,t=S.tick_learning,w=S.oversight;
 const pulse=t?.seen?kv([["Đã xử lý",fmt(t.seen)+" tick · "+fmt(t.gaps)+" lần ngắt"],["Đã có kết quả",fmt(t.scored)+" dự báo · "+fmt(t.ties)+" lần giá ngang"],
  ["Giá tăng sau 4 tick",!t.fresh?"Chờ tick mới":t.supported?fmt(t.forecast*100,1)+"% · thử nghiệm":"Chưa dùng dự báo hướng"],["Sai số Brier / mốc 50%",fmt(t.brier,5)+" / "+fmt(t.baseline,5)],
  ["Trạng thái",t.drift?"Sai số gần đây tăng":t.scored<64?"Đang tích lũy":t.supported?"Tốt hơn mốc 50% trên mẫu này":"Chưa vượt mốc trung tính"]])+para("Học trên tick MT5 đã lưu, theo thứ tự. Điểm Brier thấp hơn là tốt hơn. Dự báo hướng giá ngắn hạn không phản ánh xác suất thắng lệnh."):"";
 const status=x?kv([["Đã xét",fmt(x.decisions)+" tín hiệu · "+fmt(x.expired)+" hết hạn · "+fmt(x.unavailable)+" thiếu phản hồi"],
 ["Đã phân tích kết quả Demo",fmt(x.reviewed)+" / "+fmt(x.executed)],
 ["Đứng ngoài có đủ hai sổ ảo",fmt(x.declined)+" · "+fmt(x.avoided)+" tránh lỗ · "+fmt(x.missed)+" bỏ lỡ lãi"],
 ["Nếu theo sổ B các lượt từ chối",fmt(x.declined_r,3)+" R"],
 ["Đủ A, B và Demo",fmt(x.matched)+" bộ so sánh"],["A giữ nguyên / B chủ động",x.matched?fmt(x.a_r,3)+" / "+fmt(x.b_r,3)+" R":"Chưa đủ mẫu"],
 ["Demo / chênh so với B",x.matched?fmt(x.demo_r,3)+" / "+fmt(x.demo_minus_b,3)+" R":"Chưa đủ mẫu"]])+
 para("Tối đa "+fmt(x.window)+" tín hiệu đã xét gần nhất, ngoài bộ lọc kỳ. Chỉ so sánh khi từng sổ đã đóng và có dữ liệu chi phí. R tính theo rủi ro gốc của từng sổ. Chênh lệch có thể do thời điểm khớp, giá hoặc phí."):"";
 const lesson=(c,m,side,trend,news)=>frameName(m)+" · "+(side>0?"Mua":"Bán")+" · "+(trend>0?"thuận EMA":trend<0?"ngược EMA":"sát EMA")+(news?" · tin":"")+" · "+(c==="demo"?"Demo":"Từ chối (ảo)");
 const rules=x?.rules?.length?table(["Nhóm tình huống","Mẫu","Trọng số","Trạng thái"],x.rules.map(r=>tr([esc(lesson(r.channel,r.minutes,r.side,r.trend,r.event)),fmt(r.n),fmt(r.weight,3),badge(lifecycle[r.state],r.state==="active"?"live":"")]))):para("Chưa có nhóm tình huống đã xác minh.");
 const updates=(x?.changes||[]).map(r=>tr([date(r.t,true),esc(lesson(...r.scope)),esc(lifecycle[r.state]),fmt(r.n)]) );
 const memory=rules+para("Đối chiếu cùng khung, hướng, vị trí so với EMA và bối cảnh tin. Trọng số giảm theo thời gian. Khi bằng chứng đảo chiều hoặc quá cũ, TRACE ngừng dùng nhóm đó và lưu lịch sử thay đổi.")+
 (updates.length?fold("Thay đổi gần nhất",table(["Thời điểm","Nhóm","Trạng thái","Mẫu"],updates)):"");
 return titled("Học từ quyết định",`<article class="panel card"><div class="line"><b>Quan sát trên Mac · mọi khung</b>${btn("usage","Token và chi phí","","link")}</div>
 ${w?.last?fold("Lượt đánh giá vị thế gần nhất",watchFacts(w.last)):""}
 ${fold("Theo dõi từng tick",pulse||para("Chờ dữ liệu MT5."),"ticks-learn")}
 ${fold("Tín hiệu, lệnh Demo và phương án giả định",status||para("Đang đối chiếu sổ lệnh."),"case-audit")}
 ${fold("Trí nhớ và độ tin cậy",memory,"memory-weights")}
 ${strategyPanel()}</article>`);
}
const regimeNames={up:"Xu hướng tăng",down:"Xu hướng giảm",break:"Phá biên",fake:"Phá biên rồi quay lại",fading:"Đà suy yếu",squeeze:"Co hẹp",expanding:"Biến động tăng",spread:"Spread cao",news:"Có sự kiện",shock:"Biến động đột ngột",noise:"Nhiễu",quiet:"Ít biến động",wide:"Biên rộng",range:"Đi ngang",unknown:"Chưa xác định"};
const methodNames={formula:"Công thức mới",trend:"Xu hướng",revert:"Hồi về trung bình",histogram:"Động lượng MACD",strength:"Sức mạnh xu hướng",pressure:"Áp lực mua bán",breakout:"Phá biên",momentum:"Động lượng",stoch:"Dao động giá",flow:"Dòng tiền ước tính",volume:"Hoạt động tick",squeeze:"Biên độ thu hẹp",failed:"Phá biên thất bại",structure:"Cấu trúc",pullback:"Nhịp điều chỉnh",wicks:"Bóng nến",noise:"Hiệu suất biến động",reversal:"Đảo chiều",slope:"Độ dốc",confluence:"Đồng thuận",impulse:"Xung lực",gap:"Khoảng trống giá",shock:"Giá biến động mạnh"};
function panelInfo(p){
 if(!p?.opinions?.length)return "";
 const label=p.scope==="trained"?"Hội đồng đã huấn luyện":"Nhóm chỉ báo tham khảo";
 const regime=regimeNames[p.regime?.state]||"Chưa xác định";
 const votes=p.opinions.map(v=>{
  const name=methodNames[v.method]||(v.method.startsWith("ma_")?"Tổ hợp MA ":"Kết hợp ")+(1+Number(v.method.split("_").pop()));
  return tr([esc(name),fmt(v.weight*100,1)+"%",fmt(v.vote,3)]);
 });
 const direction=p.score===0?"Chưa rõ hướng":p.score>0?"Nghiêng tăng":"Nghiêng giảm";
 return fold(label+" · "+regime,para(direction+" · "+fmt(p.score,3)+" trên thang từ −1 đến 1. Đây là điểm hướng, không phải xác suất thắng.")+
    table(["Thành phần","Trọng số","Điểm"],votes)+
    para(p.scope==="trained"?"Chiến lược dùng trọng số đã chốt theo trạng thái thị trường.":"Dùng để phản biện tín hiệu của chiến lược đã duyệt. Nhóm tham khảo không tự tạo lệnh."),"panel-votes");
}
function panelEvidence(p){
 if(!p?.recipes)return "";
 const methods=Object.entries(p.recipes).map(([name,expr])=>`<div class="method-rule"><b>${esc(methodNames[name]||name)}</b>
 <small>Thay đổi điểm khi có thành phần này · ${fmt(p.without?.[name],5)}</small><pre>${esc(expr)}</pre></div>`).join("");
 const folds=table(["Lượt","Toàn mẫu học","Phần gần nhất"],(p.windows||[]).map((w,i)=>tr([i+1,fmt(w.full,5),fmt(w.recent,5)])));
 const variants=p.exits?.variants;
 const exits=variants?.length?fold("Cách quản lý thử trên cùng tín hiệu",table(["Giới hạn giữ","Lệnh","Ròng B · USD","Điểm khi tăng phí"],variants.map(v=>tr([v.rule?fmt(v.rule.bars)+" nến":"Gốc",v.n,signed(v.net),fmt(v.adverse,4)])))+
  para(p.exits.selected?"Có ứng viên cần kiểm chứng tiếp trước khi được sử dụng.":"Giữ cách quản lý gốc."),"exit-variants"):"";
 return titled("Cách AI chọn chỉ báo",kv([["Thư viện",fmt(p.catalog)+" chuỗi dữ liệu · "+fmt(p.averages)+" loại MA"],["Công thức đã thử",fmt(p.tried)],["Thành phần được giữ",fmt(p.members.length)],["Khoảng dữ liệu học",p.choice==="recent"?"Phần gần nhất":"Toàn bộ mẫu học"]])+
  para("So sánh trên mẫu học, đã gộp các phiếu trùng. Các điểm này chưa phải kết quả độc lập.")+
  fold("Công thức và đóng góp",methods,"panel-recipes")+fold("So sánh cách chọn dữ liệu học",folds,"panel-learning")+exits);
}
function labProgress(){
 const r=S.study_lab;
 if(!r?.criteria)return titled("Tiến bộ của TRACE",`<div class="panel card">${para("Chờ lượt đối chiếu đầu tiên. Kết quả Demo và cơ hội giả định được ghi riêng.")}</div>`);
 const c=r.criteria;
 const value=v=>v==null?"Chưa đủ mẫu":fmt(v,3)+" R";
 const pairs={r22:"Chiến lược R22.1 đã lưu",management:"Giữ nguyên TP/SL",memory:"Bỏ bộ lọc kinh nghiệm",deepseek:"Bỏ phiếu DeepSeek",ollama:"Bỏ phiếu Ollama"};
 const comparisons=Object.entries(pairs).map(([k,label])=>{
   const v=r.compare?.[k];
   return tr([esc(label),fmt(v?.n||0),fmt(v?.separate||0),value(v?.gain),v?.n?fmt(v.better)+" / "+fmt(v.worse):"—"]);
 });
 const labels={competing:"Cạnh tranh giữa các khung",conflict:"Tín hiệu trái hướng",position:"Đang giữ vị thế",busy:"Chờ AI rảnh",late:"Chưa xét kịp",expired:"Hết hạn",abstain:"AI đứng ngoài",rejected:"Lệnh bị từ chối",cancelled:"Đã hủy",unavailable:"Thiếu phản hồi",blocked:"Chưa đủ điều kiện",unresolved:"Chưa đối chiếu"};
 const missed=Object.entries(r.missed||{}).map(([k,v])=>tr([esc(labels[k]||"Khác"),v.n,v.wins,value(v.mean_r)]));
 const cap=r.portfolio||{};
 const trials=(cap.trials||[]).map(v=>tr([v.slots,v.mix==="same"?"Cùng hướng":v.mix==="mixed"?"Cho phép ngược hướng":"Một lệnh",v.n,money(v.peak),signed(v.net),money(v.stress)]));
 const suggestion=cap.suggested;
 const risk=para("Chỉ mô phỏng. Giới hạn Demo vẫn là một vị thế. Không có lệnh nào được gửi từ bảng này.")+
  (trials.length&&r.matched?table(["Số vị thế","Kết hợp","Lượt","Rủi ro cao nhất · USD","Ròng · USD","Sụt giảm giả định · USD"],trials):para("Chưa đủ đường giá khép kín để mô phỏng."))+
  para("Sụt giảm giả định cộng các mức bất lợi của vị thế đang mở. Các mức này có thể xảy ra khác thời điểm.")+
  (suggestion?para("Đề xuất nghiên cứu · "+suggestion.slots+" vị thế "+(suggestion.mix==="same"?"cùng hướng":"có thể trái hướng")+", tổng rủi ro "+money(suggestion.risk)+" USD. Cần anh duyệt riêng."):para("Chưa có đề xuất thay giới hạn."));
 const models=(r.models||[]).map(v=>tr([v.model==="ollama"?"Ollama":"DeepSeek",fmt(v.frames),fmt(v.measured),fmt(v.seconds,1)+" giây",fmt(v.avoided),fmt(v.missed),value(v.mean_r)]));
 const sources=(r.reading?.rows||[]).map(v=>`<div class="line setting"><div><b>${esc(v.publisher)}</b><small>${esc(v.tier==="preprint"?"Bản thảo nghiên cứu":"Nguồn tổ chức")} · ${frameName(v.minutes)} · ${esc(({internal:"Đã thử nội bộ",qualified:"Qua kiểm tra lịch sử",independent:"Đã kiểm tra độc lập"})[v.stage]||"Giả thuyết")}</small></div>${evidence(v.ref,"Xem cách thử")}</div>`);
 const timelines=Object.entries(r.windows||{}).map(([days,w])=>tr([fmt(Number(days))+" ngày",fmt(w.n),fmt(w.wins),value(w.mean_r)]));
 const days=(r.history||[]).map(h=>tr([date(h.stamp,true),fmt(h.demo),fmt(h.n),value(h.gain)]));
 return titled("Tiến bộ của TRACE",`<div class="panel card lab-progress"><div class="line"><b>${esc(date(r.stamp,true))}</b>
 ${badge(r.drift?"Cần xem lại":"Cập nhật theo dữ liệu",r.drift?"warn":"")}</div>
 <p class="sub">Cửa sổ 30 ngày gần nhất · Tối đa 2.500 cơ hội. R là một đơn vị rủi ro ban đầu. Các khoảng này độc lập với bộ lọc kỳ ở trên.</p>
 ${kv([["Lệnh Demo đã đóng",fmt(c.closed)],["Trung bình sau phí",value(c.mean_r)],["Cơ hội mô phỏng đủ dữ liệu",fmt(r.matched)],["Đang theo dõi / thiếu tick",fmt(r.open)+" / "+fmt(r.unknown)]])}
 ${(r.suggestions||[]).map(para).join("")}${r.diagnostic?para(r.diagnostic):""}
 ${fold("Lệnh Demo và diễn biến sau khớp",table(["Khoảng","Lệnh","Thắng","Trung bình"],timelines)+
 kv([["Lệnh đủ tick",fmt(r.paths)],["Đi thuận nhiều nhất · bình quân",value(c.mfe)],["Đi ngược nhiều nhất · bình quân",value(c.mae)]])+
 para("Đo theo khoảng cắt lỗ gốc và giá có thể thoát, trước phí. Chỉ tính vị thế TRACE đã đóng và đối chiếu."),"lab-demo")}
 ${fold("Đối chứng cùng cơ hội",table(["Đối chứng","Cặp","Không chồng lấn","Chênh lệch TB","Tốt / kém hơn"],comparisons)+
 para("Trung bình tính trên tất cả các cặp. Cột không chồng lấn chỉ đếm những khoảng riêng trong thời gian. Dấu dương nghĩa là phương án đang xét cao hơn đối chứng. R22.1 chỉ so chiến lược cùng khung, cùng lúc có tín hiệu. Bỏ từng phiếu là mô phỏng bộ lọc trên cùng giá, không tái hiện lời đáp AI và không gọi thêm API."),"compare-shadow")}
 ${fold("Cơ hội đã bỏ qua",missed.length?table(["Nguyên nhân","Mẫu","Giả định có lãi","Trung bình"],missed)+para("Các cơ hội có thể chồng thời gian. Không cộng vào kết quả Demo."):para("Chưa có cơ hội bị bỏ qua đã đủ dữ liệu."),"missed-shadow")}
 ${fold("Đóng góp của hai AI",models.length?table(["AI","Khung đã xét","Đủ dữ liệu","Thời gian TB","Tránh lỗ","Bỏ lỡ","TB mỗi cơ hội"],models)+para("Mỗi phiên bản tính riêng theo tín hiệu có thể đối chiếu. Đứng ngoài được tính 0 R. Thống kê giả định, không phải lợi nhuận tài khoản."):para("Chờ các kế hoạch có kết quả để đối chiếu."),"peer-results")}
 ${fold("Giới hạn vị thế giả định",risk,"risk-shadow")}
 ${fold("Nguồn tài liệu và thử nghiệm",sources.length?sources.join(""):para("Chưa có tài liệu gắn với lần thử đủ mốc thời gian."),"reading-lab")}
 ${days.length>1?fold("Các lần tổng kết gần nhất",table(["Lần lưu","Demo 24 giờ","Mẫu 30 ngày","So với R22.1"],days),"lab-series"):""}
 </div>`);
}
function reportView(){
 const r=S.report,check=S.model_comparison;
 const minutes=reportMinutes||S.viewed_minutes;
 const books=r.frame_books.find(v=>v.minutes===minutes);
 const periods=r.frame_books.map(v=>btn("reportFrame",frameName(v.minutes),
     `data-minutes="${v.minutes}" aria-pressed="${v.minutes===minutes}"`,v.minutes===minutes?"selected":"")).join("");
 const generations=r.generations.length?table(["Giai đoạn thử","Phương pháp","Kết quả kiểm tra","A · USD","B · USD",""],
 r.generations.map(x=>tr([frameName(x.minutes)+" · "+date(x.t,true),`<strong>${esc(x.name)}</strong><small>${esc(x.proposal)}</small>`,
   badge(x.independent?human(x.state):"Chưa độc lập",x.state==="qualified"?"live":""),signed(x.A?.net),signed(x.B?.net),evidence(x.id,"Chi tiết")]))):
 empty("Chưa so sánh chiến lược trong kỳ","Kết quả kiểm tra lịch sử và các phiên bản bị loại sẽ xuất hiện tại đây.","flask");
 set("#reports",`<div class="page-top"><div><h1>Báo cáo</h1><p>${esc(r.label)} · XAUUSD · Exness Demo</p></div>
 <div class="switch panel">${Object.entries({day:"Ngày",week:"Tuần",month:"Tháng",all:"Toàn kỳ"}).map(([key,title])=>
 btn("period",title,`data-period="${key}"`,r.period===key?"selected":"")).join("")}</div></div>
 <div class="line report-periods"><small>Demo gồm mọi lệnh của TRACE. Chọn khung để xem riêng hai sổ ảo.</small>
 <div class="switch panel" aria-label="Chọn khung xem sổ ảo">${periods}</div></div>
 <div class="three">${metrics("Demo",r.demo)}${metrics(frameName(minutes)+" · A giữ nguyên",books.A,true)}${metrics(frameName(minutes)+" · B chủ động",books.B,true)}</div>
 <div class="line" style="margin-top:12px"><small>${esc(r.basis)}</small>
 ${r.period!=="all"?`<div class="row">${btn("period","Kỳ trước",`data-period="${r.period}" data-back="${r.back+1}"`,"bare")}${btn("period","Kỳ sau",`data-period="${r.period}" data-back="${r.back-1}" ${!r.back?"disabled":""}`,"bare")}</div>`:""}</div>
 ${r.previews?para(fmt(r.previews)+" quyết định thử công thức trên sổ ảo trong kỳ, gồm cả lượt đứng ngoài. Không dùng các lượt này để xét bật Demo."):""}
 ${r.fees_estimated?`<p class="hint">Hai sổ có khoản chi phí ước tính. Chưa đủ bằng chứng đối chiếu.</p>`:""}
 ${experiencePanel()}
 <div class="section-heading"><h2>Tổng kết trong kỳ</h2></div>
 <div class="two">
 <article class="panel card"><h3>Tài khoản và rủi ro</h3>${kv([
 ["Đỉnh quan sát · USD",money(r.equity.peak)],["Mức giảm lớn nhất · USD",money(r.equity.max_loss)],["Tỷ lệ sụt giảm",r.equity.max_pct==null?"—":fmt(r.equity.max_pct,3)+"%"],["Phút có quan sát",fmt(r.equity.minutes)],["Yêu cầu bị từ chối",r.demo.denied],["Sự cố, cảnh báo",fmt(r.incident_count)]])}</article>
 <article class="panel card"><h3>Nghiên cứu của AI</h3>${kv([
 ["Ý tưởng thử trên mẫu học",r.ideas??0],["Lượt so sánh chiến lược",r.experiments],["Lượt kiểm tra độc lập",r.tested],["Đạt bước lịch sử",r.qualified],["Phiên bản bị loại",r.rejected],["Lượt thử lỗi",r.failures],["Quyết định đứng ngoài",r.avoided]])}</article>
 </div>
 ${r.lessons?.length?titled("Kinh nghiệm từ lệnh đã đóng",`<div class="panel card">${r.lessons.map(v=>fold(v.book+" · "+v.strategy.slice(0,10)+" · "+fmt(v.trades)+" lệnh",para(v.note)+kv([
 ["Lãi lỗ ròng",money(v.net)+" USD"],["Chi phí",money(v.fees)+" USD"],["Lệnh thấp nhất",money(v.worst)+" USD"],
 ["Swap",money(v.swap)],["Trượt giá trung bình",fmt(v.slip,6)],["Mẫu dùng phí ước tính",fmt(v.estimated)],
 ["Đóng đầu tiên",date(v.first/1000,true)],["Đóng gần nhất",date(v.last/1000,true)]])+para("Đây là kết quả quan sát của phiên bản này. Không tự đổi chiến lược hay quyền."))).join("")}</div>`):""}
 ${labProgress()}
 ${trainingTable(r.training)}
 ${titled("So sánh các thế hệ",generations)}
 ${titled("Khả năng đọc dữ kiện trên Mac",`<div class="panel card"><div class="line"><div><h3>Model gốc, trí nhớ và công cụ</h3>
 <p class="sub">${check?"Lần gần nhất · "+date(check.started,true)+" · "+check.scores.map(s=>s+"/"+check.n).join(" · "):"Cùng một bộ câu hỏi giả lập về rủi ro và dữ liệu."}</p></div>
 ${btn("compare",S.comparing?"Đang kiểm tra":"So sánh trên Mac",S.comparing||S.offline||!S.model.ready||S.service.provider!=="ollama"||!S.settings.research?"disabled":"")}</div>
 ${check?evidence(check.ref,"Xem từng câu"):""}</div>`)}
 ${deskReport()}
 ${S.reviews?.length?titled(S.reviews.some(x=>x.state==="pending")?"Đề xuất cần anh duyệt":"Lịch sử quyết định trên Mac",`<div class="panel card"><p class="sub">Anh có thể để sau. Nghiên cứu vẫn tiếp tục. Duyệt hướng thử chưa cho phép thay mô hình, huấn luyện hay phát sinh chi phí.</p>${S.reviews.map(x=>`<div class="line setting"><div><b>${esc(x.title)}</b><small>${esc(reviewState(x.state))} · ${date(x.t,true)}</small></div>${evidence(x.id,"Xem hồ sơ")}</div>`).join("")}</div>`):""}
 ${r.incidents.length?titled("Sự cố và phục hồi",`<div class="panel card">${r.incidents.map(i=>`<div class="line setting"><span>${esc(i.title)}</span><small>${date(i.t,true)}</small>${evidence(i.ref)}</div>`).join("")}</div>`):""}`);
}
const reviewState=v=>({auto:"AI tự kiểm tra",accept:"Đã duyệt hướng thử",review:"Cần xem lại",reject:"Đã từ chối",pending:"Chờ anh duyệt"})[v]||"";
function trainingInputs(p){
 if(p?.scope!=="training"||!p.quantiles)return "";
 const labels={atr:"ATR",volume:"Số tick",spread:"Spread · điểm",rsi:"RSI",ema_gap_atr:"Khoảng cách tới EMA / ATR",range_atr:"Biên độ / ATR"};
 const bands={narrow:"Hẹp",regular:"Vừa",wide:"Rộng"};
 const dist=table(["Đại lượng","10%","Trung vị","90%"],Object.entries(p.quantiles).map(([k,v])=>tr([esc(labels[k]||k),...v.map(n=>fmt(n,5))])));
 const groups=p.samples.length?table(["Số nến tới","Biên độ","Mẫu","Cùng hướng","Trung bình · ATR"],p.samples.map(x=>
   tr([fmt(x.bars),esc(bands[x.group]),fmt(x.n),fmt(x.aligned),fmt(x.mean_atr,5)]))):para("Chưa có đoạn liên tục phù hợp.");
 return fold("Dữ liệu học đã đưa cho AI",kv([["Nến "+(p.timeframe||"M1"),fmt(p.count)],["Nến tăng",fmt(p.positive_bars)],
 ["Từ · giờ sàn",date(p.start,true,true)],["Đến · giờ sàn",date(p.through,true,true)]])+
 para("Các mốc 10%, 50% và 90% cho biết mức thấp, trung vị và mức cao trên mẫu học.")+dist+
 para("Biên độ nến chia cho ATR. Hai mốc chia nhóm hẹp, vừa và rộng là "+p.range_quartiles.map(v=>fmt(v,5)).join(" và ")+".")+
 groups+para("Tính từ giá mở kế tiếp đến giá đóng sau số nến đã ghi, theo hướng thân nến gốc. Số âm là ngược hướng. Mỗi kỳ đo dùng các mẫu không chồng lấn, bỏ qua nến không có thân, khoảng ngắt và lúc sang ngày. Chưa trừ chi phí."),"input-profile");
}
function weeklyEvidence(h){
 if(!h||h.scope!=="training")return "";
 const unit=h.block_weeks>1?"Đợt":"Tuần";
 const top=table(["Phương pháp",unit+" đủ dữ kiện",unit+" dương",unit+" âm","Trung vị · USD","Thấp nhất · USD"],h.summary.map(v=>
    tr([esc(v.name),fmt(v.complete)+" / "+fmt(h.weeks.length),fmt(v.positive),fmt(v.negative),money(v.median),money(v.worst)])));
 let rows=h.weeks.map(w=>fold(date(w.start,true,true)+" – "+date(w.end,true,true),
     kv([["Số nến",fmt(w.n)],["Kết thúc học",date(w.through,true,true)],["Thử từ",date(w.test,true,true)],["Dấu dữ liệu",w.ref]])+
     table(["Phương pháp","Đã đóng · B","Chưa rõ · B","Ròng A","Ròng B","Sụt giảm B"],w.results.map(v=>
         tr([esc(v.name),fmt(v.n),fmt(v.unknown),v.unclear_a?"Chưa rõ":money(v.a),v.unknown?"Chưa rõ":money(v.net),v.unknown?"Chưa rõ":money(v.drawdown)]))))).join("");
 return fold((h.block_weeks>1?"Học theo đợt "+fmt(h.block_weeks)+" tuần":"Học lại theo tuần")+" · "+fmt(h.count)+" nến "+frameName(h.costs?.profile?.minutes),para(h.note)+top+para("So sánh sổ B. Các mốc thời gian theo giờ sàn.")+rows,"weekly");
}
function forecastEvidence(r){
 if(!r?.checks?.length)return "";
 const titles={correlation:"Tương quan với biến động giá",hit_rate:"Tỷ lệ đúng hướng",signed_atr:"Biến động theo hướng dự báo · ATR"};
 const outcomes={rejected:"Bị bác bỏ",observed:"Chưa bị bác bỏ",unknown:"Chưa đủ bằng chứng"};
 const rows=r.checks.map((item,i)=>{
   const m=r.measurements?.[i],p=item.check;
   if(!m)return para(item.title+" · Chưa mở được giai đoạn kiểm tra riêng.");
   const number=n=>n==null?"Chưa xác định":p.metric==="hit_rate"?fmt(100*n,2)+"%":fmt(n,4);
   return `<article class="setting"><b>${esc(item.title)}</b> ${badge(outcomes[m.verdict])}
     ${kv([["Phép đo",titles[p.metric]],["Số nến dự báo",p.bars],["Ngưỡng đã chốt",number(m.minimum)],
       ["Đo trên dữ liệu kiểm tra",number(m.value)],["Mẫu không chồng lấn",fmt(m.n)],["Mẫu đã bỏ qua",fmt(m.skipped)]])}
     ${para(m.rule)}</article>`;
 }).join("");
 return `<section id="hypotheses"><h3>Kiểm chứng giả thuyết</h3>${rows}
     ${para("Đây là phép đo tín hiệu trước chi phí. Việc đánh giá chiến lược và quyền giao dịch được xét riêng.")}</section>`;
}
function showEvidence(obj,id){
 if(obj.kind==="learning-demo/1"&&obj.lesson){
  const l=obj.lesson;
  modal("Bài học dùng cho Demo",badge("Chưa kiểm chứng độc lập","amber")+kv([["Phương pháp",l.policy.style],["Khung",frameName(obj.profile.minutes)],["Nến cuối của mẫu · giờ sàn",date(l.through,true,true)],["Giao dịch trong mẫu học",fmt(l.examples)],["Lô tối thiểu",fmt(obj.lot,4)]])+evidence(l.training,"Xem bài học gốc"),btn("hide","Đóng"),"wide");
  return;
 }
 // Completed trials wrap a record. Drafts and exploratory records use experiment for source code.
 const r=obj.report,e=r&&obj.experiment&&typeof obj.experiment==="object"?obj.experiment:obj;
 if(obj.scope==="training"&&obj.origin&&obj.state){
  const methods={factor:"Công thức",ridge:"Hồi quy",q:"Học tăng cường"};
  const body=badge(stageName(obj.state),obj.state==="candidate"?"live":"")+para(obj.reason)+kv([
   ["Khung",frameName(obj.minutes)],["Nến dùng để học",fmt(obj.count)],["Mốc cuối · giờ sàn",date(obj.boundary,true,true)],
   ["Đối chiếu trong phòng thử",obj.check?.equivalent?"Khớp "+fmt(obj.check.count-120)+" điểm sau 120 nến đầu":"Chưa xác nhận khớp"],
   ["Cách điều chỉnh",obj.change]])+(obj.formula?fold("Công thức đã đối chiếu",`<pre>${esc(obj.formula)}</pre>`):"")+
   (obj.stats?table(["Phương pháp","Lệnh","Ròng · USD","Tăng phí và trễ · USD","Chưa rõ"],obj.stats.map(s=>
    tr([esc(methods[s.method]),fmt(s.trades),signed(s.net),signed(s.stress),fmt(s.unknown)])))+para(obj.costs.basis):"")+
   para("Thử trên phần dữ liệu học, dùng sổ B và tăng chi phí 50% kèm trễ một nến. Phải kiểm tra độc lập trước khi có thể xin duyệt Demo.")+
   `<div class="cluster">${evidence(obj.origin,"Hồ sơ gốc")}${evidence(obj.previous,"Phiên bản trước")}</div>`;
  modal(obj.title,body,btn("hide","Đóng"),"wide");return;
 }
 if(obj.source==="Exness"&&obj.versions){
  const body=badge(obj.action==="watch"?"Tiếp tục quan sát":"Đứng ngoài")+para(obj.title+" · Giữ tối đa "+obj.seconds+" giây")+
   kv([["Số phương án",fmt(obj.versions)],["Từ · giờ sàn",date(obj.start/1000,true,true)],["Đến · giờ sàn",date(obj.end/1000,true,true)],
   ["Tick dùng được",fmt(obj.n)],["Phút đã đối chiếu",fmt(obj.verified)+" / "+fmt(obj.minutes)],
   ["Tốc độ · tick/giây",fmt(obj.speed)],["Spread trung vị · USD/oz",fmt(obj.spread,4)],
   ["Biến động tuyệt đối · USD/oz mỗi giây",fmt(obj.velocity,5)],["Gia tốc tuyệt đối · USD/oz mỗi giây²",fmt(obj.acceleration,5)],
   ["Mẫu phá vỡ / đảo chiều",fmt(obj.breakouts)+" / "+fmt(obj.reversals)],["Khối lượng · lot",fmt(obj.costs.lot,4)],["Trễ giả định",fmt(obj.latency)+" ms"]])+
   microTable(obj)+para(obj.costs.basis)+para("Mô phỏng trên tick Exness đã đối chiếu với M1. Cột chưa rõ đếm lần thiếu giá ra. Kết quả thử nội bộ chưa cấp quyền giao dịch.");
  modal("Scalping · "+obj.source,body,btn("hide","Đóng"),"wide");return;
 }
 if(obj.source==="Dukascopy"&&obj.basis==="Exness"){
  const s=obj.sentiment;
  let body=badge(obj.status==="compared"?"Đã so sánh":"Chờ đủ dữ liệu")+
   kv([["Phút có ở hai nguồn",fmt(obj.matched)],["Phút dùng để thử tick",fmt(obj.minutes)],["Giờ sàn trừ UTC · giây",fmt(obj.clock)],["Giới hạn mẫu · UTC",date(obj.cutoff,true,true)]])+
   para("Hai nguồn được tính riêng. So sánh theo độ lệch đồng hồ quan sát được, dùng cùng giả định chi phí Exness. Chỉ dùng để nghiên cứu.");
  if(obj.exness&&obj.reference)body+=para(obj.exness.title+" · "+fmt(obj.exness.seconds)+" giây")+titled("Exness",microTable(obj.exness))+titled("Dukascopy",microTable(obj.reference));
  for(const p of obj.formulas)body+=fold(p.title,para(p.exness.rule)+table(["Mẫu riêng","Số lần","Giá trị"],[["Exness",p.exness],["Dukascopy",p.reference]].map(([label,v])=>tr([label,fmt(v.n),fmt(v.value,6)])))+evidence(p.ref,"Hồ sơ"));
  body+=titled("SWFX · 30 phút sau khi nhận",kv([["Mẫu không chồng lấn",fmt(s.n)],["Cùng chiều / ngược chiều",fmt(s.aligned)+" / "+fmt(s.contrary)],["Thay đổi trung bình theo bên đa số · USD/oz",fmt(s.mean,5)]]));
  body+=walkPanel(obj.walk);
  if(obj.news?.length)body+=titled("Phản ứng giá Dukascopy",obj.news.map(x=>reactionView(x)+(x.copyright?para(x.copyright):"")).join(""));
  modal("Đối chứng riêng từng nguồn",body,btn("hide","Đóng"),"wide");return;
 }
 if(["4B","28C"].includes(obj.kind)){
  const line=(action,label)=>btn("review",label,`data-id="${id}" data-value="${action}_proposal"`,action==="accept"?"primary":"");
  const content=badge(reviewState(obj.state))+para(obj.scope)+kv([["Kết quả thử",obj.evidence_note],["Điều cần kiểm tra",obj.check],["Cách trở về bản cũ",obj.rollback],["Chi phí và quyền",obj.cost],["Dấu nhận diện",obj.signature]])+evidence(obj.evidence,"Xem kết quả gốc");
  modal(obj.title,content,obj.kind==="4B"&&obj.state==="pending"?line("reject","Từ chối")+line("review","Xem lại")+line("accept","Duyệt hướng thử"):btn("hide","Đóng"),"wide");return;
 }
 if(obj.kind==="risk"){
  const x=obj.offer,p=obj.decision.caps;
  const label=p?"Đã xác nhận":obj.decision.action==="review_risk"?"Nghiên cứu lại":"Đã từ chối";
  const body=badge(label)+table(["Hạn mức · USD","AI đề xuất","Đã duyệt"],[["position","Mỗi vị thế"],["total","Tổng"],["daily","Lỗ ngày"]].map(([k,t])=>tr([t,money(x[k]),money(p?.[k])])) )+riskFacts(x);
  modal("Hồ sơ giới hạn rủi ro",body+(obj.decision.estimate?titled("Mô phỏng đúng ba mức đã duyệt",limitResult(obj.decision.estimate)):""),"","wide");return;
 }
 if(obj.comparison){
  const v=obj.variants;
  let body=para(obj.note)+table(["Chế độ","Đúng","Thời gian","Token"],v.map(x=>tr([esc(x.mode),x.correct+"/"+obj.n,fmt(x.elapsed,2)+" s",fmt(x.tokens)])));
  for(const t of obj.tests){
   const wrong=v.some(x=>x.errors.includes(t.id));
   body+=fold(t.id.toUpperCase()+" · "+t.group+(wrong?" · Có sai lệch":""),para(t.text)+kv([["Đáp án",t.answer],...v.map(x=>[x.mode,x.answers[t.id]])])+para(t.tool));
  }
  modal("Đối chiếu ba chế độ Ollama",body,"","wide");return;
 }
 if(obj.locks && !obj.hypothesis){
  let body=kv([["Phiên cũ",obj.session?.slice(0,8)],["Nguyên nhân khóa",obj.locks.join(" · ")],["Đỉnh vốn",money(obj.peak)],
     ["Mốc vốn",money(obj.base??obj.basis)],["Giá trị khi đối chiếu",money(obj.equity)],["Lỗ đã ghi nhận",money(obj.losses??obj.known_losses)],
     ["Quyết định đã rà",obj.decisions],["Chưa đối chiếu",obj.unresolved],["Mẫu phục hồi",obj.observations]]);
  if(obj.A&&obj.B)body+='<div class="two">'+metrics("Giữ gốc",obj.A,true)+metrics("Chủ động",obj.B,true)+'</div>';
  body+=para(obj.note||obj.rule||"Giữ nguyên sự cố và mốc đỉnh cũ trong báo cáo toàn kỳ.");
  modal("Sự cố và phục hồi",body+evidence(obj.case||obj.incident,"Xem bằng chứng trước đó"));
  return;
 }
 if(obj.books&&obj.demo){
  modal(obj.label,`<div class="three">${metrics("Demo",obj.demo)}${metrics("Sổ A",obj.books.A,true)}${metrics("Sổ B",obj.books.B,true)}</div>
  ${para(obj.basis||"")}${trainingTable(obj.training,true)}
  ${kv([["Lượt kiểm tra độc lập",obj.tested],["Đạt bước lịch sử",obj.qualified],["Quyết định đứng ngoài",obj.avoided],["Sự cố và cảnh báo",obj.incident_count]])}`,"","wide");
  return;
 }
 let body=`<h3>${esc(e.title||"Thí nghiệm")}</h3>${para(e.hypothesis||"")}${e.note?para(e.note):""}`;
 if(e.metrics?.model)body+=fold("Mô hình đề xuất · "+e.metrics.model,kv([["Dịch vụ",humanService(e.metrics.provider)],["Token đầu vào",fmt(e.metrics.input_tokens)],["Token đầu ra",fmt(e.metrics.tokens)],["Thời gian",fmt(e.metrics.elapsed)+" giây"]]));
 if(r){
  const k=r.split;
  body+=`<div class="pad">${badge(r.independent?"Đã giữ riêng giai đoạn kiểm tra":"Chỉ nghiên cứu",r.independent?"live":"")}${para(r.reason)}</div>
   ${kv([["Khung",frameName(r.policy.profile?.minutes)],["Số nến đóng",fmt(k.n)],["Kết thúc học · giờ sàn",date(k.train_end,true,true)],["Kiểm tra kín từ",date(k.test_start,true,true)],
    ["Kết thúc",date(k.end,true,true)],["Phiên bản chọn",r.choice],["Quyết định bỏ qua",r.skipped]])}
   ${forecastEvidence(r)}
   ${r.quotes?fold("Dữ liệu tick khi phát lại",kv([["Tick đã đối chiếu",fmt(r.quotes.count)],["Nến khớp trong giai đoạn chọn",fmt(r.quotes.validation)],["Nến khớp trong kiểm tra kín",fmt(r.quotes.test)]])+para("Chỉ dùng thứ tự Bid/Ask khi số tick và cả bốn giá Bid khớp nến của khung đã chọn. Nếu thiếu bằng chứng và hai mốc cùng bị chạm, kết quả vẫn để chưa rõ.")):""}
   ${titled("So sánh trên giai đoạn chọn",table(["Phương pháp","Số lệnh","Ròng · B","Sụt giảm","Chưa rõ"],r.comparisons.map(c=>tr([`${esc(c.name)}${c.id===r.choice?" ✓":""}`,c.validation.trades,signed(c.validation.net),money(c.validation.drawdown),c.validation.unknown]))))}
   ${r.A?`<h3>Kiểm tra kín sau chi phí</h3><div class="two">${metrics("A · Giữ nguyên",r.A,true)}${metrics("B · Chủ động",r.B,true)}</div>
   ${kv([["Đứng ngoài","0 USD"],["Theo xu hướng · A",money(r.baseline.trend?.net)],["Tăng chi phí và độ trễ · B",money(r.stress.net)]])}`:""}
   ${["floating-M1-bound-v1","floating-bar-bound-v2"].includes(r.protocol?.drawdown)?para("Mức giảm từ đỉnh tính cả lãi lỗ thả nổi. Khi thiếu tick, TRACE dùng thứ tự bất lợi nhất trong nến theo chênh lệch giá ước tính. Nếu không rõ mức thoát nào đến trước, cả lệnh được ghi là chưa rõ."):""}
   ${para(r.costs.basis)}${para(r.costs.swap)}
   ${fold("Công thức được chọn",`<pre>${esc(r.policy.source)}</pre>`+kv([["Ngưỡng",fmt(r.policy.threshold,4)],["Cắt lỗ theo ATR",r.policy.stop],["Chốt lời theo ATR",r.policy.take],["Dữ liệu",r.data],["Bằng chứng",r.protocol_hash]]))}`;
  if(r.orders.length)body+=replayTable(r,id);
 }
 if(e.exploration){
   const v=e.exploration;
   body+=`<div class="pad">${badge("Chỉ dùng mẫu học")}${para(v.reason)}${kv([["Số nến đóng",fmt(v.n)],["Từ",date(v.start,true,true)],["Đến",date(v.end,true,true)]])}</div>`;
   if(v.preview)body+=para("Đã lưu "+v.preview.policy.style+" để có thể thử trên giá mới trong hai sổ ảo. Chưa qua kiểm chứng độc lập.");
   if(v.results.length)body+=titled("Thử nghiệm nội bộ",table(["Phương pháp","Lệnh","Ròng · B","Sụt giảm"],v.results.map(m=>tr([esc(m.style),m.n,money(m.net),money(m.drawdown)]))))+para(v.costs.basis);
 }
 body+=panelEvidence(e.council);
 body+=trainingInputs(e.training_profile);
 if(e.history?.scope==="training")body+=weeklyEvidence(e.history);
 if(e.seed)body+=evidence(e.seed,"Mở ý tưởng gốc");
 if(e.earlier?.length)body+=fold("Ý tưởng từ những lần trước",e.earlier.map(y=>para(y.title)+evidence(y.ref)).join(""));
 if(e.formula)body+=fold("Công thức AI đề xuất",`<pre>${esc(e.formula)}</pre>${para(e.falsify||"")}`+
    (r&&e.falsify&&!r.checks?.some(c=>c.formula===e.formula)?para("Điều kiện này chưa được đo tự động trong đợt kiểm tra."):""));
 if(e.original_formula)body+=fold("Công thức gốc trước khi đổi cú pháp",`<pre>${esc(e.original_formula)}</pre>`+
    para("TRACE đã chuyển phép so sánh có hai nhánh sang hàm choose để kiểm tra bằng bộ tính giới hạn."));
 if(typeof e.experiment==="string"&&e.experiment)body+=fold(e.lab?"Mã JavaScript và kết quả cách ly":"Mã JavaScript dự kiến",`<pre>${esc(e.experiment)}</pre>`+para(e.lab?`Đã trả ${fmt(e.lab.count)} kết quả trên mẫu học. Không có quyền giao dịch.`:e.earliest_training!=null?"Chưa chạy mã. Đang chờ dữ liệu từ MT5.":"Chưa có kết quả đạt của phòng thử."));
 if(e.lab?.diagnostic){
  const z=e.lab.diagnostic;
  body+=kv([["Đối chiếu với công thức",e.lab.equivalent?"Khớp trên mẫu học":"Chưa xác nhận tương đương"],["Cùng hướng trên mẫu học",z.aligned+"/"+z.n],["Biến động theo hướng tín hiệu · ATR",fmt(z.mean_atr,4)]])+para("Mẫu học trước chi phí. Mã thử không trực tiếp chạy trên tài khoản.");
 }
 if(e.lab?.discrepancy)body+=para("Mã thử khác công thức trên "+fmt(e.lab.discrepancy.total)+"/"+fmt(e.lab.discrepancy.compared)+" nến đối chiếu. Chỉ công thức được kiểm chứng riêng.");
 if(e.repair&&e.lab?.equivalent)body+=para("AI đã sửa phần JavaScript. Điểm sau sửa khớp với công thức trên mẫu đối chiếu.");
 if(e.attempts?.length)body+=fold("Lượt bị từ chối",e.attempts.map(v=>`<pre>${esc(v.formula)}\n${esc(v.experiment)}</pre>${para(v.errors.join(" · "))}`).join(""));
 if(e.sources?.length)body+=fold("Nguồn tham khảo",e.sources.map(x=>`<article class="setting"><b>${esc(x.title)}</b>
   <p>${esc(x.publisher)} · Công bố ${date(x.published,true)} · Nhận ${date(x.known,true)}</p><div class="meta">${esc(x.url)}</div></article>`).join(""));
 if(e.next)body+=`<h3>Hướng tiếp theo</h3>${para(e.next)}`;
 modal("Bằng chứng nghiên cứu",body,"","wide");
 if(r?.browsing){
  const orders=$('#dialogContent details[data-id="historic-orders"]');
  if(orders){orders.open=true;orders.scrollIntoView({block:"center"})}
 }
}
let memoryTab="chat";
let historyRequested=false;
function memory(){
 historyRequested=true;
 send("search",{text:S.query||"",history:true});
 memoryTab="chat";
 modal("Bộ nhớ trên Mac",`<div class="line"><input id="search" type="search" placeholder="Tìm trong hội thoại và ghi chú" aria-label="Tìm trong bộ nhớ" value="${esc(S.query)}">${btn("search","Tìm")}${btn("note","Ghi nhớ","","primary")}</div>
  <div id="memoryTabs" class="switch">${[["chat","Hội thoại"],["pinned","Đã ghim"],["notes","Ghi chú"],["lessons","Kinh nghiệm AI"]].map(([key,name])=>btn("memoryTab",name,`data-tab="${key}"`)).join("")}</div>
  <div id="memory-list" class="scroll"></div><div id="mem-brief"></div>
  <p class="sub">Ghi chú mới chỉ lưu trên Mac. Chỉ ghi chú ghim được anh cho phép mới đi cùng câu hỏi tới dịch vụ đã chọn. Sửa hoặc bỏ ghim sẽ thu hồi quyền cho lần sau. Quên tin nhắn vẫn giữ bằng chứng và nhiệm vụ đã giao.</p>`,"","wide","memory");
 memoryItems();
}
function memoryItems(){
 all("#memoryTabs button").forEach(b=>{
  b.classList.toggle("selected",b.dataset.tab===memoryTab);b.setAttribute("aria-pressed",String(b.dataset.tab===memoryTab));
 });
 const rows=memoryTab==="pinned"?S.pinned:memoryTab==="notes"?S.memories:S.messages;
 const name={ai:"TRACE",owner:"Anh",note:"Ghi chú"};
 let content="";
 if(memoryTab==="lessons"){
  const match=v=>!S.query||v.toLocaleLowerCase("vi").includes(S.query.toLocaleLowerCase("vi"));
  content=para("Kết quả đã lưu của các thử nghiệm gần đây. Khi nghiên cứu, AI chỉ lấy kinh nghiệm đã có ở thời điểm cho phép.");
  const items=[...S.trials.map(r=>({t:r.t,ref:r.id,title:r.proposal||r.name,reason:r.reason,minutes:r.minutes,scope:"Kiểm tra lịch sử"})),
    ...S.learned.map(r=>({...r,scope:"Mẫu học"}))].filter(r=>match(r.title+" "+r.reason)).sort((a,b)=>b.t-a.t);
  content+=items.map(r=>`<article><small>${r.scope} · ${frameName(r.minutes)} · ${date(r.t,true)}</small><p>${esc(r.title)}</p>${para(r.reason||"Chưa đủ dữ liệu.")}${evidence(r.ref)}</article>`).join("")||para("Chưa có thử nghiệm phù hợp.");
 }else{
  content=[...rows].reverse().map(m=>{
   const extra=`data-id="${m.id}"`;
   const access=m.share?humanService(m.share):"Chỉ trên Mac";
   const share=m.role!=="note"||!m.pinned?"":m.share?
    btn("privateNote","Ngừng chia sẻ",extra,"link"):["chatgpt",...Object.keys(apiCatalog)].map(k=>btn("shareNote","Dùng với "+humanService(k),extra+` data-provider="${k}"`,"link")).join("");
   return `<article><small>${m.kind==="preference"?"Sở thích":m.kind==="lesson"?"Bài học":name[m.role]} · ${m.minutes?frameName(m.minutes):"Mọi khung"} · ${date(m.t,true)} · ${esc(access)}</small>
    <p>${esc(m.text)}</p><div class="cluster">${btn("pin",m.pinned?"Bỏ ghim":"Ghim",extra+` data-on="${!m.pinned}"`,"link")}${btn("edit","Sửa",extra,"link")}${share}${btn("forget","Quên",extra,"bare")}</div></article>`;
  }).join("")||para("Chưa có nội dung phù hợp.");
 }
 set("#memory-list",content);
 const x=S.context,y=S.last_context;
 const laneNames={chat:"Chat",research:"Nghiên cứu",watch:"Vị thế",entry:"Tín hiệu",outcome:"Bài học",telegram:"Telegram",probe:"Kiểm tra",plan:"Kế hoạch",peer:"Đối chiếu",compare:"So sánh"};
 const jobs=[...(S.ai_streams||[]).map(k=>laneNames[k]||k),...(S.feeds?.some(f=>f.state==="reading")?["Tài liệu"]:[])];
 const session=S.chat_resting?"Đã giải phóng ngữ cảnh chat":S.chat_busy?"Đang trả lời":"Tự nén sau 5 phút không trò chuyện";
 set("#mem-brief",`<div class="pad"><b>Ngữ cảnh · ${esc(humanService(x.provider))} · ${frameName(S.viewed_minutes)}</b>
 <p>${esc(session)} · ${fmt(S.chat_blocks||0)} bản tóm tắt cho khung này</p>
 <small>${S.service.provider==="ollama"?"Gõ “Đọc lại tin nhắn trước về…” để tìm trên Mac. ":"Lịch sử hội thoại chỉ được tìm lại bằng AI trên Mac. "}Các luồng AI đang xử lý · ${esc(jobs.join(", ")||"Chưa có yêu cầu")}</small>
 <p>${fmt(x.used)}/${fmt(x.available)} mục được chọn · ${fmt(x.before)} → ${fmt(x.after)} token ước tính cho phần trí nhớ</p>
 <small>Ưu tiên ghi chú ghim, nội dung liên quan và lượt gần đây. Rút gọn ngay trên máy. Không phát sinh lượt gọi để tóm tắt.</small>
 ${y?para("Câu vừa hỏi dùng "+fmt(y.used)+" mục, trong đó có "+fmt(y.matched)+" mục tìm lại theo chủ đề."):""}
 ${fold("Xem trước phần trí nhớ cho lượt sau",`<pre>${esc(S.summary||"Chưa có nội dung được phép dùng.")}</pre>`,"context-preview")}</div>`);
}
function noteDialog(){
 modal("Thêm ghi chú",`<div class="two fields">
 <label>Loại ghi nhớ<select id="noteKind"><option value="preference">Sở thích</option><option value="lesson">Bài học</option></select></label>
 <label>Áp dụng<select id="noteFrame"><option value="0">Mọi khung của tài khoản này</option>${$("#frame").innerHTML}</select></label></div>
 <p><textarea id="noteText" rows="6" maxlength="1200" placeholder="Ví dụ, giải thích ngắn gọn bằng tiếng Việt và ghi rõ điều chưa kiểm chứng."></textarea></p>
 <p class="sub">Lưu trên Mac và tự ghim. AI có thể tham khảo, không thể dùng ghi chú để đổi giới hạn hay cấp quyền giao dịch.</p>`,
 btn("memory","Quay lại")+btn("saveNote","Lưu ghi chú","","primary"),"","note");
 $("#noteText").focus();
}

function confirmation(q){
 const p=q.detail;
 const details=[["Tài khoản",p.account?`${p.server} · ${p.account}`:"Chưa kết nối"],["Mã",p.symbol||"XAUUSD"],["Có hiệu lực đến",date(q.expires)]];
 if(p.model)details.push(["Mô hình AI",p.model]);
 if(p.note)details.push(["Dịch vụ",humanService(p.provider)],["Ghi chú được phép dùng",p.note]);
 if(p.frames&&p.minutes){
  details.push(["Khung Demo",p.minutes.map(frameName).join(" · ")],["Giới hạn chung",capsText(p.caps)]);
  if(p.extras){
   const w=p.extras;
   details.push(["Phân tích vị thế",watchModes[w.mode]],["Tự đóng sớm",w.exit?"Cho phép khi mất căn cứ":"Tắt"],["Đổi chiến lược",w.adapt?"Trong phạm vi duyệt":"Tắt"]);
   details.push(["Kế hoạch trước",w.plans?"DeepSeek · Tối đa 15 giây sau đóng nến, kể cả khi mất kết nối":"Tắt"],["Ollama dự phòng",w.backup_ai?"Khi mất kết nối và đủ bằng chứng":"Tắt"]);
   if(w.adapt&&w.exit)details.push(["Quản lý vị thế","Có thể thử cách thoát sớm đã kiểm chứng. Không nới SL."]);
   if(w.mode!=="off")details.push(["Giới hạn bổ sung",fmt(w.calls)+" lượt / giờ"+(w.usd?" · "+money(w.usd)+" USD / ngày UTC":"")]);
  }
  for(const m of p.minutes){
   const c=p.frames[m];
   details.push([frameName(m),protectionText(c)+(c.profile.limits?" · "+capsText(c.profile.limits):"")]);
  }
 }else if(p.previous&&p.profile){
  const prior=profileFields(p.previous);
  profileFields(p.profile).forEach(([key,val],i)=>details.push([key,prior[i][1]===val?val:prior[i][1]+" → "+val]));
 }else if(p.profile)details.push(...profileFields(p.profile).slice(0,p.learning&&!p.profile.limits?4:7));
 if(p.change)details.push(["SL mới",fmt(p.change.sl,6)],["TP mới",p.change.tp==null?"Giữ nguyên":fmt(p.change.tp,6)]);
 if(p.learning)details.push(["Lô học",p.auto_lot?"AI tính theo SL và ngân sách sau điều chỉnh":fmt(p.lot,4)+" lot"],["Mốc vốn Demo",money(p.base)+" USD"],["Dừng khẩn cấp","Giảm 30% từ đỉnh"],["Số vị thế cùng lúc","1"]);
 if(p.proposal)details.splice(0,2,["Đề xuất",p.title],["Phạm vi",p.scope],["Tác động",p.cost]);
 if(p.version)details.push(["Phiếu giới hạn",p.version.slice(0,12)],["Chiến lược",p.strategy]);
 if(p.caps&&!p.learning)details.push(["Vốn đã xác nhận",money(p.base)],["Mỗi vị thế",money(p.caps.position)],["Tổng",money(p.caps.total)],["Ngày",money(p.caps.daily)]);
 if(p.positions)for(const pos of p.positions)details.push([`Vị thế ${pos.id}`,`${fmt(pos.volume,4)} lot · SL ${fmt(pos.sl,6)} · TP ${fmt(pos.tp,6)}`]);
 modal("Xác nhận thao tác",`<h3>${esc(q.text)}</h3>${kv(details)}${p.estimate?titled("Mô phỏng đúng ba mức đang duyệt",limitResult(p.estimate)):""}`,
  btn("cancel","Hủy")+btn("confirm","Xác nhận",`data-action="${q.action}" data-nonce="${q.nonce}"`,
  ["close","close_quit","stop","forget"].includes(q.action)?"emergency":"primary"),"","confirmation");
}
function quit(choices){
 const option=(id,title)=>choices.includes(id)?(id==="background"?btn("background",title):request(id,title)):"";
 modal("Thoát TRACE",`<p>Kiểm tra lại vị thế trong MT5. Khi tắt máy hoặc thoát MT5, EA không thể tiếp tục theo dõi ngưỡng giảm 30%.</p>
 <div class="stack">${option("background","Giữ bảo vệ và chạy nền")}${option("close","Đóng vị thế và ở lại")}${choices.includes("close")?request("close_quit","Đóng vị thế rồi thoát"):""}
 ${option("protected_quit","Đã kiểm tra SL và TP, xác nhận thoát")}${option("unverified_quit","Xem cảnh báo trước khi thoát")}</div>`,btn("hide","Ở lại"));
}
function render(){
 const s=S.safety,mode=$("#mode"),locked=s.locks.length;
 mode.textContent=S.monitor?"Chỉ đọc":S.offline?"Mẫu cách ly":locked?"Đang khóa":s.active?(S.settings.manual?"Demo · Xác nhận từng lệnh":"Demo đang bật"):!s.enabled?"Chỉ quan sát":s.paused?"Đang dừng":"Chờ kiểm tra";
 mode.className="badge "+(locked?"danger":s.active?"live":"");
 const alert=$("#alert");
 let message=fatal||s.locks.map(l=>l.text).join(" ")||(S.alert?.title||"");
 if(s.stop&&s.enabled&&!s.stop.done)message+=" "+(s.stop.ack?"EA đã nhận. Chưa xác nhận đóng hết.":"Chưa xác nhận EA đã nhận lệnh dừng.");
 if(s.pending&&s.enabled)message+=" Còn một yêu cầu chưa đối chiếu. TRACE không gửi lại.";
 if(s.gap&&s.enabled)message+=" Đang đối chiếu khoảng gián đoạn. Chưa cho phép mở mới.";
 if(S.waiting_close)message+=" Đang chờ xác minh trước khi thoát.";
 alert.hidden=!message;
 if(message){
  alert.className=fatal||locked?"danger":S.alert?.kind==="warning"?"warning":"";
  set("#alert",`<div class="line"><span class="row">${icon(locked?"shield":"info")}${esc(message)}</span>
   <span class="row">${locked&&!s.enabled&&s.locks.length===1&&s.locks[0].key==="emergency"?request("reset_stop","Gỡ dừng cục bộ","link"):""}
   ${!locked&&!fatal?`<button class="icon-btn" data-do="dismiss" aria-label="Đóng thông báo">${icon("close")}</button>`:""}</span></div>`);
 }
 all("[data-view]").forEach(x=>{x.classList.toggle("selected",x.dataset.view===S.view);x.setAttribute("aria-current",x.dataset.view===S.view?"page":"false")});
 all("main>.view").forEach(x=>x.hidden=x.id!==S.view);
 if($("#panel").open&&$("#assistantRow")&&activeDialog!=="providers")set("#assistantRow",assistantRow());
 // Keep safety indicators current and defer market tables until the editor closes.
 if(activeDialog==="providers"&&$("#panel").open){pausedRender=true;showCurrentProvider();return}
 pausedRender=false;
 refreshUsage();
 updateSources();
 if(S.view!=="activity")quickControls();
 if(S.view==="activity"){overview();conversation()}
 else if(S.view==="trades")tradeView();
 else reportView();
}
function inputMode(v){
 mode=v;
 all("[data-mode]").forEach(b=>b.classList.toggle("selected",b.dataset.mode===mode));
 $("#prompt").placeholder=mode==="task"?"Mô tả ý tưởng anh muốn kiểm chứng…":"Hỏi AI hoặc yêu cầu điều chỉnh Demo…";
 $("#prompt").focus();
}
function submit(){
 const box=$("#prompt"),text=box.value.trim();
 if(!text)return;
 if(mode==="ask"&&S?.chat_busy){toast("AI đang trả lời. Anh có thể giao việc hoặc dùng nút dừng.");return}
 send(mode==="task"?"task":"message",{text});
 box.value="";$(".send").disabled=true;
 inputMode("ask");
}
function act(b){
 const a=b.dataset;
 if(a.view){send("view",{view:a.view});return}
 if(a.mode){inputMode(a.mode);return}
 if(a.do==="emergency"){hide();send("emergency");return}
 if(!S)return;
 switch(a.do){
  case "chatHelp":chatHelp();break;
  case "fillCommand":hide();inputMode("ask");$("#prompt").value=a.text;$(".send").disabled=false;break;
  case "runAI":send("request",{action:S.settings.research?"research_off":"research_on"});break;
  case "focusFrame":selectFrame(+a.minutes);break;
  case "configFrame":profileDialog(+a.minutes);break;
  case "profile":profileDialog();break;
  case "profileSave":saveProfile();break;
  case "foldChat":foldChat();break;
  case "usage":showUsage();break;
  case "planToggle":send("plans",{enabled:!S.plans.on,revision:S.plans.revision});break;
  case "watchToggle":send("watch",{enabled:!S.oversight.on,revision:S.oversight.revision});break;
  case "assistant":send("assistant",{enabled:!S.assistant.enabled});break;
  case "providers":showProviders();break;
  case "localRefresh":send("levels");break;
  case "providerTab":{
   const fromLocal=cloudTab==="ollama";
   cloudTab=a.provider;
   providerOptions();
   if(cloudTab==="ollama")send("levels");
   else if(fromLocal&&!cloudBusy)cloudSend("status","");
   break;
  }
  case "cloud":cloudSend(a.method,a.account);break;
  case "chooseModel":chooseModel();break;
  case "guide":guide();break;
  case "guardGuide":guardGuide();break;
  case "settings":settings();break;
  case "sources":sources();break;
  case "telegram":telegramPanel();break;
  case "telegramAction":send("telegram",{action:a.action});break;
  case "data":dataPanel();break;
  case "system":send("system",{value:a.value});break;
  case "example":inputMode(a.kind);$("#prompt").value=a.text;$(".send").disabled=false;break;
  case "send":submit();break;
  case "memory":memory();break;
  case "note":noteDialog();break;
  case "saveNote":{
   const text=$("#noteText").value.trim();
   if(!text){$("#noteText").focus();break}
   send("note",{text,kind:$("#noteKind").value,minutes:+$("#noteFrame").value});
   memory();memoryTab="notes";memoryItems();break
  }
  case "memoryTab":memoryTab=a.tab;memoryItems();break;
  case "pin":send("pin",{id:+a.id,on:a.on==="true"});break;
  case "shareNote":send("request",{action:"share_note",params:{id:+a.id,provider:a.provider}});break;
  case "privateNote":send("private",{id:+a.id});break;
  case "search":send("search",{text:$("#search").value});break;
  case "edit":{
   const m=[...S.messages,...S.memories,...S.pinned].find(x=>x.id===+a.id);
   if(m)modal("Sửa trí nhớ",`<textarea id="editing" rows="7" maxlength="6000">${esc(m.text)}</textarea>`,
    btn("hide","Hủy")+btn("save","Lưu thay đổi",`data-id="${a.id}"`,"primary"));
   break
  }
  case "save":send("edit",{id:+a.id,text:$("#editing").value});hide();break;
  case "forget":send("request",{action:"forget",params:{id:+a.id}});break;
  case "request":send("request",{action:a.action});break;
  case "confirm":b.disabled=true;send("confirm",{nonce:a.nonce});hide();break;
  case "cancel":send("cancel");hide();break;
  case "hide":hide();break;
  case "dismiss":send("dismiss");break;
  case "background":hide();send("background");break;
  case "evidence":send("evidence",{ref:a.ref,...(a.page!=null?{page:+a.page}:{})});break;
  case "page":send("page",{number:+a.page,section:a.section,category:S.event_filter});break;
  case "reviewOutcome":send("reviewOutcome",{id:a.id,basis:a.basis});hide();break;
  case "order":orderDetail(S.orders[+a.id]);break;
  case "replay":{
   const row=document.getElementById(b.getAttribute("aria-controls"));
   if(!row)break;
   row.hidden=!row.hidden;
   b.setAttribute("aria-expanded",String(!row.hidden));
   b.textContent=row.hidden?"Chi tiết":"Thu gọn";
   break
  }
  case "review":send("request",{action:a.value,params:{id:a.id}});break;
  case "compare":send("compare");break;
  case "investigate":send("investigate");break;
  case "approval":approval();break;
  case "standardDemo":approval(true);break;
  case "allFrames":
   if(activeDialog==="chooseFrames"){
    for(const el of document.querySelectorAll("#chooseFrames input:not(:disabled)"))el.checked=true;
    frameStatus();
   }
   break;
  case "approveFrames":{
   if(activeDialog!=="chooseFrames"||!S.frame_demo)break;
   frameStatus();
   if(b.disabled)break;
   const box=$("#chooseFrames");
   box.dataset.sending="1";b.disabled=true;
   if(!markedFrames().length&&S.frame_demo.multi&&S.safety.enabled&&!S.safety.paused){
    send("request",{action:"pause"});break;
   }
   send("request",{action:"learn_frames",params:{minutes:markedFrames(),revision:box.dataset.revision,reviewed:true,auto_lot:$("#autoLot").checked,extras:readWatch()}});
   break;
  }
  case "learnDemo":
   if(!S.learning||S.learning.reasons.length||S.safety.enabled||activeDialog!=="learn")break;
   b.disabled=true;send("request",{action:"learn_demo",params:{reviewed:true}});break;
  case "risk":send("request",{action:a.value,params:{version:a.version}});break;
  case "simulate":send("simulate_caps",{version:a.version,...capValues()});break;
  case "approve":{
   send("request",{action:S.safety.session?"reopen":"activate",
    params:{version:a.version,position:+$("#cap-position").value,total:+$("#cap-total").value,daily:+$("#cap-daily").value,reviewed:$("#reviewed").checked}});
   break
  }
  case "manage":b.disabled=true;send("manage",{id:+a.id,value:a.value});break;
  case "reportFrame":reportMinutes=+a.minutes;reportView();break;
  case "period":send("report",{period:a.period,back:+a.back||0});break;
 }
}
document.addEventListener("click",e=>{
 const b=e.target.closest("button");
 if(b){act(b);return}
 const row=e.target.closest("[data-index]");
 if(row)orderDetail(S.orders[+row.dataset.index]);
});
$("#panel").addEventListener("input",e=>{
 if(e.target.id==="callLimit"||e.target.id==="dayBudget")checkDraft();
 if(e.target.id.startsWith("cap-")||e.target.id==="reviewed")riskInputChanged();
});
$("#panel").addEventListener("close",()=>{
 if($("#panel").open)return;
 drafts.clear();++draftSequence;
 if(historyRequested||S?.query||S?.history_open)send("search",{text:"",history:false});
 historyRequested=false;
 $("#dialogContent").replaceChildren();
 activeDialog="";
 if(pausedRender&&S)render();
});
$("#filter").addEventListener("change",e=>{if(S)send("page",{section:"events",number:0,category:e.target.value})});
$("#prompt").addEventListener("input",()=>{$(".send").disabled=!$("#prompt").value.trim()});
document.addEventListener("keydown",e=>{
 if(e.key==="Enter"&&!e.shiftKey&&!e.isComposing){
  if(e.target.id==="prompt"){e.preventDefault();submit()}
  if(e.target.id==="search"){e.preventDefault();send("search",{text:e.target.value})}
 }
});
window.traceReceive=packet=>{
 if(packet.context_update){
  if(folded&&S&&packet.context_update.provider===S.service.provider&&packet.context_update.frame===S.viewed_minutes){
   S.context_panel=packet.context_update;renderContexts(S.context_panel);
  }
  return;
 }
 cloudReceive(packet);
 if(packet.fatal){fatal=packet.fatal;if(!S){$("#alert").hidden=false;$("#alert").textContent=fatal;return}}
 if(packet.state){
  const switched=S&&S.market_epoch!==packet.state.market_epoch;
  const swipe=switched&&framePending&&packet.state.viewed_minutes!==S.viewed_minutes;
  if(switched){
   if(activeDialog!=="providers")hide();
   if(!swipe)toast(JSON.stringify(S.profile)!==JSON.stringify(packet.state.profile)?"Cấu hình đã thay đổi. Kiểm tra lại điều kiện trước khi giao dịch.":"MT5 đã đổi nguồn. Đang hiển thị sổ riêng của tài khoản hiện tại.");
  }
  const newLevels=S&&JSON.stringify(S.efforts)!==JSON.stringify(packet.state.efforts);
  const newCatalog=S&&JSON.stringify(S.local_models)!==JSON.stringify(packet.state.local_models);
  if((packet.state.chat_resting&&!S?.chat_resting)||switched){
   lastMessages="";
   $("#messages").replaceChildren();
   delete $("#messages")._value;
  }
  S=packet.state;fatal="";render();riskInputChanged();learningStatus();frameStatus();
  if(newCatalog&&activeDialog==="providers"&&cloudTab==="ollama")providerOptions();
  else if(newLevels&&activeDialog==="providers")reasoningMenu($("#reasoningChoice")?.value);
  if(swipe&&!matchMedia("(prefers-reduced-motion: reduce)").matches){
   $("#summary").animate([{transform:"translateX("+(panDirection*18)+"px)",opacity:.72},{transform:"translateX(0)",opacity:1}],{duration:205,easing:"ease-out"});
  }
  if(switched||packet.error)framePending=false;
 }
 else if(packet.fatal)render();
 if(packet.telegram&&S)S.telegram=packet.telegram;
 if((packet.telegram||packet.state)&&S)telegramDetails();
 if(packet.estimate)showLimitEstimate(packet.estimate);
 if(packet.error&&activeDialog==="chooseFrames"&&$("#chooseFrames")){
  $("#chooseFrames").dataset.sending="";frameStatus();
 }
 if(packet.notice)toast(packet.notice);
 if(packet.error){
  if(activeDialog==="profile"&&$("#cfg-error"))$("#cfg-error").textContent=packet.error;
  else if(activeDialog==="providers"&&$("#cloudNote"))$("#cloudNote").textContent=packet.error;
  else {hide();toast(packet.error)}
 }
 if(packet.confirm)confirmation(packet.confirm);
 if(packet.evidence)showEvidence(packet.evidence,packet.ref);
 if(packet.show==="approval")approval(false,packet);
 if(packet.show==="profile")profileDialog();
 if(packet.show==="providers")showProviders();
 if(packet.quit_choices)quit(packet.quit_choices);
};
