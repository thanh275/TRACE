// Ephemeral conversations, scoped to a study, paper account and provider.
namespace TabChat {
 type Msg={user:string,answer:string,at?:number,error?:boolean}
 type Thread={msgs:Msg[],draft:string,pending:boolean}
 const threads=new Map<string,Thread>()
 let scope='',data:any
 export function reset(){el('tabChat')?.remove();scope='';data=null}
 export function follow(t?:Sim.Tab){
   if(!t||!scope.startsWith(t.key+'|'))reset()
 }
 const bytes=(s:string)=>new TextEncoder().encode(s).length
 export function bindTab(t:Sim.Tab,s:any){
   const mode=s.mode,session=[s.scope,mode,s.stamp[2]],key=[t.key,s.scope,mode].join('|')
   if(scope!==key)reset()
   data=s
   const button=el('wsChat')
   if(!button)return
   button.disabled=false
   button.onclick=()=>{
     if(el('tabChat')){reset();return}
     if(mode==='off'||mode==='hybrid'){el('advisorMode')?.click();return}
     scope=key
     const manual=['chatgpt','claude','antigravity'].includes(mode)
     const panel=document.createElement('section')
     panel.id='tabChat';panel.setAttribute('aria-label','Trò chuyện riêng với AI')
     const thread=threads.get(key)||{msgs:[],draft:'',pending:false}
     threads.set(key,thread)
     const label=ReviewAI.modes[mode]
     panel.innerHTML='<div class="row"><b>Chat · '+safe(t.symbol)+' · TK '+(t.account||1)+'</b><i></i><button id="tcClear">Xóa chat</button><button id="tcClose" aria-label="Đóng chat">✕</button></div>'+
       '<small>'+safe(label)+' · '+Sim.label(t.frame)+'</small><p>Chỉ đọc tab này. Tin nhắn không thay đổi chiến lược hay sổ ảo. Đóng ứng dụng sẽ xóa cuộc trò chuyện.</p>'+
       '<div id="tcLog" role="log" aria-live="polite"></div>'+
       '<div class="tcChoices"><button>Vì sao có tín hiệu này?</button><button>Dữ liệu nào còn thiếu?</button></div>'+
       '<textarea id="tcInput" rows="3" maxlength="550" placeholder="Hỏi về cặp này… Không nhập khóa hoặc thông tin tài khoản."></textarea>'+
       '<small>'+(manual?'Tạo nội dung để gửi thủ công trong ứng dụng đã đăng nhập.':mode==='local'?'Xử lý trên máy. Dùng chung tài nguyên với Ollama.':('Gửi câu hỏi, ngữ cảnh gần nhất và thống kê tab cho '+safe(label)+(mode==='codex'?'. Dùng hạn mức Codex.':'. Áp dụng ngân sách API.')) )+'</small>'+
       '<div id="tcHint" role="status"></div><button class="primary" id="tcSend">'+(manual?'Tạo gói chat thủ công':'Gửi tin nhắn')+'</button>'
     document.body.appendChild(panel)
     const log=el('tcLog'),input=el('tcInput'),send=el('tcSend'),hint=el('tcHint')
     input.value=thread.draft
     function display(){
       log.innerHTML=thread.msgs.map(m=>'<div class="tcUser">'+safe(m.user)+'</div><div class="'+(m.error?'wsError':'tcAnswer')+'">'+safe(m.answer)+(m.at?'<small>Nến đến '+new Date(m.at*1000).toLocaleString('vi-VN')+'</small>':'')+'</div>').join('')||'<p>Hỏi AI về hướng giá, chỉ báo, dữ liệu còn thiếu hoặc kết quả mô phỏng của tab này.</p>'
       log.scrollTop=log.scrollHeight
       send.disabled=thread.pending
       hint.textContent=thread.pending?'Đang chờ phản hồi…':''
     }
     display()
     el('tcClose').onclick=reset
     el('tcClear').onclick=()=>{thread.msgs=[];thread.draft='';input.value='';display()}
     input.oninput=()=>thread.draft=input.value
     panel.querySelectorAll('.tcChoices button').forEach((b:HTMLButtonElement)=>b.onclick=()=>{thread.draft=input.value=b.textContent;input.focus()})
     send.onclick=async()=>{
       const question=input.value.trim()
       if(!question||thread.pending)return
       if(bytes(question)>800){hint.textContent='Rút gọn câu hỏi xuống dưới 800 byte.';return}
       if(/(?:sk-|exnsk-|bearer\s+|[a-z0-9_-]{32,})/i.test(question)){hint.textContent='Có chuỗi giống khóa truy cập. Xóa chuỗi đó trước khi gửi.';return}
       if(manual){
         const packet={pair:t.symbol,source:t.product,analysis:data.packet,decision:data.state.decision,at:data.state.last}
         input.value='Giải thích bằng tiếng Việt, chỉ phân tích mô phỏng. '+question+'\n'+JSON.stringify(packet)
         input.select();hint.textContent='Nhấn ⌘C và dán vào ứng dụng đã đăng nhập.'
         return
       }
       const prior=[...thread.msgs].reverse().find(m=>m.answer&&!m.error)
       let previous=prior?prior.user.slice(0,95)+' · '+prior.answer.slice(0,320):''
       while(bytes(previous)>720)previous=previous.slice(0,-24)
       const m:Msg={user:question,answer:''}
       thread.msgs.push(m)
       if(thread.msgs.length>30)thread.msgs.shift()
       thread.pending=true;thread.draft='';input.value='';display()
       try{
         const r=await call('tab_chat',{key:t.key,session:[data.scope,mode,data.stamp[2]],question,previous,consent:'CHAT_ONCE'})
         m.answer=r.answer;m.at=r.asOf
       }catch(e){m.error=true;m.answer=String(e)}
       finally{
         thread.pending=false
         if(scope===key)panel.isConnected?display():el('tabChat')?.dispatchEvent(new Event('update'))
       }
     }
     panel.addEventListener('update',display)
     input.onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();send.click()}}
     input.focus()
   }
 }
}
