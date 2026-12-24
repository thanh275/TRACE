// No free text, account identifiers, credentials, network requests or automatic activation.
const sourceQuestions={
    access:['1 · Quyền Trader API',[
        ['unknown','Chưa kiểm tra'],
        ['missing_menu','Không thấy mục API'],
        ['technical','Lỗi kỹ thuật / đăng nhập'],
        ['read_only','Có Trading · Read-only'],
        ['mt_only','Đã xác nhận chỉ có MT4/MT5'],
        ['confirmed_no','Đã xác nhận thiếu quyền cần thiết']
    ]],
    fee:['2 · Phí đọc Bid/Ask XAUUSD',[
        ['unknown','Chưa rõ chi phí'],['free','Đã xác nhận miễn phí'],['paid','Bắt buộc trả phí']
    ]],
    retention:['3 · Lưu và phát lại ngắn trên Mac',[
        ['unknown','Chưa rõ quyền lưu'],['allowed','Được phép trong phạm vi thử'],['denied','Đã xác nhận không cho phép']
    ]],
    symbol:['4 · Mã gốc trên tài khoản',[
        ['unknown','Chưa xác định'],['XAUUSD','XAUUSD'],['XAUUSDm','XAUUSDm'],['XAUUSDc','XAUUSDc'],['other','Mã khác, cần đối chiếu']
    ]],
    evidence:['5 · Căn cứ cho các mục đã chọn',[
        ['unknown','Chưa có xác nhận'],['provider','Thông tin áp dụng trên Exness'],['support','Hỗ trợ Exness đã xác nhận']
    ]],
    backup:['Binance Spot · BTCUSDT',[
        ['unknown','Chưa kiểm tra'],['eligible','Được đọc và lưu thử miễn phí tại đây'],['blocked','Chưa đủ điều kiện']
    ]],
    backup_evidence:['Căn cứ cho phương án dự phòng',[
        ['unknown','Chưa có xác nhận'],['provider','Điều kiện Binance áp dụng'],['support','Hỗ trợ Binance đã xác nhận']
    ]]
} as const
const supportText='Tôi muốn dùng Trader API chỉ đọc để nhận Bid/Ask vàng cho một mã duy nhất trên Mac cá nhân. Tài khoản hiện tại có đủ điều kiện Trading Read-only không? Mã chính xác là gì? Có phí dữ liệu, điều kiện nạp tiền hoặc nâng hạng bắt buộc không? Tôi có được lưu các tick cục bộ, phát lại và đối chiếu lịch sử trong hai lượt thử 15 phút và 60 phút không? Nếu được, thời hạn lưu và giới hạn sử dụng là gì?'
let sourceEpoch=0
const sourceField=(key:string)=>{
    const [title,choices]=sourceQuestions[key]
    return '<label class="sourceField"><span>'+title+'</span><select id="check_'+key+'">'+choices.map(([value,label])=>'<option value="'+value+'">'+label+'</option>').join('')+'</select></label>'
}
function sourceAnswers(){
    const answers:any={confirmed:el('check_confirmed').checked}
    for(const k of Object.keys(sourceQuestions))answers[k]=el('check_'+k).value
    return answers
}
async function evaluateSource(){
    const ticket=++sourceEpoch
    const answers=sourceAnswers()
    const suffix=['XAUUSDm','XAUUSDc'].includes(answers.symbol)
    el('confirmGold').hidden=!suffix
    if(!suffix)answers.confirmed=false
    const {result}=await call('preflight',{answers})
    if(ticket!==sourceEpoch||!el('sourceResult'))return
    el('backupCheck').hidden=!result.show_backup
    if(!result.show_backup){
        el('check_backup').value='unknown'
        el('check_backup_evidence').value='unknown'
    }
    const badge=result.plan?result.plan.provider+' · '+result.plan.symbol:'Chờ xác minh'
    el('sourceResult').dataset.status=result.status
    el('sourceResult').innerHTML='<b>'+safe(badge)+'</b><br>'+safe(result.reason)+
      (result.plan?'<br>Kênh dự kiến · '+safe(result.plan.channel)+(result.plan.volume?' · Giao dịch khớp':' · Bid/Ask, không có khối lượng chủ động'):'')
    return result
}
async function sourcePanel(){
    modal('Kiểm tra nguồn',
    '<div id="sourceForm"><div class="kicker">NGOẠI TUYẾN &nbsp; / &nbsp; CHUẨN BỊ M3</div>'+
    '<p>Đối chiếu thông tin tại <b>my.exness.com → API Management</b>. Chỉ chọn điều đã biết. Không tạo khóa, không cấp quyền giao dịch.</p>'+
    '<div class="sourceGrid">'+['access','fee','retention','symbol'].map(sourceField).join('')+'</div>'+
    '<label id="confirmGold" hidden><input type="checkbox" id="check_confirmed"> Tôi đã đối chiếu đúng mã vàng có hậu tố này.</label>'+
    sourceField('evidence')+
    '<div id="backupCheck" hidden><h3>Nguồn dự phòng · Kiểm tra riêng</h3>'+sourceField('backup')+sourceField('backup_evidence')+'</div>'+
    '<div role="status" aria-live="polite" id="sourceResult"></div>'+
    '<details><summary>Mẫu câu hỏi gửi hỗ trợ Exness</summary><p>'+safe(supportText)+'</p></details>'+
    '<div class="row"><span>Chỉ đánh giá lựa chọn. Không kết nối, không lưu câu trả lời.</span><i></i><button id="clearSource">Đặt lại</button></div></div>')
    el('sourceForm').onchange=e=>{
        if(e.target.id==='check_symbol')el('check_confirmed').checked=false
        if(['check_access','check_fee','check_retention'].includes(e.target.id)){
            el('check_evidence').value='unknown'
            el('check_backup').value='unknown'
            el('check_backup_evidence').value='unknown'
        }
        if(e.target.id==='check_backup')el('check_backup_evidence').value='unknown'
        void evaluateSource()
    }
    bind('clearSource',sourcePanel)
    return evaluateSource()
}
bind('sources',sourcePanel)
