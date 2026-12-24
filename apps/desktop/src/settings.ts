// All windows use the same versioned settings record, even without a market.
const zoneOptions=(id,active,zones)=>'<select id="'+id+'">'+zones.map(z=>'<option '+(z===active?'selected ':'')+'value="'+safe(z)+'">'+safe(z.replaceAll('_',' '))+'</option>').join('')+'</select>'
const billMoney=(n:number)=>new Intl.NumberFormat('vi-VN',{minimumFractionDigits:2,maximumFractionDigits:9}).format(n/1e9)
function budgetForm(node,info,changed=()=>{}){
 const b=info.budget,u=info.capacity
 const usd=(n)=>n==null?'':fmt(n/100,2)
 const card=(key,label)=>{
   const cap=b[key],used=u?.[key],pending=u?.['pending_'+key]
   const pct=!u||!cap?0:Math.min(100,100*used/(cap*1e7))
   return '<section><div class="row"><b>'+label+'</b><i></i><small>'+(cap==null?'Chưa đặt':usd(cap)+' USD')+'</small></div>'+
      '<div class="budgetValue">'+(u&&cap!=null?billMoney(Math.max(0,cap*1e7-used))+' <small>USD còn lại</small>':'—')+'</div>'+
      '<progress aria-label="'+label+'" max="100" value="'+pct+'"></progress><small>'+(u?'Đã tính '+billMoney(used-pending)+' · Đang giữ '+billMoney(pending)+' USD':'Tạm khóa do lỗi lịch hoặc sổ chi phí')+'</small></section>'
 }
 node.innerHTML='<div class="row"><strong>Ngân sách AI</strong><i></i><span class="budgetState">API dùng chung · '+(!u?.remaining?'Chặn gọi có phí':'Cần xác nhận khi gửi')+'</span></div>'+
   '<div class="budgetPair">'+card('day','Trong ngày')+card('month','Trong tháng')+'</div>'+
   '<div class="budgetFields">'+labInput('labDay','Trần ngày · USD',usd(b.day))+labInput('labMonth','Trần tháng · USD',usd(b.month))+
   '<label>Múi giờ ngân sách'+zoneOptions('budgetZone',b.zone||'UTC',info.zones)+'</label></div>'+
   '<p>Ngân sách dùng chung cho mọi cửa sổ. Đặt một trần bằng 0 để chặn gửi. Múi giờ cố định khi kỳ tháng có chi phí hoặc dự phòng. Sửa trần không xóa phần đã dùng.</p>'+
   '<div class="row"><button id="labSaveBudget" class="primary">Lưu ngân sách</button><button id="budgetReload">Đọc lại</button><span id="labSaved" role="status"></span></div>'
 const status=el('labSaved')
 const active=()=>el('labSaved')===status&&el('panel').open
 for(const k of ['labDay','labMonth','budgetZone'])bind(k,()=>{
   if(el('labProbe'))el('labProbe').disabled=true
   status.textContent='Chưa lưu thay đổi'
 },k==='budgetZone'?'onchange':'oninput')
 async function apply(save){
   if(!active()||node.inert)return
   node.inert=true
   try{
     const v=save?await call('budget_save',{version:b.version,day:labUnits('labDay',2),month:labUnits('labMonth',2),zone:el('budgetZone').value}):await call('budget_read')
     if(!active())return
     Object.assign(info,{budget:v.budget,capacity:v.capacity,zones:v.zones})
     budgetForm(node,info,changed)
     changed()
     set('labSaved',save?'Đã lưu. Chưa gửi yêu cầu nào.':'Đã đọc lại ngân sách.')
   }catch(e){if(active())status.textContent=e.message||String(e)}
   finally{node.inert=false}
 }
 bind('labSaveBudget',()=>apply(true))
 bind('budgetReload',()=>apply(false))
}
async function traceSettings(){
 modal('Cài đặt','<div id="settingsBudget" class="budgetForm">Đang mở ngân sách AI…</div><details class="budgetHelp"><summary>Cách giữ và đối soát chi phí</summary><p>Mỗi lượt đề xuất giữ trước 0,001536 USD với DeepSeek, 0,002048 USD với OpenAI hoặc 0,005376 USD với Claude. Lượt tự chạy bên ngoài TRACE dùng tài khoản riêng, không tính trong sổ này. Chỉ trừ vào hạn mức khi anh xác nhận gửi. Khi đủ chứng cứ, TRACE tính theo số token và đơn giá cao điểm, trả lại phần dư. Nếu thiếu dữ liệu, khoản dự phòng vẫn nằm trong hạn mức. Phí của nhà cung cấp có thể khác.</p></details>')
 const node=el('settingsBudget')
 try{
   const info=await call('budget_read')
   if(node===el('settingsBudget')&&el('panel').open)budgetForm(node,info)
 }catch(e){node.textContent=String(e)}
}
bind('settings',traceSettings)
